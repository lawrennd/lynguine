"""Stack, join, flatten, explode, and pack operators (CIP-0030).

Public names are re-exported from ``lynguine.access.io``.
"""
from __future__ import annotations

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


def _facade():
    """Return the public io facade so monkeypatches on that module apply."""
    from lynguine.access import io as _io
    return _io

def _propagate_path_context(parent_details, child_specs):
    """Carry ``base_directory`` and confinement onto a nested specification.

    ``base_directory`` is inherited only when absent on ``child_specs`` so an
    ``inherit``-bound directory on the child is kept. Confinement keys on
    ``parent_details`` always govern the child so a nested specification
    cannot widen the allowed roots.
    """
    if not isinstance(parent_details, dict) or not isinstance(child_specs, dict):
        return child_specs
    has_confinement = 'allowed_roots' in parent_details or 'unbounded_paths' in parent_details
    needs_base = 'base_directory' in parent_details and 'base_directory' not in child_specs
    if not has_confinement and (not needs_base):
        return child_specs
    merged = dict(child_specs)
    if needs_base:
        merged['base_directory'] = parent_details['base_directory']
    if has_confinement:
        merged.pop('allowed_roots', None)
        merged.pop('unbounded_paths', None)
        if parent_details.get('unbounded_paths'):
            merged['unbounded_paths'] = True
        elif 'allowed_roots' in parent_details:
            merged['allowed_roots'] = parent_details['allowed_roots']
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
    from lynguine.util.dtypes import apply_declared_dtypes, merge_dtype_maps, parse_dtypes_declaration

    spec_maps = []
    # Iterate over each data source in the details
    for specs in details['specifications']:
        # Read each DataFrame using the read_data function
        df, _ = _facade().read_data(_facade()._propagate_path_context(details, specs))
        if isinstance(specs, dict) and specs.get('dtypes') is not None:
            declared = parse_dtypes_declaration(
                specs.get('dtypes'), source=specs.get('filename') or 'hstack'
            )
            spec_maps.append(declared)
            df = apply_declared_dtypes(df, declared, source=specs.get('filename'))
        dfs.append(df)
        # Set default values if not provided in specs
        specs.setdefault('on', 'index')
        specs.setdefault('how', 'left')
        specs.setdefault('lsuffix', '')
        specs.setdefault('rsuffix', '_right')
    if spec_maps:
        merge_dtype_maps(*spec_maps)
    if not dfs:
        raise ValueError('No data sources provided for hstack.')
    # Initialize final_df for horizontal stacking
    final_df = None
    # Iterate over the list of DataFrames and their corresponding details
    for df, specs in zip(dfs, details['specifications']):
        if final_df is None:
            final_df = df
        elif specs['on'] == 'index':
            # Make the column specified in the specs "index" field the index of the frame
            # when it is not already the DataFrame index (e.g. parquet stores index metadata).
            if 'index' in specs and _facade()._index_column(specs) in df.columns:
                df.set_index(_facade()._index_column(specs), inplace=True)
            if 'index' in details and details['index'] in final_df.columns:
                final_df.set_index(details['index'], inplace=True)
            df = _facade()._drop_join_suffix_collisions(final_df, df, specs['lsuffix'], specs['rsuffix'])
            normalize = _facade()._hstack_normalize_mode(specs)
            if normalize == 'casefold':
                final_df = _facade()._join_on_casefolded_index(final_df, df, how=specs['how'], lsuffix=specs['lsuffix'], rsuffix=specs['rsuffix'])
            else:
                final_df = final_df.join(df, how=specs['how'], lsuffix=specs['lsuffix'], rsuffix=specs['rsuffix'])
            # Remove the index column again
            if 'index' in details:
                final_df[details['index']] = final_df.index
                final_df.reset_index(drop=True, inplace=True)
        else:
            # Foreign-key merge (CIP-0028): pd.merge resets the left index, so
            # materialise details['index'] or join keys currently stored on index.
            if 'index' in details and details['index'] not in final_df.columns and (final_df.index.name == details['index']):
                final_df = final_df.reset_index()
            if specs['on'] not in final_df.columns and final_df.index.name == specs['on']:
                final_df = final_df.reset_index()
            elif specs['on'] in final_df.columns and final_df.index.name == specs['on']:
                final_df = final_df.copy()
                final_df.index.name = None
            if specs['on'] not in df.columns and df.index.name == specs['on']:
                df = df.reset_index()
            elif specs['on'] in df.columns and df.index.name == specs['on']:
                df = df.copy()
                df.index.name = None
            right = _facade()._drop_merge_suffix_collisions(final_df, df, specs['on'], specs['lsuffix'], specs['rsuffix'])
            validate = specs.get('validate')
            normalize = _facade()._hstack_normalize_mode(specs)
            if normalize == 'casefold':
                final_df = _facade()._merge_on_casefolded_column(final_df, right, on=specs['on'], how=specs['how'], lsuffix=specs['lsuffix'], rsuffix=specs['rsuffix'], validate=validate)
            else:
                merge_kwargs = {}
                if validate is not None:
                    merge_kwargs['validate'] = validate
                final_df = _facade().pd.merge(final_df, right, on=specs['on'], how=specs['how'], suffixes=(specs['lsuffix'], specs['rsuffix']), **merge_kwargs)
    return _facade()._store_frame(final_df)

