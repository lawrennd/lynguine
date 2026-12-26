"""Cover CIP-0027 registry helpers that the flow tests leave unhit."""

from __future__ import annotations

import os

import pytest
import yaml

from lynguine.access.paths import PathEscapeError
from lynguine.flow.registry import (
    DEFAULT_REGISTRY_DIR,
    FlowRegistry,
    FlowRegistryError,
    _registry_directory,
    _resolved_pair,
    publish_written_item,
    resolve_flow_item,
    validate_flow_name,
)


@pytest.fixture
def registry_dir(tmp_path, monkeypatch):
    path = tmp_path / "flows"
    path.mkdir()
    monkeypatch.setenv("LYNGUINE_FLOW_REGISTRY", str(path))
    return path


def test_validate_flow_name_rejects_empty_and_separators():
    with pytest.raises(FlowRegistryError, match="non-empty"):
        validate_flow_name("")
    with pytest.raises(FlowRegistryError, match="non-empty"):
        validate_flow_name(None)
    with pytest.raises(FlowRegistryError, match="path"):
        validate_flow_name("talk\\notes")
    with pytest.raises(FlowRegistryError, match="path"):
        validate_flow_name("talk..notes")
    assert validate_flow_name("  talk.notes  ") == "talk.notes"


def test_registry_directory_uses_context_env_and_default(tmp_path, monkeypatch):
    explicit = tmp_path / "explicit"
    assert _registry_directory(directory=str(explicit)) == os.path.abspath(str(explicit))

    env_dir = tmp_path / "from-env"
    monkeypatch.setenv("LYNGUINE_FLOW_REGISTRY", str(env_dir))
    assert _registry_directory() == os.path.abspath(str(env_dir))

    monkeypatch.delenv("LYNGUINE_FLOW_REGISTRY", raising=False)
    configured = tmp_path / "from-context"

    class Configured:
        def get(self, key):
            assert key == "flow_registry"
            return str(configured)

    class Broken:
        def get(self, key):
            raise RuntimeError("missing")

    assert _registry_directory(ctxt=Configured()) == os.path.abspath(str(configured))
    default = os.path.abspath(os.path.expanduser(DEFAULT_REGISTRY_DIR))
    assert _registry_directory(ctxt=Broken()) == default
    assert FlowRegistry.from_context().directory == default
    assert FlowRegistry.from_context(directory=str(explicit)).directory == os.path.abspath(
        str(explicit)
    )


def test_publish_subscribe_error_paths(registry_dir, monkeypatch):
    registry = FlowRegistry(directory=str(registry_dir))
    with pytest.raises(FlowRegistryError, match="mapping"):
        registry.publish("talk.notes", ["not", "a", "mapping"])

    path = registry_dir / "talk.notes.yml"
    path.write_text("- corrupt\n")
    with pytest.raises(FlowRegistryError, match="corrupt"):
        registry.subscribe("talk.notes")

    path.write_text("")
    assert registry.subscribe("talk.notes") == {}

    def boom(*args, **kwargs):
        raise PathEscapeError(str(path), [str(registry_dir)])

    monkeypatch.setattr("lynguine.flow.registry.resolve_under_roots", boom)
    with pytest.raises(FlowRegistryError, match="does not stay inside"):
        registry.subscribe("talk.notes")


def test_register_interface_walks_lists_and_specifications(tmp_path, registry_dir):
    notes = tmp_path / "notes.yml"
    notes.write_text("- id: a\n")
    registry = FlowRegistry(directory=str(registry_dir))
    registry.publish(
        "talk.notes",
        {"kind": "file", "directory": str(tmp_path), "filename": "notes.yml"},
    )
    registry.register_interface(None)
    interface = {
        "output": [
            {"publish": {"name": "talk.other"}},
            "skip",
        ],
        "input": [
            {
                "type": "yaml",
                "remote": {"type": "flow", "name": "talk.notes"},
            },
            "skip",
        ],
        "data": {
            "type": "hstack",
            "specifications": [
                {
                    "type": "yaml",
                    "remote": {"type": "flow", "name": "talk.notes"},
                },
                "skip",
            ],
        },
        "constants": {
            "type": "yaml",
            "remote": {"type": "flow", "name": "talk.notes"},
        },
    }
    registry.register_interface(interface, path=str(tmp_path / "iface.yml"))
    assert interface["input"][0]["filename"] == "notes.yml"
    assert interface["data"]["specifications"][0]["filename"] == "notes.yml"
    assert interface["constants"]["filename"] == "notes.yml"
    assert not (registry_dir / "talk.other.yml").exists()


