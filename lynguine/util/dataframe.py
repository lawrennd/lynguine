"""DataFrame helpers shared by access and assess (CIP-0007 util layer).

LAYER: access-safe. No imports from ``lynguine.assess``. Safe for storage
tests and vongole/referia to reuse without pulling the compute engine.
"""

import datetime
import numpy as np
import pandas as pd

import lynguine.config.context as context
from lynguine.log import Logger



cntxt = context.Context(name="lynguine")
log = Logger(
    name=__name__,
    level=cntxt["logging"]["level"],
    filename=cntxt["logging"]["filename"],
)


def is_missing_store_value(value) -> bool:
    """True when *value* is a scalar missing marker in the authoritative store.

    Treats ``None``, ``pd.NA``, ``pd.NaT`` and floating ``NaN`` as missing.
    Lists, dicts and arrays are never missing: ``pd.isna`` on those either
    raises or returns an array.
    """
    if value is None or value is pd.NA:
        return True
    try:
        if value is pd.NaT:
            return True
    except (ValueError, TypeError):
        pass
    if isinstance(value, (float, np.floating)):
        try:
            return bool(np.isnan(value))
        except (TypeError, ValueError):
            return False
    return False


def is_pandas_string_dtype(dtype) -> bool:
    """True for pandas ``StringDtype`` / pandas 3 ``str``, not object strings.

    ``pd.api.types.is_string_dtype`` is True for object columns that happen
    to hold strings, so it is not used here.
    """
    string_dtype_cls = getattr(pd, "StringDtype", None)
    if string_dtype_cls is None:
        return False
    try:
        return bool(string_dtype_cls.is_dtype(dtype))
    except (TypeError, ValueError):
        return False


def string_series_to_object(series: pd.Series) -> pd.Series:
    """Convert a pandas string Series to object dtype with ``None`` missing."""
    values = [
        None if is_missing_store_value(value) else value
        for value in series.tolist()
    ]
    return pd.Series(values, index=series.index, name=series.name, dtype=object)


def to_store_dtypes(df: pd.DataFrame, declared=None) -> pd.DataFrame:
    """Normalise undeclared string columns to the lynguine store default.

    CIP-0023: readers and ``CustomDataFrame`` construction convert any
    pandas ``StringDtype`` / ``str`` column to ``object``, with ``None`` as
    the missing marker. Numeric, boolean, datetime and already-object
    columns are left unchanged. The input frame is not mutated. When no
    column needs conversion the original frame is returned.

    CIP-0024: when *declared* is a mapping of column to logical type, those
    columns are then cast. Undeclared columns keep the CIP-0023 default.
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError(
            f"to_store_dtypes expects a pandas DataFrame, got {type(df).__name__}."
        )
    string_cols = [
        col for col in df.columns if is_pandas_string_dtype(df[col].dtype)
    ]
    if not string_cols:
        out = df
    else:
        out = df.copy()
        for col in string_cols:
            out[col] = string_series_to_object(out[col])
    if declared:
        from lynguine.util.dtypes import apply_declared_dtypes

        return apply_declared_dtypes(out, declared)
    return out


def upcast_string_column(data, col_label) -> None:
    """If *col_label* is a pandas string dtype, rewrite it as object in place."""
    columns = getattr(data, "columns", None)
    if columns is None or col_label not in columns:
        return
    series = data[col_label]
    if is_pandas_string_dtype(series.dtype):
        data[col_label] = string_series_to_object(series)


def set_value_with_coercion(data, row_label, col_label, value, allow_upcast=True):
    """Set a cell, upcasting the column dtype when pandas refuses the write.

    String-dtype columns are upcast to object *before* the write: under
    pandas 3 a one-element list assigned into a ``str`` column silently
    stores the element, so catching TypeError is not enough.

    When a column is inferred as float64 (e.g. because some rows were blank
    on load) and the incoming value is a bool, pandas refuses the assignment
    with ``raise_on_upcast=True``. Excel stores booleans as 0/1 numbers, so
    converting ``True`` → ``1.0`` / ``False`` → ``0.0`` preserves round-trip
    fidelity. For other type mismatches the column is upcast to ``object``.
    """
    if not allow_upcast:
        data.at[row_label, col_label] = value
        return
    upcast_string_column(data, col_label)
    try:
        data.at[row_label, col_label] = value
    except (TypeError, ValueError):
        if isinstance(value, bool) and pd.api.types.is_float_dtype(data[col_label]):
            data.at[row_label, col_label] = float(value)
        else:
            data[col_label] = data[col_label].astype(object)
            data.at[row_label, col_label] = value


def convert_datetime_to_str(df):
    """
    Convert datetime columns to strings in isoformat for ease of writing.

    :param df: The DataFrame to convert.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :return: The converted DataFrame.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFram
    """
    write_df = df.copy(deep=True)
    for col in df.select_dtypes(include=["datetime64"]).columns.tolist():
        date_series = pd.Series(index=df.index, name=col, dtype="object")
        for ind, val in df[col].items():
            if pd.isnull(val):
                date_series.at[ind] = None
            else:
                date_series.at[ind] = val.strftime("%Y-%m-%d %H:%M:%S.%f")

        write_df[col] = date_series
    return write_df

def reorder_dataframe(df, order):
    """
    This function reorders the given data frame columns with the order given by the columns listed in order and any remaining columns placed alphabetically after order.

    :param df: The DataFrame to reorder.
    :type df: pd.DataFrame or lynguine.data.CustomDataFrame
    :param order: Column names to place first, in this order.
    :type order: list
    :return: The reordered DataFrame.
    :rtype: pd.DataFrame or lynguine.data.CustomDataFrame
    """
    # Remove any columns from order that are not in the dataframe
    order = [column for column in order if column in df.columns]
    remaining = [column for column in df.columns if column not in order]
    
    # Use loc instead of direct indexing to avoid NumPy _NoValueType issue
    return df.loc[:, order + sorted(remaining)]


## Preprocessors
def convert_datetime(df, columns):
    """Preprocessor to set datetime type on columns."""
    if type(columns) is not list:
        columns = [columns]
    for column in columns:
        if column in df.columns:
            df[column] = pd.to_datetime(df[column])
    return df


def convert_int(df, columns):
    """
    Preprocessor to set integer type on columns.

    :param df: The dataframe to be converted.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param columns: The columns to be converted.
    :type columns: list
    :return: The converted dataframe.
    :rtype: pandas.DataFrame
    """
    if type(columns) is not list:
        columns = [columns]
    for column in columns:
        if column in df.columns:
            df[column] = (
                pd.to_numeric(df[column])
                .apply(lambda x: int(x) if not pd.isna(x) else pd.NA)
                .astype("Int64")
            )
    return df


def convert_string(df, columns):
    """
    Preprocessor to set string type on columns.

    :param df: The dataframe to be converted.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param columns: The columns to be converted.
    :type columns: list
    :return: The converted dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    if type(columns) is not list:
        columns = [columns]
    for column in columns:
        if column in df.columns:
            df[column] = df[column].apply(lambda x: str(x) if not pd.isna(x) else pd.NA)
    return df


