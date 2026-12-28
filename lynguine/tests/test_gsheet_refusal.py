"""A refused Google Sheets credential does not fall back to the configuration.

Backlog: 2026-12-28_gsheet-refusal-falls-back.
"""

import pytest

import lynguine.access.io as io
from lynguine.security import (
    AccessDeniedError,
    AccessPolicy,
    AuditLogger,
    CredentialAccessController,
    CredentialManager,
    RateLimitError,
    RateLimiter,
)

DETAILS = {"credential": "google_sheets_oauth"}
IN_CONFIGURATION = {"key": "in-configuration"}


@pytest.fixture(params=["google_oauth", "gspread_pandas"])
def controller(request, monkeypatch, tmp_path):
    """A real controller, with plain-text credentials in the configuration."""
    controller = CredentialAccessController(
        audit_logger=AuditLogger(log_path=str(tmp_path / "audit.log"))
    )
    monkeypatch.setattr(io, "ctxt", {request.param: IN_CONFIGURATION})
    monkeypatch.setattr(io, "get_access_controller", lambda: controller)
    monkeypatch.setattr(io, "get_credential_manager", lambda: CredentialManager())
    return controller


def test_refused_request_stops(controller):
    controller.access_policy = AccessPolicy()
    controller.access_policy.add_rule("other", user_pattern="admin")
    with pytest.raises(AccessDeniedError, match="Access denied"):
        io._get_google_sheets_config(DETAILS)


def test_rate_limited_request_stops(controller):
    controller.rate_limiter = RateLimiter(max_requests=1)
    assert io._get_google_sheets_config(DETAILS) == IN_CONFIGURATION
    with pytest.raises(RateLimitError, match="Rate limit exceeded"):
        io._get_google_sheets_config(DETAILS)


def test_missing_credential_still_falls_back(controller):
    assert io._get_google_sheets_config(DETAILS) == IN_CONFIGURATION
