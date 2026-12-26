from pathlib import Path
from typing import Any

import pandas as pd
import numpy as np

from keyword import iskeyword

from .. import access
from ..log import Logger
from ..config.context import Context
from ..config.interface import Interface
from ..util.misc import remove_nan, to_camel_case, is_valid_var
from ..util.liquid import liquid_root_identifiers
from ..util.dataframe import (
    is_missing_store_value,
    set_value_with_coercion,
    to_store_dtypes,
    upcast_string_column,
)

from ..assess.compute import Compute

"""Wrapper classes for data objects"""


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
    details.pop("allowed_roots", None)
    details.pop("unbounded_paths", None)
    if getattr(interface, "unbounded_paths", False):
        details["unbounded_paths"] = True
    elif getattr(interface, "allowed_roots", None):
        details["allowed_roots"] = list(interface.allowed_roots)
    if "specifications" in details:
        _stamp_path_roots(details["specifications"], interface)


# Access-spec keys that should become ints after Liquid render (e.g. mu limit).
_LIQUID_INT_KEYS = frozenset(
    {
        "limit",
        "nrows",
        "maxnum",
        "min_chars",
        "max_units",
        "min_unit_chars",
        "max_units_per_message",
    }
)


def _parameter_liquid_context(interface):
    """Build a Liquid render context from constants/parameters before Access.

    Input specs may template fields such as ``query:`` or ``filename:``
    against stage knobs. Parameters normally load *after* input in
    ``from_flow``; this helper reads them first into a plain dict so
    Access can expand templates without changing join order.
    """
    import copy

    ctx = {}
    for key in ("constants", "global_consts", "parameters", "globals"):
        if key not in interface:
            continue
        item = interface[key]
        if not isinstance(item, dict):
            continue
        details = copy.deepcopy(item)
        if "base_directory" not in details and "base_directory" in interface:
            details["base_directory"] = interface["base_directory"]
        _stamp_path_roots(details, interface)
        try:
            if key not in ("constants", "global_consts") and not access.io.data_exists(
                details
            ):
                continue
            df, _ = access.io.read_data(details)
        except Exception as exc:
            log.debug(f"Skipping Liquid context for \"{key}\": {exc}")
            continue
        if isinstance(df, pd.DataFrame):
            idx_field = details.get("index")
            if isinstance(idx_field, str) and idx_field in df.columns:
                df = df.set_index(idx_field)
            if "select" in details:
                row = df.loc[details["select"]]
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
_LIQUID_SKIP_KEYS = frozenset({"mapping", "row_args", "template"})


def _liquid_expand_structure(obj, ctx, key=None):
    """Recursively Liquid-render strings that contain ``{{`` against ``ctx``.

    Integer-like results for known keys (``limit``, ``nrows``, …) are
    coerced to ``int`` so readers that expect numbers keep working.

    ``template`` / ``row_args`` / ``mapping`` are not expanded: those
    ``{{ field }}`` strings bind per row at compute time, not against
    the parameters context (missing names render empty in LAX mode and
    collapse indexes such as ``mail_key`` to ``::``). Compute *args*
    such as ``min_chars: "{{ min_unit_chars }}"`` still expand.
    """
    if not ctx:
        return obj
    if isinstance(obj, dict):
        out = {}
        for name, value in obj.items():
            if name in _LIQUID_SKIP_KEYS:
                out[name] = value
            else:
                out[name] = _liquid_expand_structure(value, ctx, key=name)
        return out
    if isinstance(obj, list):
        return [_liquid_expand_structure(value, ctx) for value in obj]
    if isinstance(obj, str) and "{{" in obj:
        import liquid as lq

        rendered = (
            lq.Environment(tolerance=lq.Mode.LAX).from_string(obj).render(**ctx)
        )
        if key in _LIQUID_INT_KEYS:
            text = str(rendered).strip()
            try:
                return int(text)
            except (TypeError, ValueError):
                return rendered
        return rendered
    return obj


def _liquid_expand_access_details(details, ctx):
    """Deep-copy Access details and expand Liquid against parameter context."""
    import copy

    if not ctx or not isinstance(details, dict):
        return details
    expanded = copy.deepcopy(details)
    return _liquid_expand_structure(expanded, ctx)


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
            return (
                np.shape(a) == np.shape(b) and bool(np.all(result))
            )
        return bool(result)
    except (TypeError, ValueError):
        return False


def _set_value_with_coercion(data, row_label, col_label, value):
    """Set a value in a DataFrame, coercing column dtype when necessary.

    Delegates to :func:`lynguine.util.dataframe.set_value_with_coercion`
    so access-stage helpers can share the same write policy (CIP-0023).
    """
    set_value_with_coercion(data, row_label, col_label, value)


ctxt = Context()
log = Logger(
    name=__name__,
    level=ctxt._data["logging"]["level"],
    filename=ctxt._data["logging"]["filename"],
)


class Accessor:
    def __init__(self, data):
        self._data_object = data

    def __getitem__(self, key):
        raise NotImplementedError("This is a base accessor class")

    def __setitem__(self, key, value):
        raise NotImplementedError("This is a base accessor class")


