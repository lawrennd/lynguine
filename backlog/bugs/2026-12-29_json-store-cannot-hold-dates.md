---
id: "2026-12-29_json-store-cannot-hold-dates"
title: "Writing a table with dates as JSON fails and loses the existing file"
status: "In Progress"
priority: "High"
created: "2026-12-29"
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
- json
- data-loss
---

# Bug: Writing a table with dates as JSON fails and loses the existing file

## Description

`write_json` passes `df.to_dict('records')` to `write_json_file`, which calls `json.dump`
with no `default`. A cell that JSON has no type for raises `TypeError`. By then the file has
been emptied and partly written, so its previous contents are lost and it no longer loads.

Writing one column `m` over a file that held `[{"old": 1}]`:

| Cell | Result | File afterwards |
| --- | --- | --- |
| `pd.Timestamp` | `TypeError` | `[{"m": ` |
| `datetime.date` | `TypeError` | `[{"m": ` |
| `NaT` | `TypeError` | `[{"m": ` |
| numpy array | `TypeError` | `[{"m": ` |
| `NaN` | written | `[{"m": NaN}]`, which is not valid JSON |

Referia adds `_created` and `_modified` times to the fields that a reviewer edits. With
`output: {type: json}`, saving a review therefore fails. The page says "Save failed. See
server log.", and any earlier answers in the file are lost. Saving the same review as CSV
works.

## Acceptance Criteria

- [x] `write_json` writes tables with `Timestamp`, `datetime`, `date`, `NaT` and numpy array
      cells
- [x] Dates and times are written as ISO 8601 text, and a missing value as `null`, so the
      file is valid JSON
- [x] It is decided, and documented, whether reading the file back gives dates or text
- [x] A cell that still cannot be written raises an error that names the column, and the
      existing file is unchanged
- [x] `write_json_directory` behaves in the same way
- [x] Regression tests cover each row of the table above, and fail on the current code

## Implementation Notes

- `_json_cell_default` in the same file already converts numpy arrays and numbers, but only
  the Parquet writer uses it. It could be extended with dates and used here too.
- `json.dump` never calls `default` for a float, so `NaN` needs replacing beforehand.
  `_is_missing_cell` recognises missing values. Passing `allow_nan=False` would catch any
  that are left.
- Keeping the existing file when a write fails is covered for every writer by
  `2026-12-27_interrupted-write-truncates-store`. Building the JSON text before opening the
  file would be enough for this case.

## Related

- Backlog: `2026-12-27_interrupted-write-truncates-store`
- Code: `lynguine/access/_tabular.py` (`write_json`, `write_json_file`,
  `_json_cell_default`)

## Progress Updates

### 2026-12-29

Task created with Proposed status. Found when saving a referia review with JSON output, and
reproduced on `main` with `write_json` alone.

### 2027-01-01

Fixed on the branch `fix/json-dates`, which starts from `fix/interrupted-writes`.
`write_json_file` prepares the data with `_json_ready`, so directories of JSON files
are covered too.

- **Decision:** dates are read back as ISO 8601 text. JSON has no type for them, and
  guessing could change ordinary text. A column declared as `date` or `datetime`
  under `dtypes:` is still converted on load. This is in `store_loading.rst`.
- A column declared as `date` is written without a time, as in YAML.
- Infinite numbers are now refused, with the column named. They were written as
  `Infinity`, which is not valid JSON.
- Saving a referia review with JSON output failed before the change and works after it.
