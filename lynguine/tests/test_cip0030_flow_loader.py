"""Stage-level tests for CIP-0030 from_flow helpers."""

import pandas as pd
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


def test_prepare_flow_item_stamps_list_inputs():
    interface = Interface(
        {
            "base_directory": "/tmp/flow",
            "input": [{"type": "local", "data": [{"index": "a", "v": 1}]}],
        },
        user_file="test.yml",
        directory=".",
    )
    item = [{"type": "local", "data": [{"index": "a", "v": 1}]}]
    prepared = _prepare_flow_item(item, interface)
    assert prepared is item


def _flow(data, directory="."):
    payload = dict(data)
    payload.setdefault("base_directory", directory)
    payload.setdefault("unbounded_paths", True)
    return Interface(
        payload,
        user_file="flow.yml",
        directory=directory,
        unbounded_paths=True,
    )


def test_from_flow_creates_missing_cache_output_and_parameter_stores(tmp_path):
    cdf = CustomDataFrame.from_flow(
        _flow(
            {
                "input": {
                    "type": "local",
                    "index": "id",
                    "data": [{"id": "a", "v": 1}],
                },
                "cache": {
                    "type": "csv",
                    "filename": "missing-cache.csv",
                },
                "output": {
                    "type": "csv",
                    "filename": "missing-out.csv",
                    "index": {"name": "id"},
                },
                "parameters": {
                    "type": "yaml",
                    "filename": "missing-params.yml",
                    "columns": ["p"],
                },
            },
            directory=str(tmp_path),
        )
    )
    assert "cache" in cdf._d
    assert "output" in cdf._d
    assert "parameters" in cdf._d


def test_from_flow_rejects_duplicate_nonempty_store_and_unknown_key():
    class Prefill(CustomDataFrame):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if "output" not in self._d or self._d.get("output") is None or getattr(self._d.get("output"), "empty", True):
                self._d["output"] = CustomDataFrame(
                    {"id": ["a"], "v": [1]}
                ).to_pandas()

    with pytest.raises(ValueError, match="already exists"):
        Prefill.from_flow(
            _flow(
                {
                    "input": {
                        "type": "local",
                        "index": "index",
                        "data": [{"index": "a", "v": 1}],
                    },
                    "output": {
                        "type": "local",
                        "index": "index",
                        "data": [{"index": "a", "v": 2}],
                    },
                }
            )
        )

    class Extra(CustomDataFrame):
        types = {
            **CustomDataFrame.types,
            "other": ["mystery"],
        }

    with pytest.raises(ValueError, match="Unrecognised key type"):
        Extra.from_flow(
            _flow(
                {
                    "input": {
                        "type": "local",
                        "index": "index",
                        "data": [{"index": "a", "v": 1}],
                    },
                    "mystery": {"type": "csv", "filename": "no-such-mystery.csv"},
                }
            )
        )


def test_from_flow_rejects_non_mapping_output_item():
    with pytest.raises(ValueError, match="dictionary"):
        CustomDataFrame.from_flow(
            _flow(
                {
                    "input": {
                        "type": "local",
                        "index": "index",
                        "data": [{"index": "a", "v": 1}],
                    },
                    "output": ["not-a-mapping"],
                }
            )
        )


def test_from_flow_parameter_hstack_select_series_and_mapping(tmp_path, monkeypatch):
    one = tmp_path / "one.yml"
    one.write_text("p: 1\nq: 2\n", encoding="utf-8")
    two = tmp_path / "two.yml"
    two.write_text("r: 3\n", encoding="utf-8")
    many = tmp_path / "many.yml"
    many.write_text("- value: a\n  s: 1\n- value: b\n  s: 2\n", encoding="utf-8")
    series_file = tmp_path / "series.yml"
    series_file.write_text("t: 4\n", encoding="utf-8")
    odd_file = tmp_path / "odd.yml"
    odd_file.write_text("u: 5\n", encoding="utf-8")

    real_finalize = CustomDataFrame._finalize_df

    def finalize(self, df, interface, strict_columns=False):
        filename = interface.get("filename") if isinstance(interface, dict) else None
        if filename == "series.yml":
            return pd.Series({"t": 4}, dtype=object)
        if filename == "odd.yml":
            return "not-a-frame"
        return real_finalize(self, df, interface, strict_columns=strict_columns)

    monkeypatch.setattr(CustomDataFrame, "_finalize_df", finalize)
    cdf = CustomDataFrame.from_flow(
        _flow(
            {
                "constants": {
                    "type": "hstack",
                    "directory": ".",
                    "specifications": [
                        {
                            "type": "yaml",
                            "directory": ".",
                            "filename": "one.yml",
                            "index": "value",
                            "select": "value",
                        },
                        {
                            "type": "yaml",
                            "directory": ".",
                            "filename": "two.yml",
                            "index": "value",
                        },
                        {
                            "type": "yaml",
                            "directory": ".",
                            "filename": "many.yml",
                            "index": "value",
                        },
                        {
                            "type": "yaml",
                            "directory": ".",
                            "filename": "series.yml",
                            "index": "value",
                        },
                        {
                            "type": "yaml",
                            "directory": ".",
                            "filename": "odd.yml",
                            "index": "value",
                        },
                        "skip-me",
                    ],
                    "mapping": {"alias": "unused-col"},
                },
            },
            directory=str(tmp_path),
        )
    )
    assert cdf._d["constants"]["p"] == 1
    assert cdf._d["constants"]["r"] == 3
    assert cdf._d["constants"]["t"] == 4
    assert "s" not in cdf._d["constants"]
    assert "u" not in cdf._d["constants"]


