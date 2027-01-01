"""Pytest hooks for lynguine tests."""

import os

import pandas as pd

# Keep the tests, and any process they start, away from the real OS credential store.
# Otherwise macOS can ask for permission, and the tests wait until someone answers.
os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"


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
    """Run spawn-sensitive tests before the rest of the suite.

    On macOS, ``subprocess.Popen`` / fork after a long pytest process (numpy,
    pandas, and other extension modules loaded) can SIGSEGV in
    ``_execute_child``. The import checks and server-mode HTTP servers
    spawn children, so they need to run while the process can still fork.
    Linux CI is unaffected; this only changes order.
    """
    early_items = []
    server_items = []
    other_items = []
    for item in items:
        if item.name == "test_importing_io_does_not_load_mimesis" or "test_cip0041_lazy_imports" in item.nodeid:
            early_items.append(item)
        elif "test_server_mode" in item.nodeid:
            server_items.append(item)
        else:
            other_items.append(item)
    items[:] = early_items + server_items + other_items
