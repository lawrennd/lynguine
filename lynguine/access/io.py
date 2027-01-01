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
# Imports marked ``noqa: F401`` look unused here, but the modules split from this one
# (``_tabular``, ``_yaml_markdown`` and so on) reach them through ``_facade()``, and
# tests patch some of them on this module. Removing one breaks those modules (CIP-0042).
import errno
import fnmatch  # noqa: F401
import functools  # noqa: F401
import glob  # noqa: F401
import gzip  # noqa: F401
import json  # noqa: F401
import os
import re  # noqa: F401
from datetime import datetime

import bibtexparser as bp  # noqa: F401
import frontmatter  # noqa: F401
import numpy as np  # noqa: F401
import pandas as pd
import pypandoc  # noqa: F401
import yaml  # noqa: F401

from ..config.context import Context
from ..config.interface import Interface
from ..log import Logger
from ..util.dataframe import (
    is_missing_store_value,  # noqa: F401
    reorder_dataframe,  # noqa: F401
    set_value_with_coercion,
    to_store_dtypes,  # noqa: F401
)
from ..util.misc import (
    extract_file_type,
    extract_full_filename,
    extract_root_directory,  # noqa: F401
    remove_nan,  # noqa: F401
    reorder_dictionary,  # noqa: F401
    sub_path_environment,  # noqa: F401
)

# CIP-0030 facade re-exports, from here to ``io_types``.
from ._bibtex_tex import (  # noqa: E402,F401
    read_bibtex,
    read_bibtex_file,
    read_docx,
    read_docx_file,
    read_file,
    read_talk_file,
    read_talk_include_file,
    read_txt_file,
    write_bibtex,
    write_bibtex_file,
    write_docx_file,
    write_tex_file,
)
from ._directory import (  # noqa: E402,F401
    _matches_exclude,
    _relative_posix,
    _store_path_fields,
    default_file_reader,
    default_file_writer,
    directory_readers,
    directory_writers,
    gdrf_,
    gdwf_,
    populate_directory_readers,
    populate_directory_writers,
    read_bibtex_directory,
    read_directory,
    read_docx_directory,
    read_json_directory,
    read_markdown_directory,
    read_meta_directory,
    read_parquet_directory,
    read_plain_directory,
    read_yaml_directory,
    update_store_fields,
    write_directory,
    write_json_directory,
    write_markdown_directory,
    write_meta_directory,
    write_yaml_directory,
)
from ._gsheet import (  # noqa: E402,F401
    _get_google_sheets_config,
    _require_gspread,
    extract_sheet,
    read_gsheet,
    write_gsheet,
)
from ._stack import (  # noqa: E402,F401
    EXPLODE_SPEC_KEYS,
    _casefold_display_map,
    _casefold_join_value,
    _drop_join_suffix_collisions,
    _drop_merge_suffix_collisions,
    _drop_nested_keys,
    _empty_packed_frame,
    _explode_key,
    _hstack_normalize_mode,
    _join_on_casefolded_index,
    _merge_on_casefolded_column,
    _nested_tall_index_column,
    _packable_cell,
    _propagate_path_context,
    _raise_if_casefold_collision,
    _validate_wide_flatten_index,
    _validate_wide_flatten_order,
    compose_wide_column_name,
    explode_fields,
    explode_from_spec,
    explode_list_field,
    omit_columns_frame,
    omit_nested_keys_frame,
    pack_dataframe,
    parse_wide_column_name,
    read_hstack,
    read_series,
    read_stack,
    read_vstack,
    read_wide_flatten,
    reshape_for_write,
    wide_flatten_dataframe,
    wide_unflatten_dataframe,
    wide_view_get,
    wide_view_set,
)
from ._tabular import (  # noqa: E402,F401
    PyArrowMissingError,
    _arrow_list_type,
    _cell_as_nested_list,
    _cell_from_arrow,
    _check_projection,
    _contains_float_list,
    _csv_column_names,
    _csv_encoding,
    _dataframe_to_arrow_table,
    _declared_column_to_arrow,
    _declared_parquet_types,
    _float32_block,
    _import_pyarrow,
    _is_missing_cell,
    _json_cell_default,
    _json_ready,
    _list_column_arrow_types,
    _list_type_depth,
    _numeric_list_array,
    _numeric_list_column_to_arrow,
    _object_column_to_arrow,
    _offsets_array,
    _parquet_compression,
    _parquet_projection,
    _parquet_write_options,
    _partial_projection,
    _PartialProjection,
    _project_mapping_fields,
    _projection_missing_message,
    _projection_names,
    _ProjectionLedger,
    _python_lists_from_parquet,
    _rename_keys,
    _store_frame,
    _uniquify_index_values,
    _warn_unused_csv_keys,
    _with_projection_ledger,
    _wrap_list_payload,
    bool_type,
    extract_dtypes,
    float_type,
    int_type,
    parquet_codec_from_file,
    read_csv,
    read_excel,
    read_fake,
    read_files,
    read_json,
    read_json_file,
    read_list,
    read_local,
    read_parquet,
    read_parquet_files,
    str_type,
    write_csv,
    write_excel,
    write_json,
    write_json_file,
    write_parquet,
)
from ._yaml_markdown import (  # noqa: E402,F401
    LynguineSafeDumper,
    _compress_kwargs,
    _dig_mapping_path,
    _pop_markdown_body,
    _project_yaml_document_fields,
    _raise_if_undeclared_gzip,
    _read_yaml_markdown,
    _yaml_mapping_to_frame,
    create_document_content,
    create_letter,
    gzip_codec_from_name,
    is_markdown_yaml_path,
    multiline_str_representer,
    open_text_store,
    read_markdown,
    read_markdown_file,
    read_yaml,
    read_yaml_file,
    read_yaml_meta_file,
    resolve_text_codec,
    write_formlink,
    write_letter_file,
    write_markdown,
    write_markdown_file,
    write_url_file,
    write_yaml,
    write_yaml_file,
    write_yaml_meta_file,
    yaml_prep,
)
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
from .paths import confine_configured_path
from .yaml_load import safe_load as safe_load_yaml  # noqa: F401

