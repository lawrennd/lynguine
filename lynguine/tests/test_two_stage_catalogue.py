"""Two-stage pods catalogue flow (ods CIP-0003), without network access."""

import io
import json
import sys

import pytest

from lynguine.access import download
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

CATALOGUE_URL = "https://example.org/pods/data_resources.json"
DATA_URL = "https://example.org/steps/steps.csv"
ENTRY = {
    "details": "Steps",
    "citation": "A. Author",
    "license": None,
    "files": [["steps.csv"]],
    "urls": ["https://example.org/steps/"],
}

YAML = f"""overide_manual_authorize: true
input:
  type: csv
  filename: steps.csv
  directory: store/steps
  index:
    type: row_number
  remote:
    type: data_resources
    name: steps
    catalogue:
      directory: store/catalogue
      filename: data_resources.json
      remote:
        type: url
        url: {CATALOGUE_URL}
"""


class _Response:
    def __init__(self, data):
        self.data = data

    def read(self, n=-1):
        out, self.data = self.data, b""
        return out

    def info(self):
        return {}


@pytest.fixture
def web(monkeypatch):
    """Serve a catalogue and a data file, and record the URLs requested."""
    pages = {
        CATALOGUE_URL: json.dumps({"steps": ENTRY}).encode(),
        DATA_URL: b"steps,bmi\n100,20\n100,21\n200,20\n",
    }
    calls = []

    def urlopen(url):
        calls.append(url)
        return _Response(pages[url])

    monkeypatch.setattr(download, "urlopen", urlopen)
    return pages, calls


def _load(directory):
    interface = Interface.from_file(user_file="flow.yml", directory=str(directory))
    return CustomDataFrame.from_flow(interface).to_pandas()


def test_flow_fetches_catalogue_then_data(tmp_path, web):
    _, calls = web
    (tmp_path / "flow.yml").write_text(YAML, encoding="utf-8")
    df = _load(tmp_path)
    assert calls == [CATALOGUE_URL, DATA_URL]
    assert list(df["steps"]) == [100, 100, 200]
    assert (tmp_path / "store/catalogue/data_resources.json").is_file()
    # Both files are now cached.
    assert len(_load(tmp_path)) == 3
    assert len(calls) == 2


def test_flow_works_from_a_relative_directory(tmp_path, web, monkeypatch):
    (tmp_path / "flows").mkdir()
    (tmp_path / "flows/flow.yml").write_text(YAML, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert len(_load("flows")) == 3
    assert (tmp_path / "flows/store/steps/steps.csv").is_file()


@pytest.mark.parametrize("as_path", [False, True])
def test_inherited_flow_uses_the_parent_catalogue(tmp_path, web, as_path):
    parent, child = tmp_path / "parent", tmp_path / "child"
    parent.mkdir()
    child.mkdir()
    text = YAML
    if as_path:
        start = text.index("    catalogue:\n")
        text = text[:start] + "    catalogue: store/catalogue/data_resources.json\n"
        (parent / "store/catalogue").mkdir(parents=True)
        (parent / "store/catalogue/data_resources.json").write_text(
            json.dumps({"steps": ENTRY}), encoding="utf-8"
        )
    (parent / "flow.yml").write_text(text, encoding="utf-8")
    (child / "flow.yml").write_text(
        "overide_manual_authorize: true\n"
        "inherit:\n  directory: ../parent\n  filename: flow.yml\n",
        encoding="utf-8",
    )
    assert len(_load(child)) == 3
    assert (parent / "store/steps/steps.csv").is_file()
    assert not (child / "store").exists()


def _item(tmp_path, catalogue):
    return {
        "type": "csv",
        "filename": "steps.csv",
        "directory": "steps",
        "base_directory": str(tmp_path),
        "allowed_roots": [str(tmp_path)],
        "remote": {"type": "data_resources", "name": "steps", "catalogue": catalogue},
    }


def _fetch(tmp_path, catalogue):
    return download.materialise(_item(tmp_path, catalogue), prompt=lambda _m: True)


def test_catalogue_refresh_is_separate_from_data_refresh(tmp_path, web):
    _, calls = web
    catalogue = {
        "directory": "cat",
        "filename": "c.json",
        "remote": {"type": "url", "url": CATALOGUE_URL, "refresh": True},
    }
    _fetch(tmp_path, catalogue)
    _fetch(tmp_path, catalogue)
    assert calls == [CATALOGUE_URL, DATA_URL, CATALOGUE_URL]


@pytest.mark.parametrize(
    "catalogue, message",
    [
        ({"filename": "c.json"}, 'requires a string "directory"'),
        ({"directory": "cat"}, 'requires a string "filename"'),
        ({"directory": "cat", "filename": "c.csv", "type": "csv"}, "only supports"),
        (
            {"directory": "cat", "filename": "c.json", "allowed_roots": ["/"]},
            "Unknown keys.*allowed_roots",
        ),
        (
            {"directory": "cat", "filename": "c.json", "remote": {"type": "data_resources"}},
            "cannot itself use",
        ),
        ({"directory": "cat", "filename": "c.json"}, "catalogue not found"),
        ({"directory": "../elsewhere", "filename": "c.json"}, "not under allowed roots"),
        (None, "requires string remote.catalogue"),
    ],
)
def test_bad_catalogue_declarations_raise(tmp_path, web, catalogue, message):
    with pytest.raises(ValueError, match=message):
        _fetch(tmp_path, catalogue)
    assert web[1] == []


@pytest.mark.parametrize(
    "entry",
    [
        {**ENTRY, "files": [["../escaped.csv"]]},
        {**ENTRY, "files": [["/tmp/escaped.csv"]]},
        {**ENTRY, "files": [["a\\..\\..\\escaped.csv"]]},
        {**ENTRY, "dirs": [["../.."]]},
    ],
)
def test_catalogue_paths_cannot_leave_the_cache_directory(tmp_path, web, entry):
    """A downloaded catalogue must not choose where files are written."""
    _, calls = web
    (tmp_path / "c.json").write_text(json.dumps({"steps": entry}), encoding="utf-8")
    with pytest.raises(ValueError, match="outside its cache directory"):
        _fetch(tmp_path, "c.json")
    assert calls == []


class _SizedResponse(io.BytesIO):
    """A response that reports its size, as real servers do."""

    def info(self):
        return {"Content-Length": str(len(self.getvalue()))}


def test_download_works_without_tqdm(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "tqdm", None)
    target = tmp_path / "new" / "data.csv"
    download._save_response_to_file(_SizedResponse(b"a,b\n1,2\n"), str(target))
    assert target.read_bytes() == b"a,b\n1,2\n"
    assert [path.name for path in target.parent.iterdir()] == ["data.csv"]


def test_interrupted_download_leaves_no_cached_file(tmp_path):
    """A partial file must not look like a finished download on the next run."""

    class Broken(_SizedResponse):
        def read(self, n=-1):
            if self.tell():
                raise ConnectionError("dropped")
            return super().read(3)

    target = tmp_path / "data.csv"
    with pytest.raises(ConnectionError):
        download._save_response_to_file(Broken(b"abcdef"), str(target))
    assert list(tmp_path.iterdir()) == []
    # A refresh that fails keeps the copy already there.
    target.write_bytes(b"old")
    with pytest.raises(ConnectionError):
        download._save_response_to_file(Broken(b"abcdef"), str(target))
    assert target.read_bytes() == b"old"