def convert_year_iso(df, column="year", month=1, day=1):
    """
    Preprocessor to set string type on columns.

    :param df: The dataframe to be converted.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param columns: The columns to be converted.
    :type columns: list
    :return: The converted dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """

    def year_to_iso(field):
        """
        Convert a year field to an iso date using the provided month and day.

        :param field: The field to be converted.
        :type field: int or str or datetime.date
        :return: The converted date.
        :rtype: datetime.date
        :raises TypeError: If the field is not of type int or str or datetime.date
        :raises ValueError: If the field is not a valid date
        """
        type_field = type(field)
        if isinstance(field, int):  # Assume it is integer year
            log.debug(f'Returning "{type_field}" from form "{field}"')
            dt = datetime.datetime(year=field, month=month, day=day)
        elif isinstance(field, str):
            try:
                year = int(field)  # Try it as string year
            except ValueError:
                log.debug(f'Returning "{type_field}" from form "{field}"')
                dt = datetime.datetime.strptime(
                    field, "%Y-%m-%d"
                )  # Try it as string YYYY-MM-DD
            else:
                log.debug(f'Returning "{type_field}" from form "{field}"')
                dt = datetime.datetime(year=year, month=month, day=day)
        elif isinstance(field, datetime.date):
            log.debug(f'Returning "{type_field}" from form "{field}"')
            return field
        else:
            raise TypeError(
                f'Expecting type of int or str or datetime but found "{type_field}"'
            )
        return dt

    df[column] = df[column].apply(year_to_iso)
    return df


## Augmentors
def addmonth(df, source="date"):
    """
    Add month column based on source date field.

    :param df: The dataframe to be augmented.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param source: The source column to be used.
    :type source: str
    :return: The augmented dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    :raises KeyError: If the source column is not in the dataframe
    :raises TypeError: If the source column is not of type datetime.date
    :raises ValueError: If the source column is not a valid date
    """
    return df[source].apply(lambda x: x.month_name() if x is not None else pd.NA)


def addyear(df, source="date"):
    """
    Add year column and based on source date field.

    :param df: The dataframe to be augmented.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param source: The source column to be used.
    :type source: str
    :return: The augmented dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    return df[source].apply(lambda x: x.year if x is not None else pd.NA)


def augmentmonth(df, destination="month", source="date"):
    """
    Augment the month column based on source date field.

    :param df: The dataframe to be augmented.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param destination: The destination column to be used.
    :type destination: str
    :param source: The source column to be used.
    :type source: str
    :return: The augmented dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    val = pd.Series(index=df.index, dtype=object)
    for index, entry in df.iterrows():
        if pd.isna(df.at[index, destination]) and not pd.isna(df.at[index, source]):
            val[index] = df.at[index, source].month_name()
        else:
            val[index] = df.at[index, destination]
    return val


