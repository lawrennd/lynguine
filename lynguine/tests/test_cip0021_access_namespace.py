"""CIP-0021 Phase 1: publish access namespace into vongole when installed."""

from __future__ import annotations

import pytest

from lynguine.assess.compute import Compute

pytest.importorskip("vongole")


def test_compute_init_publishes_access_namespace():
    import vongole.registry as registry

    if not hasattr(registry, "set_access_namespace"):
        pytest.skip("needs vongole>=0.1.0a5 (CIP-0007 access namespace)")

    set_access_namespace = registry.set_access_namespace
    access_namespace = registry.access_namespace

    set_access_namespace(frozenset())
    assert "today" not in access_namespace()

    Compute({})
    names = access_namespace()
    assert "today" in names
    assert "render_liquid" in names
    assert "document_segment" in names