def _hstack_normalize_mode(specs):
    """Return join-key normaliser for an hstack right specification, or None.

    CIP-001C: only ``casefold`` is supported in v1. Unknown values raise.
    """
    mode = specs.get('normalize')
    if mode is None:
        return None
    if mode == 'casefold':
        return 'casefold'
    raise ValueError(f'Unknown normalize value {mode!r}; v1 supports only "casefold" (omit the key for case-sensitive joins).')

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
            if _facade().pd.isna(raw):
                continue
        except (TypeError, ValueError):
            pass
        if not isinstance(raw, str):
            continue
        folded = raw.casefold()
        buckets.setdefault(folded, set()).add(raw)
    for folded, raws in buckets.items():
        if len(raws) > 1:
            shown = ', '.join((repr(r) for r in sorted(raws)))
            raise ValueError(f'normalize: casefold collision on {side} join key {field!r}: {shown} all casefold to {folded!r}')

def _casefold_display_map(raw_values):
    """Map casefolded key → first-seen raw orthography (unique by caller)."""
    mapping = {}
    for raw in raw_values:
        try:
            if _facade().pd.isna(raw):
                continue
        except (TypeError, ValueError):
            pass
        folded = _facade()._casefold_join_value(raw)
        if folded not in mapping:
            mapping[folded] = raw
    return mapping

def _join_on_casefolded_index(left, right, *, how, lsuffix, rsuffix):
    """Index-join with temporary casefolded indexes; restore left orthography."""
    left_raw = left.index.copy()
    right_raw = right.index.copy()
    _facade()._raise_if_casefold_collision(left_raw, side='left', field='index')
    _facade()._raise_if_casefold_collision(right_raw, side='right', field='index')
    left_map = _facade()._casefold_display_map(left_raw)
    right_map = _facade()._casefold_display_map(right_raw)
    display = {**right_map, **left_map}
    left_work = left.copy()
    right_work = right.copy()
    left_work.index = _facade().pd.Index([_facade()._casefold_join_value(v) for v in left_raw], name=left.index.name)
    right_work.index = _facade().pd.Index([_facade()._casefold_join_value(v) for v in right_raw], name=right.index.name)
    joined = left_work.join(right_work, how=how, lsuffix=lsuffix, rsuffix=rsuffix)
    joined.index = _facade().pd.Index([display.get(v, v) for v in joined.index], name=joined.index.name)
    return joined

