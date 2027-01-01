"""A boolean from a table behaves in Liquid as a Python bool does.

Backlog: 2026-12-29_liquid-numpy-false-is-true.
"""
import copy

import numpy as np
import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame
from lynguine.util.liquid import lax_environment, render_liquid, render_template

TEMPLATES = [
    "{{ x }}",
    "{% if x %}shown{% endif %}",
    "{% if x == false %}shown{% endif %}",
    "{% if x == true %}shown{% endif %}",
    "{% if x != false %}shown{% endif %}",
    "{% unless x %}shown{% endunless %}",
    "{% if x and true %}shown{% endif %}",
    "{% if x or false %}shown{% endif %}",
    "{% case x %}{% when false %}no{% when true %}yes{% endcase %}",
    "{{ x | default: 'none' }}",
    "{{ x | default: 'none', allow_false: true }}",
    "{{ x | append: '!' }}",
]


def _render(source, **kwargs):
    return render_template(lax_environment(), source, kwargs)


@pytest.mark.parametrize("value", [True, False])
@pytest.mark.parametrize("source", TEMPLATES)
def test_same_as_python_bool(source, value):
    assert _render(source, x=np.bool_(value)) == _render(source, x=value)


@pytest.mark.parametrize("value", [True, False])
@pytest.mark.parametrize("source", TEMPLATES)
def test_render_liquid_same_as_python_bool(source, value):
    assert render_liquid(source, x=np.bool_(value)) == render_liquid(source, x=value)


def test_expected_output():
    """The values in the task's table, so the tests above do not only compare."""
    source = (
        "{{ x }}"
        "{% if x %} if{% endif %}"
        "{% if x == false %} equal{% endif %}"
        "{% unless x %} unless{% endunless %}"
    )
    assert _render(source, x=np.False_) == "false equal unless"
    assert _render(source, x=np.True_) == "true if"


@pytest.mark.parametrize(
    ("source", "data"),
    [
        ("{% for r in x %}{% if r.ok %}{{ r.n }}{% endif %}{% endfor %}",
         [{"n": 1, "ok": np.False_}, {"n": 2, "ok": np.True_}]),
        ("{% for r in x %}{% if r %}2{% endif %}{% endfor %}", (np.False_, np.True_)),
        ("{% if x.a.b[0].c %}{% else %}2{% endif %}",
         {"a": {"b": [{"c": np.False_}]}}),
        ("{% assign good = x | where: 'ok', true %}{{ good[0].n }}",
         [{"n": 1, "ok": np.False_}, {"n": 2, "ok": np.True_}]),
    ],
    ids=["rows", "tuple", "nested", "where"],
)
def test_inside_lists_and_mappings(source, data):
    assert _render(source, x=data) == "2"


def test_callers_data_is_not_changed():
    data = {"flag": np.False_, "rows": [{"ok": np.True_}], "pair": (np.False_, 1)}
    before = copy.deepcopy(data)
    _render("{{ flag }}{{ rows[0].ok }}{{ pair }}", **data)
    assert data == before
    assert type(data["flag"]) is np.bool_
    assert type(data["rows"][0]["ok"]) is np.bool_
    assert type(data["pair"][0]) is np.bool_


def test_other_values_are_unchanged():
    """Zero is true in Liquid, and numpy numbers and text print as before."""
    source = "{{ x }}{% if x %} shown{% endif %}"
    assert _render(source, x=np.int64(0)) == "0 shown"
    assert _render(source, x=np.float64(0.5)) == "0.5 shown"
    assert _render(source, x="False") == "False shown"
    assert _render(source, x=None) == ""


@pytest.mark.parametrize("dtype", ["bool", "boolean", "object"])
def test_boolean_column_through_view_to_value(dtype):
    frame = pd.DataFrame(
        {"changed": pd.Series([False, True], index=["a", "b"], dtype=dtype)}
    )
    data = CustomDataFrame(frame)
    data.update_name_column_map("changed", "changed")
    view = {"liquid": "{% if changed %}Warning{% else %}Same{% endif %} {{ changed }}"}
    shown = {}
    for index in ["a", "b"]:
        data.set_index(index)
        shown[index] = data.view_to_value(view)
    assert shown == {"a": "Same false", "b": "Warning true"}
