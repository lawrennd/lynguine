---
id: "2026-12-22_review-stage1-bug-and-hygiene-fixes"
title: "Fix DataObject._locAccessor typo, retire code-tests.py, and redact HTTP server tracebacks by default"
status: "Completed"
priority: "High"
created: "2026-12-22"
last_updated: "2026-12-22"
category: "bugs"
related_cips:
- "cip0008"
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- security
- server
- hygiene
---

# Bug: DataObject accessor typo, legacy nose runner, and server HTTP tracebacks

## Description

Three concrete issues identified during external code review:

1. `lynguine.assess.data.DataObject.__init__` assigns `self.loc = self._locAccessor(self)`, while the inner class is named `_LocAccessor`. Direct instantiation of `DataObject` raises `AttributeError` (`CustomDataFrame` masks this by overriding `__init__` without calling `super().__init__()`).
2. `code-tests.py` imports the unmaintained `nose` runner (`nose.main(...)`), whereas CI and contributor documentation run `uv run pytest`. Nothing in the repository or workflows invokes `code-tests.py`.
3. `lynguine.server.LynguineHandler.send_error_response` unconditionally returns `'traceback': traceback.format_exc()` in JSON error responses, and `lynguine.server_session_handlers` calls `traceback.print_exc()` directly to stderr. `lynguine.client` only consumes `error_message`.

## Acceptance Criteria

- [x] `DataObject.__init__` instantiates `self._LocAccessor(self)` without raising `AttributeError`
- [x] Unit tests instantiate bare `DataObject` and verify `.at`, `.iloc`, and `.loc` exist and raise `NotImplementedError` on indexing
- [x] `code-tests.py` is removed from the repository
- [x] `LynguineHandler.send_error_response` omits `'traceback'` from HTTP JSON responses by default and logs sanitized tracebacks server-side via `SecureExceptionHandler`
- [x] `run_server(..., debug=True)` and `--debug` opt in to returning sanitized tracebacks in HTTP error responses for local debugging
- [x] `lynguine/server_session_handlers.py` no longer calls `traceback.print_exc()` directly
- [x] Unit tests cover both default (redacted) and `debug=True` server error payloads

## Implementation Notes

- Store `debug` on `LynguineHTTPServer` (with a module-level fallback so in-process tests constructing `object.__new__(LynguineHandler)` without a server instance continue to work).
- Reuse `SecureExceptionHandler` from `lynguine.security.secure_logging` so sensitive strings are scrubbed from `error_message`, server logs, and opt-in debug tracebacks.

## Related

- CIP: `0008`
- PRs: TBD
- Documentation: `lynguine/assess/data.py`, `lynguine/server.py`, `lynguine/server_session_handlers.py`

## Progress Updates

### 2026-12-22

Task created with `In Progress` status on branch `fix/review-stage1-bugs-and-hygiene`.

### 2026-12-22 (completed)

Fixed `DataObject._LocAccessor` initialisation, removed `code-tests.py`, and updated `LynguineHandler.send_error_response` to sanitize error payloads, log sanitized tracebacks server-side, and omit `traceback` from HTTP responses unless `debug=True` / `--debug` is set. Added unit tests in `test_assess_data.py` and `test_server_http_confinement.py` (all 129 tests passing).