def _merge_on_casefolded_column(left, right, *, on, how, lsuffix, rsuffix, validate=None):
    """Column merge with temporary casefolded keys; restore left orthography."""
    if not isinstance(on, str):
        raise ValueError(f"normalize: casefold currently supports a single string 'on' column, got {on!r}")
    left_raw = left[on]
    right_raw = right[on]
    _facade()._raise_if_casefold_collision(left_raw, side='left', field=on)
    _facade()._raise_if_casefold_collision(right_raw, side='right', field=on)
    left_map = _facade()._casefold_display_map(left_raw)
    right_map = _facade()._casefold_display_map(right_raw)
    display = {**right_map, **left_map}
    left_work = left.copy()
    right_work = right.copy()
    left_work[on] = left_raw.map(_facade()._casefold_join_value)
    right_work[on] = right_raw.map(_facade()._casefold_join_value)
    merge_kwargs = {}
    if validate is not None:
        merge_kwargs['validate'] = validate
    merged = _facade().pd.merge(left_work, right_work, on=on, how=how, suffixes=(lsuffix, rsuffix), **merge_kwargs)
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
        right_name = f'{col}{rsuffix}' if rsuffix else col
        if right_name in left.columns:
            drop.append(col)
            continue
        if lsuffix:
            left_name = f'{col}{lsuffix}'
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
        right_name = f'{col}{rsuffix}' if rsuffix else col
        if right_name in left.columns:
            drop.append(col)
            continue
        if lsuffix:
            left_name = f'{col}{lsuffix}'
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
    final_df = _facade().pd.DataFrame(index=[0])
    # Iterate over each data source in the details
    for specs in details['specifications']:
        # Read each DataFrame using the read_data function
        df, _ = _facade().read_data(_facade()._propagate_path_context(details, specs))
        # Verify we have a DataFrame with exactly one row
        if not isinstance(df, _facade().pd.DataFrame):
            raise ValueError('Each specification must result in a DataFrame')
        if len(df.index) != 1:
            raise ValueError(f'Each specification must result in a single row DataFrame. Got {len(df.index)} rows')
        # Add columns from this DataFrame to final_df
        for col in df.columns:
            final_df[col] = df[col].iloc[0]
    if len(final_df.columns) == 0:
        raise ValueError('No data sources provided for stack.')
    return _facade()._store_frame(final_df)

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
        df, _ = _facade().read_data(_facade()._propagate_path_context(details, specs))
        dfs.append(df)
    if not dfs:
        raise ValueError('No data sources provided for vstack.')
    # Option for resetting index
    reset_index = details.get('reset_index', False)
    # Perform vertical stacking
    stacked_df = _facade().pd.concat(dfs, axis=0, ignore_index=reset_index)
    return _facade()._store_frame(stacked_df)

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
    if 'index' not in details:
        raise ValueError('Field "index" missing in data source details for read_series.')
    df, _ = _facade().read_data(details=_facade()._propagate_path_context(details, details['specifications']))
    df.set_index(details['index'], inplace=True)
    unique_index = df.index.unique()
    newdf = _facade().pd.DataFrame(index=unique_index, columns=[details['index']] + list(df.columns), dtype='object')
    for ind in unique_index:
        # Compute how many times the index should be repeated.
        ind_length = len(df.loc[ind].index)
        _facade().set_value_with_coercion(newdf, ind, details['index'], ind)
        for col in df.columns:
            if isinstance(df.loc[ind, col], _facade().pd.Series):
                _facade().set_value_with_coercion(newdf, ind, col, df.loc[ind, col].to_list())
            else:
                _facade().set_value_with_coercion(newdf, ind, col, [df.loc[ind, col]])
    newdf.reset_index(drop=True, inplace=True)
    return _facade()._store_frame(newdf)

def _validate_wide_flatten_order(order: str) -> None:
    if order not in ('index_then_field', 'field_then_index'):
        errmsg = f'wide_flatten order must be "index_then_field" or "field_then_index", got "{order}".'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)

def _validate_wide_flatten_index(index, separator: str) -> None:
    if not index.is_unique:
        duplicates = index[index.duplicated()].unique().tolist()
        errmsg = f'wide_flatten requires a unique index (cannot unstack ambiguously). Duplicate labels: {duplicates}.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    for label in index:
        label_str = str(label)
        if separator and separator in label_str:
            errmsg = f'wide_flatten separator "{separator}" appears in index label "{label_str}". Choose a separator that does not occur in index strings (v1 policy).'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)

def compose_wide_column_name(key, field, *, separator: str='_', order: str='index_then_field') -> str:
    """Build a wide column name from index key and field (CIP-0010)."""
    _facade()._validate_wide_flatten_order(order)
    key_s, field_s = (str(key), str(field))
    if order == 'index_then_field':
        return f'{key_s}{separator}{field_s}'
    return f'{field_s}{separator}{key_s}'

