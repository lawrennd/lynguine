---
id: "REQ-0006"
title: "Clear Architectural Boundaries and Separation of Concerns"
created: "2026-01-03"
last_updated: "2026-12-07"
status: "In Progress"
priority: "High"
owner: "lawrennd"
stakeholders: "Development team, Application developers, Users"
related_tenets:
- explicit-infrastructure
- flow-based-processing
tags:
- requirement
- architecture
- separation-of-concerns
- doa
- maintainability
---

# Requirement: Clear Architectural Boundaries and Separation of Concerns

## Description

The system architecture needs clear separation between storage/access concerns and compute/assessment concerns to improve maintainability, testability, reduce coupling, and align with Data Oriented Architecture (DOA) principles and the access-assess-address pattern.

**Problem**: Currently, storage and compute are tightly coupled:
- Unclear boundaries make dependencies confusing
- Can't use basic data access without pulling in heavy compute dependencies (spaCy)
- Hard to test storage independently of compute
- Violates DOA principle of separating data structures from operations
- Doesn't align with access-assess-address pattern

**Desired Outcome**:
- **vongole** (registry): Spec, Evidence, admitted assessment components — installable without lynguine (vongole CIP-0007 / REQ-0004)
- **lynguine** (processing): Store, access compute, and the engine that *applies* a registry to frames (CIP-0021)
- Clear dependency direction (end state): **lynguine depends on vongole registry**; engine composition replaces `vongole.Compute` subclassing
- Interim: `vongole[engine]` may still subclass lynguine for referia compatibility
- Applications can use access-only lynguine (until Phase 2 hard-depend) or full assess stacks
- Better testability, maintainability, and extensibility

## Acceptance Criteria

- [ ] ~~lynguine can be installed and used without vongole~~ — superseded by CIP-0021 Phase 2 (registry is a light core dep; family extras stay optional)
- [x] vongole core installs without lynguine (vongole CIP-0007)
- [x] Base compute **engine** stays in lynguine; registry composed from vongole (CIP-0021 Phase 2)
- [ ] Access-level compute stays in lynguine (template rendering, index construction) and publishes an access namespace
- [ ] Assessment-level compute lives as vongole-admitted components
- [ ] No circular dependencies (eliminate `vongole ↔ lynguine[assess]` cycle)
- [ ] All tests pass in both packages
- [ ] Backward compatibility maintained during transition (`vongole[engine]` shim)
- [ ] Import time reduced for registry-only / access-only usage
- [ ] Clear documentation explaining the separation
- [ ] ~~vongole extends lynguine's compute engine (inheritance)~~ — superseded by composition (interim shim OK)

## User Stories

**As a simple data loader**, I want to use lynguine without vongole so that I don't need to install heavy NLP dependencies for basic data access.

**As an application developer**, I want clear architectural boundaries so that I know which package to depend on for my needs.

**As a maintainer**, I want separate packages so that I can test and maintain storage and compute independently.

**As a user**, I want backward compatibility so that my existing code continues to work during the transition.

**As a contributor**, I want clear separation so that I can contribute to storage or compute without needing to understand both.

## Constraints

- Must maintain backward compatibility (6-12 month deprecation period)
- Must not break existing referia or lamd code
- Must use semantic versioning correctly
- Must provide clear migration path and tooling
- Must align with Data Oriented Architecture principles
- Must respect the access-assess-address pattern

## Implementation Notes

**Key Architectural Insight**: Not all compute can be separated from storage. There are two types:

**Access Compute** (stays in lynguine):
- **When**: During data loading and structuring
- **Purpose**: Make data accessible
- **Examples**: Template rendering (`{{familyName}}_{{givenName}}`), path resolution, column mapping
- **Dependencies**: Lightweight (liquid templates, basic string ops)

**Assessment Compute** (moves to vongole):
- **When**: After data is loaded
- **Purpose**: Transform and analyze structured data
- **Examples**: Word count, NLP, aggregations, visualizations
- **Dependencies**: Heavy (spaCy, matplotlib)

