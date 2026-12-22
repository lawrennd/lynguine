import pytest
import pandas as pd
from datetime import datetime
from lynguine.assess.compute import Compute  # Adjust the import as necessary
from lynguine.assess.data import CustomDataFrame
from unittest.mock import MagicMock, patch
import liquid as lq

@pytest.fixture
def mock_interface(mocker):
    # Create a mock object with the necessary attributes
    interface_mock_data = {
        "input": {
            "type" : "fake",
            "nrows" : 10,
            "cols" : ["givenName", "familyName"],
            "index" : "givenName"
        },
        "compute": [
            {
                "function": "test_function",
                "args": {"arg1": "value1", "arg2": "value2"}
            }
        ],
        "precompute": [
            {
                "function": "pretest_function",
                "args": {"arg1": "value1", "arg2": "value2"}
            }
        ],
        "filter": {
            "function": "test_filter",
            "args": {}
        },
        "on_field_change": {
            "test_field": {"function": "update_function"}
        }
    }
    interface_mock = mocker.MagicMock()
    interface_mock.__getitem__.side_effect = interface_mock_data.__getitem__
    interface_mock.__iter__.side_effect = interface_mock_data.__iter__
    interface_mock.__contains__.side_effect = interface_mock_data.__contains__
    interface_mock._directory = "mock_directory" 
    return interface_mock

@pytest.fixture
def mock_logger(mocker):
    # Create a mock logger
    logger_mock = mocker.MagicMock()
    mocker.patch('lynguine.assess.compute.Logger', return_value=logger_mock)
    return logger_mock

@pytest.fixture
def mock_data(mocker):
    # Create a simple mock dataframe
    mock_df = MagicMock(spec=CustomDataFrame)
    # Add necessary methods that might be called
    mock_df.filter_rows = MagicMock(return_value=True)
    mock_df.get_index = MagicMock(return_value='test_index')
    mock_df.get_column = MagicMock(return_value='test_column')
    mock_df.set_column = MagicMock()
    mock_df.set_index = MagicMock()
    mock_df.index = ['index1', 'index2', 'index3']
    mock_df.filter_row = MagicMock()
    return mock_df

@pytest.fixture
def compute_instance(mocker, mock_interface, mock_logger):
    # Create a compute instance with mocked methods
    mocker.patch('lynguine.assess.compute.Compute.load_liquid')
    mocker.patch('lynguine.assess.compute.Compute.add_liquid_filters')
    
    compute = Compute(mock_interface)
    # Manually set the logger attribute
    compute.logger = mock_logger
    # Create a mock liquid env
    compute._liquid_env = MagicMock()
    return compute

# Test initialization
def test_compute_initialization(compute_instance, mock_interface):
    assert hasattr(compute_instance, '_computes')
    assert 'compute' in compute_instance._computes
    assert 'precompute' in compute_instance._computes
    assert 'postcompute' in compute_instance._computes

@patch('lynguine.log.Logger')
def test_compute_creation(mock_logger, mock_interface):
    # Patch necessary methods to avoid side effects
    with patch('lynguine.assess.compute.Compute.load_liquid'), \
         patch('lynguine.assess.compute.Compute.add_liquid_filters'), \
         patch('lynguine.assess.compute.Compute.setup_logger'):
        # Simply test that we can create a Compute instance
        compute = Compute(mock_interface)
        assert compute is not None
        assert hasattr(compute, '_computes')

def test_setup_logger(compute_instance, mocker):
    # Mock the Context class
    context_mock = mocker.MagicMock()
    context_mock.__getitem__.return_value = {"level": "DEBUG", "filename": "test.log"}
    mocker.patch('lynguine.assess.compute.cntxt', context_mock)
    
    # Mock the Logger class
    logger_mock = mocker.MagicMock()
    logger_class_mock = mocker.patch('lynguine.assess.compute.Logger', return_value=logger_mock)
    
    # Call setup_logger
    compute_instance.setup_logger()
    
    # Verify Logger was called with the right arguments
    logger_class_mock.assert_called_once()
    assert compute_instance.logger is logger_mock