class DataObject:
    def __init__(
            self, data=None, colspecs=None, index=None, column=None, selector=None, subindex=None
    ):
        
        self.at = self._AtAccessor(self)
        self.iloc = self._IlocAccessor(self)
        self.loc = self._LocAccessor(self)
        self._mapping_cache = {}
        log.debug(f"lynguine.assess.data.DataObject initialiser called.")

    def _invalidate_mapping_cache(self):
        """Clear the per-index mapping memo (CIP-0016). Not a second data store."""
        cache = getattr(self, "_mapping_cache", None)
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

    def get_subindex(self):
        raise NotImplementedError("This is a base class")

    def set_subindex(self, val):
        raise NotImplementedError("This is a base class")


    def get_subseries(self) -> pd.DataFrame:
        """
        Get the subseries that is the focus for the DataFrame.

        :return: The subseries that is the focus for the DataFrame.
        """
        # The series types are stored in cls.types["series"]
        # Extract DataFrames from that class and merge them.
        series = None
        for typ in self.types["series"]:
            data = pd.DataFrame()            
            if typ in self.colspecs:
                for col in self.colspecs[typ]:
                    data[col] = self._d[typ][col]
                if series is None:
                    series = data
                else:
                    series = series.join(data, how="outer")

        # Use the in focus index to choose which part of the series is returned.
        return series[series.index.isin([self.get_index()])]
    

    def get_subindices(self) -> pd.Index:
        """
        Get the subindices that are the focus for the DataFrame.

        :return: The subindices that are the focus for the DataFrame.
        """
        
        if self._selector is None:
            return []
        try:
            subseries = self.get_subseries()[self._selector]
            return pd.Index(subseries.values, name=self._selector, dtype="object")
        except KeyError as err:
            raise KeyError(f"Could not find index \"{err}\" in the subseries when using it as a selector.")

    def get_subseries_values(self):
        """
        Return a pd.Series containing all the values in a column.
        """
        column = self.get_column()
        if column == None:
            return None
        index = self.get_index()

        typ = self._col_source(column)
        if self.isseries(column):
            indexer = self._d[typ].index.isin([index])
            if indexer.sum()>0:
                return self._d[typ].loc[indexer, column]
            else:
                log.warning(f"No data available with index \"{index}\" returning None.")
                return None
        else:
            log.warning(f"\"{column}\" is not a series column, type is \"{typ}\" returning \"None\"")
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
            return pd.Series(
                list(self.index), index=self.index, name=column, dtype=object
            )
        typ = self._col_source(column)
        if typ not in self._d:
            log.warning(
                f'No column "{column}" available in store type "{typ}" for get_column_values.'
            )
            return None
        store = self._d[typ]
        if isinstance(store, pd.Series):
            if column not in store.index:
                log.warning(
                    f'No column "{column}" available in singleton store type "{typ}" for get_column_values.'
                )
                return None
            val = store[column]
            return pd.Series([val] * len(self.index), index=self.index, name=column, dtype=object)
        if column not in store.columns:
            log.warning(
                f'No column "{column}" available in store type "{typ}" for get_column_values.'
            )
            return None
        return store[column]
        
    def get_index(self) -> int:
        """
        Get the index that is the focus for the DataFrame.

        :return: The index that is the focus for the DataFrame.
        """
        if hasattr(self, "_index"):
            return self._index
        else:
            return None

    def set_index(self, index : int) -> None:
        """
        Set the index to be the focus for the DataFrame.

        :param index: The index to set.
        :raise KeyError: If the index is not in the DataFrame.
        """
        if index is None:
            log.debug("Setting index to None.")
            self._index = None
            self._invalidate_mapping_cache()
        elif index in self.index:
            log.debug(f"Setting index to \"{index}\".")            
            self._index = index
            self._invalidate_mapping_cache()
                
        else:
            errmsg = f"Index \"{index}\" not found in data"
            log.error(errmsg)
            raise KeyError(errmsg)
 
    def get_compute_index(self, index : pd.Index) -> object:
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
            log.debug("No focused index, returning None for compute.")
            return None
        
        # If focused index isn't in the provided Index, invalid
        if current_index not in index:
            log.debug(f"Focused index \"{current_index}\" not in provided Index, returning None for compute.")
            return None
        
        # If no compute operations defined, no need to run
        if not hasattr(self, 'compute') or self.compute is None:
            log.debug("No compute attribute, returning None for compute.")
            return None
            
        if not hasattr(self.compute, '_computes'):
            log.debug("No _computes attribute, returning None for compute.")
            return None
        
        # Check if _computes is a dict with any non-empty lists
        if isinstance(self.compute._computes, dict):
            has_computes = any(
                isinstance(v, list) and len(v) > 0 
                for v in self.compute._computes.values()
            )
            if not has_computes:
                log.debug("No compute operations defined (all lists empty), returning None for compute.")
                return None
        elif not self.compute._computes:
            log.debug("No compute operations defined, returning None for compute.")
            return None
        
        # Return the focused index as valid for compute
        log.debug(f"Returning focused index \"{current_index}\" as valid for compute.")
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
        if column == "_":
            self._column = "_"
            log.warning(f"Set column to \"_\".")
            return
        if column is None:
            if len(self.columns) == 0:
                self._column = None
                log.warning(f"Set column to \"{self._column}\".")
                return
            errmsg = f"Was asked to set column to None."
            log.warning(errmsg)
            raise KeyError(errmsg)
            # Note column is not being set here.
            return

        if column not in self.columns and column!=self.index.name:
            # In the vrs 0.1.0 this used to warn and run self.add_column(column)
            errmsg = f"Attempting to add column \"{column}\" as a set request has been given to non existent column."
            log.warning(errmsg)
            raise KeyError(errmsg)
        else:
            self._column = column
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
        if column not in self.columns:
            if self.autocache:
                return True
            else:
                return False

        if self._col_source(column) in self.types["input"]:
            return False
        else:
            return True

    def isseries(self, column):
        """
        Is a given column a series column?

        :param column: The column to check.
        :return: True if the column is a series column, False otherwise.
        """
        if self._col_source(column) in self.types["series"]:
            return True
        else:
            return False
        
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
            raise ValueError(f"autocache value must be boolean, set as \"{value}\"")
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
            raise TypeError(f"Interface must be of type Interface or dict. Type provided is \"{type(value)}\"..")
        else:
            self._interface = value
        
    @property
    def mutable(self):
        """
        Is the data structure mutable.

        :return True if the data structure is mutable, False otherwise.
        """
        if self.autocache:
            return True
        for typ in self._d:
            if typ not in self.types["input"]:
                return True
        return False
        
    def _is_singleton_store(self, typ) -> bool:
        """Return True if ``typ`` is backed by a rowless/singleton ``pd.Series``."""
        if typ in self.types["parameters"]:
            return True
        if typ in self._d and isinstance(self._d[typ], pd.Series):
            return True
        return False

    def _col_source(self, column):
        """
        Return the source of a column.

        :param column: The column to check.
        """
        for typ, data in self._d.items():
            if self._is_singleton_store(typ):
                if column in data.index:
                    return typ
            elif column in data.columns:
                return typ
        if self.autocache:
            return "cache"
        else:
            return None

    def isparameter(self, column):
        """
        Test if the column is a given column a parameter (i.e. applicable for all rows)?

        :param column: The column to check.
        :return: True if the column is a parameter, False otherwise.
        """
        if self._col_source(column) in self.types["parameters"]:
            return True
        else:
            return False
        
    def isseries(self, column):
        """
        Test if a given column is a series column (i.e. one where the index can be repeated and have multiple rows associated with it).

        :param column: The column to check.
        :return: True if the column is a series column, False otherwise.
        """
        if self._col_source(column) in self.types["series"]:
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
            log.warning(f"No column selected for selector, setting to \"None\".")
            self._selector = None
        elif column in self.columns:
            if self.isseries(column):
                self._selector = column
                log.debug(f"Column \"{column}\" of CustomDataFrame selected for selection.")
                if self.get_subindex() not in self[column]:
                    log.warning(f"Subindex \"{self.get_subindex()}\" not found in column \"{column}\", resetting to None.")
                    self.set_subindex(None)
                
            else:
                errmsg = f"Column \"{column}\" is not a series column."
                log.error(errmsg)
                raise KeyError(errmsg)
        else:
            raise KeyError("Invalid selector set.")

    def get_subindex(self) -> int:
        """
        Get the subindex that is the focus for the DataFrame.
        The subindex is the index used to disambiguate a series in
        the focus.

        :return: The subindex that is the focus for the DataFrame.
        """
        if self._subindex is None:
            log.debug(f"Subindex is None. Attempt to extract subindex from last row.")
            if self.get_subindices()[-1] is not None:
                self._subindex = self.get_subindices()[-1]
                log.debug(f"Subindex set to \"{self._subindex}\".")
        return self._subindex

    def set_subindex(self, index : int):
        """
        Set the subindex that is the focus for the DataFrame.

        If the subindex is set to None, the last row of the subseries
        is returned. The last row is assumed to be the most recent.

        :param index: The index to set the subindex to.
        :raise KeyError: If the index is not in the DataFrame.

        """
        if index is None:
            self._subindex = None # Will select the last row.
        elif index in self.get_subindices():
            self._subindex = index
        else:
            raise KeyError("Invalid subindex set.")
        
    def get_selectors(self):
        """
        Return valid selectors, these are columns that are present in the type "series"
        :return: The valid selectors.
        """

        # iterate through the colspecs finding columns of type series
        selectors = [
            col
            for typ in self.types["series"]
            for col in self.colspecs.get(typ, [])
        ]
        
        if self._selector is not None and self._selector in selectors:
            # Return selectors with selector at front (to ensure it is default) for widgets)
            selectors.insert(0, selectors.pop(selectors.index(self._selector)))
        return selectors
        
    def get_value(self):
        """
        Get the value that is in the cell defined as focus for the DataFrame.

        :return: The value that is the focus for the DataFrame.
        """
        # Check whether the column is a series column.

        col = self.get_column()
        index = self.get_index()
        if col == self.index.name:
            return index
        log.debug("Getting value for index \"%s\" and column \"%s\"", index, col)
        val = self.at[index, col]
        log.debug("Got value for column \"%s\" type=%s", col, type(val).__name__)
        if val is None:
            return None
        if not isinstance(val, pd.Series):
            return val
        if self.isseries(col):
            # If it is a series column, return the element of val where the self._selector column equals the self._subindex value.
            if self._selector is None:
                errmsg = "Selector not set."
                log.error(errmsg)
                raise KeyError(errmsg)
            if self.get_subindex() is None:
                log.debug(f"Subindex not set, will default to last row.")
                selection = val
            else:
                selection = val[self.at[index, self._selector] == self._subindex]
            if len(selection) > 1:
                log.warning(f"Multiple values found for selector \"{self._selector}\" and subindex \"{self._subindex}\". returning the last.")
            return selection.iloc[-1]
        else:
            errmsg = f"Column \"{col}\" is not a series column and yet the return value from it was a series.."
            log.error(errmsg)
            raise KeyError(errmsg)
        
    def set_value(self, value):
        """
        Set the value that is in the cell defined as focus for the DataFrame.

        :param value: The value to set.
        """
        col = self.get_column()
        index = self.get_index()
        
        if not self.isseries(col):
            typ = self._col_source(col)
            if typ is not None and typ in self._d and isinstance(self._d[typ], pd.Series):
                if not self.ismutable(col):
                    raise KeyError(
                        f"Column \"{col}\" is immutable and cannot be modified."
                    )
                updated = self._d[typ].copy().astype(object)
                updated.at[col] = value
                self._d[typ] = updated
                if col not in self._column_name_map and is_valid_var(col):
                    self.update_name_column_map(name=col, column=col)
            else:
                self.at[index, col] = value
                if col not in self._column_name_map and is_valid_var(col):
                    self.update_name_column_map(name=col, column=col)
                # Keep the sub-DataFrame in sync with the main DataFrame.
                # `self.at` writes to pandas' internal blocks but not to
                # `self._d[typ]` (a separate object created by _distribute_data).
                # Without this, save_flows reads stale values from self._d.
                if typ is not None and typ in self._d and isinstance(self._d[typ], pd.DataFrame):
                    set_value_with_coercion(self._d[typ], index, col, value)
        else:
            if self._selector is None:
                raise ValueError("A set_value() attempted when selector not set for a series column.")
            
            typ = self.get_column_type(col)
            series_df = self._d[typ]

            mask = (series_df.index == index)
            if self._subindex is not None:
                # Find the row(s) that match both the index and subindex
                mask = mask & (series_df[self._selector] == self._subindex)
                
            
            if mask.sum() == 0:
                # If no matching row, create a new one
                log.debug(f"No matching rows found for index \"{index}\" and subindex \"{self._subindex}\" in selector column \"{self._selector}\". Creating a new row.")
                new_row = pd.DataFrame({self._selector: [self._subindex], col: [value]}, index=[index])
                series_df = pd.concat([series_df, new_row])
            elif mask.sum() == 1:
                # If one matching row, update it
                log.debug(f"One matching row found for index \"{index}\" and subindex \"{self._subindex}\" in selector column \"{self._selector}\". Updating it.")
                upcast_string_column(series_df, col)
                series_df.loc[mask, col] = value
            else:
                # If multiple matching rows, update the last row and warn.
                # Use positional indices: a boolean mask keeps the series
                # index, which is not aligned with a RangeIndex under pandas 3.
                positions = np.flatnonzero(np.asarray(mask))
                index_last_val = int(positions[-1])
                log.debug(f"Last position is \"{index_last_val}\".")
                upcast_string_column(series_df, col)
                series_df.iloc[index_last_val, series_df.columns.get_loc(col)] = value
                log.warning(f"Multiple rows found for index \"{index}\" and subindex \"{self._subindex}\" in selector column \"{self._selector}\". Updating only the last occurrence.")

            # Update the data object with the modified data
            self._d[typ] = series_df

        self._invalidate_mapping_cache()
        log.debug(
            "Set value type=%s for index \"%s\", column \"%s\", selector \"%s\", subindex \"%s\"",
            type(value).__name__,
            index,
            col,
            self._selector,
            self._subindex,
        )

    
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
                errmsg = f"Current column \"{current_column}\" not found in any dataframe."
                log.error(errmsg)
                raise ValueError(errmsg)

        if typ in self.types["input"]:
            errmsg = f"Cannot add row to input type \"{typ}\"."
            log.error(errmsg)
            raise ValueError(errmsg)

        df = self._d[typ]

        # Don't allow adding a row if the type is a singleton/parameters store
        if self._is_singleton_store(typ):
            if typ in self.types["parameters"]:
                errmsg = "Cannot add row to parameters type. Use set_value() to modify parameters."
            else:
                errmsg = "Cannot add row to singleton store type. Use set_value() to modify."
            log.error(errmsg)
            raise ValueError(errmsg)

        # Don't allow adding a row if the index already exists and the type is not a series
        if index in df.index and typ not in self.types["series"]:
            errmsg = f"Index \"{index}\" already exists in \"{typ}\"."
            log.error(errmsg)
            raise ValueError(errmsg)

        if typ in self.types["series"]:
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
            
        self._d[typ] = pd.concat([df, new_row])


        log.debug(f"Added new row with index \"{index}\" to \"{typ}\" dataframe.")

    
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
        raise NotImplementedError("This is a base class")

    def drop_column(self, column_name):
        """
        Drop a column from the DataFrame.

        :param column_name: The name of the column to drop.
        :raise NotImplementedError: Indicates the method needs to be implemented in a subclass.
        """
        raise NotImplementedError("This is a base class")

    def filter_rows(self, condition):
        """
        Filter rows based on a specified condition.

        :param condition: The condition to filter rows.
        :raise NotImplementedError: Indicates the method needs to be implemented in a subclass.
        """
        raise NotImplementedError("This is a base class")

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

    def to_pandas(self):
        """
        Convert the custom DataFrame to a Pandas DataFrame.

        :raise NotImplementedError: Indicates the method needs to be implemented in a subclass.
        """
        raise NotImplementedError("This is a base class")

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
    def from_pandas(cls, df : pd.DataFrame, colspecs : dict) -> "CustomDataFrame":
        """
        Create a CustomDataFrame from a pandas DataFrame.

        :param df: DataFrame to create from.
        :param colspecs: dictionary of the column specifications.
        :return: A CustomDataFrame object.
        """
        return cls(
            df,
            colspecs,
        )
    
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
    def _resolve_index_column_name(df, details=None, default="index"):
        """Return the column name to use when materialising the index for write.

        ``save_flows`` / ``to_flow`` concat a Series of index values onto the
        frame before ``write_csv(..., index=False)``. If that Series has
        ``name=None`` (because ``df.index.name`` is unset), pandas labels the
        column ``0``. Reload then fails when the config expects e.g.
        ``index: Name``. Prefer ``df.index.name``, then ``details['index']``
        (str or ``{'name': ...}``), then ``default``.
        """
        name = getattr(df.index, "name", None)
        if name is not None:
            return name
        if details is not None and hasattr(details, "get"):
            idx = details.get("index")
            if isinstance(idx, dict):
                name = access.io.row_number_index_name(details) or idx.get("name")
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
        idx_series = pd.Series(
            list(out.index),
            index=out.index,
            dtype=object if out.empty else None,
        )
        out.insert(0, index_name, idx_series)
        return out

    def to_flow(self, interface):
        """
        Writes the output data to the flows specified in the interface.

        :param interface: Interface object.
        """
        if not isinstance(interface, (dict, Interface)):
            raise ValueError("Interface must be a dictionary or of type Interface.")
        data_written = False
        for typ, details in interface.items():
            if typ in self.types["output"]:
                df = self._d.get(typ)
                if df is not None:
                    try:
                        write_details = dict(details) if isinstance(details, dict) else details
                        write_df = self._write_frame_for_store(typ, df, write_details)
                        
                        access.io.write_data(write_df, write_details)
                        data_written = True
                        log.info(f"Data for type '{typ}' written successfully.")
                    except Exception as e:
                        log.error(f"Error writing data for type '{typ}': {e}")
                else:
                    log.warning(f"No data found for type '{typ}' to write.")
        if self._write_pack_store():
            data_written = True
        if not data_written:
            log.warning(f"No data written, implying no data of type \"output\" found, data in CustomDataFrame are \"{', '.join(self._d)}\".")

    @classmethod
    def compute_from_flow(
        cls,
        interface,
        compute=None,
        compute_cls=None,
        compute_profile=None,
        *,
        candidate_paths=None,
        project_root=None,
    ) -> Compute:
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
        :return: A compute object.
        """
        from .select import resolve_compute_cls

        extra_kwargs: dict[str, Any] = {}
        if candidate_paths is not None:
            extra_kwargs["candidate_paths"] = candidate_paths
        if project_root is not None:
            extra_kwargs["project_root"] = project_root

        if compute is not None:
            if isinstance(compute, Compute):
                return compute
            if isinstance(compute, (dict, Interface)):
                resolved = resolve_compute_cls(
                    compute,
                    compute_cls=compute_cls,
                    compute_profile=compute_profile,
                )
                return resolved.from_flow(
                    compute,
                    compute_profile=compute_profile,
                    **extra_kwargs,
                )
            raise ValueError(
                "compute must be a Compute instance, dict, or Interface."
            )
        if not isinstance(interface, (dict, Interface)):
            raise ValueError("Interface must be a dictionary or of type Interface.")
        resolved = resolve_compute_cls(
            interface,
            compute_cls=compute_cls,
            compute_profile=compute_profile,
        )
        return resolved.from_flow(
            interface,
            compute_profile=compute_profile,
            **extra_kwargs,
        )

    @classmethod
    def from_flow(
        cls,
        interface,
        compute=None,
        compute_cls=None,
        compute_profile=None,
        *,
        candidate_paths=None,
        project_root=None,
    ):
        """
        Construct a CustomDataFrame from a interface object.

        :param interface: Interface object.
        :type interface: lynguine.config.interface.Interface or dict.
        :param compute: Optional Compute instance or compute config (CIP-0007 DI).
        :param compute_cls: Optional Compute subclass when building from interface.
        :param compute_profile: Optional profile override (CIP-0007 Phase 3).
        :param candidate_paths: Operator-supplied candidate paths (CIP-0025).
        :param project_root: Project root confining ``candidate_paths``.
        :return: A CustomDataFrame object.
        """

        # TODO: For input, convert this to a simple "read_data" operation
        # and have the merges handled by read_hstack and
        # read_vstack. Make it illegal to do a read_hstack or
        # read_vstack if it's an output.
        if not isinstance(interface, (dict, Interface)):
            raise ValueError("Interface must be a dictionary or of type Interface.")
        default_joins = "outer"
        selector = None

        from ..access.io_types import load_plugins, plugins_from_mapping

        load_plugins(plugins_from_mapping(interface))
                
        # Initialize compute from the interface so it can be used below.
        compute = cls.compute_from_flow(
            interface,
            compute=compute,
            compute_cls=compute_cls,
            compute_profile=compute_profile,
            candidate_paths=candidate_paths,
            project_root=project_root,
        )
        cdf = cls({}, compute=compute, interface=interface)
        persisted_explode_frames = {}

        found_data = False
        # Parameters load after input in key_order; pre-read them so Access
        # specs can Liquid-template query:/filename:/limit: against knobs.
        liquid_ctx = _parameter_liquid_context(interface)

        # Create a function to determine the processing order
        def key_order(item):
            key, _ = item
            if key in cls.types["input"] and key not in cls.types["parameters"]:
                return 0  # Process first
            elif key in cls.types["input"]:
                return 1  # Process second
            elif key in cls.types["output"] and key not in cls.types["parameters"]:
                return 2  # Process third
            else:
                return 3  # Process last

        # Sort the items based on the key_order function
        sorted_items = sorted(interface.items(), key=key_order)

        def _prepare_flow_item(item):
            """Stamp base_directory / path roots on a flow access item."""
            if isinstance(item, dict):
                if "base_directory" not in item:
                    if "base_directory" in interface:
                        item["base_directory"] = interface["base_directory"]
                    else:
                        errmsg = "Base directory not found in interface or item."
                        log.error(errmsg)
                        raise ValueError(errmsg)
                _stamp_path_roots(item, interface)
            elif isinstance(item, list):
                _stamp_path_roots(item, interface)
            return item

        # Explicit import: access/ has no __init__.py and package init only
        # binds access.io, so access.download is unbound in a fresh process
        # (e.g. the Phase5 server subprocess) unless imported here.
        from ..access.download import materialise as _materialise_remote

        # ods CIP-0003: materialise remotes on non-input slots first so a
        # catalogue under cache: lands before input data_resources expand.
        # Reads still follow key_order (input before empty cache creation).
        for key, item in sorted_items:
            if key not in cls.valid_data_types():
                continue
            if key in cls.types["input"]:
                continue
            item = _prepare_flow_item(item)
            if isinstance(item, (dict, list)):
                _materialise_remote(item, interface)

        for key, item in sorted_items:       
            # Check if the interface key is a valid data key
            if key in cls.valid_data_types(): # input, output, cache, parameters
                if (
                    key not in cls.types["input"]
                    and isinstance(item, dict)
                    and item.get("type") == "csv"
                    and item.get("column_names") is not None
                ):
                    errmsg = (
                        f'column_names describes an input file with no header row, so it '
                        f'cannot be declared on "{key}". Use "columns" there.'
                    )
                    log.error(errmsg)
                    raise ValueError(errmsg)
                if (
                    key not in cls.types["input"]
                    and isinstance(item, dict)
                    and access.io.row_number_index_name(item) is not None
                ):
                    errmsg = (
                        f'A row_number index is generated when input is read, so it cannot '
                        f'be declared on "{key}". Use '
                        f'"index: {access.io.row_number_index_name(item)}" there.'
                    )
                    log.error(errmsg)
                    raise ValueError(errmsg)
                # Augment the item with base_directory if it's not already present
                item = _prepare_flow_item(item)
                log.debug(f"Adding data key \"{key}\" to the CustomDataFrame.")
                if "mapping" in item:
                    mapping = item["mapping"]
                else:
                    mapping = []
                if key in cdf._d and not cdf._d[key].empty:
                    errmsg = f"Attempting to set the \"{key}\" portion of the data frame from flow, but have found one already exists. Current keys are \"{', '.join(cdf._d.keys())}\"."
                    log.error(errmsg)
                    raise ValueError(errmsg)
                found_data = True
                # Pure Access input: expand {{param}} before read_data.
                read_item = item
                if (
                    liquid_ctx
                    and key in cls.types["input"]
                    and key not in cls.types["parameters"]
                    and isinstance(item, dict)
                ):
                    read_item = _liquid_expand_access_details(item, liquid_ctx)
                # CIP-0009: materialise remote: before data_exists / read_data.
                if isinstance(read_item, (dict, list)):
                    _materialise_remote(read_item, interface)
                if key not in cls.types["input"]: # allow creation of non-inputs if they don't exist
                    if isinstance(item, dict):
                        if "select" in item and key not in cls.types["parameters"]:
                            idx_spec = item.get("index")
                            if not isinstance(idx_spec, str) or not idx_spec.strip():
                                raise ValueError(
                                    f"Singleton store '{key}' declaring 'select' must also "
                                    "declare an explicit non-empty string 'index' column name."
                                )
                        is_child_grain_explode = (
                            key in cls.types["output"]
                            and isinstance(item.get("explode"), dict)
                            and not cdf.empty
                        )
                        if is_child_grain_explode:
                            log.debug(
                                f"Skipping read of child-grain explode store '{key}' "
                                f"into parent-grain frame (parent index '{cdf.index.name}'); "
                                "snapshotting persisted output-only columns if store exists."
                            )
                            if access.io.data_exists(item):
                                clean_explode_item = {
                                    k: v
                                    for k, v in item.items()
                                    if k
                                    not in (
                                        "explode",
                                        "pack",
                                        "also_materialize",
                                        "omit_nested_keys",
                                        "columns",
                                        "select_columns",
                                    )
                                }
                                exp_idx = access.io._store_index_name(
                                    item
                                ) or item["explode"].get("index")
                                if exp_idx and "index" not in clean_explode_item:
                                    clean_explode_item["index"] = exp_idx
                                persisted_df, _ = access.io.read_data(clean_explode_item)
                                if (
                                    isinstance(persisted_df, pd.DataFrame)
                                    and not persisted_df.empty
                                ):
                                    if exp_idx and exp_idx in persisted_df.columns:
                                        persisted_df = persisted_df.set_index(
                                            exp_idx, drop=True
                                        )
                                    if not persisted_df.index.is_unique:
                                        persisted_df = persisted_df[
                                            ~persisted_df.index.duplicated(keep="first")
                                        ]
                                    persisted_explode_frames[key] = persisted_df
                            newdf = pd.DataFrame(index=cdf.index, columns=[])
                        elif access.io.data_exists(item):
                            newdf = cdf._finalize_df(*access.io.read_data(item))
                        else:
                            log.info(f"Data for type '{key}' not found, creating new..")
                            if "columns" in item:
                                columns = item["columns"]
                            else:
                                if key in cls.types["cache"]:
                                    columns = interface.get_cache_columns()
                                elif key in cls.types["output"]:
                                    columns = interface.get_output_columns()
                                elif key in cls.types["parameters"]:
                                    columns = []
                                else:
                                    raise ValueError(
                                        f"Unrecognised key type \"{key}\". Valid data types are \"{', '.join(cls.valid_data_types())}\"."
                                    )
                            if key in cls.types["parameters"] or "select" in item:
                                newdf = pd.Series(
                                    {col: None for col in columns},
                                    dtype=object,
                                    name=item.get("select", key),
                                )
                            else:
                                newdf = pd.DataFrame(index=cdf.index, columns=columns)
                                # Creating from cdf.index can leave index.name None
                                # (e.g. empty RangeIndex); name it from the flow
                                # config so save_flows does not write column "0".
                                if newdf.index.name is None and "index" in item:
                                    idx = item["index"]
                                    newdf.index.name = (
                                        idx["name"] if isinstance(idx, dict) else idx
                                    )
                            
                    else:
                        raise ValueError(
                            f"Item data descriptions must be in the form of a dictionary unless they are of type \"input\", when a list is valid and implies an \"hstack\" type is needed. The type of item you have provided for the key \"{key}\" is \"{type(item)}\"."
                        )
                else:
                    if (
                        key in cls.types["parameters"]
                        and isinstance(read_item, dict)
                        and read_item.get("type") == "hstack"
                        and isinstance(read_item.get("specifications"), list)
                        and any(
                            isinstance(s, dict) and "select" in s
                            for s in read_item["specifications"]
                        )
                    ):
                        merged_vals = {}
                        for sub_spec in read_item["specifications"]:
                            if not isinstance(sub_spec, dict):
                                continue
                            sub_copy = dict(sub_spec)
                            if (
                                "base_directory" not in sub_copy
                                and "base_directory" in read_item
                            ):
                                sub_copy["base_directory"] = read_item["base_directory"]
                            _stamp_path_roots(sub_copy, interface)
                            sub_df = cdf._finalize_df(
                                *access.io.read_data(sub_copy), strict_columns=False
                            )
                            if isinstance(sub_df, pd.DataFrame):
                                if "select" in sub_copy and sub_copy["select"] in sub_df.index:
                                    sel_row = sub_df.loc[sub_copy["select"]]
                                    sub_ds = (
                                        sel_row.iloc[-1]
                                        if isinstance(sel_row, pd.DataFrame)
                                        else sel_row
                                    )
                                elif len(sub_df) == 1:
                                    sub_ds = sub_df.iloc[0]
                                else:
                                    continue
                            elif isinstance(sub_df, pd.Series):
                                sub_ds = sub_df
                            else:
                                continue
                            for col_name, col_val in sub_ds.items():
                                if col_name not in merged_vals:
                                    merged_vals[col_name] = col_val
                        if "mapping" in read_item and isinstance(read_item["mapping"], dict):
                            for mname, mcol in read_item["mapping"].items():
                                cdf.update_name_column_map(column=mcol, name=mname)
                        newdf = pd.Series(merged_vals, dtype=object, name=key)
                    else:
                        newdf = cdf._finalize_df(
                            *access.io.read_data(read_item), strict_columns=False
                        )

                is_singleton_spec = key in cls.types["parameters"] or (
                    key not in cls.types["input"]
                    and isinstance(item, dict)
                    and "select" in item
                )
                if is_singleton_spec:
                    log.debug(f"Adding singleton/parameter type with key \"{key}\".")
                    if isinstance(newdf, pd.DataFrame):
                        if isinstance(item, dict) and "select" in item:
                            sel_key = item["select"]
                            log.debug(
                                f"Selecting item with index \"{sel_key}\" for singleton type \"{key}\"."
                            )
                            if sel_key in newdf.index:
                                selected = newdf.loc[sel_key]
                                newds = (
                                    selected.iloc[-1]
                                    if isinstance(selected, pd.DataFrame)
                                    else selected
                                )
                                newdf = newds.copy().astype(object)
                                newdf.name = sel_key
                            else:
                                cols = list(newdf.columns)
                                newdf = pd.Series(
                                    {col: None for col in cols},
                                    dtype=object,
                                    name=sel_key,
                                )
                        elif len(newdf) == 1:
                            log.debug(
                                f"Converting single-row DataFrame to Series for parameter type \"{key}\"."
                            )
                            newdf = newdf.iloc[0]
                    if (
                        isinstance(newdf, pd.Series)
                        and isinstance(item, dict)
                        and "columns" in item
                    ):
                        missing_cols = [c for c in item["columns"] if c not in newdf.index]
                        if missing_cols:
                            newdf = newdf.copy().astype(object)
                            for col in missing_cols:
                                newdf.at[col] = None

                if key not in cls.types["series"] and not isinstance(newdf, pd.Series):
                    # Remove duplicates in newdf index
                    if not newdf.index.is_unique:
                        if newdf.index.isna().all():
                            # Usually "index" was also listed in "columns", so a
                            # column missing from the source was added empty.
                            errmsg = (
                                f'Index column "{newdf.index.name}" for "{key}" has no '
                                "values. Check that the source has a column with this name."
                            )
                            log.error(errmsg)
                            raise ValueError(errmsg)
                        log.warning(
                            f'Removing rows from "{key}". '
                            f"{access.io.describe_duplicate_index(newdf.index, newdf.index.name)} "
                            'Set "on_duplicate_index: raise" to stop instead.'
                        )
                        newdf = newdf[~newdf.index.duplicated(keep="first")]
                        
                if cdf.empty:
                    log.debug(f"Creating new CustomDataFrame in from_flow from key \"{key}\".")
                    compute = cdf.compute
                    if isinstance(newdf, pd.DataFrame):
                        cdf = cls(
                            data=newdf,
                            colspecs={key: list(newdf.columns)},
                            selector=selector,
                            interface=interface
                        )
                    elif isinstance(newdf, pd.Series):
                        cdf = cls(
                            data=newdf,
                            colspecs={key: list(newdf.index)},
                            selector=selector,
                            interface=interface
                        )
                    else:
                        errmsg = f"Something has gone wrong, the data type of the new data frame is \"{type(newdf)} whereas we expect either pd.DataFrame or pd.Series\"."
                        log.error(errmsg)
                        raise ValueError(errmsg)
                    
                    cdf.compute = compute
                else:
                    log.debug(f"Adding key \"{key}\" to CustomDataFrame.")
                    cdf._d[key] = newdf
                    if isinstance(newdf, pd.DataFrame):
                        cdf._colspecs[key] = list(newdf.columns)
                    elif isinstance(newdf, pd.Series):
                        cdf._colspecs[key] = list(newdf.index)
                    
                if isinstance(mapping, dict):
                    mapping = [mapping]
                               
                for mapp in mapping:
                    for name, column in mapp.items():
                        if column in cdf._d[key]:
                            cdf.update_name_column_map(name, column)
                cdf._augment_column_names(cdf._d[key])
                
        if not found_data:
            errmsg = f'No valid data found in interface. Data fields must be one of "{", ".join(cls.valid_data_types())}"'
            log.error(errmsg)
            raise ValueError(errmsg)
        else:
            cdf.interface = interface
            cdf._persisted_explode_frames = persisted_explode_frames

        if "series" in interface:
            if "selector" in interface["series"]:
                cdf.set_selector(interface["series"]["selector"])
                log.debug(f"Setting selector to \"{selector}\" for series type.")
        return cdf

    def _create_new_data_frame(self, item : dict, key : str) -> pd.DataFrame:
        """
        Create a new data frame from an interface specification.

        :param item: The interface to create the data frame from.
        :type item:  lynguine.config.interface.Interface or dict.
        :return: a pd.DataFrame object.
        """

        if "columns" in item:
            columns = item["columns"]
        else:
            if key in self.types["cache"]:
                columns = item.get_cache_columns()
            # TK Need to deal with series here?
            elif key in self.types["output"]:
                columns = item.get_output_columns()
            else:
                raise ValueError(
                    f"Unrecognised key type \"{key}\". Valid data types are \"{', '.join(type(self).valid_data_types())}\"."
                                    )
        return pd.DataFrame(index=self.index, columns=columns)
    
    def augment_with_df(self, df : pd.DataFrame, colspecs : dict) -> None:
        """
        This method is used to augment the CustomDataFrame with a new DataFrame.

        :param df: The DataFrame to augment with.
        :param colspecs: The colspecs to use.
        :return: None
        """
        
        # Ensure none of these columns are present already.
        for typ, cols in colspecs.items():
            for col in cols:
                if col in self.columns:
                    errmsg = f"Column \"{col}\" was provided to augment the CustomDataFrame but already exists in the CustomDataFrame."
                    log.error(errmsg)
                    raise ValueError(errmsg)
                
        for typ, cols in colspecs.items():
            if typ in self.types["parameters"]:
                # Check each element in each column is identical
                for col in cols:
                    if not all(df[col].iloc[0] == df[col].iloc[1:]):
                        errmsg = f"Column \"{col}\" in \"{typ}\" is specified as a parameters type but the rows of the column are not identical."
                        log.error(errmsg)
                        raise ValueError(errmsg)
                    
            if typ not in self._d:
                if typ in self.types["parameters"]:
                    self._d[typ] = pd.Series(index=pd.Index(cols), data=df[cols].iloc[0])    
                else: 
                    self._d[typ] = df[cols]
                self._colspecs[typ] = cols
            else:   
                if typ in self.types["parameters"]:
                    if not isinstance(self._d[typ], pd.Series): # parameters type
                        errmsg = f"The data type of the \"{typ}\" portion of the data frame is \"{type(self._d[typ])}\" whereas we expect a pd.Series. as it's representing parameters."
                        log.error(errmsg)
                        raise ValueError(errmsg)
                    sds = pd.Series(index=pd.Index(cols), data=df[cols].iloc[0])
                    # Concatenate the series
                    self._d[typ] = pd.concat([self._d[typ], sds], axis=0)
                elif typ in self.types["series"]:
                    sdf = df[cols]
                    self._d[typ] = pd.concat([self._d[typ], sdf], axis=1)
                else:
                    sdf = df[cols]
                    if sdf.index.is_unique:
                        self._d[typ] = pd.concat([self._d[typ], sdf], axis=1)
                    else: 
                        # Check if elements with the same index are identical
                        duplicated = sdf[sdf.index.duplicated(keep=False)]
                        for index, group in duplicated.groupby(level=0):
                            if len(group.drop_duplicates()) > 1:
                                errmsg = f"Columns {cols} in \"{typ}\" have duplicate index \"{index}\" with non-identical rows."
                                log.error(errmsg)
                                raise ValueError(errmsg)
                        # Resolve duplicates
                        sdf = sdf[~sdf.index.duplicated(keep="first")]
                        self._d[typ] = pd.concat([self._d[typ], sdf], axis=1)
                
                    
                # Update the current list of columns with cols.
                self._colspecs[typ] += cols

        
    def _pack_details(self):
        """Top-level ``pack:`` store is write-only; stamp path roots for CIP-000A."""
        if not isinstance(self.interface, (dict, Interface)):
            return None
        if "pack" not in self.interface:
            return None
        details = self.interface["pack"]
        if not isinstance(details, dict):
            raise ValueError("Top-level pack store must be a mapping.")
        details = dict(details)
        if "base_directory" not in details and "base_directory" in self.interface:
            details["base_directory"] = self.interface["base_directory"]
        _stamp_path_roots(details, self.interface)
        return details

    def _join_partitions(self, types) -> pd.DataFrame:
        """Outer-join row-aligned partitions, first flow wins duplicate columns."""
        parts = []
        seen = []
        skip = set(self.types["series"]) | set(self.types["parameters"])
        for typ in types:
            if typ in skip or typ not in self._d:
                continue
            df = self._d[typ]
            if not isinstance(df, pd.DataFrame) or df.empty:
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
        return self._join_partitions(
            ("input", "data", "cache", "output", "writedata")
        )

    def _explode_source_frame(self) -> pd.DataFrame:
        """Chunk-grain table for ``output.explode`` (not already-tall output).

        After a previous Save, ``output`` is the exploded phrase table with a
        different index. Joining it onto chunks before explode mixes grains
        and hangs Save.
        """
        return self._join_partitions(("input", "data", "cache"))

    def _parameter_series_for_write(self, series, details):
        """Build write DataFrame for a singleton/parameters Series.

        When ``details`` declares ``select`` and the backing store already exists
        on disk, update (or append) only the selected row while preserving any
        sibling rows and columns.
        """
        idx_col = access.io._store_index_name(details) or "index"
        idx_val = None
        if isinstance(details, dict):
            idx_val = details.get("select")
        if idx_val is None:
            idx_val = series.name if getattr(series, "name", None) is not None else "default"
        row = {}
        for key, val in series.items():
            if is_missing_store_value(val):
                row[key] = None
            else:
                row[key] = val

        if (
            isinstance(details, dict)
            and "select" in details
            and "type" in details
            and ("filename" in details or "glob" in details)
        ):
            read_details = {
                k: v
                for k, v in details.items()
                if k
                not in (
                    "select",
                    "columns",
                    "select_columns",
                    "keep_nulls",
                    "also_materialize",
                    "explode",
                    "pack",
                    "omit_nested_keys",
                )
            }
            if (
                "base_directory" not in read_details
                and hasattr(self.interface, "get")
                and self.interface.get("base_directory")
            ):
                read_details["base_directory"] = self.interface["base_directory"]
            if isinstance(self.interface, Interface):
                _stamp_path_roots(read_details, self.interface)
            if access.io.data_exists(read_details):
                existing_df, _ = access.io.read_data(read_details)
                if isinstance(existing_df, pd.DataFrame) and not existing_df.empty:
                    if idx_col in existing_df.columns:
                        existing_df = existing_df.set_index(idx_col, drop=True)
                    else:
                        existing_df = existing_df.copy()
                        existing_df.index.name = idx_col
                    existing_df = existing_df.astype(object).map(
                        lambda v: None if is_missing_store_value(v) else v
                    )
                    for col in row:
                        if col not in existing_df.columns:
                            existing_df[col] = None
                    matches = [
                        i for i, key in enumerate(existing_df.index) if key == idx_val
                    ]
                    if matches:
                        if len(matches) > 1:
                            drop_pos = set(matches[:-1])
                            keep_pos = [
                                i
                                for i in range(len(existing_df))
                                if i not in drop_pos
                            ]
                            existing_df = existing_df.iloc[keep_pos].copy()
                        pos = [
                            i
                            for i, key in enumerate(existing_df.index)
                            if key == idx_val
                        ][-1]
                        for col, val in row.items():
                            col_pos = existing_df.columns.get_loc(col)
                            existing_df.iat[pos, col_pos] = val
                    else:
                        new_row = pd.DataFrame(
                            [{c: None for c in existing_df.columns}],
                            index=pd.Index([idx_val], name=idx_col),
                            dtype=object,
                        )
                        for col, val in row.items():
                            new_row.iat[0, new_row.columns.get_loc(col)] = val
                        existing_df = pd.concat([existing_df, new_row], axis=0)
                        existing_df.index.name = idx_col
                    existing_df.insert(
                        0,
                        idx_col,
                        pd.Series(
                            list(existing_df.index),
                            index=existing_df.index,
                            dtype=object,
                        ),
                    )
                    return existing_df

        out = pd.DataFrame([row], index=pd.Index([idx_val], name=idx_col))
        if idx_col not in out.columns:
            out.insert(0, idx_col, idx_val)
        return out

    def _merge_output_columns(
        self, tall: pd.DataFrame, typ: str = "output"
    ) -> pd.DataFrame:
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
        persisted = getattr(self, "_persisted_explode_frames", None)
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
            src_df = src.to_pandas() if hasattr(src, "to_pandas") else src
            if not isinstance(src_df, pd.DataFrame) or src_df.empty:
                continue
            extra = [c for c in src_df.columns if c not in base_cols]
            if not extra:
                continue
            aligned = src_df.reindex(tall.index)
            for col in extra:
                series = aligned[col]
                valid_mask = series.map(
                    lambda v: not access.io._is_missing_cell(v)
                )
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
        output_details = self.interface.get("output")
        if not isinstance(output_details, dict) or "explode" not in output_details:
            return frame
        return self._explode_for_pack(
            frame,
            output_details["explode"],
            index=access.io._store_index_name(output_details),
        )

    def _explode_for_pack(self, frame, spec, index=None):
        """Explode *frame* with *spec* into the tall rows a pack reads."""
        if not isinstance(spec, dict) or "field" not in spec:
            raise ValueError('explode must be a mapping with "field".')
        if frame is None or (isinstance(frame, pd.DataFrame) and frame.empty):
            return pd.DataFrame()
        work = frame.to_pandas() if hasattr(frame, "to_pandas") else frame
        field = spec["field"]
        if not any(f in work.columns for f in access.io.explode_fields(spec)):
            log.warning(
                f'pack explode field "{field}" is not on the parent grain '
                f"(have {list(work.columns)}); writing an empty pack."
            )
            return pd.DataFrame()
        tall = access.io.explode_from_spec(
            work,
            spec,
            index=index or spec.get("index"),
            apply_drop_incomplete=False,
        )
        return self._merge_output_columns(tall)

    def _write_frame_for_store(self, typ, df, details):
        """Parent-grain frame when the store explodes or packs; else *df*."""
        if isinstance(details, dict) and "explode" in details:
            combined = self._explode_source_frame()
            if not combined.empty:
                df = combined
            spec = details.get("explode")
            fields = access.io.explode_fields(spec)
            work = df.to_pandas() if hasattr(df, "to_pandas") else df
            if (
                fields
                and isinstance(work, pd.DataFrame)
                and any(f in work.columns for f in fields)
            ):
                df = access.io.explode_from_spec(
                    work,
                    spec,
                    index=access.io._store_index_name(details) or spec.get("index"),
                    apply_drop_incomplete=False,
                )
                df = self._merge_output_columns(df, typ=typ)
                if spec.get("drop_incomplete") and not df.empty:
                    inc_col = spec.get("incomplete_field", "embedding")
                    if inc_col not in df.columns:
                        df = df.iloc[0:0]
                    else:
                        keep_mask = df[inc_col].map(
                            lambda v: not access.io._is_missing_cell(v)
                        )
                        df = df.loc[keep_mask]
                details.pop("explode", None)
        elif isinstance(details, dict) and "pack" in details:
            combined = self._parent_grain_frame()
            if not combined.empty:
                df = combined
        return self._dataframe_for_output_write(df, details)

    def _pack_has_complete_rows(self, frame, spec) -> bool:
        """True when at least one row has the pack incomplete_field (embedding)."""
        if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
            return False
        check = spec.get("incomplete_field", "embedding")
        columns = spec.get("columns") or {}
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
        spec = details.get("pack")
        if not isinstance(spec, dict):
            raise ValueError(
                'Top-level pack store must include a nested pack: mapping (columns, ...).'
            )
        explode_spec = details.pop("explode", None)
        source_key = details.get("source")
        if source_key is not None and explode_spec is not None:
            raise ValueError('pack store takes "source" or "explode", not both.')
        if explode_spec is not None:
            frame = self._explode_for_pack(self._parent_grain_frame(), explode_spec)
        elif source_key is not None:
            if source_key not in self._d:
                raise ValueError(
                    f'pack source "{source_key}" is not loaded '
                    f'(have {list(self._d.keys())}).'
                )
            frame = self._d[source_key]
        else:
            frame = self._explode_output_for_pack(self._explode_source_frame())
        if frame is None:
            frame = pd.DataFrame()
        if (
            spec.get("drop_incomplete")
            and not self._pack_has_complete_rows(frame, spec)
            and access.io.data_exists(details)
        ):
            log.info(
                "Skipping pack write: no complete rows; keeping existing pack."
            )
            return True
        log.info(
            'Saving packed store'
            + (f' from "{source_key}"' if source_key else " from parent grain")
        )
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
        spec = parent_details.get("also_materialize")
        if not isinstance(spec, dict):
            return
        columns = spec.get("columns")
        if not isinstance(columns, list) or not columns:
            raise ValueError(
                'also_materialize requires a non-empty "columns" list.'
            )
        combined = self._join_partitions(
            ("output", "writedata", "cache", "input", "data")
        )
        if combined.empty:
            log.warning("also_materialize: nothing to write (empty join).")
            return
        missing = [c for c in columns if c not in combined.columns]
        if missing:
            log.warning(
                "also_materialize: skipping missing columns "
                f"{missing}; have {list(combined.columns)}"
            )
        keep = [c for c in columns if c in combined.columns]
        if not keep:
            raise ValueError(
                "also_materialize columns none present on joined frame."
            )
        write_df = combined.loc[:, keep].copy()
        details = dict(spec)
        # Inherit path jail / base from the parent store or interface.
        base = (
            details.get("base_directory")
            or parent_details.get("base_directory")
            or (
                self.interface.get("base_directory")
                if hasattr(self.interface, "get")
                else None
            )
        )
        if base:
            details["base_directory"] = base
        if isinstance(self.interface, Interface):
            _stamp_path_roots(details, self.interface)
        details.pop("also_materialize", None)
        write_df = self._dataframe_for_output_write(write_df, details)
        # Ensure the destination directory exists (corpus/ may be new).
        sub = details.get("directory") or "."
        Path(details.get("base_directory") or ".", sub).mkdir(
            parents=True, exist_ok=True
        )
        log.info(
            "Saving also_materialize snapshot "
            f"({details.get('directory', '.')}/{details.get('filename', '')})"
        )
        access.io.write_data(write_df, details)

    def _save_flow_types(
        self,
        candidate_types,
        *,
        write_pack: bool = True,
        write_also_materialize: bool = True,
    ):
        """Persist the selected non-input flow partitions to their configured stores."""
        write_types = []
        seen = set()
        for typ in candidate_types:
            if typ in seen:
                continue
            seen.add(typ)
            write_types.append(typ)
        for typ in write_types:
            if typ in self.types["input"]:
                continue
            if typ not in self._d or typ not in self.interface:
                continue
            df = self._d[typ]
            details = self.interface[typ]
            if details is None:
                continue
            if isinstance(details, dict):
                details = dict(details)
                if (
                    "base_directory" not in details
                    and hasattr(self.interface, "get")
                    and self.interface.get("base_directory")
                ):
                    details["base_directory"] = self.interface["base_directory"]
                if isinstance(self.interface, Interface):
                    _stamp_path_roots(details, self.interface)
            explode_spec = (
                dict(details["explode"])
                if isinstance(details, dict) and isinstance(details.get("explode"), dict)
                else None
            )
            if isinstance(df, pd.Series):
                write_df = self._parameter_series_for_write(df, details)
                details["keep_nulls"] = True
            else:
                write_df = self._write_frame_for_store(typ, df, details)
                if (
                    explode_spec is not None
                    and explode_spec.get("drop_incomplete")
                    and isinstance(write_df, pd.DataFrame)
                    and write_df.empty
                    and access.io.data_exists(details)
                ):
                    log.info(
                        f"Skipping explode write for '{typ}': no complete rows; "
                        "keeping existing store."
                    )
                    continue
            store = (
                str(Path(str(details.get("directory", ""))) / str(details["filename"]))
                if isinstance(details, dict) and details.get("filename")
                else ""
            )
            log.info(f"Saving data for flow type '{typ}' to '{store}'")
            # Side-car snapshots use the full parent mapping (including
            # also_materialize); strip it from the primary write.
            also_spec = None
            if isinstance(details, dict) and "also_materialize" in details:
                also_spec = details.pop("also_materialize")
            access.io.write_data(write_df, details)
            log.info(f"Saved data for flow type '{typ}' to '{store}'")
            if explode_spec is not None and isinstance(write_df, pd.DataFrame):
                exp_idx = access.io._store_index_name(details) or explode_spec.get("index")
                snap = write_df.copy()
                if exp_idx and exp_idx in snap.columns:
                    snap = snap.set_index(exp_idx, drop=True)
                if not hasattr(self, "_persisted_explode_frames") or not isinstance(
                    self._persisted_explode_frames, dict
                ):
                    self._persisted_explode_frames = {}
                self._persisted_explode_frames[typ] = snap
            if write_also_materialize and also_spec is not None:
                parent = dict(details)
                parent["also_materialize"] = also_spec
                self._write_also_materialize(parent)
        if write_pack:
            self._write_pack_store()

    def save_flows(self):
        """
        Save output, cache, and parameter stores, then the pack store.
        """
        self._save_flow_types(
            list(self.types["output"])
            + list(self.types["cache"])
            + list(self.types["parameters"]),
            write_pack=True,
            write_also_materialize=True,
        )

    def save_cache_flows(self):
        """
        Save only cache partitions without writing output, parameters, or pack stores.
        """
        self._save_flow_types(
            list(self.types["cache"]),
            write_pack=False,
            write_also_materialize=False,
        )
    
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
        df = self.to_pandas().sort_values(
            *args,
            inplace=False,
            **kwargs,
        )
        if inplace:
            self._distribute_data(df)
        else:
            return self.__class__(
                df,
                colspecs=self.colspecs,
                index=self.get_index(),
                column=self.get_column(),
                selector=self.get_selector(),
            )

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
            return self.__class__(
                df,
                colspecs=self.colspecs,
                index=self.get_index(),
                column=self.get_column(),
                selector=self.get_selector(),
            )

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
            return self.__class__(
                data=pd.DataFrame(array, index=self.index, columns=self.columns),
            )
        elif len(array.shape) == 1:
            # Single dimensional array (e.g. [1, 2, 3])
            return self.__class__(
                data=pd.DataFrame(array, index=self.index, columns=[self.get_column()]),
            )
        elif array.ndim == 2 and array.shape[0] == 1:
            # Two-dimensional array but with a single row (e.g. [[1, 2, 3]])
            if array.shape[1] != len(self.columns):
                raise ValueError(
                    "NumPy array width doesn't match CustomDataFrame array width."
                )
            return self.__class__(
                data=pd.DataFrame(
                    array,
                    index=[self.get_index()],
                    columns=self.columns,
                ),
            )
        elif array.ndim == 2 and array.shape[1] == 1:
            # Two-dimensional array but with a single column (e.g. [[1], [2], [3]])
            if array.shape[0] != len(self.index):
                raise ValueError(
                    "NumPy array depth doesn't match CustomDataFrame array depth."
                )
            return self.__class__(
                data=pd.DataFrame(
                    array,
                    index=self.index,
                    columns=pd.Index([self.get_column()]),
                ),
            )
        else:
            # Incompatible array shape
            raise ValueError(
                "NumPy array shape is not compatible with CustomDataFrame."
            )

    # Mathematical operations
    def sum(self, axis=0):
        if axis == 0:
            column = self.get_column()
            colspecs = {"parameter_cache": list(self.columns)}
        else:
            column = self.get_index()
            colspecs = {"parameter_cache": list(self.index)}

        return self.__class__(
            data=self.to_pandas().sum(axis),
            colspecs=colspecs,
            column=column,
        )

    def mean(self, axis=0):
        if axis == 0:
            column = self.get_column()
            colspecs = {"parameter_cache": list(self.columns)}
        else:
            column = self.get_index()
            colspecs = {"parameter_cache": list(self.index)}
        return self.__class__(
            data=self.to_pandas().mean(axis),
            colspecs=colspecs,
            column=column,
        )

    def add(self, other):
        other = self.convert(other)
        if isinstance(other, self.__class__):
            data=self.to_pandas().add(other.to_pandas())
        else:
            data=self.to_pandas().add(other)
        return self.__class__(
            data=data,
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    def subtract(self, other):
        other = self.convert(other)
        if isinstance(other, self.__class__):
            data=self.to_pandas().subtract(other.to_pandas())
        else:
            data=self.to_pandas().subtract(other)
        return self.__class__(
            data=data,
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    def multiply(self, other):
        other = self.convert(other)
        if isinstance(other, self.__class__):
            data=self.to_pandas().multiply(other.to_pandas())
        else:
            data=self.to_pandas().multiply(other)
        return self.__class__(
            data=self.to_pandas().multiply(other.to_pandas()),
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    def equals(self, other):
        other = self.convert(other)
        return self.to_pandas().equals(other.to_pandas())

    def transpose(self):
        return self.__class__(
            self.to_pandas().transpose(),
            index=self.get_column(),
            column=self.get_index(),
            selector=None,
            colspecs="cache",
        )

    def dot(self, other):
        other = self.convert(other)
        return self.__class__(
            self.dot(self.to_pandas(), other.to_pandas()),
            colspecs="cache",
        )

    def isna(self):
        return self.__class__(
            data=self.to_pandas().isna(),
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    def isnull(self):
        return self.isna()

    def notna(self):
        return ~self.isna()

    def fillna(self, *args, **kwargs):
        return self.__class__(
            data=self.to_pandas().fillna(*args, **kwargs),
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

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

        return self.__class__(
            data=vals,
            colspecs=self._colspecs,
            index=ind,
            column=col,
            selector=sel,
        )

    def drop_duplicates(self, *args, **kwargs):
        vals = self.to_pandas().drop_duplicates(*args, **kwargs)
        if self.get_index() not in vals.index:
            index = None
        else:
            index = self.get_index()
        return self.__class__(
            data=vals,
            colspecs=self._colspecs,
            index=index,
            column=self.get_column(),
            selector=self.get_selector(),
        )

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
        return self.__class__(
            data=self.to_pandas().pivot_table(*args, **kwargs),
        )

    def _apply_operator(self, other, operator):
        """
        Apply a specified operator to the DataFrame.

        :param other: The right-hand operand.
        :param operator: The operator function to apply.
        :return: A new instance of CustomDataFrame after applying the operator.
        """
        method = getattr(self.to_pandas(), operator)

        # deal with pandas translation of single row on right to a series.
        if isinstance(other, CustomDataFrame):
            right = other.to_pandas()
        else:
            right = other

        return self.__class__(
            data=method(right),
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    @property
    def dtypes(self) -> pd.Series:
        """
        Property to return the data types of the columns across all sub-DataFrames.
        :return: A Series containing the data types of the columns.
        """
        all_dtypes = {}
        for df_name, df in self._d.items():
            if self._is_singleton_store(df_name):
                # the data should be a series
                for col in df.index:
                    all_dtypes[col] = df.dtype
            else:
                for col in df.dtypes.index:
                    all_dtypes[col] = df.dtypes[col]
        return pd.Series(all_dtypes)
    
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
        return len(self.index), len(self.columns)

    @property
    def columns(self):
        """
        Return the column labels of the DataFrame.

        :return: Index object containing the column labels.
        """
        columns = []
        for typ, data in self._d.items():
            if self._is_singleton_store(typ):
                columns += list(data.index)
            else:
                columns += list(data.columns)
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
            if typ in self.types["input"] and not self._is_singleton_store(typ):
                return data.index

        for typ, data in self._d.items():
            if typ in self.types["output"] and not self._is_singleton_store(typ) and typ not in self.types["series"]:
                return data.index

        for typ, data in self._d.items():
            if typ in self.types["cache"] and not self._is_singleton_store(typ) and typ not in self.types["series"]:
                return data.index

        for typ, data in self._d.items():
            if typ in self.types["output"] and typ in self.types["series"]:
                return pd.Index(set(list(data.index)), name=data.index.name)

        for typ, data in self._d.items():
            if typ in self.types["cache"] and typ in self.types["series"]:
                return pd.Index(set(list(data.index)), name=data.index.name)

        for typ, data in self._d.items():
            if self.types["parameters"]:
                return pd.Index([0])

        return pd.Index([])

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
        return self.__class__(
            data=~self.to_pandas(),
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    def __neg__(self):
        """
        Overload the unary negation ('-') operator.

        :return: The result of negating the CustomDataFrame.
        """
        return self.__class__(
            data=-self.to_pandas(),
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    def __truediv__(self, other):
        """
        Overload the true division ('/') operator.

        :param other: The right-hand operand for division.
        :return: The result of true division of the CustomDataFrame by other.
        """
        other = self.convert(other)
        return self.__class__(
            data=self.to_pandas() / other.to_pandas(),
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    def __floordiv__(self, other):
        """
        Overload the floor division ('//') operator.

        :param other: The right-hand operand for floor division.
        :return: A new instance of CustomDataFrame after floor division.
        """
        other = self.convert(other)
        return self.__class__(
            data=self.to_pandas() // other.to_pandas(),
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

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
        return self.__class__(
            data=self.to_pandas() ** exponent,
            colspecs=self._colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

    def __eq__(self, other):
        """
        Overload the equality ('==') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the equality comparison.
        """
        return self._apply_operator(other, "__eq__")

    def __gt__(self, other):
        """
        Overload the greater than ('>') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the greater than comparison.
        """
        return self._apply_operator(other, "__gt__")

    def __lt__(self, other):
        """
        Overload the less than ('<') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the less than comparison.
        """
        return self._apply_operator(other, "__lt__")

    def __ge__(self, other):
        """
        Overload the greater than or equal to ('>=') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the greater than or equal to comparison.
        """
        return self._apply_operator(other, "__ge__")

    def __le__(self, other):
        """
        Overload the less than or equal to ('<=') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the less than or equal to comparison.
        """
        return self._apply_operator(other, "__le__")

    def __ne__(self, other):
        """
        Overload the not equal ('!=') operator.

        :param other: The right-hand operand for comparison.
        :return: The result of the not equal comparison.
        """
        return self._apply_operator(other, "__ne__")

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
        if isinstance(key, CustomDataFrame):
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
            colspecs = {"cache": list(df.columns)}
            return self.__class__(
                data=df,
                colspecs=colspecs,
            )

    def __setitem__(self, key, value) -> None:
        """
        Set item in the CustomDataFrame.

        :param key: The key or slice to access elements of the DataFrame.
        :param value: The value to assign to the DataFrame.
        """
        if isinstance(key, list):
            for k in key:
                if hasattr(value, "__getitem__") and k in value:
                    self.__setitem__(k, value[k])
                else:
                    self.__setitem__(k, value)
        else:
            # Check if key refers to a single column or more than one
            if key in self.columns:
                if key not in self.get_series_columns() and isinstance(value, pd.Series) and not value.index.is_unique:
                    errmsg = f"Error: Index is not unique for value assigned to column \"{key}\" and \"{key}\" is not a \"series\" type."
                    log.error(errmsg)
                    raise ValueError(errmsg)
                else:
                    target_typ = self.get_column_type(key)
                    if isinstance(self._d[target_typ], pd.Series):
                        self._d[target_typ].at[key] = value
                    else:
                        self._d[target_typ][key] = value
            else:
                if isinstance(value, pd.Series) and not value.index.is_unique:
                    if "cacheseries" not in self._colspecs:
                        self._colspecs["cacheseries"] = []
                        self._d["cacheseries"] = value.to_frame().T
                    else:
                        self._d["cacheseries"][key] = value                    
                        
                    self._colspecs["cacheseries"].append(key)
                else:
                    if "cache" not in self._colspecs:
                        self._colspecs["cache"] = []
                        has_tall_cache_spec = (
                            isinstance(self.interface, (dict, Interface))
                            and isinstance(self.interface.get("cache"), dict)
                            and "select" not in self.interface["cache"]
                        )
                        if self._is_singleton_store("output") and not has_tall_cache_spec:
                            self._d["cache"] = pd.Series(
                                dtype=object, name=self._d["output"].name
                            )
                        else:
                            self._d["cache"] = pd.DataFrame(index=self.index)

                    self._colspecs["cache"].append(key)
                    if isinstance(self._d["cache"], pd.Series):
                        self._d["cache"].loc[key] = value
                    else:
                        self._d["cache"][key] = value
                

    def __iter__(self):
        for column in self.columns:
            yield column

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
                if (
                    col in self.columns
                    and col not in on
                    and (col + left_suffix) in merged_df.columns
                    and (col + left_suffix) not in allocated
                ):
                    updated.append(col + left_suffix)
                    allocated.append(col + left_suffix)
                elif (
                    col in right.columns
                    and col not in on
                    and (col + right_suffix) in merged_df.columns
                    and (col + right_suffix) not in allocated
                ):
                    updated.append(col + right_suffix)
                    allocated.append(col + right_suffix)
                else:
                    updated.append(col)
                    allocated.append(col)
            updated_colspecs[ctype] = updated

        # Remove any columns that are not in the merged DataFrame
        for ctype in updated_colspecs:
            updated_colspecs[ctype] = [
                col for col in updated_colspecs[ctype] if col in merged_df.columns
            ]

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
        return self.__class__(
            data=result,
            colspecs=new_colspecs,
            index=self.get_index(),
            column=self.get_column(),
            selector=self.get_selector(),
        )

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

    def merge(
        self,
        right,
        how="inner",
        on=None,
        left_on=None,
        right_on=None,
        suffixes=("_x", "_y"),
        *args,
        **kwargs,
    ):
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
        merged_df = pd.merge(
            self.to_pandas(),
            right.to_pandas() if isinstance(right, CustomDataFrame) else right,
            how=how,
            on=on,
            left_on=left_on,
            right_on=right_on,
            suffixes=suffixes,
            *args,
            **kwargs,
        )

        # Update colspecs
        colspecs = self._update_colspecs_after_merge(
            right, merged_df, on=on, suffixes=suffixes
        )

        return self.__class__(merged_df, colspecs=colspecs)

    def join(
            self,
            other,
            on=None,
            how="left",
            lsuffix='',
            rsuffix='',
            sort=False,
            validate=None,
            *args,
            **kwargs,
            ):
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
        join_df = self.to_pandas().join(
            other=other.to_pandas() if isinstance(other, CustomDataFrame) else other,
            on=on,
            how=how,
            lsuffix=lsuffix,
            rsuffix=rsuffix,
            sort=sort,
            validate=validate,
            *args,
            **kwargs,
        )

        # Update colspecs
        colspecs = self._update_colspecs_after_merge(
            other, join_df, on=on, suffixes=(lsuffix, rsuffix),
        )

        return self.__class__(join_df, colspecs=colspecs)

    def _extract_compute(self, interface : Interface) -> Compute:
        """
        Extract the compute object.

        :param interface: The interface to the compute object.
        :type interface: lynguine.config.interface.Interface or dict
        :returns: The compute object.
        """
        raise NotImplementedError("This is a base class")
                            
    def _finalize_df(self, data, interface):
        """
        This function is used to attend to any modifications in the details dict to finalize the data frame. It fixes up the index, adds columns, sets the right data type etc.

        """

        raise NotImplementedError("This is a base class")
    
class CustomDataFrame(DataObject):
    """
    Enhanced DataFrame for data-oriented architecture with typed column specifications.
    
    CustomDataFrame extends the DataObject base class to provide flow-based data processing
    with strongly-typed column specifications. It manages data across different types
    (input, output, cache, parameters, series) and supports dynamic column creation,
    mapping management, and compute operations.
    
    Column Specification Types:
        - **input**: Immutable data (read-only)
        - **output**: Mutable data written to files
        - **cache**: Mutable temporary data for intermediate calculations
        - **parameters**: Global values without index
        - **series**: Data with multiple rows per index value
    
    Examples:
        Basic usage with dynamic column creation:
        
        >>> import pandas as pd
        >>> from lynguine.assess.data import CustomDataFrame
        >>> 
        >>> # Create a dataframe
        >>> df = CustomDataFrame(pd.DataFrame({'A': [1, 2, 3]}, index=['a', 'b', 'c']))
        >>> 
        >>> # Add columns using direct assignment (default: cache type)
        >>> df['B'] = [4, 5, 6]
        >>> 
        >>> # Add columns with explicit type using add_column()
        >>> df.add_column('output_col', [7, 8, 9], colspec='output')
        >>> df.add_column('cache_col', [10, 11, 12])  # Default colspec='cache'
        >>> 
        >>> # Drop columns
        >>> df.drop_column('cache_col')
        >>> 
        >>> # Check column types
        >>> df.get_column_type('output_col')
        'output'
        
        Working with flow-based processing:
        
        >>> from lynguine.config.interface import Interface
        >>> 
        >>> # Create from interface with explicit mappings
        >>> interface = Interface({
        ...     'input': {
        ...         'type': 'yaml',
        ...         'filename': 'data.yml',
        ...         'mapping': {'jobTitle': 'job_title'}
        ...     }
        ... })
        >>> cdf = CustomDataFrame.from_flow(interface)
    
    See Also:
        - :meth:`add_column`: Add a new column with optional type specification
        - :meth:`drop_column`: Remove a column from the dataframe
        - :meth:`from_flow`: Create CustomDataFrame from interface configuration
        - :class:`DataObject`: Base class providing core functionality
    """
    types = {
        # Input types are standard DataFrames but are not mutable.
        "input": [
            "input",
            "data",
            "constants",
            "global_consts",
        ],
        # Output types are standard DataFrames that are mutable and
        # intended to be recorded once operations on the
        # CustomDataFrame are complete.
        "output": [
            "output",
            "series",
            "writedata",
            "writeseries",
            "parameters",
            "globals",
        ],
        # Parameter types do not have an index, they are globally valid.
        "parameters": [
            "constants",
            "global_consts",
            "parameters",
            "globals",
            "parameter_cache",
            "global_cache",
        ],
        # Cache types are standard DataFrames that are mutable and
        # intended to be used for intermediate calculations.
        "cache": [
            "cache",
            "series_cache",
            "parameter_cache",
            "global_cache",
        ],
        # Series types are standard DataFrames that are mutable and
        # may have multiple rows with the same index.
        "series": [
            "series",
            "writeseries",
            "series_cache",
        ],
    }
    def __init__(
            self, data, colspecs=None, index=None, column=None, selector=None, subindex=None, compute=None, interface=None
    ):
        

        if data is None:
            data = {}

        # Check if compute is an Interface or a dictionary.
        if compute is None:
            self.compute = Compute({})
        elif isinstance(compute, dict) or isinstance(compute, Interface):
            self.compute = self._extract_compute(compute)
        elif isinstance(compute, Compute):
            self.compute = compute
        else:
            raise ValueError("compute must be an Interface, dict, or Compute object.")
            
        if isinstance(data, dict):
            if len(data) > 0:  # Check that dictionary has contents.
                # Check if all entries are scalar.
                entries = data.values()
                if all(
                    [
                        isinstance(entry, (int, float, str, bool, complex))
                        for entry in entries
                    ]
                ):
                    data = pd.Series(data).to_frame().T
                elif all(
                        [
                        isinstance(entry, (pd.Series, pd.DataFrame))
                        for entry in entries
                    ]
                ):
                    data = pd.concat(data.values(), axis=1)
                    
            data = pd.DataFrame(data)
        if isinstance(data, list):
            data = pd.DataFrame(data)
        if isinstance(data, np.ndarray):
            data = pd.DataFrame(data)
        if isinstance(data, pd.Series):
            data = data.to_frame(name=data.name).T
        if isinstance(data, pd.DataFrame):
            data = to_store_dtypes(data)

        self._name_column_map = {}
        self._column_name_map = {}


        # If the colspecs isn't specified assume it's of "cache" type.
        if colspecs is None:
            # Check if index has duplicates
            if data.index.duplicated().any():
                raise ValueError("Index has duplicates, please specify \"colspecs\" to share which columns are to be treated as \"series\" types..")
            # Otherwise assume everything is cache.
            colspecs = {"cache": list(data.columns)}
        elif isinstance(colspecs, str):
            # Check if colspecs is in any of the types dictionary's entries.
            all_types = [typ for typs in self.types.values() for typ in typs]
            if colspecs in all_types:
                colspecs = {
                    colspecs: list(data.columns),
                }
            else:
                raise ValueError(
                    'Column specification "{colspecs}" not found in types.'
                )

        # Add unspecified columns to cache
        columns = [col for cols in colspecs.values() for col in cols]
        cache = [col for col in data.columns if col not in columns]
        if len(cache) > 0:
            if "cache" not in colspecs:
                colspecs["cache"] = []
            colspecs["cache"] += cache

        # Set up the data
        self.colspecs = colspecs
        self._d = {}
        self._distribute_data(data)

        self.autocache = True
        if interface is None:
            self._interface = None
        else:
            self.interface = interface
        # Set index if not specified
        if index is None:
            indices = self.index
            if len(indices) > 0:                 
                index = indices[0]
                log.debug(f"Index is not specified in initialisation, setting to \"{index}\" which is first entry in indices.")
        elif index not in self.index:
            errmsg = f"Provided index \"{index}\" is not in index list of CustomDataFrame"
            log.error(errmsg)
            raise KeyError(errmsg)
        self._index = index

        # Set column if not specified
        if column is None:
            columns = self.columns
            if len(columns) > 0:
                column = self.columns[0]       
                log.debug(f"Column is not specified in initialisation, setting to \"{column}\" which is first entry in columns.")
        elif column not in self.columns:
            errmsg = f"Provided column \"{column}\" is not in list of CustomDataFrame columns."
            log.error(errmsg)
            raise KeyError(errmsg)
        self._column = column

        self._selector = selector
        # Set selector if not specified
        if selector is None:
            selectors = self.get_selectors()
            if len(selectors) > 0:
                selector = selectors[0]
                log.debug(f"Selector is not specified in initialisation, setting to \"{selector}\" which is first entry in valid selectors.")
        elif selector not in self.get_selectors():
            errmsg = f"Provided selector '{selector}' not found in valid selectors of CustomDataFrame. Valid selectors are \"{', '.join(self.get_selectors())}\"."
            log.error(errmsg)
            raise KeyError(errmsg)
        self._selector = selector
            

        # Set subindex if not specified
        if subindex is None:
            subindices = self.get_subindices()
            if len(subindices) > 0:
                subindex = subindices[0]
                log.debug(f"Subindex is not specified in initialisation, setting to \"{subindex}\" which is first entry in selector's subindices.")
        elif subindex not in self.get_subindices():
            errmsg = f"Provided subindex '{subindex}' not found in \"{self.get_selector()}\" column of CustomDataFrame for given index \"{self.get_index()}\"."
            log.error(errmsg)
            raise KeyError(errmsg)
        self._subindex = subindex

        self.at = self._AtAccessor(self)
        self.loc = self._LocAccessor(self)
        self.iloc = self._ILocAccessor(self)
        self._mapping_cache = {}

    def get_type_columns(self, col_type):
        """
        Return the columns in the CustomDataFrame that are of a specified type.

        :param col_type: The type of columns to return.
        :return: A list of columns of the specified type.
        """
        return [
            col
            for typ in self.types[col_type]
            for col in self.colspecs.get(typ, [])
        ]
    def get_input_columns(self):
        """
        Return the columns in the CustomDataFrame that are immutable.

        :return: A list of immutable (input) columns.
        """
        return self.get_type_columns("input")

    def get_series_columns(self):
        """
        Return the columns in the CustomDataFrame that are of type "series".

        :return: A list of series columns.
        """
        return self.get_type_columns("series")

    def get_parameters_columns(self):
        """
        Return the columns in the CustomDataFrame that are of type "parameters".

        :return: A list of parameters columns.
        """
        return self.get_type_columns("parameters")

    def get_output_columns(self):
        """
        Return the columns in the CustomDataFrame that are of type "output".

        :return: A list of output columns.
        """
        return self.get_type_columns("output")

    def get_column_type(self, col):
        """
        Return the type of a given column.

        :return: Column type
        """
        for typ in self._d:
            if isinstance(self._d[typ], pd.Series):
                columns = self._d[typ].index
            else:
                columns = self._d[typ].columns
            if col in columns:
                return typ
        return None
    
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

    def coltype(self, col):
        """
        Return the type of the column.

        :param col: The column name.
        :return: The type of the column.
        """
        for typ, cols in self.colspecs.items():
            if col in cols:
                return typ
        return None
        
    @property
    def compute(self):
        """
        Return the compute object.

        :return: The compute object.
        :rtype: Compute
        """
        return self._compute

    @compute.setter
    def compute(self, value):
        """
        Set the compute object.

        :param value: The compute object.
        :type value: Compute
        :return: None
        """
        self._compute = value
        
    class _AtAccessor:
        def __init__(self, data):
            """
            Initialize the AtAccessor.

            :param data: The custom DataFrame object to which this accessor is attached.
            """
            self._data_object = data

        def __getitem__(self, key):
            """
            Retrieve a single element from the CustomDataFrame using label-based indexing.

            This method provides access to a single element, similar to pandas' .at accessor.
            It expects a single label for both row and column.

            :param key: A tuple containing the row and column label.
            :return: The element at the specified row and column location.
            :raises KeyError: If the specified key is not a tuple or if it does not correspond to a valid row and column label.
            """
            if not isinstance(key, tuple) or len(key) != 2:
                raise KeyError("Key must be a tuple of (row_label, col_label)")

            row_label, col_label = key

            if col_label in self._data_object.columns:
                # Check for 'parameters' type columns
                typ = self._data_object.coltype(col_label)
                data = self._data_object._d[typ] 
                log.debug(f"Column \"{col_label}\" is of type \"{typ}\".")
                if self._data_object._is_singleton_store(typ):
                    log.debug(f"Column \"{col_label}\" is of singleton type \"{typ}\". Returning global value.")
                    return data.at[col_label]
                else:
                    # Is row already present in relevant _d
                    if row_label in data.index:
                        return data.at[row_label, col_label]
                    # Is row present in overall dataframe, but not in a mutable _d.                    
                    else:
                        log.debug(f"Row \"{row_label}\" not found in column \"{col_label}\" returning \"None\".")
                        return None

            else:        
                errmsg = f"Key column \"{col_label}\" not found in the CustomDataFrame"
                log.error(errmsg)
                raise KeyError(errmsg)

        def __setitem__(self, key, value):
            """
            Set a single element in the CustomDataFrame using label-based indexing.

            This method provides a way to set the value of a single element, similar to pandas' .at accessor.
            It expects a single label for both row and column and updates the value at that location.

            Writes are routed to the store declared in ``colspecs`` (via
            ``coltype``).  Iterating ``_d`` and writing into the first frame
            that lacks the row is unsafe: an empty ``output`` index would
            steal values intended for ``cache`` (e.g. dict results from
            ``extract_form_fields``), while ``get`` still reads ``cache`` via
            colspecs and returns ``None``.

            :param key: A tuple containing the row and column label.
            :param value: The new value to set at the specified location.
            :raises KeyError: If the specified key is not a tuple or if it does not correspond
                              to a valid row and column label.
            """
            if not isinstance(key, tuple) or len(key) != 2:
                raise KeyError("Key must be a tuple of (row_label, col_label)")

            row_label, col_label = key

            # Check for immutable 'input' type columns
            immutable_columns = self._data_object.get_input_columns()
            if col_label in immutable_columns:
                raise KeyError(
                    f"Column \"{col_label}\" is immutable and cannot be modified."
                )

            typ = self._data_object.coltype(col_label)
            if typ is not None and typ in self._data_object._d:
                if typ in self._data_object.types["parameters"]:
                    raise KeyError(
                        f"Cannot modify individual elements in 'parameters' type data."
                    )
                data = self._data_object._d[typ]
                if isinstance(data, pd.Series):
                    updated = data.copy().astype(object)
                    updated.at[col_label] = value
                    self._data_object._d[typ] = updated
                    return
                if isinstance(data, pd.DataFrame) and col_label not in data.columns:
                    data[col_label] = None
                if isinstance(data, pd.DataFrame) and row_label not in data.index:
                    empty = {c: None for c in data.columns}
                    data = pd.concat(
                        [data, pd.DataFrame(empty, index=[row_label])]
                    )
                _set_value_with_coercion(data, row_label, col_label, value)
                self._data_object._d[typ] = data
                return

            # Fallback when the column is not yet in colspecs: find an
            # existing (row, column) cell, else refuse rather than inventing
            # the column on an unrelated empty store.
            data_modified = False
            for typ, data in self._data_object._d.items():
                if typ in self._data_object.types["parameters"]:
                    if isinstance(data, pd.Series) and col_label in data.index:
                        raise KeyError(
                            f"Cannot modify individual elements in 'parameters' type data."
                        )
                    continue
                if (
                    isinstance(data, pd.DataFrame)
                    and row_label in data.index
                    and col_label in data.columns
                ):
                    _set_value_with_coercion(data, row_label, col_label, value)
                    data_modified = True
                    break

            if not data_modified:
                raise KeyError(f"Key {key} not found in the CustomDataFrame")

            self._data_object._d[typ] = data

    class _LocAccessor(Accessor):
        def __init__(self, data):
            """
            Initialize the LocAccessor.

            :param data: The custom DataFrame object to which this accessor is attached.
            """
            self._data_object = data

        def __getitem__(self, key):
            """
            Retrieve a subset of the CustomDataFrame based on the provided key.

            This method supports both row and column indexing, similar to pandas' .loc accessor.
            It handles 'parameters' data differently from regular data.

            :param key: The indexing key, which can be a scalar, slice, list, tuple, or pd.Index.
                        It can be a tuple (row_key, col_key) for row and column indexing.
            :return: A subset of the CustomDataFrame as specified by the key.
            """
            # Determine row_key and col_key based on whether key is a tuple
            if isinstance(key, tuple):
                row_key, col_key = key
            else:
                row_key = key
                col_key = slice(None)  # Equivalent to selecting all columns

            colspecs = {}
            # check if index is a datetime index.
            if isinstance(self._data_object.index, pd.DatetimeIndex):
                # if so, allow pandas to handle the slicing.
                ind = self._data_object.to_pandas().loc[row_key].index
                result_df = pd.DataFrame(index=ind, data=None).astype("object")
            elif isinstance(row_key, (list, tuple, pd.Index)):
                # if not, check if the row_key is a list of indices.
                # if so, create a new dataframe with the index of the row_key.
                result_df = pd.DataFrame(index=row_key, data=None).astype("object")
            else:
                # create a data series to handle the result with index.name given by row
                result_df = pd.Series(name=row_key, data=None).astype("object")

            for typ, data in self._data_object._d.items():
                if data.empty:
                    continue

                # Check if col_key is a scalar and convert to list if necessary
                if not isinstance(col_key, (list, tuple, slice, pd.Index)):
                    col_key = [col_key]

                # Handle singleton / "parameters" data
                if self._data_object._is_singleton_store(typ):
                    selected_cols = (
                        [col for col in col_key if col in data.index]
                        if isinstance(col_key, (list, tuple, pd.Index))
                        else data.index
                    )
                    for col in selected_cols:
                        result_df[col] = data[col]
                    
                    colspecs[typ] = selected_cols
                else:
                    # Handle regular data
                    filtered_cols = (
                        [col for col in col_key if col in data.columns]
                        if isinstance(col_key, (list, tuple, pd.Index))
                        else data.columns
                    )
                    selected_data = data.loc[row_key, filtered_cols]
                    if isinstance(selected_data, pd.Series):
                        if not isinstance(result_df, pd.Series):
                            raise ValueError(f"The selected data has a row key \"{row_key}\" that has induced a series, but the result_df is of type \"{type(result_df)}\"")
                        # Concatenate the two data series
                        if result_df.empty:
                            result_df = pd.concat([selected_data])
                        elif not selected_data.empty:
                            result_df = pd.concat([result_df, selected_data])
                    else:
                        result_df = result_df.join(selected_data, how="outer")
                    colspecs[typ] = filtered_cols

            # Find empty colspecs
            del_types = []
            for typ in colspecs:
                if len(colspecs[typ]) == 0:
                    del_types.append(typ)

            # Delete empty colspecs
            for typ in del_types:
                del colspecs[typ]

            return self._data_object.__class__(result_df, colspecs=colspecs)

        def __setitem__(self, key, value):
            """
            Set values in the CustomDataFrame based on the provided key.

            This method supports both row and column indexing. It raises an error if attempting
            to modify immutable 'input' type columns.

            :param key: The indexing key, similar to pandas .loc accessor.
            :param value: The value to set at the specified key location.
            :raises KeyError: If attempting to modify immutable 'input' type columns.
            :raises ValueError: If provided values for 'parameters' type data are not identical.
            """
            # Determine row_key and col_key based on whether key is a tuple
            if isinstance(key, tuple):
                row_key, col_key = key
            else:
                row_key = key
                col_key = slice(None)  # Equivalent to selecting all columns

            # Extract the list of immutable columns from colspecs based on types["input"]
            immutable_columns = self._data_object.get_input_columns()

            # Check if any of the columns being modified are immutable
            if isinstance(col_key, (list, tuple, pd.Index)):
                if any(col in immutable_columns for col in col_key):
                    raise KeyError(
                        f"Attempted to modify one or more immutable 'input' type columns when you tried to modify columns \"{col_key}\"."
                    )
            elif col_key in immutable_columns:
                raise KeyError(
                    f"Attempted to modify an immutable 'input' type column when you tried to modify column \"{col_key}\"."
                )

            # Setting values
            for typ, data in self._data_object._d.items():
                if data.empty:
                    continue

                # Check if col_key is a scalar and convert to list if necessary
                if not isinstance(col_key, (list, tuple, slice, pd.Index)):
                    col_key = [col_key]

                # Select the relevant columns
                rel_col = [
                    col for col in col_key if col in self._data_object.colspecs[typ]
                ]
                if len(rel_col) == 0:
                    continue

                if self._data_object._is_singleton_store(typ):
                    # Ensure that provided values for 'parameters'/singleton stores are identical across rows
                    data = data.copy().astype(object)
                    for col in rel_col:
                        if isinstance(value, pd.DataFrame) and not all(
                            value[col].iloc[0] == v for v in value[col]
                        ):
                            raise ValueError(
                                "Non-identical values provided for 'parameters' type data"
                            )
                        elif isinstance(value, (list, tuple, pd.Series, np.ndarray)) and not all(
                            value[0] == v for v in value
                        ):
                            raise ValueError(
                                "Non-identical values provided for 'parameters' type data"
                            )

                        # Setting values for 'parameters'/singleton type data
                        data[col] = (
                            value[col].iloc[0]
                            if isinstance(value, pd.DataFrame)
                            else value
                        )
                else:
                    # Handle setting values for regular data
                    selected_cols = [col for col in col_key if col in data.columns]
                    if len(selected_cols) > 0:
                        for selected in selected_cols:
                            upcast_string_column(data, selected)
                        data.loc[row_key, selected_cols] = value

                # Update the data object with the modified data
                self._data_object._d[typ] = data

    class _ILocAccessor(Accessor):
        def __init__(self, data):
            """
            Initialize the ILocAccessor.

            :param data: The custom DataFrame object to which this accessor is attached.
            """
            self._data_object = data

        def __getitem__(self, key):
            """
            Retrieve a subset of the CustomDataFrame based on integer-location based indexing.

            This method provides integer-location based indexing, similar to pandas' .iloc accessor.
            It internally converts integer indices to labels and then uses the .loc accessor.

            :param key: The indexing key, which can be an integer, slice, list, or tuple for
                        both rows and columns.
            :return: A subset of the CustomDataFrame as specified by the integer-location key.
            :raises IndexError: If the specified key is not a tuple or if it does not correspond
            """
            # Convert integer indices to labels for rows and columns
            row_labels, col_labels = self._ikey_to_labels(key)

            # Use .loc accessor with label-based keys
            return self._data_object.loc[row_labels, col_labels]

        def __setitem__(self, key, value):
            """
            Set values in the CustomDataFrame based on integer-location based indexing.

            This method provides integer-location based indexing, similar to pandas' .iloc accessor.

            :param key: The indexing key, which can be an integer, slice, list, or tuple for
                        both rows and columns.
            :param value: The value to set at the specified key location.
            """

            # Convert integer indices to labels for rows and columns
            row_labels, col_labels = self._ikey_to_labels(key)

            self._data_object.loc[row_labels, col_labels] = value

        def _ikey_to_labels(self, key):
            """
            Convert integer-location indices to label-based indices.

            :param key: The integer-location based index or slice.
            :return: Label-based indices corresponding to the integer-location key.
            """
            if isinstance(key, tuple):
                row_key, col_key = key
                row_labels = self._convert_to_labels(row_key, self._data_object.index)
                col_labels = self._convert_to_labels(col_key, self._data_object.columns)
            else:
                row_labels = self._convert_to_labels(key, self._data_object.index)
                col_labels = slice(None)  # Select all columns

            return row_labels, col_labels

        def _convert_to_labels(self, key, labels):
            """
            Convert integer-location indices to label-based indices.

            :param key: The integer-location based index or slice.
            :param labels: The index or columns of the DataFrame from which to extract labels.
            :return: Label-based indices corresponding to the integer-location key.
            """
            if isinstance(key, slice):
                # Convert slice of integer indices to labels
                return labels[key]
            elif isinstance(key, (list, int)):
                # Convert list or single integer index to labels
                return labels[key]
            else:
                raise KeyError("Invalid index type for iloc indexing")

    def _distribute_data(self, data):
        """
        Internal method to distribute data into the _d dictionary based on column specifications.
        
        :param data: The input data to distribute.
        :type data: pandas.DataFrame or list of pandas.DataFrame
        """
     
        # Make a list out of it
        if not isinstance(data, list):
            data = [data]

        for df in data:
            if not isinstance(df, (pd.DataFrame, self.__class__)):
                raise ValueError("Data must be a pandas DataFrame or a custom data frame.")

            for typ, cols in self._colspecs.items():
                if typ in self.types["parameters"]:
                    self._d[typ] = pd.Series(index=cols, data=None).astype(object)
                    for col in cols:
                        # All-missing (None / NaN / pd.NA) is a valid identical
                        # parameter. np.isnan(None) TypeErrors on object dtype.
                        if len(df) == 0:
                            self._d[typ][col] = None
                        elif bool(df[col].isna().all()):
                            self._d[typ][col] = df[col].iloc[0]
                        elif all(_same_value(v, df[col].iloc[0]) for v in df[col]):
                            self._d[typ][col] = df[col].iloc[0]
                        else:
                            raise ValueError(
                                f'Column "{col}" is specified as a parameter column and yet the values of the column are not all the same.'
                            )
                else:
                    # Fix for NumPy compatibility issue - use loc instead of direct indexing
                    # which uses take internally and has issues with _NoValueType
                    if len(cols) > 0:  # Only try to access if there are columns to retrieve
                        d = df.loc[:, cols]  # Use .loc instead of df[cols]
                    else:
                        # Create an empty DataFrame with the same index as df
                        d = pd.DataFrame(index=df.index)
                        
                    if typ in self.types["series"]:
                        self._d[typ] = d
                    else:
                        # If it's not a series type make sure it's deduplicated.
                        if d.index.has_duplicates:
                            log.debug(f"Removing duplicated elements from \"{typ}\" loaded data.")
                            # Find the duplicated indices
                            duplicated_indices = d.index[d.index.duplicated(keep=False)]
                            # Check for each duplicated index all elements are equal
                            for idx in duplicated_indices:
                                duplicates = df.loc[idx]
                                if not duplicates.eq(duplicates.iloc[0]).all().all():
                                    log.warning(f"Duplicated index \"{idx}\" has different values in columns that are specified as \"{typ}\" which is not a \"series\" type.")
                            
                            # Remove the duplicated indices
                            self._d[typ] = d[~d.index.duplicated(keep="first")]
                        else:
                            self._d[typ] = d

    def to_pandas(self, columns=None):
        """
        Convert the CustomDataFrame to a pandas DataFrame.

        :param columns: Optional list of column names. When given, only those
            columns are materialised (the index is kept), which avoids
            broadcasting unrelated singleton or wide columns.

        Non-parameter flows are joined on the index. When two flows share
        column names, the first flow keeps those columns and duplicates in
        later flows are dropped (explicit: earlier flow wins). Parameter
        columns are still broadcast onto every row via ``assign``.

        :return: A pandas DataFrame representation of the CustomDataFrame.
        :rtype: pandas.DataFrame
        """
        df1 = None
        wanted = None if columns is None else set(columns)
        for typ, data in self._d.items():
            if wanted is not None:
                if isinstance(data, pd.Series):
                    data = data[[k for k in data.index if k in wanted]]
                elif isinstance(data, pd.DataFrame):
                    data = data[[c for c in data.columns if c in wanted]]
            if self._is_singleton_store(typ):
                if df1 is None:
                    ind = data.index.name if data.index.name is not None else 0
                    df1 = pd.DataFrame(index=self.index)
                df1 = df1.assign(**_parameter_assign_kwargs(df1, data))
            else:
                if df1 is None:
                    df1 = data
                else:
                    # Drop columns already present so join does not require
                    # suffixes (allocation/scores often share identity cols).
                    overlap = [c for c in data.columns if c in df1.columns]
                    right = data.drop(columns=overlap) if overlap else data
                    if right.shape[1] == 0:
                        # Only overlapping columns; keep left, align index.
                        df1 = df1.join(
                            pd.DataFrame(index=right.index), how="outer"
                        )
                    else:
                        df1 = df1.join(right, how="outer")
        return df1

    def update_from_pandas(
        self,
        df: pd.DataFrame,
        colspecs: dict = None,
        inplace: bool = True,
    ):
        """
        Convert from a pandas data frame to a CustomDataFrame.

        :param df: A pandas DataFrame to update an existing data frame with.
        :param colspecs: The column specifications to use.
        :param inplace: Update in place when True (default); return a new CustomDataFrame when False.
        :return: None when inplace is True, otherwise a new CustomDataFrame.
        """
        target_colspecs = colspecs if colspecs is not None else self._colspecs
        if inplace:
            if colspecs is not None:
                self._colspecs = colspecs
            self._distribute_data(df)
            return None
        return self.__class__(df, colspecs=target_colspecs)


    def filter(self, *args, **kwargs):
        """
        
        """
        return self.update_from_pandas(self.to_pandas().filter(*args, **kwargs))

    def _extract_compute(
        self,
        interface: Interface,
        compute_cls=None,
        compute_profile=None,
    ) -> Compute:
        """
        Build a Compute engine from an interface or compute config.

        CIP-0007: returns the engine itself (not ``.computes``). Callers that
        need the entry list use ``engine.computes``. Profile selection uses
        :func:`lynguine.assess.select.resolve_compute_cls` when ``compute_cls``
        is omitted.

        :param interface: The interface / compute config.
        :type interface: lynguine.config.interface.Interface or dict
        :param compute_cls: Optional Compute subclass (CIP-0007 DI).
        :param compute_profile: Optional profile override.
        :returns: The compute object.
        """
        from .select import resolve_compute_cls

        resolved = resolve_compute_cls(
            interface,
            compute_cls=compute_cls,
            compute_profile=compute_profile,
        )
        return resolved.from_flow(interface, compute_profile=compute_profile)
    
    def _finalize_df(self, df : "CustomDataFrame", interface : Interface, strict_columns=False) -> "CustomDataFrame":
        """
        This function augments the raw data and sets the index of the data frame.
        :param df: The data frame to be augmented.
        :param interface: The details of the data frame.
        :param strict_columns: Whether to enforce strict columns.
        :return: The augmented data frame.
        """
        
        if isinstance(df, pd.Series):
            return self._finalize_ds(df, interface, strict_columns)

        if "mapping" in interface:            
            for name, column in interface["mapping"].items():
                self.update_name_column_map(column=column, name=name)

        # Add column names to the column name map.
        self._augment_column_names(df)

        if "index" not in interface:
            errmsg = (
                "Missing index field in data frame specification in interface file. "
                "If the source has no key column, number its rows with "
                '"index: {type: row_number}".'
            )
            log.error(errmsg)
            raise ValueError(errmsg)

        if not isinstance(interface["index"], str):
            errmsg = f'"index" should be a string in interface.'
            log.error(errmsg)
            raise ValueError(errmsg)

        index_column_name = interface["index"]
        
        if "columns" in interface:
            # Make sure the listed columns are present.
            # Use batch operation to avoid DataFrame fragmentation
            missing_columns = [col for col in interface["columns"] if col not in df.columns]
            if missing_columns:
                # Add all missing columns at once to avoid DataFrame fragmentation
                # Use pd.concat as recommended by pandas to avoid fragmentation
                if hasattr(df, '_d') and hasattr(df, '_colspecs'):
                    # CustomDataFrame: add to underlying storage
                    if "cache" not in df._colspecs:
                        df._colspecs["cache"] = []
                        df._d["cache"] = pd.DataFrame(index=df.index)
                    # Create new DataFrame with missing columns and concat
                    missing_df = pd.DataFrame({col: None for col in missing_columns}, index=df._d["cache"].index)
                    df._d["cache"] = pd.concat([df._d["cache"], missing_df], axis=1)
                    df._colspecs["cache"].extend(missing_columns)
                else:
                    # Regular pandas DataFrame: use pd.concat to avoid fragmentation
                    missing_df = pd.DataFrame({col: None for col in missing_columns}, index=df.index)
                    df = pd.concat([df, missing_df], axis=1)
            if strict_columns:
                if "columns" not in interface:
                    errmsg = f"You can't have strict_columns set to True and not list the columns in the interface structure."
                    log.error(errmsg)
                    raise ValueError(errmsg)
                
                for column in df.columns:
                    if column not in interface["columns"] and column!=index_column_name:
                        errmsg = f"DataFrame contains column: \"{column}\" which is not in the columns list of the specification and strict_columns is set to \"True\"."
                        log.error(errmsg)
                        raise ValueError(errmsg)

        # Set the index column
        if index_column_name in df.columns:
            if hasattr(df, '_d') and hasattr(df, '_colspecs'):
                # CustomDataFrame: set index on underlying DataFrames
                for typ in df._d:
                    if index_column_name in df._d[typ].columns:
                        df._d[typ].index = pd.Index(df._d[typ][index_column_name], name=index_column_name)
                        df._d[typ] = df._d[typ].drop(columns=[index_column_name])
                # Remove from colspecs
                for colspec_type in df._colspecs:
                    if index_column_name in df._colspecs[colspec_type]:
                        df._colspecs[colspec_type].remove(index_column_name)
            else:
                # Regular pandas DataFrame
                df.index = pd.Index(df[index_column_name], name=index_column_name)
                df = df.drop(columns=[index_column_name])            
                    
        return df
    
    def _finalize_ds(self, ds : pd.Series, interface : Interface, strict_columns=False) -> "CustomDataFrame":
        """
        This function augments the raw data and sets the index of the data frame.
        :param ds: The data series to be augmented.
        :param interface: The details of the data frame.
        :param strict_columns: Whether to enforce strict columns.
        :return: The augmented data frame.
        """
        raise NotImplementedError("Not implemented")
        return ds

    def _augment_column_names(self, data : pd.DataFrame or pd.Series) -> None:
        """
        Add each column name to the column name map if not already there.

        :param data: data whose columns (or index if its a series) need to be added to the map.
        :type data: pd.DataFrame or pd.Series
        :return: None
        """
        if isinstance(data, pd.Series): # if data is a series, likely its a parameter and its index is equivalent to columns
            columns = data.index 
        else:
            columns = data.columns
        for column in columns:
            # If column title is valid variable name, add it to the column name map
            if column not in self._column_name_map:
                if is_valid_var(column):
                    self.update_name_column_map(name=column, column=column)
                else:
                    name = to_camel_case(column)

                    # If the name is a keyword, append "Field" to it
                    if iskeyword(name):
                        name = column + "Field"
                        
                    # Keep variable names as private
                    if name == "_":
                        name = "_" + name

                    log.warning(f"Column \"{column}\" is not a valid variable name and there is no mapping entry to provide an alternative. Auto-generating a mapping entry \"{name}\" to provide a valid variable name to use as proxy for \"{column}\".")
                    if is_valid_var(name):
                        self.update_name_column_map(name=name, column=column)
                    else:
                        errmsg = f"Column \"{column}\" is not a valid variable name. Tried autogenerating a camel case name \"{name}\" but it is also not valid. Please add a mapping entry to provide an alternative to use as proxy for \"{column}\"."
                        log.error(errmsg)
                        raise ValueError(errmsg)
    
    
    def update_name_column_map(self, name : str, column : str) -> None:
        """
        Update the map from valid variable names to columns in the data frame. Valid variable names are needed e.g. for Liquid filters.

        :param name: The name of the variable.
        :type name: str
        :param column: The column in the data frame.
        :type column: str
        """
        if column in self._column_name_map and self._column_name_map[column] != name:
            original_name = self._column_name_map[column]
            
            # Check if the original name is an auto-generated mapping
            # Auto-generated mappings are either:
            # 1. Identity mappings: column -> column (for valid variable names)
            # 2. camelCase mappings: to_camel_case(column) -> column (for invalid variable names)
            
            # lynguine should be strict - no implicit overrides allowed
            errmsg = f"Column \"{column}\" already exists in the name-column map and there's an attempt to update its value to \"{name}\" when it's original value was \"{original_name}\" and that would lead to unexpected behaviours. Try looking to see if you're setting column values to different names across different files and/or file loaders."
            log.error(errmsg)
            raise ValueError(errmsg)
        self._name_column_map[name] = column
        self._column_name_map[column] = name
        
    def _default_mapping(self):
        """
        Generate the default mapping from config or from columns

        :returns: dictionary of mapping between variable names and column values
        :rtype: dict
        """
        return self._name_column_map

    def mapping(self, mapping=None, series=None, names=None):
        """
        Generate dictionary of mapping between variable names and column values.

        No-arg ``mapping()`` returns every mapped column on the current row.
        ``mapping(names=["store_status"])`` fetches only those names. Names
        that are not in the name-column map are omitted. A name that is in
        the map whose column is absent still raises KeyError.

        Subset and full maps for the current index are memoized. The cache
        is a per-object render memo, not a second data store; it is cleared
        on ``set_index``, ``set_value``, and new ``from_flow`` instances.

        :param mapping: mapping to use, if None use default mapping
        :param series: series to use, if None use current series
        :param names: optional iterable of variable names to fetch
        :returns: dictionary of mapping between variable names and column values
        :rtype: dict
        """
        # Ensure the index is in the mapping if it has a name and is not already present
        if self.index.name and self.index.name not in self._column_name_map:
            self.update_name_column_map(name=self.index.name, column=self.index.name)

        explicit_mapping = mapping
        cache_key = None
        if explicit_mapping is None and series is None:
            if isinstance(names, str):
                names = [names]
            cache_key = (self.get_index(), None if names is None else frozenset(names))
            cached = getattr(self, "_mapping_cache", {}).get(cache_key)
            if cached is not None:
                return dict(cached)

        if mapping is None:
            log.debug("Creating new mapping as mapping is None.")
            source_map = self._name_column_map
            if names is not None:
                if isinstance(names, str):
                    names = [names]
                source_map = {name: source_map[name] for name in names if name in source_map}
            if series is None:
                if names is None:
                    # Full row: skip names whose column is not on the frame.
                    mapping = {name: column for name, column in source_map.items() if column in self.columns or column == self.index.name}
                else:
                    # Named subset: mapped-but-missing columns still KeyError below.
                    mapping = dict(source_map)
                log.debug("Mapping is \"%s\"", ", ".join(mapping.keys()))
            else:
                mapping = {name: column for name, column in source_map.items() if column in series.index or column == self.index.name}

        form = {}
        for name, column in mapping.items():
            if series is None:
                if column in self.columns or column == self.index.name:
                    log.debug("Setting column to \"%s\" to extract mapping.", column)
                    self.set_column(column)
                    try:
                        value = self.get_value()
                    except ValueError as e:
                        log.error(e)
                        value = None
                    log.debug(
                        "Setting \"%s\" column of format to type=%s.",
                        name,
                        type(value).__name__,
                    )
                    form[name] = value
                else:
                    errmsg = f"Column \"{column}\" in mapping is not in columns \"{', '.join(self.columns)}\"."
                    log.error(errmsg)
                    raise KeyError(errmsg)
            else:
                if column in series or column == self.index.name:
                    form[name] = series[column] if column in series else series.name
        result = remove_nan(form)
        log.debug("Mapping now has the following keys \"%s\"", ", ".join(result))
        if cache_key is not None:
            if not hasattr(self, "_mapping_cache") or self._mapping_cache is None:
                self._mapping_cache = {}
            self._mapping_cache[cache_key] = result
        return result

    def viewer_to_value(self, viewer, kwargs=None):
        """
        Convert a viewer structure to populated values.

        :param viewer: The viewer to create the text of.
        :type viewer: dict or list of dicts
        :param kwargs: The mapping to use to populate the viewer.
        :type kwargs: dict
        :returns: The text of the viewer.
        """
        value = ""
        if type(viewer) is not list:
            viewer = [viewer]
        for view in viewer:
            log.debug(f"viewer_to_value: Converting \"{view}\".")
            value += self.view_to_value(view, kwargs)
            if value != "":
                value += "\n\n"
        return value

    def view_to_value(self, view, kwargs=None, local={}):
        """
        Create the text of the view.

        :param view: The view to create the text of.
        :type view: dict
        :param kwargs: The mapping to use to populate the view.
        :type kwargs: dict
        :returns: The text of the view.
        """
        # Ensure view is a dictionary or an Interface
        log.debug(f"Entering view to value")
        if isinstance(view, Interface):
            view = view.to_dict()
        elif not isinstance(view, dict):
            raise TypeError("View should be a \"dict\" or an \"Interface\".")

        if self.conditions(view):
            if "local" in view:
                local.update(view["local"])
            if "list" in view:
                values = []
                for v in view["list"]:
                    values.append(self.view_to_value(v, kwargs, local))
                return values
            if "field" in view:
                return self.get_value_column(view["field"])
            if "join" in view:
                if "list" not in view["join"]:
                    log.warning("No field \"list\" in \"concat\" viewer.")
                elements = self.view_to_value(view["join"], kwargs, local)
                if "separator" in view["join"]:
                    sep = view["join"]["separator"]
                else:
                    sep = "\n\n"
                return sep.join(elements)
            if "compute" in view:
                return self.compute_to_value(view["compute"])
            if "liquid" in view:
                return self.liquid_to_value(view["liquid"], kwargs, local)
            if "tally" in view:
                # Don't pass kwargs to tally_to_view as they need to be refreshed for subseries elements.
                return self.tally_to_value(view["tally"], kwargs=None, local=local)
            if "display" in view:
                return self.display_to_value(view["display"], kwargs, local)
            raise KeyError("View needs to contain a key which is one of \"list\", \"field\", \"join\", \"compute\", \"liquid\", \"tally\", or \"display\".")
        
    def summary_viewer_to_value(self, viewer, kwargs=None):
        """
        Convert a summary viewer structure to populated values.

        :param viewer: The summary viewer to create the text of.
        :type viewer: dict or list of dicts
        :param kwargs: The mapping to use to populate the summary viewer.
        :type kwargs: dict
        :returns: The text of the summary viewer.
        """
        value = ""
        if type(viewer) is not list:
            viewer = [viewer]
        for view in viewer:
            value += self.summary_view_to_value(view, kwargs)
            if value != "":
                value += "\n\n"
        return value
    
    def summary_view_to_value(self, view, kwargs=None, local={}):
        """
        Create the text of the summary view.

        :param view: The summary view to create the text of.
        :type view: dict
        :param kwargs: The mapping to use to populate the summary view.
        :type kwargs: dict
        :returns: The text of the summary view.
        """
        # Ensure view is a dictionary or an Interface
        if isinstance(view, Interface):
            view = view.to_dict()
        elif not isinstance(view, dict):
            raise TypeError("View should be a \"dict\" or an \"Interface\".")
        value = ""
        if self.conditions(view):
            if "list" in view:
                values = []
                for v in view["list"]:
                    values.append(self.view_to_value(v, kwargs, local))
                return values
            if "join" in view:
                if "list" not in view["join"]:
                    log.warning("No field \"list\" in \"concat\" viewer.")
                elements = self.view_to_value(view["join"], kwargs)
                if "separator" in view["join"]:
                    sep = view["join"]["separator"]
                else:
                    sep = "\n\n"
                return sep.join(elements)
            if "field" in view:
                value += self.get_value_column(view["field"])
            if "compute" in view:
                value += self.compute_to_value(view["compute"], kwargs, local)
            if "liquid" in view:
                value += self.liquid_to_value(view["liquid"], kwargs, local)
            if "tally" in view:
                value += self.tally_to_value(view["tally"], kwargs, local)
            if "display" in view:
                value += self.display_to_value(view["display"], kwargs, local)
            return value
        else:
            return None

    def view_to_tmpname(self, view):
        """
        Convert a view to a name

        :param view: The view to convert to a name.
        :type view: dict
        :returns: A name derived from the view./
        :rtype: str
        """
        if "list" in view:
            name = "list_"
            for v in view["list"]:
                name += self.view_to_tmpname(v)
                name += "_"
            return name
        elif "field" in view:
            return to_camel_case(view["field"])
        elif "join" in view:
            name = "join_"
            if "list" not in view["join"]:
                log.warning("No field \"list\" in \"concat\" viewer.")
            name += self.view_to_tmpname(view["join"])
            return name
        elif "compute" in view:
            return self.compute_to_tmpname(view["compute"])
        elif "liquid" in view:
            return self.liquid_to_tmpname(view["liquid"])
        elif "display" in view:
            return self.display_to_tmpname(view["display"])

    def tally_to_value(self, tally, kwargs=None, local={}):
        """
        Create the text of the view.

        :param tally: The tally to create the text of.
        :type tally: dict
        :param kwargs: The mapping to use to populate the tally.
        :type kwargs: dict
        :returns: The text of the tally.
        
        """
        return self.tally_values(tally, kwargs, local)

    def conditions(self, view) -> bool:
        """
        Check if a given data viewer should be displayed.

        :param view: The data viewer to check.
        :type view: dict or Interface
        :returns: True if the data viewer should be displayed, False otherwise.
        :rtype: bool
        """
        if "conditions" not in view:
            return True
        else:
            for condition in view["conditions"]:
                if "present" in condition:
                    if not condition["present"]["field"] in self.columns:
                        return False
                    else:
                        self.set_column(condition["present"]["field"])
                        if pd.isna(self.get_value()):
                            return False
                        else:
                            return True

                if "equal" in condition:
                    self.set_column(condition["equal"]["field"])
                    if not self.get_value() == condition["equal"]["value"]:
                        return False
        return True

    def display_to_tmpname(self, display) -> str:
        """
        Convert a display string to a temp name

        :param display: The display string to convert.
        :type display: str
        :returns: A name derived from the display string.
        :rtype: str
        """
        return to_camel_case(display.replace("/", "_").replace("{","").replace("}", ""))


    def display_to_value(self, display, kwargs=None, local={}):
        """
        Convert a display string to a string.

        :param display: The display string to convert.
        :type display: str
        :param kwargs: The mapping to use for the display string, defaults to None
        :type kwargs: dict, optional
        :param local: Local overrides to use on top of the kwargs for substitution in the display string, defaults to {}
        :type local: dict, optional
        :returns: The string extracted from the display string.
        :rtype: str
        :raises KeyError: If the mapping doesn't contain the key requested in the display string.
        """
        if kwargs is None:
            kwargs = self.mapping()
        kwargs.update(local)
        try:
            return display.format(**kwargs)
        except KeyError as err:
            raise KeyError(f"The mapping doesn't contain the key {err} requested in \"{display}\". Set the mapping in \"_referia.yml\".") from err

    def compute_to_value(self, compute):
        """
        Extract a value from a computation

        :param compute: The interface details containing the computation to extract the value from.
        :type compute: dict or Interface
        :returns: The value extracted from the computation.
        """
        return self.compute.run(self, compute)
    
    def compute_to_tmpname(self, compute) -> str:
        """
        Convert a compute specification to a descriptive name

        :param compute: The compute specification to convert to a name.
        :type compute: dict or Interface
        :returns: A name derived from the compute specification.
        :rtype: str
        
        """
        return to_camel_case(compute["function"].replace("/", "_").replace("{","").replace("}", "").replace("%","-"))
        
    def liquid_to_tmpname(self, display):
        """
        Convert a liquid template specification to a decriptive name.

        :param display: The liquid template specification to convert to a name.
        :type display: str
        :returns: A name derived from the liquid template specification.
        :rtype: str
        """
        return to_camel_case(display.replace("/", "_").replace("{","").replace("}", "").replace("%","-"))

    
    def liquid_to_value(self, display, kwargs=None, local={}):
        """
        Convert a liquid template to a string.

        :param display: The liquid template to convert.
        :type display: str
        :param kwargs: The mapping to use for the liquid template, defaults to None
        :type kwargs: dict, optional
        :param local: Local overrides to use on top of the kwargs for substitution in the liquid template, defaults to {}
        :type local: dict, optional
        """
        log.debug("Calling liquid_to_value with display argument \"%s\".", display)
        if self.compute is None:
            errmsg = f"Compute needs to be initialised before liquid_to_value is called."
            log.error(errmsg)
            raise ValueError(errmsg)

        
        omitted = kwargs is None or kwargs == {}
        if omitted:
            try:
                names = liquid_root_identifiers(display)
            except Exception as err:
                log.warning(
                    "Liquid identifier extraction failed (%s); using full mapping().",
                    err,
                )
                kwargs = self.mapping()
            else:
                if names:
                    kwargs = self.mapping(names=names)
                else:
                    kwargs = {}
        context = dict(kwargs)
        context.update(local)
        log.debug("Kwargs keys: %s", list(context.keys()))
        try:
            return self.compute._liquid_env.from_string(display).render(**remove_nan(context))
        except Exception as err:
            errmsg = f"In {display}\n\n {err}"
            log.error(errmsg)
            raise Exception(errmsg) from err

    def tally_to_tmpname(self, tally):
        """Convert a tally to a temporary name"""
        tmpname = ""
        if "begin" in tally:
            tmpname += "begin_"
            tmpname += self.view_to_tmpname(tally["begin"])
        tmpname += "display_"
        tmpname += self.view_to_tmpname(tally)
        if "end" in tally:
            tmpname += "end_"
            tmpname += self.view_to_tmpname(tally["end"])
        return tmpname

    def tally_values(self, tally, kwargs=None, local={}):
        """
        Create the text of the tally. A tally has a "begin" field, and an "end" field and is used for summarising a series.

        :param tally: The tally to create the text of.
        :type tally: dict
        :param kwargs: The mapping to use to populate the tally.
        :type kwargs: dict
        :returns: The text of the tally.
        """
        value = ""
        if "begin" in tally:
            value += tally["begin"]
            if value != "":
                value += "\n\n"
        orig_subindex = self.get_subindex()
        subindices = self.tally_series(tally)
        for subindex in subindices:
            self.set_subindex(subindex)
            value += self.view_to_value(tally, kwargs, local)
            if value != "":
                value += "\n\n"
        self.set_subindex(orig_subindex)
        if "end" in tally:
            value += tally["end"]
            if value != "":
                value += "\n\n"
        return value

    def tally_series(self, tally):
        """
        Return the series to be used for a tally.

        :param tally: The tally to create the text of.
        :type tally: dict
        :returns: The series to be used for a tally.
        :rtype: pd.Series
        
        """
        orig_subindex = self.get_subindex()
        subindices = self.get_subindices()
        if subindices is None:
            return None
        if len(subindices) == 0:
            return []
        if orig_subindex in subindices:
            cur_loc = subindices.get_loc(orig_subindex)
        else:
            cur_loc = 0
            orig_subindex = subindices[0]
        def subind_val(ind):
            try:
                return pd.Index([subindices[ind]], dtype=subindices.dtypegg)
            except IndexError as e:
                log.warning(f"Requested invalid index in Data.tally_series()")
                return pd.Index([subindices[cur_loc]], dtype=subindices.dtype)

        def subind_series(ind, starter=True, reverse=False):
            try:
                if starter:
                    return pd.Index(subindices[ind:], dtype=subindices.dtype)
                else:
                    return pd.Index(subindices[:ind], dtype=subindices.dtype)

            except IndexError as e:
                log.warning(f"Requested invalid index in Data.tally_series()")
                if starter:
                    return pd.Index(subindices[cur_loc:], dtype=subindices.dtype)
                else:
                    return pd.Index(subindices[:cur_loc], dtype=subindices.dtype)

        if "reverse" not in tally or not tally["reverse"]:
            reverse=False
        else:
            reverse=True
            
        if "which" not in tally:
            return subindices
        elif tally["which"] == "pop":
            return subind_val(0, reverse=reverse)
        elif tally["which"] == "bottom":
            return subind_val(-1, reverse=reverse)
        elif tally["which"] == "previous":
            return subind_val(cur_loc+1, reverse=reverse)
        elif tally["which"] == "next":
            return subind_val(cur_loc-1, reverse=reverse)
        elif tally["which"] == "earlier":
            return subind_series(cur_loc+1, reverse=reverse)
        elif tally["which"] == "later":
            return subind_series(cur_loc, starter=False, reverse=reverse)
        elif tally["which"] == "others":
            return subind_series(cur_loc, starter=False, reverse=reverse).append(subind_series(cur_loc+1))
        elif tally["which"] == "all":
            return subindices
        else:
            errmsg = "Unrecognised subindices specifier in tally."
            log.error(errmsg)
            raise ValueError(errmsg)

    def add_column(self, column_name, data, colspec='cache'):
        """
        Add a new column to the CustomDataFrame.
        
        This is a convenience method that wraps the __setitem__ functionality,
        allowing explicit specification of the column type (colspec).
        
        :param column_name: The name of the new column.
        :type column_name: str
        :param data: The data for the new column (pd.Series, list, or array-like).
        :type data: pd.Series, list, or array-like
        :param colspec: The column specification type (default: 'cache').
                       Must be a valid type from CustomDataFrame.types.
        :type colspec: str
        :raises ValueError: If column already exists or colspec is invalid.
        
        Example:
            >>> df.add_column('new_col', pd.Series([1, 2, 3], index=df.index))
            >>> df.add_column('output_col', [1, 2, 3], colspec='output')
        """
        if column_name in self.columns:
            raise ValueError(f"Column '{column_name}' already exists")
        
        # Validate colspec
        all_types = [typ for typs in self.types.values() for typ in typs]
        if colspec not in all_types:
            raise ValueError(f"Invalid colspec '{colspec}'. Must be one of: {', '.join(all_types)}")
        
        # Use existing __setitem__ functionality to add the column
        # This will add it to 'cache' or 'cacheseries' by default
        self[column_name] = data
        
        # If a specific colspec was requested and it's not the default,
        # move the column to the correct colspec
        current_type = self.get_column_type(column_name)
        if colspec != current_type:
            # Remove from current colspec
            if current_type in self._colspecs and column_name in self._colspecs[current_type]:
                self._colspecs[current_type].remove(column_name)
                
            # Get the data
            col_data = self._d[current_type][column_name]
            
            # Remove from current data dict
            self._d[current_type] = self._d[current_type].drop(columns=[column_name])
            
            # Add to requested colspec
            if colspec not in self._colspecs:
                self._colspecs[colspec] = []
            if colspec not in self._d:
                self._d[colspec] = pd.DataFrame(index=self.index)
                
            self._colspecs[colspec].append(column_name)
            self._d[colspec][column_name] = col_data

    def drop_column(self, column_name):
        """
        Drop a column from the CustomDataFrame.
        
        This method removes the column from both the internal data storage
        and the column specifications.
        
        :param column_name: The name of the column to drop.
        :type column_name: str
        :raises KeyError: If column doesn't exist.
        
        Example:
            >>> df.drop_column('unwanted_col')
        """
        if column_name not in self.columns:
            raise KeyError(f"Column '{column_name}' not found")
        
        # Find which colspec contains this column
        col_type = self.get_column_type(column_name)
        
        # Remove from the appropriate dataframe
        if col_type in self._d:
            self._d[col_type] = self._d[col_type].drop(columns=[column_name])
        
        # Remove from colspecs
        if col_type in self._colspecs and column_name in self._colspecs[col_type]:
            self._colspecs[col_type].remove(column_name)
    
def concat(objs, *args, **kwargs):
    """
    Concatenate a sequence of CustomDataFrame objects into a single CustomDataFrame.

    :param objs: A sequence of CustomDataFrame objects to concatenate.
    :param args: Positional arguments to be passed to pandas.concat.
    :param kwargs: Keyword arguments to be passed to pandas.concat.
    :return: A new CustomDataFrame representing the concatenation of the input dataframes.
    :raises ValueError: If objs is empty or contains non-CustomDataFrame objects.
    """
    # TK If there are matching indices in the concatenation, need to trigger series in result.
    # Check for empty or invalid inputs
    if not objs or any(not isinstance(obj, CustomDataFrame) for obj in objs):
        raise ValueError("objs must be a non-empty list of CustomDataFrame objects.")

    # Concatenate the dataframes
    df = pd.concat([obj.to_pandas() for obj in objs], *args, **kwargs)

    # Check if df has duplicated index.
    if df.index.has_duplicates:
        colspecs = "series_cache"
    else:
        colspecs = "cache"

    # Handle types - assuming a consistent approach is defined
    # This needs to be decided based on how types are to be handled

    return objs[0].__class__(df, colspecs=colspecs)


