"""Dates for compute functions."""

import datetime


def today(format: str = "%Y-%m-%d") -> str:
    """Return the current local date, or anything else that ``strftime`` can give.

    The clock is read on each call.
    """
    return datetime.datetime.now().strftime(format)
