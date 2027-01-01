
from collections.abc import Mapping
from keyword import iskeyword

import numpy as np
import pandas as pd

from ..assess.compute import Compute
from ..config.context import Context
from ..config.interface import Interface
from ..log import Logger
from ..util.dataframe import (
    to_store_dtypes,
    upcast_string_column,
)
from ..util.misc import is_valid_var, to_camel_case

"""Wrapper classes for data objects"""

from .base import (  # noqa: E402,F401
    Accessor,
    DataObject,
    _is_missing_scalar,
    _liquid_expand_access_details,
    _liquid_expand_structure,
    _parameter_assign_kwargs,
    _parameter_liquid_context,
    _same_value,
    _set_value_with_coercion,
    _stamp_path_roots,
)
from .views import ViewsMixin, _given  # noqa: E402,F401

ctxt = Context()
log = Logger(
    name=__name__,
    level=ctxt._data["logging"]["level"],
    filename=ctxt._data["logging"]["filename"],
)


    
class CustomDataFrame(DataObject, ViewsMixin):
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
        self.declared_dtypes = {}
        if interface is None:
            self._interface = None
        else:
            self.interface = interface
            self._apply_declared_stores()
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

    def _apply_declared_stores(self):
        """Cast declared columns on every loaded store (CIP-0024)."""
        declared = getattr(self, "declared_dtypes", None) or {}
        if not declared:
            return
        from ..util.dtypes import apply_declared_dtypes

        for key, store in list(self._d.items()):
            source = None
            if self._interface is not None and hasattr(self._interface, "get"):
                details = self._interface.get(key)
                if isinstance(details, dict):
                    source = details.get("filename") or details.get("type")
            self._d[key] = apply_declared_dtypes(store, declared, source=source)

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
        
    class _AtAccessor(DataObject._AtAccessor):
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

            if self._data_object.has_column(col_label):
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
                        "Cannot modify individual elements in 'parameters' type data."
                    )
                data = self._data_object._d[typ]
                if isinstance(data, pd.Series):
                    from .base import _coerce_declared_write

                    value, allow_upcast = _coerce_declared_write(
                        self._data_object, col_label, value, row_label=row_label
                    )
                    updated = data.copy() if not allow_upcast else data.copy().astype(object)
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
                from .base import _coerce_declared_write

                value, allow_upcast = _coerce_declared_write(
                    self._data_object, col_label, value, row_label=row_label
                )
                _set_value_with_coercion(
                    data, row_label, col_label, value, allow_upcast=allow_upcast
                )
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
                            "Cannot modify individual elements in 'parameters' type data."
                        )
                    continue
                if (
                    isinstance(data, pd.DataFrame)
                    and row_label in data.index
                    and col_label in data.columns
                ):
                    from .base import _coerce_declared_write

                    value, allow_upcast = _coerce_declared_write(
                        self._data_object, col_label, value, row_label=row_label
                    )
                    _set_value_with_coercion(
                        data, row_label, col_label, value, allow_upcast=allow_upcast
                    )
                    data_modified = True
                    break

            if not data_modified:
                raise KeyError(f"Key {key} not found in the CustomDataFrame")

            self._data_object._d[typ] = data

    class _LocAccessor(DataObject._LocAccessor):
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
                if isinstance(col_key, slice):
                    # 2027-01-01_loc-cannot-set-whole-row
                    raise TypeError("Name the columns to set. Setting a whole row or a slice of columns is not supported.")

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

        A store that is already a singleton stays one, and keeps its row key. Its columns
        must have the same value in every row. If there are no rows, it is not changed.

        :raises ValueError: If the rows of a singleton column differ. Nothing is changed.
        """
     
        # Make a list out of it
        if not isinstance(data, list):
            data = [data]

        # Replaced together at the end, so an error leaves the frame as it was.
        stores = {}
        for df in data:
            if not isinstance(df, (pd.DataFrame, self.__class__)):
                raise ValueError("Data must be a pandas DataFrame or a custom data frame.")

            for typ, cols in self._colspecs.items():
                if self._is_singleton_store(typ):
                    previous = self._d.get(typ)
                    stores[typ] = pd.Series(index=cols, data=None).astype(object)
                    if previous is not None:
                        stores[typ].name = previous.name
                    for col in cols:
                        # All-missing (None / NaN / pd.NA) is a valid identical
                        # parameter. np.isnan(None) TypeErrors on object dtype.
                        if len(df) == 0:
                            kept = previous is not None and col in previous.index
                            stores[typ][col] = previous[col] if kept else None
                        elif bool(df[col].isna().all()):
                            stores[typ][col] = df[col].iloc[0]
                        elif all(_same_value(v, df[col].iloc[0]) for v in df[col]):
                            stores[typ][col] = df[col].iloc[0]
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
                        stores[typ] = d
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
                            stores[typ] = d[~d.index.duplicated(keep="first")]
                        else:
                            stores[typ] = d
        self._d.update(stores)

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
        colspecs: dict | None = None,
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
            previous = self._colspecs
            self._colspecs = target_colspecs
            try:
                self._distribute_data(df)
            except Exception:
                self._colspecs = previous
                raise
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
    
    def _finalize_df(self, df : "pd.DataFrame | pd.Series | CustomDataFrame", interface : Interface, strict_columns=False) -> "pd.DataFrame | CustomDataFrame":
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
            errmsg = '"index" should be a string in interface.'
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
                    errmsg = "You can't have strict_columns set to True and not list the columns in the interface structure."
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

    def _augment_column_names(self, data : "pd.DataFrame | pd.Series | CustomDataFrame") -> None:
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
    
    
        



        
    
    def summary_view_to_value(self, view, kwargs=None, local: Mapping = {}, *, index=None, selector=None, subindex=None):
        """
        Create the text of the summary view.

        :param view: The summary view to create the text of.
        :type view: dict
        :param kwargs: The mapping to use to populate the summary view.
        :type kwargs: dict
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The text of the summary view.
        """
        where = _given(index, selector, subindex)
        # Ensure view is a dictionary or an Interface
        if isinstance(view, Interface):
            view = view.to_dict()
        elif not isinstance(view, dict):
            raise TypeError("View should be a \"dict\" or an \"Interface\".")
        value = ""
        if self.conditions(view, **where):
            if "list" in view:
                values = []
                for v in view["list"]:
                    values.append(self.view_to_value(v, kwargs, local, **where))
                return values
            if "join" in view:
                if "list" not in view["join"]:
                    log.warning("No field \"list\" in \"concat\" viewer.")
                elements = self.view_to_value(view["join"], kwargs, **where)
                if "separator" in view["join"]:
                    sep = view["join"]["separator"]
                else:
                    sep = "\n\n"
                return sep.join(elements)
            if "field" in view:
                if where:
                    value += self._value_for(view["field"], **where)
                else:
                    value += self.get_value_column(view["field"])
            if "compute" in view:
                # 2026-12-27_unfinished-filter-and-compute-views
                value += self.compute_to_value(view["compute"], kwargs, local, **where)  # ty: ignore[too-many-positional-arguments]
            if "liquid" in view:
                value += self.liquid_to_value(view["liquid"], kwargs, local, **where)
            if "tally" in view:
                value += self.tally_to_value(view["tally"], kwargs, local, **where)
            if "display" in view:
                value += self.display_to_value(view["display"], kwargs, local, **where)
            return value
        else:
            return None




    def display_to_tmpname(self, display) -> str:
        """
        Convert a display string to a temp name

        :param display: The display string to convert.
        :type display: str
        :returns: A name derived from the display string.
        :rtype: str
        """
        return to_camel_case(display.replace("/", "_").replace("{","").replace("}", ""))



    def compute_to_value(self, compute, *, index=None, selector=None, subindex=None):
        """
        Extract a value from a computation

        :param compute: The interface details containing the computation to extract the value from.
        :type compute: dict or Interface
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The value extracted from the computation.
        """
        return self.compute.run(self, compute, **_given(index, selector, subindex))
    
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
        if self.has_column(column_name):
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
        if not self.has_column(column_name):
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

__all__ = [
    'Accessor',
    'CustomDataFrame',
    'DataObject',
    'ViewsMixin',
    '_is_missing_scalar',
    '_liquid_expand_access_details',
    '_liquid_expand_structure',
    '_parameter_assign_kwargs',
    '_parameter_liquid_context',
    '_same_value',
    '_set_value_with_coercion',
    '_stamp_path_roots',
    'concat',
    'ctxt',
    'log',
]
