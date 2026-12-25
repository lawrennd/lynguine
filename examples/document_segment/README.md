# `document_segment` example (CIP-0013)

Worked interface YAML for a pub-dialogue-shaped pipeline: a metadata table of
PDF filenames, row-local `document_segment`, then CIP-0014 `output.explode`
to one row per unit.

Design and API: [CIP-0013](../../cip/cip0013.md). Explode grain:
[explode / pack](../../docs/getting_started/explode_pack.rst).

Scan-like PDFs are detected. OCR and `pdf_directory` sugar stay follow-on
work for CIP-0013.

## Run

Needs the optional documents extra (`pymupdf`):

```bash
pip install 'lynguine[documents]'
cd examples/document_segment
python run_example.py
```

The runner writes synthetic PDFs under `data/` (gitignored), then executes
the flows below. `root: data` is resolved against the process working
directory, so run from this folder.

A spreadsheet catalog uses the same columns as `metadata.yml`. CIP-0013
sketches that as Excel:

```yaml
input:
  type: excel
  filename: data/tech_metadata.xlsx
  index: filename
```

This example uses `type: yaml` so it runs without an extra Excel dependency.

## Default flow: `strategy: auto`, chrome filters off

`_lynguine.yml` is the parity path. Nested `compute:` under `input:` runs
during `from_flow`, so each metadata row is segmented while the table
loads. A top-level `compute:` list is the assess pipeline and runs when
you call `compute.run_all` after load.

`strategy: auto` lets the recogniser choose a registered strategy (the
synthetic reports resolve to `pub_dialogue.v1` and record
`recogniser_score` / `recogniser_rationale` on each unit). Chrome filters
default off, matching the original pub-dialogue chunker.

Compute stores a **list of unit dicts** on each metadata row (`field: units`).
`output.explode` is the declared grain change to one row per unit.

## Strategy override

`override.yml` sets `strategy: pub_dialogue.v1`. Use an explicit id when
you already know the corpus layout, or when you want to bypass recogniser
ranking.

## Chrome filters: parity default vs filtered

`filtered.yml` sets `filter_chrome: true`. That turns on:

- `drop_duplicate_footers`
- `strip_running_headers`
- `skip_toc`

Each flag can also be set on its own. Leave them unset (or `filter_chrome:
false`) when you need legacy parity with unfiltered pub-dialogue chunks.
The chrome fixture in this example has a TOC page and repeating footers, so
the filtered run should emit fewer unit rows than the parity run.

## Scan detection

`scan.yml` points at a blank PDF. With `on_sparse_text: error` (the default)
`document_segment` raises `SparseTextLayerError` and names that OCR is out of
scope for CIP-0013 v1. `warn` logs the same condition and yields no units;
`empty` yields no units without raising.

## Follow-on corpora

The same compute shape applies to later app wiring; those corpora keep their
own loaders until they choose to delegate:

- **dialogue-formats** — DOCX transcripts; strategies `docx_chatbot.v1` /
  `docx_workshop.v1` (`reader: docx`).
- **mlresearch / PMLR** — in-paper reference lists; `extract_references` or
  `document_segment` with `aspect: references`.
