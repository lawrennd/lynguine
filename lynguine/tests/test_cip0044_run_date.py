"""CIP-0044: the application gives a run its date, and lynguine never fills it in."""

import datetime
import logging

import pandas as pd
import pytest

from lynguine.access.io import read_data
from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface
from lynguine.util import dates
from lynguine.util.dataframe import current, former
from lynguine.util.liquid import render_liquid

DAY = datetime.date(2026, 10, 1)
OTHER = datetime.date(2025, 2, 3)
LOGGER = "lynguine.util.dates"


@pytest.fixture(autouse=True)
def fresh_warnings(monkeypatch):
    monkeypatch.setattr(dates, "_WARNED", set())


def warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.name == LOGGER]


def store(tmp_path, **extra):
    return {
        "type": "local",
        "index": "name",
        "base_directory": str(tmp_path),
        "data": [{"name": "a", "due": "x"}, {"name": "b", "due": "y"}],
        **extra,
    }


def flow(tmp_path, compute=None, **extra):
    result = {
        "base_directory": str(tmp_path),
        "input": store(tmp_path),
        "cache": {
            "type": "csv",
            "index": "name",
            "filename": "cache.csv",
            "directory": str(tmp_path),
            "columns": ["out"],
        },
        **extra,
    }
    if compute is not None:
        result["compute"] = compute
    return result


def constant(value):
    return {
        "type": "local",
        "index": "k",
        "select": "r",
        "data": [{"k": "r", "run_date": value}],
    }


ROW = {
    "function": "render_liquid",
    "field": "out",
    "args": {"template": "on {{ d }}"},
    "row_args": {"d": "run_date"},
}
IN_STORE = {
    "function": "render_liquid",
    "field": "seen",
    "args": {"template": "on {{ d }}", "d": "{{ run_date }}"},
}
TODAY = {"function": "today", "field": "out"}


def run(interface, **kwargs):
    data = CustomDataFrame.from_flow(interface, **kwargs)
    data.compute.run_all(data)
    return data


def values(data, column):
    return [str(v) for v in data.to_pandas()[column]]


@pytest.mark.parametrize("as_interface", [False, True])
def test_a_main_compute_reads_it_through_row_args(tmp_path, as_interface):
    interface = flow(tmp_path, [ROW])
    if as_interface:
        interface = Interface(interface, directory=str(tmp_path), user_file="f.yml")
    data = run(interface, run_date=DAY)
    assert values(data, "out") == ["on 2026-10-01"] * 2


def test_a_store_compute_reads_it_through_args(tmp_path):
    interface = flow(tmp_path)
    interface["input"]["compute"] = IN_STORE
    data = CustomDataFrame.from_flow(interface, run_date=DAY)
    assert values(data, "seen") == ["on 2026-10-01"] * 2


def test_nested_stores_get_it(tmp_path):
    interface = flow(tmp_path)
    nested = [
        store(tmp_path, compute=IN_STORE),
        {**store(tmp_path, compute={"function": "today", "field": "day"})},
    ]
    nested[1]["data"] = [{"name": "a", "z": 1}, {"name": "b", "z": 2}]
    interface["input"] = {
        "type": "hstack",
        "index": "name",
        "base_directory": str(tmp_path),
        "specifications": nested,
    }
    data = CustomDataFrame.from_flow(interface, run_date=DAY)
    assert values(data, "seen") == ["on 2026-10-01"] * 2
    assert values(data, "day") == ["2026-10-01"] * 2


def test_a_view_can_show_it(tmp_path):
    interface = flow(
        tmp_path,
        [
            {
                "function": "render_liquid",
                "field": "out",
                "args": {"template": "{{ v }}"},
                "view_args": {"v": {"liquid": "{{ run_date }}!"}},
            }
        ],
    )
    assert values(run(interface, run_date=DAY), "out") == ["2026-10-01!"] * 2


def test_the_flows_own_date_is_used_instead(tmp_path):
    interface = flow(tmp_path, [ROW], constants=constant("2025-02-03"))
    interface["input"]["compute"] = IN_STORE
    data = run(interface, run_date=DAY)
    assert values(data, "out") == ["on 2025-02-03"] * 2
    assert values(data, "seen") == ["on 2025-02-03"] * 2
    interface = flow(tmp_path, [TODAY], constants=constant("2025-02-03"))
    assert values(run(interface, run_date=DAY), "out") == ["2025-02-03"] * 2