def test_resolve_flow_item_error_and_fill_paths(tmp_path, registry_dir):
    registry = FlowRegistry(directory=str(registry_dir))
    registry.publish(
        "talk.notes",
        {"kind": "file", "directory": str(tmp_path), "filename": "notes.yml"},
    )
    assert resolve_flow_item("not-a-dict") is None
    assert resolve_flow_item({"type": "yaml"}) is None
    assert resolve_flow_item({"remote": {"type": "http"}}) is None
    with pytest.raises(FlowRegistryError, match="requires string remote.name"):
        resolve_flow_item({"remote": {"type": "flow"}})
    with pytest.raises(FlowRegistryError, match="could not be resolved"):
        resolve_flow_item(
            {"remote": {"type": "flow", "name": "talk.missing"}},
            registry=registry,
        )

    registry.publish("talk.empty", {"kind": "file", "filename": "notes.yml"})
    with pytest.raises(FlowRegistryError, match="missing directory or filename"):
        resolve_flow_item(
            {"remote": {"type": "flow", "name": "talk.empty"}},
            registry=registry,
        )

    filled_dir = {
        "filename": "notes.yml",
        "base_directory": str(tmp_path),
        "remote": {"type": "flow", "name": "talk.notes"},
    }
    resolve_flow_item(filled_dir, registry=registry)
    assert filled_dir["directory"] == str(tmp_path)

    filled_file = {
        "directory": str(tmp_path / "notes.yml"),
        "remote": {"type": "flow", "name": "talk.notes"},
    }
    resolve_flow_item(filled_file, registry=registry)
    assert filled_file["filename"] == "notes.yml"

    assert _resolved_pair(None, None, {}) is None
    relative = _resolved_pair("notes", "talk.yml", {"base_directory": str(tmp_path)})
    assert relative.endswith(os.path.join("notes", "talk.yml"))
    dir_only = _resolved_pair("notes", None, {"base_directory": str(tmp_path)})
    assert dir_only.endswith("notes")


def test_publish_written_item_path_and_publisher_variants(tmp_path, registry_dir):
    registry = FlowRegistry(directory=str(registry_dir))
    assert publish_written_item("not-a-dict") is None
    assert publish_written_item({"filename": "notes.yml"}) is None

    with pytest.raises(FlowRegistryError, match="needs filename"):
        publish_written_item(
            {"publish": {"name": "talk.notes"}},
            registry=registry,
        )

    relative = publish_written_item(
        {
            "publish": {"name": "talk.rel"},
            "filename": "notes.yml",
            "base_directory": str(tmp_path),
        },
        registry=registry,
    )
    assert relative["filename"] == "notes.yml"
    assert relative["directory"] == os.path.abspath(str(tmp_path))

    nested = publish_written_item(
        {
            "publish": {"name": "talk.nested"},
            "directory": "out",
            "filename": "notes.yml",
            "base_directory": str(tmp_path),
        },
        registry=registry,
    )
    assert nested["directory"] == os.path.abspath(str(tmp_path / "out"))

    with pytest.raises(FlowRegistryError, match="needs directory and filename"):
        publish_written_item(
            {"publish": {"name": "talk.nodir"}, "filename": "notes.yml"},
            registry=registry,
        )

    absolute = tmp_path / "abs.yml"
    published = publish_written_item(
        {"publish": {"name": "talk.abs"}, "filename": str(absolute)},
        interface={"user_file": "iface.yml"},
        registry=registry,
    )
    assert published["publisher"] == "iface.yml"
    assert published["directory"] == str(tmp_path)

    both = publish_written_item(
        {
            "publish": {"name": "talk.both"},
            "directory": str(tmp_path),
            "filename": "notes.yml",
        },
        interface={"user_file": "iface.yml", "base_directory": str(tmp_path)},
        registry=registry,
    )
    assert both["publisher"] == str(tmp_path / "iface.yml")

    loaded = yaml.safe_load((registry_dir / "talk.both.yml").read_text())
    assert loaded["name"] == "talk.both"
