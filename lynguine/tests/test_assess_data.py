# tests/test_assess_data.py

import pytest
import lynguine.assess.data
import lynguine.config.interface
import pandas as pd
import numpy as np

from deepdiff import DeepDiff


# Utility function to create test DataFrames
def create_test_dataframe(colspecs="cache"):
    return lynguine.assess.data.CustomDataFrame({'A': [1, 2, 3], 'B': [4, 5, 6]}, colspecs=colspecs)

def create_test_dataframe2(colspecs={"parameters" : ["A"], "writeseries" : ["B"]}):
    return lynguine.assess.data.CustomDataFrame({'A': [1, 1, 1], 'B': [4, 5, 6]}, colspecs=colspecs)

def create_test_dataframe3(colspecs="data"):
    df = pd.DataFrame({'A': [1, 2, 3], 'B': [4, 5, 6]}, index=[3, 4, 5])
    return lynguine.assess.data.CustomDataFrame(df, colspecs=colspecs)


def create_merged_dataframe():
    # Sample data for creating a CustomDataFrame instance
    data = {"A": [1, 2], "B": [3, 4], "C": [5, 5], "D": [6, 6], "E": [7, 7], "F": [8, 8]}
    colspecs = {"input": ["A", "B"], "output": ["C", "D"], "parameters": ["E", "F"]}
    
    return lynguine.assess.data.CustomDataFrame(data, colspecs=colspecs)

def create_series_dataframe():
    # Sample data for creating a CustomDataFrame instance
    data = {"A": [1, 2], "B": [3, 4], "C": [5, 5], "D": [6, 6], "E": [7, 7], "F": [8, 8]}
    colspecs = {"input": ["A", "B"], "output": ["C", "D"], "writeseries": ["E", "F"]}
    
    return lynguine.assess.data.CustomDataFrame(data, colspecs=colspecs)


# test creation of a dataframe
def test_dataframe_creation():
    df = create_test_dataframe()
    assert isinstance(df, lynguine.assess.data.CustomDataFrame)
    assert df.shape == (3, 2)

# test creation of an empty dataframe
def test_empty_dataframe_creation():
    df = lynguine.assess.data.CustomDataFrame({})
    assert isinstance(df, lynguine.assess.data.CustomDataFrame)
    assert df.empty

# Test column access to data frame
def test_column_access():
    df = create_test_dataframe()
    assert all(df['A'] == pd.Series(data=[1, 2, 3], index=df.index, name="A"))

def test_row_access():
    df = create_test_dataframe()
    assert all(df.loc[0] == [1, 4])

# Mathematical Operations
def test_sum():
    df = create_test_dataframe()
    assert df.sum().equals(lynguine.assess.data.CustomDataFrame({'A': 6, 'B': 15}))

def test_mean():
    df = create_test_dataframe()
    assert df.mean().equals(lynguine.assess.data.CustomDataFrame({'A': 2.0, 'B': 5.0}))

# Merging and Joining
def test_concat():
    df1 = create_test_dataframe()
    df2 = create_test_dataframe()
    result = lynguine.assess.data.concat([df1, df2])
    # Because the two dataframes have the same indices
    assert list(result.colspecs.keys()) == ["series_cache"]
    assert result.colspecs["series_cache"] == ["A", "B"]
    assert result.shape == (3, 2) # TK Assuming we are counting one row per index.

    df2 = create_test_dataframe3()
    result = lynguine.assess.data.concat([df1, df2])
    # Because the two dataframes have different indices
    assert list(result.colspecs.keys()) == ["cache"]
    assert result.colspecs["cache"] == ["A", "B"]
    assert result.shape == (6, 2) 

def test_merge():
    df1 = lynguine.assess.data.CustomDataFrame({'key': ['K0', 'K1', 'K2'], 'A': ['A0', 'A1', 'A2']}, colspecs="input")
    df2 = lynguine.assess.data.CustomDataFrame({'key': ['K0', 'K1', 'K2'], 'A': ['A0', 'A1', 'A2'], 'B': ["B0", "B1", "B2"]}, colspecs="output")
    
    result = df1.merge(df2, on='key')
    assert result.equals(lynguine.assess.data.CustomDataFrame({'key': ['K0', 'K1', 'K2'], 'A_x': ['A0', 'A1', 'A2'], 'A_y': ['A0', 'A1', 'A2'], 'B': ['B0', 'B1', 'B2']}))
    diff = DeepDiff(result.colspecs, {"input" : ["key", "A_x"], "output" : ["A_y", "B"]})
    assert not diff, "The column specifications don't match in merge"

# test join
def test_join():
    df1 = lynguine.assess.data.CustomDataFrame({'key': ['K0', 'K1', 'K2'], 'A': ['A0', 'A1', 'A2']}, colspecs="input")
    df2 = lynguine.assess.data.CustomDataFrame({'key': ['K0', 'K1', 'K2'], 'A': ['A0', 'A1', 'A2'], 'B': ["B0", "B1", "B2"]}, colspecs="output")
    
    result = df1.join(df2, lsuffix="_1", rsuffix="_2")
    assert result.equals(lynguine.assess.data.CustomDataFrame({'key_1': ['K0', 'K1', 'K2'], 'A_1': ['A0', 'A1', 'A2'], 'key_2': ['K0', 'K1', 'K2'], 'A_2': ['A0', 'A1', 'A2'], 'B': ['B0', 'B1', 'B2']}))
    diff = DeepDiff(result.colspecs, {"input" : ["key_1", "A_1"], "output" : ["key_2", "A_2", "B"]})
    assert not diff, "The column specifications don't match in join"


# def test_to_flow_valid_output(mocker):
#     mocker.patch('lynguine.access.io.write_data')
#     test_df = lynguine.assess.data.CustomDataFrame({})
#     test_df._d = {'output': 'some_data'}
    
#     interface = {'output': {'param1': 'value1'}}
    
#     test_df.to_flow(interface)
#     lynguine.access.io.write_data.assert_called_with('some_data', {'param1': 'value1'})

def test_to_flow_invalid_interface():
    test_df = lynguine.assess.data.CustomDataFrame({})
    test_df.types = {'output': ['output_type']}
    
    with pytest.raises(ValueError):
        test_df.to_flow(None)  # None is not a valid interface

def test_to_flow_no_output_data(mocker):
    mocker.patch('lynguine.assess.data.log.warning')
    test_df = lynguine.assess.data.CustomDataFrame({})
    test_df._d = {'non_output_type': 'some_data'}
    
    interface = {'output_type': [{'param1': 'value1'}]}
    
    test_df.to_flow(interface)
    lynguine.assess.data.log.warning.assert_called()

def test_to_flow_no_data_is_none(mocker):
    mocker.patch('lynguine.assess.data.log.warning')
    test_df = lynguine.assess.data.CustomDataFrame({})
    test_df._d = {'non_output_type': None}
    
    interface = {'output_type': [{'param1': 'value1'}]}
    
    test_df.to_flow(interface)
    lynguine.assess.data.log.warning.assert_called()
    
def test_to_flow_error_in_write_data(mocker):
    mocker.patch('lynguine.access.io.write_data', side_effect=Exception("Test error"))
    mocker.patch('lynguine.assess.data.log.error')
    test_df = lynguine.assess.data.CustomDataFrame({})
    test_df._d = {'output': 'some_data'}
    
    interface = {'output': [{'param1': 'value1'}]}
    
    test_df.to_flow(interface)
    lynguine.assess.data.log.error.assert_called()
    
@pytest.fixture
def valid_local_settings():
    # Return a sample interface object that is valid
    return lynguine.config.interface.Interface(
        {
            "input":
            {
                "type" : "local",
                "index" : "index",
                "data" : [
                    {
                        'index': 'indexValue',
                        'key1': 'value1',
                        'key2': 'value2',
                        'key3': 'value3',
                    }],
                "select" : 'indexValue'
            }
        },
        user_file="test.yml",
        directory=".",
    )
