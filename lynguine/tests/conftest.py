"""Pytest hooks for lynguine tests."""

import os

import pandas as pd


def _enable_pandas_future_options():
    """Opt into pandas 3 defaults when ``LYNGUINE_PANDAS_FUTURE=1``.

    Used by the CIP-0023 forward-compat CI job on pandas 2.3. pandas 3
    already uses these defaults, so missing options are ignored.
    """
    if os.environ.get("LYNGUINE_PANDAS_FUTURE") != "1":
        return
    for key in ("future.infer_string", "mode.copy_on_write"):
        try:
            pd.set_option(key, True)
        except Exception:
            pass


_enable_pandas_future_options()


def pytest_collection_modifyitems(config, items):
    """Run server-mode tests before the rest of the suite.

    On macOS, ``subprocess.Popen`` / fork after a long pytest process (numpy,
    pandas, and other extension modules loaded) can SIGSEGV in
    ``_execute_child``. Server-mode tests start HTTP servers that way, so they
    need to run while the process can still spawn children. Linux CI is
    unaffected; this only changes order.
    """
    server_items = []
    other_items = []
    for item in items:
        if "test_server_mode" in item.nodeid:
            server_items.append(item)
        else:
            other_items.append(item)
    items[:] = server_items + other_items