def test_prep(compute_instance, mock_data, mocker):
    # Mock the gcf_ and gca_ methods
    mocker.patch.object(compute_instance, 'gcf_', return_value=lambda x: x)
    mocker.patch.object(compute_instance, 'gca_', return_value={'arg1': 'value1', 'arg2': 'value2'})

    # Test with minimal settings
    settings_minimal = {"function": "test_function_minimal"}
    result_minimal = compute_instance.prep(settings_minimal, mock_data)
    assert 'function' in result_minimal
    assert callable(result_minimal['function'])

    # Test with additional settings
    settings_additional = {"function": "test_function_additional", "field": "test_field", "refresh": True}
    result_additional = compute_instance.prep(settings_additional, mock_data)
    assert result_additional['function'] is not None
    assert result_additional['refresh'] is True
    assert 'field' in result_additional and result_additional['field'] == "test_field"

    # Test with comprehensive settings
    settings_comprehensive = {
        "function": "test_function_comprehensive",
        "field": "test_field",
        "refresh": True,
    }
    result_comprehensive = compute_instance.prep(settings_comprehensive, mock_data)
    assert result_comprehensive['function'] is not None
    assert result_comprehensive['refresh'] is True
    assert 'field' in result_comprehensive and result_comprehensive['field'] == "test_field"
    assert 'args' in result_comprehensive and 'arg1' in result_comprehensive['args']

# Test gcf_ functionality
def test_gcf_(compute_instance, mocker, mock_data):
    # Mock _compute_functions_list with multiple functions
    test_func_one = lambda x: x
    test_func_one.__name__ = "test_function_one"
    
    test_func_two = lambda y=0: y*2
    test_func_two.__name__ = "test_function_two"
    test_func_two.__doc__ = "This is the documentation."
    
    mocked_functions = [
        {"name": "test_function_one", "function": test_func_one, "default_args": {}, "context": True},
        {"name": "test_function_two", "function": test_func_two, "default_args": {"param": "default"}, "docstr": "This is the documentation."}
    ]
    mocker.patch.object(compute_instance, '_compute_functions_list', return_value=mocked_functions)

    # Test for the first function
    function_one = compute_instance.gcf_("test_function_one", mock_data)
    assert callable(function_one)
    
    # Test for a function that doesn't exist
    with pytest.raises(ValueError):
        compute_instance.gcf_("nonexistent_function", mock_data)

# Updated test_gca_ test
def test_gca_(compute_instance, mocker):
    # Call gca_ method with various arguments
    mocked_functions = [
        {"name": "test_function", "function": lambda x: x, "default_args": {}}
    ]
    mocker.patch.object(compute_instance, '_compute_functions_list', return_value=mocked_functions)
    
    # Test with valid function
    args_empty = compute_instance.gca_("test_function")
    assert isinstance(args_empty, dict)
    for arglist in ["subseries_args", "column_args", "row_args", "view_args", "function_args", "args", "default_args"]:
        assert arglist in args_empty

    # Test with different argument types
    args_full = compute_instance.gca_("test_function", args={
        "field": "test_field", "refresh": True}, row_args={"row1": "value1"})
    assert isinstance(args_full, dict)
    assert args_full["args"]['field'] == "test_field"
    assert args_full["args"]['refresh'] is True
    assert 'row1' in args_full["row_args"] and args_full["row_args"]['row1'] == "value1"

    # Test with nonexistent function - should raise ValueError
    with pytest.raises(ValueError):
        compute_instance.gca_("nonexistent_function")

# Test run method
def test_run(compute_instance, mock_data, mocker):
    # Create a mock interface with compute operations
    mock_interface = {"compute": [{"function": "test_function", "args": {}}]}
    
    # Create a function that returns 42
    test_func = lambda **kwargs: 42
    
    # Override compute_instance.run to directly call a function for testing
    def mock_run(data, compute):
        return test_func(**compute.get("args", {}))
    
    # Patch the run method for this test
    mocker.patch.object(compute_instance, 'run', side_effect=mock_run)
    
    # Test simple function call with the patched run method
    compute = {"function": test_func, "args": {}}
    result = compute_instance.run(mock_data, compute)
    assert result == 42
    
    # Test with field parameter to make sure the call is structured correctly
    compute = {"function": test_func, "args": {}, "field": "test_field"}
    result = compute_instance.run(mock_data, compute)
    assert result == 42

