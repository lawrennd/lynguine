"""Tabular and JSON/parquet/csv/excel store helpers (CIP-0030).

Public names are re-exported from ``lynguine.access.io``.
"""
from __future__ import annotations

import codecs
import datetime
import difflib
import math
import os

# For annotations. The code uses ``_facade().pd``, so that patches on the facade apply.
import pandas as pd

from ._safe_write import replace_when_complete


def _facade():
    """Return the public io facade so monkeypatches on that module apply."""
    from lynguine.access import io as _io
    return _io

class PyArrowMissingError(ImportError):
    """Raised when parquet IO is requested but pyarrow is not installed."""

def _import_pyarrow():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise _facade().PyArrowMissingError(_facade()._PYARROW_INSTALL) from exc
    return (pa, pq)

def _parquet_compression(details) -> str:
    """Parquet column codec (CIP-0015 phase 2). Default snappy."""
    compress = details.get('compress') if isinstance(details, dict) else None
    if compress is None:
        return 'snappy'
    key = str(compress).lower()
    if key not in _facade()._PARQUET_COMPRESS:
        errmsg = f'Unknown parquet compress codec "{compress}".'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    if key in {'none', 'uncompressed'}:
        return 'none'
    return key

def _cell_as_nested_list(value):
    """Python lists of floats/strings for Arrow list columns (not pickle)."""
    if value is None:
        return None
    if isinstance(value, _facade().np.ndarray):
        value = value.tolist()
    if isinstance(value, (list, tuple)):
        return [_cell_as_nested_list(item) for item in value]
    if isinstance(value, (_facade().np.floating, _facade().np.integer)):
        if _facade().pd.isna(value):
            return None
        return float(value) if isinstance(value, _facade().np.floating) else int(value)
    if isinstance(value, float) and _facade().pd.isna(value):
        return None
    return value

def _arrow_list_type(value, pa):
    """Infer Arrow list type for a sample cell, or None if not a list."""
    if isinstance(value, _facade().np.ndarray):
        value = value.tolist()
    if not isinstance(value, (list, tuple)):
        return None
    if len(value) == 0:
        return None
    inner = value[0]
    if isinstance(inner, _facade().np.ndarray):
        inner = inner.tolist()
    if isinstance(inner, (list, tuple)):
        if inner and isinstance(inner[0], (int, float, _facade().np.floating, _facade().np.integer)):
            return pa.list_(pa.list_(pa.float32()))
        return None
    if isinstance(inner, (int, float, _facade().np.floating, _facade().np.integer)):
        return pa.list_(pa.float32())
    if isinstance(inner, str):
        return pa.list_(pa.string())
    return None

def _list_column_arrow_types(df, details, pa) -> dict:
    """Numeric/string list columns as Arrow lists, not object/pickle."""
    types = {}
    declared = details.get('list_columns') if isinstance(details, dict) else None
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
        inferred = _facade()._arrow_list_type(sample.iloc[0], pa)
        if inferred is not None:
            types[col] = inferred
    return types

def _float32_block(cell):
    """Numeric cell as a float32 ndarray, or None if it needs the slow path.

    The slow path (``_cell_as_nested_list``) turns NaN elements into nulls
    and keeps whatever Python scalars it is given, so anything that is not a
    plain numeric block without NaN is left to it.
    """
    try:
        block = _facade().np.asarray(cell)
    except ValueError:  # ragged nest: numpy >= 1.24 refuses
        return None
    if block.dtype.kind not in 'fiu':
        return None
    block = block.astype(_facade().np.float32, copy=False)
    if _facade().np.isnan(block).any():
        return None
    return block

def _offsets_array(lengths, null_mask, pa):
    """Int32 Arrow offsets for ``lengths``; masked cells become null lists."""
    offsets = _facade().np.zeros(len(lengths) + 1, dtype=_facade().np.int64)
    _facade().np.cumsum(lengths, out=offsets[1:])
    if offsets[-1] > _facade()._INT32_MAX:
        return None
    mask = None
    if null_mask.any():
        mask = _facade().np.append(null_mask, False)
    return pa.array(offsets.astype(_facade().np.int32), mask=mask)

