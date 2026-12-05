"""CIP-0011 contract: three-phase pipeline, column_args writeback, access thin policy."""

from __future__ import annotations

import pandas as pd
import pytest

from lynguine.access.io import finalize_data
from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame


def _compute_with_fns(interface, functions):
    """Build Compute with liquid/logger patched out and a custom function list."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Compute, "load_liquid", lambda self, interface: None)
        mp.setattr(Compute, "add_liquid_filters", lambda self: None)
        compute = Compute(interface)
    compute.logger = type(
        "L",
        (),
        {
            "debug": lambda *a, **k: None,
            "info": lambda *a, **k: None,
            "warning": lambda *a, **k: None,
            "error": lambda *a, **k: None,
        },
    )()
    compute._liquid_env = None
    compute._compute_functions_list = lambda: [
        {"name": name, "function": fn, "default_args": {}} for name, fn in functions.items()
    ]
    return compute


def _mutable_frame(rows):
    df = pd.DataFrame(rows)
    return CustomDataFrame(df, colspecs={"output": list(df.columns)})


def test_run_pipeline_phase_order():
    order = []

    def mark_pre(**kwargs):
        order.append("pre")
        return "pre"

    def mark_mid(**kwargs):
        order.append("mid")
        return "mid"

    def mark_post(**kwargs):
        order.append("post")
        return "post"

    interface = {
        "precompute": [{"function": "mark_pre", "field": "pre_f", "refresh": True}],
        "compute": [{"function": "mark_mid", "field": "mid_f", "refresh": True}],
        "postcompute": [{"function": "mark_post", "field": "post_f", "refresh": True}],
    }
    compute = _compute_with_fns(
        interface,
        {"mark_pre": mark_pre, "mark_mid": mark_mid, "mark_post": mark_post},
    )
    data = _mutable_frame([{"pre_f": None, "mid_f": None, "post_f": None}])
    data.set_index(data.index[0])

    compute.run_pipeline(data)

    assert order == ["pre", "mid", "post"]
    assert data.get_value_column("pre_f") == "pre"
    assert data.get_value_column("mid_f") == "mid"
    assert data.get_value_column("post_f") == "post"


def test_run_stays_single_phase():
    """``run`` must not silently execute stored pre/post lists."""
    order = []

    def mark_pre(**kwargs):
        order.append("pre")
        return "pre"

    def mark_mid(**kwargs):
        order.append("mid")
        return "mid"

    interface = {
        "precompute": [{"function": "mark_pre", "field": "pre_f", "refresh": True}],
        "compute": [{"function": "mark_mid", "field": "mid_f", "refresh": True}],
    }
    compute = _compute_with_fns(interface, {"mark_pre": mark_pre, "mark_mid": mark_mid})
    data = _mutable_frame([{"pre_f": None, "mid_f": None}])
    data.set_index(data.index[0])

    compute.run(data, {"compute": interface["compute"]})

    assert order == ["mid"]
    assert data.get_value_column("pre_f") is None or pd.isna(data.get_value_column("pre_f"))


def test_run_accepts_explicit_phase_keys():
    """Callers may pass ``precompute`` / ``postcompute`` without renaming to ``compute``."""
    order = []

    def mark_pre(**kwargs):
        order.append("pre")
        return "pre"

    def mark_post(**kwargs):
        order.append("post")
        return "post"

    compute = _compute_with_fns(
        {},
        {"mark_pre": mark_pre, "mark_post": mark_post},
    )
    data = _mutable_frame([{"pre_f": None, "post_f": None}])
    data.set_index(data.index[0])

    compute.run(
        data,
        {"precompute": [{"function": "mark_pre", "field": "pre_f", "refresh": True}]},
    )
    compute.run(
        data,
        {"postcompute": [{"function": "mark_post", "field": "post_f", "refresh": True}]},
    )

    assert order == ["pre", "post"]
    assert data.get_value_column("pre_f") == "pre"
    assert data.get_value_column("post_f") == "post"


def test_run_rejects_multiple_phase_keys():
    compute = _compute_with_fns({}, {"noop": lambda **k: None})
    data = _mutable_frame([{"x": None}])
    data.set_index(data.index[0])
    with pytest.raises(ValueError, match="exactly one phase key"):
        compute.run(
            data,
            {
                "precompute": [{"function": "noop", "field": "x"}],
                "compute": [{"function": "noop", "field": "x"}],
            },
        )


def test_postcompute_column_args_sees_compute_writes():
    def set_counts(**kwargs):
        return 3

    def sum_values(values=None, **kwargs):
        return int(sum(v for v in values if v is not None and not pd.isna(v)))

    interface = {
        "compute": [{"function": "set_counts", "field": "review_word_count", "refresh": True}],
        "postcompute": [
            {
                "function": "sum_values",
                "field": "total",
                "refresh": True,
                "column_args": {"values": "review_word_count"},
            }
        ],
    }
    compute = _compute_with_fns(
        interface, {"set_counts": set_counts, "sum_values": sum_values}
    )
    data = _mutable_frame(
        [
            {"review_word_count": None, "total": None},
            {"review_word_count": None, "total": None},
        ]
    )
    # Fill per-row compute fields, then one postcompute on the focused row
    # so column_args sees values written by compute.
    compute.run_all(data, interface={"compute": interface["compute"]})
    data.set_index(data.index[0])
    compute.run(data, {"compute": interface["postcompute"]})

    assert data.get_value_column("total") == 6


def test_run_all_pre_post_wrappers_call_phases():
    order = []

    def mark_pre(**kwargs):
        order.append("pre")
        return "pre"

    def mark_mid(**kwargs):
        order.append("mid")
        return "mid"

    def mark_post(**kwargs):
        order.append("post")
        return "post"

    interface = {
        "precompute": [{"function": "mark_pre", "field": "pre_f", "refresh": True}],
        "compute": [{"function": "mark_mid", "field": "mid_f", "refresh": True}],
        "postcompute": [{"function": "mark_post", "field": "post_f", "refresh": True}],
    }
    compute = _compute_with_fns(
        interface,
        {"mark_pre": mark_pre, "mark_mid": mark_mid, "mark_post": mark_post},
    )
    data = _mutable_frame([{"pre_f": None, "mid_f": None, "post_f": None}])

    compute.run_all(data, pre=True, post=True)

    assert order == ["pre", "mid", "post"]


def test_preprocess_uses_precompute_list():
    def mark_pre(**kwargs):
        return "from_pre"

    interface = {
        "precompute": [{"function": "mark_pre", "field": "pre_f", "refresh": True}],
        "compute": [{"function": "unused", "field": "x", "refresh": True}],
    }
    compute = _compute_with_fns(
        interface, {"mark_pre": mark_pre, "unused": lambda data, **k: "nope"}
    )
    data = _mutable_frame([{"pre_f": None, "x": None}])
    data.set_index(data.index[0])

    compute.preprocess(data)

    assert data.get_value_column("pre_f") == "from_pre"


def test_finalize_data_rejects_postcompute_key():
    df = pd.DataFrame({"a": [1]})
    with pytest.raises(ValueError, match="assess-only|postcompute"):
        finalize_data(df, {"postcompute": [{"function": "sum", "field": "t"}]})


def test_finalize_data_rejects_column_args_in_compute():
    df = pd.DataFrame({"scores": [1, 2], "avg": [None, None]})
    with pytest.raises(ValueError, match="column_args|assess-only"):
        finalize_data(
            df,
            {
                "compute": [
                    {
                        "function": "calculate_mean",
                        "field": "avg",
                        "column_args": {"values": "scores"},
                    }
                ]
            },
        )


def test_finalize_data_thin_row_compute_still_works():
    def double_a(a=None, **kwargs):
        return int(a) * 2

    df = pd.DataFrame({"a": [2, 3], "b": [None, None]})

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Compute, "load_liquid", lambda self, interface: None)
        mp.setattr(Compute, "add_liquid_filters", lambda self: None)
        mp.setattr(
            Compute,
            "_compute_functions_list",
            lambda self: [
                {"name": "double_a", "function": double_a, "default_args": {}}
            ],
        )
        out, _ = finalize_data(
            df.copy(),
            {
                "compute": [
                    {
                        "function": "double_a",
                        "field": "b",
                        "row_args": {"a": "a"},
                    }
                ]
            },
        )

    assert list(out["b"]) == [4, 6]