@pytest.fixture
def valid_local_select_settings():
    # Return a sample interface object that is valid
    return lynguine.config.interface.Interface(
        {
            "parameters":
            {
                "type" : "local",
                "index" : "index",
                "select" : "indexValue2",
                "data" : [
                    {
                        'index': 'indexValue',
                        'key1': 'value1',
                        'key2': 'value2',
                        'key3': 'value3',
                    },
                    {
                        'index': 'indexValue2',
                        'key1': 'value1row2',
                        'key2': 'value2row2',
                        'key3': 'value3row2',
                    }],
            }
        },
        user_file="test.yml",
        directory=".",
    )

# test from_flow with a valid setting that specifies local data.
def test_from_flow_with_valid_settings(valid_local_settings):
    cdf = lynguine.assess.data.CustomDataFrame.from_flow(valid_local_settings)
    assert isinstance(cdf, lynguine.assess.data.CustomDataFrame)
    assert cdf == lynguine.assess.data.CustomDataFrame(pd.DataFrame({'key1': 'value1', 'key2' : 'value2', 'key3': 'value3'}, index=['indexValue']))
    assert cdf.colspecs == {"input" : ["key1", "key2", "key3"]}

# test from_flow with a valid setting that specifies local data.
def test_from_flow_with_valid_select_settings(valid_local_select_settings):
    cdf = lynguine.assess.data.CustomDataFrame.from_flow(valid_local_select_settings)
    assert isinstance(cdf, lynguine.assess.data.CustomDataFrame)
    assert cdf == lynguine.assess.data.CustomDataFrame(pd.DataFrame({'key1': 'value1row2', 'key2' : 'value2row2', 'key3': 'value3row2'}, index=[0]))
    assert cdf.colspecs == {"parameters" : ["key1", "key2", "key3"]}


def test_parameters_accept_none_without_isnan():
    """Empty-input flows reconstruct from constants; None must not hit np.isnan."""
    data = pd.DataFrame({"pca_dim": [None], "model": ["x"]})
    cdf = lynguine.assess.data.CustomDataFrame(
        data, colspecs={"parameters": ["pca_dim", "model"]}
    )
    assert pd.isna(cdf._d["parameters"]["pca_dim"])
    assert cdf._d["parameters"]["model"] == "x"


def test_parameters_empty_dataframe_sets_none():
    data = pd.DataFrame(columns=["pca_dim", "model"])
    cdf = lynguine.assess.data.CustomDataFrame(
        data, colspecs={"parameters": ["pca_dim", "model"]}
    )
    assert cdf._d["parameters"]["pca_dim"] is None
    assert cdf._d["parameters"]["model"] is None


def _parameter_frame(values, index=None):
    data = pd.DataFrame({"p": pd.Series(values, dtype=object)})
    if index is not None:
        data.index = index
    return lynguine.assess.data.CustomDataFrame(
        data, colspecs={"parameters": ["p"]}
    )


def test_parameters_one_row_list_value():
    """Issue #150: a one-row constants frame with a list cell must load."""
    cdf = _parameter_frame([["latex_decoded"]], index=["constants"])
    assert cdf._d["parameters"]["p"] == ["latex_decoded"]


def test_parameters_multi_row_identical_list_values():
    cdf = _parameter_frame([["a", "b"], ["a", "b"], ["a", "b"]])
    assert cdf._d["parameters"]["p"] == ["a", "b"]


def test_parameters_multi_row_differing_list_values_raise():
    with pytest.raises(ValueError, match="not all the same"):
        _parameter_frame([["a"], ["b"]])


def test_parameters_dict_values_compare_as_values():
    cdf = _parameter_frame([{"k": 1}, {"k": 1}])
    assert cdf._d["parameters"]["p"] == {"k": 1}
    with pytest.raises(ValueError, match="not all the same"):
        _parameter_frame([{"k": 1}, {"k": 2}])


def test_parameters_array_values_compare_as_values():
    cdf = _parameter_frame([np.array([1, 2]), np.array([1, 2])])
    assert list(cdf._d["parameters"]["p"]) == [1, 2]
    with pytest.raises(ValueError, match="not all the same"):
        _parameter_frame([np.array([1, 2]), np.array([1, 3])])
    with pytest.raises(ValueError, match="not all the same"):
        _parameter_frame([np.array([1, 2]), np.array([1, 2, 3])])


def test_parameters_scalar_columns_unchanged():
    data = pd.DataFrame({"p": [3, 3], "q": ["x", "x"]})
    cdf = lynguine.assess.data.CustomDataFrame(
        data, colspecs={"parameters": ["p", "q"]}
    )
    assert cdf._d["parameters"]["p"] == 3
    assert cdf._d["parameters"]["q"] == "x"
    with pytest.raises(ValueError, match="not all the same"):
        lynguine.assess.data.CustomDataFrame(
            pd.DataFrame({"p": [3, 4]}), colspecs={"parameters": ["p"]}
        )


def test_parameters_mixed_missing_values_are_equal():
    cdf = _parameter_frame([None, np.nan])
    assert pd.isna(cdf._d["parameters"]["p"])
    with pytest.raises(ValueError, match="not all the same"):
        _parameter_frame([None, "x"])


def test_from_flow_empty_input_then_null_constant(tmp_path):
    """02_embed: empty chunks.yml then constants with embed_pca_dim: null."""
    (tmp_path / "chunks.yml").write_text("[]\n")
    (tmp_path / "constants.yml").write_text(
        "- index: dialogue-v1\n  model: x\n  pca_dim: null\n"
    )
    interface = lynguine.config.interface.Interface(
        {
            "input": {
                "type": "yaml",
                "filename": "chunks.yml",
                "directory": str(tmp_path),
                "index": "id",
            },
            "constants": {
                "type": "yaml",
                "filename": "constants.yml",
                "directory": str(tmp_path),
                "index": "index",
                "select": "dialogue-v1",
            },
        },
        user_file="test.yml",
        directory=str(tmp_path),
    )
    cdf = lynguine.assess.data.CustomDataFrame.from_flow(interface)
    assert isinstance(cdf, lynguine.assess.data.CustomDataFrame)
    assert pd.isna(cdf._d["constants"]["pca_dim"])
    assert cdf._d["constants"]["model"] == "x"
    
def test_valid_data_types_is_iterable_set():
    """Python 3.13 broke ``@classmethod`` + ``@property``; callers must get a set."""
    types = lynguine.assess.data.CustomDataFrame.valid_data_types()
    assert isinstance(types, (set, frozenset))
    assert "input" in types
    assert "output" in types
    # Attribute access without calling must not be used for membership.
    assert not isinstance(lynguine.assess.data.CustomDataFrame.valid_data_types, (set, frozenset))


def test_from_flow_with_invalid_type():
    with pytest.raises(ValueError):
        lynguine.assess.data.CustomDataFrame.from_flow("not-a-dictionary")

def test_from_flow_with_missing_keys():
    incomplete_settings = lynguine.config.interface.Interface(
        {
            # Settings with missing keys
            "key1": "value1",
        },
        user_file="test.yml",
        directory="."
    )
    with pytest.raises(ValueError):
        lynguine.assess.data.CustomDataFrame.from_flow(incomplete_settings)

def test_from_flow_with_empty_settings():
    cdf = lynguine.assess.data.CustomDataFrame.from_flow(
        lynguine.config.interface.Interface(
            {
                "globals":
                {"type" : "local",
                 "data" : {},
                 "index" : "index"}},
            user_file="test.yml",
            directory="."
        )
    )
    
    # Assert the result is as expected (empty dataframe, etc.)
    assert isinstance(cdf, lynguine.assess.data.CustomDataFrame)
    assert cdf.empty


    
