"""CIP-001F Phase 2: Spec / YAML argument coercion hook tests."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from lynguine.assess.compute import (
    Compute,
    _coerce_compute_arg,
    _merge_arg_types,
)
from lynguine.assess.data import CustomDataFrame


class StubTypedCompute(Compute):
    """Subclass that supplies Spec-like types via the hook."""

    def __init__(self, interface, type_map=None):
        super().__init__(interface)
        self._type_map = type_map

    def resolve_arg_types(self, fname: str):
        if self._type_map is None:
            return None
        return dict(self._type_map)


@pytest.fixture
def frame():
    data = pd.DataFrame({"out": [None]}, index=["row0"])
    return CustomDataFrame(data=data, colspecs="cache")


def _register(mocker, compute, fn, name="typed_fn"):
    mocker.patch.object(
        compute,
        "_compute_functions_list",
        return_value=[
            {
                "name": name,
                "function": fn,
                "default_args": {},
                "context": False,
            }
        ],
    )


class TestCoerceHelpers:
    def test_int_from_str(self):
        assert _coerce_compute_arg("n", "7", "int") == 7

    def test_int_rejects_empty(self):
        with pytest.raises(ValueError, match="empty string"):
            _coerce_compute_arg("n", "", "int")

    def test_int_rejects_garbage(self):
        with pytest.raises(ValueError, match="Cannot coerce"):
            _coerce_compute_arg("n", "abc", "int")

    def test_float_from_str(self):
        assert _coerce_compute_arg("x", "1.5", "float") == 1.5

    def test_bool_from_str(self):
        assert _coerce_compute_arg("flag", "yes", "bool") is True
        assert _coerce_compute_arg("flag", "OFF", "bool") is False

    def test_numpy_bool_passes_through_as_bool(self):
        """A bool column yields numpy.bool_; it must coerce, not raise."""
        assert _coerce_compute_arg("flag", np.bool_(True), "bool") is True
        assert _coerce_compute_arg("flag", np.bool_(False), "boolean") is False
        assert _coerce_compute_arg("n", np.bool_(True), "int") == 1
        assert _coerce_compute_arg("x", np.bool_(False), "float") == 0.0

    def test_str_from_int(self):
        assert _coerce_compute_arg("label", 3, "str") == "3"

    def test_none_passthrough(self):
        assert _coerce_compute_arg("n", None, "int") is None

    def test_matrix_asarray(self):
        arr = _coerce_compute_arg("X", [[1, 2], [3, 4]], "matrix")
        assert isinstance(arr, np.ndarray)
        assert arr.shape == (2, 2)

    def test_mapping_requires_mapping(self):
        with pytest.raises(ValueError, match="already be a Mapping"):
            _coerce_compute_arg("cfg", '{"a": 1}', "mapping")
        assert _coerce_compute_arg("cfg", {"a": 1}, "mapping") == {"a": 1}

    def test_sequence_rejects_str(self):
        with pytest.raises(ValueError, match="str/bytes"):
            _coerce_compute_arg("items", "abc", "sequence")
        assert _coerce_compute_arg("items", [1, 2], "sequence") == [1, 2]

    def test_bool_from_numpy_bool(self):
        assert _coerce_compute_arg("flag", np.bool_(True), "bool") is True

    def test_sequence_from_ndarray(self):
        assert _coerce_compute_arg("items", np.array(["a", "b"]), "sequence") == ["a", "b"]
        with pytest.raises(ValueError):
            _coerce_compute_arg("items", np.array(3), "sequence")

    def test_any_passthrough(self):
        value = object()
        assert _coerce_compute_arg("x", value, "any") is value

    def test_unknown_type(self):
        with pytest.raises(ValueError, match="Unknown arg type"):
            _coerce_compute_arg("x", 1, "widget")

    def test_yaml_overrides_hook_merge(self):
        merged = _merge_arg_types({"n": "str", "flag": "bool"}, {"n": "int"})
        assert merged == {"n": "int", "flag": "bool"}


class TestResolveArgTypesHook:
    def test_base_compute_returns_none(self):
        assert Compute({"compute": []}).resolve_arg_types("anything") is None

    def test_hook_none_leaves_strings(self, frame, mocker):
        seen = {}

        def typed_fn(**kwargs):
            seen.update(kwargs)
            return "ok"

        typed_fn.__name__ = "typed_fn"
        compute = StubTypedCompute({"compute": []}, type_map=None)
        _register(mocker, compute, typed_fn)

        compute.run(
            frame,
            {
                "compute": {
                    "function": "typed_fn",
                    "field": "out",
                    "refresh": True,
                    "args": {"n": "3"},
                }
            },
        )
        assert seen["n"] == "3"
        assert frame.get_value_column("out") == "ok"

    def test_hook_coerces_int_bool(self, frame, mocker):
        seen = {}

        def typed_fn(**kwargs):
            seen.update(kwargs)
            return "ok"

        typed_fn.__name__ = "typed_fn"
        compute = StubTypedCompute(
            {"compute": []},
            type_map={"n": "int", "flag": "bool"},
        )
        _register(mocker, compute, typed_fn)

        compute.run(
            frame,
            {
                "compute": {
                    "function": "typed_fn",
                    "field": "out",
                    "refresh": True,
                    "args": {"n": "3", "flag": "true"},
                }
            },
        )
        assert seen["n"] == 3
        assert seen["flag"] is True

    def test_yaml_overrides_hook(self, frame, mocker):
        seen = {}

        def typed_fn(**kwargs):
            seen.update(kwargs)
            return "ok"

        typed_fn.__name__ = "typed_fn"
        compute = StubTypedCompute({"compute": []}, type_map={"n": "str"})
        _register(mocker, compute, typed_fn)

        compute.run(
            frame,
            {
                "compute": {
                    "function": "typed_fn",
                    "field": "out",
                    "refresh": True,
                    "args": {"n": "9"},
                    "arg_types": {"n": "int"},
                }
            },
        )
        assert seen["n"] == 9

    def test_yaml_only_without_hook(self, frame, mocker):
        seen = {}

        def typed_fn(**kwargs):
            seen.update(kwargs)
            return "ok"

        typed_fn.__name__ = "typed_fn"
        compute = Compute({"compute": []})
        _register(mocker, compute, typed_fn)

        compute.run(
            frame,
            {
                "compute": {
                    "function": "typed_fn",
                    "field": "out",
                    "refresh": True,
                    "args": {"x": "2.5"},
                    "arg_types": {"x": "float"},
                }
            },
        )
        assert seen["x"] == 2.5

    def test_invalid_value_raises(self, frame, mocker):
        def typed_fn(**kwargs):
            return "ok"

        typed_fn.__name__ = "typed_fn"
        compute = StubTypedCompute({"compute": []}, type_map={"n": "int"})
        _register(mocker, compute, typed_fn)

        with pytest.raises(ValueError, match="Cannot coerce"):
            compute.run(
                frame,
                {
                    "compute": {
                        "function": "typed_fn",
                        "field": "out",
                        "refresh": True,
                        "args": {"n": "not-a-number"},
                    }
                },
            )
