"""CIP-0044: list the compute functions that a flow names."""

import copy

import pandas as pd
import pytest

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame
from lynguine.assess.policy import FunctionUse, functions_used
from lynguine.config.interface import Interface


def uses(interface):
    return [(use.function, use.where) for use in functions_used(interface)]


@pytest.mark.parametrize("phase", ["precompute", "compute", "postcompute"])
def test_phase_with_one_entry_or_a_list(phase):
    entry = {"function": "today", "field": "date"}
    assert uses({phase: entry}) == [("today", f"{phase}.function")]
    assert uses({phase: [entry, {"function": "f"}]}) == [
        ("today", f"{phase}[0].function"),
        ("f", f"{phase}[1].function"),
    ]


def test_function_args():
    entry = {"function": "f", "function_args": {"key": "g", "other": "h"}}
    assert uses({"compute": [entry]}) == [
        ("f", "compute[0].function"),
        ("g", "compute[0].function_args.key"),
        ("h", "compute[0].function_args.other"),
    ]


@pytest.mark.parametrize("key", sorted(CustomDataFrame.valid_data_types()))
def test_every_store_that_a_flow_loads(key):
    store = {"compute": {"function": "f", "function_args": {"a": "g"}}}
    assert uses({key: store}) == [
        ("f", f"{key}.compute.function"),
        ("g", f"{key}.compute.function_args.a"),
    ]


def test_store_given_as_a_list():
    interface = {"input": [{"type": "csv"}, {"compute": [{"function": "f"}]}]}
    assert uses(interface) == [("f", "input[1].compute[0].function")]


def test_nested_stores():
    inner = {"type": "csv", "compute": {"function": "inner"}}
    interface = {
        "input": {
            "type": "hstack",
            "compute": [{"function": "outer"}],
            "specifications": [
                {"type": "csv"},
                # A series has one specification, not a list.
                {"type": "series", "specifications": inner},
            ],
        }
    }
    assert uses(interface) == [
        ("outer", "input.compute[0].function"),
        ("inner", "input.specifications[1].specifications.compute.function"),
    ]


def test_store_read_only_through_store_args():
    interface = {
        "lookup": {
            "type": "csv",
            "filename": "lookup.csv",
            "compute": {"function": "f"},
        }
    }
    assert uses(interface) == [("f", "lookup.compute.function")]


def test_views():
    named = {"compute": {"function": "named"}}
    run = {"compute": {"compute": [{"function": "run"}]}}
    entry = {
        "function": "f",
        "view_args": {"text": {"join": {"list": [{"field": "a"}, named, run]}}},
    }
    base = "compute.view_args.text.join.list"
    assert uses({"compute": entry}) == [
        ("f", "compute.function"),
        ("named", f"{base}[1].compute.function"),
        ("run", f"{base}[2].compute.compute[0].function"),
    ]


def test_view_arguments_may_have_any_name():
    view = {"compute": {"function": "g"}}
    entry = {"function": "f", "view_args": {"local": view, "compute": view}}
    assert uses({"compute": entry}) == [
        ("f", "compute.function"),
        ("g", "compute.view_args.local.compute.function"),
        ("g", "compute.view_args.compute.compute.function"),
    ]


def test_local_values_in_a_view_are_not_views():
    view = {"liquid": "{{x}}", "local": {"compute": {"function": "not_run"}}}
    interface = {"compute": {"function": "f", "view_args": {"text": view}}}
    assert uses(interface) == [("f", "compute.function")]


@pytest.mark.parametrize(
    "interface",
    [
        {},
        {"input": {"type": "csv"}},
        {"compute": []},
        {"compute": None},
        {"compute": [{"field": "x"}, None, "text"]},
        {"compute": {"function": None, "function_args": None, "view_args": None}},
        {"compute": {"function_args": {"a": None}}},
        {"input": None, "output": "text"},
    ],
)
def test_nothing_named(interface):
    assert functions_used(interface) == []


