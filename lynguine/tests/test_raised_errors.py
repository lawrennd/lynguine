"""Errors name what went wrong and keep their cause (CIP-0042 step 5).

Backlog: 2026-12-28_to-i-large-and-infinite, 2026-12-28_config-not-utf8-names-no-file.
"""

import pytest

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
