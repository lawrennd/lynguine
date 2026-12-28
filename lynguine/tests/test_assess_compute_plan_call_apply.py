"""CIP-0034: ``Compute.plan`` / ``call`` / ``apply`` and the pooling policy."""

import contextlib
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest

from lynguine.assess.compute import (
    POOLABLE_EFFECTS,
    Compute,
    ComputeOutcome,
    ComputePlan,
    _function_attr,
    _is_parallel_safe,
    _raise_pre_error,
)


class _Store:
    """Row-addressable stand-in exposing the frame methods ``Compute`` uses."""

    def __init__(self, rows, columns=("out",)):
        self.index = list(rows)
        self.columns = list(columns)
        self.values = {row: dict(vals) for row, vals in rows.items()}
        self._index = self.index[0]
        self.reads_allowed = True
        self.reads_while_blocked = 0

    def get_index(self):
        return self._index

    def set_index(self, index):
        self._index = index

    def get_value_column(self, column):
        self.reads_while_blocked += not self.reads_allowed
        return self.values[self._index].get(column)

    immutable = ()

    def ismutable(self, column):
        return column not in self.immutable

    def _require_column(self, column):
        pass

    def _read_cell(self, index, column, selector=None, subindex=None):
        return self.values[index].get(column)

    def _put_cell(self, index, column, value, selector=None, subindex=None):
        self.values[index][column] = value


def _entry(name, function, effect=None, context=False):
    entry = {"name": name, "function": function, "context": context, "default_args": {}}
    if effect is not None:
        entry["effect"] = effect
    return entry


@pytest.fixture
def compute(mocker):
    mocker.patch("lynguine.assess.compute.Compute.load_liquid")
    mocker.patch("lynguine.assess.compute.Compute.add_liquid_filters")
    interface = MagicMock()
    data = {"compute": [], "precompute": [], "postcompute": []}
    interface.__getitem__.side_effect = data.__getitem__
    interface.__iter__.side_effect = data.__iter__
    interface.__contains__.side_effect = data.__contains__
    interface._directory = "."
    engine = Compute(interface)
    engine.logger = MagicMock()
    engine._liquid_env = MagicMock()
    return engine


def _use_registry(mocker, engine, entries):
    mocker.patch.object(engine, "_compute_functions_list", return_value=entries)
    mocker.patch.object(engine, "resolve_arg_types", return_value={})


def _shout(text):
    return text.upper()


def test_plan_call_apply_matches_run(compute, mocker):
    _use_registry(mocker, compute, [_entry("shout", _shout, effect="external")])
    spec = {"field": "out", "function": "shout", "args": {"text": "hi"}}

    via_run = _Store({"a": {}})
    compute.run(via_run, {"compute": [spec]})

    via_split = _Store({"a": {}})
    plan = compute.plan(via_split, spec)
    compute.apply(via_split, plan, compute.call(plan))

    assert via_run.values == via_split.values == {"a": {"out": "HI"}}


@dataclass
class _Pair:
    a: int
    b: int


class _Failed(Exception):
    pass


def _boom(text):
    raise _Failed("do not log /secret")


_EQUIV_REGISTRY = [
    _entry("shout", _shout, effect="external"),
    _entry("as_mapping", lambda: {"a": 1, "b": 2, "extra": 9}),
    _entry("as_dataclass", lambda: _Pair(a=3, b=4)),
    _entry("as_tuple", lambda: (5, 6)),
    _entry("plus_one", lambda n: n + 1),
    _entry("boom", _boom, effect="external"),
]

