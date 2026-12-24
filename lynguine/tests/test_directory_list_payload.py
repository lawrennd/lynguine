"""CIP-0036: directory readers accept list-valued file payloads."""

from __future__ import annotations

import pytest
import yaml

from lynguine.access.io import read_directory, read_yaml_directory, read_files
from lynguine.access.io import explode_from_spec


def _write(path, data):
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


def _details(directory, **extra):
    return {"source": [{"directory": str(directory), "glob": "*.yaml", **extra}]}


def _read(details):
    return read_yaml_directory(details)


@pytest.fixture
def listdir(tmp_path):
    _write(tmp_path / "r1.yaml", [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}])
    _write(tmp_path / "r2.yaml", [{"id": "c", "title": "C"}])
    return tmp_path


def test_list_payload_wrapped_one_row_per_file(listdir):
    df = _read(_details(listdir, payload_field="records"))
    assert list(df["sourceFilename"]) == ["r1.yaml", "r2.yaml"]
    assert [len(r) for r in df["records"]] == [2, 1]
    assert df["records"].iloc[0][0]["id"] == "a"


def test_payload_field_on_details(listdir):
    details = _details(listdir)
    details["payload_field"] = "records"
    df = _read(details)
    assert "records" in df.columns


def test_mapping_payload_unchanged_in_mixed_glob(listdir):
    _write(listdir / "r3.yaml", {"id": "m", "title": "M"})
    df = _read(_details(listdir, payload_field="records"))
    row = df[df["sourceFilename"] == "r3.yaml"].iloc[0]
    assert row["id"] == "m"
    assert len(df) == 3


def test_list_without_option_raises_naming_file_and_key(listdir):
    with pytest.raises(ValueError, match=r"r1\.yaml.*payload_field"):
        _read(_details(listdir))


def test_scalar_payload_raises(tmp_path):
    (tmp_path / "s.yaml").write_text("42\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"s\.yaml"):
        _read(_details(tmp_path, payload_field="records"))


def test_fields_projection_after_wrap(listdir):
    df = _read(_details(listdir, payload_field="records", fields=["records"]))
    assert "records" in df.columns
    assert [len(r) for r in df["records"]] == [2, 1]


def test_explode_with_keyless_keys(listdir):
    df = _read(_details(listdir, payload_field="records"))
    out = explode_from_spec(
        df,
        {"field": "records", "position": "position", "inherit": ["sourceFilename"]},
        "id",
    )
    assert len(out) == 3
    assert list(out["id"]) == ["a", "b", "c"]
    assert list(out["position"]) == [1, 2, 1]
    assert list(out["sourceFilename"]) == ["r1.yaml", "r1.yaml", "r2.yaml"]