# Grouping and Sorting
def test_groupby_sum():
    df = lynguine.assess.data.CustomDataFrame({'A': ['foo', 'bar', 'foo', 'bar'], 'B': [1, 2, 3, 4]})
    grouped = df.groupby('A').sum()
    assert grouped.equals(pd.DataFrame({'B': [6, 4]}, index=pd.Index(['bar', 'foo'], name="A")))

def test_sort_values():
    df = create_test_dataframe()
    sorted_df = df.sort_values(by='B', ascending=False)
    assert sorted_df.equals(lynguine.assess.data.CustomDataFrame(pd.DataFrame({'A': [3, 2, 1], 'B': [6, 5, 4]}, index=sorted_df.index)))

# I/O Operations (Example: CSV)
def test_to_csv(tmpdir):
    df = create_test_dataframe()
    file_path = tmpdir.join('test.csv')
    df.to_csv(file_path)
    loaded_df = lynguine.assess.data.CustomDataFrame.from_csv(file_path, index_col=0)
    assert df.equals(loaded_df)

# Handling Missing Data
def test_fillna():
    df = lynguine.assess.data.CustomDataFrame({'A': [1, np.nan, 2], 'B': [np.nan, 2, 3]})
    filled_df = df.fillna(0)
    assert filled_df.equals(lynguine.assess.data.CustomDataFrame(pd.DataFrame({'A': [1.0, 0.0, 2.0], 'B': [0.0, 2.0, 3.0]}, index=df.index)))

# Advanced Features (Example: Pivot Table)
def test_pivot_table():
    df = lynguine.assess.data.CustomDataFrame({'A': ['foo', 'foo', 'foo', 'bar', 'bar', 'bar'],
                         'B': ['one', 'one', 'two', 'two', 'one', 'one'],
                         'C': np.random.randn(6),
                         'D': np.random.randn(6)})
    table = df.pivot_table(values='D', index=['A', 'B'], columns=['C'])
    assert isinstance(table, lynguine.assess.data.CustomDataFrame)

def create_sample_dataframes():
    return {
        'df1': pd.DataFrame({'A': [1, 2, 3], 'B': ['x', 'y', 'z']}),
        'df2': pd.DataFrame({'B': [4.0, 5.0, 6.0], 'C': [True, False, True]})
    }

def test_dtypes_with_consistent_columns():
    data = create_sample_dataframes()
    custom_df = lynguine.assess.data.CustomDataFrame(data["df1"])
    # CIP-0023: undeclared string columns in the store are object, independent
    # of whether pandas inferred object or StringDtype on construction.
    assert custom_df.dtypes["A"] == np.dtype("int64")
    assert custom_df.dtypes["B"] == object
    assert list(custom_df.to_pandas()["B"]) == ["x", "y", "z"]

    custom_df = lynguine.assess.data.CustomDataFrame(data["df2"])
    assert custom_df.dtypes["B"] == np.dtype("float64")
    assert custom_df.dtypes["C"] == np.dtype("bool")


def test_dtypes_with_empty_dataframe():
    data = {'df1': pd.DataFrame()}
    custom_df = lynguine.assess.data.CustomDataFrame(data)
    assert custom_df.dtypes.empty

def test_dtypes_with_no_subframes():
    custom_df = lynguine.assess.data.CustomDataFrame({})
    assert custom_df.dtypes.empty
    
# Edge Cases and Error Handling
def test_invalid_data_creation():
    with pytest.raises(ValueError):
        df = lynguine.assess.data.CustomDataFrame({'A': [1, 2], 'B': [3, 4, 5]})


# Test ismutable method
def test_ismutable():
    custom_df = create_test_dataframe(colspecs="input")
    assert custom_df.ismutable("A") == False
    custom_df = create_test_dataframe(colspecs="output")
    assert custom_df.ismutable('B') == True
    custom_df = create_test_dataframe2()
    assert custom_df.ismutable('A') == True

# Test mutable property
def test_mutable():
    custom_df = create_test_dataframe(colspecs="input")
    custom_df.autocache=False
    assert custom_df.mutable == False
    custom_df = create_test_dataframe(colspecs="output")
    assert custom_df.mutable == True

# Test isseries method
def test_isseries_by_colspecs_type():
    custom_df = create_test_dataframe(colspecs="output")
    assert custom_df.isseries("A") == False
    custom_df = create_test_dataframe(colspecs="series")
    assert custom_df.isseries('B') == True
    custom_df = create_test_dataframe2()
    assert custom_df.isseries('A') == False
    
    
# Test _col_source method
def test_col_source():
    custom_df = create_test_dataframe(colspecs={"input": ["A"], "output": ["B"]})
    assert custom_df._col_source('A') == 'input'
    assert custom_df._col_source('B') == 'output'
    custom_df = create_test_dataframe(colspecs={"writeseries": ["A"], "cache": ["B"]})
    assert custom_df._col_source('A') == 'writeseries'
    assert custom_df._col_source('B') == 'cache'  # Assuming autocache is True

# Test isparameter method
def test_isparameter():
    custom_df = create_test_dataframe2(colspecs={"globals": ["A"], "writeseries": ["B"]})
    assert custom_df.isparameter('A') == True
    assert custom_df.isparameter('B') == False

# Test isseries method
def test_isseries():
    custom_df = create_test_dataframe2(colspecs={"globals": ["A"], "writeseries": ["B"]})
    assert custom_df.isseries('A') == False
    assert custom_df.isseries('B') == True


        
# Test get_selectors()
def test_get_selectors():
    custom_df = create_merged_dataframe()
    assert custom_df.get_selectors() == []

    custom_df = create_series_dataframe()
    assert custom_df.get_selectors() == ["E", "F"]
    
# Test loc accessor
def test_loc_accessor():
    # Test accessing and setting multiple elements
    custom_df = create_merged_dataframe()
    custom_df.loc[0, ["C", "D"]] = [10, 20]
    assert all(custom_df.loc[0, ["C", "D"]] == [10, 20])

    # Test accessing 'parameters' type data
    assert custom_df.loc[0, "E"] == 7

    # Test error when modifying 'parameters' with different values
    with pytest.raises(ValueError):
        custom_df.loc[:, "E"] = [2, 3]

    # Test setting value in 'output' type
    custom_df.loc[1, "C"] = 30
    assert custom_df.loc[1, "C"] == 30

    # Test error when modifying 'input' type
    with pytest.raises(KeyError):
        custom_df.loc[0, "A"] = 50

# Test iloc accessor
def test_iloc_accessor():
    # Test accessing multiple elements by integer location
    custom_df = create_merged_dataframe()
    assert all(custom_df.iloc[0, [2, 3]] == [10, 20])

    # Test error on invalid index
    with pytest.raises(IndexError):
        _ = custom_df.iloc[2, 0]

    # Test accessing 'parameters' type data
    assert custom_df.iloc[1, 4] == 7

    # Test error when modifying 'parameters' with different values
    with pytest.raises(ValueError):
        custom_df.iloc[:, 4] = [2, 3]

    # Test setting value in 'output' type
    custom_df.iloc[1, 2] = 30
    assert custom_df.loc[1, "C"] == 30

    # Test error when modifying 'input' type
    with pytest.raises(KeyError):
        custom_df.iloc[0, 0] = 50
        

# Test at accessor
def test_at_accessor():
    # Test accessing single element
    custom_df = create_merged_dataframe()
    assert custom_df.at[0, "A"] == 1

    # Test setting single element in 'output' type
    custom_df.at[1, "C"] = 40
    assert custom_df.at[1, "C"] == 40

    # Test error when modifying 'input' type
    with pytest.raises(KeyError):
        custom_df.at[0, "B"] = 60


def test_iloc():
    df = create_test_dataframe()
    assert df.iloc[1].equals(lynguine.assess.data.CustomDataFrame(pd.DataFrame({'A': 2, 'B': 5}, index=df.index[1:2])))

def test_boolean_indexing():
    df = create_test_dataframe()
    result = df[df['A'] > 1]
    assert result.equals(lynguine.assess.data.CustomDataFrame(pd.DataFrame({'A': [2, 3], 'B': [5, 6]}, index=result.index)))