_EQUIV_CASES = {
    "soft-fill skip": ({"out": "kept"}, [{"field": "out", "function": "shout", "args": {"text": "x"}}]),
    "refresh": ({"out": "old"}, [{"field": "out", "function": "shout", "args": {"text": "x"}, "refresh": True}]),
    "multi mapping": ({}, [{"field": ["a", "b"], "function": "as_mapping"}]),
    "multi dataclass": ({}, [{"field": ["a", "b"], "function": "as_dataclass"}]),
    "multi tuple": ({}, [{"field": ["a", "b"], "function": "as_tuple"}]),
    "multi underscore": ({}, [{"field": ["_", "b"], "function": "as_tuple"}]),
    "append": ({"out": "first"}, [{"field": "out", "function": "shout", "args": {"text": "x"}, "mode": "append"}]),
    "prepend": ({"out": "first"}, [{"field": "out", "function": "shout", "args": {"text": "x"}, "mode": "prepend", "separator": "|"}]),
    "immutable": ({}, [{"field": "locked", "function": "shout", "args": {"text": "x"}}]),
    "arg_types": ({}, [{"field": "out", "function": "plus_one", "args": {"n": "3"}, "arg_types": {"n": "int"}}]),
    "memo hit": ({}, [
        {"field": "out", "function": "shout", "args": {"text": "a"}, "memo": "inputs"},
        {"field": "out", "function": "shout", "args": {"text": "a"}, "memo": "inputs"},
    ]),
    "memo miss": ({}, [
        {"field": "out", "function": "shout", "args": {"text": "a"}, "memo": "inputs"},
        {"field": "out", "function": "shout", "args": {"text": "b"}, "memo": "inputs"},
    ]),
    "on_error empty in call": ({}, [
        {"field": "out", "function": "boom", "args": {"text": "x"}, "on_error": "empty"},
        {"field": "b", "function": "shout", "args": {"text": "after"}},
    ]),
    "on_error empty in plan": ({}, [
        {"field": ["a", "b"], "function": "plus_one", "args": {"n": "x"}, "arg_types": {"n": "int"}, "on_error": "empty"},
        {"field": "out", "function": "shout", "args": {"text": "after"}},
    ]),
}


def _run_split(engine, store, specs):
    engine.on_error_notices = []
    for spec in specs:
        plan = engine.plan(store, spec)
        if plan is not None:
            engine.apply(store, plan, engine.call(plan))


@pytest.mark.parametrize("case", sorted(_EQUIV_CASES))
def test_run_equals_plan_call_apply(compute, mocker, case):
    _use_registry(mocker, compute, _EQUIV_REGISTRY)
    initial, specs = _EQUIV_CASES[case]
    columns = ("out", "a", "b", "locked")

    results = []
    for use_run in (True, False):
        compute._input_memo = {}
        store = _Store({"r": initial}, columns=columns)
        store.immutable = ("locked",)
        notices = []
        for spec in specs:
            if use_run:
                compute.run(store, {"compute": [spec]})
            else:
                _run_split(compute, store, [spec])
            notices.extend(compute.on_error_notices)
        results.append((store.values, notices))

    assert results[0] == results[1]


def test_equivalence_cases_write_what_we_expect(compute, mocker):
    _use_registry(mocker, compute, _EQUIV_REGISTRY)

    def final(case):
        compute._input_memo = {}
        initial, specs = _EQUIV_CASES[case]
        store = _Store({"r": initial}, columns=("out", "a", "b", "locked"))
        store.immutable = ("locked",)
        _run_split(compute, store, specs)
        return store.values["r"]

    assert final("soft-fill skip") == {"out": "kept"}
    assert final("multi mapping") == {"a": 1, "b": 2}
    assert final("multi underscore") == {"b": 6}
    assert final("prepend") == {"out": "X|first"}
    assert final("immutable") == {}
    assert final("arg_types") == {"out": 4}
    assert final("memo miss") == {"out": "B"}
    assert final("on_error empty in call") == {"out": {}, "b": "AFTER"}
    assert final("on_error empty in plan") == {"a": {}, "b": {}, "out": "AFTER"}


def test_plan_returns_none_on_soft_fill_skip(compute, mocker):
    _use_registry(mocker, compute, [_entry("shout", _shout, effect="external")])
    store = _Store({"a": {"out": "already"}})
    assert compute.plan(store, {"field": "out", "function": "shout", "args": {"text": "x"}}) is None


