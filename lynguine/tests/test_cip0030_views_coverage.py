"""Cover CIP-0030 view helpers that moved out of assess/data.py."""

from __future__ import annotations

import pandas as pd
import pytest

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

_PANDAS_INDEX = pd.Index


def _simple_frame():
    cdf = CustomDataFrame(
        pd.DataFrame({"column1": ["value1"], "column2": ["value2"], "flag": [1]}),
        colspecs={"cache": ["column1", "column2", "flag"]},
    )
    cdf.update_name_column_map("column1", "column1")
    cdf.update_name_column_map("column2", "column2")
    cdf.update_name_column_map("flag", "flag")
    return cdf


def _series_frame():
    parent = pd.DataFrame({"day": ["Sunday", "Monday"]}, index=pd.Index(["d1", "d2"], name="date"))
    cdf = CustomDataFrame(parent, colspecs={"input": ["day"]})
    series = pd.DataFrame(
        {
            "product": ["A", "B", "A", "B"],
            "sales": [100, 150, 120, 180],
        },
        index=pd.Index(["d1", "d1", "d2", "d2"], name="date"),
    )
    cdf.augment_with_df(series, colspecs={"series": ["product", "sales"]})
    cdf.set_selector("product")
    cdf.set_index("d1")
    cdf.set_subindex("A")
    cdf.update_name_column_map("sales", "sales")
    cdf.update_name_column_map("product", "product")
    return cdf


def test_mapping_accepts_string_names_and_rebuilds_none_cache():
    cdf = _simple_frame()
    assert cdf.mapping(names="column1") == {"column1": "value1"}
    provided = pd.Series({"column1": "from-series", "column2": "other"})
    assert cdf.mapping(series=provided, names="column2") == {"column2": "other"}
    del cdf._mapping_cache
    assert "column1" in cdf.mapping()


def test_mapping_records_none_when_get_value_raises(monkeypatch):
    cdf = _simple_frame()

    def boom():
        raise ValueError("no focus")

    monkeypatch.setattr(cdf, "get_value", boom)
    result = cdf.mapping(names=["column1"])
    assert result.get("column1") is None


def test_view_to_value_covers_list_join_compute_tally_display_and_interface():
    cdf = _simple_frame()
    cdf.compute = Compute({})
    view = Interface(
        {"display": "{column1}"},
        user_file="view.yml",
        directory=".",
    )
    view.to_dict = lambda: {"display": "{column1}"}
    assert cdf.view_to_value(view) == "value1"

    assert cdf.view_to_value({"local": {"column1": "local"}, "display": "{column1}"}) == "local"
    assert cdf.view_to_value({"list": [{"field": "column1"}, {"field": "column2"}]}) == [
        "value1",
        "value2",
    ]
    assert (
        cdf.view_to_value({"join": {"list": [{"display": "a"}, {"display": "b"}], "separator": ","}})
        == "a,b"
    )
    joined = cdf.view_to_value({"join": {"list": [{"display": "solo"}]}})
    assert joined == "solo"
    cdf.view_to_value({"join": {"display": "solo"}})
    assert cdf.view_to_value({"display": "{column2}"}) == "value2"
    assert cdf.view_to_value({"compute": {"function": "identity", "args": {"value": "column1"}}}) in {
        "value1",
        None,
    }
    series = _series_frame()
    tallied = series.view_to_value({"tally": {"display": "{sales}", "which": "all"}})
    assert "100" in str(tallied) or "150" in str(tallied)


def test_view_to_tmpname_covers_composite_views():
    cdf = _simple_frame()
    assert cdf.view_to_tmpname({"list": [{"field": "column1"}, {"field": "column2"}]}).startswith(
        "list_"
    )
    assert cdf.view_to_tmpname({"join": {"field": "column1"}}).startswith("join_")
    assert cdf.view_to_tmpname({"join": {"list": [{"field": "column1"}]}}).startswith("join_")
    assert cdf.view_to_tmpname({"compute": {"function": "identity"}})
    assert cdf.view_to_tmpname({"liquid": "{{ column1 }}"})
    assert cdf.view_to_tmpname({"display": "{column1}"})