# Handling Time Series Data
def test_time_series_indexing():
    time_index = pd.date_range('2020-01-01', periods=3)
    df = lynguine.assess.data.CustomDataFrame(pd.DataFrame({'A': [1, 2, 3]}, index=time_index))
    result = df.loc['2020-01']
    assert len(result) == 3  # Assuming daily data for January 2020

# Data Cleaning
def test_drop_duplicates():
    df = lynguine.assess.data.CustomDataFrame({'A': [1, 1, 2], 'B': [3, 3, 4]})
    result = df.drop_duplicates()
    assert result.equals(lynguine.assess.data.CustomDataFrame(pd.DataFrame({'A': [1, 2], 'B': [3, 4]}, index=result.index)))

# Performance Testing
@pytest.mark.slow
def test_large_dataframe_performance():
    large_df = lynguine.assess.data.CustomDataFrame({'A': range(1000000)})
    result = large_df.sum()
    # Include some form of performance assertion or benchmarking here

# Compatibility with Pandas
def test_compatibility_with_pandas():
    pandas_df = pd.DataFrame({'A': [1, 2, 3]})
    ndl_df = lynguine.assess.data.CustomDataFrame({'A': [1, 2, 3]})
    assert pandas_df.equals(ndl_df.to_pandas())  # Assuming to_pandas() converts lynguine DataFrame to Pandas DataFrame

# Testing for Exceptions
def test_out_of_bounds_access():
    df = create_test_dataframe()
    with pytest.raises(IndexError):
        _ = df.iloc[10]


# Test __len__ with different sizes of data
def test_len_empty_df():
    data = {}  # Assuming empty DataFrame
    custom_df = lynguine.assess.data.CustomDataFrame(data)
    assert len(custom_df) == 0

def test_len_non_empty_df():
    data = {"col1": [1, 2, 3], "col2": [4, 5, 6]}
    custom_df = lynguine.assess.data.CustomDataFrame(data)
    assert len(custom_df) == 3

def test_len_single_row_df():
    data = {"col1": [1], "col2": [2]}
    custom_df = lynguine.assess.data.CustomDataFrame(data)
    assert len(custom_df) == 1

def test_len_with_series_data():
    data = {"col1": pd.Series([1, 2, 3]), "col2": pd.Series([4, 5, 6])}
    custom_df = lynguine.assess.data.CustomDataFrame(data)
    assert len(custom_df) == 3

def test_len_with_mixed_data_types():
    data = {
        "col1": [1, 2, 3],
        "col2": pd.Series([4, 5, 6]),
        "col3": ["two", "four", "six"],
    }
    custom_df = lynguine.assess.data.CustomDataFrame(data)
    assert len(custom_df) == 3

@pytest.fixture
def custom_dataframe():
    # Setup for CustomDataFrame instance with initial data and columns
    df = lynguine.assess.data.CustomDataFrame([{"column1": "value1", "column2": "value2"}])
    df.set_column('column1')
    return df

# Test for set_value_column
def test_set_value_column(custom_dataframe):
    # Set a new value in column2
    custom_dataframe.set_value_column('new_value', 'column2')
    assert custom_dataframe.get_column() == 'column1'
    custom_dataframe.set_column('column2')
    assert custom_dataframe.get_value() == 'new_value'
    # Verify original column is restored

# Test for get_value_column
def test_get_value_column(custom_dataframe):
    # Retrieve value from column2
    value = custom_dataframe.get_value_column('column2')
    assert value == 'value2'
    # Verify original column is restored
    assert custom_dataframe.get_column() == 'column1'


def test_update_name_column_map(custom_dataframe):
    # Test updating with a new name-column pair
    custom_dataframe.update_name_column_map("var_name", "column_name")
    assert custom_dataframe._name_column_map["var_name"] == "column_name"
    assert custom_dataframe._column_name_map["column_name"] == "var_name"

    # Test updating with an existing column but a new name
    with pytest.raises(ValueError):
        custom_dataframe.update_name_column_map("new_var_name", "column_name")

def test_update_name_column_map_override_auto_generated(custom_dataframe):
    """Test that lynguine is strict and does not allow overriding auto-generated mappings."""
    from lynguine.util.misc import to_camel_case
    
    # Create a column name with invalid characters that will be auto-generated
    invalid_column = "What is your name (primary organiser and point of contact)?"
    auto_generated_name = to_camel_case(invalid_column)
    
    # First, simulate auto-generation by manually adding the auto-generated mapping
    custom_dataframe.update_name_column_map(auto_generated_name, invalid_column)
    assert custom_dataframe._name_column_map[auto_generated_name] == invalid_column
    assert custom_dataframe._column_name_map[invalid_column] == auto_generated_name
    
    # Now test that lynguine is strict and does NOT allow overriding the auto-generated mapping
    explicit_name = "Name"
    with pytest.raises(ValueError, match="Column.*already exists in the name-column map"):
        custom_dataframe.update_name_column_map(explicit_name, invalid_column)
    
    # The old auto-generated mapping should still be there (no override happened)
    assert auto_generated_name in custom_dataframe._name_column_map

def test_update_name_column_map_prevent_user_override(custom_dataframe):
    """Test that user-defined mappings cannot be overridden accidentally."""
    # Create a user-defined mapping
    custom_dataframe.update_name_column_map("userVar", "userColumn")
    
    # Try to override with a different name - this should fail
    with pytest.raises(ValueError, match="already exists in the name-column map"):
        custom_dataframe.update_name_column_map("differentVar", "userColumn")

def test_default_mapping(custom_dataframe):
    custom_dataframe._name_column_map = {"var1": "column1", "var2": "column2"}
    assert custom_dataframe._default_mapping() == {"var1": "column1", "var2": "column2"}

def test_mapping_with_default(custom_dataframe):
    # First set up the name-column mapping
    custom_dataframe.update_name_column_map("var1", "column1")
    custom_dataframe.update_name_column_map("var2", "column2")
    
    # Set up the data
    custom_dataframe.set_column("column1")
    custom_dataframe.set_value("value1")
    custom_dataframe.set_column("column2")
    custom_dataframe.set_value("value2")
    
    mapping_result = custom_dataframe.mapping()
    assert mapping_result == {"var1": "value1", "var2": "value2"}

def test_mapping_with_provided_series(custom_dataframe):
    # First set up the name-column mapping
    custom_dataframe.update_name_column_map("var1", "column1")
    custom_dataframe.update_name_column_map("var2", "column2")
    
    provided_series = pd.Series({"column1": "value1", "column2": "value2"})
    mapping_result = custom_dataframe.mapping(series=provided_series)
    assert mapping_result == {"var1": "value1", "var2": "value2"}

def test_mapping_nan_removal(custom_dataframe):
    # First set up the name-column mapping
    custom_dataframe.update_name_column_map("var1", "column1")
    custom_dataframe.update_name_column_map("var2", "column2")
    
    # Set up the data with a NaN value
    custom_dataframe.set_column("column1")
    custom_dataframe.set_value("value1")
    custom_dataframe.set_column("column2")
    custom_dataframe.set_value(None)
    
    mapping_result = custom_dataframe.mapping()
    assert mapping_result == {"var1": "value1"} 

def test_mapping_with_index_name(custom_dataframe):
    # Create a DataFrame with a named index
    df = pd.DataFrame({'col1': [1, 2, 3]}, index=pd.Index([1, 2, 3], name='test_index'))
    cdf = lynguine.assess.data.CustomDataFrame(df)
    
    # Set up the name-column mapping
    cdf.update_name_column_map("var1", "col1")
    
    # Test that index name is automatically included in mapping
    mapping = cdf.mapping()
    assert 'test_index' in mapping
    assert mapping['test_index'] == 1  # The first index value
    assert mapping['var1'] == 1  # The first column value