GSPREAD_AVAILABLE = True
try:
    import gspread_pandas as gspd  # noqa: F401
except ImportError:
    GSPREAD_AVAILABLE = False

GSHEETS_EXTRA_MESSAGE = (
    "Google Sheets support requires the 'gsheets' extra. "
    "Install it with: pip install 'lynguine[gsheets]'"
)


# Import secure credential management
try:
    from ..security.access_control import (
        AccessDeniedError,  # noqa: F401
        AccessLevel,  # noqa: F401
        RateLimitError,  # noqa: F401
        get_access_controller,  # noqa: F401
    )
    from ..security.credentials import (
        CredentialNotFoundError,  # noqa: F401
        CredentialValidationError,  # noqa: F401
        get_credential_manager,  # noqa: F401
    )
    from ..security.secure_logging import redact_credential_identifier  # noqa: F401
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


_INT32_MAX = 2**31 - 1


_PARQUET_DTYPES = {
    "str_type": "string",
    "int_type": "int64",
    "float_type": "float64",
    "bool_type": "bool_",
}


# Custom dumper that forces block scalars for multiline strings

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


_MARKDOWN_YAML_EXTS = {".md", ".markdown", ".mmd"}


        


    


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


PROJECTION_PARTIAL = "partial"


_PROJECTION_LEDGER_KEY = "_projection_ledger"
_COMPOSITE_TYPES = ("hstack", "vstack", "stack", "series")


    
    