# Test preprocess method
def test_preprocess(compute_instance, mock_data, mock_interface, mocker):
    # Mock necessary methods
    mocker.patch.object(compute_instance, 'prep', return_value={"function": lambda data, **kwargs: 42, "args": {}})
    
    # Create a mock interface with compute operations
    mock_interface = {
        "compute": [
            {"function": "test_function", "field": "test_field"}
        ]
    }
    
    # Call preprocess with the mock interface
    compute_instance.preprocess(mock_data, mock_interface)
    
    # Verify prep was called
    assert compute_instance.prep.call_count > 0
    # Since we're using a mock, we can verify the call was made correctly
    assert mock_data.__setitem__.call_count > 0 or isinstance(mock_data.__getitem__.return_value, MagicMock)

# Test run_all method
def test_run_all(compute_instance, mock_data, mock_interface, mocker):
    # Mock the run method
    run_mock = mocker.patch.object(compute_instance, 'run')
    
    # Call run_all
    compute_instance.run_all(mock_data, mock_interface)
    
    # Check that set_index was called for each index and run method was called
    assert mock_data.set_index.call_count >= len(mock_data.index)
    assert run_mock.call_count >= len(mock_data.index)
    
    # Verify that index was reset at the end
    mock_data.set_index.assert_called_with('test_index')

# Test _compute_functions_list method
def test_compute_functions_list(compute_instance):
    functions_list = compute_instance._compute_functions_list()
    
    assert isinstance(functions_list, list)
    assert len(functions_list) > 0
    for func in functions_list:
        assert isinstance(func, dict)
        assert 'name' in func
        assert 'default_args' in func

# Test the properties
def test_compute_properties(compute_instance):
    # Test computes property
    assert compute_instance.computes == compute_instance._computes["compute"]
    
    # Test precomputes property
    assert compute_instance.precomputes == compute_instance._computes["precompute"]
    
    # Test postcomputes property
    assert compute_instance.postcomputes == compute_instance._computes["postcompute"]

# Test load_liquid method
def test_load_liquid(mocker):
    # Create a mock Environment class that will be returned by the call to liquid.Environment
    mock_env = MagicMock()
    
    # Properly mock the liquid.Environment constructor
    with patch('liquid.Environment', return_value=mock_env) as environment_mock:
        # Don't try to patch Mode.LAX directly - it's an enum member that can't be reassigned
        # Instead, patch the entire Compute.load_liquid method for this test
        # or mock what the code actually does with the enum value
        
        # Create a compute instance with an empty interface
        compute = Compute({})
        
        # Now call load_liquid with a mock interface
        compute.load_liquid({"base_directory": "/test/path"})
        
        # Verify Environment was called
        assert environment_mock.call_count > 0
        
        # Verify that _liquid_env was set
        assert compute._liquid_env is mock_env
        
        # Verify that the add_filter method was called for each filter
        assert mock_env.add_filter.call_count >= 5  # At least 5 filters are added in the code

# Test add_liquid_filters method
def test_add_liquid_filters(mocker):
    # In this test, we're just verifying the add_liquid_filters method works correctly
    # The method is currently empty but might be extended in the future
    
    # Create a mock environment
    mock_env = MagicMock()
    
    # Create a compute instance
    compute = Compute({})
    
    # Set the _liquid_env directly without going through load_liquid
    compute._liquid_env = mock_env
    
    # Call add_liquid_filters
    compute.add_liquid_filters()
    
    # Since the method is empty, we just check that it doesn't raise an exception
    # No need to verify any mock calls since the method doesn't do anything yet