# Test for viewer_to_value with a single dict viewer
def test_viewer_to_value_single_dict(custom_dataframe):
    viewer = {'field': 'column1'}
    value = custom_dataframe.viewer_to_value(viewer)
    assert value == 'value1\n\n'  # Assuming new lines are added after each view

# Test for viewer_to_value with a list of dict viewers
def test_viewer_to_value_list_of_dicts(custom_dataframe):
    viewer = [{'field': 'column1'}, {'field': 'column2'}]
    value = custom_dataframe.viewer_to_value(viewer)
    assert value == 'value1\n\nvalue2\n\n'

# Test for viewer_to_value with an empty viewer
def test_viewer_to_value_empty(custom_dataframe):
    viewer = {}
    with pytest.raises(KeyError):
        value = custom_dataframe.viewer_to_value(viewer)

# Test view_to_value with a simple dict
def test_view_to_value_dict(custom_dataframe):
    view = {'field': 'column1'}
    value = custom_dataframe.view_to_value(view)
    assert value == 'value1'

# Test view_to_value with invalid view format
def test_view_to_value_invalid(custom_dataframe):
    view = 'invalid_view'
    with pytest.raises(TypeError):
        custom_dataframe.view_to_value(view)

# Test view_to_value with conditions
def test_view_to_value_with_conditions(custom_dataframe):
    view = {'field': 'column1', 'conditions': [{'present': {'field': 'column1'}}]}
    value = custom_dataframe.view_to_value(view)
    assert value == 'value1'

# Test summary_viewer_to_value with a single dict viewer
def test_summary_viewer_to_value_single_dict(custom_dataframe):
    viewer = {'field': 'column1'}
    value = custom_dataframe.summary_viewer_to_value(viewer)
    assert value == 'value1\n\n'  # Assuming summary views add new lines as well

# Test view_to_tmpname with various view types
def test_view_to_tmpname(custom_dataframe):
    view = {'field': 'column1'}
    tmpname = custom_dataframe.view_to_tmpname(view)
    assert tmpname == 'column1'  # Assuming to_camel_case function converts it to camel case

# Fixture to create a sample CustomDataFrame for testing
@pytest.fixture
def sample_custom_dataframe():
    data = pd.DataFrame({
        'A': [1, 2, 3],
        'B': [4, 5, 6],
        'C': [7, 8, 9]
    })
    return lynguine.assess.data.CustomDataFrame(data)

# Test cases for _convert_numpy_array method
def test_convert_numpy_array_shape_match(sample_custom_dataframe):
    array = np.array([[10, 11, 12], [13, 14, 15], [16, 17, 18]])
    result = sample_custom_dataframe._convert_numpy_array(array)
    assert result.to_pandas().equals(pd.DataFrame(array, index=sample_custom_dataframe.index, columns=sample_custom_dataframe.columns))

# Test cases for _convert_numpy_array method with different array shapes    
def test_convert_numpy_array_single_dimensional(sample_custom_dataframe):
    array = np.array([10, 11, 12])
    result = sample_custom_dataframe._convert_numpy_array(array)
    expected_df = pd.DataFrame(array, index=sample_custom_dataframe.index, columns=['A'])
    assert result.to_pandas().equals(expected_df)
     
def test_convert_numpy_array_single_row(sample_custom_dataframe):
    array = np.array([[10, 11, 12]])
    result = sample_custom_dataframe._convert_numpy_array(array)
    expected_df = pd.DataFrame(array, index=[sample_custom_dataframe.get_index()], columns=sample_custom_dataframe.columns)
    assert result.to_pandas().equals(expected_df)

def test_convert_numpy_array_single_column(sample_custom_dataframe):
    array = np.array([[10], [11], [12]])
    result = sample_custom_dataframe._convert_numpy_array(array)
    expected_df = pd.DataFrame(array, index=sample_custom_dataframe.index, columns=['A'])
    assert result.to_pandas().equals(expected_df)

def test_convert_numpy_array_incompatible_shape(sample_custom_dataframe):
    array = np.array([[10, 11], [12, 13], [14, 15]])
    with pytest.raises(ValueError, match="NumPy array shape is not compatible with CustomDataFrame."):
        sample_custom_dataframe._convert_numpy_array(array)

def test_convert_numpy_array_width_mismatch(sample_custom_dataframe):
    array = np.array([[10, 11]])
    with pytest.raises(ValueError, match="NumPy array width doesn't match CustomDataFrame array width."):
        sample_custom_dataframe._convert_numpy_array(array)

def test_convert_numpy_array_depth_mismatch(sample_custom_dataframe):
    array = np.array([[10], [11]])
    with pytest.raises(ValueError, match="NumPy array depth doesn't match CustomDataFrame array depth."):
        sample_custom_dataframe._convert_numpy_array(array)

def test_get_input_columns(sample_custom_dataframe):
    assert sample_custom_dataframe.get_input_columns() == []
    df = lynguine.assess.data.CustomDataFrame({'A': [1, 1, 2], 'B': [3, 3, 4]}, colspecs={"input": ["A"], "output": ["B"]})
    assert df.get_input_columns() == ["A"]
    df = lynguine.assess.data.CustomDataFrame({'A': [1, 1, 2], 'B': [3, 3, 4], 'C' : [5, 5, 6]}, colspecs={"input": ["A", "C"], "output": ["B"]})
    assert df.get_input_columns() == ["A", "C"]

def test_get_type_columns():
    
    types = lynguine.assess.data.CustomDataFrame.types.keys()
    for col_type in types:
        for typ in lynguine.assess.data.CustomDataFrame.types[col_type]:
            other_type = "output"
            if col_type == "output":
                other_type = "input"
            if typ in  lynguine.assess.data.CustomDataFrame.types["parameters"]:
                df = lynguine.assess.data.CustomDataFrame({'A': [1, 1, 1], 'B': [3, 3, 4], 'C' : [5, 5, 5]}, colspecs={typ: ["A", "C"], other_type: ["B"]})
            else:
                df = lynguine.assess.data.CustomDataFrame({'A': [1, 1, 2], 'B': [3, 3, 4], 'C' : [5, 5, 6]}, colspecs={typ: ["A", "C"], other_type: ["B"]})
            
            assert df.get_type_columns(col_type) == ["A", "C"]


def test_get_column_type():
    types = lynguine.assess.data.CustomDataFrame.types.keys()
    for col_type in types:
        for typ in lynguine.assess.data.CustomDataFrame.types[col_type]:
            other_type = "output"
            if col_type == "output":
                other_type = "input"
            if typ in  lynguine.assess.data.CustomDataFrame.types["parameters"]:
                df = lynguine.assess.data.CustomDataFrame({'A': [1, 1, 1], 'B': [3, 3, 4], 'C' : [5, 5, 5]}, colspecs={typ: ["A", "C"], other_type: ["B"]})
            else:
                df = lynguine.assess.data.CustomDataFrame({'A': [1, 1, 2], 'B': [3, 3, 4], 'C' : [5, 5, 6]}, colspecs={typ: ["A", "C"], other_type: ["B"]})

            assert df.get_column_type("A") == typ
            assert df.get_column_type("B") == other_type
            assert df.get_column_type("C") == typ
            

@pytest.fixture
def sample_df():
    data = pd.DataFrame({
        'A': [1, 2, 3, 3],
        'B': [4, 5, 6, 6],
        'C': [7, 8, 9, 9],
        'D': [10, 11, 12, 13],
    }, index = [0, 1, 2, 2])
    
    colspecs = {
        'input': ['A', 'B'],
        'output': ['C'],
        'series': ['D'],
    }

    return lynguine.assess.data.CustomDataFrame(data, colspecs=colspecs)

def test_getitem_respects_colspecs(sample_df):
    assert isinstance(sample_df['D'], pd.Series)
    assert len(sample_df['D']) == 4

