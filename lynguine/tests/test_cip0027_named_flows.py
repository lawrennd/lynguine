"""CIP-0027 named flow registry."""

import os

import pytest

from lynguine.access.download import materialise
from lynguine.access.remote_types import (
    ReservedRemoteTypeError,
    is_reserved_remote_type,
    register_remote_type,
)
from lynguine.assess.data import CustomDataFrame
from lynguine.flow.registry import FlowRegistry, FlowRegistryError


@pytest.fixture
def registry_dir(tmp_path, monkeypatch):
    path = tmp_path / "flows"
    path.mkdir()
    monkeypatch.setenv("LYNGUINE_FLOW_REGISTRY", str(path))
    return path


def test_publish_then_subscribe_returns_binding(registry_dir):
    registry = FlowRegistry(directory=str(registry_dir))
    stored = registry.publish(
        "talk.notes",
        {"kind": "file", "directory": "/tmp/notes", "filename": "notes.md"},
    )
    loaded = registry.subscribe("talk.notes")
    assert loaded["directory"] == stored["directory"]
    assert loaded["filename"] == "notes.md"
    assert (registry_dir / "talk.notes.yml").exists()


def test_unknown_and_path_like_names_raise(registry_dir):
    registry = FlowRegistry(directory=str(registry_dir))
    with pytest.raises(FlowRegistryError, match="talk.notes"):
        registry.subscribe("talk.notes")
    with pytest.raises(FlowRegistryError, match="path"):
        registry.publish("talk/notes", {"filename": "x"})
    with pytest.raises(FlowRegistryError, match="dotted"):
        registry.publish("notes", {"filename": "x"})


def test_plugins_cannot_register_flow():
    assert is_reserved_remote_type("flow")
    with pytest.raises(ReservedRemoteTypeError, match="flow"):
        register_remote_type("flow", materialise=lambda *args, **kwargs: None)


def test_from_flow_does_not_register_or_write_store(tmp_path, registry_dir):
    src = tmp_path / "in.yml"
    src.write_text("- id: a\n  name: Ada\n")
    interface = {
        "base_directory": str(tmp_path),
        "input": {"type": "yaml", "filename": str(src), "index": "id"},
    }
    CustomDataFrame.from_flow(interface)
    assert list(registry_dir.iterdir()) == []


def test_publish_and_subscribe_across_flows(tmp_path, registry_dir):
    src = tmp_path / "notes.yml"
    src.write_text("- id: a\n  text: hello\n")
    published = tmp_path / "published.yml"
    publisher = {
        "base_directory": str(tmp_path),
        "input": {"type": "yaml", "filename": str(src), "index": "id"},
        "output": {
            "type": "yaml",
            "filename": str(published),
            "index": "id",
            "columns": ["text"],
            "publish": {"name": "talk.notes"},
        },
    }
    writer = CustomDataFrame.from_flow(publisher)
    writer._d["output"] = writer._d["input"].copy()
    writer._colspecs["output"] = list(writer._d["output"].columns)
    writer.to_flow(publisher)
    assert (registry_dir / "talk.notes.yml").exists()

    subscriber = {
        "base_directory": str(tmp_path),
        "input": {
            "type": "yaml",
            "index": "id",
            "remote": {"type": "flow", "name": "talk.notes"},
        },
    }
    reader = CustomDataFrame.from_flow(subscriber)
    reader.set_index("a")
    reader.set_column("text")
    assert reader.get_value() == "hello"


def test_register_interface_binds_inputs_without_publishing(tmp_path, registry_dir):
    notes = tmp_path / "notes.yml"
    notes.write_text("- id: a\n  text: hello\n")
    registry = FlowRegistry(directory=str(registry_dir))
    registry.publish(
        "talk.notes",
        {
            "kind": "file",
            "directory": str(tmp_path),
            "filename": "notes.yml",
        },
    )
    interface = {
        "base_directory": str(tmp_path),
        "output": {
            "type": "yaml",
            "filename": "out.yml",
            "publish": {"name": "talk.other"},
        },
        "input": {
            "type": "yaml",
            "index": "id",
            "remote": {"type": "flow", "name": "talk.notes"},
        },
    }
    registry.register_interface(interface)
    assert interface["input"]["filename"] == "notes.yml"
    assert not (registry_dir / "talk.other.yml").exists()


def test_stale_register_fill_fails_when_binding_moves(tmp_path, registry_dir):
    notes = tmp_path / "notes.yml"
    notes.write_text("- id: a\n  text: hello\n")
    moved = tmp_path / "moved.yml"
    moved.write_text("- id: a\n  text: moved\n")
    registry = FlowRegistry(directory=str(registry_dir))
    registry.publish(
        "talk.notes",
        {"kind": "file", "directory": str(tmp_path), "filename": "notes.yml"},
    )
    interface = {
        "base_directory": str(tmp_path),
        "input": {
            "type": "yaml",
            "index": "id",
            "remote": {"type": "flow", "name": "talk.notes"},
        },
    }
    registry.register_interface(interface)
    registry.publish(
        "talk.notes",
        {"kind": "file", "directory": str(tmp_path), "filename": "moved.yml"},
    )
    with pytest.raises(FlowRegistryError, match="path mismatch"):
        CustomDataFrame.from_flow(interface)


def test_mismatched_explicit_path_fails(tmp_path, registry_dir):
    registry = FlowRegistry(directory=str(registry_dir))
    registry.publish(
        "talk.notes",
        {"kind": "file", "directory": str(tmp_path), "filename": "notes.yml"},
    )
    item = {
        "type": "yaml",
        "filename": "other.yml",
        "directory": str(tmp_path),
        "base_directory": str(tmp_path),
        "allowed_roots": [str(tmp_path)],
        "remote": {"type": "flow", "name": "talk.notes"},
    }
    with pytest.raises(FlowRegistryError, match="path mismatch"):
        materialise(item)


def test_interfaces_without_publish_subscribe_unchanged(tmp_path, registry_dir):
    src = tmp_path / "in.yml"
    src.write_text("- id: a\n  name: Ada\n")
    out = tmp_path / "out.yml"
    interface = {
        "base_directory": str(tmp_path),
        "input": {"type": "yaml", "filename": str(src), "index": "id"},
        "output": {
            "type": "yaml",
            "filename": str(out),
            "index": "id",
            "columns": ["name"],
        },
    }
    cdf = CustomDataFrame.from_flow(interface)
    cdf.set_index("a")
    cdf.set_column("name")
    assert cdf.get_value() == "Ada"
    assert list(registry_dir.iterdir()) == []
