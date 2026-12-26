"""Stage-level tests for CIP-0030 from_flow helpers."""

import pytest

from lynguine.assess.data import CustomDataFrame
from lynguine.assess.flow_loader import (
    _allocate_writable_stores,
    _flow_key_order,
    _load_input_stage,
    _load_parameters_stage,
    _normalise_flow_interface,
    _prepare_flow_item,
    _run_flow_compute,
)
from lynguine.config.interface import Interface


def test_normalise_flow_interface_rejects_non_mapping():
    with pytest.raises(ValueError, match="dictionary or of type Interface"):
        _normalise_flow_interface("not-a-dictionary")


def test_normalise_flow_interface_accepts_dict_and_interface():
    mapping = {"input": {"type": "local", "data": []}}
    assert _normalise_flow_interface(mapping) is mapping
    interface = Interface(mapping, user_file="test.yml", directory=".")
    assert _normalise_flow_interface(interface) is interface


def test_flow_key_order_loads_input_before_output_and_parameters():
    items = [
        ("parameters", {}),
        ("output", {}),
        ("input", {}),
        ("constants", {}),
    ]
    ordered = [key for key, _ in sorted(items, key=lambda item: _flow_key_order(CustomDataFrame, item))]
    assert ordered[0] == "input"
    assert ordered.index("output") < ordered.index("parameters")


def test_load_input_stage_sorts_interface_items():
    interface = {
        "output": {"type": "yaml", "filename": "out.yml"},
        "input": {"type": "local", "data": []},
    }
    keys = [key for key, _ in _load_input_stage(CustomDataFrame, interface)]
    assert keys == ["input", "output"]


def test_prepare_flow_item_stamps_base_directory():
    interface = Interface(
        {"base_directory": "/tmp/flow", "input": {"type": "yaml", "filename": "a.yml"}},
        user_file="test.yml",
        directory=".",
    )
    item = {"type": "yaml", "filename": "a.yml"}
    prepared = _prepare_flow_item(item, interface)
    assert prepared["base_directory"] == "/tmp/flow"


def test_prepare_flow_item_requires_base_directory():
    with pytest.raises(ValueError, match="Base directory not found"):
        _prepare_flow_item({"type": "yaml", "filename": "a.yml"}, {})


def test_load_parameters_stage_empty_without_parameter_slots():
    interface = Interface(
        {"input": {"type": "local", "data": [{"index": "a", "v": 1}]}},
        user_file="test.yml",
        directory=".",
    )
    assert _load_parameters_stage(interface) == {}


def test_run_flow_compute_attaches_compute_engine():
    interface = Interface(
        {"input": {"type": "local", "data": [{"index": "a", "v": 1}]}},
        user_file="test.yml",
        directory=".",
    )
    compute = _run_flow_compute(CustomDataFrame, interface)
    assert compute is not None
    assert hasattr(compute, "from_flow") or hasattr(compute, "_liquid_env")


def test_allocate_writable_stores_records_interface_and_explode_snapshots():
    cdf = CustomDataFrame({"A": [1]})
    interface = {"output": {"type": "yaml", "filename": "out.yml"}}
    snapshots = {"output": cdf.to_pandas()}
    result = _allocate_writable_stores(cdf, interface, snapshots)
    assert result.interface is interface
    assert result._persisted_explode_frames is snapshots