def test_an_engine_used_again_forgets_an_earlier_flows_date(tmp_path):
    engine = Compute(flow(tmp_path, [TODAY]), run_date=DAY)
    CustomDataFrame.from_flow(
        flow(tmp_path, constants=constant("2025-02-03")), compute=engine
    )
    assert engine.run_date == OTHER
    CustomDataFrame.from_flow(flow(tmp_path), compute=engine)
    assert engine.run_date == DAY


def test_a_flow_that_uses_it_and_has_none_does_not_load(tmp_path):
    with pytest.raises(ValueError, match="the run has no date.*run_date="):
        CustomDataFrame.from_flow(flow(tmp_path, [ROW]))
    interface = flow(tmp_path)
    interface["input"]["compute"] = IN_STORE
    with pytest.raises(ValueError, match="the run has no date"):
        CustomDataFrame.from_flow(interface)


def test_a_column_called_run_date_is_left_alone(tmp_path):
    interface = flow(tmp_path, [ROW])
    interface["input"]["data"] = [
        {"name": "a", "run_date": "p"},
        {"name": "b", "run_date": "q"},
    ]
    assert values(run(interface), "out") == ["on p", "on q"]
    assert values(run(interface, run_date=DAY), "out") == ["on p", "on q"]


def test_a_flow_that_does_not_use_it_is_unchanged(tmp_path):
    with_date = CustomDataFrame.from_flow(flow(tmp_path), run_date=DAY)
    without = CustomDataFrame.from_flow(flow(tmp_path))
    pd.testing.assert_frame_equal(with_date.to_pandas(), without.to_pandas())
    assert "constants" not in with_date._d


def test_a_functions_own_template_names_are_not_mistaken_for_it(tmp_path):
    entry = {
        "function": "render_liquid",
        "field": "out",
        "args": {"template": "{{ run_date }}", "run_date": "mine"},
    }
    assert values(run(flow(tmp_path, [entry])), "out") == ["mine"] * 2


def test_other_templates_in_stores_are_not_expanded_because_of_it(tmp_path):
    interface = flow(tmp_path)
    interface["input"]["compute"] = {
        "function": "render_liquid",
        "field": "seen",
        "args": {
            "template": "{{ d }} {{ other }}",
            "d": "{{ run_date }}",
            "other": "{{ kept }}",
        },
    }
    data = CustomDataFrame.from_flow(interface, run_date=DAY)
    assert values(data, "seen") == ["2026-10-01 {{ kept }}"] * 2


@pytest.mark.parametrize("bad", [datetime.datetime(2026, 10, 1), "2026-10-01", 3])
def test_it_must_be_a_date_without_a_time(tmp_path, bad):
    for make in (
        lambda: Compute({}, run_date=bad),
        lambda: Compute.from_flow({}, run_date=bad),
        lambda: CustomDataFrame.compute_from_flow({}, run_date=bad),
        lambda: CustomDataFrame.from_flow(flow(tmp_path), run_date=bad),
    ):
        with pytest.raises(TypeError, match="without a time"):
            make()


def test_the_entry_points_give_it_to_the_engine():
    assert Compute({}).run_date is None
    assert Compute({}, run_date=DAY).run_date == DAY
    assert Compute.from_flow({}, run_date=DAY).run_date == DAY
    assert CustomDataFrame.compute_from_flow({}, run_date=DAY).run_date == DAY
    assert (
        CustomDataFrame.compute_from_flow({}, compute={}, run_date=DAY).run_date == DAY
    )
    engine = Compute({}, run_date=DAY)
    assert CustomDataFrame.compute_from_flow({}, compute=engine, run_date=DAY) is engine
    with pytest.raises(ValueError, match="different run_date"):
        CustomDataFrame.compute_from_flow({}, compute=engine, run_date=OTHER)


def test_an_existing_subclass_needs_no_change(tmp_path):
    class Old(Compute):
        def __init__(self, interface, compute_profile=None):
            super().__init__(interface, compute_profile)

        @classmethod
        def from_flow(cls, interface, compute_profile=None):
            return cls(interface, compute_profile)

    interface = flow(tmp_path, [ROW])
    data = run(interface, compute_cls=Old, run_date=DAY)
    assert type(data.compute) is Old
    assert values(data, "out") == ["on 2026-10-01"] * 2
    assert run(flow(tmp_path, [TODAY]), compute_cls=Old).compute.run_date is None


