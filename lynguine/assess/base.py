"""Base assess accessors and DataObject (CIP-0030).

Public names are re-exported from ``lynguine.assess.data``.
"""
from collections.abc import Hashable
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

import numpy as np
import pandas as pd

from .. import access
from ..config.interface import Interface
from ..util.dataframe import (
    is_missing_store_value,
    set_value_with_coercion,
    upcast_string_column,
)
from ..util.dtypes import coerce_write_value, view_missing
from ..util.misc import is_valid_var
from .compute import Compute


def _facade():
    """Return the public assess.data facade so monkeypatches still apply."""
    from lynguine.assess import data as _data
    return _data

def _stamp_path_roots(details, interface):
    """Copy Interface path roots onto access-stage details (CIP-000A).

    YAML keys ``allowed_roots`` / ``unbounded_paths`` are stripped so a
    config file cannot enlarge the jail.
    """
    if not isinstance(interface, Interface):
        return
    if isinstance(details, list):
        for entry in details:
            _stamp_path_roots(entry, interface)
        return
    if not isinstance(details, dict):
        return
    details.pop('allowed_roots', None)
    details.pop('unbounded_paths', None)
    if getattr(interface, 'unbounded_paths', False):
        details['unbounded_paths'] = True
    elif getattr(interface, 'allowed_roots', None):
        details['allowed_roots'] = list(interface.allowed_roots)
    if 'specifications' in details:
        _stamp_path_roots(details['specifications'], interface)

# Access-spec keys that should become ints after Liquid render (e.g. mu limit).
_LIQUID_INT_KEYS = frozenset({'limit', 'nrows', 'maxnum', 'min_chars', 'max_units', 'min_unit_chars', 'max_units_per_message'})

def _parameter_liquid_context(interface):
    """Build a Liquid render context from constants/parameters before Access.

    Input specs may template fields such as ``query:`` or ``filename:``
    against stage knobs. Parameters normally load *after* input in
    ``from_flow``; this helper reads them first into a plain dict so
    Access can expand templates without changing join order.
    """
    import copy
    ctx = {}
    for key in ('constants', 'global_consts', 'parameters', 'globals'):
        if key not in interface:
            continue
        item = interface[key]
        if not isinstance(item, dict):
            continue
        details = copy.deepcopy(item)
        if 'base_directory' not in details and 'base_directory' in interface:
            details['base_directory'] = interface['base_directory']
        _stamp_path_roots(details, interface)
        try:
            if key not in ('constants', 'global_consts') and (not access.io.data_exists(details)):
                continue
            df, _ = access.io.read_data(details)
        except Exception as exc:
            _facade().log.debug(f'Skipping Liquid context for "{key}": {exc}')
            continue
        if isinstance(df, pd.DataFrame):
            idx_field = details.get('index')
            if isinstance(idx_field, str) and idx_field in df.columns:
                df = df.set_index(idx_field)
            if 'select' in details:
                row = df.loc[details['select']]
                series = row.iloc[0] if isinstance(row, pd.DataFrame) else row
            elif len(df) == 1:
                series = df.iloc[0]
            else:
                continue
        elif isinstance(df, pd.Series):
            series = df
        else:
            continue
        for name, value in series.items():
            if is_missing_store_value(value):
                continue
            ctx[str(name)] = value
    return ctx

# Nested under Access specs: leave these alone so row-time Liquid
# (render_liquid ``template:`` / row_args) is not emptied against parameters.
_LIQUID_SKIP_KEYS = frozenset({'mapping', 'row_args', 'template'})

def _liquid_expand_structure(obj, ctx, key=None, only=None):
    """Recursively Liquid-render strings that contain ``{{`` against ``ctx``.

    Integer-like results for known keys (``limit``, ``nrows``, …) are
    coerced to ``int`` so readers that expect numbers keep working.

    ``template`` / ``row_args`` / ``mapping`` are not expanded: those
    ``{{ field }}`` strings bind per row at compute time, not against
    the parameters context (missing names render empty in LAX mode and
    collapse indexes such as ``mail_key`` to ``::``). Compute *args*
    such as ``min_chars: "{{ min_unit_chars }}"`` still expand.

    ``only`` is an optional test of the strings to expand.
    """
    if not ctx:
        return obj
    if isinstance(obj, dict):
        out = {}
        for name, value in obj.items():
            if name in _LIQUID_SKIP_KEYS:
                out[name] = value
            else:
                out[name] = _liquid_expand_structure(value, ctx, key=name, only=only)
        return out
    if isinstance(obj, list):
        return [_liquid_expand_structure(value, ctx, only=only) for value in obj]
    if isinstance(obj, str) and '{{' in obj and (only is None or only(obj)):
        from ..util.liquid import add_date_filter, lax_environment, render_template

        rendered = render_template(add_date_filter(lax_environment()), obj, ctx)
        if key in _LIQUID_INT_KEYS:
            text = str(rendered).strip()
            try:
                return int(text)
            except (TypeError, ValueError):
                return rendered
        return rendered
    return obj

def _liquid_expand_access_details(details, ctx, only=None):
    """Deep-copy Access details and expand Liquid against parameter context."""
    import copy
    if not ctx or not isinstance(details, dict):
        return details
    expanded = copy.deepcopy(details)
    return _liquid_expand_structure(expanded, ctx, only=only)

def _parameter_assign_kwargs(df, data):
    """Keyword args for ``DataFrame.assign`` from a parameter Series.

    ``df.assign(**series)`` unpacks list/tuple/dict values as columns.
    An empty list then raises ``ValueError: Length of values (0) does
    not match length of index (N)`` (01_chunk ``facilitator_names: []``).
    Sequence values are broadcast as object cells instead.
    """
    if not isinstance(data, pd.Series):
        return dict(data)
    n = len(df)
    index = df.index
    payload = {}
    for key, value in data.items():
        if isinstance(value, (list, tuple, dict, set)):
            payload[key] = pd.Series([value] * n, index=index, dtype=object)
        elif isinstance(value, np.ndarray) and value.ndim != 0:
            payload[key] = pd.Series([value] * n, index=index, dtype=object)
        else:
            payload[key] = value
    return payload

def _is_missing_scalar(value):
    """True for a scalar missing value (None, NaN, pd.NA, NaT)."""
    if value is None:
        return True
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return False
    return missing is True or (isinstance(missing, np.bool_) and bool(missing))

def _same_value(a, b):
    """Compare two cell values as whole values.

    ``Series == value`` compares element-wise, which breaks for list, dict and
    array cells. This compares the Python objects themselves; missing scalars
    (None / NaN / pd.NA) are treated as equal to each other.
    """
    if _is_missing_scalar(a) or _is_missing_scalar(b):
        return _is_missing_scalar(a) and _is_missing_scalar(b)
    try:
        result = a == b
        if isinstance(result, (np.ndarray, pd.Series)):
            return np.shape(a) == np.shape(b) and bool(np.all(result))
        return bool(result)
    except (TypeError, ValueError):
        return False

def _object_series(values: dict, name=None) -> pd.Series:
    """Make a singleton store, with each value kept whole, from a dictionary."""
    return pd.Series(list(values.values()), index=pd.Index(list(values)), dtype=object, name=name)

def _shared_value(typ: str, column, rows: pd.Series):
    """
    Return the one value that all the rows of a column share.

    :raises ValueError: If they differ.
    """
    first = rows.iloc[0]
    if not all(_same_value(value, first) for value in rows):
        errmsg = f'Column "{column}" in "{typ}" holds one value for the whole frame, but its rows are not all the same.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    return first

def _shared_values(typ: str, df, columns, previous: pd.Series | None=None, joined: bool=False) -> pd.Series:
    """
    Make a singleton store from the rows of a frame, which must all be the same.

    :param previous: The store before. It gives the values if there are no rows, and the
        row key.
    :param joined: The rows come from a join, which leaves values missing where nothing
        matched. Ignore those.
    :raises ValueError: If the rows of a column differ.
    """
    values = {}
    for column in columns:
        rows = df[column]
        if joined:
            found = [not _is_missing_scalar(value) for value in rows]
            rows = rows[found] if any(found) else rows
        if len(rows) > 0:
            values[column] = _shared_value(typ, column, rows)
        else:
            kept = previous is not None and column in previous.index
            values[column] = previous[column] if kept else None
    return _object_series(values, name=None if previous is None else previous.name)

def _declared_logical(data_object, col_label):
    """Return the CIP-0024 logical type for *col_label*, if declared."""
    declared = getattr(data_object, "declared_dtypes", None) or {}
    return declared.get(col_label)


def _coerce_declared_write(data_object, col_label, value, row_label=None):
    """Validate a write against a declared type; undeclared columns pass through."""
    logical = _declared_logical(data_object, col_label)
    if not logical or logical == "any":
        return value, True
    return coerce_write_value(value, logical, column=col_label, row=row_label), False


def _set_value_with_coercion(data, row_label, col_label, value, allow_upcast=True):
    """Set a value in a DataFrame, coercing column dtype when necessary.

    Delegates to :func:`lynguine.util.dataframe.set_value_with_coercion`
    so access-stage helpers can share the same write policy (CIP-0023).
    Declared columns (CIP-0024) set ``allow_upcast=False``.
    """
    set_value_with_coercion(data, row_label, col_label, value, allow_upcast=allow_upcast)

class Accessor:

    def __init__(self, data):
        self._data_object = data

    def __getitem__(self, key):
        raise NotImplementedError('This is a base accessor class')

    def __setitem__(self, key, value):
        raise NotImplementedError('This is a base accessor class')