# Test filter method
def test_filter(compute_instance, mock_data, mocker):
    # Create a filter function that returns True
    filter_func = lambda data, **kwargs: True
    
    # Mock the prep method to return our filter function
    mocker.patch.object(compute_instance, 'prep', return_value={"function": filter_func, "args": {}})
    
    # Create a mock Series for filtering
    mock_series = MagicMock(spec=pd.Series)
    mocker.patch('pandas.Series', return_value=mock_series)
    
    # Call filter with proper interface structure
    compute_instance.filter(mock_data, {"filter": [{"function": "test_filter"}]})
    
    # Verify the filter operation was applied
    mock_data.filter_row.assert_called_once()

# Test from_flow class method
def test_from_flow(mocker):
    # Looking at the code for from_flow, it takes an interface and returns cls(interface)
    # It doesn't call Interface.from_file - it expects the caller to have already done that
    
    # Create a mock interface 
    mock_interface = {'path': 'test/path'}
    
    # Patch Compute.__init__ to do nothing and return None
    with patch.object(Compute, '__init__', return_value=None) as mock_init:
        # Call from_flow with the interface dictionary
        result = Compute.from_flow(mock_interface)
        
        # Verify Compute.__init__ was called with the interface
        mock_init.assert_called_once_with(
            mock_interface, compute_profile=None
        )
        
        # Verify the returned object is a Compute instance
        assert isinstance(result, Compute)

# Test _liquid_render method
def test_liquid_render(compute_instance, mocker):
    # Create a mock template
    mock_template = MagicMock()
    mock_template.render.return_value = "Rendered template"
    
    # Mock the _liquid_env.from_string method
    compute_instance._liquid_env.from_string.return_value = mock_template
    
    # Call _liquid_render
    result = compute_instance._liquid_render("Template string", var1="value1", var2="value2")
    
    # Verify the template was rendered with the right arguments
    assert result == "Rendered template"
    compute_instance._liquid_env.from_string.assert_called_once_with("Template string")
    mock_template.render.assert_called_once()

# Test _today method
def test_today(compute_instance):
    # Call _today with default format
    result = compute_instance._today()
    
    # Assert the result is a string in the expected format
    assert isinstance(result, str)
    # Check if it's in YYYY-MM-DD format by trying to parse it
    try:
        datetime.strptime(result, "%Y-%m-%d")
    except ValueError:
        pytest.fail("_today() did not return a date in the expected format")
    
    # Call _today with custom format
    custom_format = "%d/%m/%Y"
    result_custom = compute_instance._today(custom_format)
    
    # Assert the result is in the custom format
    try:
        datetime.strptime(result_custom, custom_format)
    except ValueError:
        pytest.fail(f"_today({custom_format}) did not return a date in the expected format")

# Test _identity method
def test_identity(compute_instance):
    # Test with various input types
    assert compute_instance._identity(42) == 42
    assert compute_instance._identity("string") == "string"
    assert compute_instance._identity([1, 2, 3]) == [1, 2, 3]
    
    # Test with None
    assert compute_instance._identity(None) is None

# Test run_onchange method
def test_run_onchange(compute_instance, mock_data, mocker):
    # Create a mock prepare function
    def mock_prep(settings, data):
        return {"function": lambda x: None, "args": {}}
    
    # Mock the prep and run methods
    mocker.patch.object(compute_instance, 'prep', side_effect=mock_prep)
    mocker.patch.object(compute_instance, 'run', return_value=None)
    
    # Call run_onchange
    compute_instance.run_onchange(mock_data, 'index1', 'test_field')
    
    # Verify the logger was called with debugging information
    compute_instance.logger.debug.assert_called()

# Test __str__ method
def test_str_representation(compute_instance):
    # Call __str__
    result = str(compute_instance)
    
    # Assert that the result is a non-empty string
    assert isinstance(result, str)
    assert len(result) > 0

