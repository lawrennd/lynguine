"""CIP-0041: packages load submodules on demand and keep their public names."""

import subprocess
import sys

import pytest

HEAVY = ("pandas", "numpy", "bs4", "bibtexparser", "lynguine.access.io")


def _run(code):
    """Run code in a fresh interpreter, where nothing is imported yet."""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.mark.parametrize(
    "module",
    ["lynguine", "lynguine.config.interface", "lynguine.config.context", "lynguine.access.paths"],
)
def test_light_imports_do_not_load_heavy_modules(module):
    code = f"import sys, {module}; print([m for m in {HEAVY!r} if m in sys.modules])"
    assert _run(code) == "[]"


@pytest.mark.parametrize(
    "path",
    [
        "access.io",
        "access.io_types",
        "access.paths",
        "access.yaml_load",
        "config.context",
        "config.interface",
        "log",
        "security.credentials",
        "util.dataframe",
        "util.files",
        "util.html",
        "util.misc",
        "util.talk",
        "util.tex",
        "util.yaml",
    ],
)
def test_bare_import_still_reaches_submodules(path):
    assert _run(f"import lynguine; print(lynguine.{path}.__name__)") == f"lynguine.{path}"


def test_top_level_aliases_are_the_submodules():
    code = (
        "import importlib, lynguine as ln\n"
        "for name, pkg in [('yaml', 'util'), ('talk', 'util'), ('tex', 'util'), ('misc', 'util'),\n"
        "                  ('files', 'util'), ('html', 'util'), ('context', 'config'),\n"
        "                  ('interface', 'config'), ('io', 'access')]:\n"
        "    assert getattr(ln, name) is importlib.import_module(f'lynguine.{pkg}.{name}'), name\n"
    )
    _run(code)


def test_package_import_then_attribute():
    """referia uses ``from lynguine import access`` then ``access.io``."""
    assert _run("from lynguine import access; print(access.io.__name__)") == "lynguine.access.io"


def test_sibling_import_does_not_hide_lazy_names():
    """An explicit submodule import must not stop its siblings from loading."""
    assert _run("import lynguine.util.tex; print(lynguine.util.yaml.__name__)") == "lynguine.util.yaml"


def test_dir_lists_lazy_names_without_loading_them():
    code = "import sys, lynguine; assert {'io', 'util', 'yaml'} <= set(dir(lynguine)); print('pandas' in sys.modules)"
    assert _run(code) == "False"


def test_unknown_attribute_raises():
    import lynguine
    import lynguine.util

    for package in (lynguine, lynguine.util):
        assert not hasattr(package, "no_such_module")
        with pytest.raises(AttributeError, match="no_such_module"):
            package.no_such_module