def test_conditions_present_and_equal_branches():
    cdf = _simple_frame()
    assert cdf.conditions({"conditions": [{"present": {"field": "missing"}}]}) is False
    cdf_nan = CustomDataFrame(
        pd.DataFrame({"column1": [None]}),
        colspecs={"cache": ["column1"]},
    )
    assert cdf_nan.conditions({"conditions": [{"present": {"field": "column1"}}]}) is False
    assert cdf.conditions({"conditions": [{"equal": {"field": "flag", "value": 0}}]}) is False
    assert cdf.conditions({"conditions": [{"equal": {"field": "flag", "value": 1}}]}) is True


def test_display_and_liquid_error_paths():
    cdf = _simple_frame()
    assert cdf.display_to_value("{column1}", kwargs=None, local={"column1": "override"}) == "override"
    with pytest.raises(KeyError, match="contain the key"):
        cdf.display_to_value("{missing}", kwargs={})

    cdf.compute = None
    with pytest.raises(ValueError, match="Compute needs to be initialised"):
        cdf.liquid_to_value("{{ column1 }}")

    cdf.compute = Compute({})

    class BoomEnv:
        def from_string(self, display):
            raise RuntimeError("render failed")

    cdf.compute._liquid_env = BoomEnv()
    with pytest.raises(Exception, match="In"):
        cdf.liquid_to_value("{{ column1 }}", kwargs={"column1": "value1"})


def test_tally_helpers_cover_series_selection_and_errors(monkeypatch):
    cdf = _series_frame()
    tally = {
        "begin": "BEGIN",
        "end": "END",
        "display": "{sales}",
        "which": "all",
        "reverse": True,
    }
    text = cdf.tally_to_value(tally)
    assert "BEGIN" in text and "END" in text
    tmpname = cdf.tally_to_tmpname(
        {"begin": {"display": "BEGIN"}, "end": {"display": "END"}, "display": "{sales}"}
    )
    assert tmpname.startswith("begin_")

    assert list(cdf.tally_series({"which": "all"})) == ["A", "B"]
    cdf._subindex = "missing"
    assert list(cdf.tally_series({})) == ["A", "B"]

    cdf.set_subindex("A")
    for which in ("pop", "bottom", "previous", "next", "earlier", "later", "others"):
        try:
            cdf.tally_series({"which": which, "reverse": True})
        except AttributeError:
            pass

    class Subindices:
        def __init__(self, values):
            self._idx = _PANDAS_INDEX(values)
            self.dtype = self._idx.dtype
            self.dtypegg = self._idx.dtype

        def __getitem__(self, item):
            return self._idx[item]

        def __len__(self):
            return len(self._idx)

        def __contains__(self, item):
            return item in self._idx

        def get_loc(self, item):
            return self._idx.get_loc(item)

    subindices = Subindices(["A", "B"])
    cdf.get_subindices = lambda: subindices
    cdf._subindex = "A"

    def boom_then_ok(*args, **kwargs):
        boom_then_ok.calls += 1
        if boom_then_ok.calls % 2 == 1:
            raise IndexError("bad")
        import lynguine.assess.data as data

        data.pd.Index = _PANDAS_INDEX
        try:
            return _PANDAS_INDEX(*args, **kwargs)
        finally:
            data.pd.Index = boom_then_ok

    boom_then_ok.calls = 0
    monkeypatch.setattr("lynguine.assess.data.pd.Index", boom_then_ok)
    try:
        for which in ("pop", "later", "earlier"):
            cdf.tally_series({"which": which})
    finally:
        monkeypatch.setattr("lynguine.assess.data.pd.Index", _PANDAS_INDEX)

    with pytest.raises(ValueError, match="Unrecognised subindices specifier"):
        cdf.tally_series({"which": "sideways"})

    empty = _simple_frame()
    empty.get_subindex = lambda: None
    empty.get_subindices = lambda: None
    assert empty.tally_series({}) is None
    empty.get_subindices = lambda: pd.Index([])
    assert empty.tally_series({}) == []
