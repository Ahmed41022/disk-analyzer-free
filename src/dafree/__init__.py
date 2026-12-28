"""Python package for Disk Analyzer Free."""

import os
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING, cast

if sys.platform == "win32":
    _dll_directory_attribute = "add_dll_directory"
    _add_dll_directory = cast(
        Callable[[str], object],
        getattr(os, _dll_directory_attribute),
    )
    _python_dll_directory = _add_dll_directory(sys.base_prefix)
else:
    _python_dll_directory = None

if TYPE_CHECKING:
    from .api import __version__

__all__ = ["__version__"]


def __getattr__(name: str) -> str:
    """Load the native module only when the version is requested."""
    if name == "__version__":
        from .api import __version__ as version  # noqa: PLC0415 -- loaded on first use.

        return version
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
