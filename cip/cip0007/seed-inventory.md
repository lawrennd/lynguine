---
created: "2026-12-05"
last_updated: "2026-12-05"
related_cips: ["0007"]
related_backlog: ["2026-10-18_inventory-referia-compute-for-vongole"]
status: signed-off
---

# CIP-0007 seed inventory

Phase 0 classification of compute names. **Signed off 2026-12-05** for seeding and restricted-mode planning. Revisit only when registry contents change.

Buckets:

| Bucket | Meaning |
|--------|---------|
| **lynguine** | Access-level / already in lynguine (or alias of one) |
| **vongole** | Assessment library — seed when vongole admission exists |
| **referia-(1)** | Review/study-domain; intermediate parallel admission; re-admit via vongole or drop at end state (2) |
| **retire / alias** | Duplicate, hack, or rename candidate |

Sources scanned 2026-12-05: `lynguine.assess.compute.Compute` registry (`"name"` entries) and `referia.assess.compute` registry (97 names). Completeness check: every referia `"name"` appears below; lynguine access set listed explicitly. Feature-branch-only names noted separately. `bar_plot` is imported in referia but **not registered** — out of inventory until registered.

## lynguine (access / engine registry)

| name | notes |
|------|-------|
| render_liquid | access templates / indices |
| today | timestamps |
| document_segment | CIP-0013 |
| split_paragraph_units | CIP-0013-related; also re-registered in referia — lynguine wins under restricted mode |
| audit_extract_anonymisation | CIP-0013-related |
| extract_references | CIP-0013 |
| extract_form_fields | CIP-0013 |
| extract_paper_frontmatter | CIP-0013 / paper pipeline |

### Rebucketed to lynguine (access / type / read-io)

Signed off from verification open question 5 and inventory Q3: these are access-shaped despite living in referia today. Promote to lynguine access registry during Phase 1/2 prep (not vongole seeds).

| name | notes |
|------|-------|
| liquid | alias of `render_liquid` — collapse on promote |
| file_from_re | read-io path helper |
| files_from_re | read-io path helper |
| get_url_file | download / fetch helper → access |
| fromisoformat | type conversion |
| strptime | type conversion |
| convert_datetime | type conversion |
| convert_int | type conversion |
| convert_string | type conversion |
| convert_year_iso | type conversion |
| pdf_extract_text | treat as access document text extraction unless assessment-only use is documented at seed time |

## vongole (seed assessment)

### Numeric / compare

| name | notes |
|------|-------|
| add | |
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
| named_entities | spaCy → `vongole[nlp]` |
| text_summarizer | |
| paragraph_split | |
| sentence_split | |
| return_longest | |
| return_shortest | |
| list_lengths | |
| comment_list | |
| map | |

### Visualization payloads

| name | notes |
|------|-------|
| histogram | `vongole[viz]` eventual |

### Datetime / series helpers (assessment-shaped)

| name | notes |
|------|-------|
| addmonth | |
| addyear | |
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
| current | |
| former | |
| recent | |
| onbool | |

### Generic LLM (CIP-0004 → vongole)

| name | notes |
|------|-------|
| llm_complete | `vongole[llm]` |
| llm_summarise | |
| llm_extract | |
| llm_classify | |
| llm_chat | |
| llm_embed | |
| llm_embed_extraction_phrases | |

### Distance / geometry

| name | notes |
|------|-------|
| cosine_ground_cost | |
| emd_distance_matrix | `vongole[distance]` |
| classical_mds | |
| permanova | |
| permdisp | |
| axis_correlates | |
| document_soft_topic_distributions | |
| topic_means_from_responsibilities | |

### Topic / VQ / grain fitters (stateless assess ops used by DODS)

**Signed off**: remain **vongole** seeds (inventory Q1).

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

### Pipeline introspection

**Signed off**: keep as **vongole** seeds so multiple apps / harness can call them (inventory Q2). If they stay UI-chrome-only later, move to referia-(1) in a follow-up inventory revision.

| name | notes |
|------|-------|
| named_store_status | |
| pipeline_dag_figure | |
| pipeline_stage_params_md | |

## referia-(1) intermediate (re-admit or drop at end state 2)

| name | notes |
|------|-------|
| llm_pdf_review | review-domain LLM |
| llm_custom_query | review-domain LLM |
| pdf_extract_comments | review annotation UX |
| llm_extract_phrases | dialogue extract UX |
| llm_classify_grounds | dialogue Part B |
| stamp_dialogue_doc_ids | study wiring |
| segment_dialogue_units | study wiring |
| audit_unit_anonymisation | study-facing variant of lynguine audit |
| run_document_distance_analysis | study orchestration → prefer YAML/DODS composition at (2) |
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

## retire / alias

| name | notes |
|------|-------|
| liquid | collapse into `render_liquid` (also listed under lynguine rebucket) |
| addsupervisor | known hack; retire or redesign before restricted sole mode |
| identity | retire unless YAML configs still depend on it — confirm at seed time |

## Feature-branch only (not on referia `main` yet)

| name | branch / notes |
|------|----------------|
| ppca_coverage_walk | `feature/ppca-coverage-walk` — classify **vongole** when merged |

## Unregistered (not in seed table)

| symbol | notes |
|--------|-------|
| bar_plot | imported in referia compute module; not in `_compute_functions_list` |

## Classification decisions (closed)

1. **`subject_grain_*` / `subject_vq_fit`**: **vongole** seeds.  
2. **`named_store_status` / pipeline helpers**: **vongole** seeds initially.  
3. **`get_url_file` and converters / `file*_from_re` / `pdf_extract_text`**: **lynguine** access (rebucket); not vongole seeds.  
4. **Composites (`run_*`)**: remain referia-(1); prefer DODS/YAML composition at end state (2) rather than opaque single registrations (verification Q4).

## Sign-off

**2026-12-05**: Inventory completeness verified against referia `main` registry (97 names) + lynguine access names. Open questions closed as above. Ready for Phase 2c seed migration.