def parse_wide_column_name(name, *, separator: str='_', order: str='index_then_field', keys, fields=None):
    """Parse a wide column name into ``(key, field)`` (CIP-0010 Pattern A).

    ``keys`` are the authoritative index labels (e.g. from ``flattenKeys``).
    Matching prefers longer key strings so one key is not a prefix of another.
    When ``fields`` is given, names must match an exact key/field composition;
    otherwise the remainder after the key+separator is the field name.

    :return: ``(key, field)`` where ``key`` is the object from ``keys``.
    """
    _facade()._validate_wide_flatten_order(order)
    name_s = str(name)
    keyed = sorted(list(keys), key=lambda k: len(str(k)), reverse=True)
    if not keyed:
        errmsg = f'Cannot parse wide name "{name_s}": no keys provided.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    if fields is not None:
        field_list = list(fields)
        for key in keyed:
            for field in field_list:
                expected = _facade().compose_wide_column_name(key, field, separator=separator, order=order)
                if name_s == expected:
                    return (key, field)
        errmsg = f'Cannot parse wide name "{name_s}" with separator={separator!r} order={order!r}, keys={list(map(str, keyed))}, fields={list(map(str, field_list))}.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    if order == 'index_then_field':
        for key in keyed:
            prefix = f'{key}{separator}'
            if name_s.startswith(prefix) and len(name_s) > len(prefix):
                return (key, name_s[len(prefix):])
    else:
        for key in keyed:
            suffix = f'{separator}{key}'
            if name_s.endswith(suffix) and len(name_s) > len(suffix):
                return (name_s[:-len(suffix)], key)
    errmsg = f'Cannot parse wide name "{name_s}" with separator={separator!r} order={order!r} and keys={list(map(str, keyed))}.'
    _facade().log.error(errmsg)
    raise ValueError(errmsg)

def wide_flatten_dataframe(df: _facade().pd.DataFrame, *, separator: str='_', order: str='index_then_field', columns: list | None=None, keys_field: str | None='flattenKeys') -> _facade().pd.DataFrame:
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
    _facade()._validate_wide_flatten_order(order)
    if not isinstance(df, _facade().pd.DataFrame):
        errmsg = f'wide_flatten expects a pandas DataFrame, got {type(df).__name__}.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    work = df
    if columns is not None:
        missing = [c for c in columns if c not in work.columns]
        if missing:
            errmsg = f'wide_flatten columns not present in DataFrame: {missing}. Available columns: {list(work.columns)}.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        work = work.loc[:, list(columns)]
    _facade()._validate_wide_flatten_index(work.index, separator)
    if keys_field is not None and keys_field in work.columns:
        errmsg = f'wide_flatten keys_field "{keys_field}" collides with a value column. Rename keys_field or omit that column from columns.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    keys_list = list(work.index)
    if work.shape[0] == 0:
        # One empty row; optional empty key list for Liquid loops.
        if keys_field is None:
            return _facade().pd.DataFrame(index=[0])
        return _facade().pd.DataFrame({keys_field: [[]]}, index=[0])
    # stack → MultiIndex (index, field); unstack → (field, index)
    if order == 'index_then_field':
        try:
            series = work.stack(future_stack=True)
        except TypeError:
            # pandas < 2.1
            series = work.stack()
    else:
        series = work.unstack()
    wide = series.to_frame().T
    wide.columns = [separator.join(map(str, col if isinstance(col, tuple) else (col,))) for col in wide.columns]
    wide.index = _facade().pd.RangeIndex(len(wide))
    if keys_field is not None:
        if keys_field in wide.columns:
            errmsg = f'wide_flatten keys_field "{keys_field}" collides with a widened column name.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        wide[keys_field] = [keys_list]
    return wide

