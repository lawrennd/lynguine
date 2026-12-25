"""CIP-0033: static warning for columns a child uses that its inherit projection removes."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from lynguine.config.interface import Interface


def _write(path: Path, payload) -> None:
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, sort_keys=False)


def _spec(filename, **extra):
    return {"type": "yaml", "directory": ".", "filename": filename, "index": "Name", **extra}


def _load(tmp_path, child, *, a_output=None, b_output=None):
    """A (docs input, cluster output) -> B (label output) -> C (``child``)."""
    _write(tmp_path / "00_A.yml", {"input": _spec("docs.yml"), "output": a_output or _spec("cluster.yml")})
    _write(
        tmp_path / "01_B.yml",
        {"inherit": {"directory": ".", "filename": "00_A.yml"}, "output": b_output or _spec("label.yml")},
    )
    child = {**child, "inherit": {"directory": ".", "filename": "01_B.yml", **child["inherit"]}}
    _write(tmp_path / "02_C.yml", child)
    return Interface.from_file(user_file="02_C.yml", directory=str(tmp_path), allowed_roots=[str(tmp_path)])


def _warnings(caplog):
    return [r.getMessage() for r in caplog.records if "is removed by inherit." in r.getMessage()]


def _compute(field, **kinds):
    return {"function": "identity", "field": field, **kinds}


def test_row_args_column_removed_by_select_warns(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "compute": [_compute("summary", row_args={"text": "wide"})],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    [message] = _warnings(caplog)
    assert 'Column "wide" used by compute[0] (field \'summary\') row_args.text' in message
    assert "inherit.select_columns" in message and "02_C.yml" in message


def test_column_args_column_removed_by_select_warns(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "compute": [_compute("total", column_args={"values": "score"})],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    [message] = _warnings(caplog)
    assert '"score" used by compute[0] (field \'total\') column_args.values' in message


def test_kept_column_and_keys_do_not_warn(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "compute": [_compute("summary", row_args={"text": "title", "key": "Name"})],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    assert _warnings(caplog) == []


def test_compute_field_is_defined_by_the_child(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "compute": [
            _compute("summary", row_args={"text": "title"}),
            _compute("length", row_args={"text": "summary"}),
        ],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    assert _warnings(caplog) == []


def test_child_output_columns_are_defined_by_the_child(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "output": _spec("note.yml", columns=["note"]),
        "compute": [_compute("summary", row_args={"text": "note"})],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    assert _warnings(caplog) == []


def test_args_warn_only_for_columns_declared_upstream(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "compute": [_compute("summary", args={"column": "cluster", "format": "%Y"})],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child, a_output=_spec("cluster.yml", columns=["cluster"]))
    [message] = _warnings(caplog)
    assert '"cluster" used by compute[0] (field \'summary\') args.column' in message


def test_args_literals_do_not_warn(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "compute": [_compute("summary", args={"column": "cluster", "format": "%Y"})],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    assert _warnings(caplog) == []


def test_review_field_declared_upstream_warns(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "review": [{"field": "label", "type": "Text"}, {"field": "note", "type": "Text"}],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child, b_output=_spec("label.yml", columns=["label"]))
    [message] = _warnings(caplog)
    assert '"label" used by review' in message


def test_ancestor_renames_and_review_fields_count_as_inherited(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "compute": [_compute("summary", args={"a": "heading", "b": "verdict"})],
    }
    _write(
        tmp_path / "00_A.yml",
        {
            "input": _spec("docs.yml", rename_columns={"title_raw": "heading"}),
            "output": _spec("cluster.yml"),
            "review": [{"field": "verdict", "type": "Text"}],
        },
    )
    _write(
        tmp_path / "01_B.yml",
        {"inherit": {"directory": ".", "filename": "00_A.yml"}, "output": _spec("label.yml")},
    )
    _write(
        tmp_path / "02_C.yml",
        {**child, "inherit": {"directory": ".", "filename": "01_B.yml", **child["inherit"]}},
    )
    with caplog.at_level("WARNING"):
        Interface.from_file(user_file="02_C.yml", directory=str(tmp_path), allowed_roots=[str(tmp_path)])
    messages = _warnings(caplog)
    assert any('"heading"' in m for m in messages)
    assert any('"verdict"' in m for m in messages)


def test_nested_review_entries_are_checked(tmp_path, caplog):
    child = {
        "inherit": {"select_columns": ["title"]},
        "review": [{"type": "Section", "entries": [{"field": "label", "type": "Text"}]}],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child, b_output=_spec("label.yml", columns=["label"]))
    assert len(_warnings(caplog)) == 1


def test_ignore_form_warns_for_every_use_of_an_excluded_name(tmp_path, caplog):
    child = {
        "inherit": {"ignore_columns": ["wide"]},
        "compute": [_compute("summary", row_args={"text": "wide"}), _compute("other", args={"c": "wide"})],
        "review": [{"field": "wide", "type": "Text"}],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    messages = _warnings(caplog)
    assert len(messages) == 3
    assert all("inherit.ignore_columns" in m and "remove it from the list" in m for m in messages)


def test_child_with_own_input_does_not_guess_row_args(tmp_path, caplog):
    (tmp_path / "mine.yml").write_text("- Name: a\n  mine: 1\n", encoding="utf-8")
    child = {
        "inherit": {"select_columns": ["title"]},
        "input": _spec("mine.yml"),
        "compute": [_compute("summary", row_args={"text": "mine"})],
    }
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    assert _warnings(caplog) == []


def test_no_projection_no_check(tmp_path, caplog, mocker):
    spy = mocker.spy(Interface, "_upstream_declared_names")
    child = {"inherit": {}, "compute": [_compute("summary", row_args={"text": "wide"})]}
    with caplog.at_level("WARNING"):
        _load(tmp_path, child)
    assert _warnings(caplog) == []
    assert spy.call_count == 0


@pytest.mark.parametrize("form", ["select_columns", "ignore_columns"])
def test_check_never_raises(tmp_path, form):
    names = ["title"] if form == "select_columns" else ["wide"]
    child = {
        "inherit": {form: names},
        "compute": [{"function": "identity", "row_args": "not-a-mapping"}, "not-an-entry"],
        "review": [{"field": "wide"}],
    }
    _load(tmp_path, child)