def test_setitem_updates_colspecs(sample_df):
    sample_df['E'] = pd.Series([14, 15, 16, 16], index=[0, 1, 2, 2])
    assert 'E' in sample_df._colspecs['cacheseries']
    sample_df['F'] = pd.Series([14, 15, 16], index=[0, 1, 2])
    assert 'F' in sample_df._colspecs['cache']
    
def test_merge_preserves_colspecs():
    df1 = lynguine.assess.data.CustomDataFrame({'A': [1, 2], 'B': [3, 4]}, colspecs={'input': ['A'], 'output': ['B']})
    df2 = lynguine.assess.data.CustomDataFrame({'B': [3, 4], 'C': [5, 6]}, colspecs={'input': ['B'], 'output': ['C']})
    merged = df1.merge(df2, on='B')
    assert set(merged._colspecs['input']) == {'A'}
    assert set(merged._colspecs['output']) == {'B', 'C'}

def test_mathematical_operations_preserve_colspecs(sample_df):
    result = sample_df + 1
    assert result._colspecs == sample_df._colspecs


def test_to_pandas_parameter_empty_list_broadcasts():
    """Empty list parameters must not 503 as a zero-length column."""
    rows = pd.DataFrame(
        {"filename": ["a.docx", "b.docx"]},
        index=pd.Index(["a", "b"], name="Name"),
    )
    params = pd.Series({"min_chunk_words": 4, "facilitator_names": []})
    cdf = lynguine.assess.data.CustomDataFrame(
        rows, colspecs={"input": ["filename"]}
    )
    cdf._d["parameters"] = params
    cdf._colspecs["parameters"] = list(params.index)

    out = cdf.to_pandas()
    assert len(out) == 2
    assert out.loc["a", "facilitator_names"] == []
    assert out.loc["b", "facilitator_names"] == []
    assert out.loc["a", "min_chunk_words"] == 4


def test_parameter_assign_kwargs_broadcasts_sequences_and_arrays():
    from lynguine.assess.data import _parameter_assign_kwargs

    df = pd.DataFrame({"x": [1, 2]}, index=["a", "b"])
    payload = _parameter_assign_kwargs(
        df,
        pd.Series(
            {
                "names": [],
                "tags": ("a",),
                "meta": {"k": 1},
                "flags": {1, 2},
                "vec": np.array([1, 2]),
                "scalar": 3,
            }
        ),
    )
    assert list(payload["names"]) == [[], []]
    assert list(payload["tags"]) == [("a",), ("a",)]
    assert list(payload["meta"]) == [{"k": 1}, {"k": 1}]
    assert list(payload["flags"]) == [{1, 2}, {1, 2}]
    assert all(isinstance(v, np.ndarray) for v in payload["vec"])
    assert payload["scalar"] == 3
    assert _parameter_assign_kwargs(df, {"plain": 1}) == {"plain": 1}


def test_to_pandas_overlapping_columns_keeps_earlier_flow():
    """input/output often share identity columns; to_pandas must not raise."""
    left = pd.DataFrame(
        {"givenName": ["Ada"], "score": [1]},
        index=pd.Index(["a"], name="id"),
    )
    right = pd.DataFrame(
        {"givenName": ["Ada"], "comment": ["ok"]},
        index=pd.Index(["a"], name="id"),
    )
    cdf = lynguine.assess.data.CustomDataFrame(
        left, colspecs={"input": ["givenName", "score"]}
    )
    cdf._d["output"] = right
    cdf._colspecs["output"] = ["givenName", "comment"]

    out = cdf.to_pandas()
    assert "givenName" in out.columns
    assert "score" in out.columns
    assert "comment" in out.columns
    assert out.loc["a", "givenName"] == "Ada"
    assert out.loc["a", "comment"] == "ok"


def test_to_pandas_includes_series_data(sample_df):
    pd_df = sample_df.to_pandas()
    assert 'D' in pd_df.columns
    assert len(pd_df['D']) == 4


def test_apply_respects_colspecs(sample_df):
    result = sample_df.apply(lambda x: x * 2 if x.name != 'D' else x)
    assert isinstance(result['D'], pd.Series)
    assert len(result['D']) == 4

            
import pytest
import pandas as pd
import numpy as np
from lynguine.assess.data import CustomDataFrame

def test_augment_with_df():
    # Create an initial CustomDataFrame
    initial_data = pd.DataFrame({
        'A': [1, 2, 3],
        'B': [4, 5, 6],
    })
    initial_colspecs = {'cache': ['A', 'B']}
    cdf = lynguine.assess.data.CustomDataFrame(initial_data, colspecs=initial_colspecs)

    # Test case 1: Augment with new columns
    new_data1 = pd.DataFrame({
        'C': [7, 8, 9],
        'D': [10, 11, 12],
    })
    new_colspecs1 = {'cache': ['C', 'D']}
    cdf.augment_with_df(new_data1, new_colspecs1)
    
    assert list(cdf.columns) == ['A', 'B', 'C', 'D']
    assert cdf.colspecs == {'cache': ['A', 'B', 'C', 'D']}
    assert list(cdf['C'].values) == [7, 8, 9]

    # Test case 2: Augment with a parameter column
    new_data2 = pd.DataFrame({
        'E': [13, 13, 13],
    })
    new_colspecs2 = {'parameters': ['E']}
    cdf.augment_with_df(new_data2, new_colspecs2)
    
    assert 'E' in cdf.columns
    assert cdf.colspecs['parameters'] == ['E']
    assert cdf['E'].unique() == [13]

    # Test case 3: Augment with a series column
    new_data3 = pd.DataFrame({
        'F': [14, 15, 16, 17],
    }, index=[0, 1, 2, 0])  # Note the repeated index
    new_colspecs3 = {'series': ['F']}
    cdf.augment_with_df(new_data3, new_colspecs3)
    
    assert 'F' in cdf.columns
    assert cdf.colspecs['series'] == ['F']
    assert len(cdf['F']) == 4

    # TK: Undecided about how to deal with this whether error or absorb with NaNs
    # Test case 4: Attempt to augment with non-matching data (should raise an error)
    #new_data4 = pd.DataFrame({
    #    'G': [18, 19],  # Note: only 2 rows
    #})
    #new_colspecs4 = {'cache': ['G']}
    #with pytest.raises(ValueError):
    #    cdf.augment_with_df(new_data4, new_colspecs4)

    # Test case 5: Augment with a column that already exists (should update the values)
    new_data5 = pd.DataFrame({
        'A': [100, 200, 300],
    })
    new_colspecs5 = {'cache': ['A']}
    with pytest.raises(ValueError):
        cdf.augment_with_df(new_data5, new_colspecs5)
    

@pytest.fixture
def sample_custom_df():
    df = pd.DataFrame({'A': [1, 2, 3], 'B': [4, 5, 6]}, index=['x', 'y', 'z'])
    cdf = CustomDataFrame(df, colspecs = {'input': ['A', 'B']})
    cdf.augment_with_df(pd.DataFrame({'C': [7, 8, 9], 'D': [10, 11, 12]}, index=['x', 'y', 'z']), 
                        colspecs = {'output': ['C', 'D']})
    cdf.augment_with_df(pd.DataFrame({'E': [13, 14, 15, 16], 'F': [17, 18, 19, 20]}, index=['x', 'y', 'z', 'x']),
                        colspecs = {'series': ['E', 'F']})
    cdf.augment_with_df(pd.DataFrame({'G': [21, 21, 21, 21], 'H': [22, 22, 22, 22]}, index=['x', 'y', 'z', 'x']), 
                        colspecs = {'parameters': ['G', 'H']})
    
    return cdf

def test_add_row_to_output(sample_custom_df):
    sample_custom_df.set_column('C')
    sample_custom_df.add_row('w', values={'C': 100, 'D': 200})
    assert 'w' in sample_custom_df._d['output'].index
    assert sample_custom_df._d['output'].loc['w', 'C'] == 100
    assert sample_custom_df._d['output'].loc['w', 'D'] == 200

