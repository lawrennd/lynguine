"""A write that does not finish leaves the previous store as it was.

Backlog: 2026-12-27_interrupted-write-truncates-store.
"""
import gzip
import os
import stat

import pandas as pd
import pytest
import yaml

from lynguine.access import io

OLD = pd.DataFrame({"name": ["old"], "value": [1]})
NEW = pd.DataFrame({"name": ["new", "newer"], "value": [2, 3]})


def _details(path):
    return {
        "filename": path.name,
        "directory": str(path.parent),
        "base_directory": str(path.parent),
        "sheet": "Sheet1",
        "header": 0,
    }


def _write_bibtex(df, details):
    entries = [
        {"ENTRYTYPE": "misc", "ID": row["name"], "title": str(row["value"])}
        for row in df.to_dict("records")
    ]
    io.write_bibtex_file(entries, io.extract_full_filename(details))


def _write_letter(df, details):
    row = df.to_dict("records")[0]
    io.write_letter_file(row, io.extract_full_filename(details), "Dear reader")


def _write_markdown(df, details):
    row = df.to_dict("records")[0]
    io.write_markdown_file(row, io.extract_full_filename(details), content="Body")


def _stop_dump(module, name):
    """Make ``module.name(data, stream)`` write a little, then stop."""

    def patch(monkeypatch, error):
        def dump(data, stream, *args, **kwargs):
            stream.write("partial")
            raise error

        monkeypatch.setattr(module, name, dump)

    return patch


def _stop_csv(monkeypatch, error):
    original = pd.DataFrame.to_csv

    def to_csv(self, target=None, *args, **kwargs):
        if target is None:
            return original(self, target, *args, **kwargs)
        target.write("partial")
        raise error

    monkeypatch.setattr(pd.DataFrame, "to_csv", to_csv)


def _stop_excel(monkeypatch, error):
    def to_excel(self, writer, *args, **kwargs):
        raise error

    monkeypatch.setattr(pd.DataFrame, "to_excel", to_excel)


def _stop_parquet(monkeypatch, error):
    pq = pytest.importorskip("pyarrow.parquet")

    def write_table(table, where, **kwargs):
        with open(where, "wb") as stream:
            stream.write(b"partial")
        raise error

    monkeypatch.setattr(pq, "write_table", write_table)


def _stop_raw_write(monkeypatch, error):
    """The markdown writers build their text first, then write it in one call."""

    class Stopping:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.stream.close()

        def write(self, data):
            self.stream.write(data[:5])
            raise error

    monkeypatch.setattr(
        "lynguine.access._yaml_markdown.open",
        lambda name, mode="r", **kwargs: Stopping(open(name, mode, **kwargs)),
        raising=False,
    )


FORMATS = {
    "yaml": ("store.yml", io.write_yaml, _stop_dump(io.yaml, "dump")),
    "yaml gzip": ("store.yml.gz", io.write_yaml, _stop_dump(io.yaml, "dump")),
    "json": ("store.json", io.write_json, _stop_dump(io.json, "dump")),
    "json gzip": ("store.json.gz", io.write_json, _stop_dump(io.json, "dump")),
    "csv": ("store.csv", io.write_csv, _stop_csv),
    "excel": ("store.xlsx", io.write_excel, _stop_excel),
    "parquet": ("store.parquet", io.write_parquet, _stop_parquet),
    "markdown": ("store.md", _write_markdown, _stop_raw_write),
    "letter": ("letter.md", _write_letter, _stop_raw_write),
    "bibtex": ("store.bib", _write_bibtex, _stop_dump(io.bp, "dump")),
}


@pytest.fixture(params=FORMATS, ids=lambda name: name.replace(" ", "-"))
def store(request, tmp_path):
    """Return the path, the writer and the patch that stops it part way."""
    filename, write, stop = FORMATS[request.param]
    if request.param == "parquet":
        pytest.importorskip("pyarrow")
    return tmp_path / filename, write, stop


@pytest.mark.parametrize("error", [KeyboardInterrupt(), RuntimeError("stop")], ids=repr)
def test_existing_store_survives(store, monkeypatch, error):
    path, write, stop = store
    write(OLD, _details(path))
    before = path.read_bytes()

    with monkeypatch.context() as patch:
        stop(patch, error)
        with pytest.raises(type(error)):
            write(NEW, _details(path))

    assert path.read_bytes() == before
    assert os.listdir(path.parent) == [path.name]