class DataObject:

    # Set by subclasses.
    types: ClassVar[dict[str, list[str]]]
    # Each store is a table (a DataFrame) or a singleton (a Series). Read one with _table or
    # _singleton, and replace one with _set_store (CIP-0048).
    _d: dict[str, pd.DataFrame | pd.Series]
    # The row key of each singleton store. Its kind is recorded here, not taken from its value.
    _singletons: dict[str, Hashable | None]
    # Columns dropped from each singleton store, to clear when it is saved.
    _dropped: dict[str, set]
    _column_name_map: dict[str, str]
    _index: Hashable | None
    _selector: Hashable | None
    _subindex: Hashable | None

    def __init__(self, data=None, colspecs=None, index=None, column=None, selector=None, subindex=None):
        self.at = self._AtAccessor(self)
        self.iloc = self._IlocAccessor(self)
        self.loc = self._LocAccessor(self)
        self._mapping_cache = {}
        self.declared_dtypes = {}
        _facade().log.debug('lynguine.assess.data.DataObject initialiser called.')

    if TYPE_CHECKING:
        # ViewsMixin provides this. Defining it here would hide that version.
        def update_name_column_map(self, name: str, column: str) -> None: ...

    def get_column_type(self, col):
        """Return the type of a column, or None if there is no such column."""
        raise NotImplementedError('This is a base class')

    def get_series_columns(self):
        """Return the columns of the series types."""
        raise NotImplementedError('This is a base class')

    def _distribute_data(self, data):
        """Split a data frame between the stores."""
        raise NotImplementedError('This is a base class')

    def _invalidate_mapping_cache(self):
        """Clear the per-index mapping memo (CIP-0016). Not a second data store."""
        cache = getattr(self, '_mapping_cache', None)
        if cache is not None:
            cache.clear()

    class _AtAccessor(Accessor):

        def __init__(self, data):
            super().__init__(data=data)

    class _LocAccessor(Accessor):

        def __init__(self, data):
            super().__init__(data=data)

    class _IlocAccessor(Accessor):

        def __init__(self, data):
            super().__init__(data=data)

    def get_subseries(self, *, index=None) -> pd.DataFrame:
        """
        Get the subseries that is the focus for the DataFrame.

        :param index: The record to use, without moving the focus. If None, use the focus.
        :return: The subseries that is the focus for the DataFrame.
        """
        if index is None:
            index = self.get_index()
        stores = [typ for typ in self.types['series'] if self.colspecs.get(typ)]
        if len(stores) == 1:
            # With nothing to join, copy only this record's rows, not the whole store.
            store = self._table(stores[0])
            return store.loc[store.index.isin([index]), list(self.colspecs[stores[0]])]
        # The series types are stored in cls.types["series"]
        # Extract DataFrames from that class and merge them.
        series = None
        for typ in self.types['series']:
            data = pd.DataFrame()
            if typ in self.colspecs:
                for col in self.colspecs[typ]:
                    data[col] = self._table(typ)[col]
                if series is None:
                    series = data
                else:
                    series = series.join(data, how='outer')
        if series is None:
            raise AttributeError('There are no series columns.')  # Callers may catch this type.
        # Use the in focus index to choose which part of the series is returned.
        return series[series.index.isin([index])]

    def get_subindices(self, *, index=None, selector=None) -> pd.Index | list:
        """
        Get the subindices that are the focus for the DataFrame.

        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: The column that tells the entries apart. If None, use the
            current selector.
        :return: The subindices that are the focus for the DataFrame.
        """
        if selector is None:
            selector = self._selector
        if selector is None:
            return []
        try:
            subseries = (self.get_subseries() if index is None else self.get_subseries(index=index))[selector]
            return pd.Index(subseries.values, name=selector, dtype='object')
        except KeyError as err:
            raise KeyError(f'Could not find index "{err}" in the subseries when using it as a selector.') from err

    def get_subseries_values(self, column=None, *, index=None):
        """
        Return a pd.Series containing all the values in a column.

        :param column: The column to use, without moving the focus. If None, use the focus.
        :param index: The record to use, without moving the focus. If None, use the focus.
        """
        if column is None:
            column = self.get_column()
        if column == None:
            return None
        if index is None:
            index = self.get_index()
        typ = self._col_source(column)
        if self.isseries(column):
            store = self._table(typ)
            indexer = store.index.isin([index])
            if indexer.sum() > 0:
                return store.loc[indexer, column]
            else:
                _facade().log.warning(f'No data available with index "{index}" returning None.')
                return None
        else:
            _facade().log.warning(f'"{column}" is not a series column, type is "{typ}" returning "None"')
            return None

    def get_column_values(self):
        """Return all values in the focused column (for assess ``column_args``).

        Unlike ``get_subseries_values`` (series partition / focused parent), this
        returns the full column Series from the underlying store so postcompute
        aggregates can see values written by earlier compute entries.
        """
        column = self.get_column()
        if column is None:
            return None
        if column not in self.columns and column == self.index.name:
            return pd.Series(list(self.index), index=self.index, name=column, dtype=object)
        typ = self._col_source(column)
        if typ not in self._d:
            _facade().log.warning(f'No column "{column}" available in store type "{typ}" for get_column_values.')
            return None
        if self._is_singleton_store(typ):
            store = self._singleton(typ)
            if column not in store.index:
                _facade().log.warning(f'No column "{column}" available in singleton store type "{typ}" for get_column_values.')
                return None
            val = store[column]
            return pd.Series([val] * len(self.index), index=self.index, name=column, dtype=object)
        store = self._table(typ)
        if column not in store.columns:
            _facade().log.warning(f'No column "{column}" available in store type "{typ}" for get_column_values.')
            return None
        return store[column]

    def get_index(self) -> Hashable | None:
        """
        Get the index that is the focus for the DataFrame.

        :return: The index that is the focus for the DataFrame.
        """
        if hasattr(self, '_index'):
            return self._index
        else:
            return None

    def set_index(self, index: Hashable | None) -> None:
        """
        Set the index to be the focus for the DataFrame.

        :param index: The index to set.
        :raise KeyError: If the index is not in the DataFrame.
        """
        if index is None:
            _facade().log.debug('Setting index to None.')
            self._index = None
            self._invalidate_mapping_cache()
        elif index in self.index:
            _facade().log.debug(f'Setting index to "{index}".')
            self._index = index
            self._invalidate_mapping_cache()
        else:
            errmsg = f'Index "{index}" not found in data'
            _facade().log.error(errmsg)
            raise KeyError(errmsg)

    def get_compute_index(self, index: pd.Index) -> object:
        """
        Validate the currently focused index for compute operations.
        
        Takes the full pandas Index object and returns the currently focused index
        if it's valid for compute operations, or None otherwise. This acts as a
        validation gate before calling compute.run_onchange().
        
        This method is used by referia's compute_onchange() to determine if compute
        operations (like timestamp updates) should run when a field value changes.
        
        :param index: The pandas Index object containing all dataframe indices
        :type index: pd.Index
        :return: The currently focused index if valid for compute, None otherwise
        :rtype: object or None
        """
        # Get the currently focused index
        current_index = self.get_index()
        # If no focused index, nothing to compute
        if current_index is None:
            _facade().log.debug('No focused index, returning None for compute.')
            return None
        # If focused index isn't in the provided Index, invalid
        if current_index not in index:
            _facade().log.debug(f'Focused index "{current_index}" not in provided Index, returning None for compute.')
            return None
        # If no compute operations defined, no need to run
        if not hasattr(self, 'compute') or self.compute is None:
            _facade().log.debug('No compute attribute, returning None for compute.')
            return None
        if not hasattr(self.compute, '_computes'):
            _facade().log.debug('No _computes attribute, returning None for compute.')
            return None
        # Check if _computes is a dict with any non-empty lists
        if isinstance(self.compute._computes, dict):
            has_computes = any(isinstance(v, list) and len(v) > 0 for v in self.compute._computes.values())
            if not has_computes:
                _facade().log.debug('No compute operations defined (all lists empty), returning None for compute.')
                return None
        elif not self.compute._computes:
            _facade().log.debug('No compute operations defined, returning None for compute.')
            return None
        # Return the focused index as valid for compute
        _facade().log.debug(f'Returning focused index "{current_index}" as valid for compute.')
        return current_index

    def get_column(self):
        """
        Get the column that is the focus for the DataFrame.

        :return: The column that is the focus for the DataFrame.
        """
        return self._column

    def set_column(self, column):
        """
        Set the column to be the focus for the DataFrame.

        :param column: The column to set.
        :raise KeyError: If the column is not in the DataFrame.
        """
        if column == '_':
            self._column = '_'
            _facade().log.warning('Set column to "_".')
            return
        if column is None:
            if len(self.columns) == 0:
                self._column = None
                _facade().log.warning(f'Set column to "{self._column}".')
                return
            errmsg = 'Was asked to set column to None.'
            _facade().log.warning(errmsg)
            raise KeyError(errmsg)
            # Note column is not being set here.
            return
        self._require_column(column)
        self._column = column

    def _column_values(self, column):
        """
        Return all values in ``column``, and leave the column in focus as it was.

        This calls ``get_column_values``, so a subclass's own version is used. No record
        is involved, so ``set_index`` is not called.

        :raises KeyError: If the column is not found.
        """
        self._require_column(column)
        focus = self._column
        self._column = column
        try:
            return self.get_column_values()
        finally:
            self._column = focus

    def _require_column(self, column):
        """
        Check that a column can be read or written, without moving the focus.

        :raises KeyError: If it is neither a column nor the name of the index.
        """
        if self.get_column_type(column) is None and column != self.index.name:
            # In the vrs 0.1.0 this used to warn and run self.add_column(column)
            errmsg = f'Attempting to add column "{column}" as a set request has been given to non existent column.'
            _facade().log.warning(errmsg)
            raise KeyError(errmsg)

    def set_value_column(self, value, column):
        """
        Set a value to a column in the write data frame

        :param value: The value to be set.
        :type value: object
        :param column: The column to set the value in.
        :type column: str
        :return: None
        """
        orig_col = self.get_column()
        self.set_column(column)
        self.set_value(value)
        if orig_col is not None:
            self.set_column(orig_col)

    def get_value_column(self, column):
        """
        Get a value from a column in the data frame(s)

        :param column: The column to get the value from.
        :type column: str
        :return: The value from the column.
        :rtype: object
        """
        orig_col = self.get_column()
        self.set_column(column)
        value = self.get_value()
        if orig_col is not None:
            self.set_column(orig_col)
        return value

    def ismutable(self, column):
        """
        Is a given column mutable?

        :param column: The column to check.
        :return: True if the column is mutable, False otherwise.
        """
        if not self.has_column(column):
            if self.autocache:
                return True
            else:
                return False
        if self._col_source(column) in self.types['input']:
            return False
        else:
            return True

    @property
    def autocache(self):
        """
        Whether the data structure will automatically cache values.

        :return True if the data structure will automatically cache values, False otherwise.
        """
        if self._autocache:
            return True
        else:
            return False

    @autocache.setter
    def autocache(self, value):
        """
        Set whether the data structure will automatically cache values.

        :param value: The value to set.
        :raise ValueError: If the value is not boolean.
        """
        if not isinstance(value, bool):
            raise ValueError(f'autocache value must be boolean, set as "{value}"')
        self._autocache = value

    @property
    def interface(self):
        """
        Return the interface object.
        :return: The interface object.
        """
        return self._interface

    @interface.setter
    def interface(self, value):
        """
        Set the interface object.
        :param value: The interface object.
        :return: None
        """
        if not isinstance(value, (Interface, dict)):
            raise TypeError(f'Interface must be of type Interface or dict. Type provided is "{type(value)}"..')
        else:
            self._interface = value
            bind = getattr(self, "_bind_declared_dtypes", None)
            if bind is not None:
                bind(value)

    @property
    def mutable(self):
        """
        Is the data structure mutable.

        :return True if the data structure is mutable, False otherwise.
        """
        if self.autocache:
            return True
        for typ in self._d:
            if typ not in self.types['input']:
                return True
        return False

    def _is_singleton_store(self, typ) -> bool:
        """
        Return True if ``typ`` holds one value per column for the whole frame (CIP-0048).

        The answer comes from the name and the recorded kind, so a store cannot change kind
        when its value is replaced. A ``Series`` assigned straight to ``_d``, without
        ``_set_store``, has no recorded kind, and is taken to be a singleton.
        """
        if typ in self.types['parameters'] or typ in self._singletons:
            return True
        return isinstance(self._d.get(typ), pd.Series)

    def _set_store(self, typ: str, data: pd.DataFrame | pd.Series) -> None:
        """
        Replace a store with one of the same kind. A singleton keeps its row key.

        :raises TypeError: If a singleton store is given a table, or the reverse.
        """
        if not self._is_singleton_store(typ):
            if isinstance(data, pd.Series):
                raise TypeError(f'Store "{typ}" is a table, so it cannot be replaced with a Series.')
            self._d[typ] = data
            return
        if not isinstance(data, pd.Series):
            raise TypeError(f'Store "{typ}" is a singleton, so it cannot be replaced with a "{type(data).__name__}".')
        key = self._singletons.get(typ)
        if key is None:
            key = data.name
        elif data.name != key:
            data = data.copy()
            data.name = key
        self._singletons[typ] = key
        self._d[typ] = data

    def _add_singleton(self, typ: str, key: Hashable | None, data: pd.Series) -> None:
        """Record a store as a singleton with the row key ``key``, and set its values."""
        self._singletons[typ] = key
        self._set_store(typ, data)

    def _table(self, typ: str) -> pd.DataFrame:
        """
        Return a store that is a table.

        :raises KeyError: If there is no such store.
        :raises TypeError: If it is a singleton.
        """
        store = self._d[typ]
        if isinstance(store, pd.Series) or self._is_singleton_store(typ):
            raise TypeError(f'Store "{typ}" is a singleton, not a table.')
        return store

    def _singleton(self, typ: str) -> pd.Series:
        """
        Return a store that is a singleton.

        :raises KeyError: If there is no such store.
        :raises TypeError: If it is a table, or a table was assigned over a singleton.
        """
        store = self._d[typ]
        if not isinstance(store, pd.Series):
            expected = 'should be a singleton, but holds' if self._is_singleton_store(typ) else 'is'
            raise TypeError(f'Store "{typ}" {expected} a table.')
        return store

    def _store_columns(self, typ: str) -> pd.Index:
        """Return the columns of a store of either kind."""
        return self._singleton(typ).index if self._is_singleton_store(typ) else self._table(typ).columns

    def _put_column(self, typ: str, column, value) -> None:
        """
        Set or add a column in a store.

        For a singleton store, a ``Series`` has a value for each row, and they must all be
        the same. Anything else, such as a list, is stored as one value.

        :raises ValueError: If a ``Series`` for a singleton store has rows that differ, or
            has no value for some row.
        """
        if not self._is_singleton_store(typ):
            self._table(typ)[column] = value
            return
        store = self._singleton(typ)
        if isinstance(value, pd.Series):
            rows = self.index.unique()
            if len(rows) == 0:
                value = store.get(column)
            elif not rows.isin(value.index).all():
                errmsg = f'Column "{column}" in "{typ}" holds one value for the whole frame, but the Series given does not have a value for every row.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
            else:
                value = _shared_value(typ, column, value.loc[rows])
        self._set_store(typ, _object_series({**store.to_dict(), column: value}, name=store.name))
        if typ in self._dropped:
            self._dropped[typ].discard(column)

    def _new_frame(self, data: pd.DataFrame, *, colspecs=None, joined_with=None, **focus):
        """
        Make a frame from data derived from this one, keeping each store's kind and row key.

        :param data: The rows of the new frame.
        :param colspecs: The columns of each store, if they are not those of this frame.
        :param joined_with: The frame, if any, whose columns were joined to this one's.
        :param focus: The index, column and selector of the new frame.
        :raises ValueError: If the rows of a singleton column differ.
        """
        colspecs = self._colspecs if colspecs is None else colspecs
        new = self.__class__(data, colspecs={typ: list(cols) for typ, cols in colspecs.items()}, **focus)
        sources = [self] + ([joined_with] if isinstance(joined_with, DataObject) else [])
        for typ in list(new._d):
            owners = [frame for frame in sources if typ in frame._d]
            if not owners or not all(frame._is_singleton_store(typ) for frame in owners):
                continue
            previous = owners[0]._singleton(typ)
            values = _shared_values(typ, data, new._colspecs[typ], previous, joined=joined_with is not None)
            new._add_singleton(typ, previous.name, values)
        return new

    def _col_source(self, column):
        """
        Return the source of a column.

        :param column: The column to check.
        """
        for typ in self._d:
            if column in self._store_columns(typ):
                return typ
        if self.autocache:
            return 'cache'
        else:
            return None

    def isparameter(self, column):
        """
        Test if the column is a given column a parameter (i.e. applicable for all rows)?

        :param column: The column to check.
        :return: True if the column is a parameter, False otherwise.
        """
        if self._col_source(column) in self.types['parameters']:
            return True
        else:
            return False

    def isseries(self, column):
        """
        Test if a given column is a series column (i.e. one where the index can be repeated and have multiple rows associated with it).

        :param column: The column to check.
        :return: True if the column is a series column, False otherwise.
        """
        if self._col_source(column) in self.types['series']:
            return True
        else:
            return False

    def get_selector(self):
        """
        Get the selector that is the focus for the DataFrame.

        The selector is the column used to disambiguate a series in
        the focus.

        :return: The selector that is the focus for the DataFrame.
        """
        return self._selector

    def set_selector(self, column):
        """
        Set the selector that is the focus for the DataFrame.

        The selector

        :param column: The column to set the selector to.
        :raise KeyError: If the column is not in the DataFrame.
        """
        if column is None:
            _facade().log.warning('No column selected for selector, setting to "None".')
            self._selector = None
            self._invalidate_mapping_cache()
        elif self.has_column(column):
            if self.isseries(column):
                self._selector = column
                self._invalidate_mapping_cache()
                _facade().log.debug(f'Column "{column}" of CustomDataFrame selected for selection.')
                if self.get_subindex() not in self[column]:
                    _facade().log.warning(f'Subindex "{self.get_subindex()}" not found in column "{column}", resetting to None.')
                    self.set_subindex(None)
            else:
                errmsg = f'Column "{column}" is not a series column.'
                _facade().log.error(errmsg)
                raise KeyError(errmsg)
        else:
            raise KeyError('Invalid selector set.')

    def get_subindex(self) -> Hashable | None:
        """
        Get the subindex that is the focus for the DataFrame.
        The subindex is the index used to disambiguate a series in
        the focus.

        :return: The subindex that is the focus for the DataFrame.
        """
        if self._subindex is None:
            _facade().log.debug('Subindex is None. Attempt to extract subindex from last row.')
            if self.get_subindices()[-1] is not None:
                self._subindex = self.get_subindices()[-1]
                _facade().log.debug(f'Subindex set to "{self._subindex}".')
        return self._subindex

    def set_subindex(self, index: Hashable | None):
        """
        Set the subindex that is the focus for the DataFrame.

        If the subindex is set to None, the last row of the subseries
        is returned. The last row is assumed to be the most recent.

        :param index: The index to set the subindex to.
        :raise KeyError: If the index is not in the DataFrame.

        """
        if index is None:
            self._subindex = None  # Will select the last row.
            self._invalidate_mapping_cache()
        elif index in self.get_subindices():
            self._subindex = index
            self._invalidate_mapping_cache()
        else:
            raise KeyError('Invalid subindex set.')

    def get_selectors(self):
        """
        Return valid selectors, these are columns that are present in the type "series"
        :return: The valid selectors.
        """
        # iterate through the colspecs finding columns of type series
        selectors = [col for typ in self.types['series'] for col in self.colspecs.get(typ, [])]
        if self._selector is not None and self._selector in selectors:
            # Return selectors with selector at front (to ensure it is default) for widgets)
            selectors.insert(0, selectors.pop(selectors.index(self._selector)))
        return selectors

    def get_value(self):
        """
        Get the value that is in the cell defined as focus for the DataFrame.

        :return: The value that is the focus for the DataFrame.
        """
        col = self.get_column()
        index = self.get_index()
        subindex = None
        # Ask for the subindex only when there is more than one entry to choose from,
        # because get_subindex can set the focus.
        if col != self.index.name and self.isseries(col) and self._selector is not None and isinstance(self.at[index, col], pd.Series):
            subindex = self.get_subindex()
        return self._read_cell(index, col, self._selector, subindex)

    def _read_cell(self, index, column, selector=None, subindex=None):
        """
        Read one cell without using the focus.

        ``get_value`` and ``get_cell`` both read through this method, so a subclass that
        overrides it changes both (CIP-0040).

        :param index: The index of the cell.
        :param column: The column of the cell.
        :param selector: The column that tells the entries of a series apart.
        :param subindex: The entry to read. If None, the last entry is read.
        :return: The value of the cell.
        """
        if column == self.index.name:
            return index
        _facade().log.debug('Getting value for index "%s" and column "%s"', index, column)
        val = self.at[index, column]
        _facade().log.debug('Got value for column "%s" type=%s', column, type(val).__name__)
        val = view_missing(val, _declared_logical(self, column))
        if val is None:
            return None
        if not isinstance(val, pd.Series):
            return val
        if self.isseries(column):
            # If it is a series column, return the element of val where the selector column equals the subindex.
            if selector is None:
                errmsg = 'Selector not set.'
                _facade().log.error(errmsg)
                raise KeyError(errmsg)
            if subindex is None:
                _facade().log.debug('Subindex not set, will default to last row.')
                selection = val
            else:
                selection = val[self.at[index, selector] == subindex]
            if len(selection) > 1:
                _facade().log.warning(f'Multiple values found for selector "{selector}" and subindex "{subindex}". returning the last.')
            return view_missing(selection.iloc[-1], _declared_logical(self, column))
        else:
            errmsg = f'Column "{column}" is not a series column and yet the return value from it was a series..'
            _facade().log.error(errmsg)
            raise KeyError(errmsg)

    def get_cell(self, index, column, *, selector=None, subindex=None):
        """
        Get the value of one cell, without reading or moving the focus (CIP-0040).

        Hooks that a subclass runs in ``set_index`` are not run.

        :param index: The index of the cell. Ignored for a parameter, which belongs to
            no record.
        :param column: The column of the cell. The name of the index gives the index.
        :param selector: For a series column, the column that tells its entries apart.
        :param subindex: For a series column, the entry to read.
        :return: The value of the cell.
        :raises KeyError: If the index, column, selector or subindex is not found.
        :raises ValueError: If a series column is given without a selector and subindex.
        """
        self._check_cell(index, column, selector, subindex, writing=False)
        return self._read_cell(index, column, selector, subindex)

    def _check_cell(self, index, column, selector, subindex, writing):
        """
        Check that an explicitly named cell exists, and that it is named in full.

        :raises KeyError: If the index, column, selector or subindex is not found.
        :raises ValueError: If a series column is given without a selector and subindex.
        """
        typ = self.get_column_type(column)
        error = None
        if typ is None and (writing or column != self.index.name):
            error = KeyError(f'Column "{column}" not found in data')
        elif typ is not None and self._is_singleton_store(typ):
            return
        elif index not in self.index:
            error = KeyError(f'Index "{index}" not found in data')
        elif typ in self.types['series']:
            store = self._table(typ)
            if selector is None or subindex is None:
                error = ValueError(f'"{column}" is a series column, so a selector and subindex are needed.')
            elif selector not in store.columns:
                error = KeyError(f'Selector "{selector}" not found in the same store as "{column}"')
            elif not (store.loc[store.index == index, selector] == subindex).any():
                error = KeyError(f'Subindex "{subindex}" not found in column "{selector}" for index "{index}"')
        if error is not None:
            _facade().log.error(str(error))
            raise error

    def set_value(self, value):
        """
        Set the value that is in the cell defined as focus for the DataFrame.

        :param value: The value to set.
        """
        self._write_cell(self.get_index(), self.get_column(), value, self._selector, self._subindex)

    def set_cell(self, index, column, value, *, selector=None, subindex=None):
        """
        Set the value of one cell, without reading or moving the focus (CIP-0040).

        The cell must exist. Use ``add_row`` to add a record, or an entry to a series.
        Hooks that a subclass runs in ``set_index`` are not run.

        :param index: The index of the cell. Ignored for a parameter, which belongs to
            no record.
        :param column: The column of the cell.
        :param value: The value to set.
        :param selector: For a series column, the column that tells its entries apart.
        :param subindex: For a series column, the entry to write.
        :raises KeyError: If the index, column, selector or subindex is not found, or if
            the column cannot be modified.
        :raises ValueError: If a series column is given without a selector and subindex.
        """
        self._check_cell(index, column, selector, subindex, writing=True)
        self._write_cell(index, column, value, selector, subindex)

    def _put_cell(self, index, column, value, selector=None, subindex=None):
        """
        Write one cell as ``set_value_column`` does, without using the focus.

        Unlike ``set_cell``, this adds a series entry that is not there yet, as
        ``set_value`` does. A compute writes through this method (CIP-0040).

        :raises KeyError: If the index or column is not found, or if the column cannot
            be modified.
        """
        self._require_column(column)
        if index is not None and not self.isparameter(column) and index not in self.index:
            errmsg = f'Index "{index}" not found in data'
            _facade().log.error(errmsg)
            raise KeyError(errmsg)
        self._write_cell(index, column, value, selector, subindex)

    def _write_cell(self, index, column, value, selector=None, subindex=None):
        """
        Write one cell without using the focus.

        ``set_value`` and ``set_cell`` both write through this method, so a subclass that
        overrides it changes both. ``set_value`` must not call ``set_cell``, because
        referia's ``set_cell`` calls ``set_value`` (CIP-0040).

        :param index: The index of the cell.
        :param column: The column of the cell.
        :param value: The value to set.
        :param selector: The column that tells the entries of a series apart.
        :param subindex: The entry to write. If None, the last entry is written.
        """
        value, allow_upcast = _coerce_declared_write(self, column, value, row_label=index)
        if not self.isseries(column):
            typ = self._col_source(column)
            if typ is not None and typ in self._d and self._is_singleton_store(typ):
                if not self.ismutable(column):
                    raise KeyError(f'Column "{column}" is immutable and cannot be modified.')
                updated = self._singleton(typ).copy()
                if allow_upcast:
                    updated = updated.astype(object)
                updated.at[column] = value
                self._set_store(typ, updated)
                if column not in self._column_name_map and is_valid_var(column):
                    self.update_name_column_map(name=column, column=column)
            else:
                self.at[index, column] = value
                if column not in self._column_name_map and is_valid_var(column):
                    self.update_name_column_map(name=column, column=column)
                # Keep the sub-DataFrame in sync with the main DataFrame.
                # `self.at` writes to pandas' internal blocks but not to
                # `self._d[typ]` (a separate object created by _distribute_data).
                # Without this, save_flows reads stale values from self._d.
                if typ is not None and typ in self._d:
                    set_value_with_coercion(self._table(typ), index, column, value, allow_upcast=allow_upcast)
        else:
            if selector is None:
                raise ValueError('A set_value() attempted when selector not set for a series column.')
            typ = self.get_column_type(column)
            series_df = self._table(typ)
            mask = np.asarray(series_df.index == index)
            if subindex is not None:
                # Find the row(s) that match both the index and subindex
                mask = mask & (series_df[selector] == subindex)
            if mask.sum() == 0:
                # If no matching row, create a new one
                _facade().log.debug(f'No matching rows found for index "{index}" and subindex "{subindex}" in selector column "{selector}". Creating a new row.')
                new_row = pd.DataFrame({selector: [subindex], column: [value]}, index=[index])
                series_df = pd.concat([series_df, new_row])
            elif mask.sum() == 1:
                # If one matching row, update it
                _facade().log.debug(f'One matching row found for index "{index}" and subindex "{subindex}" in selector column "{selector}". Updating it.')
                if allow_upcast:
                    upcast_string_column(series_df, column)
                series_df.loc[mask, column] = value
            else:
                # If multiple matching rows, update the last row and warn.
                # Use positional indices: a boolean mask keeps the series
                # index, which is not aligned with a RangeIndex under pandas 3.
                positions = np.flatnonzero(np.asarray(mask))
                index_last_val = int(positions[-1])
                _facade().log.debug(f'Last position is "{index_last_val}".')
                if allow_upcast:
                    upcast_string_column(series_df, column)
                series_df.iloc[index_last_val, series_df.columns.get_loc(column)] = value
                _facade().log.warning(f'Multiple rows found for index "{index}" and subindex "{subindex}" in selector column "{selector}". Updating only the last occurrence.')
            # Update the data object with the modified data
            self._set_store(typ, series_df)
        self._invalidate_mapping_cache()
        _facade().log.debug('Set value type=%s for index "%s", column "%s", selector "%s", subindex "%s"', type(value).__name__, index, column, selector, subindex)

    def add_row(self, index, typ=None, values=None):
        """
        Add a new row to the CustomDataFrame for the current column in focus.

        :param index: The index of the new row to be added.
        :param typ: The type of row being added.
        :param values: A dictionary of column:value pairs for the new row. If None, adds NaN values.
        :raises ValueError: If the index already exists or if it's not possible to add the row.
        """
        if typ is None:
            current_column = self.get_column()
            typ = self.get_column_type(current_column)
            if typ is None:
                errmsg = f'Current column "{current_column}" not found in any dataframe.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
        if typ in self.types['input']:
            errmsg = f'Cannot add row to input type "{typ}".'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        # Don't allow adding a row if the type is a singleton/parameters store
        if self._is_singleton_store(typ):
            if typ in self.types['parameters']:
                errmsg = 'Cannot add row to parameters type. Use set_value() to modify parameters.'
            else:
                errmsg = 'Cannot add row to singleton store type. Use set_value() to modify.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        df = self._table(typ)
        # Don't allow adding a row if the index already exists and the type is not a series
        if index in df.index and typ not in self.types['series']:
            errmsg = f'Index "{index}" already exists in "{typ}".'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        if typ in self.types['series']:
            # For series, we allow multiple rows with the same index
            new_row = pd.DataFrame(index=[index])
            for col in df.columns:
                new_row[col] = values.get(col) if values else None
        else:
            # For non-series types
            new_row = pd.DataFrame(index=[index], columns=df.columns)
            if values:
                for col, val in values.items():
                    if col in new_row.columns:
                        new_row.at[index, col] = val
        self._set_store(typ, pd.concat([df, new_row]))
        _facade().log.debug(f'Added new row with index "{index}" to "{typ}" dataframe.')

    def head(self, n=5):
        """
        Return the first `n` rows of the DataFrame.

        :param n: Number of rows to select.
        :return: The first `n` rows of the DataFrame.
        """
        return self.to_pandas().head(n)

    def tail(self, n=5):
        """
        Return the last `n` rows of the DataFrame.

        :param n: Number of rows to select.
        :return: The last `n` rows of the DataFrame.
        """
        return self.to_pandas().tail(n)

    def add_column(self, column_name, data):
        """
        Add a new column to the DataFrame.

        :param column_name: The name of the new column.
        :param data: The data for the new column.
        :raise NotImplementedError: Indicates the method needs to be implemented in a subclass.
        """
        raise NotImplementedError('This is a base class')

    def drop_column(self, column_name):
        """
        Drop a column from the DataFrame.

        :param column_name: The name of the column to drop.
        :raise NotImplementedError: Indicates the method needs to be implemented in a subclass.
        """
        raise NotImplementedError('This is a base class')

    def filter_rows(self, condition):
        """
        Filter rows based on a specified condition.

        :param condition: The condition to filter rows.
        :raise NotImplementedError: Indicates the method needs to be implemented in a subclass.
        """
        raise NotImplementedError('This is a base class')

    def get_shape(self):
        """
        Get the shape of the DataFrame.

        :return: A tuple representing the shape of the DataFrame.
        """
        return self.to_pandas().shape

    def describe(self):
        """
        Generate descriptive statistics.

        :return: Descriptive statistics for the DataFrame.
        """
        return self.to_pandas().describe()

    def to_pandas(self, columns=None):
        """
        Convert the custom DataFrame to a Pandas DataFrame.

        :param columns: The columns to include, or None for all of them.
        :raise NotImplementedError: Indicates the method needs to be implemented in a subclass.
        """
        raise NotImplementedError('This is a base class')

    def to_clipboard(self, *args, **kwargs):
        """
        Copy the DataFrame to the system clipboard.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_clipboard.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_clipboard.
        :return: Output of Pandas DataFrame to_clipboard method.
        """
        return self.to_pandas().to_clipboard(*args, **kwargs)

    def to_feather(self, *args, **kwargs):
        """
        Write the DataFrame to a Feather file.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_feather.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_feather.
        :return: Output of Pandas DataFrame to_feather method.
        """
        return self.to_pandas().to_feather(*args, **kwargs)

    def to_json(self, *args, **kwargs):
        """
        Convert the DataFrame to a JSON string.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_json.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_json.
        :return: Output of Pandas DataFrame to_json method.
        """
        return self.to_pandas().to_json(*args, **kwargs)

    def to_orc(self, *args, **kwargs):
        """
        Write the DataFrame to an ORC file.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_orc.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_orc.
        :return: Output of Pandas DataFrame to_orc method.
        """
        return self.to_pandas().to_orc(*args, **kwargs)

    def to_records(self, *args, **kwargs):
        """
        Convert the DataFrame to a NumPy record array.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_records.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_records.
        :return: Output of Pandas DataFrame to_records method.
        """
        return self.to_pandas().to_records(*args, **kwargs)

    def to_timestamp(self, *args, **kwargs):
        """
        Cast to DatetimeIndex of timestamps.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_timestamp.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_timestamp.
        :return: Output of Pandas DataFrame to_timestamp method.
        """
        return self.to_pandas().to_timestamp(*args, **kwargs)

    def to_csv(self, *args, **kwargs):
        """
        Write the DataFrame to a comma-separated values (csv) file.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_csv.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_csv.
        :return: Output of Pandas DataFrame to_csv method.
        """
        return self.to_pandas().to_csv(*args, **kwargs)

    def to_gbq(self, *args, **kwargs):
        """
        Write the DataFrame to a Google BigQuery table.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_gbq.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_gbq.
        :return: Output of Pandas DataFrame to_gbq method.
        """
        return self.to_pandas().to_gbq(*args, **kwargs)

    def to_latex(self, *args, **kwargs):
        """
        Render the DataFrame as a LaTeX tabular environment table.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_latex.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_latex.
        :return: Output of Pandas DataFrame to_latex method.
        """
        return self.to_pandas().to_latex(*args, **kwargs)

    def to_parquet(self, *args, **kwargs):
        """
        Write the DataFrame to a Parquet file.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_parquet.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_parquet.
        :return: Output of Pandas DataFrame to_parquet method.
        """
        return self.to_pandas().to_parquet(*args, **kwargs)

    def to_sql(self, *args, **kwargs):
        """
        Write records stored in the DataFrame to a SQL database.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_sql.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_sql.
        :return: Output of Pandas DataFrame to_sql method.
        """
        return self.to_pandas().to_sql(*args, **kwargs)

    def to_xarray(self, *args, **kwargs):
        """
        Convert the DataFrame to an xarray Dataset.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_xarray.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_xarray.
        :return: Output of Pandas DataFrame to_xarray method.
        """
        return self.to_pandas().to_xarray(*args, **kwargs)

    def to_dict(self, *args, **kwargs):
        """
        Convert the DataFrame to a dictionary.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_dict.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_dict.
        :return: Output of Pandas DataFrame to_dict method.
        """
        return self.to_pandas().to_dict(*args, **kwargs)

    def to_hdf(self, *args, **kwargs):
        """
        Write the DataFrame to a Hierarchical Data Format (HDF) file.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_hdf.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_hdf.
        :return: Output of Pandas DataFrame to_hdf method.
        """
        return self.to_pandas().to_hdf(*args, **kwargs)

    def to_markdown(self, *args, **kwargs):
        """
        Convert the DataFrame to a Markdown string.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_markdown.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_markdown.
        :return: Output of Pandas DataFrame to_markdown method.
        """
        return self.to_pandas().to_markdown(*args, **kwargs)

    def to_period(self, *args, **kwargs):
        """
        Convert DataFrame from DatetimeIndex to PeriodIndex.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_period.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_period.
        :return: Output of Pandas DataFrame to_period method.
        """
        return self.to_pandas().to_period(*args, **kwargs)

    def to_stata(self, *args, **kwargs):
        """
        Export the DataFrame to Stata data format.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_stata.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_stata.
        :return: Output of Pandas DataFrame to_stata method.
        """
        return self.to_pandas().to_stata(*args, **kwargs)

    def to_xml(self, *args, **kwargs):
        """
        Convert the DataFrame to an XML string.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_xml.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_xml.
        :return: Output of Pandas DataFrame to_xml method.
        """
        return self.to_pandas().to_xml(*args, **kwargs)

    def to_excel(self, *args, **kwargs):
        """
        Write the DataFrame to an Excel file.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_excel.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_excel.
        :return: Output of Pandas DataFrame to_excel method.
        """
        return self.to_pandas().to_excel(*args, **kwargs)

    def to_html(self, *args, **kwargs):
        """
        Render the DataFrame as an HTML table.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_html.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_html.
        :return: Output of Pandas DataFrame to_html method.
        """
        return self.to_pandas().to_html(*args, **kwargs)

    def to_numpy(self, *args, **kwargs):
        """
        Convert the DataFrame to a NumPy array.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_numpy.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_numpy.
        :return: Output of Pandas DataFrame to_numpy method.
        """
        return self.to_pandas().to_numpy(*args, **kwargs)

    def to_string(self, *args, **kwargs):
        """
        Render the DataFrame to a console-friendly tabular output.

        :param args: Positional arguments to be passed to pandas.DataFrame.to_string.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.to_string.
        :return: Output of Pandas DataFrame to_string method.
        """
        return self.to_pandas().to_string(*args, **kwargs)

    @classmethod
    def valid_data_types(cls):
        """Interface keys that name data slots (input/output/cache/parameters).

        Implemented as a classmethod (not ``@classmethod`` + ``@property``):
        the stacked decorators return a bound method under Python 3.13+, so
        ``key in cls.valid_data_types`` raises TypeError.
        """
        return frozenset(item for key in cls.types for item in cls.types[key])

    @classmethod
    def from_pandas(cls, df: pd.DataFrame, colspecs: dict | str | None = None) -> 'DataObject':
        """
        Create a CustomDataFrame from a pandas DataFrame.

        :param df: DataFrame to create from.
        :param colspecs: The column specifications, or None for the constructor's default.
        :return: A CustomDataFrame object.
        """
        return cls(df, colspecs)

    @classmethod
    def from_csv(cls, *args, **kwargs):
        """
        Read a comma-separated values (csv) file into a CustomDataFrame.

        :param args: Positional arguments to be passed to pandas.read_csv.
        :param kwargs: Keyword arguments to be passed to pandas.read_csv.
        :return: A CustomDataFrame object.
        """
        return cls(data=pd.read_csv(*args, **kwargs))

    @classmethod
    def from_dict(cls, data, *args, **kwargs):
        """
        Construct a CustomDataFrame from a dict of array-like or dicts.

        :param data: Dictionary of data.
        :param args: Positional arguments to be passed to pandas.DataFrame.from_dict.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.from_dict.
        :return: A CustomDataFrame object.
        """
        return cls.from_pandas(df=pd.DataFrame.from_dict(data, *args, **kwargs))

    @staticmethod
    def _resolve_index_column_name(df, details=None, default='index'):
        """Return the column name to use when materialising the index for write.

        ``save_flows`` / ``to_flow`` concat a Series of index values onto the
        frame before ``write_csv(..., index=False)``. If that Series has
        ``name=None`` (because ``df.index.name`` is unset), pandas labels the
        column ``0``. Reload then fails when the config expects e.g.
        ``index: Name``. Prefer ``df.index.name``, then ``details['index']``
        (str or ``{'name': ...}``), then ``default``.
        """
        name = getattr(df.index, 'name', None)
        if name is not None:
            return name
        if details is not None and hasattr(details, 'get'):
            idx = details.get('index')
            if isinstance(idx, dict):
                name = access.io.row_number_index_name(details) or idx.get('name')
            elif isinstance(idx, str):
                name = idx
        return name if name is not None else default

    def _dataframe_for_output_write(self, df, details=None):
        """Build a write frame with a named index column (never pandas ``0``)."""
        index_name = self._resolve_index_column_name(df, details)
        out = df.copy()
        if out.index.name is None:
            out.index.name = index_name
        if index_name in out.columns:
            out = out.drop(columns=[index_name])
        idx_series = pd.Series(list(out.index), index=out.index, dtype=object if out.empty else None)
        out.insert(0, index_name, idx_series)
        return out

    def to_flow(self, interface):
        """
        Writes the output data to the flows specified in the interface.

        :param interface: Interface object.
        """
        if not isinstance(interface, (dict, Interface)):
            raise ValueError('Interface must be a dictionary or of type Interface.')
        data_written = False
        for typ, details in interface.items():
            if typ in self.types['output']:
                if self._d.get(typ) is not None:
                    try:
                        write_details = dict(details) if isinstance(details, dict) else details
                        write_details = self._attach_declared_dtypes(write_details)
                        if self._is_singleton_store(typ):
                            write_df = self._parameter_series_for_write(self._singleton(typ), write_details, self._dropped.get(typ, ()))
                        else:
                            write_df = self._write_frame_for_store(typ, self._table(typ), write_details)
                        access.io.write_data(write_df, write_details)
                        from ..flow.registry import publish_written_item

                        publish_written_item(write_details, interface=interface)
                        data_written = True
                        _facade().log.info(f"Data for type '{typ}' written successfully.")
                    except Exception as e:
                        _facade().log.error(f"Error writing data for type '{typ}': {e}")
                else:
                    _facade().log.warning(f"No data found for type '{typ}' to write.")
        if self._write_pack_store():
            data_written = True
        if not data_written:
            _facade().log.warning(f'''No data written, implying no data of type "output" found, data in CustomDataFrame are "{', '.join(self._d)}".''')

    @classmethod
    def compute_from_flow(cls, interface, compute=None, compute_cls=None, compute_profile=None, *, candidate_paths=None, project_root=None, run_date=None) -> Compute:
        """
        Resolve a Compute engine from an instance, config, or interface.

        CIP-0007 / CIP-0021 / CIP-0025: callers may pass an existing engine or
        ``compute_cls``. Otherwise ``resolve_compute_cls`` returns the
        lynguine engine and ``compute_profile`` / ``interface["compute_profile"]``
        is applied in ``Compute.__init__`` (registry composition for
        ``restricted`` / ``unrestricted``, plus operator ``candidate_paths`` for
        ``development``).

        :param interface: Interface object used when constructing from config.
        :type interface: lynguine.config.interface.Interface or dict.
        :param compute: Existing Compute, or a dict/Interface compute config.
        :param compute_cls: Optional Compute subclass for construction.
        :param compute_profile: Optional profile override (``access``,
            ``restricted``, ``unrestricted``, ``development``).
        :param candidate_paths: Operator-supplied candidate paths (development only).
        :param project_root: Project root confining ``candidate_paths``.
        :param run_date: The date of the run (CIP-0044). An existing engine must
            already have the same one.
        :return: A compute object.
        """
        from ..util.dates import run_scope
        from .select import resolve_compute_cls
        extra_kwargs: dict[str, Any] = {}
        if candidate_paths is not None:
            extra_kwargs['candidate_paths'] = candidate_paths
        if project_root is not None:
            extra_kwargs['project_root'] = project_root
        if compute is not None:
            if isinstance(compute, Compute):
                if run_date is not None and compute._run_date != run_date:
                    raise ValueError('The engine passed as compute has a different run_date, or none. Give the date to the engine when you build it.')
                return compute
            if isinstance(compute, (dict, Interface)):
                resolved = resolve_compute_cls(compute, compute_cls=compute_cls, compute_profile=compute_profile)
                with run_scope(run_date):
                    return resolved.from_flow(compute, compute_profile=compute_profile, **extra_kwargs)
            raise ValueError('compute must be a Compute instance, dict, or Interface.')
        if not isinstance(interface, (dict, Interface)):
            raise ValueError('Interface must be a dictionary or of type Interface.')
        resolved = resolve_compute_cls(interface, compute_cls=compute_cls, compute_profile=compute_profile)
        # A subclass need not accept run_date: it gets the date from the scope.
        with run_scope(run_date):
            return resolved.from_flow(interface, compute_profile=compute_profile, **extra_kwargs)

    @classmethod
    def from_flow(cls, interface, compute=None, compute_cls=None, compute_profile=None, *, candidate_paths=None, project_root=None, run_date=None):
        """
        Construct a CustomDataFrame from a interface object.

        :param interface: Interface object.
        :type interface: lynguine.config.interface.Interface or dict.
        :param compute: Optional Compute instance or compute config (CIP-0007 DI).
        :param compute_cls: Optional Compute subclass when building from interface.
        :param compute_profile: Optional profile override (CIP-0007 Phase 3).
        :param candidate_paths: Operator-supplied candidate paths (CIP-0025).
        :param project_root: Project root confining ``candidate_paths``.
        :param run_date: The date of the run (CIP-0044), which the flow reads as the
            constant ``run_date``. The flow can set its own instead.
        :return: A CustomDataFrame object.
        """
        from .flow_loader import load_from_flow
        return load_from_flow(
            cls,
            interface,
            compute=compute,
            compute_cls=compute_cls,
            compute_profile=compute_profile,
            candidate_paths=candidate_paths,
            project_root=project_root,
            run_date=run_date,
        )

    def _create_new_data_frame(self, item: Interface, key: str) -> pd.DataFrame:
        """
        Create a new data frame from an interface specification.

        :param item: The interface to create the data frame from.
        :type item:  lynguine.config.interface.Interface
        :return: a pd.DataFrame object.
        """
        if 'columns' in item:
            columns = item['columns']
        elif key in self.types['cache']:
            columns = item.get_cache_columns()
        # TK Need to deal with series here?
        elif key in self.types['output']:
            columns = item.get_output_columns()
        else:
            raise ValueError(f'''Unrecognised key type "{key}". Valid data types are "{', '.join(type(self).valid_data_types())}".''')
        return pd.DataFrame(index=self.index, columns=columns)

    def augment_with_df(self, df: pd.DataFrame, colspecs: dict) -> None:
        """
        This method is used to augment the CustomDataFrame with a new DataFrame.

        :param df: The DataFrame to augment with.
        :param colspecs: The colspecs to use.
        :return: None
        :raises ValueError: If a column is already present, or if it is for a singleton
            store and its rows differ.
        """
        # Ensure none of these columns are present already.
        for typ, cols in colspecs.items():
            for col in cols:
                if col in self.columns:
                    errmsg = f'Column "{col}" was provided to augment the CustomDataFrame but already exists in the CustomDataFrame.'
                    _facade().log.error(errmsg)
                    raise ValueError(errmsg)
        singles = {typ: _shared_values(typ, df, cols) for typ, cols in colspecs.items() if self._is_singleton_store(typ)}
        for typ, cols in colspecs.items():
            if typ not in self._d:
                self._set_store(typ, singles[typ] if typ in singles else df[cols])
                self._colspecs[typ] = cols
            else:
                if typ in singles:
                    self._set_store(typ, pd.concat([self._singleton(typ), singles[typ]]))
                elif typ in self.types['series']:
                    sdf = df[cols]
                    self._set_store(typ, pd.concat([self._table(typ), sdf], axis=1))
                else:
                    sdf = df[cols]
                    if sdf.index.is_unique:
                        self._set_store(typ, pd.concat([self._table(typ), sdf], axis=1))
                    else:
                        # Check if elements with the same index are identical
                        duplicated = sdf[sdf.index.duplicated(keep=False)]
                        for index, group in duplicated.groupby(level=0):
                            if len(group.drop_duplicates()) > 1:
                                errmsg = f'Columns {cols} in "{typ}" have duplicate index "{index}" with non-identical rows.'
                                _facade().log.error(errmsg)
                                raise ValueError(errmsg)
                        # Resolve duplicates
                        sdf = sdf[~sdf.index.duplicated(keep='first')]
                        self._set_store(typ, pd.concat([self._table(typ), sdf], axis=1))
                # Update the current list of columns with cols.
                self._colspecs[typ] += cols

    def _pack_details(self):
        """Top-level ``pack:`` store is write-only; stamp path roots for CIP-000A."""
        if not isinstance(self.interface, (dict, Interface)):
            return None
        if 'pack' not in self.interface:
            return None
        details = self.interface['pack']
        if not isinstance(details, dict):
            raise ValueError('Top-level pack store must be a mapping.')
        details = dict(details)
        if 'base_directory' not in details and 'base_directory' in self.interface:
            details['base_directory'] = self.interface['base_directory']
        _stamp_path_roots(details, self.interface)
        return details

    def _join_partitions(self, types) -> pd.DataFrame:
        """Outer-join row-aligned partitions, first flow wins duplicate columns."""
        parts = []
        seen = []
        skip = set(self.types['series']) | set(self.types['parameters'])
        for typ in types:
            if typ in skip or typ not in self._d:
                continue
            if self._is_singleton_store(typ):
                continue
            df = self._table(typ)
            if df.empty:
                continue
            keep = [c for c in df.columns if c not in seen]
            if not keep:
                continue
            parts.append(df.loc[:, keep])
            seen.extend(keep)
        if not parts:
            return pd.DataFrame()
        return pd.concat(parts, axis=1)

    def _parent_grain_frame(self) -> pd.DataFrame:
        """Join row-aligned partitions for CIP-0014 explode/pack.

        ``units`` and inherit columns often sit on input/cache while
        ``output.explode`` is declared on the output store. Pack columns
        similarly span input phrase text and output embeddings. Series and
        parameter partitions are skipped.
        """
        return self._join_partitions(('input', 'data', 'cache', 'output', 'writedata'))

    def _explode_source_frame(self) -> pd.DataFrame:
        """Chunk-grain table for ``output.explode`` (not already-tall output).

        After a previous Save, ``output`` is the exploded phrase table with a
        different index. Joining it onto chunks before explode mixes grains
        and hangs Save.
        """
        return self._join_partitions(('input', 'data', 'cache'))

    def _parameter_series_for_write(self, series, details, dropped=()):
        """Build write DataFrame for a singleton/parameters Series.

        ``dropped`` names columns that were dropped from the store. They are cleared for
        this row, and removed from the file if no other row has a value for them.

        When ``details`` declares ``select`` and the backing store already exists
        on disk, update (or append) only the selected row while preserving any
        sibling rows and columns.
        """
        idx_col = access.io._store_index_name(details) or 'index'
        idx_val = None
        if isinstance(details, dict):
            idx_val = details.get('select')
        if idx_val is None:
            idx_val = series.name if getattr(series, 'name', None) is not None else 'default'
        row = {}
        for key, val in series.items():
            if is_missing_store_value(val):
                row[key] = None
            else:
                row[key] = val
        if isinstance(details, dict) and 'select' in details and ('type' in details) and ('filename' in details or 'glob' in details):
            read_details = {k: v for k, v in details.items() if k not in ('select', 'columns', 'select_columns', 'keep_nulls', 'also_materialize', 'explode', 'pack', 'omit_nested_keys')}
            if 'base_directory' not in read_details and hasattr(self.interface, 'get') and self.interface.get('base_directory'):
                read_details['base_directory'] = self.interface['base_directory']
            if isinstance(self.interface, Interface):
                _stamp_path_roots(read_details, self.interface)
            if access.io.data_exists(read_details):
                existing_df, _ = access.io.read_data(read_details)
                if isinstance(existing_df, pd.DataFrame) and (not existing_df.empty):
                    if idx_col in existing_df.columns:
                        existing_df = existing_df.set_index(idx_col, drop=True)
                    else:
                        existing_df = existing_df.copy()
                        existing_df.index.name = idx_col
                    existing_df = existing_df.astype(object).map(lambda v: None if is_missing_store_value(v) else v)
                    for col in row:
                        if col not in existing_df.columns:
                            existing_df[col] = None
                    matches = [i for i, key in enumerate(existing_df.index) if key == idx_val]
                    if matches:
                        if len(matches) > 1:
                            drop_pos = set(matches[:-1])
                            keep_pos = [i for i in range(len(existing_df)) if i not in drop_pos]
                            existing_df = existing_df.iloc[keep_pos].copy()
                        pos = [i for i, key in enumerate(existing_df.index) if key == idx_val][-1]
                        for col, val in row.items():
                            col_pos = existing_df.columns.get_loc(col)
                            existing_df.iat[pos, col_pos] = val
                    else:
                        new_row = pd.DataFrame([{c: None for c in existing_df.columns}], index=pd.Index([idx_val], name=idx_col), dtype=object)
                        for col, val in row.items():
                            new_row.iat[0, new_row.columns.get_loc(col)] = val
                        existing_df = pd.concat([existing_df, new_row], axis=0)
                        existing_df.index.name = idx_col
                    for col in dropped:
                        if col in row or col not in existing_df.columns:
                            continue
                        existing_df.loc[[key == idx_val for key in existing_df.index], col] = None
                        if all(is_missing_store_value(value) for value in existing_df[col]):
                            existing_df = existing_df.drop(columns=[col])
                    existing_df.insert(0, idx_col, pd.Series(list(existing_df.index), index=existing_df.index, dtype=object))
                    return existing_df
        out = pd.DataFrame([row], index=pd.Index([idx_val], name=idx_col))
        if idx_col not in out.columns:
            out.insert(0, idx_col, idx_val)
        return out

    def _merge_output_columns(self, tall: pd.DataFrame, typ: str='output') -> pd.DataFrame:
        """Copy output-only columns (e.g. embedding) onto exploded phrase rows.

        Embed writes vectors on the tall output partition, not back into the
        cache list. Re-exploding cache for pack/Save would otherwise drop
        them. Join is by index (phrase_id); persisted child-grain snapshots
        loaded at ``from_flow`` time apply first and in-memory ``self._d[typ]``
        values override them, while unmatched rows stay without extra columns
        so ``drop_incomplete`` can skip them.
        """
        if tall is None or not isinstance(tall, pd.DataFrame) or tall.empty:
            return tall
        sources = []
        persisted = getattr(self, '_persisted_explode_frames', None)
        if isinstance(persisted, dict) and persisted.get(typ) is not None:
            sources.append(persisted[typ])
        in_mem = self._d.get(typ)
        if in_mem is not None:
            sources.append(in_mem)
        if not sources:
            return tall
        base_cols = set(tall.columns)
        work = None
        for src in sources:
            src_df = src.to_pandas() if hasattr(src, 'to_pandas') else src
            if not isinstance(src_df, pd.DataFrame) or src_df.empty:
                continue
            extra = [c for c in src_df.columns if c not in base_cols]
            if not extra:
                continue
            aligned = src_df.reindex(tall.index)
            for col in extra:
                series = aligned[col]
                valid_mask = series.map(lambda v: not access.io._is_missing_cell(v))
                if not bool(valid_mask.any()):
                    continue
                if work is None:
                    work = tall.copy()
                if col not in work.columns:
                    work[col] = series
                else:
                    work = work.astype({col: object})
                    for row_key in series.index[valid_mask]:
                        pos = work.index.get_loc(row_key)
                        col_pos = work.columns.get_loc(col)
                        work.iat[pos, col_pos] = series.loc[row_key]
        return tall if work is None else work

    def _explode_output_for_pack(self, frame):
        """Turn parent-grain rows into tall phrase rows using ``output.explode``.

        Pack needs phrase/embedding/doc_id, which exist only after explode.
        Chunk-grain parent tables do not have those columns. Embedding is
        merged from the tall output partition when extract has not written
        it back onto the cache list.
        """
        if not isinstance(self.interface, (dict, Interface)):
            return frame
        output_details = self.interface.get('output')
        if not isinstance(output_details, dict) or 'explode' not in output_details:
            return frame
        return self._explode_for_pack(frame, output_details['explode'], index=access.io._store_index_name(output_details))

    def _explode_for_pack(self, frame, spec, index=None):
        """Explode *frame* with *spec* into the tall rows a pack reads."""
        if not isinstance(spec, dict) or 'field' not in spec:
            raise ValueError('explode must be a mapping with "field".')
        if frame is None or (isinstance(frame, pd.DataFrame) and frame.empty):
            return pd.DataFrame()
        work = frame.to_pandas() if hasattr(frame, 'to_pandas') else frame
        field = spec['field']
        if not any(f in work.columns for f in access.io.explode_fields(spec)):
            _facade().log.warning(f'pack explode field "{field}" is not on the parent grain (have {list(work.columns)}); writing an empty pack.')
            return pd.DataFrame()
        tall = access.io.explode_from_spec(work, spec, index=index or spec.get('index'), apply_drop_incomplete=False)
        return self._merge_output_columns(tall)

    def _write_frame_for_store(self, typ, df, details):
        """Parent-grain frame when the store explodes or packs; else *df*."""
        if isinstance(details, dict) and 'explode' in details:
            combined = self._explode_source_frame()
            if not combined.empty:
                df = combined
            spec = details.get('explode')
            fields = access.io.explode_fields(spec)
            work = df.to_pandas() if hasattr(df, 'to_pandas') else df
            if fields and isinstance(work, pd.DataFrame) and any(f in work.columns for f in fields):
                df = access.io.explode_from_spec(work, spec, index=access.io._store_index_name(details) or spec.get('index'), apply_drop_incomplete=False)
                df = self._merge_output_columns(df, typ=typ)
                if spec.get('drop_incomplete') and (not df.empty):
                    inc_col = spec.get('incomplete_field', 'embedding')
                    if inc_col not in df.columns:
                        df = df.iloc[0:0]
                    else:
                        keep_mask = df[inc_col].map(lambda v: not access.io._is_missing_cell(v))
                        df = df.loc[keep_mask]
                details.pop('explode', None)
        elif isinstance(details, dict) and 'pack' in details:
            combined = self._parent_grain_frame()
            if not combined.empty:
                df = combined
        return self._dataframe_for_output_write(df, details)

    def _pack_has_complete_rows(self, frame, spec) -> bool:
        """True when at least one row has the pack incomplete_field (embedding)."""
        if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
            return False
        check = spec.get('incomplete_field', 'embedding')
        columns = spec.get('columns') or {}
        if check not in set(columns.values()):
            return not frame.empty
        if check not in frame.columns:
            return False
        return bool(frame[check].notna().any())

    def _write_pack_store(self) -> bool:
        """Write CIP-0014 pack store from the tall source frame.

        ``source`` selects a loaded partition. A pack-level ``explode``
        (same shape as ``output.explode``, with ``index`` naming the tall
        row id) explodes the parent-grain join of every row-aligned
        partition, so the output store can stay at parent grain and keep
        list fields such as embedded phrases. Otherwise explode the
        chunk-grain table using ``output.explode``. Empty tall frames write
        empty arrays. With ``drop_incomplete``, Save after extract (no
        embeddings yet) keeps an existing pack rather than aborting or
        wiping it.
        """
        details = self._pack_details()
        if details is None:
            return False
        spec = details.get('pack')
        if not isinstance(spec, dict):
            raise ValueError('Top-level pack store must include a nested pack: mapping (columns, ...).')
        explode_spec = details.pop('explode', None)
        source_key = details.get('source')
        if source_key is not None and explode_spec is not None:
            raise ValueError('pack store takes "source" or "explode", not both.')
        if explode_spec is not None:
            frame = self._explode_for_pack(self._parent_grain_frame(), explode_spec)
        elif source_key is not None:
            if source_key not in self._d:
                raise ValueError(f'pack source "{source_key}" is not loaded (have {list(self._d.keys())}).')
            frame = self._d[source_key]
        else:
            frame = self._explode_output_for_pack(self._explode_source_frame())
        if frame is None:
            frame = pd.DataFrame()
        if spec.get('drop_incomplete') and (not self._pack_has_complete_rows(frame, spec)) and access.io.data_exists(details):
            _facade().log.info('Skipping pack write: no complete rows; keeping existing pack.')
            return True
        _facade().log.info('Saving packed store' + (f' from "{source_key}"' if source_key else ' from parent grain'))
        access.io.write_data(frame, details)
        return True

    def _write_also_materialize(self, parent_details: dict) -> None:
        """Write a side-car snapshot joined from input + output (etc.).

        Used when Save should persist a review corpus (e.g. mu rows +
        keep/drop scores → ``messages.yml``) without loading that file as
        a partition (overlapping column names with input would clash).

        Config under the parent store (usually ``output``)::

            also_materialize:
              type: yaml
              directory: _data/corpus
              filename: messages.yml
              index: mail_key
              columns: [message_id, subject, body, candidate, ...]

        Join order prefers output/cache columns over input when names
        overlap (so ``candidate`` from scores wins).
        """
        spec = parent_details.get('also_materialize')
        if not isinstance(spec, dict):
            return
        columns = spec.get('columns')
        if not isinstance(columns, list) or not columns:
            raise ValueError('also_materialize requires a non-empty "columns" list.')
        combined = self._join_partitions(('output', 'writedata', 'cache', 'input', 'data'))
        if combined.empty:
            _facade().log.warning('also_materialize: nothing to write (empty join).')
            return
        missing = [c for c in columns if c not in combined.columns]
        if missing:
            _facade().log.warning(f'also_materialize: skipping missing columns {missing}; have {list(combined.columns)}')
        keep = [c for c in columns if c in combined.columns]
        if not keep:
            raise ValueError('also_materialize columns none present on joined frame.')
        write_df = combined.loc[:, keep].copy()
        details = dict(spec)
        # Inherit path jail / base from the parent store or interface.
        base = details.get('base_directory') or parent_details.get('base_directory') or (self.interface.get('base_directory') if hasattr(self.interface, 'get') else None)
        if base:
            details['base_directory'] = base
        if isinstance(self.interface, Interface):
            _stamp_path_roots(details, self.interface)
        details.pop('also_materialize', None)
        write_df = self._dataframe_for_output_write(write_df, details)
        # Ensure the destination directory exists (corpus/ may be new).
        sub = details.get('directory') or '.'
        Path(details.get('base_directory') or '.', sub).mkdir(parents=True, exist_ok=True)
        _facade().log.info(f"Saving also_materialize snapshot ({details.get('directory', '.')}/{details.get('filename', '')})")
        access.io.write_data(write_df, details)

    def _save_flow_types(self, candidate_types, *, write_pack: bool=True, write_also_materialize: bool=True):
        """Persist the selected non-input flow partitions to their configured stores."""
        write_types = []
        seen = set()
        for typ in candidate_types:
            if typ in seen:
                continue
            seen.add(typ)
            write_types.append(typ)
        for typ in write_types:
            if typ in self.types['input']:
                continue
            if typ not in self._d or typ not in self.interface:
                continue
            details = self.interface[typ]
            if details is None:
                continue
            if isinstance(details, dict):
                details = dict(details)
                if 'base_directory' not in details and hasattr(self.interface, 'get') and self.interface.get('base_directory'):
                    details['base_directory'] = self.interface['base_directory']
                if isinstance(self.interface, Interface):
                    _stamp_path_roots(details, self.interface)
                details = self._attach_declared_dtypes(details)
            explode_spec = dict(details['explode']) if isinstance(details, dict) and isinstance(details.get('explode'), dict) else None
            if self._is_singleton_store(typ):
                series = self._singleton(typ)
                has_key = series.name is not None or (isinstance(details, dict) and details.get('select') is not None)
                if not has_key and all(is_missing_store_value(value) for value in series):
                    # It was read from a file with no rows, and nothing has been set.
                    continue
                write_df = self._parameter_series_for_write(series, details, self._dropped.get(typ, ()))
                details['keep_nulls'] = True
            else:
                write_df = self._write_frame_for_store(typ, self._table(typ), details)
                if explode_spec is not None and explode_spec.get('drop_incomplete') and isinstance(write_df, pd.DataFrame) and write_df.empty and access.io.data_exists(details):
                    _facade().log.info(f"Skipping explode write for '{typ}': no complete rows; keeping existing store.")
                    continue
            store = str(Path(str(details.get('directory', ''))) / str(details['filename'])) if isinstance(details, dict) and details.get('filename') else ''
            _facade().log.info(f"Saving data for flow type '{typ}' to '{store}'")
            # Side-car snapshots use the full parent mapping (including
            # also_materialize); strip it from the primary write.
            also_spec = None
            if isinstance(details, dict) and 'also_materialize' in details:
                also_spec = details.pop('also_materialize')
            access.io.write_data(write_df, details)
            from ..flow.registry import publish_written_item

            publish_written_item(details, interface=self.interface)
            _facade().log.info(f"Saved data for flow type '{typ}' to '{store}'")
            if explode_spec is not None and isinstance(write_df, pd.DataFrame):
                exp_idx = access.io._store_index_name(details) or explode_spec.get('index')
                snap = write_df.copy()
                if exp_idx and exp_idx in snap.columns:
                    snap = snap.set_index(exp_idx, drop=True)
                if not hasattr(self, '_persisted_explode_frames') or not isinstance(self._persisted_explode_frames, dict):
                    self._persisted_explode_frames = {}
                self._persisted_explode_frames[typ] = snap
            if write_also_materialize and also_spec is not None:
                parent = dict(details)
                parent['also_materialize'] = also_spec
                self._write_also_materialize(parent)
        if write_pack:
            self._write_pack_store()

    def save_flows(self):
        """
        Save output, cache, and parameter stores, then the pack store.
        """
        self._save_flow_types(list(self.types['output']) + list(self.types['cache']) + list(self.types['parameters']), write_pack=True, write_also_materialize=True)

    def save_cache_flows(self):
        """
        Save only cache partitions without writing output, parameters, or pack stores.
        """
        self._save_flow_types(list(self.types['cache']), write_pack=False, write_also_materialize=False)

    def sort_values(self, *args, inplace=False, **kwargs):
        """
        Sort by the values along either axis.

        :param by: str or list of str
        :param axis: {0 or 'index', 1 or 'columns'}, default 0
        :param ascending: bool or list of bool, default True
        :param inplace: bool, default False
        :param kind: {'quicksort', 'mergesort', 'heapsort'}, default 'quicksort'
        :param na_position: {'first', 'last'}, default 'last'
        :param ignore_index: bool, default False
        :param key: callable, optional
        :return: sorted_obj : CustomDataFrame
        :raises ValueError: If any of the keys are not in the index
        """
        df = self.to_pandas().sort_values(*args, inplace=False, **kwargs)
        if inplace:
            self._distribute_data(df)
        else:
            return self._new_frame(df, index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def sort_index(self, *args, inplace=False, **kwargs):
        """
        Sort object by labels (along an axis).

        :param axis: {0 or 'index', 1 or 'columns'}, default 0
        :param level: int or level name or list of ints or list of level names
        :param ascending: bool or list of bool, default True
        :param inplace: bool, default False
        :param kind: {'quicksort', 'mergesort', 'heapsort'}, default 'quicksort'
        :param na_position: {'first', 'last'}, default 'last'
        :param sort_remaining: bool, default True
        :param ignore_index: bool, default False
        :param key: callable, optional.
        :return: sorted_obj : CustomDataFrame
        """
        df = self.to_pandas().sort_index(*args, inplace=False, **kwargs)
        if inplace:
            self._distribute_data(df)
        else:
            return self._new_frame(df, index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def convert(self, other):
        """
        Convert various data types to a CustomDataFrame.

        This method handles conversion from different data types like Pandas DataFrame,
        Pandas Series, NumPy array, list, and dictionary to the CustomDataFrame format.

        :param other: The data to be converted.
        :return: A CustomDataFrame object.
        :raises ValueError: If the data type of `other` cannot be converted.
        """
        if isinstance(other, self.__class__):
            # No conversion needed if it's already a CustomDataFrame
            return other
        elif isinstance(other, (pd.DataFrame, pd.Series)):
            # Directly convert from Pandas DataFrame or Series
            return self.__class__(other)
        elif isinstance(other, np.ndarray):
            # Handle NumPy array conversion
            return self._convert_numpy_array(other)
        elif isinstance(other, list):
            # Convert list to CustomDataFrame
            return self.__class__(self._convert_numpy_array(np.array(other)))
        elif isinstance(other, dict):
            # Convert dictionary to CustomDataFrame
            return self.__class__(pd.DataFrame.from_dict(other))
        else:
            # Raise error for unsupported types
            return other

    def _convert_numpy_array(self, array):
        """
        Helper method to convert a NumPy array to a CustomDataFrame.

        This method is called internally to handle specific scenarios based on the shape
        of the NumPy array.

        :param array: The NumPy array to be converted.
        :return: A CustomDataFrame object.
        :raises ValueError: If the array shape is not compatible.
        """
        if array.shape == self.shape:
            # Array shape matches the CustomDataFrame shape
            return self.__class__(data=pd.DataFrame(array, index=self.index, columns=self.columns))
        elif len(array.shape) == 1:
            # Single dimensional array (e.g. [1, 2, 3])
            return self.__class__(data=pd.DataFrame(array, index=self.index, columns=[self.get_column()]))
        elif array.ndim == 2 and array.shape[0] == 1:
            # Two-dimensional array but with a single row (e.g. [[1, 2, 3]])
            if array.shape[1] != len(self.columns):
                raise ValueError("NumPy array width doesn't match CustomDataFrame array width.")
            return self.__class__(data=pd.DataFrame(array, index=[self.get_index()], columns=self.columns))
        elif array.ndim == 2 and array.shape[1] == 1:
            # Two-dimensional array but with a single column (e.g. [[1], [2], [3]])
            if array.shape[0] != len(self.index):
                raise ValueError("NumPy array depth doesn't match CustomDataFrame array depth.")
            return self.__class__(data=pd.DataFrame(array, index=self.index, columns=pd.Index([self.get_column()])))
        else:
            # Incompatible array shape
            raise ValueError('NumPy array shape is not compatible with CustomDataFrame.')

    # Mathematical operations
    def sum(self, axis=0):
        if axis == 0:
            column = self.get_column()
            colspecs = {'parameter_cache': list(self.columns)}
        else:
            column = self.get_index()
            colspecs = {'parameter_cache': list(self.index)}
        return self.__class__(data=self.to_pandas().sum(axis), colspecs=colspecs, column=column)

    def mean(self, axis=0):
        if axis == 0:
            column = self.get_column()
            colspecs = {'parameter_cache': list(self.columns)}
        else:
            column = self.get_index()
            colspecs = {'parameter_cache': list(self.index)}
        return self.__class__(data=self.to_pandas().mean(axis), colspecs=colspecs, column=column)

    def add(self, other):
        other = self.convert(other)
        if isinstance(other, self.__class__):
            data = self.to_pandas().add(other.to_pandas())
        else:
            data = self.to_pandas().add(other)
        return self._new_frame(data, index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def subtract(self, other):
        other = self.convert(other)
        if isinstance(other, self.__class__):
            data = self.to_pandas().subtract(other.to_pandas())
        else:
            data = self.to_pandas().subtract(other)
        return self._new_frame(data, index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def multiply(self, other):
        other = self.convert(other)
        if isinstance(other, self.__class__):
            data = self.to_pandas().multiply(other.to_pandas())
        else:
            data = self.to_pandas().multiply(other)
        return self._new_frame(data, index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def equals(self, other):
        other = self.convert(other)
        return self.to_pandas().equals(other.to_pandas())

    def transpose(self):
        return self.__class__(self.to_pandas().transpose(), index=self.get_column(), column=self.get_index(), selector=None, colspecs='cache')

    def dot(self, other):
        other = self.convert(other)
        return self.__class__(self.to_pandas().dot(other.to_pandas()), colspecs='cache')

    def isna(self):
        return self._new_frame(self.to_pandas().isna(), index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def isnull(self):
        return self.isna()

    def notna(self):
        return ~self.isna()

    def fillna(self, *args, **kwargs):
        return self._new_frame(self.to_pandas().fillna(*args, **kwargs), index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def dropna(self):
        vals = self.to_pandas().isna()
        if self.get_index() not in vals.index:
            ind = None
        else:
            ind = self.get_index()
        if self.get_column() not in vals.columns:
            col = None
        else:
            col = self.get_column()
        if self.get_selector() is None or self.get_selector() not in vals.columns:
            sel = None
        else:
            sel = self.get_selector()
        return self._new_frame(vals, index=ind, column=col, selector=sel)

    def drop_duplicates(self, *args, **kwargs):
        vals = self.to_pandas().drop_duplicates(*args, **kwargs)
        if self.get_index() not in vals.index:
            index = None
        else:
            index = self.get_index()
        return self._new_frame(vals, index=index, column=self.get_column(), selector=self.get_selector())

    def groupby(self, *args, **kwargs):
        """
        Group DataFrame using a mapper or by a Series of columns.

        :param args: Positional arguments to be passed to pandas.DataFrame.groupby.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.groupby.
        :return: A pd.DataFrameGroupBy object.
        """
        return self.to_pandas().groupby(*args, **kwargs)

    def pivot_table(self, *args, **kwargs):
        """
        Create a pivot table as a CustomDataFrame.

        Thin passthrough to ``pandas.DataFrame.pivot_table``. Aggregating
        pivots (``sum``, ``mean``, and similar) are **lossy**: they are a
        presentation snapshot, not the editable store. Do not use the
        result as writable scores. Prefer a tall store plus views
        (CIP-0010 Pattern A: ``get_value`` / ``set_value``). CIP-0012
        closed docs-only; this wrapper is unchanged.

        :param args: Positional arguments to be passed to pandas.DataFrame.pivot_table.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.pivot_table.
        :return: A pivoted CustomDataFrame object.
        """
        return self.__class__(data=self.to_pandas().pivot_table(*args, **kwargs))

    def _apply_operator(self, other, operator):
        """
        Apply a specified operator to the DataFrame.

        :param other: The right-hand operand.
        :param operator: The operator function to apply.
        :return: A new instance of CustomDataFrame after applying the operator.
        """
        method = getattr(self.to_pandas(), operator)
        # deal with pandas translation of single row on right to a series.
        if isinstance(other, _facade().CustomDataFrame):
            right = other.to_pandas()
        else:
            right = other
        return self._new_frame(method(right), index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    @property
    def dtypes(self) -> pd.Series:
        """
        Property to return the data types of the columns across all sub-DataFrames.
        :return: A Series containing the data types of the columns.
        """
        all_dtypes = {}
        for typ in self._d:
            if self._is_singleton_store(typ):
                series = self._singleton(typ)
                for col in series.index:
                    all_dtypes[col] = series.dtype
            else:
                dtypes = self._table(typ).dtypes
                for col in dtypes.index:
                    all_dtypes[col] = dtypes[col]
        return pd.Series(all_dtypes)

    def _bind_declared_dtypes(self, interface):
        """Carry CIP-0024 declarations next to ``colspecs``."""
        from ..util.dtypes import collect_interface_dtypes

        self.declared_dtypes = collect_interface_dtypes(interface)
        apply = getattr(self, "_apply_declared_stores", None)
        if apply is not None:
            apply()

    def _attach_declared_dtypes(self, details):
        """Copy Interface declarations onto writer details without dropping parquet lists."""
        if not isinstance(details, dict):
            return details
        declared = getattr(self, "declared_dtypes", None) or {}
        if not declared:
            return details
        attached = dict(details)
        existing = attached.get("dtypes")
        if existing is None:
            attached["dtypes"] = dict(declared)
        elif isinstance(existing, dict):
            from ..util.dtypes import merge_dtype_maps, parse_dtypes_declaration

            attached["dtypes"] = merge_dtype_maps(
                dict(declared), parse_dtypes_declaration(existing)
            )
        attached["_logical_dtypes"] = dict(declared)
        return attached

    @property
    def log(self):
        """
        Access the system log.

        :return: Reference to the system log.
        """
        return self._log

    @log.setter
    def log(self, value):
        """
        Set the system log.

        :param value: The new system log.
        """
        self._log = value

    @property
    def T(self):
        """
        Transpose the DataFrame.

        :return: Transposed CustomDataFrame.
        """
        return self.transpose()

    @property
    def shape(self):
        """
        Return the shape of the DataFrame.

        :return: A tuple representing the DataFrame's dimensions.
        """
        return (len(self.index), len(self.columns))

    def has_column(self, column) -> bool:
        """
        Return whether ``column`` is present in any store without building ``columns``.

        :param column: Column label to check.
        :return: True if the column exists in any store, False otherwise.
        """
        for typ, data in self._d.items():
            labels = data.index if self._is_singleton_store(typ) else data.columns
            if column in labels:
                return True
        return False

    @property
    def columns(self):
        """
        Return the column labels of the DataFrame.

        :return: Index object containing the column labels.
        """
        columns = []
        for typ in self._d:
            columns += list(self._store_columns(typ))
        return pd.Index(columns)

    @property
    def index(self):
        """
        Return the index (row labels) of the DataFrame.

        :return: Index object containing the row labels.
        """
        # Take index from first entry in _d that is not a singleton/"parameters" entry
        # Note that if first entry is a "series" entry, then index will likely be duplicated
        for typ, data in self._d.items():
            if typ in self.types['input'] and (not self._is_singleton_store(typ)):
                return data.index
        for typ, data in self._d.items():
            if typ in self.types['output'] and (not self._is_singleton_store(typ)) and (typ not in self.types['series']):
                return data.index
        for typ, data in self._d.items():
            if typ in self.types['cache'] and (not self._is_singleton_store(typ)) and (typ not in self.types['series']):
                return data.index
        for typ, data in self._d.items():
            if typ in self.types['output'] and typ in self.types['series']:
                return pd.Index(set(list(data.index)), name=data.index.name)
        for typ, data in self._d.items():
            if typ in self.types['cache'] and typ in self.types['series']:
                return pd.Index(set(list(data.index)), name=data.index.name)
        # There is no table. A store with "select:" has a row key of its own.
        first = next(iter(self._d), None)
        if first is None:
            return pd.Index([])
        key = None if first in self.types['parameters'] else self._singletons.get(first)
        return pd.Index([0 if key is None else key])

    @property
    def empty(self):
        """
        Return True if DataFrame is empty.

        Decided from the column and index metadata, without materialising the
        joined frame. ``to_pandas`` broadcasts singleton stores (for example a
        one-row codebook with large embedding cells) onto every row, which
        costs tens of gigabytes on a phrase-grain flow and is not needed to
        answer this question.
        """
        if len(self.columns) == 0:
            return True
        if len(self.index) > 0:
            return False
        # No rows by the primary index; the outer join could still add rows
        # from another store, so fall back to the full answer (cheap: no rows).
        return self.to_pandas().empty

    @property
    def values(self):
        """
        Return the values of the DataFrame as a NumPy array.

        :return: A NumPy array of the DataFrame's values.
        """
        return self.to_pandas().values

    @property
    def colspecs(self):
        """
        Return the column specifications.

        :return: Column specifications.
        """
        return self._colspecs

    @colspecs.setter
    def colspecs(self, value):
        """
        Set the column specifications.

        :param value: New column specifications.
        """
        self._colspecs = value

    @property
    def _data_dictionary(self):
        """
        Return the data dictionary.

        :return: Data dictionary.
        """
        return self._d

    # Operators
    def __len__(self):
        """
        Return the number of rows in the CustomDataFrame.

        Overriding the __len__ method allows the use of the len() function
        on the CustomDataFrame, similar to how len() is used with Pandas DataFrame.
        It returns the number of rows in the DataFrame.

        :return: The number of rows in the CustomDataFrame.
        :rtype: int
        """
        # Because we don't return series, length should be the non-singleton dimension.
        return self.shape[0]

    def __add__(self, other):
        """
        Overload the addition ('+') operator.

        :param other: The right-hand operand for addition.
        :return: The result of adding the CustomDataFrame and other.
        """
        return self.add(other)

    def __sub__(self, other):
        """
        Overload the subtraction ('-') operator.

        :param other: The right-hand operand for subtraction.
        :return: The result of subtracting other from the CustomDataFrame.
        """
        return self.subtract(other)

    def __mul__(self, other):
        """
        Overload the multiplication ('*') operator.

        :param other: The right-hand operand for multiplication.
        :return: The result of multiplying the CustomDataFrame and other.
        """
        return self.multiply(other)

    def __invert__(self):
        """
        Overload the bitwise NOT ('~') operator.

        :return: The result of bitwise NOT of the CustomDataFrame.
        """
        return self._new_frame(~self.to_pandas(), index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def __neg__(self):
        """
        Overload the unary negation ('-') operator.

        :return: The result of negating the CustomDataFrame.
        """
        return self._new_frame(-self.to_pandas(), index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def __truediv__(self, other):
        """
        Overload the true division ('/') operator.

        :param other: The right-hand operand for division.
        :return: The result of true division of the CustomDataFrame by other.
        """
        other = self.convert(other)
        return self._new_frame(self.to_pandas() / other.to_pandas(), index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def __floordiv__(self, other):
        """
        Overload the floor division ('//') operator.

        :param other: The right-hand operand for floor division.
        :return: A new instance of CustomDataFrame after floor division.
        """
        other = self.convert(other)
        return self._new_frame(self.to_pandas() // other.to_pandas(), index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def __matmul__(self, other):
        """
        Overload the matrix multiplication ('@') operator.

        :param other: The right-hand operand for matrix multiplication.
        :return: The result of the matrix multiplication.
        """
        return self.dot(other)

    def __pow__(self, exponent):
        """
        Overload the power ('**') operator.

        :param exponent: The exponent to raise the dataframe to.
        :return: A new instance of CustomDataFrame after raising to the power.
        """
        return self._new_frame(self.to_pandas() ** exponent, index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def __eq__(self, other):
        """
        Overload the equality ('==') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the equality comparison.
        """
        return self._apply_operator(other, '__eq__')

    def __gt__(self, other):
        """
        Overload the greater than ('>') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the greater than comparison.
        """
        return self._apply_operator(other, '__gt__')

    def __lt__(self, other):
        """
        Overload the less than ('<') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the less than comparison.
        """
        return self._apply_operator(other, '__lt__')

    def __ge__(self, other):
        """
        Overload the greater than or equal to ('>=') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the greater than or equal to comparison.
        """
        return self._apply_operator(other, '__ge__')

    def __le__(self, other):
        """
        Overload the less than or equal to ('<=') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the less than or equal to comparison.
        """
        return self._apply_operator(other, '__le__')

    def __ne__(self, other):
        """
        Overload the not equal ('!=') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the not equal comparison.
        """
        return self._apply_operator(other, '__ne__')

    def __array__(self, dtype=None):
        """
        Convert the CustomDataFrame to a NumPy array.

        :param dtype: The desired data-type for the array.
        :return: A NumPy array representation of the CustomDataFrame.
        """
        return np.array(self.to_pandas(), dtype=dtype)

    def __getitem__(self, key):
        """
        Get item or slice from the DataFrame.

        :param key: The key or slice to access elements of the DataFrame.
        :retugrn: A subset of the DataFrame corresponding to the given key.
        """
        if isinstance(key, _facade().CustomDataFrame):
            key = key.to_pandas()
        # Column lookups only need the named columns. Materialising every
        # store would broadcast singleton outputs (one-row codebooks with large
        # embedding cells) onto every row.
        if isinstance(key, str):
            needed = [key]
        elif isinstance(key, list) and key and all(isinstance(k, str) for k in key):
            needed = list(key)
        else:
            needed = None
        df = self.to_pandas(columns=needed)[key]
        if isinstance(df, pd.Series):
            return df
        else:
            colspecs = {}
            for col in df.columns:
                for spec in self._colspecs:
                    if col in self._colspecs[spec]:
                        if spec in colspecs:
                            colspecs[spec].append(col)
                        else:
                            colspecs[spec] = [col]
            colspecs = {'cache': list(df.columns)}
            return self.__class__(data=df, colspecs=colspecs)

    def __setitem__(self, key, value) -> None:
        """
        Set item in the CustomDataFrame.

        :param key: The key or slice to access elements of the DataFrame.
        :param value: The value to assign to the DataFrame.
        """
        if isinstance(key, list):
            for k in key:
                if hasattr(value, '__getitem__') and k in value:
                    self.__setitem__(k, value[k])
                else:
                    self.__setitem__(k, value)
        # Check if key refers to a single column or more than one
        elif key in self.columns:
            if key not in self.get_series_columns() and isinstance(value, pd.Series) and (not value.index.is_unique):
                errmsg = f'Error: Index is not unique for value assigned to column "{key}" and "{key}" is not a "series" type.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
            else:
                self._put_column(self.get_column_type(key), key, value)
        elif isinstance(value, pd.Series) and (not value.index.is_unique):
            if 'cacheseries' not in self._colspecs:
                self._colspecs['cacheseries'] = []
                self._set_store('cacheseries', value.to_frame().T)
            else:
                self._table('cacheseries')[key] = value
            self._colspecs['cacheseries'].append(key)
        else:
            if 'cache' not in self._colspecs:
                self._colspecs['cache'] = []
                has_tall_cache_spec = isinstance(self.interface, (dict, Interface)) and isinstance(self.interface.get('cache'), dict) and ('select' not in self.interface['cache'])
                if self._is_singleton_store('output') and (not has_tall_cache_spec):
                    self._add_singleton('cache', self._d['output'].name, pd.Series(dtype=object))
                else:
                    self._set_store('cache', pd.DataFrame(index=self.index))
            self._put_column('cache', key, value)
            self._colspecs['cache'].append(key)

    def __iter__(self):
        yield from self.columns

    def __str__(self):
        return str(self.to_pandas())

    def __repr__(self):
        return repr(self.to_pandas())

    def _update_colspecs_after_merge(self, right, merged_df, on, suffixes):
        """
        Update colspecs after a merge operation to reflect changes in column names.

        :param left: The left DataFrame used in the merge.
        :param right: The right DataFrame used in the merge.
        :param merged_df: The resulting merged DataFrame.
        :param on: Columns used for merging.
        :param suffixes: Suffixes used in the merge to resolve overlapping column names.
        :return: Updated colspecs dictionary.
        """
        if on is None:
            on = []
        # Initialize updated colspecs
        updated_colspecs = {k: list(v) for k, v in self.colspecs.items()}
        # Add right DataFrame's colspecs, preferring left in case of overlap
        for ctype, cols in right.colspecs.items():
            if ctype in updated_colspecs:
                updated_colspecs[ctype].extend([col for col in cols if col not in on])
            else:
                updated_colspecs[ctype] = [col for col in cols if col not in on]
        # Adjust column names for suffixes and merge keys
        left_suffix, right_suffix = suffixes
        allocated = []
        for ctype, cols in updated_colspecs.items():
            updated = []
            for col in cols:
                if col in self.columns and col not in on and (col + left_suffix in merged_df.columns) and (col + left_suffix not in allocated):
                    updated.append(col + left_suffix)
                    allocated.append(col + left_suffix)
                elif col in right.columns and col not in on and (col + right_suffix in merged_df.columns) and (col + right_suffix not in allocated):
                    updated.append(col + right_suffix)
                    allocated.append(col + right_suffix)
                else:
                    updated.append(col)
                    allocated.append(col)
            updated_colspecs[ctype] = updated
        # Remove any columns that are not in the merged DataFrame
        for ctype in updated_colspecs:
            updated_colspecs[ctype] = [col for col in updated_colspecs[ctype] if col in merged_df.columns]
        return updated_colspecs

    def apply(self, func, axis=0, raw=False, result_type=None, args=(), **kwargs):
        """
        Apply a function along an axis of the DataFrame.

        :param func: Function to apply to each column or row.
        :param axis: Axis along which the function is applied.
                     0 or 'index': apply function to each column.
                     1 or 'columns': apply function to each row.
        :param raw: Determines if row/column labels are passed to the function.
        :param result_type: Type of the return value. Can be 'expand', 'reduce', or None.
        :param args: Additional positional arguments to pass to func.
        :param kwargs: Additional keyword arguments to pass to func.
        :return: A new CustomDataFrame with the results of the applied function.
        """
        # Convert to pandas DataFrame
        df = self.to_pandas()
        # Apply the function
        result = df.apply(func, axis=axis, raw=raw, result_type=result_type, args=args, **kwargs)
        # If the result is a Series, convert it to a DataFrame
        if isinstance(result, pd.Series):
            result = result.to_frame().T
        # Create a new CustomDataFrame from the result
        new_colspecs = self._update_colspecs_after_apply(result)
        return self._new_frame(result, colspecs=new_colspecs, index=self.get_index(), column=self.get_column(), selector=self.get_selector())

    def _update_colspecs_after_apply(self, result):
        """
        Update colspecs after applying a function.

        :param result: The DataFrame resulting from the apply operation.
        :return: Updated colspecs dictionary.
        """
        new_colspecs = {}
        for typ, cols in self.colspecs.items():
            new_cols = [col for col in cols if col in result.columns]
            if new_cols:
                new_colspecs[typ] = new_cols
        # Add any new columns to 'cache' type
        new_columns = set(result.columns) - set(self.columns)
        if new_columns:
            if 'cache' in new_colspecs:
                new_colspecs['cache'].extend(list(new_columns))
            else:
                new_colspecs['cache'] = list(new_columns)
        return new_colspecs

    def merge(self, right, how='inner', on=None, left_on=None, right_on=None, suffixes=('_x', '_y'), *args, **kwargs):
        """
        Merge CustomDataFrame with another DataFrame or CustomDataFrame.

        :param right: Another DataFrame or CustomDataFrame to merge with.
        :param how: Type of merge, passed to pandas.DataFrame.merge.
        :param on: Column or index level names to join on.
        :param left_on: Columns from the left frame to join on.
        :param right_on: Columns from the right frame to join on.
        :param suffixes: A tuple of string suffixes to apply to overlapping column names.
        :param args: Additional positional arguments for pandas.DataFrame.merge.
        :param kwargs: Additional keyword arguments for pandas.DataFrame.merge.
        :return: A new CustomDataFrame resulting from the merge operation.
        """
        # Perform the merge operation
        merged_df = pd.merge(self.to_pandas(), right.to_pandas() if isinstance(right, _facade().CustomDataFrame) else right, *args, how=how, on=on, left_on=left_on, right_on=right_on, suffixes=suffixes, **kwargs)
        # Update colspecs
        colspecs = self._update_colspecs_after_merge(right, merged_df, on=on, suffixes=suffixes)
        return self._new_frame(merged_df, colspecs=colspecs, joined_with=right)

    def join(self, other, on=None, how='left', lsuffix='', rsuffix='', sort=False, validate=None, *args, **kwargs):
        """
        Join CustomDataFrame with another DataFrame or CustomDataFrame.

        :param other: Another DataFrame or CustomDataFrame to merge with.
        :param on: Columns to join on.
        :type on: str, list, or array-like
        :param how: How to join the DataFrames.
        :type how: str
        :param lsuffix: Suffix to apply to overlapping column names from the left DataFrame.
        :type lsuffix: str
        :param rsuffix: Suffix to apply to overlapping column names from the right DataFrame.
        :type rsuffix: str
        :param sort: Sort the join keys lexicographically in the result DataFrame.
        :type sort: bool
        :param args: Positional arguments to be passed to pandas.DataFrame.join.
        :param kwargs: Keyword arguments to be passed to pandas.DataFrame.join.
        :return: A new CustomDataFrame resulting from the join operation.
        """
        # Perform the join operation
        join_df = self.to_pandas().join(*args, other=other.to_pandas() if isinstance(other, _facade().CustomDataFrame) else other, on=on, how=how, lsuffix=lsuffix, rsuffix=rsuffix, sort=sort, validate=validate, **kwargs)
        # Update colspecs
        colspecs = self._update_colspecs_after_merge(other, join_df, on=on, suffixes=(lsuffix, rsuffix))
        return self._new_frame(join_df, colspecs=colspecs, joined_with=other)

    def _extract_compute(self, interface: Interface) -> Compute:
        """
        Extract the compute object.

        :param interface: The interface to the compute object.
        :type interface: lynguine.config.interface.Interface or dict
        :returns: The compute object.
        """
        raise NotImplementedError('This is a base class')

    def _finalize_df(self, df, interface, strict_columns=False):
        """
        This function is used to attend to any modifications in the details dict to finalize the data frame. It fixes up the index, adds columns, sets the right data type etc.

        """
        raise NotImplementedError('This is a base class')
