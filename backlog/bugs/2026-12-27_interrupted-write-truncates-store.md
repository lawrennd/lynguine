---
id: "2026-12-27_interrupted-write-truncates-store"
title: "An interrupted write leaves a store empty and loses its previous contents"
status: "In Progress"
priority: "High"
created: "2026-12-27"
last_updated: "2027-01-01"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- access
- io
- yaml
- data-loss
---

# Bug: An interrupted write leaves a store empty and loses its previous contents

## Description

The store writers open the destination file itself for writing. Opening with
mode `'w'` empties the file straight away, before any new content is written.
If the process is interrupted or the dump raises before it finishes, the
previous contents are gone and the file is empty or partly written.

`write_yaml_file` in `lynguine/access/_yaml_markdown.py` does this through
`open_text_store`:

```python
with _facade().open_text_store(filename, 'w', ...) as stream:
    _facade().yaml.dump(writedata, stream, ...)
```

To reproduce, write a small YAML store, then call `write_yaml_file` on it again
with `yaml.dump` patched to raise `KeyboardInterrupt`. The file goes from
10 bytes to 0.

This was found in `dods-anthropic-interviews`. A `referia run` of `07_linked`
rewrites its YAML cache after each batch. Ctrl-C arrived during one of those
writes, 2,960 rows into a 4,733-row run. The log shows `Saving data for flow
type 'cache'` with no matching `Saved data`, and `_linked_cache.yml` was left at
0 bytes. The completed rows had no other copy, so their LLM calls have to be
paid for again.

The empty file also blocks a restart, with or without `--refresh`. Loading it
raises `ValueError: YAML file ... must contain a mapping or a sequence of
mappings for tabular load; got NoneType`. The file has to be moved away by hand.

The exposure grows with the store: each batch rewrites the whole file, and the
last completed save in that run took about five seconds.

## Acceptance Criteria

- [x] When `write_yaml_file` is interrupted by `KeyboardInterrupt` or fails with
      an exception part way, the existing file is unchanged and still loads
- [x] The same holds for the gzip YAML, JSON, CSV, Parquet, Excel and markdown
      writers
- [x] An interrupted first write leaves no file at the destination
- [x] No temporary file is left behind after a success, an exception or a
      `KeyboardInterrupt`
- [x] An existing file keeps its permissions, and a destination that is a
      symlink stays a symlink
- [x] Regression tests interrupt a write and fail on the current code
- [x] Existing I/O tests still pass

## Implementation Notes

Write to a temporary file in the same directory, then `os.replace` it onto the
destination once the write has completed. `lynguine/access/download.py` already
does this with a `.part` file. One shared helper would avoid repeating it in
each writer.

`open_text_store` covers YAML and JSON, plain and gzipped. The CSV and Parquet
writers in `_tabular.py` and the markdown writers in `_yaml_markdown.py` open
their destinations separately. Check how the Excel writer opens its file.

- Choose the codec from the destination name, not the temporary name, so that
  `.yml.gz` is still compressed.
- `write_yaml_file` catches `yaml.YAMLError` and only logs a warning. With a
  replace step, a caught error must not go on to replace the good file with a
  partial one.
- Test on a synced folder such as OneDrive, where a replace can behave
  differently.

This does not protect against two processes writing the same store. Locking is
part of referia CIP-0037.

Whether an empty YAML store should load as an empty table is a separate
question. The current error is at least visible.

## Related

- referia CIP-0037, step 4, and its task
  `backlog/infrastructure/2026-12-26_cip0037-safe-store-writes.md`, which notes
  that the atomic write probably belongs in lynguine's writers
- Code: `lynguine/access/_yaml_markdown.py` (`open_text_store`,
  `write_yaml_file`), `lynguine/access/_tabular.py`
- Existing pattern: `lynguine/access/download.py`

## Progress Updates

### 2026-12-27

Task created with Proposed status after an interrupted `referia run` emptied a
stage cache. Reproduced with a patched `yaml.dump`.

### 2027-01-01

Fixed on the branch `fix/interrupted-writes`. `replace_when_complete` in
`lynguine/access/_safe_write.py` gives each writer a temporary file in the same
directory, and moves it into place when the write has finished. The BibTeX and
letter writers had the same fault and use it too.

- `write_yaml_file` still logs a YAML error instead of raising it, but now keeps
  the previous file and says that nothing was saved.
- A file in a directory where nothing can be created is still written directly,
  with a warning, as it was before.
- A process ended by SIGTERM or SIGKILL keeps the store intact, but leaves a
  hidden `.lynguine-*.part` file beside it, which can be deleted.
- Eight tests of the writers asserted that the destination itself was opened.
  They now write real files and check the contents.

Not tested on a synced folder such as OneDrive. The flow registry and the
credential files are not stores, and still write in place.