def test_add_row_to_series(sample_custom_df):
    sample_custom_df.set_column('E')
    sample_custom_df.add_row('w', values={'E': 300, 'F': 400})
    assert 'w' in sample_custom_df._d['series'].index
    assert sample_custom_df._d['series'].loc['w', 'E'] == 300
    assert sample_custom_df._d['series'].loc['w', 'F'] == 400

def test_add_row_to_series_existing_index(sample_custom_df):
    sample_custom_df.set_column('E')
    sample_custom_df.add_row('x', values={'E': 500, 'F': 600})
    assert len(sample_custom_df._d['series'][sample_custom_df._d['series'].index == 'x']) == 3
    assert 500 in sample_custom_df._d['series'].loc['x', 'E'].values
    assert 600 in sample_custom_df._d['series'].loc['x', 'F'].values

def test_add_row_to_input_raises_error(sample_custom_df):
    sample_custom_df.set_column('A')
    with pytest.raises(ValueError, match="Cannot add row to input type"):
        sample_custom_df.add_row('w')

def test_add_row_to_parameters_raises_error(sample_custom_df):
    sample_custom_df.set_column('G')
    with pytest.raises(ValueError, match="Cannot add row to parameters type"):
        sample_custom_df.add_row('w')

def test_add_row_existing_index_non_series_raises_error(sample_custom_df):
    sample_custom_df.set_column('C')
    with pytest.raises(ValueError, match="Index \"x\" already exists"):
        sample_custom_df.add_row('x')

def test_add_row_without_values(sample_custom_df):
    sample_custom_df.set_column('C')
    sample_custom_df.add_row('w')
    assert 'w' in sample_custom_df._d['output'].index
    assert pd.isna(sample_custom_df._d['output'].loc['w', 'C'])
    assert pd.isna(sample_custom_df._d['output'].loc['w', 'D'])

def test_add_row_partial_values(sample_custom_df):
    sample_custom_df.set_column('C')
    sample_custom_df.add_row('w', values={'C': 100})
    assert 'w' in sample_custom_df._d['output'].index
    assert sample_custom_df._d['output'].loc['w', 'C'] == 100
    assert pd.isna(sample_custom_df._d['output'].loc['w', 'D'])

def test_add_row_invalid_column_raises_error(sample_custom_df):
    with pytest.raises(KeyError, match="Attempting to add column \"Z\" as a set request has been given to non existent column."):
        sample_custom_df.set_column('Z')  # Z is not a valid column
    with pytest.raises(ValueError, match="Cannot add row to input type \"input\"."):
        sample_custom_df.add_row('w')

def _test_mapping_override_identity_mapping_disabled():
    """Test that interface mappings can override auto-generated identity mappings.
    
    This is a minimal reproduction of the bug where vstack with multiple sources fails
    when a column name is a valid variable name and the interface specifies a different
    mapping for it.
    
    Bug scenario:
    1. First source (markdown_directory) has 'job_title' column (valid variable name)
    2. _augment_column_names() creates identity mapping: job_title -> job_title
    3. Second source (yaml) also has 'job_title' column
    4. from_flow() tries to apply interface mapping: jobTitle -> job_title
    5. update_name_column_map() raises ValueError because job_title is already mapped
    
    The fix recognizes identity mappings (name == column) as auto-generated,
    just like camelCase mappings, and allows them to be overridden.
    
    Without fix: ValueError: Column "job_title" already exists in the name-column map
    With fix: Successfully loads data with jobTitle mapping
    """
    # Create two markdown files to simulate multiple sources
    import tempfile
    import os
    
    with tempfile.TemporaryDirectory() as tmpdir:
        # First source - creates the identity mapping
        source1_dir = os.path.join(tmpdir, "source1")
        os.makedirs(source1_dir)
        with open(os.path.join(source1_dir, "person1.md"), "w") as f:
            f.write("""---
given: John
job_title: Engineer
---
""")
        
        # Second source - triggers the conflict
        source2_dir = os.path.join(tmpdir, "source2")
        os.makedirs(source2_dir)
        with open(os.path.join(source2_dir, "person2.md"), "w") as f:
            f.write("""---
given: Jane
job_title: Manager
---
""")
        
        # Interface with top-level mapping that should override identity mappings
        interface = lynguine.config.interface.Interface.from_yaml(f"""input:
  type: vstack
  index: sourceFilename
  mapping:
    jobTitle: job_title  # Should override auto-generated job_title -> job_title
  specifications:
  - type: markdown_directory
    source:
      - glob: "*.md"
        directory: {source1_dir}
  - type: markdown_directory
    source:
      - glob: "*.md"
        directory: {source2_dir}
""")
        
        # Without the fix, this raises: ValueError about job_title mapping conflict
        # With the fix, this succeeds because identity mapping is recognized as auto-generated
        data = lynguine.assess.data.CustomDataFrame.from_flow(interface)
        
        # Verify the data was loaded correctly
        assert len(data.index) == 2
        
        # Verify that the interface mapping overrode the auto-generated identity mapping
        assert "jobTitle" in data._name_column_map
        assert data._name_column_map["jobTitle"] == "job_title"


def test_at_setitem_routes_dict_to_cache_when_output_index_empty():
    """Regression: empty output must not steal cache writes (dict soft-fill).

    When ``output`` has no rows but ``cache`` owns a column, ``.at`` must
    write to cache.  The old loop wrote into the first store missing the
    row (empty output); ``coltype`` still said cache, so ``get`` returned
    None and liquid soft-fill (e.g. Candidate Email) saw an empty applicant.
    """
    data = pd.DataFrame(
        {
            "given": ["Ada"],
            "Application Number": [1],
            "Candidate Email": [None],
            "SessionDate": [None],
            "applicant": [None],
        },
        index=["Ada_Lovelace"],
    )
    cdf = lynguine.assess.data.CustomDataFrame(
        data,
        colspecs={
            "input": ["given", "Application Number"],
            "output": ["Candidate Email", "SessionDate"],
            "cache": ["applicant"],
        },
    )
    # Reproduce soft-fill load: output CSV empty (headers only).
    cdf._d["output"] = pd.DataFrame(columns=["Candidate Email", "SessionDate"])

    payload = {"given": "Ada", "email": "ada@example.com"}
    cdf.at["Ada_Lovelace", "applicant"] = payload

    assert "applicant" not in cdf._d["output"].columns
    assert cdf._d["cache"].at["Ada_Lovelace", "applicant"] == payload
    assert cdf.at["Ada_Lovelace", "applicant"] == payload

    cdf.set_column("applicant")
    cdf.set_value({"given": "Ada", "email": "ada2@example.com"})
    assert cdf.get_value_column("applicant")["email"] == "ada2@example.com"


def test_at_setitem_creates_missing_column_on_coltype_store():
    """Registered cache column missing from the store frame is created on write."""
    cdf = lynguine.assess.data.CustomDataFrame(
        pd.DataFrame(
            {"given": ["Ada"], "email": [None], "applicant": [None]},
            index=["Ada"],
        ),
        colspecs={"input": ["given"], "cache": ["email", "applicant"]},
    )
    del cdf._d["cache"]["applicant"]

    payload = {"email": "ada@example.com"}
    cdf.at["Ada", "applicant"] = payload

    assert "applicant" in cdf._d["cache"].columns
    assert cdf.at["Ada", "applicant"] == payload


def test_at_setitem_appends_missing_row_on_coltype_store():
    """Write to a colspecs-owned store with an empty index appends the row."""
    cdf = lynguine.assess.data.CustomDataFrame(
        pd.DataFrame({"given": ["Ada"], "email": [None]}, index=["Ada"]),
        colspecs={"input": ["given"], "cache": ["email"]},
    )
    cdf._d["cache"] = pd.DataFrame(columns=["email"])

    cdf.at["Ada", "email"] = "ada@example.com"

    assert "Ada" in cdf._d["cache"].index
    assert cdf._d["cache"].at["Ada", "email"] == "ada@example.com"
    assert cdf.at["Ada", "email"] == "ada@example.com"


