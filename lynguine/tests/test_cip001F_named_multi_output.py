"""CIP-001F Phase 1: named multi-output contract tests."""

from __future__ import annotations

from collections import namedtuple
from dataclasses import dataclass

import pandas as pd
import pytest

from lynguine.assess.compute import Compute, _unpack_multi_output
from lynguine.assess.data import CustomDataFrame


@pytest.fixture
def multi_frame():
    data = pd.DataFrame(
        {"a": [None], "b": [None], "c": [None]},
        index=["row0"],
    )
    return CustomDataFrame(data=data, colspecs="cache")


@pytest.fixture
def compute_instance():
    return Compute({"compute": []})


def _register(mocker, compute, fn, name="multi_fn"):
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


class TestUnpackHelper:
    def test_mapping_by_name_reorders(self):
        vals = _unpack_multi_output(
            "f",
            ["b", "a"],
            {"a": 1, "b": 2, "extra": 9},
        )
        assert vals == [2, 1]

    def test_mapping_missing_key_errors(self):
        with pytest.raises(ValueError, match="missing field"):
            _unpack_multi_output("f", ["a", "b"], {"a": 1})

    def test_dataclass_by_name(self):
        @dataclass
        class Out:
            a: int
            b: int

        assert _unpack_multi_output("f", ["b", "a"], Out(a=1, b=2)) == [2, 1]

    def test_namedtuple_by_name(self):
        Out = namedtuple("Out", ["a", "b"])
        assert _unpack_multi_output("f", ["b", "a"], Out(a=1, b=2)) == [2, 1]

    def test_tuple_positional(self):
        assert _unpack_multi_output("f", ["a", "b"], (10, 20)) == [10, 20]

    def test_list_positional(self):
        assert _unpack_multi_output("f", ["a", "b"], [10, 20]) == [10, 20]

    def test_scalar_errors(self):
        with pytest.raises(ValueError, match="neither a Mapping"):
            _unpack_multi_output("f", ["a", "b"], 42)


class TestRunNamedMultiOutput:
    def test_mapping_writes_by_name(self, multi_frame, compute_instance, mocker):
        def multi_fn():
            return {"b": "bee", "a": "aye", "extra": "ignored"}

        multi_fn.__name__ = "multi_fn"
        _register(mocker, compute_instance, multi_fn)

        compute_instance.run(
            multi_frame,
            {
                "compute": {
                    "function": "multi_fn",
                    "field": ["a", "b"],
                    "refresh": True,
                }
            },
        )
        assert multi_frame.get_value_column("a") == "aye"
        assert multi_frame.get_value_column("b") == "bee"

    def test_mapping_missing_field_raises(self, multi_frame, compute_instance, mocker):
        def multi_fn():
            return {"a": "aye"}

        multi_fn.__name__ = "multi_fn"
        _register(mocker, compute_instance, multi_fn)

        with pytest.raises(ValueError, match="missing field"):
            compute_instance.run(
                multi_frame,
                {
                    "compute": {
                        "function": "multi_fn",
                        "field": ["a", "b"],
                        "refresh": True,
                    }
                },
            )

    def test_tuple_positional_regression(self, multi_frame, compute_instance, mocker):
        def multi_fn():
            return ("first", "second")

        multi_fn.__name__ = "multi_fn"
        _register(mocker, compute_instance, multi_fn)

        compute_instance.run(
            multi_frame,
            {
                "compute": {
                    "function": "multi_fn",
                    "field": ["a", "b"],
                    "refresh": True,
                }
            },
        )
        assert multi_frame.get_value_column("a") == "first"
        assert multi_frame.get_value_column("b") == "second"

    def test_single_field_unchanged(self, multi_frame, compute_instance, mocker):
        def one_fn():
            return "solo"

        one_fn.__name__ = "one_fn"
        _register(mocker, compute_instance, one_fn, name="one_fn")

        compute_instance.run(
            multi_frame,
            {
                "compute": {
                    "function": "one_fn",
                    "field": "c",
                    "refresh": True,
                }
            },
        )
        assert multi_frame.get_value_column("c") == "solo"
