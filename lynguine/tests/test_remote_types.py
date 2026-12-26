"""Tests for CIP-0038 pluggable remote materialise types. No network."""

import sys
import textwrap

import pytest

from lynguine.access.download import materialise, register_remote_type
from lynguine.access.remote_types import (
    ReservedRemoteTypeError,
    UnknownRemoteTypeError,
    get_remote_type,
    is_reserved_remote_type,
    list_remote_types,
    resolve_registered_remote_type,
    try_materialise_registered_remote,
)
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface


@pytest.fixture
def empty_remote_registry():
    from lynguine.access import remote_types

    saved = dict(remote_types._REGISTRY)
    remote_types._REGISTRY.clear()
    yield remote_types
    remote_types._REGISTRY.clear()
    remote_types._REGISTRY.update(saved)


def _item(tmp_path, remote):
    return {
        "type": "yaml",
        "filename": "x.yml",
        "directory": str(tmp_path),
        "base_directory": str(tmp_path),
        "allowed_roots": [str(tmp_path)],
        "remote": remote,
    }


def test_register_list_and_get(empty_remote_registry, tmp_path):
    def materialise_stub(item, remote, interface=None, prompt=None):
        return item["directory"]

    register_remote_type("mailbox", materialise=materialise_stub)
    assert list_remote_types() == ["mailbox"]
    spec = get_remote_type("mailbox")
    assert spec.name == "mailbox"
    assert spec.materialise({"directory": str(tmp_path)}, {}) == str(tmp_path)


def test_register_replaces_same_name(empty_remote_registry, tmp_path):
    register_remote_type(
        "mailbox",
        materialise=lambda item, remote, interface=None, prompt=None: "first",
    )
    register_remote_type(
        "mailbox",
        materialise=lambda item, remote, interface=None, prompt=None: "second",
    )
    path = materialise(_item(tmp_path, {"type": "mailbox"}))
    assert path == "second"


def test_reserved_builtin_names_rejected(empty_remote_registry):
    def materialise_stub(item, remote, interface=None, prompt=None):
        return None

    for name in ("url", "github", "data_resources"):
        assert is_reserved_remote_type(name)
        assert resolve_registered_remote_type(name) is None
        with pytest.raises(ReservedRemoteTypeError, match=name):
            register_remote_type(name, materialise=materialise_stub)
    assert not is_reserved_remote_type("mailbox")
    assert materialise_stub({}, {}) is None
    assert list_remote_types() == []


def test_get_unknown_lists_registered(empty_remote_registry):
    register_remote_type(
        "mailbox",
        materialise=lambda item, remote, interface=None, prompt=None: None,
    )
    with pytest.raises(UnknownRemoteTypeError, match="mailbox"):
        get_remote_type("missing")


def test_materialise_dispatches_registered_remote(tmp_path, empty_remote_registry):
    calls = []

    def materialise_stub(item, remote, interface=None, prompt=None):
        calls.append(remote["account"])
        dest = tmp_path / "Maildir"
        dest.mkdir()
        return str(dest)

    register_remote_type("mailbox", materialise=materialise_stub)
    path = materialise(
        _item(tmp_path, {"type": "mailbox", "account": "cam"})
    )
    assert calls == ["cam"]
    assert path == str(tmp_path / "Maildir")


def test_materialise_unknown_lists_plugin_when_registered(
    tmp_path, empty_remote_registry
):
    register_remote_type(
        "mailbox",
        materialise=lambda item, remote, interface=None, prompt=None: None,
    )
    with pytest.raises(ValueError, match="Unknown remote.type") as excinfo:
        materialise(_item(tmp_path, {"type": "s3"}))
    assert "mailbox" in str(excinfo.value)
    assert "url" in str(excinfo.value)


def test_materialise_walks_vstack_specifications(tmp_path, empty_remote_registry):
    calls = []

    def materialise_stub(item, remote, interface=None, prompt=None):
        calls.append(remote.get("account"))
        return remote.get("account")

    register_remote_type("mailbox", materialise=materialise_stub)
    item = {
        "type": "vstack",
        "base_directory": str(tmp_path),
        "allowed_roots": [str(tmp_path)],
        "specifications": [
            {
                "type": "mu",
                "query": "date:today",
                "remote": {"type": "mailbox", "account": "cam"},
            },
            {
                "type": "mu",
                "query": "date:today",
                "remote": {"type": "mailbox", "account": "gmail"},
            },
        ],
    }
    materialise(item)
    assert calls == ["cam", "gmail"]