def test_at_setitem_rejects_parameters_via_coltype():
    """Parameters columns cannot be written through .at when coltype routes them."""
    cdf = create_merged_dataframe()
    with pytest.raises(KeyError, match="parameters"):
        cdf.at[0, "E"] = 99


def test_at_setitem_fallback_updates_existing_unregistered_cell():
    """Fallback writes an existing (row, column) cell when colspecs omit the column."""
    cdf = lynguine.assess.data.CustomDataFrame(
        pd.DataFrame({"given": ["Ada"], "score": [1]}, index=["Ada"]),
        colspecs={"input": ["given"], "output": ["score"]},
    )
    cdf._d["output"]["orphan"] = [None]
    cdf._colspecs = {"input": ["given"], "output": ["score"]}
    assert cdf.coltype("orphan") is None

    cdf.at["Ada", "orphan"] = 99

    assert cdf._d["output"].at["Ada", "orphan"] == 99


def test_at_setitem_fallback_rejects_unknown_key():
    """Fallback refuses to invent a column on an unrelated empty store."""
    cdf = lynguine.assess.data.CustomDataFrame(
        pd.DataFrame({"given": ["Ada"], "score": [1]}, index=["Ada"]),
        colspecs={"input": ["given"], "output": ["score"]},
    )
    with pytest.raises(KeyError, match="not found"):
        cdf.at["Ada", "missing"] = 1


def test_at_setitem_fallback_rejects_parameters_series():
    """Fallback still blocks writes when a parameters Series owns the label."""
    cdf = create_merged_dataframe()
    cdf._colspecs = {"input": ["A", "B"], "output": ["C", "D"]}
    assert cdf.coltype("E") is None

    with pytest.raises(KeyError, match="parameters"):
        cdf.at[0, "E"] = 99


def test_at_getitem_parameters_and_missing_row():
    """``.at`` reads parameters as globals and returns None for absent rows."""
    cdf = create_merged_dataframe()
    assert cdf.at[0, "E"] == 7

    cdf._d["output"] = pd.DataFrame(columns=["C", "D"])
    assert cdf.at[0, "C"] is None


def test_at_getitem_rejects_bad_key_and_missing_column():
    cdf = create_merged_dataframe()
    with pytest.raises(KeyError, match="tuple"):
        _ = cdf.at[0]
    with pytest.raises(KeyError, match="not found"):
        _ = cdf.at[0, "ZZZ"]


def test_set_value_with_coercion_bool_to_float64(monkeypatch):
    """Bool → float64 coercion when pandas rejects the assignment."""
    from lynguine.assess.data import _set_value_with_coercion

    data = pd.DataFrame({"flag": [float("nan")]}, index=["Ada"])
    assert pd.api.types.is_float_dtype(data["flag"])

    original_setitem = pd.core.indexing._AtIndexer.__setitem__
    calls = {"n": 0}

    def flaky_setitem(self, key, value):
        calls["n"] += 1
        if calls["n"] == 1 and isinstance(value, bool):
            raise TypeError("incompatible dtype")
        return original_setitem(self, key, value)

    monkeypatch.setattr(pd.core.indexing._AtIndexer, "__setitem__", flaky_setitem)
    _set_value_with_coercion(data, "Ada", "flag", True)
    assert data.at["Ada", "flag"] == 1.0
    assert pd.api.types.is_float_dtype(data["flag"])


def test_set_value_with_coercion_upcasts_to_object():
    """Non-bool type mismatches upcast the column to object."""
    from lynguine.assess.data import _set_value_with_coercion

    data = pd.DataFrame({"score": [1.0]}, index=["Ada"])
    payload = {"email": "ada@example.com"}
    _set_value_with_coercion(data, "Ada", "score", payload)
    assert data.at["Ada", "score"] == payload
    assert data["score"].dtype == object


def test_to_pandas_only_overlapping_columns_aligns_index():
    """When the right flow's columns are all duplicates, join still aligns index."""
    left = pd.DataFrame(
        {"givenName": ["Ada"], "score": [1]},
        index=pd.Index(["a"], name="id"),
    )
    right = pd.DataFrame(
        {"givenName": ["Ada"]},
        index=pd.Index(["a", "b"], name="id"),
    )
    cdf = lynguine.assess.data.CustomDataFrame(
        left, colspecs={"input": ["givenName", "score"]}
    )
    cdf._d["output"] = right
    cdf._colspecs["output"] = ["givenName"]

    out = cdf.to_pandas()
    assert list(out.index) == ["a", "b"]
    assert "givenName" in out.columns
    assert "score" in out.columns
    assert out.loc["a", "givenName"] == "Ada"
    assert pd.isna(out.loc["b", "score"])


def test_update_from_pandas_inplace_and_copy():
    """update_from_pandas supports both inplace=True (default) and inplace=False."""
    cdf = lynguine.assess.data.CustomDataFrame(
        {"A": [1, 2], "B": [3, 4]},
        colspecs={"input": ["A"], "output": ["B"]},
    )
    updated_df = pd.DataFrame({"A": [10, 20], "B": [30, 40]})
    copied = cdf.update_from_pandas(updated_df, inplace=False)
    assert isinstance(copied, lynguine.assess.data.CustomDataFrame)
    assert list(copied["A"]) == [10, 20]
    assert list(cdf["A"]) == [1, 2]

    result = cdf.update_from_pandas(updated_df, inplace=True)
    assert result is None
    assert list(cdf["A"]) == [10, 20]


def test_augment_with_df_non_identical_parameter_rows_raises():
    """augment_with_df raises ValueError (without NameError) when parameter rows differ."""
    cdf = lynguine.assess.data.CustomDataFrame({"A": [1, 2]}, colspecs={"input": ["A"]})
    bad_params = pd.DataFrame({"P": [1, 2]})
    with pytest.raises(ValueError, match="parameters"):
        cdf.augment_with_df(bad_params, {"parameters": ["P"]})


def test_augment_with_df_duplicate_index_identical_rows_deduplicated():
    """Duplicate index entries with identical rows collapse to the first row."""
    cdf = lynguine.assess.data.CustomDataFrame({"A": [1, 2]}, colspecs={"input": ["A"]})
    extra = pd.DataFrame({"B": [5, 5, 7]}, index=[0, 0, 1])
    cdf.augment_with_df(extra, {"input": ["B"]})
    out = cdf.to_pandas()
    assert list(out.index) == [0, 1]
    assert list(out["B"]) == [5, 7]


def test_augment_with_df_duplicate_index_non_identical_rows_raises():
    """Duplicate index entries with differing rows raise instead of silently dropping data."""
    cdf = lynguine.assess.data.CustomDataFrame({"A": [1, 2]}, colspecs={"input": ["A"]})
    extra = pd.DataFrame({"B": [5, 6, 7]}, index=[0, 0, 1])
    with pytest.raises(ValueError, match="duplicate index \"0\" with non-identical rows"):
        cdf.augment_with_df(extra, {"input": ["B"]})


def test_bare_data_object_initialises_accessors():
    """Bare DataObject instantiates _AtAccessor, _IlocAccessor, and _LocAccessor."""
    obj = lynguine.assess.data.DataObject()
    assert isinstance(obj.at, lynguine.assess.data.DataObject._AtAccessor)
    assert isinstance(obj.iloc, lynguine.assess.data.DataObject._IlocAccessor)
    assert isinstance(obj.loc, lynguine.assess.data.DataObject._LocAccessor)
    assert obj._mapping_cache == {}

    for accessor in (obj.at, obj.iloc, obj.loc):
        with pytest.raises(NotImplementedError):
            _ = accessor["a"]
        with pytest.raises(NotImplementedError):
            accessor["a"] = 1