def _numeric_list_column_to_arrow(values, depth, pa):
    """``list<float32>`` (depth 1) or ``list<list<float32>>`` (depth 2) column.

    Built from numpy buffers rather than per-element Python conversion.
    Returns None when any cell does not qualify, so the caller can fall back
    to the general conversion with identical results.
    """
    n = len(values)
    null_mask = _facade().np.zeros(n, dtype=bool)
    cell_lengths = _facade().np.zeros(n, dtype=_facade().np.int64)
    flats = []
    row_lengths = []  # depth 2 only: one array per cell
    for i, cell in enumerate(values):
        if _facade()._is_missing_cell(cell):
            null_mask[i] = True
            continue
        if not isinstance(cell, (list, tuple, _facade().np.ndarray)):
            return None
        if len(cell) == 0:
            continue
        block = _facade()._float32_block(cell)
        if block is None and depth == 2:
            rows = [_facade()._float32_block(row) for row in cell]
            if any(r is None or r.ndim != 1 for r in rows):
                return None
            cell_lengths[i] = len(rows)
            row_lengths.append(_facade().np.fromiter((len(r) for r in rows), dtype=_facade().np.int64))
            flats.append(_facade().np.concatenate(rows))
            continue
        if block is None or block.ndim != depth:
            return None
        cell_lengths[i] = block.shape[0]
        flats.append(block.reshape(-1))
        if depth == 2:
            row_lengths.append(_facade().np.full(block.shape[0], block.shape[1], dtype=_facade().np.int64))
    flat = _facade().np.concatenate(flats) if flats else _facade().np.empty(0, dtype=_facade().np.float32)
    child = pa.array(flat, type=pa.float32())
    if depth == 2:
        lengths = _facade().np.concatenate(row_lengths) if row_lengths else _facade().np.empty(0, dtype=_facade().np.int64)
        offsets = _facade()._offsets_array(lengths, _facade().np.zeros(len(lengths), dtype=bool), pa)
        if offsets is None:
            return None
        child = pa.ListArray.from_arrays(offsets, child)
    offsets = _facade()._offsets_array(cell_lengths, null_mask, pa)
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
    if _facade()._list_type_depth(arrow_type, pa):
        return True
    if pa.types.is_list(arrow_type) or pa.types.is_large_list(arrow_type):
        inner = arrow_type.value_type
        if pa.types.is_floating(inner):
            return True
        return _contains_float_list(inner, pa)
    if pa.types.is_struct(arrow_type):
        return any(_contains_float_list(arrow_type[i].type, pa) for i in range(arrow_type.num_fields))
    return False

def _numeric_list_array(values, arrow_type, pa):
    """Fast-path numeric list column, falling back to the general conversion."""
    depth = _facade()._list_type_depth(arrow_type, pa)
    if depth:
        fast = _facade()._numeric_list_column_to_arrow(values, depth, pa)
        if fast is not None:
            return fast
    return pa.array([_facade()._cell_as_nested_list(v) for v in values], type=arrow_type)

def _dataframe_to_arrow_table(df, details, pa):
    """Build a pyarrow Table with list<float32> embedding columns."""
    frame = _facade()._as_pandas(df).copy()
    idx_name = frame.index.name
    if idx_name and idx_name not in frame.columns:
        frame = frame.reset_index()
    list_types = _facade()._list_column_arrow_types(frame, details, pa)
    declared = _facade()._declared_parquet_types(details, pa)
    arrays = []
    names = []
    for col in frame.columns:
        names.append(str(col))
        if col in declared:
            arrays.append(_facade()._declared_column_to_arrow(frame[col], declared[col], pa))
        elif col in list_types:
            arrays.append(_facade()._numeric_list_array(frame[col].tolist(), list_types[col], pa))
        else:
            try:
                arrays.append(_facade()._object_column_to_arrow(frame[col], pa))
            except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
                raise ValueError(f'Cannot write column "{col}" to parquet: {exc}. If the column mixes types (for example integers and strings), declare its type in the output details, e.g. dtypes: [{{field: {col}, type: str_type}}].') from exc
    return pa.Table.from_arrays(arrays, names=names)

def _declared_parquet_types(details, pa) -> dict:
    """Arrow types for columns declared under ``dtypes``.

    Accepts the existing parquet list ``[{field, type}]`` and the CIP-0024
    Interface mapping of logical types. List names stay ``str_type`` etc.
    """
    declared = {}
    if not isinstance(details, dict):
        return declared
    entries = details.get('dtypes')
    logical = details.get('_logical_dtypes')
    from lynguine.util.dtypes import (
        LOGICAL_TO_PARQUET_LIST,
        parse_dtypes_declaration,
    )

    mapping = {}
    if isinstance(entries, dict) or isinstance(logical, dict):
        mapping = parse_dtypes_declaration(
            entries if isinstance(entries, dict) else logical,
            source='parquet',
        )
        if isinstance(logical, dict):
            mapping = {**parse_dtypes_declaration(logical, source='parquet'), **mapping}
    if isinstance(entries, list):
        for entry in entries or []:
            name = entry.get('type')
            if name not in _facade()._PARQUET_DTYPES:
                raise ValueError(f'''Unknown dtype "{name}" for field "{entry.get('field')}" in parquet output; expected one of {sorted(_facade()._PARQUET_DTYPES)}.''')
            declared[entry['field']] = getattr(pa, _facade()._PARQUET_DTYPES[name])()
        return declared
    for column, logical_name in mapping.items():
        parquet_name = LOGICAL_TO_PARQUET_LIST.get(logical_name)
        if parquet_name:
            declared[column] = getattr(pa, _facade()._PARQUET_DTYPES[parquet_name])()
        elif logical_name in {'date', 'datetime'}:
            declared[column] = pa.timestamp('ns')
        elif logical_name == 'structured':
            declared[column] = pa.string()
    return declared