def test_keys_of_an_application_are_left_to_it():
    assert functions_used({"review": [{"compute": {"function": "f"}}]}) == []


def test_repeats_and_templates_are_kept():
    interface = {"compute": [{"function": "f"}, {"function": "f"}, {"function": "{{x}}"}]}
    assert [use.function for use in functions_used(interface)] == ["f", "f", "{{x}}"]


def test_the_configuration_is_not_changed():
    interface = {
        "compute": {"function": "f"},
        "input": {"compute": {"function": "g"}},
    }
    before = copy.deepcopy(interface)
    functions_used(interface)
    assert interface == before


def test_no_engine_is_built_and_no_data_is_read(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("should not be called")

    monkeypatch.setattr(Compute, "__init__", fail)
    monkeypatch.setattr("lynguine.access.io.read_data", fail)
    interface = {
        "input": {
            "type": "csv",
            "filename": "missing.csv",
            "compute": {"function": "f"},
        }
    }
    assert functions_used(interface) == [FunctionUse("f", "input.compute.function")]


def write_flow(directory, name, text):
    directory.mkdir(exist_ok=True)
    (directory / name).write_text(text)


def test_inherited_entries(tmp_path):
    write_flow(
        tmp_path / "parent",
        "_lynguine.yml",
        """
input:
  type: csv
  filename: parent.csv
  index: id
  compute: {function: parent_input, field: a}
compute:
- {function: parent_compute, field: b}
""",
    )
    write_flow(
        tmp_path / "child",
        "_lynguine.yml",
        """
inherit: {directory: ../parent, filename: _lynguine.yml}
input:
  type: csv
  filename: child.csv
  index: id
  compute: {function: child_input, field: c}
""",
    )
    interface = Interface.from_file(
        user_file="_lynguine.yml",
        directory=str(tmp_path / "child"),
        allowed_roots=[str(tmp_path)],
    )
    before = repr(interface)
    assert sorted(uses(interface)) == [
        ("child_input", "input.specifications[1].compute.function"),
        ("parent_compute", "compute[0].function"),
        ("parent_input", "input.specifications[0].compute.function"),
    ]
    assert repr(interface) == before


def test_covers_what_the_engine_looks_up(tmp_path, monkeypatch):
    """Load and run a real flow, and compare with the names the engine looks up."""
    pd.DataFrame({"id": ["x", "y"], "a": ["1", "2"]}).to_csv(
        tmp_path / "in.csv", index=False
    )
    flow = {
        "base_directory": str(tmp_path),
        "input": {
            "type": "csv",
            "directory": str(tmp_path),
            "filename": "in.csv",
            "index": "id",
            "compute": {"function": "in_store", "field": "loaded"},
        },
        "cache": {
            "type": "csv",
            "directory": str(tmp_path),
            "filename": "cache.csv",
            "columns": ["b", "c", "d"],
        },
        "precompute": {"function": "before", "field": "b"},
        "compute": [
            {
                "function": "uses_both",
                "field": "c",
                "function_args": {"helper": "helper"},
                "view_args": {"text": {"compute": {"compute": {"function": "in_view"}}}},
            }
        ],
        "postcompute": [{"function": "after", "field": "d"}],
    }
    names = {"in_store", "before", "uses_both", "helper", "in_view", "after"}

    def entry(name):
        return {
            "name": name,
            "function": lambda **kwargs: name,
            "default_args": {},
            "context": False,
        }

    looked_up = set()
    original = Compute.gcf_

    def spy(self, function, data):
        looked_up.add(function)
        return original(self, function, data)

    monkeypatch.setattr(
        Compute, "_compute_functions_list", lambda self: [entry(n) for n in names]
    )
    monkeypatch.setattr(Compute, "gcf_", spy)

    listed = {use.function for use in functions_used(flow)}
    data = CustomDataFrame.from_flow(copy.deepcopy(flow))
    data.compute.run_all(data)

    assert looked_up == names
    assert listed == names