def test_call_does_not_read_the_frame(compute, mocker):
    _use_registry(mocker, compute, [_entry("shout", _shout, effect="external")])
    store = _Store({"a": {}})
    plan = compute.plan(store, {"field": "out", "function": "shout", "args": {"text": "hi"}})
    assert plan.kwargs == {"text": "hi"}
    store.reads_allowed = False
    outcome = compute.call(plan)
    assert outcome == ComputeOutcome(ok=True, value="HI")


def test_apply_writes_to_the_planned_index_and_leaves_the_focus(compute, mocker):
    _use_registry(mocker, compute, [_entry("shout", _shout, effect="external")])
    store = _Store({"a": {}, "b": {}})
    plan = compute.plan(store, {"field": "out", "function": "shout", "args": {"text": "hi"}})
    store.set_index("b")
    compute.apply(store, plan, compute.call(plan))
    assert store.values == {"a": {"out": "HI"}, "b": {}}
    assert store.get_index() == "b"


@pytest.mark.parametrize(
    "effect, context, function_args, expected",
    [
        ("external", False, None, True),
        ("read-io", False, None, True),
        ("pure", False, None, False),
        ("pure-seeded", False, None, False),
        ("state-passing", False, None, False),
        (None, False, None, False),
        ("external", True, None, False),
        ("external", False, {"text": "shout"}, False),
    ],
)
def test_parallel_safe_policy(compute, mocker, effect, context, function_args, expected):
    _use_registry(
        mocker,
        compute,
        [_entry("fn", _shout, effect=effect, context=context), _entry("shout", _shout)],
    )
    spec = {"field": "out", "function": "fn", "args": {}}
    if function_args:
        spec["function_args"] = function_args
    plan = compute.plan(_Store({"a": {}}), spec)
    assert plan.parallel_safe is expected
    assert plan.effect == effect


def test_poolable_effects_are_exactly_external_and_read_io():
    assert POOLABLE_EFFECTS == frozenset({"external", "read-io"})


def test_prep_failure_raises_from_plan_under_raise(compute, mocker):
    _use_registry(mocker, compute, [])
    with pytest.raises(Exception):
        compute.plan(_Store({"a": {}}), {"field": "out", "function": "missing"})


def test_prep_failure_becomes_pre_error_under_empty(compute, mocker):
    _use_registry(mocker, compute, [])
    compute.on_error_notices = []
    store = _Store({"a": {}})
    plan = compute.plan(store, {"field": "out", "function": "missing", "on_error": "empty"})
    assert isinstance(plan, ComputePlan)
    assert plan.pre_error is not None and plan.parallel_safe is False
    outcome = compute.call(plan)
    assert not outcome.ok and outcome.error is plan.pre_error
    compute.apply(store, plan, outcome)
    assert store.values["a"]["out"] == {}
    assert compute.on_error_notices == [{"function": "missing", "index": "a"}]


def test_failed_call_reraises_in_apply_under_raise(compute, mocker):
    def boom(text):
        raise RuntimeError("nope")

    _use_registry(mocker, compute, [_entry("boom", boom, effect="external")])
    store = _Store({"a": {}})
    plan = compute.plan(store, {"field": "out", "function": "boom", "args": {"text": "x"}})
    outcome = compute.call(plan)
    assert not outcome.ok
    with pytest.raises(RuntimeError, match="nope"):
        compute.apply(store, plan, outcome)


def test_pooled_calls_match_serial(compute, mocker):
    def slow_shout(text):
        # Later rows finish first, so completion order differs from index order.
        time.sleep(0.002 * (20 - int(text.split()[1])))
        return text.upper()

    _use_registry(mocker, compute, [_entry("slow_shout", slow_shout, effect="external")])
    rows = {f"r{i}": {"text": f"row {i}"} for i in range(16)}

    def specs():
        return {"field": "out", "function": "slow_shout", "row_args": {"text": "text"}}

    serial = _Store(rows, columns=("text", "out"))
    for row in serial.index:
        serial.set_index(row)
        compute.run(serial, {"compute": [specs()]})

    pooled = _Store(rows, columns=("text", "out"))
    plans = []
    for row in pooled.index:
        pooled.set_index(row)
        plans.append(compute.plan(pooled, specs()))
    assert all(p.parallel_safe for p in plans)
    pooled.reads_allowed = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(compute.call, plans))
    pooled.reads_allowed = True
    for plan, outcome in zip(plans, outcomes):
        compute.apply(pooled, plan, outcome)

    assert pooled.reads_while_blocked == 0
    assert pooled.values == serial.values
    assert pooled.values["r3"]["out"] == "ROW 3"