def _declared_column_to_arrow(series, arrow_type, pa):
    """Cast a column to its declared type; ``str_type`` stringifies every present cell."""
    values = series.tolist()
    if pa.types.is_string(arrow_type):
        encoded = []
        for value in values:
            if _facade()._is_missing_cell(value):
                encoded.append(None)
            elif isinstance(value, (dict, list)):
                encoded.append(_facade().json.dumps(value, default=_facade()._json_cell_default))
            else:
                encoded.append(str(value))
        values = encoded
    else:
        values = [None if _facade()._is_missing_cell(v) else v for v in values]
    try:
        return pa.array(values, type=arrow_type)
    except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
        raise ValueError(f'Cannot write column "{series.name}" to parquet as declared type {arrow_type}: {exc}') from exc

def _json_cell_default(value):
    if isinstance(value, _facade().np.ndarray):
        return value.tolist()
    if isinstance(value, (_facade().np.floating,)):
        return float(value)
    if isinstance(value, (_facade().np.integer,)):
        return int(value)
    raise TypeError(f'Object of type {type(value).__name__} is not JSON serializable')

def _json_ready(value, column=None):
    """Return ``value`` as something that valid JSON can hold.

    Dates and times become ISO 8601 text, missing values become ``None``, and numpy
    arrays and scalars become Python ones. This applies inside lists and
    dictionaries too, and the value given is not changed.

    :param column: The column to name in an error. The first dictionary key met is
        used if it is not given.
    :raises TypeError: If JSON has no form for the value.
    :raises ValueError: If a number is infinite.
    """
    # Most values, and quick: an embedding store holds millions of floats.
    kind = type(value)
    if kind is str or kind is int or kind is bool or value is None or (kind is float and math.isfinite(value)):
        return value
    np, pd_ = _facade().np, _facade().pd
    if isinstance(value, str):
        return value
    if isinstance(value, (float, np.floating)):
        number = float(value)
        if math.isinf(number):
            raise ValueError(f'Cannot write column "{column}" to json: {number} is not a JSON number.')
        return None if math.isnan(number) else number
    if isinstance(value, dict):
        for key in value:
            if not (key is None or isinstance(key, (str, int, float))):
                raise TypeError(
                    f'Cannot write column "{key if column is None else column}" to json: '
                    f'{type(key).__name__} keys are not supported.'
                )
        return {key: _json_ready(item, key if column is None else column) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item, column) for item in value]
    if isinstance(value, np.ndarray):
        # Each item, because ``tolist`` turns some dates into integers.
        return [_json_ready(item, column) for item in value] if value.ndim else _json_ready(value[()], column)
    if value is pd_.NaT or value is pd_.NA:
        return None
    if isinstance(value, np.datetime64):
        if np.isnat(value):
            return None
        plain = value.item()
        # An integer, if Python's own types are not precise enough.
        return (pd_.Timestamp(value) if isinstance(plain, int) else plain).isoformat()
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    raise TypeError(f'Cannot write column "{column}" to json: {type(value).__name__} values are not supported.')

def _is_missing_cell(value) -> bool:
    """True for a missing store cell (``None`` / ``pd.NA`` / ``NaN``)."""
    return _facade().is_missing_store_value(value)

def _store_frame(df):
    """Apply CIP-0023 store dtypes to a reader result when it is a frame."""
    if isinstance(df, _facade().pd.DataFrame):
        return _facade().to_store_dtypes(df)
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
            if _facade()._is_missing_cell(value):
                encoded.append(None)
            elif isinstance(value, str):
                encoded.append(value)
            else:
                encoded.append(_facade().json.dumps(value, default=_facade()._json_cell_default))
        return pa.array(encoded, type=pa.string())
    return pa.array(series)

def _cell_from_arrow(value):
    """Normalise parquet list cells to Python lists of float/str."""
    if value is None:
        return None
    if isinstance(value, _facade().np.ndarray):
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
    if isinstance(value, (_facade().np.floating, float)):
        return float(value)
    if isinstance(value, (_facade().np.integer,)):
        return int(value)
    return value

