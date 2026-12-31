"""CIP-0044: ``today`` and ``render_liquid`` are ordinary functions."""

import datetime
import inspect
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
from liquid.exceptions import LiquidNameError

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame
from lynguine.util import dates, liquid, text
from lynguine.util.liquid import _string_filter

TEMPLATES = [
    "Hello {{ name }}, {{ missing }}{% nonsense %}!",
    "{{ name | url_escape }} {{ name | markdownify }} {{ n | to_i }}",
    "{{ name | relative_url }} {{ name | absolute_url }}",
    "{% for x in items %}{{ x | upcase }}{% endfor %}{{ gone }}",
]
VALUES = {"name": "a *b*", "n": "3.7", "items": ["x", "y"], "gone": np.nan}


def entry(engine, name):
    [found] = [e for e in engine._compute_functions_list() if e["name"] == name]
    return found


class Shouting(Compute):
    """An application's engine, with a filter of its own."""

    def add_liquid_filters(self):
        super().add_liquid_filters()
        self._liquid_env.filters["shout"] = _string_filter(lambda s: s.upper() + "!")


class FixedClock(datetime.datetime):
    moment = datetime.datetime(2020, 1, 31, 23, 59)

    @classmethod
    def now(cls, tz=None):
        return cls.moment


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(dates.datetime, "datetime", FixedClock)
    monkeypatch.setattr(FixedClock, "moment", FixedClock.moment)
    return FixedClock


def test_today_without_a_run_date_has_the_time_of_the_listing(clock):
    found = entry(Compute({}), "today")
    assert inspect.isfunction(found["function"])
    assert found["function"].__module__ == "lynguine.util.dates"
    assert found["default_args"] == {"format": "%Y-%m-%d"}
    assert found["function"]() == "2020-01-31"
    clock.moment += datetime.timedelta(minutes=2)
    assert found["function"]() == "2020-01-31"
    assert found["function"](format="%d %B") == "31 January"
    assert entry(Compute({}), "today")["function"]() == "2020-02-01"


@pytest.mark.parametrize("template", TEMPLATES)
def test_render_liquid_gives_the_same_result_without_an_engine(template):
    engine = Compute({})
    found = entry(engine, "render_liquid")
    assert found["function"] is liquid.render_liquid
    assert found["context"] is False
    expected = text.render_liquid(engine, template, **VALUES)
    assert found["function"](template=template, **VALUES) == expected


def test_an_engine_with_its_own_filter_keeps_its_own_version():
    template = "{{ name | shout }}"
    found = entry(Shouting({}), "render_liquid")
    assert found["function"] is text.render_liquid
    assert found["context"] is True
    assert found["function"](Shouting({}), template, name="a") == "A!"
    # It does not leak into lynguine's own.
    with pytest.raises(LiquidNameError):
        liquid.render_liquid(template, name="a")
    assert entry(Compute({}), "render_liquid")["function"] is liquid.render_liquid


@pytest.mark.parametrize(
    "change",
    [
        lambda e: e._liquid_env.filters.update(to_i=str),
        lambda e: e._liquid_env.filters.pop("to_i"),
        lambda e: e._liquid_env.tags.pop("if"),
        lambda e: setattr(e._liquid_env, "strict_filters", False),
        lambda e: setattr(e, "_liquid_env", liquid.lax_environment()),
    ],
)
def test_any_other_change_is_noticed(change):
    engine = Compute({})
    change(engine)
    assert entry(engine, "render_liquid")["function"] is text.render_liquid


@pytest.mark.parametrize(
    ("engine", "template", "expected"),
    [
        (Compute, "Dear {{ who }}", ["Dear a", "Dear b"]),
        (Shouting, "{{ who | shout }}", ["A!", "B!"]),
    ],
)
def test_both_work_in_a_flow(engine, template, expected, clock):
    data = CustomDataFrame(
        pd.DataFrame({"who": ["a", "b"], "date": "", "text": ""}, index=["x", "y"])
    )
    flow = {
        "compute": [
            {"function": "today", "field": "date", "args": {"format": "%Y"}},
            {
                "function": "render_liquid",
                "field": "text",
                "args": {"template": template},
                "row_args": {"who": "who"},
            },
        ]
    }
    data.compute = engine(flow)
    data.compute.run_all(data)
    result = data.to_pandas()
    assert list(result["text"]) == expected
    assert [str(v) for v in result["date"]] == ["2020", "2020"]


@pytest.mark.parametrize("name", ["today", "render_liquid"])
@pytest.mark.parametrize("engine", [Compute, Shouting])
def test_neither_runs_in_worker_threads(engine, name):
    data = CustomDataFrame(pd.DataFrame({"who": ["a"]}, index=["x"]))
    compute = engine({})
    plan = compute.plan(
        data, {"function": name, "field": "out", "args": {"template": ""}}, index="x"
    )
    assert plan.parallel_safe is False


@pytest.mark.parametrize("module", ["lynguine.util.liquid", "lynguine.util.dates"])
def test_modules_import_by_themselves(module):
    subprocess.run([sys.executable, "-c", f"import {module}"], check=True)
