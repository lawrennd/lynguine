"""UTC time for credential records."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    """
    Return the current UTC time, without a time zone attached.

    Existing credential files and audit logs hold times in this form, and times with
    and without a time zone cannot be compared.

    :return: The current UTC time
    :rtype: datetime
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