def _python_lists_from_parquet(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        sample = out[col].dropna()
        if len(sample) == 0:
            continue
        first = sample.iloc[0]
        if isinstance(first, (list, tuple, _facade().np.ndarray)):
            out[col] = [_facade()._cell_from_arrow(v) for v in out[col].tolist()]
    return out

def parquet_codec_from_file(filename: str) -> str | None:
    """Column codec from parquet metadata without loading the table."""
    _pa, pq = _facade()._import_pyarrow()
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
    return ','.join(sorted(codecs))

def str_type():
    return str

def bool_type():
    return _facade().pd.BooleanDtype()

def int_type():
    return _facade().pd.Int32Dtype()

def float_type():
    return _facade().pd.Float64Dtype()

def extract_dtypes(details):
    """
    Extract dtypes from directory.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The dtypes.
    :rtype: dict
    """
    dtypes = {}
    if 'dtypes' in details:
        if details['dtypes'] is not None:
            declaration = details['dtypes']
            if isinstance(declaration, dict):
                from lynguine.util.dtypes import parse_dtypes_declaration

                parsed = parse_dtypes_declaration(declaration, source='csv')
                logical_map = {
                    'str': str,
                    'int': _facade().pd.Int64Dtype(),
                    'float': float,
                    'bool': _facade().pd.BooleanDtype(),
                }
                for field, logical in parsed.items():
                    if logical in logical_map:
                        dtypes[field] = logical_map[logical]
                return dtypes
            for dtype in declaration:
                dtypes[dtype['field']] = globals()[dtype['type']]()
    return dtypes

def read_json(details):
    """
    Read data from a json file.

    Dates are read as text, because JSON has no type for them. Declare the column as
    ``date`` or ``datetime`` under ``dtypes:`` to have them converted.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    filename = _facade().extract_full_filename(details)
    data = _facade().read_json_file(filename, **_facade()._compress_kwargs(details, write=False))
    return _facade()._store_frame(_facade().pd.DataFrame(data))

def write_json(df, details):
    """
    Write data to a json file.

    Dates and times are written as ISO 8601 text, and missing values as ``null``. A
    column declared as ``date`` is written without a time.

    :param df: The data to be written.

    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = _facade().extract_full_filename(details)
    records = df.to_dict('records')
    logical = details.get('_logical_dtypes')
    if logical is None and isinstance(details.get('dtypes'), dict):
        logical = details['dtypes']
    if logical:
        from lynguine.util.dtypes import parse_dtypes_declaration, yaml_ready_value

        logical = parse_dtypes_declaration(logical, source='json')
        records = [
            {key: yaml_ready_value(value, logical[key]) if key in logical else value for key, value in record.items()}
            for record in records
        ]
    _facade().write_json_file(records, filename, **_facade()._compress_kwargs(details))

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
    _facade()._raise_if_undeclared_gzip(filename, compress)
    with _facade().open_text_store(filename, 'r', compress=compress) as stream:
        try:
            _facade().log.debug(f'Reading json file "{filename}"')
            data = _facade().json.load(stream)
        except _facade().json.JSONDecodeError as vis:
            _facade().log.warning(vis)
            data = {}
    return data

def write_json_file(data, filename, compress=None, compress_level=6):
    """Write a json file from a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).
    Dates are written as ISO 8601 text, and missing values as ``null``.
    """
    _facade().log.debug(f'Writing json file "{filename}".')
    data = _facade()._json_ready(data)
    # The error is caught outside the block, so that a partial file is not kept.
    try:
        with _facade().open_text_store(filename, 'w', compress=compress, compress_level=compress_level) as stream:
            _facade().json.dump(data, stream, allow_nan=False)
    except _facade().json.JSONDecodeError as vis:
        _facade().log.warning(f'Did not save "{filename}": {vis}')

def _warn_unused_csv_keys(details) -> None:
    """Warn about pandas spellings and likely typos of the csv options.

    Specifications are open: applications add keys of their own, so an
    unrecognised key is only reported when it looks like a csv option.
    """
    for key in details:
        if not isinstance(key, str) or key in _facade()._CSV_OPTIONS or key == 'columns':
            continue
        meant = _facade()._CSV_KEY_HINTS.get(key)
        if meant is None:
            close = difflib.get_close_matches(key, _facade()._CSV_OPTIONS, n=1, cutoff=0.85)
            meant = close[0] if close else None
        if meant is not None:
            _facade().log.warning(f'"{key}" is not an option for "type: csv" and is ignored. Did you mean "{meant}"?')

def _csv_column_names(details):
    """Return validated ``column_names``, or None when not declared."""
    names = details.get('column_names')
    if names is None:
        return None
    if not isinstance(names, list) or not names or (not all(isinstance(name, str) and name.strip() for name in names)):
        raise ValueError('column_names must be a list of non-empty strings.')
    if len(set(names)) != len(names):
        raise ValueError('column_names must not contain repeated names.')
    return names

def _csv_encoding(details):
    """Return a validated ``encoding``, or None when not declared."""
    encoding = details.get('encoding')
    if encoding is None:
        return None
    try:
        codecs.lookup(encoding)
    except (LookupError, TypeError) as exc:
        raise ValueError(f'Unknown encoding {encoding!r}.') from exc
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
    _facade()._warn_unused_csv_keys(details)
    dtypes = _facade().extract_dtypes(details)
    filename = _facade().extract_full_filename(details)
    column_names = _facade()._csv_column_names(details)
    if 'header' in details:
        header = details['header']
    else:
        header = 0 if column_names is None else None
    if 'delimiter' in details:
        delimiter = details['delimiter']
    else:
        delimiter = ','
    if 'quotechar' in details:
        quotechar = details['quotechar']
    else:
        quotechar = '"'
    _facade().log.debug(f'Reading csv file "{filename}" from row "{header}" with quote character {quotechar} and delimiter "{delimiter}"')
    options = {}
    encoding = _facade()._csv_encoding(details)
    if encoding is not None:
        options['encoding'] = encoding
    if column_names is not None:
        # pandas pads or shifts columns when the number of names is wrong.
        first_row = _facade().pd.read_csv(filename, header=None, skiprows=header or 0, nrows=1, delimiter=delimiter, quotechar=quotechar, **options)
        if first_row.shape[1] != len(column_names):
            raise ValueError(f'column_names lists {len(column_names)} names but "{filename}" has {first_row.shape[1]} columns.')
        options['names'] = column_names
    if details.get('missing_values') is not None:
        options['na_values'] = details['missing_values']
    partial = _facade()._partial_projection(details)
    if partial is not None:
        # A callable, so names absent from this file are not an error.
        extra = _facade()._rename_keys(details)
        options['usecols'] = lambda name: bool(partial.narrow([name], extra))
    data = _facade().pd.read_csv(filename, dtype=dtypes, header=header, delimiter=delimiter, quotechar=quotechar, **options)
    return _facade()._store_frame(data)

def read_parquet(details):
    """Read a parquet table (CIP-0015 phase 2). Requires ``lynguine[parquet]``."""
    _pa, pq = _facade()._import_pyarrow()
    filename = _facade().extract_full_filename(details)
    _facade().log.debug(f'Reading parquet file "{filename}"')
    columns = _facade()._parquet_projection(pq, filename, details)
    if columns is None:
        table = pq.read_table(filename)
    else:
        _facade().log.debug(f'Reading {len(columns)} projected columns from "{filename}"')
        table = pq.read_table(filename, columns=columns)
    return _facade()._store_frame(_facade()._python_lists_from_parquet(table.to_pandas()))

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

def _with_projection_ledger(details, ledger):
    """Copy of ``details`` whose partial specifications record into ``ledger``."""
    if isinstance(details, list):
        return [_with_projection_ledger(item, ledger) for item in details]
    if not isinstance(details, dict):
        return details
    out = dict(details)
    if out.get('type') in _facade()._COMPOSITE_TYPES and 'specifications' in out:
        out['specifications'] = _with_projection_ledger(out['specifications'], ledger)
    if out.get('projection') is not None:
        out[_facade()._PROJECTION_LEDGER_KEY] = ledger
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
        edge = check.get('edge', 'inherit')
        declared = set(check.get('declared') or ())
        if 'select_columns' in check:
            missing = [name for name in check['select_columns'] if name not in ledger.kept and name not in declared]
            if missing:
                raise ValueError(_facade()._projection_missing_message(check, edge, missing, ledger))
        if 'ignore_columns' in check:
            unseen = [name for name in check['ignore_columns'] if name not in ledger.seen]
            if unseen:
                raise ValueError(f"inherit.ignore_columns on {edge} names {unseen}, which no inherited source has. Check the spelling against the parent's columns.")

def _projection_missing_message(check, edge, missing, ledger):
    upstream = check.get('upstream') or {}
    suffixes = tuple(check.get('suffixes') or ('_right',))
    parts = []
    for name in missing:
        if name in ledger.seen:
            hops = upstream.get(name)
            where = f" by {', '.join(hops)}" if hops else ' upstream'
            parts.append(f'''"{name}" is in an inherited source but was projected out{where}; a hop's list is a ceiling for its children, so add it there''')
            continue
        base = next((name[:-len(s)] for s in suffixes if s and name.endswith(s) and (len(name) > len(s))), None)
        if base is not None and base in ledger.seen:
            parts.append(f'"{name}" is an hstack suffix name, not a source column; request "{base}" (every copy of it is kept)')
            continue
        parts.append(f'"{name}" is not a column of any inherited source')
    return f'inherit.select_columns on {edge}: ' + '; '.join(parts) + '.'

def _projection_names(details, key):
    names = details.get(key)
    if names is None:
        return None
    if isinstance(names, str) or not isinstance(names, (list, tuple)) or (not all(isinstance(name, str) for name in names)):
        raise ValueError(f'With "projection: {_facade().PROJECTION_PARTIAL}", {key} must be a list of column names, got {names!r}.')
    return list(names)

def _partial_projection(details):
    """Return the partial projection declared by ``details``, or None.

    :raises ValueError: For a ``projection`` value other than ``partial``, or
        a malformed ``select_columns`` / ``ignore_columns`` under it.
    """
    mode = details.get('projection') if hasattr(details, 'get') else None
    if mode is None:
        return None
    if mode != _facade().PROJECTION_PARTIAL:
        raise ValueError(f'Unknown projection {mode!r}; the supported value is "{_facade().PROJECTION_PARTIAL}" (CIP-0033).')
    select = _facade()._projection_names(details, 'select_columns')
    ignore = _facade()._projection_names(details, 'ignore_columns')
    if select is None and ignore is None:
        return None
    keep = []
    index = _facade()._index_column(details)
    if isinstance(index, str):
        keep.append(index)
    store_fields = details.get('store_fields')
    if isinstance(store_fields, dict):
        keep.extend(name for name in store_fields.values() if isinstance(name, str))
    rename = details.get('rename_columns')
    return _facade()._PartialProjection(select, ignore, keep, rename={str(k): v for k, v in rename.items()} if isinstance(rename, dict) else None, ledger=details.get(_facade()._PROJECTION_LEDGER_KEY))

def _rename_keys(details):
    rename = details.get('rename_columns')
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
    partial = _facade()._partial_projection(details)
    if partial is not None:
        schema = pq.ParquetFile(filename).schema_arrow
        metadata = schema.pandas_metadata or {}
        extra = _facade()._rename_keys(details) + [entry for entry in metadata.get('index_columns', []) if isinstance(entry, str)]
        columns = partial.narrow(schema.names, extra)
        if len(columns) == len(schema.names):
            return None
        return columns
    select = details.get('select_columns')
    if not isinstance(select, (list, tuple)) or not select:
        return None
    if not all(isinstance(name, str) for name in select):
        return None
    wanted = list(select)
    rename = details.get('rename_columns')
    if isinstance(rename, dict):
        wanted.extend(str(key) for key in rename)
    ignore = details.get('ignore_columns')
    if isinstance(ignore, (list, tuple)):
        wanted.extend(str(name) for name in ignore)
    schema = pq.ParquetFile(filename).schema_arrow
    metadata = schema.pandas_metadata or {}
    for entry in metadata.get('index_columns', []):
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
    dtypes = _facade().extract_dtypes(details)
    filename = _facade().extract_full_filename(details)
    if 'header' in details:
        header = details['header']
    else:
        header = 0
    if 'sheet' in details:
        sheet_name = details['sheet']
    else:
        sheet_name = 'Sheet1'
    _facade().log.debug(f'Reading excel file "{filename}" sheet "{sheet_name}" from row "{header}"')
    data = _facade().pd.read_excel(filename, sheet_name=sheet_name, dtype=dtypes, header=header)
    return _facade()._store_frame(data)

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
            unique.append(f'{value} ({count})')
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
        errmsg = '"fake" specified in config but not in form of a dictionary.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    required_keys = ['nrows', 'cols']
    for key in required_keys:
        if key not in details:
            errmsg = f'"fake" specified in config but missing "{key}" key.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
    list_convert = False
    if isinstance(details['cols'], list):
        list_convert = True
        _facade().log.info('"cols" for fake data specified as a list, converting to dictionary with all columns set to the given name of column.')
        cols_are_attributes = [hasattr(Generate, col) for col in details['cols']]
        if all(cols_are_attributes):
            details['cols'] = {col: col for col in details['cols']}
        else:
            # Extract which columns aren't attributes and return in error message.
            wrong_cols = [col for col, is_attr in zip(details['cols'], cols_are_attributes) if not is_attr]
            errmsg = f'''"fake" specified as the type and columns are provided as a list, but the following columns are not attributes of lynguine.util.fake.Generate: "{', '.join(wrong_cols)}"'''
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
    if not isinstance(details['cols'], dict):
        errmsg = '"fake" specified in config which requires that cols are specified as a dictionary, with dictionary entries representing the type of fake data to be generated.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    if not isinstance(details['nrows'], int) or details['nrows'] < 0:
        errmsg = '"nrows" must be a non-negative integer.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    cols = details['cols']  # Correct reference to cols
    for col, gen in cols.items():
        if hasattr(Generate, gen):
            gen_func = getattr(Generate, gen)
            if callable(gen_func):
                cols[col] = gen_func
            else:
                errmsg = f'"fake" specified in config but "{gen}" is not a callable function attribute of lynguine.util.fake.Generate.'
                if list_convert:
                    errmsg += ' This is likely because the "cols" were specified as a list and not a dictionary, meaning that in dictionary conversion I\'ve created columns where the function attributes match the column title.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
        else:
            errmsg = f'''"{gen}" specified as column's fake function, "{gen}" is not an attribute of lynguine.util.fake.Generate.'''
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
    data = []
    for _ in range(details['nrows']):
        row = {col: gen() for col, gen in cols.items()}
        data.append(row)
    df = _facade().pd.DataFrame(data)
    index_column = details.get('index')
    if isinstance(index_column, str) and index_column in df.columns:
        if df[index_column].duplicated().any():
            duplicates = df.loc[df[index_column].duplicated(keep='first'), index_column]
            duplicate_names = [str(value) for value in duplicates.tolist()]
            _facade().log.warning(f'''Duplicate fake index values in column "{index_column}": "{', '.join(duplicate_names)}". Disambiguating later copies.''')
            df[index_column] = _facade()._uniquify_index_values(df[index_column])
    return _facade()._store_frame(df)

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
        errmsg = '"local" specified in config but not in form of a dictionary.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    # Create data frame from details
    try:
        data = details['data']
        # Handle scalar dictionaries (e.g., for parameters/constants)
        if isinstance(data, dict) and all(not isinstance(v, (list, dict)) for v in data.values()):
            # All values are scalars - provide an index
            index_name = details.get('index', 'value')
            df = _facade().pd.DataFrame(data, index=[index_name])
        else:
            df = _facade().pd.DataFrame(data=data)
    except KeyError as e:
        errmsg = f'Could not create data frame from details specified in "local" entry. Missing key {e}.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg) from e
    except Exception as e:
        errmsg = f'Could not create data frame from details specified in "local" entry. {e}'
        _facade().log.error(errmsg)
        raise ValueError(errmsg) from e
    # Optionally set index name if not already set
    if df.index.name is None:
        _facade().log.debug('Index name not set in data frame. Setting to "index".')
        df.index.name = 'index'
    return _facade()._store_frame(df)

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
    return _facade().read_files(filelist)

def write_excel(df, details):
    """
    Write data to an excel spreadsheet.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = _facade().extract_full_filename(details)
    if 'header' in details:
        header = details['header']
    else:
        header = 0
    if 'sheet' in details:
        sheet_name = details['sheet']
    else:
        sheet_name = 'Sheet1'
    _facade().log.debug(f'Writing excel file "{filename}" sheet "{sheet_name}" header at row "{header}".')
    write_df = df
    logical = details.get('_logical_dtypes') if isinstance(details, dict) else None
    if logical is None and isinstance(details, dict) and isinstance(details.get('dtypes'), dict):
        logical = details.get('dtypes')
    if logical:
        from lynguine.util.dtypes import apply_declared_dtypes, parse_dtypes_declaration

        write_df = apply_declared_dtypes(
            _facade()._as_pandas(df) if hasattr(_facade(), '_as_pandas') else df,
            parse_dtypes_declaration(logical, source='excel'),
            source=filename,
        )
    sheet_name = details['sheet']
    # pandas checks the extension, so the temporary file needs the same one.
    with replace_when_complete(filename, suffix=os.path.splitext(filename)[1]) as partial:
        writer = _facade().pd.ExcelWriter(partial, engine='xlsxwriter', datetime_format='YYYY-MM-DD HH:MM:SS.000')
        write_df.to_excel(writer, sheet_name=sheet_name, startrow=header, index=False)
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
    filename = _facade().extract_full_filename(details)
    if 'delimiter' in details:
        delimiter = details['delimiter']
    else:
        delimiter = ','
    if 'quotechar' in details:
        quotechar = details['quotechar']
    else:
        quotechar = '"'
    _facade().log.debug(f'Writing csv file "{filename}" with quote character {quotechar} and delimiter "{delimiter}"')
    options = {'sep': delimiter, 'quotechar': quotechar, 'header': True, 'index': False}
    if details.get('column_names') is not None:
        # The saved header row would be read back as data.
        raise ValueError('column_names is only for reading csv files.')
    encoding = _facade()._csv_encoding(details)
    with (
        replace_when_complete(filename) as partial,
        open(partial, 'w', **{'encoding': encoding} if encoding else {}) as stream,
    ):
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
    pa, pq = _facade()._import_pyarrow()
    filename = _facade().extract_full_filename(details)
    compression = _facade()._parquet_compression(details)
    _facade().log.debug(f'Writing parquet file "{filename}" with compression "{compression}"')
    table = _facade()._dataframe_to_arrow_table(df, details, pa)
    with replace_when_complete(filename) as partial:
        pq.write_table(table, partial, compression=compression, **_facade()._parquet_write_options(table, pa))

def _parquet_write_options(table, pa) -> dict:
    """Skip dictionary encoding and statistics on float vector columns.

    Embedding values are almost all distinct, so the writer builds a huge
    dictionary, abandons it, and only then writes plain pages (about 12x
    slower on a 4000 x 3072 block; the 36,765 x 3072 corpus pack went from
    about 590 MB to 450 MB). Column
    statistics on lists of floats are never used by the readers here.
    """
    vectors = {field.name for field in table.schema if _facade()._contains_float_list(field.type, pa)}
    if not vectors:
        return {}
    others = [name for name in table.column_names if name not in vectors]
    return {'use_dictionary': others, 'write_statistics': others}

def read_parquet_files(filelist, store_fields=None, source_directory=None, columns=None, narrow=None):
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
    _pa, pq = _facade()._import_pyarrow()
    if store_fields is not None:
        directory_field = store_fields['directory']
        filename_field = store_fields['filename']
        root_field = store_fields['root']
    else:
        directory_field = 'sourceDirectory'
        filename_field = 'sourceFile'
        root_field = 'sourceRoot'
    path_fields = (root_field, directory_field, filename_field)
    if len(filelist) != len(set(filelist)):
        errmsg = 'There are repeated files listed in the file list.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    if columns is not None:
        if isinstance(columns, str) or not all(isinstance(c, str) for c in columns):
            raise ValueError(f'columns must be a list of column names, got {columns!r}.')
        columns = list(columns)
        for field in path_fields:
            if field in columns:
                raise ValueError(f'The field "{field}" is already in the data and is registered for setting as a source path field.')
    frames = []
    for filename in sorted(filelist):
        available = pq.ParquetFile(filename).schema_arrow.names
        if columns is not None:
            for name in columns:
                if name not in available:
                    raise ValueError(f'Parquet file "{filename}" has no column "{name}"; its columns are {list(available)}.')
        read_columns = columns
        if narrow is not None:
            read_columns = narrow(list(available) if columns is None else columns)
        if columns is None:
            for field in path_fields:
                if field in (available if read_columns is None else read_columns):
                    raise ValueError(f'The field "{field}" is already in the data and is registered for setting as a source path field.')
        _facade().log.debug(f'Reading parquet file "{filename}"' + (f' columns={read_columns}' if read_columns is not None else ''))
        frame = pq.read_table(filename, columns=read_columns).to_pandas()
        root, direc, basename = _facade()._store_path_fields(filename, source_directory)
        frame[root_field] = root
        frame[directory_field] = direc
        frame[filename_field] = basename
        frames.append(frame)
    if not frames:
        return _facade().pd.DataFrame()
    return _facade()._store_frame(_facade().pd.concat(frames, ignore_index=True))

def _project_mapping_fields(payload, fields, filename):
    """Keep only listed top-level keys from a mapping-valued file payload.

    Non-mapping payloads warn and become nulls for each listed field so
    path ``store_fields`` can still be attached without crashing (CIP-000F).
    """
    if not isinstance(payload, dict):
        _facade().log.warning(f'Fields projection for "{filename}" received {type(payload).__name__}, not a mapping; listed fields will be null.')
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
            raise ValueError(f'File "{filename}" holds a list; set payload_field on the source to name the column that will hold it.')
        return {payload_field: payload}
    raise ValueError(f'File "{filename}" holds a {type(payload).__name__}, not a mapping' + (' or a list.' if payload_field else '.'))

def read_files(filelist, store_fields=None, filereader=None, filereader_args=None, fields=None, source_directory=None, payload_field=None):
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
        directory_field = store_fields['directory']
        filename_field = store_fields['filename']
        root_field = store_fields['root']
    else:
        directory_field = 'sourceDirectory'
        filename_field = 'sourceFile'
        root_field = 'sourceRoot'
    if len(filelist) != len(set(filelist)):
        errmsg = 'There are repeated files listed in the file list.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    filelist = sorted(filelist)
    data = []
    for filename in filelist:
        if not _facade().os.path.exists(filename):
            _facade().log.warning(f'File "{filename}" is not a file or a directory.')
        # Determine reader for each file (use provided filereader or detect from file type)
        if filereader is None:
            typ = _facade().extract_file_type(filename)
            current_reader = _facade().default_file_reader(typ)
        else:
            current_reader = filereader
        if filereader_args is None:
            payload = current_reader(filename)
        else:
            payload = current_reader(filename, **filereader_args)
        if payload_field is not None or isinstance(payload, list):
            payload = _facade()._wrap_list_payload(payload, payload_field, filename)
        if fields is not None:
            payload = _facade()._project_mapping_fields(payload, fields, filename)
        data.append(payload)
        # Add the root location, directory and filename to the data.
        root, direc, basename = _facade()._store_path_fields(filename, source_directory)
        if root_field in data[-1]:
            raise ValueError(f'The field "{root_field}" is already in the data and is registered for setting as the root field.')
        data[-1][root_field] = root
        if directory_field in data[-1]:
            raise ValueError(f'The field "{directory_field}" is already in the data and is registered for setting as the directory field.')
        data[-1][directory_field] = direc
        if filename_field in data[-1]:
            raise ValueError(f'The field "{filename_field}" is already in the data and is registered for setting as the filename field.')
        data[-1][filename_field] = basename
    return _facade()._store_frame(_facade().pd.json_normalize(data))

