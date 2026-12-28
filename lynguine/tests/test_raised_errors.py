"""Errors name what went wrong and keep their cause (CIP-0042 step 5).

Backlog: 2026-12-28_to-i-large-and-infinite, 2026-12-28_config-not-utf8-names-no-file.
"""

from urllib.error import URLError

import pandas as pd
import pytest

import lynguine.access.download as download
import lynguine.util.liquid as liquid
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface
from lynguine.util.liquid import to_i

LOADERS = {
    "from_file": lambda directory: Interface.from_file("bad.yml", directory=directory),
    "unbounded": lambda directory: Interface.from_file("bad.yml", directory=directory, unbounded_paths=True),
    "from_cwd_file": lambda directory: Interface.from_cwd_file("bad.yml", directory="."),
}


@pytest.mark.parametrize("text, expected", [("12345678901234567", 12345678901234567), ("3.7", 3), (" 5 ", 5), ("-2", -2), ("1e3", 1000), ("", 0)])
def test_to_i_converts_exactly(text, expected):
    assert to_i(text) == expected


@pytest.mark.parametrize("text", ["inf", "1e400", "nan", "abc"])
def test_to_i_rejects_what_is_not_a_number(text):
    with pytest.raises(ValueError, match="Invalid input for conversion to integer") as raised:
        to_i(text)
    assert raised.value.__cause__ is not None


@pytest.mark.parametrize("loader", sorted(LOADERS))
@pytest.mark.parametrize("content", [b"a: caf\xe9", b"a: [1"], ids=["not-utf8", "not-yaml"])
def test_a_file_that_cannot_be_read_is_named(loader, content, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "bad.yml").write_bytes(content)
    with pytest.raises(ValueError, match=r"Error reading yaml file .*bad\.yml") as raised:
        LOADERS[loader](str(tmp_path))
    assert raised.value.__cause__ is not None


def test_an_unreachable_url_is_named(tmp_path, monkeypatch):
    error = URLError("no route")

    def urlopen(url):
        raise error

    monkeypatch.setattr(download, "urlopen", urlopen)
    downloader = object.__new__(download.FileDownloader)
    with pytest.raises(ValueError, match="URL error no route when accessing http://localhost/f") as raised:
        downloader._download_url("http://localhost/f", dir_name=str(tmp_path))
    assert raised.value.__cause__ is error


def test_a_selector_that_is_not_a_column_is_named():
    frame = CustomDataFrame(pd.DataFrame({"s": [1]}, index=["x"]), colspecs={"writeseries": ["s"]})
    frame._selector = "absent"
    with pytest.raises(KeyError, match="absent") as raised:
        frame.get_subindices()
    assert isinstance(raised.value.__cause__, KeyError)


def test_a_template_environment_that_fails_keeps_its_cause(monkeypatch):
    error = OSError("unreadable")

    def loader(path):
        raise error

    monkeypatch.setattr(liquid.liq, "FileSystemLoader", loader)
    with pytest.raises(RuntimeError, match="unreadable") as raised:
        liquid.load_template_env()
    assert raised.value.__cause__ is error