def test_a_scope_gives_it_to_stores_read_directly(tmp_path):
    details = store(tmp_path, compute={"function": "today", "field": "day"})
    with dates.run_scope(DAY):
        frame, _ = read_data(details)
        with dates.run_scope():
            assert dates.current_run_date() == DAY
    assert list(frame["day"]) == ["2026-10-01"] * 2
    assert dates.current_run_date() is None


class Clock(datetime.datetime):
    """A clock that is a day later each time it is read."""

    reads = 0

    @classmethod
    def now(cls, tz=None):
        cls.reads += 1
        return datetime.datetime(2020, 1, 1) + datetime.timedelta(days=cls.reads)


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(Clock, "reads", 0)
    monkeypatch.setattr(dates.datetime, "datetime", Clock)
    return Clock


def test_today_gives_the_run_date_and_does_not_read_the_clock(tmp_path, clock, caplog):
    entry = {**TODAY, "args": {"format": "%d/%m/%Y"}}
    with caplog.at_level(logging.WARNING):
        data = run(flow(tmp_path, [entry]), run_date=DAY)
    assert values(data, "out") == ["01/10/2026"] * 2
    assert clock.reads == 0
    assert warnings(caplog) == []


def test_today_without_one_warns_once_in_each_run(tmp_path, clock, caplog):
    data = CustomDataFrame.from_flow(flow(tmp_path, [{**TODAY, "refresh": True}]))
    with caplog.at_level(logging.WARNING):
        data.compute.run_all(data)
        out = values(data, "out")
        assert len(set(out)) == 1 and out[0].startswith("2020-01-")
        [message] = warnings(caplog)
        assert '"today"' in message and "run_date" in message
        data.compute.run_all(data)
    assert len(warnings(caplog)) == 2


@pytest.mark.parametrize(
    "value", ["now", "Today", "5 March", "10:30", "March", "Tuesday", "2026"]
)
def test_the_date_filter_warns_when_it_reads_the_clock(value, caplog):
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            render_liquid("{{ d | date: '%Y-%m-%d' }}", d=value)
    expected = 0 if value.isdigit() else 1  # Digits alone are a timestamp.
    assert len(warnings(caplog)) == expected
    if expected:
        assert "run_date" in warnings(caplog)[0]


@pytest.mark.parametrize(
    "value", ["2026-10-01", "1 October 2026", "2026-10-01 10:30", "", "word", None, 0]
)
def test_the_date_filter_does_not_warn_otherwise(value, caplog):
    with caplog.at_level(logging.WARNING):
        render_liquid("{{ d | date: '%Y' }}", d=value)
    assert warnings(caplog) == []


@pytest.mark.parametrize(
    "value",
    ["now", "5 March", "March", "2026-10-01", "word", "", None, 0, "86400", DAY],
)
@pytest.mark.parametrize("fmt", ["%Y-%m-%d", ""])
def test_the_date_filter_gives_liquids_own_result(value, fmt):
    import liquid

    template = "{{ d | date: f }}"
    plain = liquid.Environment().parse(template).render({"d": value, "f": fmt})
    assert render_liquid(template, d=value, f=fmt) == plain


def test_the_date_filter_warns_once_per_run_for_values_in_the_data(tmp_path, caplog):
    entry = {
        "function": "render_liquid",
        "field": "out",
        "args": {"template": "{{ d | date: '%m' }}"},
        "row_args": {"d": "due"},
    }
    interface = flow(tmp_path, [entry])
    interface["input"]["data"] = [
        {"name": "a", "due": "5 March"},
        {"name": "b", "due": "6 April"},
    ]
    with caplog.at_level(logging.WARNING):
        data = run(interface)
    assert values(data, "out") == ["03", "04"]
    [message] = warnings(caplog)
    assert "March" not in message


def test_liquid_in_a_store_warns_too(tmp_path, caplog):
    interface = flow(tmp_path, constants=constant("2025-02-03"))
    interface["input"]["compute"] = {
        "function": "render_liquid",
        "field": "seen",
        "args": {"template": "{{ y }}", "y": "{{ 'now' | date: '%Y' }}"},
    }
    with caplog.at_level(logging.WARNING):
        CustomDataFrame.from_flow(interface)
    assert len(warnings(caplog)) == 1


