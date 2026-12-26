"""File-backed named flow registry (CIP-0027).

A publish name is a dotted identifier, not a path. The store is one YAML
file per name under an inspectable directory.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

from ..config.context import Context
from ..access.paths import PathEscapeError, resolve_under_roots

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
DEFAULT_REGISTRY_DIR = os.path.join("~", ".lynguine", "flows")


class FlowRegistryError(ValueError):
    """Raised when a named flow cannot be published or subscribed."""


def validate_flow_name(name) -> str:
    """Return a confined dotted flow name, or raise."""
    if not isinstance(name, str) or not name.strip():
        raise FlowRegistryError("Flow name must be a non-empty string.")
    name = name.strip()
    if "/" in name or "\\" in name or ".." in name or os.path.sep in name:
        raise FlowRegistryError(
            f'Flow name "{name}" is a path, not a dotted identifier.'
        )
    if not NAME_RE.match(name):
        raise FlowRegistryError(
            f'Flow name "{name}" must be dotted tokens such as talk.notes.'
        )
    return name


def _registry_directory(ctxt=None, directory=None) -> str:
    if directory:
        return os.path.abspath(os.path.expanduser(os.path.expandvars(str(directory))))
    env = os.environ.get("LYNGUINE_FLOW_REGISTRY")
    if env:
        return os.path.abspath(os.path.expanduser(os.path.expandvars(env)))
    context = ctxt if ctxt is not None else Context()
    configured = None
    try:
        configured = context.get("flow_registry")
    except Exception:
        configured = None
    if configured:
        return os.path.abspath(os.path.expanduser(os.path.expandvars(str(configured))))
    return os.path.abspath(os.path.expanduser(DEFAULT_REGISTRY_DIR))


class FlowRegistry:
    """Inspectable file store mapping publish names to current bindings."""

    def __init__(self, directory=None, ctxt=None):
        self.directory = _registry_directory(ctxt=ctxt, directory=directory)
        self.ctxt = ctxt

    @classmethod
    def from_context(cls, ctxt=None, directory=None):
        """Build a registry from Context, env, or an explicit directory."""
        return cls(directory=directory, ctxt=ctxt)

    def _binding_path(self, name: str) -> str:
        name = validate_flow_name(name)
        os.makedirs(self.directory, exist_ok=True)
        path = os.path.join(self.directory, f"{name}.yml")
        try:
            return resolve_under_roots(path, [self.directory])
        except PathEscapeError as exc:
            raise FlowRegistryError(
                f'Flow name "{name}" does not stay inside the registry directory.'
            ) from exc

    def publish(self, name, binding) -> dict:
        """Write or replace the binding for *name*."""
        name = validate_flow_name(name)
        if not isinstance(binding, dict):
            raise FlowRegistryError("Flow binding must be a mapping.")
        stored = dict(binding)
        stored["name"] = name
        stored.setdefault("kind", "file")
        stored.setdefault(
            "updated", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        )
        path = self._binding_path(name)
        with open(path, "w", encoding="utf-8") as stream:
            yaml.safe_dump(stored, stream, sort_keys=True)
        return stored

    def subscribe(self, name) -> dict:
        """Return the current binding, or raise naming the missing flow."""
        name = validate_flow_name(name)
        path = self._binding_path(name)
        if not os.path.exists(path):
            raise FlowRegistryError(
                f'Named flow "{name}" is not published.'
            )
        with open(path, encoding="utf-8") as stream:
            data = yaml.safe_load(stream) or {}
        if not isinstance(data, dict):
            raise FlowRegistryError(
                f'Named flow "{name}" has a corrupt binding.'
            )
        return data

    def register_interface(self, interface, path=None) -> None:
        """Bind subscribed inputs. Does not publish outputs."""
        if interface is None:
            return
        publisher = path
        for item in _iter_access_items(interface, outputs=True):
            publish = item.get("publish") if isinstance(item, dict) else None
            if isinstance(publish, dict) and "name" in publish:
                validate_flow_name(publish["name"])
        for item in _iter_access_items(interface, outputs=False):
            resolve_flow_item(item, registry=self, interface=interface, publisher=publisher)


def _iter_access_items(interface, *, outputs: bool):
    keys_out = {
        "output",
        "series",
        "writedata",
        "writeseries",
        "parameters",
        "globals",
    }
    keys_in = {"input", "data", "constants", "global_consts"}
    wanted = keys_out if outputs else keys_in
    items = interface.items() if hasattr(interface, "items") else []
    for key, value in items:
        if key not in wanted:
            continue
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, dict):
                    yield entry
        elif isinstance(value, dict):
            specs = value.get("specifications")
            if isinstance(specs, list):
                for entry in specs:
                    if isinstance(entry, dict):
                        yield entry
            yield value


def _item_path(item) -> tuple[str | None, str | None]:
    directory = item.get("directory")
    filename = item.get("filename")
    return (
        None if directory is None else str(directory),
        None if filename is None else str(filename),
    )


def _resolved_pair(directory, filename, item):
    if directory is None and filename is None:
        return None
    base = item.get("base_directory") or ""
    dir_path = directory or ""
    if dir_path and not os.path.isabs(dir_path) and base:
        dir_path = os.path.join(base, dir_path)
    file_path = filename or ""
    if file_path and not os.path.isabs(file_path):
        file_path = os.path.join(dir_path or base, file_path)
    return os.path.realpath(file_path) if file_path else os.path.realpath(dir_path)


def resolve_flow_item(item, registry=None, interface=None, publisher=None):
    """Fill or check ``directory`` / ``filename`` from a ``remote.type: flow`` binding."""
    if not isinstance(item, dict):
        return None
    remote = item.get("remote")
    if not isinstance(remote, dict) or remote.get("type") != "flow":
        return None
    name = remote.get("name")
    if name is None:
        raise FlowRegistryError('remote.type "flow" requires string remote.name')
    name = validate_flow_name(name)
    registry = registry or FlowRegistry.from_context()
    try:
        binding = registry.subscribe(name)
    except FlowRegistryError as exc:
        raise FlowRegistryError(
            f'Named flow "{name}" could not be resolved: {exc}'
        ) from exc
    bound_dir = binding.get("directory")
    bound_file = binding.get("filename")
    if not bound_dir or not bound_file:
        raise FlowRegistryError(
            f'Named flow "{name}" binding is missing directory or filename.'
        )
    item_dir, item_file = _item_path(item)
    if item_dir is None and item_file is None:
        item["directory"] = bound_dir
        item["filename"] = bound_file
        return binding
    explicit = _resolved_pair(item_dir, item_file, item)
    bound = _resolved_pair(bound_dir, bound_file, {"base_directory": bound_dir})
    if explicit != bound:
        raise FlowRegistryError(
            f'Named flow "{name}" path mismatch: item has {explicit}, '
            f"binding has {bound}."
        )
    if item_dir is None:
        item["directory"] = bound_dir
    if item_file is None:
        item["filename"] = bound_file
    return binding


def publish_written_item(item, interface=None, registry=None, publisher=None):
    """Publish a file binding after a successful write."""
    if not isinstance(item, dict):
        return None
    publish = item.get("publish")
    if not isinstance(publish, dict) or "name" not in publish:
        return None
    name = validate_flow_name(publish["name"])
    directory = item.get("directory")
    filename = item.get("filename")
    base = item.get("base_directory")
    if filename is None:
        raise FlowRegistryError(
            f'Published flow "{name}" needs filename after write.'
        )
    filename_path = str(filename)
    if os.path.isabs(filename_path):
        directory = os.path.dirname(filename_path)
        filename = os.path.basename(filename_path)
    else:
        if directory is None and base:
            directory = base
        if directory is None:
            raise FlowRegistryError(
                f'Published flow "{name}" needs directory and filename after write.'
            )
        directory = os.path.abspath(
            directory if os.path.isabs(str(directory)) else os.path.join(base or "", str(directory))
        )
        filename_path = os.path.join(directory, filename_path)
        filename = os.path.basename(filename_path)
    publisher_path = publisher
    if publisher_path is None and interface is not None and hasattr(interface, "get"):
        user_file = interface.get("user_file")
        base_directory = interface.get("base_directory")
        if user_file and base_directory:
            publisher_path = str(Path(base_directory) / str(user_file))
        elif user_file:
            publisher_path = str(user_file)
    registry = registry or FlowRegistry.from_context()
    return registry.publish(
        name,
        {
            "kind": "file",
            "directory": directory,
            "filename": filename,
            "publisher": publisher_path,
        },
    )
