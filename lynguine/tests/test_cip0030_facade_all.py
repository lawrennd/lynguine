"""Facade export contract for CIP-0030."""

import lynguine.access.io as io
import lynguine.assess.data as data


def _assert_all_names(module):
    assert hasattr(module, "__all__")
    assert module.__all__, f"{module.__name__} __all__ is empty"
    missing = [name for name in module.__all__ if not hasattr(module, name)]
    assert missing == [], f"{module.__name__} missing exports: {missing}"
    assert len(module.__all__) == len(set(module.__all__))


def test_access_io_all_names_are_importable():
    _assert_all_names(io)
    for name in (
        "read_data",
        "write_data",
        "read_yaml_file",
        "read_csv",
        "read_directory",
        "read_hstack",
        "GSPREAD_AVAILABLE",
    ):
        assert name in io.__all__
        assert hasattr(io, name)


def test_assess_data_all_names_are_importable():
    _assert_all_names(data)
    for name in (
        "CustomDataFrame",
        "DataObject",
        "Accessor",
        "concat",
        "_stamp_path_roots",
        "_set_value_with_coercion",
    ):
        assert name in data.__all__
        assert hasattr(data, name)


def test_customdataframe_from_flow_stays_on_public_class():
    assert callable(data.CustomDataFrame.from_flow)
    assert data.CustomDataFrame.from_flow.__func__ is data.DataObject.from_flow.__func__