def wide_unflatten_dataframe(wide: _facade().pd.DataFrame, *, separator: str='_', order: str='index_then_field', keys_field: str | None='flattenKeys', fields: list | None=None) -> _facade().pd.DataFrame:
    """Inverse of materialized :func:`wide_flatten_dataframe` (CIP-0010 Pattern B).

    Rebuilds a tall frame from a single wide row. Uses ``keys_field`` (default
    ``flattenKeys``) for index labels when present; otherwise keys must be
    recoverable from column names via ``fields`` or parse rules.

    Not the default Save path for catalogs — prefer Pattern A virtual views.
    """
    _facade()._validate_wide_flatten_order(order)
    if not isinstance(wide, _facade().pd.DataFrame):
        errmsg = f'wide_unflatten expects a pandas DataFrame, got {type(wide).__name__}.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    if len(wide) == 0:
        return _facade().pd.DataFrame()
    if len(wide) != 1:
        errmsg = f'wide_unflatten expects a single wide row, got {len(wide)} rows.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    row = wide.iloc[0]
    value_columns = [c for c in wide.columns if c != keys_field]
    if keys_field is not None and keys_field in wide.columns:
        keys = list(row[keys_field])
    else:
        keys = None
    if not value_columns:
        if keys is not None:
            return _facade().pd.DataFrame(index=_facade().pd.Index(keys))
        return _facade().pd.DataFrame()
    if keys is None:
        if fields is None:
            errmsg = 'wide_unflatten needs keys_field on the wide row or an explicit fields list to recover keys from column names.'
            _facade().log.error(errmsg)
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
                if order == 'index_then_field':
                    suffix = f'{separator}{field}'
                    if str(col).endswith(suffix) and len(str(col)) > len(suffix):
                        key = str(col)[:-len(suffix)]
                        if key not in discovered:
                            discovered.append(key)
                        matched = True
                        break
                else:
                    prefix = f'{field}{separator}'
                    if str(col).startswith(prefix) and len(str(col)) > len(prefix):
                        key = str(col)[len(prefix):]
                        if key not in discovered:
                            discovered.append(key)
                        matched = True
                        break
            if not matched:
                errmsg = f'wide_unflatten cannot recover key from column "{col}" with fields={fields}.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
        keys = discovered
    _facade()._validate_wide_flatten_index(_facade().pd.Index(keys), separator)
    field_names = list(fields) if fields is not None else None
    if field_names is None:
        field_names = []
        for col in value_columns:
            _, field = _facade().parse_wide_column_name(col, separator=separator, order=order, keys=keys, fields=None)
            if field not in field_names:
                field_names.append(field)
    tall = _facade().pd.DataFrame(index=_facade().pd.Index(keys), columns=field_names, dtype='object')
    for col in value_columns:
        key, field = _facade().parse_wide_column_name(col, separator=separator, order=order, keys=keys, fields=field_names)
        _facade().set_value_with_coercion(tall, key, field, row[col])
    return _facade()._store_frame(tall)

def wide_view_get(data, wide_name: str, *, separator: str='_', order: str='index_then_field', keys=None, fields=None):
    """Get a tall-store cell via a wide column name (CIP-0010 Pattern A).

    Does not reshape ``data``. For :class:`~lynguine.assess.data.CustomDataFrame`
    uses focus ``set_index`` / ``set_column`` / ``get_value``; for a plain
    DataFrame uses label-based ``.at``.
    """
    if keys is None:
        keys = list(data.index)
    key, field = _facade().parse_wide_column_name(wide_name, separator=separator, order=order, keys=keys, fields=fields)
    if hasattr(data, 'get_value') and hasattr(data, 'set_index') and hasattr(data, 'set_column'):
        data.set_index(key)
        data.set_column(field)
        return data.get_value()
    return data.at[key, field]

def wide_view_set(data, wide_name: str, value, *, separator: str='_', order: str='index_then_field', keys=None, fields=None):
    """Set a tall-store cell via a wide column name (CIP-0010 Pattern A).

    Does not reshape ``data``. Shape (nrows, ncols) is unchanged.
    """
    if keys is None:
        keys = list(data.index)
    key, field = _facade().parse_wide_column_name(wide_name, separator=separator, order=order, keys=keys, fields=fields)
    if hasattr(data, 'set_value') and hasattr(data, 'set_index') and hasattr(data, 'set_column'):
        data.set_index(key)
        data.set_column(field)
        data.set_value(value)
        return data
    _facade().set_value_with_coercion(data, key, field, value)
    return data

