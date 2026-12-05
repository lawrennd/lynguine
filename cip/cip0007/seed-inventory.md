---
created: "2026-12-05"
last_updated: "2026-12-05"
related_cips: ["0007"]
status: draft
---

# CIP-0007 seed inventory (draft)

Phase 0 classification of compute names. **Provisional** — refine via backlog task `2026-10-18_inventory-referia-compute-for-vongole`.

Buckets:

| Bucket | Meaning |
|--------|---------|
| **lynguine** | Access-level / already in lynguine (or alias of one) |
| **vongole** | Assessment library — seed when vongole exists |
| **referia-(1)** | Review/study-domain; intermediate parallel admission; re-admit via vongole or drop at end state (2) |
| **retire / alias** | Duplicate, hack, or rename candidate |

Sources scanned 2026-12-05: `lynguine.assess.compute.Compute._compute_functions_list`, `referia.assess.compute.Compute._compute_functions_list` (primary `main`). Feature-branch-only names (e.g. `ppca_coverage_walk`) noted separately.

## lynguine (access / engine registry)

| name | notes |
|------|-------|
| render_liquid | access templates / indices |
| today | timestamps |
| document_segment | CIP-0013 |
| split_paragraph_units | CIP-0013-related; also re-registered in referia |
| audit_extract_anonymisation | CIP-0013-related |
| extract_references | CIP-0013 |
| extract_form_fields | CIP-0013 |
| extract_paper_frontmatter | CIP-0013 / paper pipeline |

## vongole (seed assessment)

### Numeric / compare

| name | notes |
|------|-------|
| add | interim referia numeric primitives |
| subtract | |
| multiply | |
| gte | |
| lte | |
| matmul | |
| dot | |
| max | |
| len | |
| sum | |
| next_integer | |

### Text / NLP

| name | notes |
|------|-------|
| word_count | |
| named_entities | spaCy optional |
| text_summarizer | |
| paragraph_split | |
| sentence_split | |
| return_longest | |
| return_shortest | |
| list_lengths | |
| comment_list | |
| map | |

### Files (assessment of content, not document→units)

| name | notes |
|------|-------|
| pdf_extract_text | assessment helper |
| file_from_re | |
| files_from_re | |

### Visualization payloads

| name | notes |
|------|-------|
| histogram | |

### Datetime / series helpers (assessment-shaped)

| name | notes |
|------|-------|
| fromisoformat | |
| strptime | |
| addmonth | |
| addyear | |
| convert_datetime | |
| convert_int | |
| convert_string | |
| convert_year_iso | |
| augmentcurrency | |
| augmentmonth | |
| augmentyear | |

### DataFrame / filter helpers

| name | notes |
|------|-------|
| ascending | |
| descending | |
| columncontains | |
| columnis | |
| remove_nan | |
| identity | candidate to retire if unused |
| current | |
| former | |
| recent | |
| onbool | |

### Generic LLM (CIP-0004 → vongole)

| name | notes |
|------|-------|
| llm_complete | |
| llm_summarise | |
| llm_extract | |
| llm_classify | |
| llm_chat | |
| llm_embed | |
| llm_embed_extraction_phrases | |

### Distance / geometry (assessment maths; optional extras)

| name | notes |
|------|-------|
| cosine_ground_cost | |
| emd_distance_matrix | `vongole[distance]` eventual extra |
| classical_mds | |
| permanova | |
| permdisp | |
| axis_correlates | |
| document_soft_topic_distributions | |
| topic_means_from_responsibilities | |

### Topic / VQ / grain fitters (stateless assess ops used by DODS)

| name | notes |
|------|-------|
| subject_vq_fit | |
| subject_grain_fit | |
| subject_grain_reset | |
| subject_grain_seed_fit | |
| subject_grain_propose_split | |
| subject_grain_confirm_split | |
| subject_grain_undo_split | |
| subject_grain_name_focus_topic | |
| subject_grain_ensure_seed_names | |

### Pipeline introspection (generic enough for vongole)

| name | notes |
|------|-------|
| named_store_status | store metadata for stages |
| pipeline_dag_figure | |
| pipeline_stage_params_md | |

## referia-(1) intermediate (re-admit or drop at end state 2)

| name | notes |
|------|-------|
| llm_pdf_review | review-domain LLM |
| llm_custom_query | review-domain LLM |
| pdf_extract_comments | review annotation UX |
| llm_extract_phrases | dialogue extract UX / prompts |
| llm_classify_grounds | dialogue Part B |
| stamp_dialogue_doc_ids | study wiring |
| segment_dialogue_units | study wiring (vs lynguine segmenters) |
| audit_unit_anonymisation | study-facing alias/variant of lynguine audit |
| run_document_distance_analysis | study orchestration |
| run_format_share_compare | study orchestration |
| run_basis_share_compare | study orchestration |
| run_question_type_stress | study orchestration |
| run_wordlist_floor | study orchestration |
| run_rebuild_speaker_turns | study orchestration |
| run_stories_follow_stories | study orchestration |
| run_analysis_multiverse | study orchestration |
| run_kind_reconstruction | study orchestration |
| run_basis_reconstruction | study orchestration |
| run_lens_reconstruction | study orchestration |
| most_recent_screen_shot | host/system convenience |
| get_url_file | download helper; confirm access vs assess |

## retire / alias

| name | notes |
|------|-------|
| liquid | likely alias / re-export of `render_liquid` — confirm and collapse |
| addsupervisor | known hack; retire or redesign |
| identity | keep only if YAML configs depend on it |

## Feature-branch only (not on referia `main` yet)

| name | branch / notes |
|------|----------------|
| ppca_coverage_walk | `feature/ppca-coverage-walk` — classify **vongole** when merged |

## Open classification questions

1. Are `subject_grain_*` / `subject_vq_fit` vongole-seed or referia-(1) until a generic “mixture fit” API exists?
2. Should `named_store_status` / pipeline figure helpers stay referia (viewer/pipeline chrome) rather than vongole?
3. Is `get_url_file` access-level (lynguine) despite living in referia today?

Draft answers for (1)–(2): treat fitters as **vongole** (stateless assess maths used by DODS); treat pipeline chrome as **vongole** only if multiple apps need them — else referia-(1). Confirm during inventory backlog completion.