def finalize_data(
    df: pd.DataFrame,
    interface: Interface | dict,
    compute=None,
) -> tuple[pd.DataFrame, Interface | dict]:
    """
    Finalize the data frame by augmenting with any columns.

    :param df: The data frame to be finalized.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param interface: The interface of the data frame, or the details of its source.
    :type interface: lynguine.config.interface.Interface or dict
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
                    errmsg = "Compute object in interface file is missing field key."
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

__all__ = [
    'DEFAULT_ROW_NUMBER_NAME',
    'EXPLODE_SPEC_KEYS',
    'GSHEETS_EXTRA_MESSAGE',
    'GSPREAD_AVAILABLE',
    'GZIP_MAGIC',
    'LynguineSafeDumper',
    'PROJECTION_PARTIAL',
    'PyArrowMissingError',
    'ROW_NUMBER_INDEX',
    'SECURE_CREDENTIALS_AVAILABLE',
    '_COMPOSITE_TYPES',
    '_CSV_KEY_HINTS',
    '_CSV_OPTIONS',
    '_GZIP_SUFFIXES',
    '_INT32_MAX',
    '_MARKDOWN_YAML_EXTS',
    '_PARQUET_COMPRESS',
    '_PARQUET_DTYPES',
    '_PROJECTION_LEDGER_KEY',
    '_PYARROW_INSTALL',
    '_PartialProjection',
    '_ProjectionLedger',
    '_add_row_numbers',
    '_arrow_list_type',
    '_as_pandas',
    '_casefold_display_map',
    '_casefold_join_value',
    '_cell_as_nested_list',
    '_cell_from_arrow',
    '_check_duplicate_index',
    '_check_projection',
    '_compress_kwargs',
    '_contains_float_list',
    '_csv_column_names',
    '_csv_encoding',
    '_dataframe_to_arrow_table',
    '_declared_column_to_arrow',
    '_declared_parquet_types',
    '_dig_mapping_path',
    '_drop_join_suffix_collisions',
    '_drop_merge_suffix_collisions',
    '_drop_nested_keys',
    '_empty_packed_frame',
    '_explode_key',
    '_first_source_row_number_name',
    '_float32_block',
    '_get_google_sheets_config',
    '_hstack_normalize_mode',
    '_import_pyarrow',
    '_index_column',
    '_is_missing_cell',
    '_join_on_casefolded_index',
    '_json_cell_default',
    '_json_ready',
    '_list_column_arrow_types',
    '_list_type_depth',
    '_matches_exclude',
    '_merge_on_casefolded_column',
    '_nested_tall_index_column',
    '_numeric_list_array',
    '_numeric_list_column_to_arrow',
    '_object_column_to_arrow',
    '_offsets_array',
    '_packable_cell',
    '_parquet_compression',
    '_parquet_projection',
    '_parquet_write_options',
    '_partial_projection',
    '_pop_markdown_body',
    '_project_mapping_fields',
    '_project_yaml_document_fields',
    '_projection_missing_message',
    '_projection_names',
    '_propagate_path_context',
    '_python_lists_from_parquet',
    '_raise_if_casefold_collision',
    '_raise_if_undeclared_gzip',
    '_read_and_finalize',
    '_read_yaml_markdown',
    '_relative_posix',
    '_rename_keys',
    '_require_gspread',
    '_store_frame',
    '_store_index_name',
    '_store_path_fields',
    '_uniquify_index_values',
    '_validate_wide_flatten_index',
    '_validate_wide_flatten_order',
    '_warn_unused_csv_keys',
    '_with_projection_ledger',
    '_wrap_list_payload',
    '_yaml_mapping_to_frame',
    'bibtex_column_order',
    'bibtex_sort_by',
    'bool_type',
    'cache',
    'compose_wide_column_name',
    'convert_data',
    'create_document_content',
    'create_letter',
    'data_exists',
    'default_file_reader',
    'default_file_writer',
    'describe_duplicate_index',
    'directory_readers',
    'directory_writers',
    'explode_fields',
    'explode_from_spec',
    'explode_list_field',
    'extract_dtypes',
    'extract_sheet',
    'finalize_data',
    'float_type',
    'gdrf_',
    'gdwf_',
    'globals_data',
    'gzip_codec_from_name',
    'int_type',
    'is_markdown_yaml_path',
    'load_or_create_df',
    'multiline_str_representer',
    'omit_columns_frame',
    'omit_nested_keys_frame',
    'open_text_store',
    'pack_dataframe',
    'parquet_codec_from_file',
    'parse_wide_column_name',
    'populate_directory_readers',
    'populate_directory_writers',
    'read_auto',
    'read_bibtex',
    'read_bibtex_directory',
    'read_bibtex_file',
    'read_csv',
    'read_data',
    'read_directory',
    'read_docx',
    'read_docx_directory',
    'read_docx_file',
    'read_excel',
    'read_fake',
    'read_file',
    'read_files',
    'read_gsheet',
    'read_hstack',
    'read_json',
    'read_json_directory',
    'read_json_file',
    'read_list',
    'read_local',
    'read_markdown',
    'read_markdown_directory',
    'read_markdown_file',
    'read_meta_directory',
    'read_parquet',
    'read_parquet_directory',
    'read_parquet_files',
    'read_plain_directory',
    'read_series',
    'read_stack',
    'read_talk_file',
    'read_talk_include_file',
    'read_txt_file',
    'read_vstack',
    'read_wide_flatten',
    'read_yaml',
    'read_yaml_directory',
    'read_yaml_file',
    'read_yaml_meta_file',
    'reshape_for_write',
    'resolve_text_codec',
    'row_number_index_name',
    'scores',
    'series',
    'store_stat',
    'str_type',
    'update_store_fields',
    'wide_flatten_dataframe',
    'wide_unflatten_dataframe',
    'wide_view_get',
    'wide_view_set',
    'write_bibtex',
    'write_bibtex_file',
    'write_csv',
    'write_data',
    'write_directory',
    'write_docx_file',
    'write_excel',
    'write_formlink',
    'write_gsheet',
    'write_json',
    'write_json_directory',
    'write_json_file',
    'write_letter_file',
    'write_markdown',
    'write_markdown_directory',
    'write_markdown_file',
    'write_meta_directory',
    'write_parquet',
    'write_tex_file',
    'write_url_file',
    'write_yaml',
    'write_yaml_directory',
    'write_yaml_file',
    'write_yaml_meta_file',
    'yaml_prep',
]