def test_from_flow_materialises_plugin_remote_before_read(
    empty_remote_registry, tmp_path, monkeypatch
):
    mod = tmp_path / "lynguine_test_mailbox.py"
    cache = tmp_path / "cache"
    mod.write_text(
        textwrap.dedent(
            f"""
            from pathlib import Path
            from lynguine.access.download import register_remote_type

            CACHE = Path({str(cache)!r})

            def materialise_stub(item, remote, interface=None, prompt=None):
                CACHE.mkdir(parents=True, exist_ok=True)
                dest = CACHE / item["filename"]
                dest.write_text("- Name: Ada\\n  score: 1\\n", encoding="utf-8")
                return str(dest)

            register_remote_type("mailbox", materialise=materialise_stub)
            """
        ),
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    interface = Interface(
        {
            "plugins": ["lynguine_test_mailbox"],
            "input": {
                "type": "yaml",
                "filename": "mail.yml",
                "directory": str(cache),
                "index": "Name",
                "remote": {"type": "mailbox", "account": "cam"},
            },
        },
        user_file="test.yml",
        directory=str(tmp_path),
    )
    try:
        cdf = CustomDataFrame.from_flow(interface)
        assert (cache / "mail.yml").is_file()
        assert list(cdf.index) == ["Ada"]
        assert int(cdf.at["Ada", "score"]) == 1
    finally:
        sys.modules.pop("lynguine_test_mailbox", None)


def test_entry_point_lazy_load(empty_remote_registry, tmp_path, monkeypatch):
    class FakeEP:
        name = "fromep"
        value = "lynguine_mailbox:register"
        dist = type("D", (), {"name": "lynguine-mailbox"})()

        def load(self):
            def register():
                register_remote_type(
                    "fromep",
                    materialise=lambda item, remote, interface=None, prompt=None: str(
                        tmp_path / "Maildir"
                    ),
                )

            return register

    monkeypatch.setattr(
        "lynguine.access.remote_types._iter_entry_points",
        lambda: [FakeEP()],
    )
    path = materialise(_item(tmp_path, {"type": "fromep"}))
    assert path == str(tmp_path / "Maildir")
    assert "fromep" in list_remote_types()


def test_register_rejects_blank_name_and_non_callable(empty_remote_registry):
    with pytest.raises(ValueError, match="non-empty string"):
        register_remote_type("  ", materialise=lambda *a, **k: None)
    with pytest.raises(ValueError, match="non-empty string"):
        register_remote_type(None, materialise=lambda *a, **k: None)
    with pytest.raises(ValueError, match="must be callable"):
        register_remote_type("mailbox", materialise="not-a-function")


def test_get_unknown_with_empty_registry(empty_remote_registry):
    with pytest.raises(UnknownRemoteTypeError, match="No plugin remotes"):
        get_remote_type("missing")


def test_try_materialise_ignores_non_string_type():
    handled, path = try_materialise_registered_remote({}, {"type": None})
    assert handled is False
    assert path is None
    handled, path = try_materialise_registered_remote({}, "not-a-mapping")
    assert handled is False
    assert path is None


def test_entry_point_skips_other_names_and_legacy_api(
    empty_remote_registry, tmp_path, monkeypatch
):
    class OtherEP:
        name = "other"
        value = "other:register"
        dist = None

    class FakeEP:
        name = "fromep"
        value = "lynguine_mailbox:register"
        dist = None

        def load(self):
            def register():
                register_remote_type(
                    "fromep",
                    materialise=lambda item, remote, interface=None, prompt=None: str(
                        tmp_path / "Maildir"
                    ),
                )

            return register

    class LegacyEps(dict):
        def get(self, key, default=None):
            return super().get(key, default)

    monkeypatch.setattr(
        "importlib.metadata.entry_points",
        lambda: LegacyEps({"lynguine.remote_types": [OtherEP(), FakeEP()]}),
    )
    path = materialise(_item(tmp_path, {"type": "fromep"}))
    assert path == str(tmp_path / "Maildir")


def test_entry_point_must_register_name(empty_remote_registry, monkeypatch):
    class FakeEP:
        name = "broken"
        value = "broken:register"
        dist = type("D", (), {"name": "broken-dist"})()

        def load(self):
            return lambda: None

    monkeypatch.setattr(
        "lynguine.access.remote_types._iter_entry_points",
        lambda: [FakeEP()],
    )
    with pytest.raises(ValueError, match="did not call register_remote_type"):
        get_remote_type("broken")