def test_from_flow_fills_missing_parameter_columns_and_series_selector(tmp_path):
    params = tmp_path / "params.yml"
    params.write_text("p: 1\n", encoding="utf-8")
    series = tmp_path / "series.csv"
    series.write_text("id,product,sales\na,A,1\na,B,2\n", encoding="utf-8")
    cdf = CustomDataFrame.from_flow(
        _flow(
            {
                "input": {
                    "type": "local",
                    "index": "id",
                    "data": [{"id": "a", "v": 1}],
                },
                "parameters": {
                    "type": "yaml",
                    "directory": ".",
                    "filename": "params.yml",
                    "index": "value",
                    "columns": ["p", "missing"],
                },
                "series": {
                    "type": "csv",
                    "directory": ".",
                    "filename": "series.csv",
                    "index": "id",
                    "selector": "product",
                },
            },
            directory=str(tmp_path),
        )
    )
    assert pd.isna(cdf._d["parameters"]["missing"]) or cdf._d["parameters"]["missing"] is None
    assert cdf.get_selector() == "product"


def test_from_flow_creates_empty_parameter_store_without_columns(tmp_path):
    cdf = CustomDataFrame.from_flow(
        _flow(
            {
                "input": {
                    "type": "local",
                    "index": "id",
                    "data": [{"id": "a", "v": 1}],
                },
                "parameters": {
                    "type": "yaml",
                    "directory": ".",
                    "filename": "missing-params.yml",
                },
            },
            directory=str(tmp_path),
        )
    )
    assert list(cdf._d["parameters"].index) == []

    class SoloParams(CustomDataFrame):
        types = {
            **CustomDataFrame.types,
            "parameters": [*CustomDataFrame.types["parameters"], "solo_params"],
        }

    solo = SoloParams.from_flow(
        _flow(
            {
                "input": {
                    "type": "local",
                    "index": "id",
                    "data": [{"id": "a", "v": 1}],
                },
                "solo_params": {
                    "type": "yaml",
                    "directory": ".",
                    "filename": "missing-solo.yml",
                },
            },
            directory=str(tmp_path),
        )
    )
    assert list(solo._d["solo_params"].index) == []


def test_from_flow_names_missing_output_index_when_frame_index_is_unnamed(tmp_path):
    constants = tmp_path / "constants.yml"
    constants.write_text("p: 1\n", encoding="utf-8")
    cdf = CustomDataFrame.from_flow(
        _flow(
            {
                "constants": {
                    "type": "yaml",
                    "directory": ".",
                    "filename": "constants.yml",
                    "index": "value",
                },
                "output": {
                    "type": "csv",
                    "directory": ".",
                    "filename": "missing-out.csv",
                    "index": "id",
                },
            },
            directory=str(tmp_path),
        )
    )
    assert cdf._d["output"].index.name == "id"


def test_from_flow_fills_parameter_columns_on_series_load(tmp_path, monkeypatch):
    params = tmp_path / "params.yml"
    params.write_text("p: 1\n", encoding="utf-8")
    real_finalize = CustomDataFrame._finalize_df

    def finalize(self, df, interface, strict_columns=False):
        filename = interface.get("filename") if isinstance(interface, dict) else None
        if filename == "params.yml":
            return pd.Series({"p": 1}, dtype=object, name="parameters")
        return real_finalize(self, df, interface, strict_columns=strict_columns)

    monkeypatch.setattr(CustomDataFrame, "_finalize_df", finalize)
    cdf = CustomDataFrame.from_flow(
        _flow(
            {
                "input": {
                    "type": "local",
                    "index": "id",
                    "data": [{"id": "a", "v": 1}],
                },
                "parameters": {
                    "type": "yaml",
                    "directory": ".",
                    "filename": "params.yml",
                    "index": "value",
                    "columns": ["p", "missing"],
                },
            },
            directory=str(tmp_path),
        )
    )
    assert pd.isna(cdf._d["parameters"]["missing"]) or cdf._d["parameters"]["missing"] is None


def test_from_flow_rejects_unexpected_loaded_type(monkeypatch):
    class Odd:
        index = pd.Index(["a"])

    monkeypatch.setattr(
        CustomDataFrame,
        "_finalize_df",
        lambda self, *args, **kwargs: Odd(),
    )
    with pytest.raises(ValueError, match="data type of the new data frame"):
        CustomDataFrame.from_flow(
            _flow(
                {
                    "input": {
                        "type": "local",
                        "index": "index",
                        "data": [{"index": "a", "v": 1}],
                    }
                }
            )
        )
