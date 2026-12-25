"""Access-stage I/O for lynguine.

Flow-level readers (``read_data``, ``write_data``, directory globs) confine
configured paths with ``extract_full_filename`` / ``confine_configured_path``
before calling into file helpers (CIP-000A).

The filename helpers below (``read_yaml_file``, ``read_json_file``, and the
other ``*_file`` functions) are trusted-caller primitives: they ``open()``
the path they are given and do not apply ``allowed_roots``. Untrusted or
config-supplied names must be confined at the flow boundary first, not
passed in raw from HTTP or interface YAML. CodeQL ``py/path-injection``
on those ``open()`` sites is a trusted-caller primitive, not a missing
jail (CIP-000D cluster A).
"""
import codecs
import difflib
import os
import errno
import glob
import gzip
import fnmatch
import functools
from contextlib import contextmanager
from datetime import datetime


import sys
import re
import tempfile

import yaml
import json

import numpy as np
import pandas as pd

import frontmatter
import pypandoc

import bibtexparser as bp

from ..util.misc import (
    extract_full_filename,
    extract_root_directory,
    extract_file_type,
    get_path_env,
    remove_nan,
    reorder_dictionary,
    prompt_stdin,
    sub_path_environment,
)
from .paths import confine_configured_path
from .yaml_load import safe_load as safe_load_yaml
from .io_types import (  # noqa: F401 — re-exported CIP-0019 plugin API
    MissingIOCredentialError,
    PluginImportError,
    ReadOnlyIOTypeError,
    ReservedIOTypeError,
    UnknownIOTypeError,
    get_io_type,
    list_io_types,
    load_plugins,
    plugins_from_mapping,
    register_io_type,
    try_read_registered_type,
    try_write_registered_type,
    unknown_io_type_message,
)
from ..config.context import Context
from ..util.dataframe import (
    is_missing_store_value,
    reorder_dataframe,
    set_value_with_coercion,
    to_store_dtypes,
)
from ..log import Logger

from ..config.interface import Interface

GSPREAD_AVAILABLE = True
try:
    import gspread_pandas as gspd
except ImportError:
    GSPREAD_AVAILABLE = False

GSHEETS_EXTRA_MESSAGE = (
    "Google Sheets support requires the 'gsheets' extra. "
    "Install it with: pip install 'lynguine[gsheets]'"
)


def _require_gspread():
    """
    Raise an explicit ImportError when Google Sheets support is not installed.

    :raises ImportError: If ``gspread_pandas`` could not be imported.
    """
    if not GSPREAD_AVAILABLE:
        raise ImportError(GSHEETS_EXTRA_MESSAGE)

# Import secure credential management
try:
    from ..security.credentials import (
        get_credential_manager,
        CredentialNotFoundError,
        CredentialValidationError
    )
    from ..security.access_control import (
        get_access_controller,
        AccessLevel,
        AccessDeniedError,
        RateLimitError
    )
    from ..security.secure_logging import redact_credential_identifier
    SECURE_CREDENTIALS_AVAILABLE = True
except ImportError:
    SECURE_CREDENTIALS_AVAILABLE = False

# This file accesses the data

"""Place commands in this file to access the data electronically. Don't remove any missing values, or deal with outliers. Make sure you have legalities correct, both intellectual property and personal data privacy rights. Beyond the legal side also think about the ethical issues around this data. """

ctxt = Context()
log = Logger(
    name=__name__,
    level=ctxt._data["logging"]["level"],
    filename=ctxt._data["logging"]["filename"],
)

GZIP_MAGIC = b"\x1f\x8b"
_GZIP_SUFFIXES = (".gz", ".gzip")


def _compress_kwargs(details, write=True) -> dict:
    """Pass compress arguments only when the store declares them."""
    kwargs = {}
    compress = details.get("compress") if isinstance(details, dict) else None
    if compress is not None:
        kwargs["compress"] = compress
    if write and isinstance(details, dict) and "compress_level" in details:
        kwargs["compress_level"] = details["compress_level"]
    return kwargs


def gzip_codec_from_name(filename: str) -> str | None:
    """Return ``gzip`` if *filename* declares compression by suffix."""
    lower = str(filename).lower()
    return "gzip" if lower.endswith(_GZIP_SUFFIXES) else None


def resolve_text_codec(filename: str, compress=None) -> str | None:
    """Declare gzip from suffix and/or ``compress: gzip`` (CIP-0015).

    A ``.yml`` name is never treated as gzip. ``compress: gzip`` with a
    non-``.gz`` filename is an error.
    """
    by_name = gzip_codec_from_name(filename)
    if compress not in (None, "gzip"):
        errmsg = f'Unknown compress codec "{compress}".'
        log.error(errmsg)
        raise ValueError(errmsg)
    if compress == "gzip" and not by_name:
        errmsg = f'compress: gzip requires a .gz filename, got "{filename}".'
        log.error(errmsg)
        raise ValueError(errmsg)
    return by_name


def _raise_if_undeclared_gzip(filename: str, compress=None) -> None:
    """Fail if a non-``.gz`` path contains gzip bytes (no magic sniffing to decode)."""
    if resolve_text_codec(filename, compress) == "gzip":
        return
    if not os.path.isfile(filename):
        return
    with open(filename, "rb") as fh:
        head = fh.read(2)
    if head == GZIP_MAGIC:
        errmsg = (
            f'File "{filename}" is gzip-compressed but the name does not '
            "end in .gz; rename to .yml.gz / .json.gz or write uncompressed YAML."
        )
        log.error(errmsg)
        raise ValueError(errmsg)


@contextmanager
def open_text_store(filename, mode, compress=None, compress_level=6):
    """Open a YAML/JSON store as text, optionally gzip-wrapped."""
    codec = resolve_text_codec(filename, compress)
    if codec == "gzip":
        gz_mode = mode if "t" in mode else f"{mode}t"
        with gzip.open(
            filename,
            gz_mode,
            encoding="utf-8",
            compresslevel=compress_level,
        ) as stream:
            yield stream
    else:
        with open(filename, mode) as stream:
            yield stream


_PYARROW_INSTALL = (
    "pyarrow is required for parquet stores. "
    "Install with: pip install 'lynguine[parquet]' "
    "or: uv sync --extra parquet"
)
_PARQUET_COMPRESS = {
    "snappy",
    "zstd",
    "gzip",
    "brotli",
    "lz4",
    "none",
    "uncompressed",
}


class PyArrowMissingError(ImportError):
    """Raised when parquet IO is requested but pyarrow is not installed."""


def _import_pyarrow():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise PyArrowMissingError(_PYARROW_INSTALL) from exc
    return pa, pq


def _parquet_compression(details) -> str:
    """Parquet column codec (CIP-0015 phase 2). Default snappy."""
    compress = details.get("compress") if isinstance(details, dict) else None
    if compress is None:
        return "snappy"
    key = str(compress).lower()
    if key not in _PARQUET_COMPRESS:
        errmsg = f'Unknown parquet compress codec "{compress}".'
        log.error(errmsg)
        raise ValueError(errmsg)
    if key in {"none", "uncompressed"}:
        return "none"
    return key


def _cell_as_nested_list(value):
    """Python lists of floats/strings for Arrow list columns (not pickle)."""
    if value is None:
        return None
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, (list, tuple)):
        return [_cell_as_nested_list(item) for item in value]
    if isinstance(value, (np.floating, np.integer)):
        if pd.isna(value):
            return None
        return float(value) if isinstance(value, np.floating) else int(value)
    if isinstance(value, float) and pd.isna(value):
        return None
    return value


def _arrow_list_type(value, pa):
    """Infer Arrow list type for a sample cell, or None if not a list."""
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if not isinstance(value, (list, tuple)):
        return None
    if len(value) == 0:
        return None
    inner = value[0]
    if isinstance(inner, np.ndarray):
        inner = inner.tolist()
    if isinstance(inner, (list, tuple)):
        if inner and isinstance(inner[0], (int, float, np.floating, np.integer)):
            return pa.list_(pa.list_(pa.float32()))
        return None
    if isinstance(inner, (int, float, np.floating, np.integer)):
        return pa.list_(pa.float32())
    if isinstance(inner, str):
        return pa.list_(pa.string())
    return None


def _list_column_arrow_types(df, details, pa) -> dict:
    """Numeric/string list columns as Arrow lists, not object/pickle."""
    types = {}
    declared = details.get("list_columns") if isinstance(details, dict) else None
    if isinstance(declared, dict):
        for col in declared:
            if col in df.columns:
                types[col] = pa.list_(pa.float32())
    elif isinstance(declared, list):
        for col in declared:
            if col in df.columns:
                types[col] = pa.list_(pa.float32())
    for col in df.columns:
        if col in types:
            continue
        sample = df[col].dropna()
        if len(sample) == 0:
            continue
        inferred = _arrow_list_type(sample.iloc[0], pa)
        if inferred is not None:
            types[col] = inferred
    return types


_INT32_MAX = 2**31 - 1


def _float32_block(cell):
    """Numeric cell as a float32 ndarray, or None if it needs the slow path.

    The slow path (``_cell_as_nested_list``) turns NaN elements into nulls
    and keeps whatever Python scalars it is given, so anything that is not a
    plain numeric block without NaN is left to it.
    """
    try:
        block = np.asarray(cell)
    except ValueError:  # ragged nest: numpy >= 1.24 refuses
        return None
    if block.dtype.kind not in "fiu":
        return None
    block = block.astype(np.float32, copy=False)
    if np.isnan(block).any():
        return None
    return block


def _offsets_array(lengths, null_mask, pa):
    """Int32 Arrow offsets for ``lengths``; masked cells become null lists."""
    offsets = np.zeros(len(lengths) + 1, dtype=np.int64)
    np.cumsum(lengths, out=offsets[1:])
    if offsets[-1] > _INT32_MAX:
        return None
    mask = None
    if null_mask.any():
        mask = np.append(null_mask, False)
    return pa.array(offsets.astype(np.int32), mask=mask)


def _numeric_list_column_to_arrow(values, depth, pa):
    """``list<float32>`` (depth 1) or ``list<list<float32>>`` (depth 2) column.

    Built from numpy buffers rather than per-element Python conversion.
    Returns None when any cell does not qualify, so the caller can fall back
    to the general conversion with identical results.
    """
    n = len(values)
    null_mask = np.zeros(n, dtype=bool)
    cell_lengths = np.zeros(n, dtype=np.int64)
    flats = []
    row_lengths = []  # depth 2 only: one array per cell
    for i, cell in enumerate(values):
        if _is_missing_cell(cell):
            null_mask[i] = True
            continue
        if not isinstance(cell, (list, tuple, np.ndarray)):
            return None
        if len(cell) == 0:
            continue
        block = _float32_block(cell)
        if block is None and depth == 2:
            rows = [_float32_block(row) for row in cell]
            if any(r is None or r.ndim != 1 for r in rows):
                return None
            cell_lengths[i] = len(rows)
            row_lengths.append(np.fromiter((len(r) for r in rows), dtype=np.int64))
            flats.append(np.concatenate(rows))
            continue
        if block is None or block.ndim != depth:
            return None
        cell_lengths[i] = block.shape[0]
        flats.append(block.reshape(-1))
        if depth == 2:
            row_lengths.append(np.full(block.shape[0], block.shape[1], dtype=np.int64))
    flat = np.concatenate(flats) if flats else np.empty(0, dtype=np.float32)
    child = pa.array(flat, type=pa.float32())
    if depth == 2:
        lengths = (
            np.concatenate(row_lengths) if row_lengths else np.empty(0, dtype=np.int64)
        )
        offsets = _offsets_array(lengths, np.zeros(len(lengths), dtype=bool), pa)
        if offsets is None:
            return None
        child = pa.ListArray.from_arrays(offsets, child)
    offsets = _offsets_array(cell_lengths, null_mask, pa)
    if offsets is None:
        return None
    return pa.ListArray.from_arrays(offsets, child)


def _list_type_depth(arrow_type, pa):
    """1 or 2 for float32 list / list-of-list types, else 0."""
    if not pa.types.is_list(arrow_type):
        return 0
    inner = arrow_type.value_type
    if pa.types.is_float32(inner):
        return 1
    if pa.types.is_list(inner) and pa.types.is_float32(inner.value_type):
        return 2
    return 0


def _contains_float_list(arrow_type, pa) -> bool:
    """True when *arrow_type* is or contains a floating-point list (including inside structs)."""
    if _list_type_depth(arrow_type, pa):
        return True
    if pa.types.is_list(arrow_type) or pa.types.is_large_list(arrow_type):
        inner = arrow_type.value_type
        if pa.types.is_floating(inner):
            return True
        return _contains_float_list(inner, pa)
    if pa.types.is_struct(arrow_type):
        return any(
            _contains_float_list(arrow_type[i].type, pa)
            for i in range(arrow_type.num_fields)
        )
    return False


def _numeric_list_array(values, arrow_type, pa):
    """Fast-path numeric list column, falling back to the general conversion."""
    depth = _list_type_depth(arrow_type, pa)
    if depth:
        fast = _numeric_list_column_to_arrow(values, depth, pa)
        if fast is not None:
            return fast
    return pa.array([_cell_as_nested_list(v) for v in values], type=arrow_type)


def _dataframe_to_arrow_table(df, details, pa):
    """Build a pyarrow Table with list<float32> embedding columns."""
    frame = _as_pandas(df).copy()
    idx_name = frame.index.name
    if idx_name and idx_name not in frame.columns:
        frame = frame.reset_index()
    list_types = _list_column_arrow_types(frame, details, pa)
    declared = _declared_parquet_types(details, pa)
    arrays = []
    names = []
    for col in frame.columns:
        names.append(str(col))
        if col in declared:
            arrays.append(_declared_column_to_arrow(frame[col], declared[col], pa))
        elif col in list_types:
            arrays.append(
                _numeric_list_array(frame[col].tolist(), list_types[col], pa)
            )
        else:
            try:
                arrays.append(_object_column_to_arrow(frame[col], pa))
            except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
                raise ValueError(
                    f'Cannot write column "{col}" to parquet: {exc}. If the '
                    "column mixes types (for example integers and strings), "
                    "declare its type in the output details, e.g. "
                    f'dtypes: [{{field: {col}, type: str_type}}].'
                ) from exc
    return pa.Table.from_arrays(arrays, names=names)


_PARQUET_DTYPES = {
    "str_type": "string",
    "int_type": "int64",
    "float_type": "float64",
    "bool_type": "bool_",
}


def _declared_parquet_types(details, pa) -> dict:
    """Arrow types for columns declared under ``dtypes`` (same form as for csv reads)."""
    declared = {}
    entries = details.get("dtypes") if isinstance(details, dict) else None
    for entry in entries or []:
        name = entry.get("type")
        if name not in _PARQUET_DTYPES:
            raise ValueError(
                f'Unknown dtype "{name}" for field "{entry.get("field")}" in '
                f"parquet output; expected one of {sorted(_PARQUET_DTYPES)}."
            )
        declared[entry["field"]] = getattr(pa, _PARQUET_DTYPES[name])()
    return declared


def _declared_column_to_arrow(series, arrow_type, pa):
    """Cast a column to its declared type; ``str_type`` stringifies every present cell."""
    values = series.tolist()
    if pa.types.is_string(arrow_type):
        values = [None if _is_missing_cell(v) else str(v) for v in values]
    else:
        values = [None if _is_missing_cell(v) else v for v in values]
    try:
        return pa.array(values, type=arrow_type)
    except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
        raise ValueError(
            f'Cannot write column "{series.name}" to parquet as declared '
            f"type {arrow_type}: {exc}"
        ) from exc


