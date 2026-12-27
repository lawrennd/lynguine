"""Access rules restrict who may use a credential.

Backlog: 2026-12-28_access-rules-cannot-restrict.
"""

from pathlib import Path

import pytest

from lynguine.security import (
    AccessDeniedError,
    AccessLevel,
    AccessPolicy,
    AuditLogger,
    CredentialAccessController,
)

OPERATIONS = [AccessLevel.READ, AccessLevel.WRITE, AccessLevel.DELETE, AccessLevel.ADMIN]


@pytest.fixture
def policy():
    """The policy from the user guide."""
    policy = AccessPolicy()
    policy.add_rule(
        credential_pattern="dev_*",
        user_pattern="developer",
        access_level=AccessLevel.READ,
    )
    policy.add_rule(
        credential_pattern="prod_*",
        user_pattern="admin",
        access_level=AccessLevel.ADMIN,
    )
    return policy


@pytest.mark.parametrize("operation", OPERATIONS)
def test_policy_without_rules_allows_everything(operation):
    policy = AccessPolicy()
    assert policy.default_access_level is AccessLevel.ADMIN
    assert policy.check_access("prod_database", operation, user="anyone")


@pytest.mark.parametrize(
    "key, user, highest",
    [
        ("dev_database", "developer", AccessLevel.READ),
        ("prod_database", "admin", AccessLevel.ADMIN),
        ("prod_database", "developer", AccessLevel.NONE),
        ("dev_database", "admin", AccessLevel.NONE),
        ("other", "anyone", AccessLevel.NONE),
    ],
)
def test_rules_limit_access_to_what_they_grant(policy, key, user, highest):
    for operation in OPERATIONS:
        allowed = operation.value <= highest.value
        assert policy.check_access(key, operation, user=user) is allowed, operation


def test_rule_for_one_context_does_not_grant_another():
    policy = AccessPolicy()
    policy.add_rule("prod_*", context_pattern="report", access_level=AccessLevel.READ)
    assert policy.check_access("prod_database", AccessLevel.READ, context="report")
    assert not policy.check_access("prod_database", AccessLevel.READ, context="other")


@pytest.mark.parametrize("set_first", [True, False])
def test_a_default_that_is_set_is_kept(set_first):
    policy = AccessPolicy()
    if set_first:
        policy.default_access_level = AccessLevel.READ
    policy.add_rule("prod_*", user_pattern="admin", access_level=AccessLevel.ADMIN)
    if not set_first:
        policy.default_access_level = AccessLevel.READ
    assert policy.default_access_level is AccessLevel.READ
    assert policy.check_access("prod_database", AccessLevel.READ, user="developer")
    assert not policy.check_access("prod_database", AccessLevel.WRITE, user="developer")


def test_restrictive_default_applies_without_rules():
    policy = AccessPolicy()
    policy.default_access_level = AccessLevel.NONE
    assert not policy.check_access("prod_database", AccessLevel.READ, user="anyone")


def test_controller_refuses_and_records_the_refusal(policy, tmp_path):
    controller = CredentialAccessController(
        audit_logger=AuditLogger(log_path=str(tmp_path / "audit.log"))
    )
    controller.access_policy = policy
    controller.authorize_access("prod_database", AccessLevel.READ, user="admin")
    with pytest.raises(AccessDeniedError):
        controller.authorize_access("prod_database", AccessLevel.READ, user="developer")
    events = controller.audit_logger.query_events(user="developer")
    assert [event["event_type"] for event in events] == ["access_denied"]


def test_user_guide_example_runs_and_refuses_the_developer(monkeypatch, tmp_path, capsys):
    guide = Path(__file__).parents[2] / "docs" / "security" / "USER_GUIDE.md"
    if not guide.exists():
        pytest.skip("The documentation is not in an installed package")
    section = guide.read_text().split("### Role-Based Access Control (RBAC)")[1]
    example = section.split("```python\n")[1].split("```")[0]
    controller = CredentialAccessController(
        audit_logger=AuditLogger(log_path=str(tmp_path / "audit.log"))
    )
    monkeypatch.setattr("lynguine.security.access_control._global_controller", controller)
    exec(compile(example, str(guide), "exec"), {})
    assert "Access denied" in capsys.readouterr().out
    controller.authorize_access("prod_database", AccessLevel.READ, user="admin")
    controller.authorize_access("dev_database", AccessLevel.READ, user="developer")
