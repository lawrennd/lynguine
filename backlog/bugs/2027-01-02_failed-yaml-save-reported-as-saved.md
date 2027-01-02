---
id: "2027-01-02_failed-yaml-save-reported-as-saved"
title: "A YAML store that could not be written is reported as saved"
status: "Proposed"
priority: "High"
created: "2027-01-02"
last_updated: "2027-01-02"
category: "bugs"
related_cips: []
owner: "Neil Lawrence"
dependencies: []
tags:
- backlog
- yaml
- save
---

# Task: A YAML store that could not be written is reported as saved

## Description

If a value cannot be written as YAML, `write_yaml_file` logs a warning and returns as if it had
worked. `save_flows` then logs that the data are saved, and `referia run` prints `saved` for the
stage. Passing `write_yaml_file` a numpy boolean or number does this. A compute function returns
one easily, for example from `value >= limit`.

The log shows both lines:

```
WARNING Did not save "claims_tested.yml": ('cannot represent an object', np.False_)
INFO    Saved data for flow type 'output' to 'claims_tested.yml'
```

The file keeps its earlier contents, or is missing if there were none. Keeping the old file is
right, but an old store then looks like a new one, and later stages read it. A stage's checks find
a store that is missing, but not one that is out of date.

## Acceptance Criteria

- [ ] A store that cannot be written raises an error that names the file and the value
- [ ] The earlier file is still kept whole
- [ ] numpy booleans and numbers inside lists and mappings are written as plain values
- [ ] The same holds for JSON stores, where `write_json_file` catches the reading error
      `JSONDecodeError` and so never catches a writing error
- [ ] Tests cover each of these

## Implementation Notes

- `write_yaml_file` in `lynguine/access/_yaml_markdown.py` catches `YAMLError` and only warns.
- Check for callers that rely on the warning before raising.

## Progress Updates

### 2027-01-02

Task created. Found in a study whose compute returned a numpy boolean. The study now returns plain
values.