**Simplified Implementation Strategy**:
- Base compute engine stays in lynguine (includes function registry, argument resolution, three-phase processing)
- vongole simply extends lynguine.Compute and adds assessment-level functions
- No need to reimplement compute infrastructure
- Maintains existing inheritance pattern (like referia currently does)

**Tenet Alignment**:
- **Explicit Infrastructure**: Clear boundaries make architecture explicit
- **Flow-Based Processing**: Aligns with access-assess-address pattern
  - Access (lynguine): Load and structure data
  - Assess (vongole): Compute and transform data
  - Address (future): Output and presentation

**Dependency Structure**:
```
lynguine (base: storage + access compute + base engine)
    ↑
    │ depends on & extends
    │
vongole (assessment compute functions)
    ↑
    │ depends on both
    │
applications (referia, lamd, etc.)
```

## Related

- CIP: [CIP-0007](../cip/cip0007.md) (Proposed — revised 2026-10-18)
- Backlog Items:
  - `2026-10-18_align-compute-framework-docs-vongole-intent.md` (doc/CIP intent alignment)
  - `2026-10-18_inventory-referia-compute-for-vongole.md` (Phase 0 inventory)
  - `2025-12-22_investigate-compute-integration-for-config-sections.md` (Investigation - related)
- Tenets:
  - `explicit-infrastructure`: Separation makes architecture explicit
  - `flow-based-processing`: Aligns with access-assess-address pattern
- Related CIPs:
  - CIP-0003: Layering principles
  - CIP-0011: Phase wiring prerequisite
  - CIP-0013: Document→units stays in lynguine (not vongole)
  - CIP-0004: Generic LLM promotion → **vongole** (retargeted 2026-10-18; was lynguine)

## Implementation Status

- [x] Not Started
- [ ] In Progress
- [ ] Implemented
- [ ] Validated

## Progress Updates

### 2025-12-24

CIP-0007 proposed with comprehensive implementation plan:
- 5 phases: Preparation, Create vongole, Backward compatibility, Update downstream, Cleanup
- Estimated timeline: 3-4 months implementation + 6-12 month deprecation
- Simplified architecture: base engine stays in lynguine, vongole just extends
- Clear migration path for users and downstream projects

### 2026-01-03

Requirement created. Status: Proposed, awaiting CIP-0007 acceptance.

**Key Decision**: Keep base compute engine in lynguine
- Access compute needs the infrastructure
- Makes vongole simpler (just adds functions)
- Maintains compatibility with existing patterns
- vongole becomes a thin extension layer

**Migration Strategy**:
1. Phase 1 (0.2.x): Full backward compatibility with deprecation warnings
2. Phase 2 (6-12 months): Deprecation period with migration tools
3. Phase 3 (0.3.0): Clean architecture, stable release

**Success Criteria**:
- lynguine works standalone without vongole
- vongole extends cleanly
- Existing code works (with warnings)
- Clear documentation
- All tests pass

### 2026-10-18

CIP-0007 revised in place (still Proposed) after a compute-layering audit:

- Assessment compute already lives in **referia**, not lynguine — vongole migration source is referia’s registry
- lynguine registry is intentionally thin (+ CIP-0013 access extractors)
- CIP-0013 supersedes vongole `files.py` for document→units
- CIP-0011 is a prerequisite for honest three-phase assumptions
- Generic LLM preferred destination recorded: **vongole** (CIP-0004 retargeted; confirm on CIP-0007 Accept)
- Doc/inventory cleanup backlog created; no vongole package yet

Still awaiting CIP-0007 acceptance before implementation tasks for package creation.

### 2026-12-05

CIP-0007 Accepted / In Progress. vongole package skeleton exists (`lawrennd/vongole`).
Phase 0 signed off: seed inventory, verification tempering note, restricted-mode
definition, and `docs/compute_framework.md` live-vs-target alignment. Generic LLM
destination remains vongole (CIP-0004). Assessment still live in referia until
Phases 2–4 complete.

