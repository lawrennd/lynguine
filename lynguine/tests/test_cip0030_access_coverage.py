"""Cover CIP-0030 access helpers that moved out of access/io.py."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

import lynguine.access.io as io
from lynguine.security.access_control import AccessDeniedError, RateLimitError
from lynguine.security.credentials import CredentialNotFoundError, CredentialValidationError


def test_gsheet_sheet_defaults_and_secure_credential_paths(monkeypatch):
    assert io.extract_sheet({"sheet": "Tab"}) == "Tab"
    assert io.extract_sheet({}, gsheet=True) == 0
    assert io.extract_sheet({}, gsheet=False) is None

    class Controller:
        def __init__(self, error=None):
            self.error = error

        def authorize_access(self, **kwargs):
            if self.error is not None:
                raise self.error

    class Manager:
        def __init__(self, payload=None, error=None):
            self.payload = payload
            self.error = error

        def get_credential(self, *args, **kwargs):
            if self.error is not None:
                raise self.error
            return self.payload

    monkeypatch.setattr(io, "SECURE_CREDENTIALS_AVAILABLE", True)
    monkeypatch.setattr(io, "get_access_controller", lambda: Controller())
    monkeypatch.setattr(
        io,
        "get_credential_manager",
        lambda: Manager({"value": {"token": "$HOME", "plain": 3}}),
    )
    config = io._get_google_sheets_config({"credential": "google_sheets_oauth"})
    assert config["plain"] == 3
    assert "token" in config

    monkeypatch.setattr(
        io,
        "get_access_controller",
        lambda: Controller(AccessDeniedError("no")),
    )
    with pytest.raises(ValueError, match="No Google Sheets credentials"):
        io._get_google_sheets_config({"credential": "google_sheets_oauth"})

    monkeypatch.setattr(
        io,
        "get_access_controller",
        lambda: Controller(RateLimitError("slow")),
    )
    with pytest.raises(ValueError, match="No Google Sheets credentials"):
        io._get_google_sheets_config({"credential": "google_sheets_oauth"})

    monkeypatch.setattr(io, "get_access_controller", lambda: Controller())
    monkeypatch.setattr(
        io,
        "get_credential_manager",
        lambda: Manager(error=CredentialNotFoundError("missing")),
    )
    io.ctxt["google_oauth"] = {"key": "legacy", "count": 1}
    try:
        assert io._get_google_sheets_config(
            {"credential": "google_sheets_oauth"}
        )["count"] == 1
        monkeypatch.setattr(
            io,
            "get_credential_manager",
            lambda: Manager(error=CredentialValidationError("bad")),
        )
        assert io._get_google_sheets_config(
            {"credential": "google_sheets_oauth"},
        )["key"] == "legacy"
        monkeypatch.setattr(
            io,
            "get_credential_manager",
            lambda: Manager({"value": "not-a-dict"}),
        )
        io.ctxt["google_oauth"] = "${credential:named_oauth}"
        monkeypatch.setattr(
            io,
            "get_credential_manager",
            lambda: Manager({"value": {"token": "named"}}),
        )
        assert io._get_google_sheets_config({})["token"] == "named"
        io.ctxt._data.pop("google_oauth", None)
        monkeypatch.setattr(
            io,
            "get_credential_manager",
            lambda: Manager({"value": {"token": "default-key"}}),
        )
        assert io._get_google_sheets_config({})["token"] == "default-key"
        io.ctxt["google_oauth"] = {"key": "legacy", "count": 1}
        monkeypatch.setattr(
            io,
            "get_credential_manager",
            lambda: Manager(error=io.CredentialNotFoundError("missing")),
        )
        assert io._get_google_sheets_config(
            {"credential": "google_sheets_oauth"}
        )["key"] == "legacy"
        monkeypatch.setattr(
            io,
            "get_credential_manager",
            lambda: Manager(error=io.CredentialValidationError("bad")),
        )
        assert io._get_google_sheets_config(
            {"credential": "google_sheets_oauth"}
        )["key"] == "legacy"
    finally:
        io.ctxt._data.pop("google_oauth", None)

    monkeypatch.setattr(io, "get_access_controller", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    io.ctxt["gspread_pandas"] = {"key": "$HOME", "n": 2}
    try:
        monkeypatch.setattr(io, "SECURE_CREDENTIALS_AVAILABLE", True)
        result = io._get_google_sheets_config({})
        assert result["n"] == 2
    finally:
        io.ctxt._data.pop("gspread_pandas", None)

    monkeypatch.setattr(io, "SECURE_CREDENTIALS_AVAILABLE", False)
    io.ctxt._data.pop("google_oauth", None)
    io.ctxt._data.pop("gspread_pandas", None)
    with pytest.raises(ValueError, match="No Google Sheets credentials"):
        io._get_google_sheets_config({})


def test_stack_helpers_cover_error_and_collision_paths():
    child = {"type": "local"}
    assert io._propagate_path_context("parent", child) is child
    merged = io._propagate_path_context(
        {"unbounded_paths": True, "base_directory": "/tmp"},
        {"type": "local"},
    )
    assert merged["unbounded_paths"] is True

    with pytest.raises(ValueError, match="specifications"):
        io.read_hstack({"type": "hstack"})
    with pytest.raises(ValueError, match="specifications"):
        io.read_vstack({"type": "vstack"})
    with pytest.raises(ValueError, match="specifications"):
        io.read_stack({"type": "stack"})
    with pytest.raises(ValueError, match='Expected details type to be "stack"'):
        io.read_stack({"type": "hstack", "specifications": []})
    with pytest.raises(ValueError, match="single row"):
        io.read_stack(
            {
                "type": "stack",
                "specifications": [
                    {"type": "local", "data": [{"a": 1}, {"a": 2}]},
                ],
            }
        )
    with pytest.raises(ValueError, match="No data sources provided for stack"):
        io.read_stack({"type": "stack", "specifications": []})
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(io, "read_data", lambda details: (pd.Series({"a": 1}), True))
    try:
        with pytest.raises(ValueError, match="must result in a DataFrame"):
            io.read_stack(
                {
                    "type": "stack",
                    "specifications": [{"type": "local", "data": [{"a": 1}]}],
                }
            )
    finally:
        monkeypatch.undo()
    with pytest.raises(ValueError, match='Field "index" missing'):
        io.read_series({"type": "series", "specifications": {"type": "local", "data": []}})

    left = pd.DataFrame({"id": ["a"], "v": [1]}).set_index("id")
    right = pd.DataFrame({"id": ["a"], "v": [2]})
    joined = io.read_hstack(
        {
            "type": "hstack",
            "specifications": [
                {"type": "local", "index": "id", "data": [{"id": "a", "v": 1}]},
                {
                    "type": "local",
                    "index": "id",
                    "on": "id",
                    "data": [{"id": "a", "w": 2}],
                },
            ],
        }
    )
    assert "w" in joined.columns

    indexed_left = io.read_hstack(
        {
            "type": "hstack",
            "specifications": [
                {"type": "local", "index": "id", "data": [{"id": "a", "v": 1}]},
                {
                    "type": "local",
                    "index": "id",
                    "on": "id",
                    "data": [{"id": "a", "w": 2}],
                },
            ],
        }
    )
    assert "w" in indexed_left.columns

    left_named = pd.DataFrame({"v": [1]})
    left_named.index = pd.Index(["a"], name="id")
    right_named = pd.DataFrame({"id": ["a"], "w": [2]})
    right_named.index = pd.Index(["x"], name="id")
    left_named_column = pd.DataFrame({"id": ["a"], "v": [1]})
    left_named_column.index = pd.Index(["a"], name="id")

    def fake_read(details):
        if details.get("filename") == "left":
            return left_named.copy(), True
        return right_named.copy(), True

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(io, "read_data", fake_read)
    try:
        collided = io.read_hstack(
            {
                "type": "hstack",
                "specifications": [
                    {"type": "local", "filename": "left", "on": "id"},
                    {"type": "local", "filename": "right", "on": "id"},
                ],
            }
        )
        assert "w" in collided.columns or "w_right" in collided.columns
    finally:
        monkeypatch.undo()

    def fake_read_named_column(details):
        if details.get("filename") == "left":
            return left_named_column.copy(), True
        return right_named.copy(), True

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(io, "read_data", fake_read_named_column)
    try:
        named_column = io.read_hstack(
            {
                "type": "hstack",
                "specifications": [
                    {"type": "local", "filename": "left", "on": "id"},
                    {"type": "local", "filename": "right", "on": "id"},
                ],
            }
        )
        assert "w" in named_column.columns or "w_right" in named_column.columns
    finally:
        monkeypatch.undo()

    right_index_only = pd.DataFrame({"w": [2]})
    right_index_only.index = pd.Index(["a"], name="id")

    def fake_read_right(details):
        if details.get("filename") == "left":
            frame = pd.DataFrame({"id": ["a"], "v": [1]})
            return frame, True
        return right_index_only.copy(), True

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(io, "read_data", fake_read_right)
    try:
        reset_right = io.read_hstack(
            {
                "type": "hstack",
                "specifications": [
                    {"type": "local", "filename": "left", "on": "id"},
                    {"type": "local", "filename": "right", "on": "id"},
                ],
            }
        )
        assert "w" in reset_right.columns or "w_right" in reset_right.columns
    finally:
        monkeypatch.undo()

    named = pd.DataFrame({"id": ["a"], "v": [1]})
    named.index.name = "id"
    stacked = io.read_hstack(
        {
            "type": "hstack",
            "specifications": [
                {"type": "local", "data": [{"id": "a", "v": 1}]},
                {"type": "local", "on": "id", "data": [{"id": "a", "w": 2}]},
            ],
        }
    )
    assert len(stacked) == 1

    assert io._casefold_join_value(3) == 3

    class Boom:
        def __hash__(self):
            return 7

    monkeypatch_isna = pd.isna

    def selective_isna(value):
        if isinstance(value, Boom):
            raise ValueError("cannot check")
        return monkeypatch_isna(value)

    io.pd.isna = selective_isna
    try:
        io._raise_if_casefold_collision([None, Boom(), 1, "A"], side="left", field="k")
        display = io._casefold_display_map([None, Boom(), "A", "a"])
        assert display["a"] == "A"
    finally:
        io.pd.isna = monkeypatch_isna
    with pytest.raises(ValueError, match="single string"):
        io._merge_on_casefolded_column(
            pd.DataFrame({"k": ["a"]}),
            pd.DataFrame({"k": ["a"]}),
            on=["k"],
            how="left",
            lsuffix="",
            rsuffix="_r",
        )

    left = pd.DataFrame({"v": [1], "v_x": [9]})
    right = pd.DataFrame({"v": [2]})
    dropped = io._drop_join_suffix_collisions(left, right, " _x".replace(" ", ""), "_r")
    # lsuffix collision: left already has v_x from a previous join with lsuffix=_x
    left = pd.DataFrame({"v": [1], "v_x": [9]})
    right = pd.DataFrame({"v": [2]})
    dropped = io._drop_join_suffix_collisions(left, right, "_x", "_r")
    assert "v" not in dropped.columns

    empty = pd.DataFrame()
    assert io._drop_merge_suffix_collisions(left, empty, "k", "", "_r").empty
    left = pd.DataFrame({"k": [1], "v": [1], "v_x": [9]})
    right = pd.DataFrame({"k": [1], "v": [2]})
    dropped = io._drop_merge_suffix_collisions(left, right, "k", "_x", "_r")
    assert "v" not in dropped.columns


def test_wide_helpers_cover_parse_flatten_and_unflatten_edges():
    with pytest.raises(ValueError, match="no keys provided"):
        io.parse_wide_column_name("a_title", keys=[])
    assert io.parse_wide_column_name("grant/a_title", keys=["grant/a"]) == (
        "grant/a",
        "title",
    )
    assert io.parse_wide_column_name(
        "title_grant/a", keys=["grant/a"], order="field_then_index"
    ) == ("title", "grant/a")
    with pytest.raises(ValueError, match="Cannot parse wide name"):
        io.parse_wide_column_name("unrelated", keys=["grant"])

    with pytest.raises(ValueError, match="pandas DataFrame"):
        io.wide_flatten_dataframe([1, 2])
    collide = pd.DataFrame({"flattenKeys": [1], "title": ["A"]}, index=["a"])
    with pytest.raises(ValueError, match="collides with a value column"):
        io.wide_flatten_dataframe(collide)
    empty = pd.DataFrame(columns=["title"])
    wide_empty = io.wide_flatten_dataframe(empty, keys_field=None)
    assert list(wide_empty.index) == [0]
    real_stack = pd.DataFrame.stack

    def stack_without_future(self, *args, **kwargs):
        if "future_stack" in kwargs:
            raise TypeError("future_stack unsupported")
        return real_stack(self, *args, **kwargs)

    pd.DataFrame.stack = stack_without_future
    try:
        flattened = io.wide_flatten_dataframe(
            pd.DataFrame({"title": ["A"]}, index=["a"]),
            keys_field=None,
        )
        assert "a_title" in flattened.columns
    finally:
        pd.DataFrame.stack = real_stack
    named = pd.DataFrame({"a_title": [1]}, index=["row"])
    with pytest.raises(ValueError, match="collides with a widened column name"):
        io.wide_flatten_dataframe(
            pd.DataFrame({"title": ["A"]}, index=["a"]),
            keys_field="a_title",
        )

    with pytest.raises(ValueError, match="pandas DataFrame"):
        io.wide_unflatten_dataframe({"a": 1})
    assert io.wide_unflatten_dataframe(pd.DataFrame()).empty
    with pytest.raises(ValueError, match="single wide row"):
        io.wide_unflatten_dataframe(pd.DataFrame({"a_title": [1, 2]}))
    keys_only = pd.DataFrame({"flattenKeys": [["a", "b"]]})
    recovered = io.wide_unflatten_dataframe(keys_only)
    assert list(recovered.index) == ["a", "b"]
    assert io.wide_unflatten_dataframe(pd.DataFrame(index=[0]), keys_field=None).empty
    wide = pd.DataFrame({"a_title": ["A"], "b_title": ["B"]})
    recovered = io.wide_unflatten_dataframe(wide, keys_field=None, fields=["title"])
    assert list(recovered.index) == ["a", "b"]
    wide_fti = pd.DataFrame({"title_a": ["A"], "title_b": ["B"]})
    recovered = io.wide_unflatten_dataframe(
        wide_fti, keys_field=None, fields=["title"], order="field_then_index"
    )
    assert list(recovered.index) == ["a", "b"]
    with pytest.raises(ValueError, match="needs keys_field"):
        io.wide_unflatten_dataframe(wide, keys_field=None)
    with pytest.raises(ValueError, match="cannot recover key"):
        io.wide_unflatten_dataframe(
            pd.DataFrame({"nope": [1]}), keys_field=None, fields=["title"]
        )
    recovered = io.wide_unflatten_dataframe(
        pd.DataFrame({"flattenKeys": [["a"]], "a_title": ["A"]})
    )
    assert recovered.at["a", "title"] == "A"

    tall = pd.DataFrame({"title": ["A"]}, index=["a"])
    assert io.wide_view_get(tall, "a_title") == "A"
    io.wide_view_set(tall, "a_title", "Z")
    assert tall.at["a", "title"] == "Z"
    assert io._nested_tall_index_column("nope") is None
    assert io._nested_tall_index_column({"index": {"name": "id"}}) == "id"
    assert io._nested_tall_index_column({"index": 3}) is None

    exploded = io.explode_list_field(
        pd.DataFrame({"items": [[{"name": "x"}]]}),
        "items",
        drop_incomplete=True,
        incomplete_field="embedding",
    )
    assert exploded.empty
    kept = io.explode_list_field(
        pd.DataFrame({"items": [[{"embedding": "v"}, {"embedding": None}]]}),
        "items",
        drop_incomplete=True,
        incomplete_field="embedding",
    )
    assert len(kept) == 1


def test_tabular_helpers_cover_defaults_and_error_paths(tmp_path, monkeypatch):
    pytest.importorskip("pyarrow")
    import pyarrow as pa
    import pyarrow.parquet as pq

    assert io._offsets_array(np.array([2**31], dtype=np.int64), np.array([False]), pa) is None
    nested = [[[1.0]], [[2.0]]]
    monkeypatch.setattr(io, "_offsets_array", lambda *args, **kwargs: None)
    assert io._numeric_list_column_to_arrow(nested, 2, pa) is None
    monkeypatch.undo()
    monkeypatch.setattr(io, "_offsets_array", lambda *args, **kwargs: None)
    assert io._numeric_list_column_to_arrow([[1.0], [2.0]], 1, pa) is None

    series = pd.Series([{"a": 1}, ["x"]], name="payload")
    encoded = io._declared_column_to_arrow(series, pa.string(), pa)
    assert json.loads(encoded[0].as_py()) == {"a": 1}
    with pytest.raises(ValueError, match="Cannot write column"):
        io._declared_column_to_arrow(pd.Series(["x"], name="n"), pa.int64(), pa)

    assert str(io.bool_type())
    assert str(io.int_type())
    assert io.extract_dtypes({"dtypes": [{"field": "ok", "type": "bool_type"}, {"field": "n", "type": "int_type"}]})

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{", encoding="utf-8")
    assert io.read_json_file(str(bad_json)) == {}
    monkeypatch.setattr(io.json, "dump", lambda *args, **kwargs: (_ for _ in ()).throw(json.JSONDecodeError("x", "y", 0)))
    io.write_json_file({"a": 1}, str(tmp_path / "out.json"))

    parquet = tmp_path / "t.parquet"
    pd.DataFrame({"a": [1], "b": [2]}).to_parquet(parquet)
    assert io._parquet_projection(pq, str(parquet), {"select_columns": [1]}) is None

    excel = tmp_path / "book.xlsx"
    pd.DataFrame({"a": [1]}).to_excel(excel, index=False)
    frame = io.read_excel(
        {
            "filename": str(excel),
            "base_directory": str(tmp_path),
            "unbounded_paths": True,
        }
    )
    assert list(frame["a"]) == [1]
    out_xlsx = tmp_path / "out.xlsx"
    io.write_excel(
        pd.DataFrame({"a": [1]}),
        {
            "filename": str(out_xlsx),
            "sheet": "Sheet1",
            "base_directory": str(tmp_path),
            "unbounded_paths": True,
        },
    )
    with pytest.raises(KeyError):
        io.write_excel(
            pd.DataFrame({"a": [1]}),
            {
                "filename": str(tmp_path / "nosheet.xlsx"),
                "base_directory": str(tmp_path),
                "unbounded_paths": True,
            },
        )

    monkeypatch.setattr(io, "extract_full_filename", lambda details: str(excel))
    io.read_excel({})

    class Generate:
        flag = 1

    monkeypatch.setattr("lynguine.util.fake.Generate", Generate)
    with pytest.raises(ValueError, match="not a callable"):
        io.read_fake({"cols": {"flag": "flag"}, "nrows": 1})
    with pytest.raises(ValueError, match="list and not a dictionary"):
        io.read_fake({"cols": ["flag"], "nrows": 1})

    with pytest.raises(ValueError, match="Could not create data frame"):
        io.read_local({"data": object()})

    with pytest.raises(ValueError, match="repeated files"):
        io.read_files(["a.yml", "a.yml"])
    missing = tmp_path / "missing.yml"
    frame = io.read_files([str(missing)], filereader=lambda path: {"ok": 1})
    assert frame.iloc[0]["ok"] == 1
    clash = tmp_path / "clash.yml"
    clash.write_text("sourceRoot: x\n", encoding="utf-8")
    with pytest.raises(ValueError, match="root field"):
        io.read_files([str(clash)], filereader=lambda path: {"sourceRoot": "x"})
    with pytest.raises(ValueError, match="directory field"):
        io.read_files([str(clash)], filereader=lambda path: {"sourceDirectory": "x"})

    with pytest.raises(ValueError, match="repeated files"):
        io.read_parquet_files([str(parquet), str(parquet)])
    assert io.read_parquet_files([]).empty


def test_yaml_markdown_and_directory_helpers(tmp_path, monkeypatch):
    dumped = yaml.dump({"{": ":"}, Dumper=io.LynguineSafeDumper, default_flow_style=True)
    assert dumped
    assert io._dig_mapping_path({"a": 1}, "missing") is None
    with pytest.raises(ValueError, match="must be a list"):
        io._project_yaml_document_fields({}, "title")
    projected = io._project_yaml_document_fields(
        {"ghub": {"repository": "lynguine"}, "title": "Doc"},
        ["ghub.repository", {"field": "plain"}, {"field": "named", "path": "title"}],
    )
    assert projected["ghub.repository"] == "lynguine"
    with pytest.raises(ValueError, match='include a "field" name'):
        io._project_yaml_document_fields({}, [{"path": "title"}])
    with pytest.raises(ValueError, match="Unsupported yaml"):
        io._project_yaml_document_fields({}, [3])

    md = tmp_path / "note.md"
    io.write_markdown(
        pd.DataFrame({"title": ["Hello"], "content": ["Body"]}),
        {
            "filename": str(md),
            "base_directory": str(tmp_path),
            "unbounded_paths": True,
        },
    )
    assert md.exists()

    monkeypatch.setattr(
        io.yaml,
        "dump",
        lambda *args, **kwargs: (_ for _ in ()).throw(yaml.YAMLError("bad")),
    )
    io.write_yaml_file({"a": 1}, str(tmp_path / "out.yml"))
    monkeypatch.undo()

    assert io.read_yaml_meta_file(str(tmp_path / "no-meta")) == {}
    bad_md = tmp_path / "bad.md"
    bad_md.write_text("---\n: :\n---\n", encoding="utf-8")
    io.read_markdown_file(str(bad_md))
    io.write_markdown_file({"title": "T"}, str(tmp_path / "nobody.md"), include_content=False)
    io.write_markdown_file({"title": "T", "content": None}, str(tmp_path / "none.md"))
    io.write_letter_file({"title": "T"}, str(tmp_path / "letter.md"), "content", include_content=False)

    assert io._matches_exclude("", ["**"]) is False
    assert io._matches_exclude("a/b", [None, "", "a/**"]) is True
    assert io._matches_exclude("keep.txt", ["skip/**"]) is False
    assert io._matches_exclude("anything", ["/**"]) is True

    details = {
        "source": {"glob": "*.yml"},
        "base_directory": str(tmp_path),
        "unbounded_paths": True,
    }
    io.read_directory(details)
    io.read_directory(
        {
            "source": [{"directory": str(tmp_path), "glob": "*.yml", "regexp": "nope"}],
            "unbounded_paths": True,
        }
    )
    io.read_directory(
        {
            "source": [{"directory": str(tmp_path), "glob": "*.never", "exclude": None}],
            "unbounded_paths": True,
            "store_fields": {
                "directory": "sourceDirectory",
                "filename": "sourceFilename",
                "root": "sourceRoot",
            },
        }
    )
    empty = io.read_directory({"unbounded_paths": True})
    assert empty is not None

    out_dir = tmp_path / "written"
    frame = pd.DataFrame(
        {
            "sourceRoot": [str(tmp_path), str(tmp_path)],
            "sourceDirectory": ["written", "written"],
            "sourceFilename": ["dup.yml", "dup.yml"],
            "title": ["a", "b"],
        }
    )
    with pytest.raises(ValueError, match="already been used"):
        io.write_directory(
            frame,
            {
                "store_fields": {
                    "root": "sourceRoot",
                    "directory": "sourceDirectory",
                    "filename": "sourceFilename",
                },
                "base_directory": str(tmp_path),
                "unbounded_paths": True,
            },
        )
    io.write_directory(
        pd.DataFrame(
            {
                "sourceRoot": ["."],
                "sourceDirectory": ["written"],
                "sourceFilename": ["one.yml"],
                "title": ["a"],
            }
        ),
        {
            "store_fields": {
                "root": "sourceRoot",
                "directory": "sourceDirectory",
                "filename": "sourceFilename",
            },
            "base_directory": str(tmp_path),
            "unbounded_paths": True,
        },
        filewriter_args=None,
    )
    assert (out_dir / "one.yml").exists()

    assert io.default_file_reader("txt").__name__ == "read_txt_file"
    txt = tmp_path / "plain.txt"
    txt.write_text("hello", encoding="utf-8")
    assert io.read_txt_file(str(txt)) == {"content": "hello"}

    reader = io.gdrf_("*.yml", io.read_yaml_file, name="read_yaml_directory_cov")
    reader({"glob": "*.yml", "unbounded_paths": True})
    updated = io.update_store_fields({"store_fields": {"directory": "dir"}})
    assert updated["store_fields"]["filename"] == "sourceFilename"
    assert updated["store_fields"]["root"] == "sourceRoot"


def test_write_docx_reference_doc(tmp_path, monkeypatch):
    captured = {}

    def fake_convert(src, fmt, outputfile=None, extra_args=None):
        captured["extra_args"] = extra_args
        Path(outputfile).write_text("docx", encoding="utf-8")

    monkeypatch.setattr(io.pypandoc, "convert_file", fake_convert)
    target = tmp_path / "out.docx"
    io.write_docx_file(
        {"title": "T", "reference-doc": "ref.docx"},
        str(target),
        "body",
    )
    assert captured["extra_args"] == ["--reference-doc=ref.docx"]