def _nested_tall_index_column(specifications):
    """Return nested ``index`` column name for tall identity, if a string."""
    if not isinstance(specifications, dict):
        return None
    nested = specifications.get('index')
    if isinstance(nested, dict):
        nested = nested.get('name')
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
    if details.get('type') != 'wide_flatten':
        raise ValueError('Expected details type to be "wide_flatten".')
    if 'specifications' not in details:
        raise ValueError('Details must include "specifications".')
    specs = details['specifications']
    df, _ = _facade().read_data(details=_facade()._propagate_path_context(details, specs))
    # Tall identity (Phase 3 / REQ-000C): nested index column, not outer index.
    tall_col = _facade()._nested_tall_index_column(specs)
    if tall_col is not None and tall_col in df.columns:
        df = df.set_index(tall_col, drop=True)
    separator = details.get('separator', '_')
    order = details.get('order', 'index_then_field')
    columns = details.get('columns')
    if 'keys_field' in details:
        keys_field = details['keys_field']
        if keys_field is False:
            keys_field = None
    else:
        keys_field = 'flattenKeys'
    _facade().log.debug(f'wide_flatten: separator={separator!r} order={order!r} input_rows={len(df.index)} input_cols={len(df.columns)} columns_subset={columns} keys_field={keys_field!r} tall_index_column={tall_col!r}')
    wide = _facade().wide_flatten_dataframe(df, separator=separator, order=order, columns=columns, keys_field=keys_field)
    # Singleton result label (wrapping index); omit → legacy RangeIndex 0.
    if 'index' in details:
        result_label = details['index']
        if not isinstance(result_label, str):
            errmsg = f'wide_flatten wrapping index must be a string label for the singleton wide row, got {type(result_label).__name__}.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        wide.index = _facade().pd.Index([result_label])
    _facade().log.debug(f'wide_flatten: output_rows={len(wide.index)} output_cols={len(wide.columns)} result_index={list(wide.index)!r}')
    return wide

def explode_list_field(df, field, inherit=None, index=None, drop_incomplete=False, incomplete_field='embedding', source=None, position=None, key=None, key_separator=':') -> _facade().pd.DataFrame:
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
        raise ValueError(f'explode field must be a string or a non-empty list of distinct strings, got {field!r}.')
    if len(fields) > 1 and (not source):
        raise ValueError(f'explode over several fields {fields} needs "source" to name the column recording which field each child came from.')
    if key is not None:
        key = [key] if isinstance(key, str) else list(key)
        if not key:
            raise ValueError('explode key must be a non-empty list of columns.')
        if not index:
            raise ValueError('explode key needs an index name to build.')
    work = _facade()._as_pandas(df).copy()
    if work.index.name and work.index.name not in work.columns:
        work = work.reset_index()
    present = [f for f in fields if f in work.columns]
    if not present:
        # Already-tall stores (e.g. DODS chunks.yml after a prior Save) keep
        # ``explode:`` in the interface for the next write path; missing field
        # means the list was materialized earlier — reload as-is (CIP-0020).
        _facade().log.warning(f'explode field "{field}" is not a column (have {list(work.columns)}); skipping explode on read.')
        return work
    if len(present) != len(fields):
        missing = [f for f in fields if f not in work.columns]
        errmsg = f'explode fields {missing} are not columns while {present} are (have {list(work.columns)}).'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    inherit = list(inherit or [])
    added = [c for c in (source, position) if c]
    if key is not None:
        added.append(index)
    if len(set(added)) != len(added):
        raise ValueError(f'explode source, position and built index must differ, got {added}.')
    clash = [c for c in added if c in inherit]
    if clash:
        raise ValueError(f'explode columns {clash} are also listed in inherit; choose different names.')
    missing_inherit = [c for c in inherit if c not in work.columns]
    if missing_inherit:
        _facade().log.warning(f'explode inherit columns not present, skipping: {missing_inherit} (have {list(work.columns)}).')
        inherit = [c for c in inherit if c in work.columns]
    rows = []
    for _, parent in work.iterrows():
        parent_vals = {c: parent[c] for c in inherit}
        for fname in fields:
            items = parent[fname]
            if items is None or (isinstance(items, float) and _facade().pd.isna(items)):
                items = []
            elif isinstance(items, _facade().np.ndarray):
                items = items.tolist()
            if not isinstance(items, (list, tuple)):
                errmsg = f'explode field "{fname}" must be a list of mappings, got {type(items).__name__}.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
            for pos, item in enumerate(items, start=1):
                if hasattr(item, 'to_dict'):
                    item = item.to_dict()
                if not isinstance(item, dict):
                    errmsg = f'explode field "{fname}" items must be mappings, got {type(item).__name__}.'
                    _facade().log.error(errmsg)
                    raise ValueError(errmsg)
                item_clash = [c for c in added if c in item]
                if item_clash:
                    errmsg = f'explode columns {item_clash} are already keys of items in field "{fname}"; choose different names.'
                    _facade().log.error(errmsg)
                    raise ValueError(errmsg)
                row = dict(parent_vals)
                row.update(item)
                if source:
                    row[source] = fname
                if position:
                    row[position] = pos
                if key is not None:
                    row[index] = _facade()._explode_key(row, key, key_separator)
                rows.append(row)
    out = _facade().pd.DataFrame(rows)
    if drop_incomplete and (not out.empty):
        if incomplete_field not in out.columns:
            out = out.iloc[0:0]
        else:
            keep_mask = out[incomplete_field].map(lambda v: not _facade()._is_missing_cell(v))
            out = out.loc[keep_mask]
    if index:
        if out.empty:
            if index not in out.columns:
                out[index] = _facade().pd.Series(dtype=object)
            out = out.set_index(index, drop=False)
            out.index.name = index
            return out
        if index not in out.columns:
            errmsg = f'explode index "{index}" is not a key on exploded rows.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        if out[index].duplicated().any():
            dups = out.loc[out[index].duplicated(), index].unique().tolist()
            errmsg = f'explode index "{index}" is not unique: {dups}.'
            _facade().log.error(errmsg)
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
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        val = row[col]
        if _facade()._is_missing_cell(val):
            errmsg = f'explode key column "{col}" is missing on a row: {row!r}.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        parts.append(str(val))
    return separator.join(parts)