@pytest.mark.parametrize("error", [KeyboardInterrupt(), RuntimeError("stop")], ids=repr)
def test_first_write_leaves_nothing(store, monkeypatch, error):
    path, write, stop = store
    stop(monkeypatch, error)
    with pytest.raises(type(error)):
        write(NEW, _details(path))
    assert os.listdir(path.parent) == []


def test_completed_write_replaces_and_leaves_only_the_store(store):
    path, write, _ = store
    write(OLD, _details(path))
    before = path.read_bytes()
    write(NEW, _details(path))
    assert path.read_bytes() != before
    assert os.listdir(path.parent) == [path.name]


def test_permissions_are_kept(store):
    path, write, _ = store
    write(OLD, _details(path))
    path.chmod(0o640)
    write(NEW, _details(path))
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_new_store_has_the_usual_permissions(store):
    path, write, _ = store
    ordinary = path.parent / "ordinary"
    ordinary.touch()
    write(NEW, _details(path))
    assert path.stat().st_mode == ordinary.stat().st_mode


def test_symlink_stays_a_symlink(store):
    path, write, _ = store
    real = path.parent / "elsewhere" / path.name
    real.parent.mkdir()
    write(OLD, _details(real))
    before = real.read_bytes()
    path.symlink_to(real)

    write(NEW, _details(path))

    assert path.is_symlink()
    assert real.read_bytes() != before
    assert os.listdir(real.parent) == [path.name]


def test_json_type_error_keeps_the_store(tmp_path):
    """No patching: json cannot write this value."""
    path = tmp_path / "store.json"
    io.write_json(OLD, _details(path))
    with pytest.raises(TypeError):
        io.write_json_file([{"when": object()}], str(path))
    assert io.read_json_file(str(path)) == OLD.to_dict("records")


def test_logged_yaml_error_keeps_the_store(tmp_path, monkeypatch):
    """``write_yaml_file`` logs a YAML error instead of raising it."""
    path = tmp_path / "store.yml"
    io.write_yaml(OLD, _details(path))
    with monkeypatch.context() as patch:
        _stop_dump(io.yaml, "dump")(patch, yaml.YAMLError("bad value"))
        io.write_yaml_file([{"a": 1}], str(path))
    assert io.read_yaml_file(str(path)) == OLD.to_dict("records")
    assert os.listdir(tmp_path) == ["store.yml"]


def test_read_only_store_is_still_refused(tmp_path):
    path = tmp_path / "store.yml"
    path.write_text("a: 1\n")
    path.chmod(0o444)
    if os.access(path, os.W_OK):
        pytest.skip("this user can write to read-only files")
    with pytest.raises(PermissionError, match=r"store\.yml"):
        io.write_yaml_file({"a": 2}, str(path))
    assert path.read_text() == "a: 1\n"


def test_writable_store_in_a_read_only_directory_is_still_saved(tmp_path):
    folder = tmp_path / "locked"
    folder.mkdir()
    path = folder / "store.yml"
    path.write_text("a: 1\n")
    folder.chmod(0o555)
    try:
        if os.access(folder, os.W_OK):
            pytest.skip("this user can write to read-only directories")
        io.write_yaml_file({"a": 2}, str(path))
        assert io.read_yaml_file(str(path)) == {"a": 2}
    finally:
        folder.chmod(0o755)


def test_missing_directory_error_names_the_store(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"store\.yml"):
        io.write_yaml_file({"a": 1}, str(tmp_path / "missing" / "store.yml"))


def test_device_is_written_to_and_not_replaced():
    io.write_yaml_file({"a": 1}, os.devnull)
    assert stat.S_ISCHR(os.stat(os.devnull).st_mode)


def test_gzip_header_names_the_store(tmp_path):
    path = tmp_path / "store.yml.gz"
    io.write_yaml_file({"a": 1}, str(path))
    assert path.read_bytes()[10:].startswith(b"store.yml\x00")
    assert gzip.decompress(path.read_bytes()) == b"a: 1\n"


def test_relative_filename(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    io.write_yaml_file({"a": 1}, "store.yml")
    io.write_yaml_file({"a": 2}, "store.yml")
    assert io.read_yaml_file("store.yml") == {"a": 2}
    assert os.listdir(tmp_path) == ["store.yml"]
