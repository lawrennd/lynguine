"""Lazy submodule access for lynguine packages (CIP-0041, PEP 562)."""

import importlib
import sys


def attach(package, submodules):
    """
    Build ``__getattr__`` and ``__dir__`` for a package that loads on demand.

    A submodule is imported the first time it is read as an attribute, then
    cached on the package. Import errors raised by the submodule itself are
    not caught, so a missing dependency is reported as such.

    :param package: The ``__name__`` of the package.
    :type package: str
    :param submodules: Attribute names mapped to absolute module names.
    :type submodules: dict[str, str]
    :return: The ``__getattr__`` and ``__dir__`` functions for the package.
    :rtype: tuple
    """

    def __getattr__(name):
        if name not in submodules:
            raise AttributeError(f"module {package!r} has no attribute {name!r}")
        module = importlib.import_module(submodules[name])
        setattr(sys.modules[package], name, module)
        return module

    def __dir__():
        return sorted(set(vars(sys.modules[package])) | set(submodules))

    return __getattr__, __dir__