EXPLODE_SPEC_KEYS = frozenset({'field', 'inherit', 'index', 'drop_incomplete', 'incomplete_field', 'source', 'position', 'key', 'key_separator'})

def explode_fields(spec) -> list:
    """List of list-valued fields named by an ``explode`` mapping's ``field``."""
    if not isinstance(spec, dict) or 'field' not in spec:
        return []
    field = spec['field']
    return [field] if isinstance(field, str) else list(field or [])

def explode_from_spec(df, spec, index=None, *, apply_drop_incomplete=True):
    """Validate an ``explode`` mapping and apply it to *df* (CIP-0014, CIP-0035).

    *index* is the child index name chosen by the caller (store ``index`` or
    ``explode.index``). Unknown keys raise so that a misspelt option is not
    silently ignored.
    """
    if not isinstance(spec, dict) or 'field' not in spec:
        raise ValueError('explode must be a mapping with "field".')
    unknown = sorted((str(k) for k in set(spec) - _facade().EXPLODE_SPEC_KEYS))
    if unknown:
        raise ValueError(f"Unknown keys in explode: {', '.join(unknown)}. Allowed keys are {', '.join(sorted(_facade().EXPLODE_SPEC_KEYS))}.")
    kwargs = {}
    if apply_drop_incomplete:
        kwargs['drop_incomplete'] = bool(spec.get('drop_incomplete', False))
        kwargs['incomplete_field'] = spec.get('incomplete_field', 'embedding')
    return _facade().explode_list_field(df, field=spec['field'], inherit=spec.get('inherit'), index=index, source=spec.get('source'), position=spec.get('position'), key=spec.get('key'), key_separator=spec.get('key_separator', ':'), **kwargs)

def _packable_cell(val):
    if isinstance(val, _facade().np.ndarray):
        return val.tolist()
    if _facade().pd.isna(val) if _facade().np.ndim(val) == 0 else False:
        return val
    return val

def _empty_packed_frame(columns, index_value, index_name) -> _facade().pd.DataFrame:
    """One corpus row with empty array cells for each packed column."""
    packed = {dest: [[]] for dest in columns}
    idx_name = index_name or 'Name'
    out = _facade().pd.DataFrame(packed, index=_facade().pd.Index([index_value], name=idx_name))
    if idx_name not in out.columns:
        out.insert(0, idx_name, index_value)
    return out

