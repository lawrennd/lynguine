---
id: "REQ-0003"
title: "AI-Powered Text Processing Capabilities"
created: "2026-01-03"
last_updated: "2026-12-26"
status: "Ready"
priority: "Medium"
owner: "lawrennd"
stakeholders: "Application developers (referia, lamd), Lynguine integrators"
related_tenets:
- explicit-infrastructure
- flow-based-processing
tags:
- requirement
- llm
- ai
- text-processing
- feature
---

# Requirement: AI-Powered Text Processing Capabilities

## Description

Assessment compute needs AI/LLM integration to enable intelligent text analysis, classification, summarization, and semantic reasoning that goes beyond rule-based processing. Users need to perform complex context-aware text operations without writing custom Python code. The generic LLM stack lives in vongole, not lynguine. Lynguine keeps the compute engine only.

**Problem**: Current text processing is rule-based and statistical (spaCy). It cannot:
- Handle complex semantic reasoning
- Generate context-aware content
- Perform tasks requiring deep understanding
- Adapt to new tasks without code changes

**Desired Outcome**: 
- AI-powered text analysis integrated into assessment compute (vongole)
- Support for multiple LLM providers (OpenAI, Anthropic, local)
- Cost tracking and budget enforcement
- Easy-to-use YAML configuration for LLM operations
- Generic infrastructure extractable from proven implementation
- lynguine access installs stay free of LangChain and provider clients

## Acceptance Criteria

- [ ] LLM integration supports multiple providers (OpenAI, Anthropic)
- [ ] Generic compute functions available: complete, chat, summarize, extract, classify
- [ ] Cost tracking and budget limits implemented
- [ ] Response caching reduces redundant API calls
- [ ] Retry logic with exponential backoff
- [ ] Configuration via YAML (no code changes needed)
- [ ] Optional dependencies (works without LLM libraries)
- [ ] Comprehensive tests (targeting 15+)
- [ ] Complete documentation with examples

## User Stories

**As a referia developer**, I want generic LLM integration in vongole so that I can add AI-powered review analysis without implementing LLM infrastructure myself.

**As an application developer**, I want provider abstraction so that I can switch between OpenAI, Anthropic, and local models without changing my application code.

**As a lamd maintainer**, I want cost tracking built into the assessment LLM helpers so that I can provide budget controls to my users without implementing cost management myself.

**As an integrator**, I want YAML-configurable LLM operations so that users can customize AI behavior without modifying Python code.

**As an application developer**, I want comprehensive documentation and examples so that I can quickly integrate LLM features into a vongole-based assessment application.

## Constraints

- Must remain optional (lynguine and vongole work without LLM dependencies)
- Generic LLM must not land on the lynguine access-only install path
- Must support multiple providers (no vendor lock-in)
- Must track costs to prevent budget overruns
- Must cache responses to reduce API calls
- Must provide clear error messages when dependencies missing
- Should extract generic components from referia (don't rebuild from scratch)

## Implementation Notes

**Extraction Strategy**:
- Extract proven infrastructure from referia CIP-0006 implementation
- Move generic components to vongole
- Leave domain-specific code (PDF review) in referia
- Keep the compute engine in lynguine, with no LLM provider stack
- Use a provider abstraction (referia `LLMManager` is the current shape)

**What to Extract**:
- LLMManager class (provider orchestration, caching, cost tracking)
- Generic compute functions
- Configuration schema
- Tests and documentation

**What Stays in Referia**:
- Domain-specific functions (PDF review)
- Review-specific prompts
- Assessment workflow integrations

**Tenet Alignment**:
- **Explicit Infrastructure**: All LLM calls are explicit in configuration
- **Flow-Based Processing**: LLM operations happen during compute phase

## Related

- CIP: [CIP-0004](../cip/cip0004.md) (Rejected 2026-12-26 — not lynguine work)
- Related Projects:
  - Referia CIP-0006: Complete LLM implementation (source for extraction)
  - Vongole `llm_*` helpers already exist; remaining work is vongole/referia
- Backlog Items:
  - Future: finish generic LLM extraction in vongole / referia, not lynguine

## Implementation Status

- [x] Not Started (lynguine)
- [ ] In Progress (owning repos: vongole / referia)
- [ ] Implemented
- [ ] Validated

## Progress Updates

### 2025-11-06

CIP-0004 proposed for LLM integration.

### 2025-12-21

CIP-0004 updated with extraction strategy:
- Referia has working LLM implementation (CIP-0006, status: implemented)
- 7 LLM compute functions operational
- 16 comprehensive tests (all passing)
- Cost tracking, caching, retry logic implemented
- Strategy shifted from building new to extracting proven code

### 2026-01-03

Requirement created. Status: Ready for implementation once CIP-0004 is accepted.

**Next Steps**:
1. Review and accept CIP-0004
2. Extract generic components from referia
3. Create lynguine LLM module
4. Port tests and documentation
5. Update referia to import from lynguine

### 2026-12-26

CIP-0004 rejected as lynguine work. Generic LLM belongs in vongole after Closed CIP-0007. This requirement stays Ready for the owning repos (vongole / referia). Lynguine keeps the compute engine only.