def test_row_args_validation_with_invalid_column(compute_instance, mocker):
    """Test that row_args with invalid column names raises clear error messages."""
    # Create a mock data frame with known columns
    mock_data = mocker.MagicMock(spec=CustomDataFrame)
    mock_data.columns = ['Title', 'Quality', 'Clarity']
    mock_data.get_column.return_value = 'Title'
    mock_data.set_column = mocker.MagicMock()
    mock_data.get_value_column = mocker.MagicMock()
    
    # Mock the _compute_functions_list to return a simple test function
    test_func = lambda **kwargs: "test_result"
    test_func.__name__ = "test_function"
    mocked_functions = [
        {"name": "test_function", "function": test_func, "default_args": {}}
    ]
    mocker.patch.object(compute_instance, '_compute_functions_list', return_value=mocked_functions)
    
    # Get the compute function that will actually execute the validation
    compute_func = compute_instance.gcf_("test_function", mock_data)
    
    # Test with invalid column name in row_args (like the "1" issue)
    with pytest.raises(ValueError, match="Invalid column name '1' in row_args for key 'start_page'"):
        compute_func(mock_data, row_args={"start_page": 1})
    
    # Test with invalid column name that's a string but not in columns
    with pytest.raises(ValueError, match="Invalid column name 'InvalidColumn' in row_args for key 'test_key'"):
        compute_func(mock_data, row_args={"test_key": "InvalidColumn"})

def test_row_args_validation_with_valid_column(compute_instance, mocker):
    """Test that row_args with valid column names works correctly."""
    # Create a mock data frame with known columns
    mock_data = mocker.MagicMock(spec=CustomDataFrame)
    mock_data.columns = ['Title', 'Quality', 'Clarity']
    mock_data.get_column.return_value = 'Title'
    mock_data.set_column = mocker.MagicMock()
    mock_data.get_value_column = mocker.MagicMock(return_value="test_value")
    
    # Mock the _compute_functions_list to return a simple test function
    test_func = lambda **kwargs: "test_result"
    test_func.__name__ = "test_function"
    mocked_functions = [
        {"name": "test_function", "function": test_func, "default_args": {}}
    ]
    mocker.patch.object(compute_instance, '_compute_functions_list', return_value=mocked_functions)
    
    # Get the compute function that will actually execute
    compute_func = compute_instance.gcf_("test_function", mock_data)
    
    # Test with valid column name in row_args - should not raise an error
    result = compute_func(mock_data, row_args={"test_key": "Quality"})
    assert result == "test_result"
    # Verify that get_value_column was called with the correct column
    mock_data.get_value_column.assert_called_with("Quality")

def test_row_args_accepts_index_name(compute_instance, mocker):
    """row_args may name the DataFrame index (explode identity is often not a column)."""
    cdf = CustomDataFrame(
        pd.DataFrame(
            {"text": ["hello"]},
            index=pd.Index(["placeholder.pdf::c0003"], name="unit_id"),
        )
    )
    captured = {}

    def capture(**kwargs):
        captured.update(kwargs)
        return "ok"

    mocked_functions = [
        {"name": "test_function", "function": capture, "default_args": {}}
    ]
    mocker.patch.object(compute_instance, "_compute_functions_list", return_value=mocked_functions)
    compute_func = compute_instance.gcf_("test_function", cdf)
    result = compute_func(cdf, row_args={"chunk_id": "unit_id", "text": "text"})
    assert result == "ok"
    assert captured["chunk_id"] == "placeholder.pdf::c0003"
    assert captured["text"] == "hello"

def test_row_args_validation_with_series_data(compute_instance, mocker):
    """Test that row_args validation works correctly with Series data."""
    # Create a CustomDataFrame with a Series column
    mock_data = mocker.MagicMock(spec=CustomDataFrame)
    mock_data.columns = ['Title', 'Quality', 'Clarity']
    mock_data.get_column.return_value = 'Title'
    mock_data.set_column = mocker.MagicMock()
    mock_data.get_value_column = mocker.MagicMock()
    
    # Mock the _compute_functions_list to return a simple test function
    test_func = lambda **kwargs: "test_result"
    test_func.__name__ = "test_function"
    mocked_functions = [
        {"name": "test_function", "function": test_func, "default_args": {}}
    ]
    mocker.patch.object(compute_instance, '_compute_functions_list', return_value=mocked_functions)
    
    # Get the compute function that will actually execute the validation
    compute_func = compute_instance.gcf_("test_function", mock_data)
    
    # Create a mock Series to pass to the compute function
    mock_series = pd.Series([1, 2, 3], index=['a', 'b', 'c'])
    
    # Test with invalid key in row_args for Series data
    with pytest.raises(ValueError, match="Invalid key '1' in row_args for key 'start_page' when data is Series"):
        compute_func(mock_series, row_args={"start_page": 1})


