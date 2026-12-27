"""Secrets are hidden, and messages are not lost, in secure logging.

The keys and passwords here are made up.

Backlog: 2026-12-28_secure-logging-leaks-and-drops-messages.
"""

import io
import logging

import pytest

from lynguine.security.secure_logging import (
    SanitizingFormatter,
    SecureExceptionHandler,
    SecureLogger,
    secure_repr,
)

KEY_BODY = "FAKE" * 20


@pytest.fixture
def output():
    """Return a secure logger and the text it writes, with logging errors raised."""
    stream = io.StringIO()
    name = "lynguine.tests.redaction"
    logger = logging.getLogger(name)
    logger.handlers = [logging.StreamHandler(stream)]
    logger.propagate = False

    def fail(record):
        raise AssertionError(f"message lost: {record.msg!r}")

    logger.handlers[0].handleError = fail
    yield SecureLogger(name), stream
    logger.handlers = []


@pytest.mark.parametrize("kind", ["", "RSA ", "EC ", "ENCRYPTED "])
def test_private_keys_are_hidden(kind):
    text = (
        f"before -----BEGIN {kind}PRIVATE KEY-----\n{KEY_BODY}\n"
        f"-----END {kind}PRIVATE KEY----- after"
    )
    expected = "before ***PRIVATE_KEY*** after"
    assert SanitizingFormatter().sanitize(text) == expected
    assert SecureExceptionHandler().sanitize_text(text) == expected


@pytest.mark.parametrize(
    "message, arg, expected",
    [
        ("status %d", 200, "status 200"),
        ("took %.2f", 1.5, "took 1.50"),
        ("name %s", "report", "name report"),
        ("found %s", ["password=hunter2hunter2"], "***PASSWORD***"),
    ],
)
def test_arguments_are_logged_and_hidden(output, message, arg, expected):
    secure_logger, stream = output
    secure_logger.info(message, arg)
    assert expected in stream.getvalue()
    assert "hunter2" not in stream.getvalue()


@pytest.mark.parametrize("args", [(), ("report",)])
def test_exception_traceback_may_contain_a_percent_sign(output, args):
    secure_logger, stream = output
    try:
        raise ValueError("50% off, password=hunter2hunter2")
    except ValueError:
        secure_logger.exception("failed" + " for %s" * len(args), *args)
    text = stream.getvalue()
    assert "ValueError: 50% off" in text
    assert "hunter2" not in text


@pytest.mark.parametrize(
    "value",
    [
        ["password=hunter2hunter2"],
        {"note": "password=hunter2hunter2"},
        ValueError("password=hunter2hunter2"),
        "password=hunter2hunter2",
    ],
)
def test_secure_repr_hides_passwords_in_any_object(value):
    assert "hunter2" not in secure_repr(value)
    assert "***PASSWORD***" in secure_repr(value)


def test_credential_times_compare_with_stored_ones():
    from datetime import datetime, timedelta, timezone

    from lynguine.security._clock import utc_now

    now = utc_now()
    # Stored times carry no time zone, and must stay comparable.
    assert datetime.fromisoformat("2023-12-15T14:30:22") < now
    assert abs(now.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)) < timedelta(minutes=1)
