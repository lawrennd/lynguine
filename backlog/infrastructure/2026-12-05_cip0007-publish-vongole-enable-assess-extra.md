---
id: "2026-12-05_cip0007-publish-vongole-enable-assess-extra"
title: "CIP-0007 trail: publish vongole alpha to PyPI and enable lynguine[assess]"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-end-state-sole-restricted-mode"
- "2026-12-05_cip0007-lynguine-assess-extra-and-selection"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- pypi
- assess-extra
---

# Task: Publish vongole α and enable `lynguine[assess]`

> Trailing CIP-0007 gate after end state (2). Unblocks installable assessment compute without a git URL.

## Description

vongole `0.1.0a3` is not on PyPI yet (`lynguine[assess]` stays empty so `uv sync` does not fail resolving unpublished extras). Publish an alpha, then uncomment the assess pin and refresh the lockfile.

## Acceptance Criteria

- [x] vongole publish workflow present and green on a GitHub release (tag `v0.1.0a3` matches `pyproject.toml`)
- [x] `https://pypi.org/pypi/vongole/json` returns the published version
- [x] `lynguine` `pyproject.toml` `assess` extra lists `vongole>=0.1.0a3` (comment/git-install note removed or updated)
- [x] `uv lock` / CI on lynguine passes with `--extra assess` (or documented default that pulls assess where intended)
- [x] Short note in CIP-0007 / dependency-map that the assess pin is live

## Implementation Notes

1. Merge vongole `.github/workflows/publish.yml` (mirrors lynguine; uses `PYPI_API_TOKEN` + `release` environment).
2. Ensure GitHub `release` environment + PyPI token (or Trusted Publishing) are configured on `lawrennd/vongole`.
3. Create GitHub release / tag `v0.1.0a3` on vongole `main`.
4. After PyPI shows the package, in lynguine uncomment the assess dependency and drop the empty-extra workaround.
5. `[tool.uv.sources]` in vongole is local/CI only — published wheels still depend on `lynguine>=0.1.2` from PyPI.

## Related

- CIP: 0007 Phase 5 trailing / publish gate
- Depends on: Phase 5 end-state task (Completed)
- Pairs with: vongole publish workflow

## Progress Updates

### 2026-12-05

Task created when marking CIP-0007 Implemented. Publish workflow added in vongole; release + assess pin await maintainer action.

### 2026-12-05 (Completed)

vongole `0.1.0a3` published via Trusted Publishing. `lynguine[assess]` pin enabled; `uv.lock` includes vongole; CI syncs `--extra assess`; README / `select` hint updated.