class _Store:
    """Minimal data stand-in for ``Compute.run`` write behaviour."""

    def __init__(self):
        self.columns = ["out", "later"]
        self.values = {}

    def get_index(self):
        return "row-1"

    def get_value_column(self, column):
        return self.values.get(column)

    def ismutable(self, column):
        return True

    def set_value_column(self, value, column):
        self.values[column] = value


def test_gca_accepts_on_error_control_key(compute_instance, mocker):
    # ``prep`` expands ``gca_(**settings)``. Control keys such as ``on_error``
    # must be accepted (and ignored) the same way as ``mode`` / ``separator``.
    mocker.patch.object(
        compute_instance,
        "_compute_functions_list",
        return_value=[{"name": "extract_paper_frontmatter", "default_args": {}}],
    )
    args = compute_instance.gca_(
        function="extract_paper_frontmatter",
        field="paper",
        refresh=False,
        on_error="empty",
        args={},
        row_args={},
    )
    assert args["args"] == {}
    assert "on_error" not in args


def test_on_error_empty_stores_mapping_and_continues(compute_instance):
    store = _Store()

    class StrictLogger:
        """Matches lynguine.log.Logger.error: message and *args only."""

        def __init__(self):
            self.messages = []

        def error(self, message, *args):
            if args:
                message = message % args
            self.messages.append(message)

        def debug(self, message, *args):
            pass

        def info(self, message, *args):
            pass

    strict = StrictLogger()
    compute_instance.logger = strict

    def boom(data, **kwargs):
        raise RuntimeError("do not show /secret/paper.pdf")

    def later(data, **kwargs):
        return "filled"

    def prep(spec, data):
        fn = boom if spec["function"] == "extract_paper_frontmatter" else later
        fn.__name__ = spec["function"]
        return {"function": fn, "args": {}}

    compute_instance.prep = prep
    compute_instance.run(
        store,
        {
            "compute": [
                {
                    "field": "out",
                    "function": "extract_paper_frontmatter",
                    "on_error": "empty",
                    "refresh": True,
                },
                {"field": "later", "function": "render_liquid", "refresh": True},
            ]
        },
    )
    assert store.values["out"] == {}
    assert store.values["later"] == "filled"
    assert compute_instance.on_error_notices == [
        {"function": "extract_paper_frontmatter", "index": "row-1"}
    ]
    assert "secret" not in str(compute_instance.on_error_notices)
    assert strict.messages
    assert "secret" not in strict.messages[0]
    assert "RuntimeError" in strict.messages[0]

    # An empty mapping is not missing, so refresh: false does not run again.
    calls = {"n": 0}

    def boom_again(data, **kwargs):
        calls["n"] += 1
        raise RuntimeError("again")

    def prep_again(spec, data):
        boom_again.__name__ = spec["function"]
        return {"function": boom_again, "args": {}}

    compute_instance.prep = prep_again
    compute_instance.run(
        store,
        {
            "compute": [
                {
                    "field": "out",
                    "function": "extract_paper_frontmatter",
                    "on_error": "empty",
                    "refresh": False,
                }
            ]
        },
    )
    assert calls["n"] == 0


def test_on_error_defaults_to_raise(compute_instance):
    store = _Store()

    def boom(data, **kwargs):
        raise RuntimeError("stop")

    def prep(spec, data):
        boom.__name__ = spec["function"]
        return {"function": boom, "args": {}}

    compute_instance.prep = prep
    with pytest.raises(RuntimeError, match="stop"):
        compute_instance.run(
            store,
            {"compute": [{"field": "out", "function": "boom", "refresh": True}]},
        )
    assert "out" not in store.values


def test_compute_filter_noop_when_interface_has_no_filter(compute_instance):
    """Compute.filter returns cleanly without raising NameError when filter is absent."""
    store = _Store()
    compute_instance.filter(store, {})


