"""Issue #145: the compute registry is resolved once per run / run_all, not per row."""

from __future__ import annotations

import pandas as pd
import pytest

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame


def _quiet_compute(functions):
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Compute, "load_liquid", lambda self, interface: None)
        mp.setattr(Compute, "add_liquid_filters", lambda self: None)
        compute = Compute({})
    compute.logger = type(
        "L",
        (),
        {name: (lambda *a, **k: None) for name in ("debug", "info", "warning", "error")},
    )()
    compute._liquid_env = None
    calls = {"n": 0}

    def counted_list():
        calls["n"] += 1
        return [{"name": name, "function": fn, "default_args": {}} for name, fn in functions.items()]

    compute._compute_functions_list = counted_list
    return compute, calls


def _frame(n):
    df = pd.DataFrame({"text": [f"row{i}" for i in range(n)], "out": [None] * n})
    return CustomDataFrame(df, colspecs={"input": ["text"], "output": ["out"]})


ENTRY = {"function": "shout", "field": "out", "refresh": True, "row_args": {"text": "text"}}


def test_run_all_builds_registry_once():
    compute, calls = _quiet_compute({"shout": lambda text=None: text.upper()})
    data = _frame(25)
    data.set_index(data.index[0])

    compute.run_all(data, interface={"compute": [ENTRY, dict(ENTRY, field="out")]})

    assert calls["n"] == 1
    data.set_index(data.index[24])
    assert data.get_value_column("out") == "ROW24"


def test_run_builds_registry_once_for_several_entries():
    compute, calls = _quiet_compute({"shout": lambda text=None: text.upper()})
    data = _frame(1)
    data.set_index(data.index[0])

    compute.run(data, {"compute": [ENTRY, ENTRY, ENTRY]})

    assert calls["n"] == 1


def test_lookup_outside_scope_rebuilds():
    compute, calls = _quiet_compute({"shout": lambda text=None: text})
    data = _frame(1)
    data.set_index(data.index[0])

    compute.plan(data, ENTRY)
    compute.plan(data, ENTRY)

    assert calls["n"] == 4  # gcf_ and gca_ per plan


def test_scope_clears_snapshot_after_error():
    def boom(text=None):
        raise RuntimeError("boom")

    compute, calls = _quiet_compute({"boom": boom})
    data = _frame(2)
    data.set_index(data.index[0])

    with pytest.raises(RuntimeError):
        compute.run_all(data, interface={"compute": [dict(ENTRY, function="boom")]})

    assert compute.__dict__.get("_function_list_snapshot") is None
