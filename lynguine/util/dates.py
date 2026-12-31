"""The date of a run, and warnings about computes that read the clock (CIP-0044).

A compute function in lynguine should depend only on its input. A flow that needs the
date is given one by the application, as its ``run_date``. lynguine never fills it in.
"""

import datetime
import logging
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

import dateutil.parser

log = logging.getLogger(__name__)

RUN_DATE = "run_date"

_ADVICE = (
    "This will stop working in a later release. Give the run a date with run_date=..., "
    'and use the constant "run_date" in the flow.'
)


@dataclass(frozen=True)
class _Scope:
    run_date: datetime.date | None = None
    warned: set[str] = field(default_factory=set)


_SCOPE: ContextVar[_Scope | None] = ContextVar("lynguine_run", default=None)

# Used when nothing is loading or running, for example for a template on a page.
_WARNED: set[str] = set()


def check_run_date(run_date: datetime.date | None) -> datetime.date | None:
    """Return ``run_date``, or raise if it is not a date without a time."""
    if run_date is None:
        return None
    if isinstance(run_date, datetime.datetime) or not isinstance(
        run_date, datetime.date
    ):
        raise TypeError(
            "run_date must be a datetime.date, without a time, "
            f"not {type(run_date).__name__}"
        )
    return run_date


@contextmanager
def run_scope(run_date: datetime.date | None = None) -> Generator[None]:
    """Give ``run_date`` to every engine that is built inside the block.

    ``from_flow`` opens one, which is how the date reaches the engines that stores
    build. Open one yourself to call ``read_data`` directly. With no date, the block
    has that of the scope around it. New threads do not inherit a scope.
    """
    outer = _SCOPE.get()
    if check_run_date(run_date) is None and outer is not None:
        run_date = outer.run_date
    scope = _Scope(run_date) if outer is None else _Scope(run_date, outer.warned)
    token = _SCOPE.set(scope)
    try:
        yield
    finally:
        _SCOPE.reset(token)


def current_run_date() -> datetime.date | None:
    """The run date of the scope that is open, if there is one."""
    scope = _SCOPE.get()
    return None if scope is None else scope.run_date


def _warn_once(what: str) -> None:
    """Log a warning the first time in each run."""
    scope = _SCOPE.get()
    warned = _WARNED if scope is None else scope.warned
    if what not in warned:
        warned.add(what)
        log.warning("%s %s", what, _ADVICE)


def today_function(run_date: datetime.date | None) -> Callable[..., str]:
    """Make the compute function ``today``, which is being retired.

    It gives ``run_date`` or, with a warning, the time when it was made.
    """
    moment = datetime.datetime.now() if run_date is None else run_date

    def today(format: str = "%Y-%m-%d") -> str:
        if run_date is None:
            _warn_once('The compute function "today" read the clock.')
        return moment.strftime(format)

    return today


# Leap years that differ in every part of the date.
_DEFAULTS = (datetime.datetime(2000, 1, 1), datetime.datetime(2004, 2, 2))


def _needs_clock(value: str) -> bool:
    """Whether Liquid would use the clock to read ``value`` as a date."""
    if value.lower() in ("now", "today"):
        return True
    if not value or value.isdigit():
        return False
    found = []
    for default in _DEFAULTS:
        try:
            found.append(dateutil.parser.parse(value, default=default))
        except (ValueError, OverflowError):
            found.append(None)
    return found[0] != found[1]


def warn_if_clock_needed(value: object) -> None:
    """Warn if Liquid's ``date`` filter would read the clock for ``value``.

    The value is not logged, because it may be personal data.
    """
    if isinstance(value, str) and _needs_clock(value):
        _warn_once(
            'Liquid\'s "date" filter read the clock, for "now", "today" or a date '
            "with a part missing."
        )
