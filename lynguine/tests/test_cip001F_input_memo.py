"""CIP-001F Phase 3: input-hash memoisation tests."""

from __future__ import annotations

import pandas as pd
import pytest

from lynguine.assess.compute import Compute, _memo_inputs_enabled
from lynguine.assess.data import CustomDataFrame


@pytest.fixture
def frame():
    data = pd.DataFrame(
        {"out": [None], "inp": ["alpha"]},
        index=["row0"],
    )
    return CustomDataFrame(data=data, colspecs="cache")


@pytest.fixture
def compute_instance():
    return Compute({"compute": []})


def _register(mocker, compute, fn, name="memo_fn"):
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


class TestMemoOptIn:
    def test_skip_if_inputs_unchanged(self):
        assert _memo_inputs_enabled({"skip_if_inputs_unchanged": True})
        assert not _memo_inputs_enabled({"skip_if_inputs_unchanged": False})

    def test_memo_inputs_synonym(self):
        assert _memo_inputs_enabled({"memo": "inputs"})
        assert _memo_inputs_enabled({"memo": True})
        assert not _memo_inputs_enabled({})


class TestInputMemoRun:
    def test_second_call_skipped_when_inputs_unchanged(self, frame, compute_instance, mocker):
        calls = {"n": 0}

        def memo_fn(seed="x"):
            calls["n"] += 1
            return f"out-{seed}-{calls['n']}"

        memo_fn.__name__ = "memo_fn"
        _register(mocker, compute_instance, memo_fn)

        entry = {
            "function": "memo_fn",
            "field": "out",
            "refresh": False,
            "skip_if_inputs_unchanged": True,
            "args": {"seed": "a"},
        }
        compute_instance.run(frame, {"compute": entry})
        first = frame.get_value_column("out")
        assert calls["n"] == 1

        compute_instance.run(frame, {"compute": entry})
        assert calls["n"] == 1
        assert frame.get_value_column("out") == first

    def test_input_change_recomputes(self, frame, compute_instance, mocker):
        calls = {"n": 0}

        def memo_fn(seed="x"):
            calls["n"] += 1
            return f"out-{seed}"

        memo_fn.__name__ = "memo_fn"
        _register(mocker, compute_instance, memo_fn)

        compute_instance.run(
            frame,
            {
                "compute": {
                    "function": "memo_fn",
                    "field": "out",
                    "skip_if_inputs_unchanged": True,
                    "args": {"seed": "a"},
                }
            },
        )
        assert frame.get_value_column("out") == "out-a"
        assert calls["n"] == 1

        compute_instance.run(
            frame,
            {
                "compute": {
                    "function": "memo_fn",
                    "field": "out",
                    "skip_if_inputs_unchanged": True,
                    "args": {"seed": "b"},
                }
            },
        )
        assert frame.get_value_column("out") == "out-b"
        assert calls["n"] == 2

    def test_refresh_true_forces_recompute(self, frame, compute_instance, mocker):
        calls = {"n": 0}

        def memo_fn(seed="x"):
            calls["n"] += 1
            return f"out-{calls['n']}"

        memo_fn.__name__ = "memo_fn"
        _register(mocker, compute_instance, memo_fn)

        entry = {
            "function": "memo_fn",
            "field": "out",
            "memo": "inputs",
            "args": {"seed": "a"},
        }
        compute_instance.run(frame, {"compute": entry})
        assert calls["n"] == 1

        compute_instance.run(
            frame,
            {"compute": {**entry, "refresh": True}},
        )
        assert calls["n"] == 2
        assert frame.get_value_column("out") == "out-2"

    def test_missing_outputs_always_compute(self, frame, compute_instance, mocker):
        calls = {"n": 0}

        def memo_fn(seed="x"):
            calls["n"] += 1
            return f"filled-{calls['n']}"

        memo_fn.__name__ = "memo_fn"
        _register(mocker, compute_instance, memo_fn)

        compute_instance.run(
            frame,
            {
                "compute": {
                    "function": "memo_fn",
                    "field": "out",
                    "skip_if_inputs_unchanged": True,
                    "args": {"seed": "a"},
                }
            },
        )
        assert calls["n"] == 1
        assert frame.get_value_column("out") == "filled-1"

    def test_without_opt_in_soft_fill_skips(self, frame, compute_instance, mocker):
        calls = {"n": 0}

        def memo_fn(seed="x"):
            calls["n"] += 1
            return f"out-{seed}"

        memo_fn.__name__ = "memo_fn"
        _register(mocker, compute_instance, memo_fn)

        compute_instance.run(
            frame,
            {
                "compute": {
                    "function": "memo_fn",
                    "field": "out",
                    "args": {"seed": "a"},
                }
            },
        )
        assert calls["n"] == 1

        # Present output + no memo opt-in → classic soft-fill skip even if args change
        compute_instance.run(
            frame,
            {
                "compute": {
                    "function": "memo_fn",
                    "field": "out",
                    "args": {"seed": "b"},
                }
            },
        )
        assert calls["n"] == 1
        assert frame.get_value_column("out") == "out-a"
