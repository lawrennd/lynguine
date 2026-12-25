"""CIP-0033: ``inherit.select_columns`` / ``inherit.ignore_columns`` push-down."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import yaml

import lynguine.access.io as io
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, sort_keys=False)


def _load(tmp_path: Path, filename: str) -> Interface:
    return Interface.from_file(
        user_file=filename, directory=str(tmp_path), allowed_roots=[str(tmp_path)]
    )


def _frame(tmp_path: Path, filename: str) -> pd.DataFrame:
    return CustomDataFrame.from_flow(_load(tmp_path, filename)).to_pandas()


def _yaml_spec(filename, index="Name", **extra):
    return {"type": "yaml", "directory": ".", "filename": filename, "index": index, **extra}


def _assert_restricted(full, projected, dropped):
    """``projected`` equals ``full`` minus the ``dropped`` columns."""
    assert set(dropped) <= set(full.columns)
    expected = full.drop(columns=dropped)
    assert sorted(projected.columns) == sorted(expected.columns)
    pd.testing.assert_frame_equal(
        projected.loc[:, sorted(projected.columns)],
        expected.loc[:, sorted(expected.columns)],
    )


DOCS = [
    {"Name": "a", "title": "Alpha", "score": 1.0, "wide": "x" * 40},
    {"Name": "b", "title": "Beta", "score": 2.0, "wide": "y" * 40},
]


def _chain(tmp_path, *, a_input=None, b_inherit=None, b_output=True, c_inherit=None):
    """A (docs input, cluster output) -> B (label output) -> C (note output)."""
    _write(tmp_path / "docs.yml", DOCS)
    _write(tmp_path / "cluster.yml", [{"Name": "a", "cluster": 1}, {"Name": "b", "cluster": 2}])
    _write(tmp_path / "label.yml", [{"Name": "a", "label": "la"}, {"Name": "b", "label": "lb"}])
    _write(
        tmp_path / "00_A.yml",
        {"input": a_input or _yaml_spec("docs.yml"), "output": _yaml_spec("cluster.yml")},
    )
    b = {"inherit": {"directory": ".", "filename": "00_A.yml", **(b_inherit or {})}}
    if b_output:
        b["output"] = _yaml_spec("label.yml")
    _write(tmp_path / "01_B.yml", b)
    _write(
        tmp_path / "02_C.yml",
        {
            "inherit": {"directory": ".", "filename": "01_B.yml", **(c_inherit or {})},
            "output": _yaml_spec("note.yml", columns=["note"]),
        },
    )
    return "02_C.yml"


# --- Configurations without the new keys -------------------------------------


def test_without_projection_reads_everything(tmp_path):
    df = _frame(tmp_path, _chain(tmp_path))
    assert sorted(df.columns) == ["cluster", "label", "note", "score", "title", "wide"]


def test_without_projection_specs_carry_no_projection(tmp_path):
    iface = _load(tmp_path, _chain(tmp_path))
    for node in Interface._spec_nodes(iface["input"]):
        assert "projection" not in node and "projection_checks" not in node


# --- Single hop ---------------------------------------------------------------


def test_single_hop_select(tmp_path):
    _chain(tmp_path)
    full = _frame(tmp_path, "01_B.yml")
    _write(
        tmp_path / "01_B_sel.yml",
        {
            "inherit": {"directory": ".", "filename": "00_A.yml", "select_columns": ["title"]},
            "output": _yaml_spec("label.yml"),
        },
    )
    _assert_restricted(full, _frame(tmp_path, "01_B_sel.yml"), ["score", "wide", "cluster"])


def test_single_hop_ignore(tmp_path):
    _chain(tmp_path)
    full = _frame(tmp_path, "01_B.yml")
    _write(
        tmp_path / "01_B_ign.yml",
        {
            "inherit": {"directory": ".", "filename": "00_A.yml", "ignore_columns": ["wide"]},
            "output": _yaml_spec("label.yml"),
        },
    )
    _assert_restricted(full, _frame(tmp_path, "01_B_ign.yml"), ["wide"])


def test_pushdown_marks_every_leaf_and_keeps_keys(tmp_path):
    iface = _load(tmp_path, _chain(tmp_path, c_inherit={"select_columns": ["title", "label"]}))
    spec = iface["input"]
    leaves = [n for n in Interface._spec_nodes(spec) if Interface._is_leaf_spec(n)]
    assert len(leaves) == 3
    for leaf in leaves:
        assert leaf["projection"] == "partial"
        assert leaf["select_columns"] == ["title", "label", "Name"]
    [check] = spec["projection_checks"]
    assert check["select_columns"] == ["title", "label"]
    assert "02_C.yml" in check["edge"]


# --- The A -> B -> C table in CIP-0033 *Propagation* --------------------------


def test_table_b_nothing_c_selects(tmp_path):
    full = _frame(tmp_path, _chain(tmp_path))
    df = _frame(tmp_path, _chain(tmp_path, c_inherit={"select_columns": ["title", "label"]}))
    _assert_restricted(full, df, ["score", "wide", "cluster"])


def test_table_b_superset_c_subset(tmp_path):
    full = _frame(tmp_path, _chain(tmp_path))
    df = _frame(
        tmp_path,
        _chain(
            tmp_path,
            b_inherit={"select_columns": ["title", "score", "cluster"]},
            c_inherit={"select_columns": ["title", "cluster"]},
        ),
    )
    _assert_restricted(full, df, ["score", "wide", "label"])


def test_table_b_excludes_c_request_raises_naming_b(tmp_path):
    filename = _chain(
        tmp_path,
        b_inherit={"select_columns": ["title", "score"]},
        c_inherit={"select_columns": ["title", "cluster"]},
    )
    with pytest.raises(ValueError, match=r'"cluster" is in an inherited source but was projected out by .*01_B\.yml'):
        _frame(tmp_path, filename)


def test_ceiling_is_a_configuration_error_when_no_leaf_can_supply(tmp_path):
    filename = _chain(
        tmp_path,
        b_inherit={"select_columns": ["title", "score"]},
        b_output=False,
        c_inherit={"select_columns": ["title", "cluster"]},
    )
    with pytest.raises(ValueError, match=r'requests "cluster", which is projected out by .*01_B\.yml'):
        _load(tmp_path, filename)


def test_table_b_selects_c_nothing(tmp_path):
    full = _frame(tmp_path, _chain(tmp_path))
    df = _frame(tmp_path, _chain(tmp_path, b_inherit={"select_columns": ["title", "score"]}))
    _assert_restricted(full, df, ["wide", "cluster"])


def test_b_ignore_then_c_select_of_excluded_raises(tmp_path):
    filename = _chain(
        tmp_path,
        b_inherit={"ignore_columns": ["wide"]},
        c_inherit={"select_columns": ["title", "wide"]},
    )
    with pytest.raises(ValueError, match=r'"wide" .*projected out by .*01_B\.yml'):
        _frame(tmp_path, filename)


def test_repeating_an_upstream_exclusion_is_a_no_op(tmp_path):
    full = _frame(tmp_path, _chain(tmp_path))
    df = _frame(
        tmp_path,
        _chain(tmp_path, b_inherit={"ignore_columns": ["wide"]}, c_inherit={"ignore_columns": ["wide"]}),
    )
    _assert_restricted(full, df, ["wide"])


def test_store_level_select_survives_two_hops(tmp_path):
    full = _frame(tmp_path, _chain(tmp_path))
    a_input = _yaml_spec("docs.yml", select_columns=["Name", "title", "score"])
    df = _frame(tmp_path, _chain(tmp_path, a_input=a_input))
    _assert_restricted(full, df, ["wide"])
    df = _frame(tmp_path, _chain(tmp_path, a_input=a_input, c_inherit={"select_columns": ["title"]}))
    _assert_restricted(full, df, ["wide", "score", "cluster", "label"])


def test_store_level_select_is_a_ceiling(tmp_path):
    a_input = _yaml_spec("docs.yml", select_columns=["Name", "title"])
    filename = _chain(tmp_path, a_input=a_input, c_inherit={"select_columns": ["title", "wide"]})
    with pytest.raises(ValueError, match='"wide" is in an inherited source but was projected out upstream'):
        _frame(tmp_path, filename)


# --- Exclude form -------------------------------------------------------------


def test_ignore_over_two_hops(tmp_path):
    full = _frame(tmp_path, _chain(tmp_path))
    df = _frame(tmp_path, _chain(tmp_path, c_inherit={"ignore_columns": ["wide", "cluster"]}))
    _assert_restricted(full, df, ["wide", "cluster"])


def test_ignore_of_a_key_raises_at_configuration(tmp_path):
    with pytest.raises(ValueError, match=r"names join key\(s\) \['Name'\]"):
        _load(tmp_path, _chain(tmp_path, c_inherit={"ignore_columns": ["Name"]}))


def test_ignore_of_a_name_no_source_has_raises(tmp_path):
    filename = _chain(tmp_path, c_inherit={"ignore_columns": ["wdie"]})
    with pytest.raises(ValueError, match=r"ignore_columns on .*02_C\.yml names \['wdie'\]"):
        _frame(tmp_path, filename)


# --- Validation -----------------------------------------------------------------


@pytest.mark.parametrize(
    "inherit, match",
    [
        ({"select_columns": ["title"], "ignore_columns": ["wide"]}, "mutually exclusive"),
        ({"select_columns": []}, "non-empty list"),
        ({"select_columns": "title"}, "non-empty list"),
        ({"ignore_columns": ["wide", ""]}, "non-empty list"),
        ({"select_columns": ["title", "title"]}, "repeats"),
        ({"select_columns": ["title"], "writable": True}, "writable"),
        ({"select_columns": ["title"], "ignore": ["input", "output", "series"]}, "no inherited input"),
    ],
)
def test_invalid_inherit_projection_raises(tmp_path, inherit, match):
    with pytest.raises(ValueError, match=match):
        _load(tmp_path, _chain(tmp_path, c_inherit=inherit))


def test_name_missing_from_every_source_raises(tmp_path):
    filename = _chain(tmp_path, c_inherit={"select_columns": ["title", "nope"]})
    with pytest.raises(ValueError, match=r'02_C\.yml: "nope" is not a column of any inherited source'):
        _frame(tmp_path, filename)


def test_declared_column_counts_as_present(tmp_path):
    _chain(tmp_path)
    _write(
        tmp_path / "00_A.yml",
        {"input": _yaml_spec("docs.yml"), "output": _yaml_spec("cluster.yml", columns=["pending"])},
    )
    df = _frame(tmp_path, _chain_child(tmp_path, {"select_columns": ["title", "pending"]}))
    assert "pending" in df.columns and "score" not in df.columns


def _chain_child(tmp_path, inherit):
    _write(
        tmp_path / "02_C2.yml",
        {
            "inherit": {"directory": ".", "filename": "01_B.yml", **inherit},
            "output": _yaml_spec("note.yml", columns=["note"]),
        },
    )
    return "02_C2.yml"


# --- Suffix collisions ----------------------------------------------------------


def _suffix_chain(tmp_path, inherit):
    _write(tmp_path / "docs.yml", DOCS)
    _write(tmp_path / "scores.yml", [{"Name": "a", "score": 10.0}, {"Name": "b", "score": 20.0}])
    _write(tmp_path / "00_A.yml", {"input": _yaml_spec("docs.yml"), "output": _yaml_spec("scores.yml")})
    _write(tmp_path / "01_B.yml", {"inherit": {"directory": ".", "filename": "00_A.yml", **inherit}})
    return "01_B.yml"


def test_suffixed_copies_are_kept(tmp_path):
    full = _frame(tmp_path, _suffix_chain(tmp_path, {}))
    assert {"score", "score_right"} <= set(full.columns)
    df = _frame(tmp_path, _suffix_chain(tmp_path, {"select_columns": ["score"]}))
    _assert_restricted(full, df, ["title", "wide"])


def test_suffix_only_name_raises(tmp_path):
    filename = _suffix_chain(tmp_path, {"select_columns": ["score_right"]})
    with pytest.raises(ValueError, match='"score_right" is an hstack suffix name.*request "score"'):
        _frame(tmp_path, filename)


# --- Joins ----------------------------------------------------------------------


@pytest.mark.parametrize("how", ["left", "outer", "inner"])
def test_hstack_how_gives_the_same_index(tmp_path, how):
    _write(tmp_path / "docs.yml", DOCS)
    _write(tmp_path / "extra.yml", [{"Name": "b", "extra": 1}, {"Name": "c", "extra": 2}])
    _write(
        tmp_path / "00_A.yml",
        {
            "input": {
                "type": "hstack",
                "index": "Name",
                "specifications": [
                    _yaml_spec("docs.yml"),
                    _yaml_spec("extra.yml", how=how),
                ],
            }
        },
    )
    for name, inherit in (("full", {}), ("sel", {"select_columns": ["title"]})):
        _write(tmp_path / f"01_{name}.yml", {"inherit": {"directory": ".", "filename": "00_A.yml", **inherit}})
    full = _frame(tmp_path, "01_full.yml")
    df = _frame(tmp_path, "01_sel.yml")
    assert list(df.index) == list(full.index)
    _assert_restricted(full, df, ["score", "wide", "extra"])


# --- along and series -------------------------------------------------------------


def _phrases_parent(tmp_path):
    _write(
        tmp_path / "units.yml",
        [
            {"unit_id": "u1", "doc": "docA", "year": 2024},
            {"unit_id": "u2", "doc": "docB", "year": 2025},
        ],
    )
    _write(
        tmp_path / "phrases.yml",
        [
            {"phrase_id": "p1", "unit_id": "u1", "phrase": "privacy", "kind": "concern"},
            {"phrase_id": "p2", "unit_id": "u1", "phrase": "triage", "kind": "benefit"},
            {"phrase_id": "p3", "unit_id": "u2", "phrase": "biosafety", "kind": "concern"},
        ],
    )
    _write(
        tmp_path / "00_P.yml",
        {
            "input": _yaml_spec("units.yml", index="unit_id"),
            "output": _yaml_spec("phrases.yml", index="phrase_id"),
        },
    )


def _along_child(tmp_path, name, along, inherit):
    _write(
        tmp_path / name,
        {"inherit": {"directory": ".", "filename": "00_P.yml", "along": along, **inherit}},
    )
    return name


def test_along_output(tmp_path):
    _phrases_parent(tmp_path)
    full = _frame(tmp_path, _along_child(tmp_path, "full.yml", "output", {}))
    df = _frame(tmp_path, _along_child(tmp_path, "sel.yml", "output", {"select_columns": ["phrase"]}))
    _assert_restricted(full, df, ["kind", "unit_id"])


def test_along_key_keeps_the_foreign_key(tmp_path):
    _phrases_parent(tmp_path)
    along = {"key": "unit_id"}
    full = _frame(tmp_path, _along_child(tmp_path, "full.yml", along, {}))
    df = _frame(tmp_path, _along_child(tmp_path, "sel.yml", along, {"select_columns": ["phrase", "doc"]}))
    _assert_restricted(full, df, ["kind", "year"])
    assert list(df.loc["p3", ["doc", "phrase"]]) == ["docB", "biosafety"]


def test_along_key_ignore(tmp_path):
    _phrases_parent(tmp_path)
    along = {"key": "unit_id"}
    full = _frame(tmp_path, _along_child(tmp_path, "full.yml", along, {}))
    df = _frame(tmp_path, _along_child(tmp_path, "ign.yml", along, {"ignore_columns": ["year"]}))
    _assert_restricted(full, df, ["year"])


def test_along_key_cannot_exclude_the_foreign_key(tmp_path):
    _phrases_parent(tmp_path)
    filename = _along_child(tmp_path, "ign.yml", {"key": "unit_id"}, {"ignore_columns": ["unit_id"]})
    with pytest.raises(ValueError, match="join key"):
        _load(tmp_path, filename)


def test_series_inheritance(tmp_path):
    _write(tmp_path / "docs.yml", DOCS)
    _write(
        tmp_path / "events.yml",
        [
            {"Name": "a", "event": "e1", "detail": "d1"},
            {"Name": "a", "event": "e2", "detail": "d2"},
            {"Name": "b", "event": "e3", "detail": "d3"},
        ],
    )
    _write(
        tmp_path / "00_S.yml",
        {"input": _yaml_spec("docs.yml"), "series": _yaml_spec("events.yml")},
    )
    for name, inherit in (("full", {}), ("sel", {"select_columns": ["title", "event"]})):
        _write(tmp_path / f"01_{name}.yml", {"inherit": {"directory": ".", "filename": "00_S.yml", **inherit}})
    full = _frame(tmp_path, "01_full.yml")
    df = _frame(tmp_path, "01_sel.yml")
    _assert_restricted(full, df, ["score", "wide", "detail"])


# --- Leaf compute and declared columns ---------------------------------------------------


def test_leaf_compute_keeps_row_args_and_declares_its_field(tmp_path):
    a_input = _yaml_spec(
        "docs.yml",
        compute={"function": "identity", "field": "derived", "row_args": {"value": "wide"}},
    )
    iface = _load(tmp_path, _chain(tmp_path, a_input=a_input, c_inherit={"select_columns": ["title", "derived"]}))
    spec = iface["input"]
    [docs] = [n for n in Interface._spec_nodes(spec) if n.get("filename") == "docs.yml"]
    assert docs["select_columns"] == ["title", "derived", "Name", "wide"]
    [check] = spec["projection_checks"]
    assert "derived" in check["declared"]


def test_declared_columns_keep_keys(tmp_path):
    a_output = _yaml_spec("cluster.yml", columns=["Name", "cluster", "pending"])
    _chain(tmp_path)
    _write(tmp_path / "00_A.yml", {"input": _yaml_spec("docs.yml"), "output": a_output})
    iface = _load(tmp_path, _chain_child(tmp_path, {"select_columns": ["title"]}))
    lists = [n["columns"] for n in Interface._spec_nodes(iface["input"]) if "columns" in n]
    assert ["Name"] in lists
    assert not any({"cluster", "pending"} & set(names) for names in lists)


# --- Child's own input ---------------------------------------------------------------


def test_checks_survive_a_child_with_its_own_input(tmp_path):
    _chain(tmp_path)
    _write(tmp_path / "mine.yml", [{"Name": "a", "mine": 1}, {"Name": "b", "mine": 2}])
    _write(
        tmp_path / "02_own.yml",
        {
            "inherit": {"directory": ".", "filename": "01_B.yml", "select_columns": ["title", "nope"]},
            "input": _yaml_spec("mine.yml"),
        },
    )
    iface = _load(tmp_path, "02_own.yml")
    assert iface["input"]["projection_checks"]
    with pytest.raises(ValueError, match='"nope" is not a column'):
        CustomDataFrame.from_flow(iface)


# --- Readers see the narrowed list ----------------------------------------------------


def test_parquet_ancestor_reads_only_requested_columns(tmp_path, mocker):
    pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq

    pd.DataFrame(DOCS).to_parquet(tmp_path / "docs.parquet", index=False)
    a_input = {"type": "parquet", "directory": ".", "filename": "docs.parquet", "index": "Name"}
    full = _frame(tmp_path, _chain(tmp_path, a_input=a_input))
    filename = _chain(tmp_path, a_input=a_input, c_inherit={"select_columns": ["title", "label"]})
    spy = mocker.spy(pq, "read_table")
    df = _frame(tmp_path, filename)
    assert spy.call_args_list[0].kwargs["columns"] == ["Name", "title"]
    _assert_restricted(full, df, ["score", "wide", "cluster"])


def test_csv_ancestor_reads_only_requested_columns(tmp_path, mocker):
    pd.DataFrame(DOCS).to_csv(tmp_path / "docs.csv", index=False)
    a_input = {"type": "csv", "directory": ".", "filename": "docs.csv", "index": "Name"}
    full = _frame(tmp_path, _chain(tmp_path, a_input=a_input))
    spy = mocker.spy(io.pd, "read_csv")
    df = _frame(tmp_path, _chain(tmp_path, a_input=a_input, c_inherit={"ignore_columns": ["wide"]}))
    usecols = spy.call_args_list[0].kwargs["usecols"]
    assert [n for n in ["Name", "title", "score", "wide"] if usecols(n)] == ["Name", "title", "score"]
    _assert_restricted(full, df, ["wide"])
