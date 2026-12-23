---
id: "2026-12-23_prompt-stdin-loops-on-eof"
title: "prompt_stdin loops forever when standard input is closed"
status: "Completed"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "bugs"
related_cips: ["0009"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- download
- prompt
- ci
---

# Bug: prompt_stdin loops forever when standard input is closed

## Description

`prompt_stdin` in `lynguine/util/misc.py` catches `EOFError`, prints "Please
try again" and loops. With no standard input, as in CI, a scheduled job or a
server, it never returns and prints continuously.

To reproduce:

```bash
python -c "from lynguine.util.misc import prompt_stdin; prompt_stdin('x')" < /dev/null
```

Any download that needs a licence confirmation can hit this.

## Acceptance Criteria

- [x] End of input stops the prompt and does not count as agreement
- [x] The error says how to authorise a download without a prompt (`overide_manual_authorize`)
- [x] A test covers closed standard input

## Implementation Notes

pods raises in this case, after printing how to set the override. Unrecognised
answers can still prompt again.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- CIP-0009: config-driven remote materialise

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

Fixed on branch `fix-data-resources-urls-and-prompt-eof`. `prompt_stdin` raises
`EOFError` when standard input is closed.
