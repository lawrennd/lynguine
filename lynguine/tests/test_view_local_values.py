"""A view's ``local`` values apply to that view and the views inside it only.

Backlog: 2026-12-28_view-local-values-leak.
"""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame

TEMPLATES = {"display": "{a}", "liquid": "{{a}}"}


@pytest.fixture(params=sorted(TEMPLATES))
def view(request):
    """Build a view that shows ``a``, optionally with a ``local`` value for it."""

    def build(local=None):
        built = {request.param: TEMPLATES[request.param]}
        return built if local is None else {**built, "local": {"a": local}}

    return build


def _frame():
    return CustomDataFrame(pd.DataFrame({"a": ["row"]}, index=["x"]))


def test_local_values_do_not_reach_later_views(view):
    assert _frame().view_to_value(view("mine"), {"a": "row"}) == "mine"
    assert _frame().view_to_value(view(), {"a": "row"}) == "row"


@pytest.mark.parametrize("wrap", [lambda v: v, lambda v: {"join": {**v, "separator": "|"}}])
def test_local_values_do_not_reach_the_next_view_in_a_list(view, wrap):
    result = _frame().view_to_value(wrap({"list": [view("mine"), view()]}), {"a": "row"})
    assert result in (["mine", "row"], "mine|row")


def test_local_values_reach_the_views_inside(view):
    outer = {"list": [view(), view("inner")], "local": {"a": "outer"}}
    assert _frame().view_to_value(outer, {"a": "row"}) == ["outer", "inner"]


def test_the_callers_dictionaries_are_unchanged(view):
    kwargs, local = {"a": "row"}, {"b": "given"}
    _frame().view_to_value(view("mine"), kwargs, local)
    assert (kwargs, local) == ({"a": "row"}, {"b": "given"})


def test_display_does_not_change_its_mapping():
    kwargs = {"a": "row"}
    assert _frame().display_to_value("{a}", kwargs, {"a": "mine"}) == "mine"
    assert kwargs == {"a": "row"}