def _json_cell_default(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    raise TypeError(
        f"Object of type {type(value).__name__} is not JSON serializable"
    )


def _is_missing_cell(value) -> bool:
    """True for a missing store cell (``None`` / ``pd.NA`` / ``NaN``)."""
    return is_missing_store_value(value)


def _store_frame(df):
    """Apply CIP-0023 store dtypes to a reader result when it is a frame."""
    if isinstance(df, pd.DataFrame):
        return to_store_dtypes(df)
    return df


def _object_column_to_arrow(series, pa):
    """Encode nested dict cells (Plotly specs) as JSON strings.

    ``pa.array`` on a Plotly figure dict fails with ArrowInvalid because
    ``data``/``frames`` are lists while ``layout`` is a mapping. Any dict cell
    triggers encoding, not only the first: a store read back from parquet
    holds JSON strings, and newly computed rows appended to it hold dicts.
    """
    values = series.tolist()
    if any(isinstance(v, dict) for v in values):
        encoded = []
        for value in values:
            if _is_missing_cell(value):
                encoded.append(None)
            elif isinstance(value, str):
                encoded.append(value)
            else:
                encoded.append(json.dumps(value, default=_json_cell_default))
        return pa.array(encoded, type=pa.string())
    return pa.array(series)


def _cell_from_arrow(value):
    """Normalise parquet list cells to Python lists of float/str."""
    if value is None:
        return None
    if isinstance(value, np.ndarray):
        if value.dtype == object:
            return [_cell_from_arrow(item) for item in value.tolist()]
        # A typed array: ``tolist`` already yields Python float / int / str
        # (nested lists for n-d arrays), which is what the per-element
        # conversion produced, at a fraction of the cost (CIP-001D).
        return value.tolist()
    if isinstance(value, (list, tuple)):
        return [_cell_from_arrow(item) for item in value]
    if isinstance(value, dict):
        return {key: _cell_from_arrow(item) for key, item in value.items()}
    if isinstance(value, (np.floating, float)):
        return float(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    return value


def _python_lists_from_parquet(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        sample = out[col].dropna()
        if len(sample) == 0:
            continue
        first = sample.iloc[0]
        if isinstance(first, (list, tuple, np.ndarray)):
            out[col] = [_cell_from_arrow(v) for v in out[col].tolist()]
    return out


def parquet_codec_from_file(filename: str) -> str | None:
    """Column codec from parquet metadata without loading the table."""
    _pa, pq = _import_pyarrow()
    meta = pq.read_metadata(filename)
    codecs = set()
    for i in range(meta.num_row_groups):
        group = meta.row_group(i)
        for j in range(group.num_columns):
            codecs.add(str(group.column(j).compression).lower())
    if not codecs:
        return None
    if len(codecs) == 1:
        return next(iter(codecs))
    return ",".join(sorted(codecs))


def multiline_str_representer(dumper, data):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


# Custom dumper that forces block scalars for multiline strings
class LynguineSafeDumper(yaml.SafeDumper):
    def choose_scalar_style(self):
        """Override to force block scalar style for multiline strings."""
        # Call parent to get initial style choice
        if self.event.style:
            self.event.style = self.event.style
        else:
            # Default from parent
            if (not self.simple_key_context and
                (self.flow_level and self.event.value in '[]{}:,')):
                self.event.style = "'"
            
        # Force block literal style for multiline strings
        if '\n' in self.event.value and self.event.style == '|':
            # Keep the block scalar style that was requested
            return self.event.style
        
        return super().choose_scalar_style()

# Register the representer with our custom dumper
LynguineSafeDumper.add_representer(str, multiline_str_representer)

# class EnvTag(yaml.YAMLObject):
#     yaml_tag = u'!ENV'

#     def __init__(self, env_var):
#         self.env_var = env_var

#     def __repr__(self):
#         v = os.environ.get(self.env_var) or ''
#         return 'EnvTag({}, contains={})'.format(self.env_var, v)

#     @classmethod
#     def from_yaml(cls, loader, node):
#         return EnvTag(node.value)

#     @classmethod
#     def to_yaml(cls, dumper, data):
#         value = dumper.represent_scalar(cls.yaml_tag, data.env_var)
#         if '\n' in value:
#             # Use the '|' style for multi-line strings
#             return dumper.represent_scalar(cls.yaml_tag, value, style="|")
#         else:
#             return dumper.represent_scalar(cls.yaml_tag, value)
#         return value


# Required for safe_load
# yaml.SafeLoader.add_constructor('!ENV', EnvTag.from_yaml)
# Required for safe_dump
# yaml.SafeDumper.add_multi_representer(EnvTag, EnvTag.to_yaml)

bibtex_sort_by = ["author", "year", "title"]
bibtex_column_order = [
    "ENTRYTYPE",
    "ID",
    "title",
    "author",
    "editor",
    "abstract",
    "year",
    "journal",
    "booktitle",
    "volume",
    "issue",
    "pages",
    "publisher",
    "address",
    "doi",
    "url",
    "note",
]


def str_type():
    return str


def bool_type():
    return pd.BooleanDtype()


def int_type():
    return pd.Int32Dtype()


def float_type():
    return pd.Float64Dtype()


def extract_dtypes(details):
    """
    Extract dtypes from directory.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The dtypes.
    :rtype: dict
    """
    dtypes = {}
    if "dtypes" in details:
        if details["dtypes"] is not None:
            for dtype in details["dtypes"]:
                dtypes[dtype["field"]] = globals()[dtype["type"]]()
    return dtypes


def extract_sheet(details, gsheet=True):
    """
    Extract the sheet name from details

    :param details: The details of the file to be read.
    :type details: dict
    :param gsheet: Whether to use gspread_pandas.
    :type gsheet: bool
    """
    if "sheet" in details:
        return details["sheet"]
    else:
        if gsheet:
            return 0
        else:
            return None


def _get_google_sheets_config(details):
    """
    Get Google Sheets configuration using secure credential management.
    
    This function retrieves Google Sheets credentials securely, falling back
    to the legacy context-based approach if secure credentials are not available.
    
    :param details: The details dictionary that may contain credential references
    :type details: dict
    :return: Configuration dictionary for gspread_pandas
    :rtype: dict
    :raises ValueError: If credentials cannot be retrieved
    """
    gconfig = {}
    
    # Try secure credential management first
    if SECURE_CREDENTIALS_AVAILABLE:
        try:
            # Get access controller for authorization
            access_controller = get_access_controller()
            
            # Determine which credential to use
            credential_key = None
            if "credential" in details:
                # Explicit credential reference in details
                credential_key = details["credential"]
            elif "google_oauth" in ctxt:
                # Check if context has a credential reference
                oauth_config = ctxt["google_oauth"]
                if isinstance(oauth_config, str) and oauth_config.startswith("${credential:"):
                    # Extract credential key from reference
                    credential_key = oauth_config[13:-1]  # Remove ${credential: and }
            else:
                # Default credential keys
                credential_key = "google_sheets_oauth"
            
            if credential_key:
                # Authorize access
                try:
                    access_controller.authorize_access(
                        credential_key=credential_key,
                        operation=AccessLevel.READ,
                        context="google_sheets_read"
                    )
                except (AccessDeniedError, RateLimitError):
                    log.error(
                        "Access denied for Google Sheets credential "
                        f"{redact_credential_identifier(credential_key)}"
                    )
                    raise ValueError("Failed to authorize credential access")
                
                # Get credential from manager
                credential_manager = get_credential_manager()
                try:
                    credential = credential_manager.get_credential(
                        credential_key,
                        credential_type="google_oauth"
                    )
                    
                    if credential and "value" in credential:
                        cred_value = credential["value"]
                        if isinstance(cred_value, dict):
                            # Expand environment variables in credential values
                            for key, val in cred_value.items():
                                if isinstance(val, str):
                                    gconfig[key] = os.path.expandvars(val)
                                else:
                                    gconfig[key] = val
                            
                            log.debug("Using secure credential management for Google Sheets")
                            return gconfig
                except CredentialNotFoundError:
                    safe_credential_key = redact_credential_identifier(credential_key)
                    log.warning(
                        f"Credential '{safe_credential_key}' not found in secure storage, "
                        "falling back to context-based credentials"
                    )
                except CredentialValidationError as e:
                    log.warning(
                        f"Credential validation failed: {e}, "
                        "falling back to context-based credentials"
                    )
        except Exception as e:
            log.warning(
                f"Error using secure credential management: {e}, "
                "falling back to context-based credentials"
            )
    
    # Fallback to legacy context-based approach
    if "google_oauth" in ctxt:
        log.debug("Using legacy context-based credentials for Google Sheets")
        for key, val in ctxt["google_oauth"].items():
            if isinstance(val, str):
                gconfig[key] = os.path.expandvars(val)
            else:
                gconfig[key] = val
        return gconfig
    elif "gspread_pandas" in ctxt:
        log.debug("Using legacy gspread_pandas context-based credentials")
        for key, val in ctxt["gspread_pandas"].items():
            if isinstance(val, str):
                gconfig[key] = os.path.expandvars(val)
            else:
                gconfig[key] = val
        return gconfig
    else:
        errmsg = (
            "No Google Sheets credentials found. "
            "Configure credentials using secure credential management or "
            "add 'google_oauth' to your context configuration."
        )
        log.error(errmsg)
        raise ValueError(errmsg)


def read_json(details):
    """
    Read data from a json file.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    filename = extract_full_filename(details)
    data = read_json_file(filename, **_compress_kwargs(details, write=False))
    return _store_frame(pd.DataFrame(data))


def write_json(df, details):
    """
    Write data to a json file.

    :param df: The data to be written.

    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = extract_full_filename(details)
    write_json_file(df.to_dict("records"), filename, **_compress_kwargs(details))


def _dig_mapping_path(mapping, path):
    """Return ``mapping`` value at a dotted path, or ``None`` if missing."""
    current = mapping
    for part in str(path).split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _project_yaml_document_fields(data, fields):
    """Project a YAML document mapping to flat columns for constants use.

    ``fields`` entries may be:

    - a string top-level key or dotted path (``ghub.repository``);
    - a mapping with ``field`` and either ``path`` (dotted dig) or
      ``liquid`` (template rendered against the document as context).
    """
    if not isinstance(fields, list):
        raise ValueError(
            f'"fields" for yaml document projection must be a list, got {type(fields).__name__}.'
        )

    projected = {}
    liquid_env = None
    for entry in fields:
        if isinstance(entry, str):
            if "." in entry:
                projected[entry] = _dig_mapping_path(data, entry)
            else:
                projected[entry] = data.get(entry)
            continue
        if isinstance(entry, dict):
            if "field" not in entry:
                raise ValueError(
                    'Each mapping in yaml "fields" must include a "field" name.'
                )
            name = entry["field"]
            if "liquid" in entry:
                if liquid_env is None:
                    import liquid as lq

                    liquid_env = lq.Environment(tolerance=lq.Mode.LAX)
                projected[name] = liquid_env.from_string(entry["liquid"]).render(**data)
            elif "path" in entry:
                projected[name] = _dig_mapping_path(data, entry["path"])
            else:
                projected[name] = data.get(name)
            continue
        raise ValueError(
            f'Unsupported yaml "fields" entry type {type(entry).__name__}; '
            "expected str or mapping."
        )
    return projected


def _yaml_mapping_to_frame(data, details):
    """Load a YAML mapping as a single-row DataFrame (constants / parameters)."""
    if "fields" in details and details["fields"] is not None:
        data = _project_yaml_document_fields(data, details["fields"])

    if all(not isinstance(v, (list, dict)) for v in data.values()):
        index_name = details.get("index", "value")
        return _store_frame(pd.DataFrame(data, index=[index_name]))

    # Nested values remain as cell objects (same pattern as read_markdown).
    return _store_frame(pd.DataFrame([data]))


def read_yaml(details):
    """
    Read data from a yaml file.

    A top-level YAML mapping is always treated as a **single-row** table
    (constants / parameters). All-scalar maps keep an explicit index
    (default ``value``). Maps with nested dict/list values become one row
    with those values as cell objects, matching ``read_markdown``.

    Optional ``fields`` projects the document before the row is formed
    (top-level keys, dotted paths, or ``field`` + ``path`` / ``liquid``).

    A YAML sequence of mappings remains a multi-row table.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    :raises ValueError: If the document is neither a mapping nor a sequence.
    """
    filename = extract_full_filename(details)
    data = read_yaml_file(filename, **_compress_kwargs(details, write=False))

    if isinstance(data, dict):
        return _yaml_mapping_to_frame(data, details)

    if isinstance(data, list):
        return _store_frame(pd.DataFrame(data))

    raise ValueError(
        f'YAML file "{filename}" must contain a mapping or a sequence of '
        f"mappings for tabular load; got {type(data).__name__}."
    )

def read_markdown(details):
    """
    Read data from a markdown file.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    filename = extract_full_filename(details)
    data = read_markdown_file(filename)
    return _store_frame(pd.DataFrame([data]))

def write_markdown(df, details):
    """
    Write data to a markdown file.

    :param df: The data to be written.
    :type df: pandas.DataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = extract_full_filename(details)
    data_dict = df.to_dict("records")

    # Remove all the nan and missing values from the dictionary.
    for num, entry in enumerate(data_dict):
        data_dict[num] = remove_nan(entry)

    write_markdown_file(data_dict, filename)

def write_yaml(df, details):
    """
    Write data to a yaml file.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = extract_full_filename(details)
    data_dict = df.to_dict("records")

    keep_nulls = bool(details.get("keep_nulls"))
    for num, entry in enumerate(data_dict):
        if keep_nulls:
            cleaned = {}
            for key, val in entry.items():
                if isinstance(val, float) and pd.isna(val):
                    cleaned[key] = None
                else:
                    cleaned[key] = val
            data_dict[num] = cleaned
        else:
            data_dict[num] = remove_nan(entry)
    write_yaml_file(data_dict, filename, **_compress_kwargs(details))


def read_bibtex(details):
    """
    Read data from a bibtex file.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    filename = extract_full_filename(details)
    data = read_bibtex_file(filename)

    return (
        _store_frame(
            reorder_dataframe(pd.DataFrame(data), bibtex_column_order)
            .sort_values(by=bibtex_sort_by)
            .reset_index(drop=True)
        ),
        details,
    )


def write_bibtex(df, details):
    """
    Write data to a bibtex file.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = extract_full_filename(details)
    data_dict = df.to_dict("records")

    # Remove all the nan and missing values from the dictionary.
    for num, entry in enumerate(data_dict):
        data_dict[num] = remove_nan(entry)

    write_bibtex_file(data_dict, filename)


def _relative_posix(path, directory):
    """Return ``path`` relative to ``directory`` with POSIX separators."""
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(directory))
    return rel.replace("\\", "/")


def _store_path_fields(filename, source_directory=None):
    """Return ``(root, directory, basename)`` for directory-source store_fields.

    When ``source_directory`` is the glob root, the directory field is
    relative to that root even if cwd is a child view (CIP-0018 inherit
    bind). ``extract_root_directory`` uses cwd as a prefix and otherwise
    keeps only the last path component, which truncated catalog
    ``configPath`` values and 404'd listing links.
    """
    split_path = os.path.split(filename)
    if source_directory:
        rel = _relative_posix(split_path[0], source_directory)
        if rel in (".", ""):
            rel = "."
        root = sub_path_environment(os.path.realpath(source_directory))
        return root, rel, split_path[1]
    root, direc = extract_root_directory(split_path[0])
    return root, direc, split_path[1]


def _matches_exclude(rel_posix, patterns):
    """True if a POSIX-relative path matches any directory-source exclude glob.

    ``prefix/**`` matches ``prefix`` itself and every descendant. Other
    patterns use ``fnmatch`` against the relative path (and the basename).
    """
    rel = (rel_posix or "").lstrip("./")
    if not rel or rel == ".":
        return False
    for raw in patterns or []:
        if raw is None:
            continue
        pat = str(raw).replace("\\", "/")
        if not pat:
            continue
        if pat.endswith("/**"):
            prefix = pat[:-3].rstrip("/")
            if prefix == "":
                return True
            if rel == prefix or rel.startswith(prefix + "/"):
                return True
            continue
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(os.path.basename(rel), pat):
            return True
    return False


def read_directory(
    details,
    filereader=None,
    filereader_args={},
    default_glob="*",
    source=None,
    batch_reader=None,
):
    """
    Read data from a directory of files.

    Opt-in ``recursive: true`` on a source entry (or on ``details``) enables
    ``glob.glob(..., recursive=True)`` so patterns such as ``**/*.yml`` walk
    nested trees. Default is non-recursive; ``**`` is only meaningful when
    ``recursive`` is true (CIP-000F).

    Opt-in ``fields`` on a source entry (or on ``details``) projects each
    mapping-valued file to the listed top-level keys before normalize
    (CIP-000F). Absent ``fields`` keeps full-document behaviour.

    ``include_start_directory`` (source entry or ``details``, default
    ``True``) controls whether matches whose immediate parent is the source
    ``directory`` itself are kept. Set ``False`` for descendants-only
    discovery (e.g. nested ``**/_referia.yml`` without the file in ``.``).

    Opt-in ``payload_field`` (source entry or ``details``) wraps a file whose
    top level is a list as ``{payload_field: list}``, giving one row per file
    with a list cell that ``explode`` can consume (CIP-0036).

    ``columns`` on a source entry is read only when ``batch_reader`` is given,
    and is passed to that reader as a column projection (CIP-0037). It is
    never taken from ``details``: a store's top-level ``columns`` already
    declares columns that finalisation creates when missing, and the
    Interface appends mapped names to it. The other directory readers ignore
    ``columns``.

    Opt-in ``exclude`` (source entry or ``details``, list of glob strings)
    drops matches whose path relative to the source directory matches any
    pattern after glob / regexp / ``include_start_directory`` (CIP-0018).
    ``today/**`` omits that directory and everything under it. Absent or
    empty ``exclude`` keeps today's match set.

    :param details: The details of the directory to be read.
    :type details: dict
    :param filereader: The function to be used to read the file.
    :type filereader: function
    :param filereader_args: The arguments to be passed to the filereader.
    :type filereader_args: dict
    :param default_glob: The default glob to be used if none is specified.
    :type default_glob: str
    :param source: The source information for the data.
    :type source: dict
    :param batch_reader: Optional replacement for ``read_files``. Called as
        ``batch_reader(filelist, store_fields, source_directory=..., columns=...)``
        once per source entry and returns a frame (CIP-0037).
    :type batch_reader: function or None
    :raises ValueError: if the same filename is specified multiple times.
    """
    # Batches of (confined paths, fields, directory, payload_field, columns)
    # so per-source options apply.
    batches = []
    if "source" in details:
        sources = details["source"]
        if type(sources) is not list:
            sources = [sources]

        for source in sources:
            if "glob" in source:
                glob_text = source["glob"]
            else:
                glob_text = default_glob

            if "directory" in source:
                directory = os.path.expandvars(source["directory"])
                # Make relative paths relative to base_directory if specified
                if not os.path.isabs(directory) and "base_directory" in details:
                    directory = os.path.join(details["base_directory"], directory)
                directory = confine_configured_path(directory, details)
            else:
                directory = "."
            # Source entry wins; else top-level details; default false.
            recursive = bool(source.get("recursive", details.get("recursive", False)))
            include_start_directory = source.get(
                "include_start_directory",
                details.get("include_start_directory", True),
            )
            if "fields" in source:
                fields = source["fields"]
            else:
                fields = details.get("fields")
            payload_field = source.get("payload_field", details.get("payload_field"))
            columns = source.get("columns")
            globname = os.path.join(
                directory,
                glob_text,
            )
            # glob.glob already returns paths that include the directory prefix;
            # do not rejoin directory onto matches (relative dirs double-joined).
            newfiles = glob.glob(globname, recursive=recursive)
            log.debug(
                f'Reading directory "{globname}" recursive={recursive} '
                f"include_start_directory={include_start_directory} "
                f"matches={len(newfiles)}"
            )
            if len(newfiles) == 0:
                log.warning(f'No files match "{globname}"')
            if "regexp" in source:
                regexp = source["regexp"]
                addfiles = [
                    filename
                    for filename in newfiles
                    if re.match(regexp, os.path.basename(filename))
                ]
                if len(addfiles) == 0:
                    log.warning(f'No files match "regexp"')
            else:
                addfiles = newfiles
            if include_start_directory is False:
                start_dir = os.path.realpath(directory)
                addfiles = [
                    filename
                    for filename in addfiles
                    if os.path.realpath(os.path.dirname(filename)) != start_dir
                ]
            exclude = source.get("exclude", details.get("exclude", []))
            if exclude in (None, False):
                exclude = []
            elif isinstance(exclude, str):
                exclude = [exclude]
            if exclude:
                kept = []
                dropped = 0
                for filename in addfiles:
                    rel = _relative_posix(filename, directory)
                    if _matches_exclude(rel, exclude):
                        dropped += 1
                        continue
                    kept.append(filename)
                addfiles = kept
                log.debug(
                    f"exclude={list(exclude)} dropped={dropped} kept={len(addfiles)}"
                )
            if addfiles:
                confined = [
                    confine_configured_path(filename, details)
                    for filename in addfiles
                ]
                batches.append((confined, fields, directory, payload_field, columns))
        if len(batches) == 0:
            log.warning(f'No files in "{sources}".')
    else:
        log.warning(f'No source in "{details}".')

    all_files = [
        filename
        for files, _fields, _directory, _payload_field, _columns in batches
        for filename in files
    ]
    if len(all_files) != len(set(all_files)):
        errmsg = "There are repeated files listed in the file list."
        log.error(errmsg)
        raise ValueError(errmsg)

    frames = []
    for filelist, fields, directory, payload_field, columns in batches:
        if batch_reader is not None:
            frames.append(
                batch_reader(
                    filelist,
                    details["store_fields"],
                    source_directory=directory,
                    columns=columns,
                )
            )
            continue
        frames.append(
            read_files(
                filelist,
                details["store_fields"],
                filereader,
                filereader_args,
                fields=fields,
                source_directory=directory,
                payload_field=payload_field,
            )
        )
    if not frames:
        return pd.DataFrame()
    if len(frames) == 1:
        return _store_frame(frames[0])
    return _store_frame(pd.concat(frames, ignore_index=True))


def read_list(filelist):
    """
    Read from a list of files.

    Trusted-caller API: entries in ``filelist`` are not confined here.
    Directory-glob flow paths confine before calling ``read_files``.

    :param filelist: The list of files to be read.
    :type filelist: list
    :return: The data read from the files.
    :rtype: pandas.DataFrame
    """
    return read_files(filelist)


def _project_mapping_fields(payload, fields, filename):
    """Keep only listed top-level keys from a mapping-valued file payload.

    Non-mapping payloads warn and become nulls for each listed field so
    path ``store_fields`` can still be attached without crashing (CIP-000F).
    """
    if not isinstance(payload, dict):
        log.warning(
            f'Fields projection for "{filename}" received '
            f"{type(payload).__name__}, not a mapping; listed fields will be null."
        )
        return {key: None for key in fields}
    return {key: payload.get(key) for key in fields}


def _wrap_list_payload(payload, payload_field, filename):
    """Wrap a list-valued file payload as ``{payload_field: payload}`` (CIP-0036).

    Mapping payloads are returned unchanged. A list without ``payload_field``,
    and any other payload type, raises ``ValueError`` naming the file.
    """
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, list):
        if not payload_field:
            raise ValueError(
                f'File "{filename}" holds a list; set payload_field on the source '
                "to name the column that will hold it."
            )
        return {payload_field: payload}
    raise ValueError(
        f'File "{filename}" holds a {type(payload).__name__}, not a mapping'
        + (" or a list." if payload_field else ".")
    )


def read_files(
    filelist,
    store_fields=None,
    filereader=None,
    filereader_args=None,
    fields=None,
    source_directory=None,
    payload_field=None,
):
    """
    Read files from a given list.

    Trusted-caller API: this function does not apply ``allowed_roots``.
    Callers that have configuration or request-derived names must confine
    each path first (CIP-000A).

    When ``fields`` is set, each mapping-valued payload is reduced to those
    top-level keys before path ``store_fields`` are appended (CIP-000F).

    :param filelist: The list of files to be read.
    :type filelist: list
    :param store_fields: The fields to be stored in the data.
    :type store_fields: dict
    :param filereader: The function to be used to read the file.
    :type filereader: function
    :param filereader_args: The arguments to be passed to the filereader.
    :type filereader_args: dict
    :param fields: Optional list of top-level keys to keep from each mapping.
    :type fields: list or None
    :param source_directory: Glob root used to compute ``sourceDirectory``
        relative to the catalog, not cwd (CIP-0018).
    :type source_directory: str or None
    :param payload_field: Column that holds a list-valued file payload; the list
        is wrapped as ``{payload_field: list}`` before ``fields`` projection and
        path stamping (CIP-0036).
    :type payload_field: str or None
    :return: The data read from the files.
    :rtype: pandas.DataFrame
    """
    if store_fields is not None:
        directory_field = store_fields["directory"]
        filename_field = store_fields["filename"]
        root_field = store_fields["root"]
    else:
        directory_field = "sourceDirectory"
        filename_field = "sourceFile"
        root_field = "sourceRoot"

    if len(filelist) != len(set(filelist)):
        errmsg = "There are repeated files listed in the file list."
        log.error(errmsg)
        raise ValueError(errmsg)
    filelist = sorted(filelist)
    data = []
    for filename in filelist:
        if not os.path.exists(filename):
            log.warning(f'File "{filename}" is not a file or a directory.')
        # Determine reader for each file (use provided filereader or detect from file type)
        if filereader is None:
            typ = extract_file_type(filename)
            current_reader = default_file_reader(typ)
        else:
            current_reader = filereader
        if filereader_args is None:
            payload = current_reader(filename)
        else:
            payload = current_reader(filename, **filereader_args)
        if payload_field is not None or isinstance(payload, list):
            payload = _wrap_list_payload(payload, payload_field, filename)
        if fields is not None:
            payload = _project_mapping_fields(payload, fields, filename)
        data.append(payload)

        # Add the root location, directory and filename to the data.
        root, direc, basename = _store_path_fields(filename, source_directory)
        if root_field in data[-1]:
            raise ValueError(
                f'The field "{root_field}" is already in the data and is registered for setting as the root field.'
            )
        data[-1][root_field] = root
        if directory_field in data[-1]:
            raise ValueError(
                f'The field "{directory_field}" is already in the data and is registered for setting as the directory field.'
            )
        data[-1][directory_field] = direc
        if filename_field in data[-1]:
            raise ValueError(
                f'The field "{filename_field}" is already in the data and is registered for setting as the filename field.'
            )
        data[-1][filename_field] = basename
    return _store_frame(pd.json_normalize(data))


def read_parquet_files(
    filelist, store_fields=None, source_directory=None, columns=None, narrow=None
):
    """Read Parquet files as rows, stamped with their path fields (CIP-0037).

    Every row of every file becomes a row of the result, in sorted path order,
    with the root, directory and filename fields appended exactly as
    :func:`read_files` does for text files. A one-row file gives one row.

    ``columns`` projects each file at read time, so unread columns are not
    decoded. A name that a file does not have raises ``ValueError`` naming the
    file. Cells are kept as ``pyarrow`` converts them: array cells stay
    ``numpy`` arrays (``type: parquet`` converts them to lists), and the
    frames are concatenated rather than passed through ``pd.json_normalize``,
    which would flatten nested values.

    Trusted-caller API: this function does not apply ``allowed_roots``;
    :func:`read_directory` confines each path first (CIP-000A).

    :param filelist: The Parquet files to be read.
    :type filelist: list
    :param store_fields: Names of the ``root``, ``directory`` and ``filename``
        fields to append. When ``None`` they are ``sourceRoot`` /
        ``sourceDirectory`` / ``sourceFile``, as for :func:`read_files`.
        :func:`read_parquet_directory` passes the same ``store_fields`` as the
        other directory readers, so its filename field defaults to
        ``sourceFilename`` and follows a ``store_fields`` override.
    :type store_fields: dict or None
    :param source_directory: Glob root used to compute the directory field
        (CIP-0018).
    :type source_directory: str or None
    :param columns: Optional list of column names to read from each file.
    :type columns: list or None
    :param narrow: Optional callable taking a file's column names (after
        ``columns``) and returning those to read; names it drops are never
        decoded. :func:`read_parquet_directory` passes one under
        ``projection: partial`` (CIP-0033).
    :type narrow: callable or None
    :return: The rows of every file.
    :rtype: pandas.DataFrame
    :raises ValueError: For duplicate files, a malformed ``columns``, a column
        a file lacks, or a column that collides with a path field.
    """
    _pa, pq = _import_pyarrow()
    if store_fields is not None:
        directory_field = store_fields["directory"]
        filename_field = store_fields["filename"]
        root_field = store_fields["root"]
    else:
        directory_field = "sourceDirectory"
        filename_field = "sourceFile"
        root_field = "sourceRoot"
    path_fields = (root_field, directory_field, filename_field)

    if len(filelist) != len(set(filelist)):
        errmsg = "There are repeated files listed in the file list."
        log.error(errmsg)
        raise ValueError(errmsg)
    if columns is not None:
        if isinstance(columns, str) or not all(isinstance(c, str) for c in columns):
            raise ValueError(
                f"columns must be a list of column names, got {columns!r}."
            )
        columns = list(columns)
        for field in path_fields:
            if field in columns:
                raise ValueError(
                    f'The field "{field}" is already in the data and is registered '
                    "for setting as a source path field."
                )

    frames = []
    for filename in sorted(filelist):
        available = pq.ParquetFile(filename).schema_arrow.names
        if columns is not None:
            for name in columns:
                if name not in available:
                    raise ValueError(
                        f'Parquet file "{filename}" has no column "{name}"; '
                        f"its columns are {list(available)}."
                    )
        read_columns = columns
        if narrow is not None:
            read_columns = narrow(list(available) if columns is None else columns)
        if columns is None:
            for field in path_fields:
                if field in (available if read_columns is None else read_columns):
                    raise ValueError(
                        f'The field "{field}" is already in the data and is registered '
                        "for setting as a source path field."
                    )
        log.debug(
            f'Reading parquet file "{filename}"'
            + (f" columns={read_columns}" if read_columns is not None else "")
        )
        frame = pq.read_table(filename, columns=read_columns).to_pandas()
        root, direc, basename = _store_path_fields(filename, source_directory)
        frame[root_field] = root
        frame[directory_field] = direc
        frame[filename_field] = basename
        frames.append(frame)
    if not frames:
        return pd.DataFrame()
    return _store_frame(pd.concat(frames, ignore_index=True))


def read_parquet_directory(details):
    """Read every Parquet file under the ``source`` entries as rows (CIP-0037).

    Takes the same ``source`` entries as the other directory readers
    (``directory``, ``glob``, ``recursive``, ``regexp``, ``exclude``,
    ``include_start_directory``); ``glob`` defaults to ``*.parquet``. An
    optional ``columns`` list on a source entry projects that entry's files at
    read time. Top-level ``columns`` keeps its usual meaning (columns to
    create when missing) and is not a projection. Read-only; use
    ``type: parquet`` to write.

    Under ``projection: partial`` (CIP-0033), ``select_columns`` or
    ``ignore_columns`` on ``details`` further narrows each file at read time;
    names a file lacks are skipped, and the path fields are always kept.
    """
    details = update_store_fields(details)
    globname = details.get("glob")
    if globname is None or globname == "":
        globname = "*.parquet"
    batch_reader = read_parquet_files
    partial = _partial_projection(details)
    if partial is not None:
        extra = _rename_keys(details)
        batch_reader = functools.partial(
            read_parquet_files, narrow=lambda names: partial.narrow(names, extra)
        )
    return read_directory(
        details=details,
        default_glob=globname,
        source=details.get("source"),
        batch_reader=batch_reader,
    )


def write_directory(df, details, filewriter=None, filewriter_args={}):
    """
    Write scoring data to a directory of files.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    :param filewriter: The function to be used to write the file.
    :type filewriter: function
    :param filewriter_args: The arguments to be passed to the filewriter.
    :type filewriter_args: dict
    :raises ValueError: if the same filename is specified multiple times.
    """
    filename_field = details["store_fields"]["filename"]
    directory_field = details["store_fields"]["directory"]
    root_field = details["store_fields"]["root"]

    filenames = []
    # Check that none of the filenames are the same.
    for index, row in df.iterrows():
        # Don't write a file that contains only nulls
        if not row.isnull().values.all():
            directoryname = os.path.expandvars(
                os.path.join(
                    row[root_field],
                    row[directory_field],
                )
            )
            # Make relative paths relative to base_directory if specified
            if not os.path.isabs(directoryname) and "base_directory" in details:
                directoryname = os.path.join(details["base_directory"], directoryname)

            fullfilename = confine_configured_path(
                os.path.join(directoryname, row[filename_field]), details
            )
            directoryname = os.path.dirname(fullfilename)
            if not os.path.exists(directoryname):
                os.makedirs(directoryname)
            if fullfilename in filenames:
                raise ValueError(
                    'The specified filed name "{fullfilename}" has already been used for a different row of the data.'
                )
            filenames.append(fullfilename)
            if filewriter is None:
                typ = extract_file_type(fullfilename)
                filewriter = default_file_writer(typ)

            row_dict = row.to_dict()
            row_dict = remove_nan(row_dict)
            # Don't save the file information because that's situational.
            del row_dict[filename_field]
            del row_dict[root_field]
            del row_dict[directory_field]
            if filewriter_args is None:
                filewriter(row_dict, fullfilename)
            else:
                filewriter(row_dict, fullfilename, **filewriter_args)


def read_json_file(filename, compress=None):
    """
    Read a json file and return a python dictionary.

    Trusted-caller I/O: does not confine ``filename``. Configured or
    untrusted names must go through ``extract_full_filename`` first (CIP-000A).

    :param filename: The filename of the json file.
    :type filename: str
    :param compress: Optional ``gzip``; suffix ``.json.gz`` also selects gzip.
    :return: The data read from the file.
    :rtype: dict
    """
    _raise_if_undeclared_gzip(filename, compress)
    with open_text_store(filename, "r", compress=compress) as stream:
        try:
            log.debug(f'Reading json file "{filename}"')
            data = json.load(stream)
        except json.JSONDecodeError as vis:
            log.warning(vis)
            data = {}
    return data


def write_json_file(data, filename, compress=None, compress_level=6):
    """Write a json file from a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).
    """
    with open_text_store(
        filename, "w", compress=compress, compress_level=compress_level
    ) as stream:
        try:
            log.debug(f'Writing json file "{filename}".')
            json.dump(data, stream)
        except json.JSONDecodeError as vis:
            log.warning(vis)


def read_txt_file(filename):
    """Read a text file and return a dictionary with the content.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).
    """
    with open(filename, 'r') as f:
        content = f.read()
    return {"content": content}


def default_file_reader(typ):
    """
    Return the default file reader for a given type.

    :param typ: The type of file to be read.
    :type typ: str
    :return: The default file reader.
    :rtype: function
    :raises ValueError: if the type is not recognised.
    """
    if typ == "markdown":
        return read_markdown_file
    if typ == "yaml":
        return read_yaml_file
    if typ == "json":
        return read_json_file
    if typ == "bibtex":
        return read_bibtex_file
    if typ == "docx":
        return read_docx_file
    if typ == "txt":
        return read_txt_file
    raise ValueError(f'Unrecognised type of file "{typ}".')

def default_file_writer(typ):
    """
    Return the default file writer for a given type.

    :param typ: The type of file to be written.
    :type typ: str
    :return: The default file writer.
    :rtype: function
    :raises ValueError: if the type is not recognised.
    """
    if typ == "markdown":
        return write_markdown_file
    if typ == "yaml":
        return write_yaml_file
    if typ == "json":
        return write_json_file
    if typ == "bibtex":
        return write_bibtex_file
    if typ == "docx":
        return write_docx_file
    raise ValueError(f'Unrecognised type of file "{typ}".')


def read_file(filename):
    """ "Attempt to read the file given the extention."""
    typ = extract_file_type(filename)
    return default_file_reader(typ)(filename)


_MARKDOWN_YAML_EXTS = {".md", ".markdown", ".mmd"}


def is_markdown_yaml_path(filename):
    """True when ``filename`` is a markdown file used as a YAML store."""
    root, ext = os.path.splitext(str(filename or ""))
    if ext.lower() == ".gz":
        _, ext = os.path.splitext(root)
    return ext.lower() in _MARKDOWN_YAML_EXTS


def _pop_markdown_body(data):
    """Take the document body from ``content`` (or legacy ``contents``)."""
    body = ""
    write_data = dict(data)
    if "content" in write_data:
        body = write_data.pop("content")
        write_data.pop("contents", None)
    elif "contents" in write_data:
        body = write_data.pop("contents")
    if pd.isna(body):
        body = ""
    return write_data, body


def read_yaml_file(filename, compress=None):
    """Read a yaml file and return a python dictionary.

    Trusted-caller I/O: does not confine ``filename``. Configured or
    untrusted names must go through ``extract_full_filename`` first (CIP-000A).
    ``.yml.gz`` is gzip YAML (CIP-0015); a ``.yml`` file whose bytes are
    gzip is an error (no magic-byte decode).

    A ``.md`` / ``.markdown`` path is YAML frontmatter plus a body. The
    body is stored as ``content`` so the file is a YAML mapping with one
    extra field, not a second document that ``safe_load`` would drop.
    """
    _raise_if_undeclared_gzip(filename, compress)
    if is_markdown_yaml_path(filename) and not compress:
        return _read_yaml_markdown(filename)
    with open_text_store(filename, "r", compress=compress) as stream:
        try:
            log.debug(f'Reading yaml file "{filename}"')
            data = safe_load_yaml(stream)
        except yaml.YAMLError as exc:
            log.warning(exc)
            data = {}
    return data


def _read_yaml_markdown(filename):
    """Load markdown frontmatter as a YAML mapping; body → ``content``."""
    with open(filename, "r") as stream:
        try:
            log.debug(f'Reading yaml markdown file "{filename}"')
            post = frontmatter.load(stream)
        except yaml.YAMLError as exc:
            log.warning(exc)
            return {}
    meta = post.metadata
    if not isinstance(meta, dict):
        return meta
    data = dict(meta)
    if "content" not in data:
        data["content"] = post.content or ""
    data.pop("contents", None)
    return data


def read_bibtex_file(filename):
    """
    Read a bibtex file and return a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).

    :param filename: The filename of the bibtex file.
    :type filename: str
    :return: The data read from the file.
    :rtype: dict
    """
    parser = bp.bparser.BibTexParser()
    parser.ignore_nonstandard_types = False
    parser.homogenize_fields = False
    parser.common_strings = False
    with open(filename, "r") as stream:
        log.debug(f'Reading bibtex file "{filename}"')
        data = bp.load(stream, parser)
    return reorder_dictionary(data.entries, bibtex_column_order)


def yaml_prep(data):
    """
    Prepare any fields for writing in yaml

    :param data: The data to be prepared.
    :type data: dict
    :return: The prepared data.
    :rtype: dict
    """
    writedata = data.copy()
    if type(writedata) is list:
        for num, el in enumerate(writedata):
            writedata[num] = yaml_prep(el)
        return writedata

    for key, item in writedata.items():
        # numpy parses strings as dtype specs, so "08…" (e.g. a sha256) raises.
        if isinstance(item, (str, bytes)):
            continue
        if pd.api.types.is_datetime64_dtype(item) or type(item) is pd.Timestamp:
            writedata[key] = item.strftime("%Y-%m-%d %H:%M:%S.%f")
    return writedata


def write_bibtex_file(data, filename):
    """
    Write a bibtex file from a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the bibtex file.
    :type filename: str
    """

    # Ensure that the data ID entries are unique
    ids = []
    for entry in data:
        if "ID" in entry:
            ids.append(entry["ID"])
        else:
            raise ValueError(f"Entry {entry} does not have an ID field.")
    if len(ids) != len(set(ids)):
        raise ValueError(f"There are repeated IDs in the data.")

    # Ensure that the ids are valid keys for bibtex.
    for entry in data:
        # invalid bibtex identifier characters are: @',#}{~% and whitespace characters such as space, tab, newline, and carriage return.
        # Check they aren't in the ID.
        if re.search(r"[@',#}{~% \t\n\r]", entry["ID"]):
            raise ValueError(f"The ID {entry['ID']} contains invalid characters.")

    bibdata = bp.bibdatabase.BibDatabase()
    bibdata.entries = data
    writer = bp.bwriter.BibTexWriter()
    writer.indent = "  "
    writer.order_entries_by = bibtex_sort_by
    writer.display_order = bibtex_column_order
    with open(filename, "w") as stream:
        log.debug(f'Writing bibtex file "{filename}".')
        bp.dump(bibdata, stream, writer)


def write_yaml_file(data, filename, compress=None, compress_level=6):
    """
    Write a yaml file from a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).
    ``.yml.gz`` writes gzip YAML (CIP-0015).

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the yaml file.
    :type filename: str
    """
    writedata = yaml_prep(data)
    if is_markdown_yaml_path(filename) and not compress:
        payload = writedata
        if (
            isinstance(payload, list)
            and len(payload) == 1
            and isinstance(payload[0], dict)
        ):
            payload = payload[0]
        if isinstance(payload, dict):
            write_data, body = _pop_markdown_body(payload)
            write_markdown_file(write_data, filename, content=body)
            return
    with open_text_store(
        filename, "w", compress=compress, compress_level=compress_level
    ) as stream:
        try:
            log.debug(f'Writing yaml file "{filename}".')
            # Use custom dumper that forces block scalars for multiline strings
            yaml.dump(writedata, stream, Dumper=LynguineSafeDumper, sort_keys=False, allow_unicode=True)
        except yaml.YAMLError as exc:
            log.warning(exc)


def read_yaml_meta_file(filename):
    """
    Read meta information associated with a file as a yaml and return
    a python dictionary if it exists.

    :param filename: The filename of the file.
    :type filename: str
    :return: The meta information.
    :rtype: dict
    """
    metafile = filename + ".yml"
    if os.path.exists(metafile):
        data = read_yaml_file(metafile)
    else:
        data = {}
    return data


def write_yaml_meta_file(data, filename):
    """
    Write meta information associated with a file to a yaml.

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the file.
    :type filename: str
    """
    metafile = filename + ".yml"
    write_yaml_file(data, metafile)


def read_markdown_file(filename, include_content=True):
    """
    Read a markdown file and return a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).

    :param filename: The filename of the markdown file.
    :type filename: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    :return: The data read from the file.
    :rtype: dict
    """
    with open(filename, "r") as stream:
        try:
            log.debug(f"Reading markdown file {filename}")
            post = frontmatter.load(stream)
            data = post.metadata
            if include_content:
                data["content"] = post.content
        except yaml.YAMLError as exc:
            log.warning(exc)
            data = {}

    return data


def read_docx_file(filename, include_content=True):
    """
    Read information from a docx file.

    :param filename: The filename of the docx file.
    :type filename: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    :return: The data read from the file.
    :rtype: dict
    """
    directory = tempfile.gettempdir()
    tmpfile = os.path.join(directory, "tmp.md")
    extra_args = []
    extra_args.append("--standalone")
    extra_args.append("--track-change=all")
    pypandoc.convert_file(
        filename, "markdown", outputfile=tmpfile, extra_args=extra_args
    )
    data = read_markdown_file(tmpfile, include_content)
    return remove_nan(data)


def read_docx(details):
    """
    Read data from a docx file via pandoc markdown conversion.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    filename = extract_full_filename(details)
    data = read_docx_file(filename)
    return _store_frame(pd.DataFrame([data]))


def read_talk_file(filename, include_content=True):
    """
    Read a markdown talk file.

    :param filename: The filename of the talk file.
    :type filename: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    :return: The data read from the file.
    """
    data = read_markdown_file(filename, include_content)
    return remove_nan(data)


def read_talk_include_file(filename, include_content=True):
    """
    Read a markdown talk include file.

    :param filename: The filename of the talk include file.
    :type filename: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    :return: The data read from the file.
    """
    
    data = read_markdown_file(filename, include_content)
    return remove_nan(data)


def write_url_file(data, filename, content, include_content=True):
    """
    Write a url to a file

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the url file.
    :type filename: str
    :param content: The content of the url file.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    # This is with writing links to prefilled google forms in mind.
    raise NotImplementedError("The write url file function has not been implemented.")


def write_markdown_file(data, filename, content=None, include_content=True):
    """
    Write a markdown file from a python dictionary

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the markdown file.
    :type filename: str
    :param content: The content of the markdown file.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    if content is None:
        if include_content and ("contents" in data or "content" in data):
            write_data, content = _pop_markdown_body(data)
        else:
            if not include_content:
                content = ""
            write_data, _ = _pop_markdown_body(data)
    else:
        write_data, _ = _pop_markdown_body(data)
    log.debug(f'Writing markdown file "{filename}"')
    if pd.isna(content):
        content = ""
    post = frontmatter.Post(content, **write_data)
    # Serialize ourselves: older python-frontmatter ``dump`` encodes to bytes
    # and expects a binary file; newer versions write ``str`` and expect text
    # mode. ``dumps`` returns str in both — encode once and write binary.
    text = frontmatter.dumps(post, sort_keys=False)
    raw = text if isinstance(text, bytes) else text.encode("utf-8")
    with open(filename, "wb") as stream:
        stream.write(raw)

def create_document_content(**kwargs):
    """
    Create a document content from the arguments.
    :param content: The content of the document.
    :type content: str
    :param filename: The filename of the document.
    :type filename: str
    :param directory: The directory of the document.
    :type directory: str
    :return: The data, filename and content of the document.
    :rtype: tuple
    """
    filename = extract_full_filename(kwargs)
    if "content" in kwargs:
        content = kwargs["content"]
    else:
        content = ""
    data = {}
    for key, item in kwargs.items():
        if key not in ["filename", "directory", "content"]:
            data[key] = item
    return data, filename, content
        

def create_letter(**kwargs):
    """
    Create a markdown letter.
    :param content: The content of the letter.
    :type content: str
    :param filename: The filename of the letter.
    :type filename: str
    :param directory: The directory of the letter.
    :type directory: str
    :return: The data, filename and content of the letter.
    :rtype: tuple
    """
    data, filename, content = create_document_content(**kwargs)
    write_letter_file(data=data, filename=filename, content=content)

    
def write_letter_file(data, filename, content, include_content=True):
    """
    Write a letter file from a python dictionary

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the letter.
    :type filename: str
    :param content: The content of the letter.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    if include_content and content in data:
        write_data = {key: item for (key, item) in data.items() if key != "content"}
        content = data[content]
    else:
        if not include_content:
            content = ""
        write_data = data

    log.debug(f'Writing markdown letter file "{filename}"')
    post = frontmatter.Post(content, **write_data)
    # Same version-safe write as write_markdown_file (dumps → utf-8 → wb).
    text = frontmatter.dumps(post, sort_keys=False)
    raw = text if isinstance(text, bytes) else text.encode("utf-8")
    with open(filename, "wb") as stream:
        stream.write(raw)


def write_formlink(data, filename, content, include_content=True):
    """
    Write a url to prepopulate a Google form
    """
    write_url_file(data, filename, content, include_content)


def write_docx_file(data, filename, content, include_content=True):
    """
    Write a docx file from a python dictionary.

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the docx file.
    :type filename: str
    :param content: The content of the docx file.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    directory = tempfile.gettempdir()
    tmpfile = os.path.join(directory, "tmp.md")
    write_markdown_file(data, tmpfile, content, include_content)
    log.debug(f'Converting markdown file "{tmpfile}" to docx file "{filename}"')
    extra_args = []
    if "reference-doc" in data:
        extra_args.append("--reference-doc=" + data["reference-doc"])
    pypandoc.convert_file(tmpfile, "docx", outputfile=filename, extra_args=extra_args)


def write_tex_file(data, filename, content, include_content=True):
    """
    Write a docx file from a python dictionary.

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the docx file.
    :type filename: str
    :param content: The content of the docx file.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    directory = tempfile.gettempdir()
    tmpfile = os.path.join(directory, "tmp.md")
    write_markdown_file(data, tmpfile, content, include_content)
    log.debug(f'Converting markdown file "{tmpfile}" to tex file "{filename}"')
    extra_args = []
    pypandoc.convert_file(tmpfile, "tex", outputfile=filename, extra_args=extra_args)


# pandas spellings that lynguine does not read, and what to use instead.
_CSV_KEY_HINTS = {
    "sep": "delimiter",
    "names": "column_names",
    "na_values": "missing_values",
    "usecols": "select_columns",
    "skiprows": "header",
}
_CSV_OPTIONS = (
    "header",
    "delimiter",
    "quotechar",
    "encoding",
    "column_names",
    "missing_values",
)


def _warn_unused_csv_keys(details) -> None:
    """Warn about pandas spellings and likely typos of the csv options.

    Specifications are open: applications add keys of their own, so an
    unrecognised key is only reported when it looks like a csv option.
    """
    for key in details:
        if not isinstance(key, str) or key in _CSV_OPTIONS or key == "columns":
            continue
        meant = _CSV_KEY_HINTS.get(key)
        if meant is None:
            close = difflib.get_close_matches(key, _CSV_OPTIONS, n=1, cutoff=0.85)
            meant = close[0] if close else None
        if meant is not None:
            log.warning(
                f'"{key}" is not an option for "type: csv" and is ignored. '
                f'Did you mean "{meant}"?'
            )


def _csv_column_names(details):
    """Return validated ``column_names``, or None when not declared."""
    names = details.get("column_names")
    if names is None:
        return None
    if (
        not isinstance(names, list)
        or not names
        or not all(isinstance(name, str) and name.strip() for name in names)
    ):
        raise ValueError("column_names must be a list of non-empty strings.")
    if len(set(names)) != len(names):
        raise ValueError("column_names must not contain repeated names.")
    return names


def _csv_encoding(details):
    """Return a validated ``encoding``, or None when not declared."""
    encoding = details.get("encoding")
    if encoding is None:
        return None
    try:
        codecs.lookup(encoding)
    except (LookupError, TypeError) as exc:
        raise ValueError(f"Unknown encoding {encoding!r}.") from exc
    return encoding


def read_csv(details):
    """
    Read data from a csv file.

    ``column_names`` names the columns of a file with no header row. If
    ``header`` is also set, the names replace that header row. ``encoding``
    defaults to UTF-8. ``missing_values`` lists values to read as missing, in
    addition to the pandas defaults, or maps column names to such lists.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    _warn_unused_csv_keys(details)
    dtypes = extract_dtypes(details)
    filename = extract_full_filename(details)
    column_names = _csv_column_names(details)
    if "header" in details:
        header = details["header"]
    else:
        header = 0 if column_names is None else None

    if "delimiter" in details:
        delimiter = details["delimiter"]
    else:
        delimiter = ","

    if "quotechar" in details:
        quotechar = details["quotechar"]
    else:
        quotechar = '"'
    log.debug(
        f'Reading csv file "{filename}" from row "{header}" with quote character {quotechar} and delimiter "{delimiter}"'
    )

    options = {}
    encoding = _csv_encoding(details)
    if encoding is not None:
        options["encoding"] = encoding
    if column_names is not None:
        # pandas pads or shifts columns when the number of names is wrong.
        first_row = pd.read_csv(
            filename,
            header=None,
            skiprows=header or 0,
            nrows=1,
            delimiter=delimiter,
            quotechar=quotechar,
            **options,
        )
        if first_row.shape[1] != len(column_names):
            raise ValueError(
                f'column_names lists {len(column_names)} names but "{filename}" '
                f"has {first_row.shape[1]} columns."
            )
        options["names"] = column_names
    if details.get("missing_values") is not None:
        options["na_values"] = details["missing_values"]
    partial = _partial_projection(details)
    if partial is not None:
        # A callable, so names absent from this file are not an error.
        extra = _rename_keys(details)
        options["usecols"] = lambda name: bool(partial.narrow([name], extra))

    data = pd.read_csv(
        filename,
        dtype=dtypes,
        header=header,
        delimiter=delimiter,
        quotechar=quotechar,
        **options,
    )
    return _store_frame(data)


def read_parquet(details):
    """Read a parquet table (CIP-0015 phase 2). Requires ``lynguine[parquet]``."""
    _pa, pq = _import_pyarrow()
    filename = extract_full_filename(details)
    log.debug(f'Reading parquet file "{filename}"')
    columns = _parquet_projection(pq, filename, details)
    if columns is None:
        table = pq.read_table(filename)
    else:
        log.debug(f'Reading {len(columns)} projected columns from "{filename}"')
        table = pq.read_table(filename, columns=columns)
    return _store_frame(_python_lists_from_parquet(table.to_pandas()))


PROJECTION_PARTIAL = "partial"


class _PartialProjection:
    """``select_columns`` / ``ignore_columns`` under ``projection: partial``.

    Names may be absent from a given source (CIP-0033): a pushed-down list
    names columns of the composed input, and each leaf holds only some of
    them. ``keep`` lists the columns a partial projection never drops: the
    declared index and, for directory readers, the ``store_fields`` path
    columns.

    Both lists may be present: a leaf can carry an upstream exclusion and a
    later edge's selection, and both apply. A ``ledger`` (attached by
    :func:`read_data` for a specification with ``projection_checks``)
    records every name the leaf saw and kept, so the composed check can run
    after the read.
    """

    def __init__(self, select, ignore, keep, rename=None, ledger=None):
        self.select = select
        self.ignore = ignore
        self.keep = keep
        self.rename = rename or {}
        self.ledger = ledger

    def narrow(self, names, extra=(), renamed=False):
        """Return the members of ``names`` to read, in their original order.

        ``extra`` names are always kept when present: columns that
        finalisation validates strictly, such as ``rename_columns`` keys.
        ``select_columns`` and ``ignore_columns`` name columns after
        ``rename_columns``; set ``renamed`` when ``names`` are already renamed.
        """
        names = list(names)
        final = names if renamed else [self.rename.get(name, name) for name in names]
        protected = set(self.keep) | set(extra)
        kept = []
        for name, label in zip(names, final):
            if name in protected or label in protected:
                kept.append((name, label))
                continue
            if self.select is not None and label not in self.select:
                continue
            if self.ignore is not None and label in self.ignore:
                continue
            kept.append((name, label))
        if self.ledger is not None:
            self.ledger.record(final, [label for _, label in kept])
        return [name for name, _ in kept]


class _ProjectionLedger:
    """Column names seen and kept by the partial leaves of one read.

    Shared by reference: copies of a specification during the read must
    record into the same ledger.
    """

    def __init__(self):
        self.seen = set()
        self.kept = set()

    def record(self, seen, kept):
        self.seen.update(seen)
        self.kept.update(kept)

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self


_PROJECTION_LEDGER_KEY = "_projection_ledger"
_COMPOSITE_TYPES = ("hstack", "vstack", "stack", "series")


def _with_projection_ledger(details, ledger):
    """Copy of ``details`` whose partial specifications record into ``ledger``."""
    if isinstance(details, list):
        return [_with_projection_ledger(item, ledger) for item in details]
    if not isinstance(details, dict):
        return details
    out = dict(details)
    if out.get("type") in _COMPOSITE_TYPES and "specifications" in out:
        out["specifications"] = _with_projection_ledger(out["specifications"], ledger)
    if out.get("projection") is not None:
        out[_PROJECTION_LEDGER_KEY] = ledger
    return out


def _check_projection(checks, ledger):
    """Raise when an inherit edge's projection names no column of any source.

    Each check is written by ``Interface`` push-down (CIP-0033) and names its
    inherit ``edge``. A ``select_columns`` name must be kept by some source,
    or be ``declared`` (padded ``columns``, compute fields). An
    ``ignore_columns`` name must appear in some source; names an upstream
    hop already removed are still seen, so they pass.
    """
    for check in checks:
        edge = check.get("edge", "inherit")
        declared = set(check.get("declared") or ())
        if "select_columns" in check:
            missing = [
                name
                for name in check["select_columns"]
                if name not in ledger.kept and name not in declared
            ]
            if missing:
                raise ValueError(_projection_missing_message(check, edge, missing, ledger))
        if "ignore_columns" in check:
            unseen = [name for name in check["ignore_columns"] if name not in ledger.seen]
            if unseen:
                raise ValueError(
                    f"inherit.ignore_columns on {edge} names {unseen}, which no "
                    "inherited source has. Check the spelling against the "
                    "parent's columns."
                )


def _projection_missing_message(check, edge, missing, ledger):
    upstream = check.get("upstream") or {}
    suffixes = tuple(check.get("suffixes") or ("_right",))
    parts = []
    for name in missing:
        if name in ledger.seen:
            hops = upstream.get(name)
            where = f" by {', '.join(hops)}" if hops else " upstream"
            parts.append(
                f'"{name}" is in an inherited source but was projected out{where}; '
                "a hop's list is a ceiling for its children, so add it there"
            )
            continue
        base = next(
            (name[: -len(s)] for s in suffixes if s and name.endswith(s) and len(name) > len(s)),
            None,
        )
        if base is not None and base in ledger.seen:
            parts.append(
                f'"{name}" is an hstack suffix name, not a source column; '
                f'request "{base}" (every copy of it is kept)'
            )
            continue
        parts.append(f'"{name}" is not a column of any inherited source')
    return f"inherit.select_columns on {edge}: " + "; ".join(parts) + "."


def _projection_names(details, key):
    names = details.get(key)
    if names is None:
        return None
    if isinstance(names, str) or not isinstance(names, (list, tuple)) or not all(
        isinstance(name, str) for name in names
    ):
        raise ValueError(
            f'With "projection: {PROJECTION_PARTIAL}", {key} must be a list of '
            f"column names, got {names!r}."
        )
    return list(names)


def _partial_projection(details):
    """Return the partial projection declared by ``details``, or None.

    :raises ValueError: For a ``projection`` value other than ``partial``, or
        a malformed ``select_columns`` / ``ignore_columns`` under it.
    """
    mode = details.get("projection") if hasattr(details, "get") else None
    if mode is None:
        return None
    if mode != PROJECTION_PARTIAL:
        raise ValueError(
            f'Unknown projection {mode!r}; the supported value is '
            f'"{PROJECTION_PARTIAL}" (CIP-0033).'
        )
    select = _projection_names(details, "select_columns")
    ignore = _projection_names(details, "ignore_columns")
    if select is None and ignore is None:
        return None
    keep = []
    index = _index_column(details)
    if isinstance(index, str):
        keep.append(index)
    store_fields = details.get("store_fields")
    if isinstance(store_fields, dict):
        keep.extend(name for name in store_fields.values() if isinstance(name, str))
    rename = details.get("rename_columns")
    return _PartialProjection(
        select,
        ignore,
        keep,
        rename={str(k): v for k, v in rename.items()} if isinstance(rename, dict) else None,
        ledger=details.get(_PROJECTION_LEDGER_KEY),
    )


def _rename_keys(details):
    rename = details.get("rename_columns")
    if isinstance(rename, dict):
        return [str(key) for key in rename]
    return []


def _parquet_projection(pq, filename, details):
    """Columns of a parquet file that the interface can actually use (CIP-001D).

    ``select_columns`` is applied by :func:`finalize_data` *after* the whole
    table has been read, converted and renamed, so by itself it saves no work.
    When it is present we can read only what finalisation will keep, plus what
    finalisation needs in order to behave identically:

    * ``rename_columns`` and ``ignore_columns`` keys, which are validated
      against the loaded frame (a missing key must still raise);
    * pandas index columns recorded in the file's metadata, so the index is
      restored exactly as in a full read.

    Names absent from the file are dropped from the projection so that the
    existing ``df.loc`` / validation errors are raised as before. Returns
    ``None`` (read everything) when there is nothing to project.

    Under ``projection: partial`` (CIP-0033) the exclude form projects too:
    the file's columns minus ``ignore_columns``. Both forms keep the declared
    index column and the pandas index columns.
    """
    partial = _partial_projection(details)
    if partial is not None:
        schema = pq.ParquetFile(filename).schema_arrow
        metadata = schema.pandas_metadata or {}
        extra = _rename_keys(details) + [
            entry for entry in metadata.get("index_columns", []) if isinstance(entry, str)
        ]
        columns = partial.narrow(schema.names, extra)
        if len(columns) == len(schema.names):
            return None
        return columns

    select = details.get("select_columns")
    if not isinstance(select, (list, tuple)) or not select:
        return None
    if not all(isinstance(name, str) for name in select):
        return None

    wanted = list(select)
    rename = details.get("rename_columns")
    if isinstance(rename, dict):
        wanted.extend(str(key) for key in rename)
    ignore = details.get("ignore_columns")
    if isinstance(ignore, (list, tuple)):
        wanted.extend(str(name) for name in ignore)

    schema = pq.ParquetFile(filename).schema_arrow
    metadata = schema.pandas_metadata or {}
    for entry in metadata.get("index_columns", []):
        if isinstance(entry, str):
            wanted.append(entry)

    present = set(schema.names)
    columns = []
    for name in wanted:
        if name in present and name not in columns:
            columns.append(name)
    if not columns or len(columns) == len(schema.names):
        return None
    return columns


def read_excel(details):
    """
    Read data from an excel spreadsheet.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    
    dtypes = extract_dtypes(details)
    filename = extract_full_filename(details)
    if "header" in details:
        header = details["header"]
    else:
        header = 0

    if "sheet" in details:
        sheet_name = details["sheet"]
    else:
        sheet_name = "Sheet1"
    log.debug(
        f'Reading excel file "{filename}" sheet "{sheet_name}" from row "{header}"'
    )

    data = pd.read_excel(
        filename,
        sheet_name=sheet_name,
        dtype=dtypes,
        header=header,
    )

    return _store_frame(data)


def _uniquify_index_values(values):
    """Disambiguate later duplicate index labels by appending `` (n)``.

    Fake generators such as ``name`` are not unique. ``from_flow`` drops
    duplicate non-series indexes, so a declared fake index must be unique
    or ``nrows`` is silently reduced.
    """
    seen = {}
    unique = []
    for value in values:
        count = seen.get(value, 0) + 1
        seen[value] = count
        if count == 1:
            unique.append(value)
        else:
            unique.append(f"{value} ({count})")
    return unique


def read_fake(details):
    """
    Read data from an artificially generated source.

    When ``index`` names a generated column, later duplicate values in that
    column are disambiguated so the frame keeps ``nrows`` after
    ``from_flow`` sets the index.

    :param details: The details of the data to be read.
    :type details: dict
    :return: The data read from the source.
    :rtype: pandas.DataFrame
    """
    # mimesis is only needed for type: fake, so keep it off the io import path.
    from ..util.fake import Generate

    if not isinstance(details, dict):
        errmsg = "\"fake\" specified in config but not in form of a dictionary."
        log.error(errmsg)
        raise ValueError(errmsg)

    required_keys = ["nrows", "cols"]
    for key in required_keys:
        if key not in details:
            errmsg = f"\"fake\" specified in config but missing \"{key}\" key."
            log.error(errmsg)
            raise ValueError(errmsg)
        
    list_convert = False
    if isinstance(details["cols"], list):
        list_convert = True
        log.info("\"cols\" for fake data specified as a list, converting to dictionary with all columns set to the given name of column.")
        cols_are_attributes = [hasattr(Generate, col) for col in details["cols"]]
        if all(cols_are_attributes):
            details["cols"] = {col: col for col in details["cols"]}
        else:
            # Extract which columns aren't attributes and return in error message.
            wrong_cols = [col for col, is_attr in zip(details["cols"], cols_are_attributes) if not is_attr]
            errmsg = f"\"fake\" specified as the type and columns are provided as a list, but the following columns are not attributes of lynguine.util.fake.Generate: \"{', '.join(wrong_cols)}\""
            log.error(errmsg)
            raise ValueError(errmsg)
        
    if not isinstance(details["cols"], dict):
        errmsg = ("\"fake\" specified in config which requires that cols are specified as a dictionary, "
                  "with dictionary entries representing the type of fake data to be generated.")
        log.error(errmsg)
        raise ValueError(errmsg)

    if not isinstance(details["nrows"], int) or details["nrows"] < 0:
        errmsg = "\"nrows\" must be a non-negative integer."
        log.error(errmsg)
        raise ValueError(errmsg)

    cols = details['cols']  # Correct reference to cols
    for col, gen in cols.items():
        if hasattr(Generate, gen):
            gen_func = getattr(Generate, gen)
            if callable(gen_func):
                cols[col] = gen_func
            else:
                errmsg = f"\"fake\" specified in config but \"{gen}\" is not a callable function attribute of lynguine.util.fake.Generate."
                if list_convert:
                    errmsg += " This is likely because the \"cols\" were specified as a list and not a dictionary, meaning that in dictionary conversion I've created columns where the function attributes match the column title."
                log.error(errmsg)
                raise ValueError(errmsg)
        else:
            errmsg = f"\"{gen}\" specified as column's fake function, \"{gen}\" is not an attribute of lynguine.util.fake.Generate."
            log.error(errmsg)
            raise ValueError(errmsg)

    data = []
    for _ in range(details["nrows"]):
        row = {col: gen() for col, gen in cols.items()}
        data.append(row)

    df = pd.DataFrame(data)
    index_column = details.get("index")
    if isinstance(index_column, str) and index_column in df.columns:
        if df[index_column].duplicated().any():
            duplicates = df.loc[df[index_column].duplicated(keep="first"), index_column]
            duplicate_names = [str(value) for value in duplicates.tolist()]
            log.warning(
                f"Duplicate fake index values in column \"{index_column}\": "
                f"\"{', '.join(duplicate_names)}\". Disambiguating later copies."
            )
            df[index_column] = _uniquify_index_values(df[index_column])
    return _store_frame(df)
    
    
def read_local(details):
    """
    Read data directly from details file.

    :param details: The details of the data to be read.
    :type details: dict
    :return: The data read from the settings file..
    :rtype: pandas.DataFrame
    :raises ValueError: If the 'details' is not a dictionary or is missing required keys.
    """

    if not isinstance(details, dict):
        errmsg = "\"local\" specified in config but not in form of a dictionary."
        log.error(errmsg)
        raise ValueError(errmsg)

    # Create data frame from details
    
    try:
        data = details["data"]
        # Handle scalar dictionaries (e.g., for parameters/constants)
        if isinstance(data, dict) and all(not isinstance(v, (list, dict)) for v in data.values()):
            # All values are scalars - provide an index
            index_name = details.get("index", "value")
            df = pd.DataFrame(data, index=[index_name])
        else:
            df = pd.DataFrame(data=data)
    except KeyError as e:
        errmsg = f"Could not create data frame from details specified in \"local\" entry. Missing key {e}."
        log.error(errmsg)
        raise ValueError(errmsg)
    except Exception as e:
        errmsg = f"Could not create data frame from details specified in \"local\" entry. {e}"
        log.error(errmsg)
        raise ValueError(errmsg)

    # Optionally set index name if not already set
    if df.index.name is None:
        log.debug('Index name not set in data frame. Setting to "index".')
        df.index.name = "index"

    return _store_frame(df)


def read_gsheet(details):
    """
    Read data from a Google sheet using secure credential management.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    :raises ValueError: If credentials cannot be retrieved
    :raises ImportError: If the ``gsheets`` extra is not installed
    """
    _require_gspread()
    dtypes = extract_dtypes(details)
    filename = extract_full_filename(details)
    log.debug(f"Reading Google sheet named {filename}")
    sheet = extract_sheet(details)

    # Use secure credential management
    gconfig = _get_google_sheets_config(details)

    gsheet = gspd.Spread(
        spread=filename,
        sheet=sheet,
        config=gconfig,
    )
    data = gsheet.sheet_to_df(
        index=None,
        header_rows=details["header"] + 1,
        start_row=details["header"] + 1,
    )
    return _store_frame(data)


def write_excel(df, details):
    """
    Write data to an excel spreadsheet.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = extract_full_filename(details)
    if "header" in details:
        header = details["header"]
    else:
        header = 0

    if "sheet" in details:
        sheet_name = details["sheet"]
    else:
        sheet_name = "Sheet1"

    log.debug(
        f'Writing excel file "{filename}" sheet "{sheet_name}" header at row "{header}".'
    )

    writer = pd.ExcelWriter(
        filename, engine="xlsxwriter", datetime_format="YYYY-MM-DD HH:MM:SS.000"
    )
    sheet_name = details["sheet"]
    df.to_excel(writer, sheet_name=sheet_name, startrow=header, index=False)
    writer.close()


def write_csv(df, details):
    """
    Write data to an csv spreadsheet.

    The path is confined via ``extract_full_filename`` (CIP-000A). The
    following ``open()`` is still a trusted-caller primitive as far as
    CodeQL is concerned (CIP-000D cluster A).

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = extract_full_filename(details)
    if "delimiter" in details:
        delimiter = details["delimiter"]
    else:
        delimiter = ","

    if "quotechar" in details:
        quotechar = details["quotechar"]
    else:
        quotechar = '"'
    log.debug(
        f'Writing csv file "{filename}" with quote character {quotechar} and delimiter "{delimiter}"'
    )

    options = {"sep": delimiter, "quotechar": quotechar, "header": True, "index": False}
    if details.get("column_names") is not None:
        # The saved header row would be read back as data.
        raise ValueError("column_names is only for reading csv files.")
    encoding = _csv_encoding(details)
    if encoding is not None:
        # Fail before opening, so text that cannot be encoded does not leave an
        # existing file truncated.
        df.to_csv(None, **options).encode(encoding)
    with open(filename, "w", **({"encoding": encoding} if encoding else {})) as stream:
        df.to_csv(stream, **options)


def write_parquet(df, details):
    """Write a parquet table with list<float32> numeric list columns.

    Requires ``lynguine[parquet]``. Default codec is snappy; set
    ``compress: zstd`` (or gzip/brotli/lz4/none) to override.

    ``dtypes: [{field: volume, type: str_type}]`` fixes a column's stored
    type (``str_type``, ``int_type``, ``float_type`` or ``bool_type``).
    Without it, pyarrow infers the type from the values, and an object column
    that mixes, say, ``362`` and ``"R16"`` cannot be written.
    """
    pa, pq = _import_pyarrow()
    filename = extract_full_filename(details)
    compression = _parquet_compression(details)
    log.debug(f'Writing parquet file "{filename}" with compression "{compression}"')
    table = _dataframe_to_arrow_table(df, details, pa)
    pq.write_table(
        table, filename, compression=compression, **_parquet_write_options(table, pa)
    )


def _parquet_write_options(table, pa) -> dict:
    """Skip dictionary encoding and statistics on float vector columns.

    Embedding values are almost all distinct, so the writer builds a huge
    dictionary, abandons it, and only then writes plain pages (about 12x
    slower on a 4000 x 3072 block; the 36,765 x 3072 corpus pack went from
    about 590 MB to 450 MB). Column
    statistics on lists of floats are never used by the readers here.
    """
    vectors = {
        field.name
        for field in table.schema
        if _contains_float_list(field.type, pa)
    }
    if not vectors:
        return {}
    others = [name for name in table.column_names if name not in vectors]
    return {"use_dictionary": others, "write_statistics": others}


def write_gsheet(df, details):
    """
    Write data to a Google sheet using secure credential management.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    :raises ValueError: If credentials cannot be retrieved
    :raises ImportError: If the ``gsheets`` extra is not installed
    """
    _require_gspread()
    filename = extract_full_filename(details)
    sheet = extract_sheet(details)
    log.debug(f"Writing Google sheet named {filename}")

    # Use secure credential management
    gconfig = _get_google_sheets_config(details)

    gsheet = gspd.Spread(
        spread=filename,
        sheet=sheet,
        create_spread=True,
        config=gconfig,
    )
    gsheet.df_to_sheet(
        df=df,
        index=False,
        headers=True,
        replace=True,
        sheet=sheet,
        start=(details["header"] + 1, 1),
    )


directory_readers = [
    {
        "default_glob": "*.yml",
        "filereader": read_yaml_file,
        "name": "read_yaml_directory",
        "docstr": "Read a directory of yaml files.",
    },
    {
        "default_glob": "*.json",
        "filereader": read_json_file,
        "name": "read_json_directory",
        "docstr": "Read a directory of json files.",
    },
    {
        "default_glob": "*.bib",
        "filereader": read_bibtex_file,
        "name": "read_bibtex_directory",
        "docstr": "Read a directory of bibtex files.",
    },
    {
        "default_glob": "*.md",
        "filereader": read_markdown_file,
        "name": "read_markdown_directory",
        "docstr": "Read a directory of markdown files.",
    },
    {
        "default_glob": "*",
        "filereader": read_file,
        "name": "read_plain_directory",
        "docstr": "Read a directory of files.",
    },
    {
        "default_glob": "*",
        "filereader": read_yaml_meta_file,
        "name": "read_meta_directory",
        "docstr": "Read a directory of yaml meta files.",
    },
    {
        "default_glob": "*.docx",
        "filereader": read_docx_file,
        "name": "read_docx_directory",
        "docstr": "Read a directory of word files.",
    },
]


directory_writers = [
    {
        "filewriter": write_json_file,
        "name": "write_json_directory",
        "docstr": "Write a directory of json files.",
    },
    {
        "filewriter": write_yaml_file,
        "name": "write_yaml_directory",
        "docstr": "Write a directory of yaml files.",
    },
    {
        "filewriter": write_markdown_file,
        "name": "write_markdown_directory",
        "docstr": "Write a directory of markdown files.",
    },
    {
        "filewriter": write_yaml_meta_file,
        "name": "write_meta_directory",
        "docstr": "Write a directory of yaml meta files.",
    },
]


def gdrf_(default_glob, filereader, name="", docstr=""):
    """
    Function generator for different directory readers.

    :param default_glob: The default glob to be used for the directory reader.
    :type default_glob: str
    :param filereader: The function to be used to read the files.
    :type filereader: function
    :param name: The name of the function to be created.
    :type name: str
    :param docstr: The docstring for the function to be created.
    :type docstr: str
    :return: The function to be created.
    :rtype: function
    """

    def directory_reader(details):
        """
        Return a function for reading the directory.

        :param details: The details of the directory to be read.
        :type details: dict
        :return: The directory reader function
        :rtype: function
        """
        
        details = update_store_fields(details)
        globname = None
        if "glob" in details:
            globname = details["glob"]
        if globname is None or globname == "":
            globname = default_glob
        if "source" in details:
            source = details["source"]
        else:
            source = None
        return read_directory(
            details=details,
            filereader=filereader,
            default_glob=globname,
            source=source,
        )

    directory_reader.__name__ = name
    directory_reader.__doc__ = docstr
    return directory_reader


def update_store_fields(details):
    """
    Add default store fields values

    :param details: The details to update with.
    :type details: dict
    :return: The updated details.
    :rtype: dict
    """
    # TK: Perhaps this should be set in config defaults somewhere.
    # Extracts info about where the directory read file data is to be written.
    if "store_fields" not in details:
        details["store_fields"] = {
            "directory": "sourceDirectory",
            "filename": "sourceFilename",
            "root": "sourceRoot",
        }
    else:
        if "directory" not in details["store_fields"]:
            details["store_fields"]["directory"] = "sourceDirectory"
        if "filename" not in details["store_fields"]:
            details["store_fields"]["filename"] = "sourceFilename"
        if "root" not in details["store_fields"]:
            details["store_fields"]["root"] = "sourceRoot"
    return details


def gdwf_(filewriter, name="", docstr=""):
    """
    Function generator for different directory writers.

    :param filewriter: The function to be used to write the files.
    :type filewriter: function
    :param name: The name of the function to be created.
    :type name: str
    :param docstr: The docstring for the function to be created.
    :type docstr: str
    :return: The function to be created.
    :rtype: function
    """

    def directory_writer(df, details):
        """
        Return a function for writing the directory.

        :param df: The data to be written.
        :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
        :param details: The details of the directory to be written.
        :type details: dict
        :return: The directory writer function
        :rtype: function
        """
        details = update_store_fields(details)
        return write_directory(
            df=df,
            details=details,
            filewriter=filewriter,
        )

    directory_writer.__name__ = name
    directory_writer.__doc__ = docstr
    return directory_writer


def populate_directory_readers(readers):
    """
    Populate the directory readers automatically creates functions for reading directories.

    :param readers: The readers to be created.
    :type readers: list
    """
    this_module = sys.modules[__name__]
    for reader in readers:
        setattr(
            this_module,
            reader["name"],
            gdrf_(**reader),
        )


def populate_directory_writers(writers):
    """
    This function automatically create functions for writing directories.

    :param writers: The writers to be created.
    :type writers: list
    """
    this_module = sys.modules[__name__]
    for writer in writers:
        setattr(
            this_module,
            writer["name"],
            gdwf_(**writer),
        )


populate_directory_readers(directory_readers)
populate_directory_writers(directory_writers)

read_yaml_directory = gdrf_(**directory_readers[0])
read_json_directory = gdrf_(**directory_readers[1])
read_bibtex_directory = gdrf_(**directory_readers[2])
read_markdown_directory = gdrf_(**directory_readers[3])
read_plain_directory = gdrf_(**directory_readers[4])
read_meta_directory = gdrf_(**directory_readers[5])
read_docx_directory = gdrf_(**directory_readers[6])

write_json_directory = gdwf_(**directory_writers[0])
write_yaml_directory = gdwf_(**directory_writers[1])
write_markdown_directory = gdwf_(**directory_writers[2])
write_meta_directory = gdwf_(**directory_writers[3])


def finalize_data(
    df: pd.DataFrame,
    interface: Interface,
    compute=None,
) -> tuple[pd.DataFrame, Interface]:
    """
    Finalize the data frame by augmenting with any columns.

    :param df: The data frame to be finalized.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param interface: The interface of the data frame.
    :type interface: lynguine.config.interface.Interface
    :param compute: Optional pre-built Compute-like engine (must expose
        ``prep`` / ``computes``). When omitted and ``interface`` has a
        ``compute`` section, ``lynguine.assess.compute.Compute`` is
        imported lazily and constructed (CIP-0007 Phase 1 DI).
    :return: The finalized data frame.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """

    # Eventually this should do any augmentation that isn't required
    # by the series. The problem is at the moment the liquid rendering
    # (and other renderings) are too integrated with assess. They need
    # to be pulled out and not so dependent on the data structure.

    df = _store_frame(df)

    if df.index.name is None:
        if "index" in interface:
            index = interface["index"]
            if type(index) is dict:
                df.index.name = index["name"]
            elif type(index) is str:
                df.index.name = index
            else:
                log.warning(
                    f'Index "{index}" present in interface but no valid name found.'
                )
    # Add these columns if they are not present.          
    if "add_columns" in interface:
        for col in interface["add_columns"]:
            if col not in df.columns:
                df[col] = None

    # rename these columns            
    if "rename_columns" in interface:
        for col in interface["rename_columns"]:
            cols = df.columns
            if col not in cols:
                raise ValueError(
                    f'rename_columns contains key "{col}" which is not a column in the loaded DataFrame. Columns are "{cols}"'
                )
        df.rename(columns=interface["rename_columns"], inplace=True)

    partial = _partial_projection(interface)
    if partial is not None:
        # CIP-0033: names absent from this source are not an error, and the
        # index and path columns are never dropped.
        kept = partial.narrow(df.columns, renamed=True)
        if partial.select is not None:
            kept = [col for col in partial.select if col in kept] + [
                col for col in kept if col not in partial.select
            ]
            del interface["select_columns"]
        if len(kept) != len(df.columns) or list(kept) != list(df.columns):
            df = df.loc[:, kept]
    else:
        # drop these columns
        if "ignore_columns" in interface:
            for col in interface["ignore_columns"]:
                cols = df.columns
                if col not in cols:
                    raise ValueError(
                        f'ignore_columns contains key "{col}" which is not a column in the loaded DataFrame. Columns are "{cols}"'
                    )
            df.drop(columns=interface["ignore_columns"], inplace=True)

        if "select_columns" in interface:
            df = df.loc[:, interface["select_columns"]]
            del interface["select_columns"]

    # Add missing columns declared in "columns" before compute runs,
    # so that row_args referencing sparse or all-NaN columns don't KeyError.
    # (_finalize_df in data.py does the same, but runs after compute.)
    if "columns" in interface:
        missing = [col for col in interface["columns"] if col not in df.columns]
        if missing:
            missing_df = pd.DataFrame({col: None for col in missing}, index=df.index)
            df = pd.concat([df, missing_df], axis=1)

    # CIP-0011 decision 2A: access finalize stays thin — reject assess-only
    # phase keys and aggregate arg kinds rather than silently ignoring them.
    for phase_key in ("precompute", "postcompute"):
        if isinstance(interface, dict) and phase_key in interface:
            errmsg = (
                f'Access finalize_data does not run "{phase_key}" '
                f"(assess-only). Move that work to assess Compute.run_pipeline "
                f"/ postcompute, or use thin per-row compute only."
            )
            log.error(errmsg)
            raise ValueError(errmsg)

    if "compute" in interface:
            computes = interface["compute"]
            if not isinstance(computes, list):
                computes = [computes]
            for comp in computes:
                if not isinstance(comp, dict):
                    continue
                for banned in ("column_args", "subseries_args"):
                    if banned in comp:
                        errmsg = (
                            f'Access finalize_data rejects "{banned}" in compute '
                            f'entries (assess-only). Use assess Compute for '
                            f'column/subseries aggregates (CIP-0011).'
                        )
                        log.error(errmsg)
                        raise ValueError(errmsg)

            if compute is None:
                # Lazy import + explicit profile selection (CIP-0007 Phase 3).
                # No silent vongole fallback: restricted|unrestricted require
                # lynguine[assess]; default profile stays lynguine access.
                from ..assess.select import resolve_compute_cls

                compute_cls = resolve_compute_cls(interface)
                compute = compute_cls.from_flow(interface)
            for comp in compute.computes:
                compute_prep = compute.prep(comp, df)
                fargs = compute_prep["args"]
                if "field" in comp: # if field is in compute, then we are computing or updating a new field
                    field = comp["field"]
                    # Object dtype + .at: pandas .loc can unwrap a length-1
                    # list-of-mappings into a bare dict, which then breaks
                    # CIP-0014 explode ("must be a list of mappings, got dict").
                    if field not in df.columns:
                        df[field] = pd.Series([None] * len(df), index=df.index, dtype=object)
                    else:
                        df[field] = df[field].astype(object)
                    for ind in df.index:
                        set_value_with_coercion(
                            df, ind, field, compute_prep["function"](
                                df.loc[ind], **fargs
                            )
                        )

                else:
                    errmsg = f"Compute object in interface file is missing field key."
                    log.error(errmsg)
                    raise ValueError(errmsg)

    # CIP-0014: optional explode on read (after row compute fills the list field).
    if isinstance(interface, dict) and "explode" in interface:
        spec = interface["explode"]
        if not isinstance(spec, dict) or "field" not in spec:
            raise ValueError('input explode must be a mapping with "field".')
        # Prefer explode.index (child grain); parent store index is the pre-explode key.
        idx = spec.get("index") or _store_index_name(interface)
        df = explode_from_spec(df, spec, index=idx, apply_drop_incomplete=False)
        if idx:
            interface["index"] = idx

    return _store_frame(df), interface


def _propagate_path_context(parent_details, child_specs):
    """Carry ``base_directory`` and confinement onto a nested specification.

    ``base_directory`` is inherited only when absent on ``child_specs`` so an
    ``inherit``-bound directory on the child is kept. Confinement keys on
    ``parent_details`` always govern the child so a nested specification
    cannot widen the allowed roots.
    """
    if not isinstance(parent_details, dict) or not isinstance(child_specs, dict):
        return child_specs
    has_confinement = (
        "allowed_roots" in parent_details or "unbounded_paths" in parent_details
    )
    needs_base = (
        "base_directory" in parent_details and "base_directory" not in child_specs
    )
    if not has_confinement and not needs_base:
        return child_specs
    merged = dict(child_specs)
    if needs_base:
        merged["base_directory"] = parent_details["base_directory"]
    if has_confinement:
        merged.pop("allowed_roots", None)
        merged.pop("unbounded_paths", None)
        if parent_details.get("unbounded_paths"):
            merged["unbounded_paths"] = True
        elif "allowed_roots" in parent_details:
            merged["allowed_roots"] = parent_details["allowed_roots"]
    return merged


def read_hstack(details):
    """
    Read data from a horizontal stack of data sources.

    Sources join left to right. Two-way overlaps keep the left column and
    suffix the right (default ``_right``). A later source that would recreate
    an existing suffixed name is dropped: earlier columns win.

    Optional per-right-specification ``normalize: casefold`` joins on
    Unicode-casefolded keys while preserving left-side orthography
    (CIP-001C). Omit the key for case-sensitive (pandas-compatible) joins.

    :param details: The details of the data to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    
    if details.get('type') != 'hstack':
        raise ValueError('Expected details type to be "hstack".')

    if 'specifications' not in details:
        raise ValueError('Details must include "specifications".')

    # Initialize an empty list to hold DataFrames
    dfs = []

    # Iterate over each data source in the details
    for specs in details['specifications']:
        # Read each DataFrame using the read_data function
        df, _ = read_data(_propagate_path_context(details, specs))        
        dfs.append(df)

        # Set default values if not provided in specs
        specs.setdefault('on', 'index')
        specs.setdefault('how', 'left')
        specs.setdefault('lsuffix', '')
        specs.setdefault('rsuffix', '_right')

    if not dfs:
        raise ValueError('No data sources provided for hstack.')

    # Initialize final_df for horizontal stacking
    final_df = None

    # Iterate over the list of DataFrames and their corresponding details
    for df, specs in zip(dfs, details['specifications']):
        if final_df is None:
            final_df = df
        else:
            if specs['on'] == 'index':
                # Make the column specified in the specs "index" field the index of the frame
                # when it is not already the DataFrame index (e.g. parquet stores index metadata).
                if "index" in specs and _index_column(specs) in df.columns:
                    df.set_index(_index_column(specs), inplace=True)
                if "index" in details and details['index'] in final_df.columns:
                    final_df.set_index(details['index'], inplace=True)
                df = _drop_join_suffix_collisions(
                    final_df, df, specs['lsuffix'], specs['rsuffix']
                )
                normalize = _hstack_normalize_mode(specs)
                if normalize == "casefold":
                    final_df = _join_on_casefolded_index(
                        final_df,
                        df,
                        how=specs['how'],
                        lsuffix=specs['lsuffix'],
                        rsuffix=specs['rsuffix'],
                    )
                else:
                    final_df = final_df.join(
                        df,
                        how=specs['how'],
                        lsuffix=specs['lsuffix'],
                        rsuffix=specs['rsuffix'],
                    )
                # Remove the index column again
                if "index" in details:
                    final_df[details['index']] = final_df.index
                    final_df.reset_index(drop=True, inplace=True)
                
            else:
                # Foreign-key merge (CIP-0028): pd.merge resets the left index, so
                # materialise details['index'] or join keys currently stored on index.
                if (
                    "index" in details
                    and details['index'] not in final_df.columns
                    and final_df.index.name == details['index']
                ):
                    final_df = final_df.reset_index()
                if (
                    specs['on'] not in final_df.columns
                    and final_df.index.name == specs['on']
                ):
                    final_df = final_df.reset_index()
                elif specs['on'] in final_df.columns and final_df.index.name == specs['on']:
                    final_df = final_df.copy()
                    final_df.index.name = None
                if specs['on'] not in df.columns and df.index.name == specs['on']:
                    df = df.reset_index()
                elif specs['on'] in df.columns and df.index.name == specs['on']:
                    df = df.copy()
                    df.index.name = None
                right = _drop_merge_suffix_collisions(
                    final_df, df, specs['on'], specs['lsuffix'], specs['rsuffix']
                )
                validate = specs.get('validate')
                normalize = _hstack_normalize_mode(specs)
                if normalize == "casefold":
                    final_df = _merge_on_casefolded_column(
                        final_df,
                        right,
                        on=specs['on'],
                        how=specs['how'],
                        lsuffix=specs['lsuffix'],
                        rsuffix=specs['rsuffix'],
                        validate=validate,
                    )
                else:
                    merge_kwargs = {}
                    if validate is not None:
                        merge_kwargs['validate'] = validate
                    final_df = pd.merge(
                        final_df,
                        right,
                        on=specs['on'],
                        how=specs['how'],
                        suffixes=(specs['lsuffix'], specs['rsuffix']),
                        **merge_kwargs,
                    )

    return _store_frame(final_df)


def _hstack_normalize_mode(specs):
    """Return join-key normaliser for an hstack right specification, or None.

    CIP-001C: only ``casefold`` is supported in v1. Unknown values raise.
    """
    mode = specs.get("normalize")
    if mode is None:
        return None
    if mode == "casefold":
        return "casefold"
    raise ValueError(
        f'Unknown normalize value {mode!r}; v1 supports only "casefold" '
        f"(omit the key for case-sensitive joins)."
    )


def _casefold_join_value(value):
    """Casefold a join key if it is a string; otherwise return unchanged."""
    if isinstance(value, str):
        return value.casefold()
    return value


def _raise_if_casefold_collision(raw_values, *, side, field):
    """Raise if distinct string keys share a casefold (CIP-001C)."""
    buckets = {}
    for raw in raw_values:
        try:
            if pd.isna(raw):
                continue
        except (TypeError, ValueError):
            pass
        if not isinstance(raw, str):
            continue
        folded = raw.casefold()
        buckets.setdefault(folded, set()).add(raw)
    for folded, raws in buckets.items():
        if len(raws) > 1:
            shown = ", ".join(repr(r) for r in sorted(raws))
            raise ValueError(
                f"normalize: casefold collision on {side} join key "
                f"{field!r}: {shown} all casefold to {folded!r}"
            )


def _casefold_display_map(raw_values):
    """Map casefolded key → first-seen raw orthography (unique by caller)."""
    mapping = {}
    for raw in raw_values:
        try:
            if pd.isna(raw):
                continue
        except (TypeError, ValueError):
            pass
        folded = _casefold_join_value(raw)
        if folded not in mapping:
            mapping[folded] = raw
    return mapping


def _join_on_casefolded_index(left, right, *, how, lsuffix, rsuffix):
    """Index-join with temporary casefolded indexes; restore left orthography."""
    left_raw = left.index.copy()
    right_raw = right.index.copy()
    _raise_if_casefold_collision(left_raw, side="left", field="index")
    _raise_if_casefold_collision(right_raw, side="right", field="index")
    left_map = _casefold_display_map(left_raw)
    right_map = _casefold_display_map(right_raw)
    display = {**right_map, **left_map}

    left_work = left.copy()
    right_work = right.copy()
    left_work.index = pd.Index(
        [_casefold_join_value(v) for v in left_raw], name=left.index.name
    )
    right_work.index = pd.Index(
        [_casefold_join_value(v) for v in right_raw], name=right.index.name
    )
    joined = left_work.join(
        right_work, how=how, lsuffix=lsuffix, rsuffix=rsuffix
    )
    joined.index = pd.Index(
        [display.get(v, v) for v in joined.index], name=joined.index.name
    )
    return joined


def _merge_on_casefolded_column(
    left, right, *, on, how, lsuffix, rsuffix, validate=None
):
    """Column merge with temporary casefolded keys; restore left orthography."""
    if not isinstance(on, str):
        raise ValueError(
            "normalize: casefold currently supports a single string "
            f"'on' column, got {on!r}"
        )
    left_raw = left[on]
    right_raw = right[on]
    _raise_if_casefold_collision(left_raw, side="left", field=on)
    _raise_if_casefold_collision(right_raw, side="right", field=on)
    left_map = _casefold_display_map(left_raw)
    right_map = _casefold_display_map(right_raw)
    display = {**right_map, **left_map}

    left_work = left.copy()
    right_work = right.copy()
    left_work[on] = left_raw.map(_casefold_join_value)
    right_work[on] = right_raw.map(_casefold_join_value)
    merge_kwargs = {}
    if validate is not None:
        merge_kwargs["validate"] = validate
    merged = pd.merge(
        left_work,
        right_work,
        on=on,
        how=how,
        suffixes=(lsuffix, rsuffix),
        **merge_kwargs,
    )
    merged[on] = merged[on].map(lambda v: display.get(v, v))
    return merged


def _drop_join_suffix_collisions(left, right, lsuffix, rsuffix):
    """Drop right columns whose suffixed names already exist on left.

    A prior join may have created ``col{rsuffix}``. Joining another frame that
    also has ``col`` would try to create the same name again and raise
    ``MergeError``. Earlier columns win; the colliding right column is dropped.
    """
    if right is None or right.empty:
        return right
    drop = []
    for col in right.columns.intersection(left.columns):
        right_name = f"{col}{rsuffix}" if rsuffix else col
        if right_name in left.columns:
            drop.append(col)
            continue
        if lsuffix:
            left_name = f"{col}{lsuffix}"
            if left_name in left.columns and left_name != col:
                drop.append(col)
    if drop:
        return right.drop(columns=drop)
    return right


def _drop_merge_suffix_collisions(left, right, on, lsuffix, rsuffix):
    """Same collision policy as ``_drop_join_suffix_collisions`` for merges."""
    if right is None or right.empty:
        return right
    on_cols = [on] if isinstance(on, str) else list(on)
    drop = []
    overlap = left.columns.intersection(right.columns)
    for col in overlap:
        if col in on_cols:
            continue
        right_name = f"{col}{rsuffix}" if rsuffix else col
        if right_name in left.columns:
            drop.append(col)
            continue
        if lsuffix:
            left_name = f"{col}{lsuffix}"
            if left_name in left.columns and left_name != col:
                drop.append(col)
    if drop:
        return right.drop(columns=drop)
    return right

def read_stack(details):
    """
    Read data from a horizontal stack of data series, where each source is a single-row DataFrame.
    Returns a single-row DataFrame combining all sources.

    :param details: The details of the data series to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    
    if details.get('type') != 'stack':
        raise ValueError('Expected details type to be "stack".')

    if 'specifications' not in details:
        raise ValueError('Details must include "specifications".')

    # Initialize final DataFrame with one row
    final_df = pd.DataFrame(index=[0])

    # Iterate over each data source in the details
    for specs in details['specifications']:
        # Read each DataFrame using the read_data function
        df, _ = read_data(_propagate_path_context(details, specs))
        
        # Verify we have a DataFrame with exactly one row
        if not isinstance(df, pd.DataFrame):
            raise ValueError('Each specification must result in a DataFrame')
        if len(df.index) != 1:
            raise ValueError(f'Each specification must result in a single row DataFrame. Got {len(df.index)} rows')
            
        # Add columns from this DataFrame to final_df
        for col in df.columns:
            final_df[col] = df[col].iloc[0]

    if len(final_df.columns) == 0:
        raise ValueError('No data sources provided for stack.')

    return _store_frame(final_df)
    

def read_vstack(details):
    """
    Read data from a vertical stack of data sources.

    :param details: The details of the data to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    
    if details.get('type') != 'vstack':
        raise ValueError('Expected details type to be "vstack".')

    # 'specifications' provides the file details for the data sources to be stacked (list of dicts)
    if 'specifications' not in details:
        raise ValueError('Details must include "specifications".')

    dfs = []
    for specs in details['specifications']:
        df, _ = read_data(_propagate_path_context(details, specs))
        dfs.append(df)

    if not dfs:
        raise ValueError('No data sources provided for vstack.')

    # Option for resetting index
    reset_index = details.get('reset_index', False)

    # Perform vertical stacking
    stacked_df = pd.concat(dfs, axis=0, ignore_index=reset_index)
    
    return _store_frame(stacked_df)

def read_series(details):
    """
    Read in the series data from the details given in configuration. A series type is a data frame where the indices aren't unique. If read in as a series, then each entry in each column of data frame is converted to a list, where the number of elements of the list are the number of non-unique elements from the index.

    Nested ``specifications`` may include thin access ``compute:`` (per-row
    ``finalize_data`` only). Column-wide / phase ops after the list-of-values
    reshape belong on the assess path (``Compute.run_pipeline`` /
    ``postcompute`` + ``column_args``) — see CIP-0011.

    :param details: The details of the series data to be read.
    :type details: dict
    :return: The data read in.
    :rtype: pandas.DataFrame
    """
    if "index" not in details:
        raise ValueError('Field "index" missing in data source details for read_series.')
    
    df, _ = read_data(
        details=_propagate_path_context(details, details["specifications"])
    )

    df.set_index(details["index"], inplace=True)
    unique_index = df.index.unique()
    newdf = pd.DataFrame(index=unique_index, columns=[details["index"]] + list(df.columns), dtype="object")
    for ind in unique_index:
        # Compute how many times the index should be repeated.
        ind_length = len(df.loc[ind].index)
        set_value_with_coercion(newdf, ind, details["index"], ind)
        for col in df.columns:
            if isinstance(df.loc[ind, col], pd.Series):
                set_value_with_coercion(
                    newdf, ind, col, df.loc[ind, col].to_list()
                )
            else:
                set_value_with_coercion(
                    newdf, ind, col, [df.loc[ind, col]]
                )
            
    newdf.reset_index(drop=True, inplace=True)
    return _store_frame(newdf)


def _validate_wide_flatten_order(order: str) -> None:
    if order not in ("index_then_field", "field_then_index"):
        errmsg = (
            f'wide_flatten order must be "index_then_field" or '
            f'"field_then_index", got "{order}".'
        )
        log.error(errmsg)
        raise ValueError(errmsg)


def _validate_wide_flatten_index(index, separator: str) -> None:
    if not index.is_unique:
        duplicates = index[index.duplicated()].unique().tolist()
        errmsg = (
            "wide_flatten requires a unique index (cannot unstack "
            f"ambiguously). Duplicate labels: {duplicates}."
        )
        log.error(errmsg)
        raise ValueError(errmsg)
    for label in index:
        label_str = str(label)
        if separator and separator in label_str:
            errmsg = (
                f'wide_flatten separator "{separator}" appears in index '
                f'label "{label_str}". Choose a separator that does not '
                "occur in index strings (v1 policy)."
            )
            log.error(errmsg)
            raise ValueError(errmsg)


def compose_wide_column_name(key, field, *, separator: str = "_", order: str = "index_then_field") -> str:
    """Build a wide column name from index key and field (CIP-0010)."""
    _validate_wide_flatten_order(order)
    key_s, field_s = str(key), str(field)
    if order == "index_then_field":
        return f"{key_s}{separator}{field_s}"
    return f"{field_s}{separator}{key_s}"


def parse_wide_column_name(
    name,
    *,
    separator: str = "_",
    order: str = "index_then_field",
    keys,
    fields=None,
):
    """Parse a wide column name into ``(key, field)`` (CIP-0010 Pattern A).

    ``keys`` are the authoritative index labels (e.g. from ``flattenKeys``).
    Matching prefers longer key strings so one key is not a prefix of another.
    When ``fields`` is given, names must match an exact key/field composition;
    otherwise the remainder after the key+separator is the field name.

    :return: ``(key, field)`` where ``key`` is the object from ``keys``.
    """
    _validate_wide_flatten_order(order)
    name_s = str(name)
    keyed = sorted(list(keys), key=lambda k: len(str(k)), reverse=True)
    if not keyed:
        errmsg = f'Cannot parse wide name "{name_s}": no keys provided.'
        log.error(errmsg)
        raise ValueError(errmsg)

    if fields is not None:
        field_list = list(fields)
        for key in keyed:
            for field in field_list:
                expected = compose_wide_column_name(
                    key, field, separator=separator, order=order
                )
                if name_s == expected:
                    return key, field
        errmsg = (
            f'Cannot parse wide name "{name_s}" with separator={separator!r} '
            f"order={order!r}, keys={list(map(str, keyed))}, "
            f"fields={list(map(str, field_list))}."
        )
        log.error(errmsg)
        raise ValueError(errmsg)

    if order == "index_then_field":
        for key in keyed:
            prefix = f"{key}{separator}"
            if name_s.startswith(prefix) and len(name_s) > len(prefix):
                return key, name_s[len(prefix) :]
    else:
        for key in keyed:
            suffix = f"{separator}{key}"
            if name_s.endswith(suffix) and len(name_s) > len(suffix):
                return name_s[: -len(suffix)], key

    errmsg = (
        f'Cannot parse wide name "{name_s}" with separator={separator!r} '
        f"order={order!r} and keys={list(map(str, keyed))}."
    )
    log.error(errmsg)
    raise ValueError(errmsg)


def wide_flatten_dataframe(
    df: pd.DataFrame,
    *,
    separator: str = "_",
    order: str = "index_then_field",
    columns: list | None = None,
    keys_field: str | None = "flattenKeys",
) -> pd.DataFrame:
    """Reshape many rows into one row with index-augmented column names (CIP-0010).

    Turns an ``N × M`` DataFrame with a **unique** index into a ``1 × (N×M)``
    frame whose column names are ``{index}{separator}{field}`` (or
    ``{field}{separator}{index}`` when ``order`` is ``field_then_index``).

    When ``keys_field`` is set (default ``flattenKeys``), the wide row also
    carries an ordered list of former index labels for Liquid/view loops.
    Pass ``keys_field=None`` to omit that column.

    Empty input (no rows) yields a single empty row (plus empty ``keys_field``
    list when enabled). Optional ``columns`` selects value fields to widen;
    other columns are dropped (not kept as globals).

    v1 policy: ``separator`` must not appear in ``str(index)`` labels so
    names stay unambiguously splittable.

    :param df: Source frame; the current index labels identify each former row.
    :param separator: Joiner between index and field in output names.
    :param order: ``index_then_field`` or ``field_then_index``.
    :param columns: Optional subset of value columns to widen.
    :param keys_field: Column name for the ordered key list, or ``None`` to omit.
    :return: Single-row DataFrame with flat string column names.
    :raises ValueError: On invalid ``order``, non-unique index, unknown
        ``columns``, keys field collision, or separator in an index label.
    """
    _validate_wide_flatten_order(order)

    if not isinstance(df, pd.DataFrame):
        errmsg = f"wide_flatten expects a pandas DataFrame, got {type(df).__name__}."
        log.error(errmsg)
        raise ValueError(errmsg)

    work = df
    if columns is not None:
        missing = [c for c in columns if c not in work.columns]
        if missing:
            errmsg = (
                f"wide_flatten columns not present in DataFrame: {missing}. "
                f"Available columns: {list(work.columns)}."
            )
            log.error(errmsg)
            raise ValueError(errmsg)
        work = work.loc[:, list(columns)]

    _validate_wide_flatten_index(work.index, separator)

    if keys_field is not None and keys_field in work.columns:
        errmsg = (
            f'wide_flatten keys_field "{keys_field}" collides with a value '
            "column. Rename keys_field or omit that column from columns."
        )
        log.error(errmsg)
        raise ValueError(errmsg)

    keys_list = list(work.index)

    if work.shape[0] == 0:
        # One empty row; optional empty key list for Liquid loops.
        if keys_field is None:
            return pd.DataFrame(index=[0])
        return pd.DataFrame({keys_field: [[]]}, index=[0])

    # stack → MultiIndex (index, field); unstack → (field, index)
    if order == "index_then_field":
        try:
            series = work.stack(future_stack=True)
        except TypeError:
            # pandas < 2.1
            series = work.stack()
    else:
        series = work.unstack()

    wide = series.to_frame().T
    wide.columns = [
        separator.join(map(str, col if isinstance(col, tuple) else (col,)))
        for col in wide.columns
    ]
    wide.index = pd.RangeIndex(len(wide))
    if keys_field is not None:
        if keys_field in wide.columns:
            errmsg = (
                f'wide_flatten keys_field "{keys_field}" collides with a '
                "widened column name."
            )
            log.error(errmsg)
            raise ValueError(errmsg)
        wide[keys_field] = [keys_list]
    return wide


def wide_unflatten_dataframe(
    wide: pd.DataFrame,
    *,
    separator: str = "_",
    order: str = "index_then_field",
    keys_field: str | None = "flattenKeys",
    fields: list | None = None,
) -> pd.DataFrame:
    """Inverse of materialized :func:`wide_flatten_dataframe` (CIP-0010 Pattern B).

    Rebuilds a tall frame from a single wide row. Uses ``keys_field`` (default
    ``flattenKeys``) for index labels when present; otherwise keys must be
    recoverable from column names via ``fields`` or parse rules.

    Not the default Save path for catalogs — prefer Pattern A virtual views.
    """
    _validate_wide_flatten_order(order)

    if not isinstance(wide, pd.DataFrame):
        errmsg = (
            f"wide_unflatten expects a pandas DataFrame, got {type(wide).__name__}."
        )
        log.error(errmsg)
        raise ValueError(errmsg)

    if len(wide) == 0:
        return pd.DataFrame()
    if len(wide) != 1:
        errmsg = (
            f"wide_unflatten expects a single wide row, got {len(wide)} rows."
        )
        log.error(errmsg)
        raise ValueError(errmsg)

    row = wide.iloc[0]
    value_columns = [c for c in wide.columns if c != keys_field]

    if keys_field is not None and keys_field in wide.columns:
        keys = list(row[keys_field])
    else:
        keys = None

    if not value_columns:
        if keys is not None:
            return pd.DataFrame(index=pd.Index(keys))
        return pd.DataFrame()

    if keys is None:
        if fields is None:
            errmsg = (
                "wide_unflatten needs keys_field on the wide row or an explicit "
                "fields list to recover keys from column names."
            )
            log.error(errmsg)
            raise ValueError(errmsg)
        # Recover keys by parsing all names with a growing key set from fields.
        # Require fields so each name splits uniquely: try all columns and
        # collect keys from successful parses using fields-only matching after
        # a first pass that discovers keys from field-then-index / known fields.
        discovered = []
        for col in value_columns:
            # Without keys, only field_then_index with fields is ambiguous;
            # require keys_field for robustness unless fields given — then
            # split by matching field suffix/prefix.
            matched = False
            for field in fields:
                if order == "index_then_field":
                    suffix = f"{separator}{field}"
                    if str(col).endswith(suffix) and len(str(col)) > len(suffix):
                        key = str(col)[: -len(suffix)]
                        if key not in discovered:
                            discovered.append(key)
                        matched = True
                        break
                else:
                    prefix = f"{field}{separator}"
                    if str(col).startswith(prefix) and len(str(col)) > len(prefix):
                        key = str(col)[len(prefix) :]
                        if key not in discovered:
                            discovered.append(key)
                        matched = True
                        break
            if not matched:
                errmsg = (
                    f'wide_unflatten cannot recover key from column "{col}" '
                    f"with fields={fields}."
                )
                log.error(errmsg)
                raise ValueError(errmsg)
        keys = discovered

    _validate_wide_flatten_index(pd.Index(keys), separator)

    field_names = list(fields) if fields is not None else None
    if field_names is None:
        field_names = []
        for col in value_columns:
            _, field = parse_wide_column_name(
                col, separator=separator, order=order, keys=keys, fields=None
            )
            if field not in field_names:
                field_names.append(field)

    tall = pd.DataFrame(index=pd.Index(keys), columns=field_names, dtype="object")
    for col in value_columns:
        key, field = parse_wide_column_name(
            col, separator=separator, order=order, keys=keys, fields=field_names
        )
        set_value_with_coercion(tall, key, field, row[col])
    return _store_frame(tall)


def wide_view_get(
    data,
    wide_name: str,
    *,
    separator: str = "_",
    order: str = "index_then_field",
    keys=None,
    fields=None,
):
    """Get a tall-store cell via a wide column name (CIP-0010 Pattern A).

    Does not reshape ``data``. For :class:`~lynguine.assess.data.CustomDataFrame`
    uses focus ``set_index`` / ``set_column`` / ``get_value``; for a plain
    DataFrame uses label-based ``.at``.
    """
    if keys is None:
        keys = list(data.index)
    key, field = parse_wide_column_name(
        wide_name, separator=separator, order=order, keys=keys, fields=fields
    )
    if hasattr(data, "get_value") and hasattr(data, "set_index") and hasattr(data, "set_column"):
        data.set_index(key)
        data.set_column(field)
        return data.get_value()
    return data.at[key, field]


def wide_view_set(
    data,
    wide_name: str,
    value,
    *,
    separator: str = "_",
    order: str = "index_then_field",
    keys=None,
    fields=None,
):
    """Set a tall-store cell via a wide column name (CIP-0010 Pattern A).

    Does not reshape ``data``. Shape (nrows, ncols) is unchanged.
    """
    if keys is None:
        keys = list(data.index)
    key, field = parse_wide_column_name(
        wide_name, separator=separator, order=order, keys=keys, fields=fields
    )
    if hasattr(data, "set_value") and hasattr(data, "set_index") and hasattr(data, "set_column"):
        data.set_index(key)
        data.set_column(field)
        data.set_value(value)
        return data
    set_value_with_coercion(data, key, field, value)
    return data


def _nested_tall_index_column(specifications):
    """Return nested ``index`` column name for tall identity, if a string."""
    if not isinstance(specifications, dict):
        return None
    nested = specifications.get("index")
    if isinstance(nested, dict):
        nested = nested.get("name")
    if isinstance(nested, str):
        return nested
    return None


def read_wide_flatten(details):
    """
    Read a nested data source then wide-flatten to one row (CIP-0010).

    Loads ``specifications`` via ``read_data`` (so nested ``compute`` runs
    through ``finalize_data``), promotes a nested tall index when needed,
    then applies :func:`wide_flatten_dataframe`. The outer ``finalize_data``
    in :func:`read_data` may then run ``compute`` on the wide row.

    This is a **materialized snapshot** (Pattern B). For editable catalogs,
    prefer tall store + :func:`wide_view_get` / :func:`wide_view_set` (Pattern A).

    :param details: Must include ``type: wide_flatten`` and ``specifications``.
        Optional: ``separator`` (default ``_``), ``order`` (default
        ``index_then_field``), ``columns``, ``index`` (label of the singleton
        wide row — same role as wrapping ``index`` on ``stack`` / ``local``;
        omit for legacy ``0``), ``keys_field`` (default ``flattenKeys``; set
        false/null to omit). Tall identity before flatten comes from nested
        ``specifications.index`` (column promoted via ``set_index``) or from
        the nested frame's existing index.
    :type details: dict
    :return: Single-row DataFrame with index-augmented column names.
    :rtype: pandas.DataFrame
    """
    if details.get("type") != "wide_flatten":
        raise ValueError('Expected details type to be "wide_flatten".')

    if "specifications" not in details:
        raise ValueError('Details must include "specifications".')

    specs = details["specifications"]
    df, _ = read_data(details=_propagate_path_context(details, specs))

    # Tall identity (Phase 3 / REQ-000C): nested index column, not outer index.
    tall_col = _nested_tall_index_column(specs)
    if tall_col is not None and tall_col in df.columns:
        df = df.set_index(tall_col, drop=True)

    separator = details.get("separator", "_")
    order = details.get("order", "index_then_field")
    columns = details.get("columns")
    if "keys_field" in details:
        keys_field = details["keys_field"]
        if keys_field is False:
            keys_field = None
    else:
        keys_field = "flattenKeys"

    log.debug(
        f"wide_flatten: separator={separator!r} order={order!r} "
        f"input_rows={len(df.index)} input_cols={len(df.columns)} "
        f"columns_subset={columns} keys_field={keys_field!r} "
        f"tall_index_column={tall_col!r}"
    )

    wide = wide_flatten_dataframe(
        df,
        separator=separator,
        order=order,
        columns=columns,
        keys_field=keys_field,
    )

    # Singleton result label (wrapping index); omit → legacy RangeIndex 0.
    if "index" in details:
        result_label = details["index"]
        if not isinstance(result_label, str):
            errmsg = (
                "wide_flatten wrapping index must be a string label for the "
                f"singleton wide row, got {type(result_label).__name__}."
            )
            log.error(errmsg)
            raise ValueError(errmsg)
        wide.index = pd.Index([result_label])

    log.debug(
        f"wide_flatten: output_rows={len(wide.index)} "
        f"output_cols={len(wide.columns)} "
        f"result_index={list(wide.index)!r}"
    )
    return wide


ROW_NUMBER_INDEX = "row_number"
DEFAULT_ROW_NUMBER_NAME = "row"


def row_number_index_name(details) -> str | None:
    """Return the column name for a generated row-number index, or None.

    ``index: {type: row_number, name: row}`` asks for the rows to be numbered
    from zero, for sources that have no natural key. ``name`` is optional and
    defaults to ``row``. The older mapping form without ``type`` only names an
    existing column, so it returns None.
    """
    index = details.get("index") if hasattr(details, "get") else None
    if not isinstance(index, dict) or "type" not in index:
        return None
    if index["type"] != ROW_NUMBER_INDEX:
        raise ValueError(
            f'Unknown index type {index["type"]!r}; the supported type is '
            f'"{ROW_NUMBER_INDEX}".'
        )
    unknown = sorted(str(key) for key in set(index) - {"type", "name"})
    if unknown:
        raise ValueError(
            f'Unknown keys in {ROW_NUMBER_INDEX} index: {", ".join(unknown)}.'
        )
    name = index.get("name", DEFAULT_ROW_NUMBER_NAME)
    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            f'The name of a {ROW_NUMBER_INDEX} index must be a non-empty string.'
        )
    return name


def _add_row_numbers(df, name) -> pd.DataFrame:
    """Return ``df`` with a leading column ``name`` numbering its rows from 0."""
    if not isinstance(df, pd.DataFrame):
        raise ValueError(
            f"A {ROW_NUMBER_INDEX} index needs a table with rows, "
            f"not {type(df).__name__}."
        )
    # A named index (e.g. from parquet) is data: keep it as a column.
    keep_index = any(level is not None for level in df.index.names)
    df = df.reset_index(drop=not keep_index)
    if name in df.columns:
        raise ValueError(
            f'Cannot add {ROW_NUMBER_INDEX} index "{name}": the source already '
            f'has a column called "{name}". Choose another name, or use '
            f'"index: {name}" to index by that column.'
        )
    df.insert(0, name, range(len(df)))
    return df


def _first_source_row_number_name(details) -> str | None:
    """Row-number index name declared by the leftmost source of an hstack."""
    specs = details.get("specifications")
    if not isinstance(specs, list) or not specs or not isinstance(specs[0], dict):
        return None
    if specs[0].get("type") == "hstack":
        return _first_source_row_number_name(specs[0])
    return row_number_index_name(specs[0])


def _index_column(details):
    """Declared index column, unwrapping the mapping forms of ``index``."""
    index = details.get("index")
    if isinstance(index, dict):
        return row_number_index_name(details) or index.get("name")
    return index


def _check_duplicate_index(df, details) -> None:
    """Raise if ``on_duplicate_index: raise`` is set and index values repeat."""
    policy = details.get("on_duplicate_index", "keep_first")
    if policy not in ("keep_first", "raise"):
        raise ValueError(
            f'Unknown on_duplicate_index value {policy!r}; use "keep_first" '
            'or "raise".'
        )
    if policy == "keep_first" or not isinstance(df, pd.DataFrame):
        return
    name = _index_column(details)
    if name is None:
        raise ValueError('"on_duplicate_index: raise" needs a declared "index".')
    values = pd.Index(df[name]) if name in df.columns else df.index
    if not values.is_unique:
        raise ValueError(describe_duplicate_index(values, name))


def describe_duplicate_index(values, name) -> str:
    """Describe repeated index values: the column, the rows lost and examples."""
    repeated = values[values.duplicated(keep="first")]
    distinct = list(repeated.unique())
    examples = ", ".join(str(value) for value in distinct[:5])
    if len(distinct) > 5:
        examples += ", ..."
    return (
        f'Index column "{name}" has repeated values: keeping the first row for '
        f"each value would drop {len(repeated)} of {len(values)} rows. "
        f"Repeated values include: {examples}."
    )


def read_data(details):
    """
    Read in the data from the details given in configuration.

    :param details: The details of the data to be read.
    :type details: dict
    :return: The data read in.
    :rtype: pandas.DataFrame
    """
    checks = details.get("projection_checks") if isinstance(details, dict) else None
    if checks:
        # CIP-0033: the composed check needs what every partial leaf saw.
        ledger = _ProjectionLedger()
        unchecked = {k: v for k, v in details.items() if k != "projection_checks"}
        df, finalized = read_data(_with_projection_ledger(unchecked, ledger))
        _check_projection(checks, ledger)
        if isinstance(finalized, dict):
            finalized.pop(_PROJECTION_LEDGER_KEY, None)
        return df, finalized
    row_number_name = row_number_index_name(details)
    if row_number_name is None:
        df, finalized = _read_and_finalize(details)
    else:
        ftype = details.get("type")
        if ftype in ("wide_flatten", "series"):
            raise ValueError(
                f'A {ROW_NUMBER_INDEX} index is not supported for type "{ftype}".'
            )
        # Readers and joins then see an ordinary index column. The caller's
        # details keep the declaration, so a second read numbers rows again.
        details = {**details, "index": row_number_name}
        if ftype != "hstack":
            df, finalized = _read_and_finalize(details, row_number_name)
        elif _first_source_row_number_name(details) == row_number_name:
            # e.g. an inherited input: the first source already numbers its rows.
            df, finalized = _read_and_finalize(details)
        else:
            raise ValueError(
                f"For an hstack, declare the {ROW_NUMBER_INDEX} index on the "
                "first source, and use its name as the hstack index."
            )
    _check_duplicate_index(df, details)
    return df, finalized


def _read_and_finalize(details, row_number_name=None):
    """Read ``details`` with the reader for its ``type``, then finalize.

    When ``row_number_name`` is given, rows are numbered as read, before
    ``finalize_data`` renames, selects or computes anything.
    """
    if "type" in details:
        ftype = details["type"]
    else:
        raise ValueError(f'Field "type" missing in data source details for read_data, details are given as "{", ".join(details)}".')

    plugin_df = try_read_registered_type(details, ftype)
    if plugin_df is not None:
        if row_number_name is not None:
            plugin_df = _add_row_numbers(plugin_df, row_number_name)
        return finalize_data(plugin_df, details)

    if ftype == "auto":
        df = read_auto(details)
    elif ftype == "stack":
        df = read_stack(details)
    elif ftype == "hstack":
        df = read_hstack(details)
    elif ftype == "vstack":
        df = read_vstack(details)
    elif ftype == "stack":
        df = read_vstack(details)
    elif ftype == "series":
        df = read_series(details)
    elif ftype == "wide_flatten":
        df = read_wide_flatten(details)
        # ``columns`` here means fields to widen, not store columns to ensure.
        # Drop flatten-only keys before finalize_data so it does not inject
        # tall names (title, complete, …) onto the wide row.  Restore wrapping
        # ``index`` on the returned interface so CustomDataFrame._finalize_df
        # still sees the singleton label (REQ-000C / CIP-0010 Phase 3).
        finalize_details = {
            k: v
            for k, v in details.items()
            if k not in ("columns", "keys_field", "order", "separator", "index")
        }
        df, finalized = finalize_data(df, finalize_details)
        if "index" in details:
            finalized["index"] = details["index"]
        return df, finalized
    elif ftype == "excel":
        df = read_excel(details)
    elif ftype == "gsheet":
        df = read_gsheet(details)
    elif ftype == "yaml":
        df = read_yaml(details)
    elif ftype == "csv":
        df = read_csv(details)
    elif ftype == "parquet":
        df = read_parquet(details)
    elif ftype == "json":
        df = read_json(details)
    elif ftype == "bibtex":
        df = read_bibtex(details)
    elif ftype == "markdown":
        df = read_markdown(details)
    elif ftype == "list":
        filelist = details.get("filename", [])
        base_dir = details.get("base_directory", "")
        if base_dir:
            filelist = [os.path.join(base_dir, f) for f in filelist]
        filelist = [confine_configured_path(f, details) for f in filelist]
        df = read_list(filelist)
    elif ftype == "yaml_directory":
        df = read_yaml_directory(details)
    elif ftype == "json_directory":
        df = read_json_directory(details)
    elif ftype == "markdown_directory":
        df = read_markdown_directory(details)
    elif ftype == "directory":
        df = read_plain_directory(details)
    elif ftype == "meta_directory":
        df = read_meta_directory(details)
    elif ftype == "bibtex_directory":
        df = read_bibtex_directory(details)
    elif ftype == "docx_directory":
        df = read_docx_directory(details)
    elif ftype == "parquet_directory":
        df = read_parquet_directory(details)
    elif ftype == "local":
        df = read_local(details)
    elif ftype == "fake":
        df = read_fake(details)
    else:
        errmsg = unknown_io_type_message("read_data", ftype)
        log.error(errmsg)        
        raise ValueError(errmsg)
    if row_number_name is not None:
        df = _add_row_numbers(df, row_number_name)
    return finalize_data(df, details)

def read_auto(details):
    """
    Read in the data from the details given in configuration. Use the file extension to determine the type of data to read.

    :param details: The details of the data to be read.
    :type details: dict
    :return: The data read in.
    :rtype: pandas.DataFrame
    """
    if "filename" in details:
        filename = details["filename"]
        ext = os.path.splitext(filename)[1]
        if ext == ".yaml" or ext == ".yml":
            return read_yaml(details)
        elif ext == ".json":
            return read_json(details)
        elif ext == ".csv":
            return read_csv(details)
        elif ext == ".parquet":
            return read_parquet(details)
        elif ext == ".bib" or ext == ".bibtex":
            return read_bibtex(details)
        elif ext == ".md" or ext == ".markdown":
            return read_markdown(details)
        elif ext == ".xls" or ext == ".xlsx":
            return read_excel(details)
        elif ext == ".docx":
            return read_docx(details)
    else:
        raise ValueError('Field "filename" missing in data source details for read_auto.')

def convert_data(read_details, write_details):
    """
    Convert a data set from one form to another.

    :param read_details: The details of the data to be read.
    :type read_details: dict
    :param write_details: The details of the data to be written.
    :type write_details: dict
    """
    data, details = read_data(read_details)
    write_data(data, write_details)


def data_exists(details):
    """
    Check if a particular data structure exists or needs to be created.

    :param details: The details of the data to be checked.
    :type details: dict
    :return: Whether the data exists or not.
    :rtype: bool
    """
    if "type" in details and details["type"] == "local": # this data isn't stored in a file
        return True
    if "type" in details and details["type"] == "gsheet":
        raise NotImplementedError(
            "Haven't yet implemented check for existence fo particular google sheets."
        )

    if "source" in details:
        sources = details["source"]
        available = True
        if type(sources) is not list:
            sources = [sources]
        for source in sources:
            directory = confine_configured_path(
                os.path.expandvars(source["directory"]), details
            )
            if not os.path.exists(directory):
                log.error(f'Missing directory "{directory}".')
                available = False
        return available

    if "filename" in details:
        filename = extract_full_filename(details)
        if os.path.exists(filename):
            return True
        else:
            return False
    
    else:
        log.error("Unhandled data source availability type.")
        return False


def load_or_create_df(details, index):
    """
    Load in a data frame or create it if it doesn't exist yet.

    :param details: The details of the data to be loaded or created.
    :type details: dict
    :param index: The index to be used if the data frame needs to be created.
    :type index: pandas.Index
    :return: The data frame.
    """
    if data_exists(details):
        return read_data(details)
    elif index is not None:
        log.debug(f'Creating new DataFrame from index as "{details}" is not found.')
        if "columns" in details:
            df = pd.DataFrame(index=index, columns=[index.name] + details["columns"])
            df[index.name] = index
        else:
            df = pd.DataFrame(index=index, data=index)
            df.index.name = index.name
        return finalize_data(df, details)
    else:
        raise FileNotFoundError(f'Could not find file "{extract_full_filename(details)}" and no index was provided to create it.')


def globals_data(details, index=None):
    """
    Load in the globals data to a data frame.

    :param details: The details of the data to be loaded.
    :type details: dict
    
    """
    # don't do it in the standard way as we don't want the index to be a column
    # if "index" in details:
    #     index_column_name = details["index"]
    # else:
    #     index_column_name = "index"
    # if data_exists(details):
    #     df, details = read_data(details)
    #     df.set_index(index_column_name, inplace=True)
    #     return df, details
    # elif index is not None:
    #     log.debug(f"Creating new globals DataFrame from index as \"{details}\" is not found.")
    #     if "columns" in details:
    #         df = pd.DataFrame(index=pd.Index(data=index, name=index_column_name), columns=details["columns"])
    #     else:
    #         raise ValueError(f"Field \"columns\" must be provided in globals.")
    #     return finalize_data(df, details)
    # else:
    #     raise FileNotFoundError(
    #         errno.ENOENT,
    #         os.strerror(errno.ENOENT), filename
    #         )

    return load_or_create_df(details, index)


def cache(details, index=None):
    """
    Load in the cache data to a data frame.

    :param details: The details of the data to be loaded.
    :type details: dict
    """
    return load_or_create_df(details, index)


def scores(details, index=None):
    """
    Load in the score data to data frames.

    :param details: The details of the data to be loaded.
    :type details: dict
    """
    return load_or_create_df(details, index)


def series(details, index=None):
    """
    Load in a series to data frame

    :param details: The details of the data to be loaded.
    :type details: dict
    """
    if data_exists(details):
        return read_data(details)
    elif index is not None:
        log.debug(
            f'Creating new DataFrame for write data from index as "{details}" is not found.'
        )
        return finalize_data(pd.DataFrame(index=index, data=index), details)
    else:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), details)


def _store_index_name(details) -> str | None:
    idx = details.get("index") if isinstance(details, dict) else None
    if isinstance(idx, dict):
        return row_number_index_name(details) or idx.get("name")
    if isinstance(idx, str):
        return idx
    return None


def _as_pandas(df) -> pd.DataFrame:
    if hasattr(df, "to_pandas"):
        return df.to_pandas()
    return df


def explode_list_field(
    df,
    field,
    inherit=None,
    index=None,
    drop_incomplete=False,
    incomplete_field="embedding",
    source=None,
    position=None,
    key=None,
    key_separator=":",
) -> pd.DataFrame:
    """Expand a list-of-mappings column into one row per item (CIP-0014).

    Parent columns listed in *inherit* are copied onto every child row.
    The list field itself is not kept. Child mapping keys become columns.
    When *drop_incomplete* is True, child rows missing *incomplete_field*
    (None/NaN) are omitted so partial runs do not write incomplete rows.

    For items without a key of their own (CIP-0035), *field* may be a list
    of fields exploded into one grain; *source* names the column recording
    which field each child came from, *position* the column holding its
    1-based place in its own list, and *key* the columns joined by
    *key_separator* to build the *index* column.
    """
    fields = [field] if isinstance(field, str) else list(field)
    if not fields or len(set(fields)) != len(fields):
        raise ValueError(
            f"explode field must be a string or a non-empty list of distinct "
            f"strings, got {field!r}."
        )
    if len(fields) > 1 and not source:
        raise ValueError(
            f'explode over several fields {fields} needs "source" to name the '
            "column recording which field each child came from."
        )
    if key is not None:
        key = [key] if isinstance(key, str) else list(key)
        if not key:
            raise ValueError("explode key must be a non-empty list of columns.")
        if not index:
            raise ValueError('explode key needs an index name to build.')
    work = _as_pandas(df).copy()
    if work.index.name and work.index.name not in work.columns:
        work = work.reset_index()
    present = [f for f in fields if f in work.columns]
    if not present:
        # Already-tall stores (e.g. DODS chunks.yml after a prior Save) keep
        # ``explode:`` in the interface for the next write path; missing field
        # means the list was materialized earlier — reload as-is (CIP-0020).
        log.warning(
            f'explode field "{field}" is not a column '
            f"(have {list(work.columns)}); skipping explode on read."
        )
        return work
    if len(present) != len(fields):
        missing = [f for f in fields if f not in work.columns]
        errmsg = (
            f"explode fields {missing} are not columns while {present} are "
            f"(have {list(work.columns)})."
        )
        log.error(errmsg)
        raise ValueError(errmsg)
    inherit = list(inherit or [])
    added = [c for c in (source, position) if c]
    if key is not None:
        added.append(index)
    if len(set(added)) != len(added):
        raise ValueError(
            f"explode source, position and built index must differ, got {added}."
        )
    clash = [c for c in added if c in inherit]
    if clash:
        raise ValueError(
            f"explode columns {clash} are also listed in inherit; "
            "choose different names."
        )
    missing_inherit = [c for c in inherit if c not in work.columns]
    if missing_inherit:
        log.warning(
            f"explode inherit columns not present, skipping: {missing_inherit} "
            f"(have {list(work.columns)})."
        )
        inherit = [c for c in inherit if c in work.columns]

    rows = []
    for _, parent in work.iterrows():
        parent_vals = {c: parent[c] for c in inherit}
        for fname in fields:
            items = parent[fname]
            if items is None or (isinstance(items, float) and pd.isna(items)):
                items = []
            elif isinstance(items, np.ndarray):
                items = items.tolist()
            if not isinstance(items, (list, tuple)):
                errmsg = (
                    f'explode field "{fname}" must be a list of mappings, '
                    f"got {type(items).__name__}."
                )
                log.error(errmsg)
                raise ValueError(errmsg)
            for pos, item in enumerate(items, start=1):
                if hasattr(item, "to_dict"):
                    item = item.to_dict()
                if not isinstance(item, dict):
                    errmsg = (
                        f'explode field "{fname}" items must be mappings, '
                        f"got {type(item).__name__}."
                    )
                    log.error(errmsg)
                    raise ValueError(errmsg)
                item_clash = [c for c in added if c in item]
                if item_clash:
                    errmsg = (
                        f'explode columns {item_clash} are already keys of items '
                        f'in field "{fname}"; choose different names.'
                    )
                    log.error(errmsg)
                    raise ValueError(errmsg)
                row = dict(parent_vals)
                row.update(item)
                if source:
                    row[source] = fname
                if position:
                    row[position] = pos
                if key is not None:
                    row[index] = _explode_key(row, key, key_separator)
                rows.append(row)

    out = pd.DataFrame(rows)
    if drop_incomplete and not out.empty:
        if incomplete_field not in out.columns:
            out = out.iloc[0:0]
        else:
            keep_mask = out[incomplete_field].map(lambda v: not _is_missing_cell(v))
            out = out.loc[keep_mask]
    if index:
        if out.empty:
            if index not in out.columns:
                out[index] = pd.Series(dtype=object)
            out = out.set_index(index, drop=False)
            out.index.name = index
            return out
        if index not in out.columns:
            errmsg = f'explode index "{index}" is not a key on exploded rows.'
            log.error(errmsg)
            raise ValueError(errmsg)
        if out[index].duplicated().any():
            dups = out.loc[out[index].duplicated(), index].unique().tolist()
            errmsg = f'explode index "{index}" is not unique: {dups}.'
            log.error(errmsg)
            raise ValueError(errmsg)
        out = out.set_index(index, drop=False)
        out.index.name = index
    return out


def _explode_key(row, key, separator) -> str:
    """Join the *key* columns of an exploded *row* into one index value."""
    parts = []
    for col in key:
        if col not in row:
            errmsg = f'explode key column "{col}" is not on exploded rows.'
            log.error(errmsg)
            raise ValueError(errmsg)
        val = row[col]
        if _is_missing_cell(val):
            errmsg = f'explode key column "{col}" is missing on a row: {row!r}.'
            log.error(errmsg)
            raise ValueError(errmsg)
        parts.append(str(val))
    return separator.join(parts)


EXPLODE_SPEC_KEYS = frozenset(
    {
        "field",
        "inherit",
        "index",
        "drop_incomplete",
        "incomplete_field",
        "source",
        "position",
        "key",
        "key_separator",
    }
)


def explode_fields(spec) -> list:
    """List of list-valued fields named by an ``explode`` mapping's ``field``."""
    if not isinstance(spec, dict) or "field" not in spec:
        return []
    field = spec["field"]
    return [field] if isinstance(field, str) else list(field or [])


def explode_from_spec(df, spec, index=None, *, apply_drop_incomplete=True):
    """Validate an ``explode`` mapping and apply it to *df* (CIP-0014, CIP-0035).

    *index* is the child index name chosen by the caller (store ``index`` or
    ``explode.index``). Unknown keys raise so that a misspelt option is not
    silently ignored.
    """
    if not isinstance(spec, dict) or "field" not in spec:
        raise ValueError('explode must be a mapping with "field".')
    unknown = sorted(str(k) for k in set(spec) - EXPLODE_SPEC_KEYS)
    if unknown:
        raise ValueError(
            f"Unknown keys in explode: {', '.join(unknown)}. Allowed keys are "
            f"{', '.join(sorted(EXPLODE_SPEC_KEYS))}."
        )
    kwargs = {}
    if apply_drop_incomplete:
        kwargs["drop_incomplete"] = bool(spec.get("drop_incomplete", False))
        kwargs["incomplete_field"] = spec.get("incomplete_field", "embedding")
    return explode_list_field(
        df,
        field=spec["field"],
        inherit=spec.get("inherit"),
        index=index,
        source=spec.get("source"),
        position=spec.get("position"),
        key=spec.get("key"),
        key_separator=spec.get("key_separator", ":"),
        **kwargs,
    )


def _packable_cell(val):
    if isinstance(val, np.ndarray):
        return val.tolist()
    if pd.isna(val) if np.ndim(val) == 0 else False:
        return val
    return val


def _empty_packed_frame(columns, index_value, index_name) -> pd.DataFrame:
    """One corpus row with empty array cells for each packed column."""
    packed = {dest: [[]] for dest in columns}
    idx_name = index_name or "Name"
    out = pd.DataFrame(packed, index=pd.Index([index_value], name=idx_name))
    if idx_name not in out.columns:
        out.insert(0, idx_name, index_value)
    return out


def pack_dataframe(
    df,
    columns,
    index_value="corpus",
    index_name="Name",
    drop_incomplete=False,
    incomplete_field="embedding",
) -> pd.DataFrame:
    """Stack selected columns into one row of aligned array cells (CIP-0014)."""
    work = _as_pandas(df).copy()
    if not isinstance(columns, dict) or not columns:
        raise ValueError('pack.columns must be a mapping of dest: source.')
    if work.empty:
        return _empty_packed_frame(columns, index_value, index_name)
    missing = [src for src in columns.values() if src not in work.columns]
    if missing:
        only_incomplete = (
            drop_incomplete
            and incomplete_field in set(columns.values())
            and set(missing) == {incomplete_field}
        )
        if only_incomplete:
            # Extract-only Save: explode has phrase/doc_id but no embedding yet.
            return _empty_packed_frame(columns, index_value, index_name)
        errmsg = f"pack source columns not present: {missing}."
        log.error(errmsg)
        raise ValueError(errmsg)

    check = incomplete_field if incomplete_field in set(columns.values()) else None
    if check is not None:
        mask = work[check].isna()
        if mask.any() and not drop_incomplete:
            errmsg = (
                f"pack: {int(mask.sum())} row(s) missing {check}; "
                "set drop_incomplete: true to skip them."
            )
            log.error(errmsg)
            raise ValueError(errmsg)
        if drop_incomplete:
            work = work.loc[~mask]
    if work.empty:
        return _empty_packed_frame(columns, index_value, index_name)

    packed = {}
    for dest, src in columns.items():
        packed[dest] = [[_packable_cell(v) for v in work[src].tolist()]]
    idx_name = index_name or "Name"
    out = pd.DataFrame(packed, index=pd.Index([index_value], name=idx_name))
    if idx_name not in out.columns:
        out.insert(0, idx_name, index_value)
    return out


def _drop_nested_keys(cell, drop):
    """Return a copy of *cell* without mapping keys in *drop*."""
    if isinstance(cell, np.ndarray):
        cell = cell.tolist()
    if isinstance(cell, list):
        return [_drop_nested_keys(item, drop) for item in cell]
    if isinstance(cell, dict):
        return {
            key: _drop_nested_keys(val, drop)
            for key, val in cell.items()
            if key not in drop
        }
    return cell


def omit_nested_keys_frame(df, details):
    """Copy list-of-dict cells without bulky nested keys (CIP-0014 write).

    ``omit_nested_keys`` maps a column name to keys to strip, e.g.
    ``extraction_phrases: [embedding]``. The source frame is not mutated, so
    in-memory embeddings remain available for pack on the same Save.
    """
    spec = details.get("omit_nested_keys") if isinstance(details, dict) else None
    if not spec or not isinstance(spec, dict):
        return df
    work = _as_pandas(df).copy()
    for col, keys in spec.items():
        if col not in work.columns:
            continue
        if isinstance(keys, str):
            drop = {keys}
        else:
            drop = set(keys)
        work[col] = [_drop_nested_keys(cell, drop) for cell in work[col].tolist()]
    return work


def omit_columns_frame(df, details):
    """Drop write-only-ignored columns (e.g. embedding) without mutating source."""
    names = details.get("omit_columns") if isinstance(details, dict) else None
    if not names:
        return df
    work = _as_pandas(df)
    drop = [col for col in names if col in work.columns]
    if not drop:
        return df
    return work.drop(columns=drop)


def reshape_for_write(df, details) -> pd.DataFrame:
    """Apply CIP-0014 explode / pack declared on a store, then write."""
    frame = _as_pandas(df)
    if "explode" in details:
        spec = details["explode"]
        frame = explode_from_spec(
            frame,
            spec,
            index=_store_index_name(details)
            or (spec.get("index") if isinstance(spec, dict) else None),
        )
    if "pack" in details and isinstance(details["pack"], dict):
        spec = details["pack"]
        if "columns" not in spec:
            raise ValueError('pack must include "columns" mapping dest: source.')
        frame = pack_dataframe(
            frame,
            columns=spec["columns"],
            index_value=spec.get("index_value", "corpus"),
            index_name=_store_index_name(details) or spec.get("index_name") or "Name",
            drop_incomplete=bool(spec.get("drop_incomplete", False)),
            incomplete_field=spec.get("incomplete_field", "embedding"),
        )
    return frame


def store_stat(details) -> dict:
    """File facts for a named store without loading the table (CIP-0015)."""
    filename = extract_full_filename(details)
    logical = details.get("type")
    if not logical:
        try:
            logical = extract_file_type(filename)
        except ValueError:
            logical = None
    if logical == "parquet":
        codec = details.get("compress") or "snappy"
        if os.path.exists(filename):
            try:
                codec = parquet_codec_from_file(filename)
            except PyArrowMissingError:
                pass
    else:
        codec = resolve_text_codec(filename, details.get("compress"))
    abs_path = os.path.abspath(filename)
    if not os.path.exists(filename):
        return {
            "path": abs_path,
            "exists": False,
            "mtime": None,
            "size_bytes": 0,
            "codec": codec,
            "logical_type": logical,
            "role": details.get("role"),
        }
    st = os.stat(filename)
    mtime = datetime.fromtimestamp(st.st_mtime, tz=datetime.now().astimezone().tzinfo)
    return {
        "path": abs_path,
        "exists": True,
        "mtime": mtime.isoformat(),
        "size_bytes": st.st_size,
        "codec": codec,
        "logical_type": logical,
        "role": details.get("role"),
    }


def write_data(df, details):
    """
    Write the data using the details given in configuration.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the data to be written.
    :type details: dict
    """
    if "type" in details:
        ftype = details["type"]
    else:
        log.error('Field "type" missing in data source details for write_data.')
        return

    if ftype == "parquet_directory":
        errmsg = (
            'Type "parquet_directory" is read-only; write each file with '
            '"type: parquet" (CIP-0037).'
        )
        log.error(errmsg)
        raise ReadOnlyIOTypeError(errmsg)

    df = reshape_for_write(df, details)
    df = omit_nested_keys_frame(df, details)
    df = omit_columns_frame(df, details)

    if try_write_registered_type(df, details, ftype):
        return

    if ftype == "excel":
        write_excel(df, details)
    elif ftype == "gsheet":
        write_gsheet(df, details)
    elif ftype == "csv":
        write_csv(df, details)
    elif ftype == "parquet":
        write_parquet(df, details)
    elif ftype == "json":
        write_json(df, details)
    elif ftype == "bibtex":
        write_bibtex(df, details)
    elif ftype == "yaml":
        write_yaml(df, details)
    elif ftype == "markdown":
        write_markdown(df, details)
    elif ftype == "yaml_directory":
        write_yaml_directory(df, details)
    elif ftype == "markdown_directory":
        write_markdown_directory(df, details)
    elif ftype == "meta_directory":
        write_meta_directory(df, details)
    else:
        errmsg = unknown_io_type_message("write_data", ftype)
        log.error(errmsg)
        raise ValueError(errmsg)