def augmentyear(df, destination="year", source="date"):
    """
    Augment the year column based on source date field.

    :param df: The dataframe to be augmented.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param destination: The destination column to be used.
    :type destination: str
    :param source: The source column to be used.
    :type source: str
    :return: The augmented dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    val = pd.Series(index=df.index)
    for index, entry in df.iterrows():
        if pd.isna(df.at[index, destination]) and not pd.isna(df.at[index, source]):
            val[index] = df.loc[index, source].year
        else:
            val[index] = df.at[index, destination]
    return val


def augmentcurrency(df, source="amount", sf=0):
    """
    Preprocessor to set integer type on columns.

    :param df: The dataframe to be converted.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param columns: The columns to be converted.
    :type columns: list
    :return: The converted dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    fstr = f"{{0:,.{sf}f}}"
    return df[source].apply(lambda x: fstr.format(x))


def fillna(df, column, value):
    """
    Fill missing values in a column with a given value.

    :param df: The dataframe to be converted.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param column: The column to be converted.
    :type column: str
    :param value: The value to be used to fill missing values.
    :type value: str
    :return: The converted dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    return df[column].fillna(value)


## Sorters
def ascending(df, by):
    """
    Sort dataframe in ascending order.

    :param df: The dataframe to be sorted.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param by: The column to sort by.
    :type by: str
    :return: The sorted dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    try:
        # Use sort_values with inplace=False to avoid NumPy _NoValueType issues
        return df.sort_values(by=by, ascending=True, inplace=False)
    except (TypeError, ValueError):
        # If there's an error with the sorting in newer pandas versions
        indices = df[by].argsort().to_numpy()
        # Use loc instead of take directly
        return df.iloc[indices]


def descending(df, by):
    """
    Sort dataframe in descending order.

    :param df: The dataframe to be sorted.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param by: The column to sort by.
    :type by: str
    :return: The sorted dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    try:
        # Use sort_values with inplace=False to avoid NumPy _NoValueType issues
        return df.sort_values(by=by, ascending=False, inplace=False)
    except (TypeError, ValueError):
        # If there's an error with the sorting in newer pandas versions
        indices = (-df[by]).argsort().to_numpy()
        # Use loc instead of take directly
        return df.iloc[indices]


## Filters
def recent(df, column="year", since_year=2000):
    """
    Filter on whether item is recent

    :param df: The dataframe to be filtered.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param column: The column to be filtered on.
    :type column: str
    :return: The filtered dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame

    """
    return df[column] >= since_year


def current(df, start="start", end="end", current=None, today=None):
    """
    Filter on whether the row is current as given by start and end dates. If current is given then it is used instead of the range check. If today is given then it is used instead of the current date.

    :param df: The dataframe to be filtered.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param start: The start date of the entry.
    :type start: str
    :param end: The end date of the entry.
    :type end: str
    :param current: Column of true/false current entries.
    :type current: str
    :param today: The date to be used as today.
    :type today: datetime.date
    :return: The filtered dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    if today is None:
        now = pd.to_datetime(datetime.datetime.now().date())
    else:
        now = today
    within = (df[start] <= now) & (pd.isna(df[end]) | (df[end] >= now))
    if current is not None:
        return within | (~df[current].isna() & df[current])
    else:
        return within


def former(df, end="end"):
    """
    Filter on whether item is former.

    :param df: The dataframe to be filtered.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param end: The end date of the entry.
    :type end: str
    :return: The filtered dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    now = pd.to_datetime(datetime.datetime.now().date())
    return df[end] < now


def onbool(df, column="current", invert=False):
    """
    Filter on whether column is positive (or negative if inverted)

    :param df: The dataframe to be filtered.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param column: The column to be filtered on.
    :type column: str
    :param invert: Whether to invert the filter.
    :type invert: bool
    :return: The filtered dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    if invert:
        return ~df[column]
    else:
        return df[column]


def columnis(df, column, value):
    """
    Filter on whether a given column is equal to a given value

    :param df: The dataframe to be filtered.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param column: The column to be filtered on.
    :type column: str
    :param value: The value to be used to filter.
    :return: The filtered dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """

    return df[column] == value


def columncontains(df, column, value):
    """
    Filter on whether column contains a given value

    :param df: The dataframe to be filtered.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param column: The column to be filtered on.
    :type column: str
    :param value: The value to be used to filter.
    :return: The filtered dataframe.
    :rtype: pandas.DataFrame or lynguine.data.CustomDataFrame
    """
    colis = columnis(df, column, value)
    return colis | df[column].apply(
        lambda x: x == value or (hasattr(x, "__contains__") and value in x)
    )