def pack_dataframe(df, columns, index_value='corpus', index_name='Name', drop_incomplete=False, incomplete_field='embedding') -> _facade().pd.DataFrame:
    """Stack selected columns into one row of aligned array cells (CIP-0014)."""
    work = _facade()._as_pandas(df).copy()
    if not isinstance(columns, dict) or not columns:
        raise ValueError('pack.columns must be a mapping of dest: source.')
    if work.empty:
        return _facade()._empty_packed_frame(columns, index_value, index_name)
    missing = [src for src in columns.values() if src not in work.columns]
    if missing:
        only_incomplete = drop_incomplete and incomplete_field in set(columns.values()) and (set(missing) == {incomplete_field})
        if only_incomplete:
            # Extract-only Save: explode has phrase/doc_id but no embedding yet.
            return _facade()._empty_packed_frame(columns, index_value, index_name)
        errmsg = f'pack source columns not present: {missing}.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    check = incomplete_field if incomplete_field in set(columns.values()) else None
    if check is not None:
        mask = work[check].isna()
        if mask.any() and (not drop_incomplete):
            errmsg = f'pack: {int(mask.sum())} row(s) missing {check}; set drop_incomplete: true to skip them.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        if drop_incomplete:
            work = work.loc[~mask]
    if work.empty:
        return _facade()._empty_packed_frame(columns, index_value, index_name)
    packed = {}
    for dest, src in columns.items():
        packed[dest] = [[_facade()._packable_cell(v) for v in work[src].tolist()]]
    idx_name = index_name or 'Name'
    out = _facade().pd.DataFrame(packed, index=_facade().pd.Index([index_value], name=idx_name))
    if idx_name not in out.columns:
        out.insert(0, idx_name, index_value)
    return out

def _drop_nested_keys(cell, drop):
    """Return a copy of *cell* without mapping keys in *drop*."""
    if isinstance(cell, _facade().np.ndarray):
        cell = cell.tolist()
    if isinstance(cell, list):
        return [_drop_nested_keys(item, drop) for item in cell]
    if isinstance(cell, dict):
        return {key: _drop_nested_keys(val, drop) for key, val in cell.items() if key not in drop}
    return cell

def omit_nested_keys_frame(df, details):
    """Copy list-of-dict cells without bulky nested keys (CIP-0014 write).

    ``omit_nested_keys`` maps a column name to keys to strip, e.g.
    ``extraction_phrases: [embedding]``. The source frame is not mutated, so
    in-memory embeddings remain available for pack on the same Save.
    """
    spec = details.get('omit_nested_keys') if isinstance(details, dict) else None
    if not spec or not isinstance(spec, dict):
        return df
    work = _facade()._as_pandas(df).copy()
    for col, keys in spec.items():
        if col not in work.columns:
            continue
        if isinstance(keys, str):
            drop = {keys}
        else:
            drop = set(keys)
        work[col] = [_facade()._drop_nested_keys(cell, drop) for cell in work[col].tolist()]
    return work

def omit_columns_frame(df, details):
    """Drop write-only-ignored columns (e.g. embedding) without mutating source."""
    names = details.get('omit_columns') if isinstance(details, dict) else None
    if not names:
        return df
    work = _facade()._as_pandas(df)
    drop = [col for col in names if col in work.columns]
    if not drop:
        return df
    return work.drop(columns=drop)

def reshape_for_write(df, details) -> _facade().pd.DataFrame:
    """Apply CIP-0014 explode / pack declared on a store, then write."""
    frame = _facade()._as_pandas(df)
    if 'explode' in details:
        spec = details['explode']
        frame = _facade().explode_from_spec(frame, spec, index=_facade()._store_index_name(details) or (spec.get('index') if isinstance(spec, dict) else None))
    if 'pack' in details and isinstance(details['pack'], dict):
        spec = details['pack']
        if 'columns' not in spec:
            raise ValueError('pack must include "columns" mapping dest: source.')
        frame = _facade().pack_dataframe(frame, columns=spec['columns'], index_value=spec.get('index_value', 'corpus'), index_name=_facade()._store_index_name(details) or spec.get('index_name') or 'Name', drop_incomplete=bool(spec.get('drop_incomplete', False)), incomplete_field=spec.get('incomplete_field', 'embedding'))
    return frame