def _fake_vongole_candidates(names):
    """Stand-in ``vongole.candidates`` so the development path runs without vongole."""
    module = types.ModuleType("vongole.candidates")
    module.get_candidates = lambda: {name: object() for name in names}
    module.development_resolution_scope = lambda record: contextlib.nullcontext()
    return module


def test_pooled_development_candidates_recorded_once(compute, mocker):
    from lynguine.assess.select import PROFILE_DEVELOPMENT

    names = [f"cand{i}" for i in range(5)]
    mocker.patch.dict(sys.modules, {"vongole.candidates": _fake_vongole_candidates(names)})

    def make(name):
        def fn(text):
            time.sleep(0.001)
            return f"{name}:{text}"
        return fn

    _use_registry(mocker, compute, [_entry(n, make(n), effect="external") for n in names])
    compute._compute_profile = PROFILE_DEVELOPMENT
    compute._candidates_used = []

    store = _Store({f"r{i}": {} for i in range(16)})
    plans = []
    for i, row in enumerate(store.index):
        store.set_index(row)
        plans.append(compute.plan(store, {"field": "out", "function": names[i % 5], "args": {"text": row}}))
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(compute.call, plans))

    assert all(o.ok for o in outcomes)
    used = compute.candidates_used()
    assert sorted(used) == names
    assert len(used) == len(set(used))


def test_record_candidate_used_is_thread_safe(compute):
    compute._candidates_used = []
    barrier = threading.Barrier(8)

    def record():
        barrier.wait()
        for i in range(200):
            compute._record_candidate_used(f"c{i % 5}")

    threads = [threading.Thread(target=record) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(compute.candidates_used()) == [f"c{i}" for i in range(5)]


def test_unregistered_entry_is_not_parallel_safe():
    assert _is_parallel_safe(None, {}) is False


def test_function_attr_handles_objects_without_dict():
    assert _function_attr(len, "invoke") is None


def test_raise_pre_error_placeholder_raises():
    with pytest.raises(RuntimeError):
        _raise_pre_error(text="x")


def test_plan_requires_function(compute):
    with pytest.raises(ValueError, match="no function"):
        compute.plan(_Store({"a": {}}), {"field": "out"})


def test_empty_failure_without_field_records_notice_only(compute, mocker):
    def boom(text):
        raise RuntimeError("nope")

    _use_registry(mocker, compute, [_entry("boom", boom)])
    if hasattr(compute, "on_error_notices"):
        del compute.on_error_notices
    store = _Store({"a": {}})
    plan = compute.plan(store, {"function": "boom", "args": {"text": "x"}, "on_error": "empty"})
    compute.apply(store, plan, compute.call(plan))
    assert compute.on_error_notices == [{"function": "boom", "index": "a"}]
    assert store.values == {"a": {}}


class _StrictStore(_Store):
    """Raises ``KeyError`` for a column the row does not have yet."""

    def get_value_column(self, column):
        return self.values[self._index][column]

    def _read_cell(self, index, column, selector=None, subindex=None):
        return self.values[index][column]


def test_append_to_absent_column_writes_new_value(compute, mocker):
    _use_registry(mocker, compute, [_entry("shout", _shout)])
    store = _StrictStore({"a": {}}, columns=())
    spec = {"field": "out", "function": "shout", "args": {"text": "hi"}, "mode": "append"}
    plan = compute.plan(store, spec)
    compute.apply(store, plan, compute.call(plan))
    assert store.values["a"]["out"] == "HI"