def test_current_and_former_need_the_date():
    frame = pd.DataFrame(
        {
            "start": pd.to_datetime(["2020-01-01", "2020-01-01"]),
            "end": pd.to_datetime(["2026-09-30", "2026-10-01"]),
        }
    )
    assert list(current(frame, today=DAY)) == [False, True]
    assert list(former(frame, today=DAY)) == [True, False]
    for function in (current, former):
        with pytest.raises(TypeError, match="today"):
            function(frame)


def test_the_run_date_is_not_saved(tmp_path):
    data = run(flow(tmp_path, [ROW]), run_date=DAY)
    data.save_flows()
    assert "run_date" not in pd.read_csv(tmp_path / "cache.csv").columns


def test_a_constant_that_is_not_a_date_can_be_read_but_today_ignores_it(
    tmp_path, caplog
):
    both = [ROW, {**TODAY, "field": "day"}]
    interface = flow(tmp_path, both, constants=constant("spring term"))
    interface["cache"]["columns"] = ["out", "day"]
    with caplog.at_level(logging.WARNING):
        data = run(interface, run_date=DAY)
    assert values(data, "out") == ["on spring term"] * 2
    assert values(data, "day") == ["2026-10-01"] * 2
    assert any("is not a date" in r.getMessage() for r in caplog.records)


def test_a_view_of_the_field_needs_it(tmp_path):
    def entry(field):
        return {
            "function": "render_liquid",
            "field": "out",
            "args": {"template": "{{ v }}"},
            "view_args": {"v": {"field": field}},
        }

    interface = flow(tmp_path, [entry("run_date")])
    assert values(run(interface, run_date=DAY), "out") == ["2026-10-01"] * 2
    with pytest.raises(ValueError, match="the run has no date"):
        CustomDataFrame.from_flow(flow(tmp_path, [entry("run_date")]))
    assert values(run(flow(tmp_path, [entry("due")])), "out") == ["x", "y"]


def test_the_name_in_plain_text_does_not_count_as_a_use(tmp_path):
    entry = {**TODAY, "comment": "replace this with run_date"}
    data = CustomDataFrame.from_flow(flow(tmp_path, [entry]))
    assert data.compute.run_date is None


def test_a_broken_template_that_names_it_counts_as_a_use(tmp_path):
    entry = {
        "function": "render_liquid",
        "field": "out",
        "args": {"template": "{{ v }}"},
        "view_args": {"v": {"liquid": "{% if run_date %}no end"}},
    }
    with pytest.raises(ValueError, match="the run has no date"):
        CustomDataFrame.from_flow(flow(tmp_path, [entry]))


def test_it_can_be_given_together_with_a_project_root(tmp_path):
    engine = Compute.from_flow({}, project_root=str(tmp_path), run_date=DAY)
    assert engine.run_date == DAY


@pytest.mark.parametrize("text", ["not a date", "2026-13-45", "99:99"])
def test_text_that_is_not_a_date_does_not_need_the_clock(text, caplog):
    with caplog.at_level(logging.WARNING):
        dates.warn_if_clock_needed(text)
    assert warnings(caplog) == []


def test_a_compute_inside_an_applications_args_gets_the_date(tmp_path):
    """As in referia's PopulateButton, which keeps its compute under ``args``."""
    compute = {
        "function": "render_liquid",
        "field": "out",
        "args": {"template": "{{ day }}"},
        "row_args": {"day": "run_date"},
    }
    button = {"type": "PopulateButton", "args": {"target": "out", "compute": compute}}
    data = CustomDataFrame.from_flow(flow(tmp_path, review=[button]), run_date=DAY)
    data.compute.run(data, {"compute": [compute]})
    assert data.to_pandas()["out"].iloc[0] == "2026-10-01"


def test_a_functions_own_args_are_not_a_use(tmp_path):
    args = {"template": "x", "compute": {"row_args": {"day": "run_date"}}}
    entry = {
        "type": "Button",
        "compute": {"function": "render_liquid", "field": "out", "args": args},
    }
    data = CustomDataFrame.from_flow(flow(tmp_path, review=[entry]), run_date=DAY)
    assert "constants" not in data._d
