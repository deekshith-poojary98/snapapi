"""SnapAPI — a lightweight DSL for HTTP API testing."""

from snapapi.exceptions import ParseError, SnapAPIError
from snapapi.version import __version__

__all__ = ["Engine", "TestParser", "ParseError", "SnapAPIError", "__version__"]


def __getattr__(name):
    # Engine and TestParser load on first use, so importing the package (as the
    # auto-loaded pytest plugin does) does not pull in requests, colorama, etc.
    if name == "Engine":
        from snapapi.engine import Engine

        return Engine
    if name == "TestParser":
        from snapapi.parser import TestParser

        return TestParser
    raise AttributeError(f"module 'snapapi' has no attribute {name!r}")
