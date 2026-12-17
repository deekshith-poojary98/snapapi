"""Pytest plugin: the ``snapapi_run`` fixture and the ``snapapi`` marker.

pysnapapi registers this plugin through the ``pytest11`` entry point, so pytest
loads it in every environment where the package is installed. Loading it only
registers the fixture and marker: SnapAPI itself is imported the first time
``snapapi_run`` is used. To turn it off for a project, add ``-p no:snapapi`` to
``addopts``.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "snapapi(path): run a SnapAPI .sapi suite via the snapapi_run fixture",
    )


@pytest.fixture
def snapapi_run():
    from snapapi.engine import Engine
    from snapapi.parser import TestParser
    from snapapi.variables import base_variables, resolve_env_file

    def _run(path, **engine_kwargs):
        suite = TestParser().parse(path)
        env_file = engine_kwargs.pop("env_file", None)
        if "variables" in engine_kwargs:
            variables = dict(engine_kwargs.pop("variables") or {})
        else:
            variables = base_variables(env_file=resolve_env_file(env_file, path))
        stream = engine_kwargs.pop("stream", io.StringIO())
        engine = Engine(suite, variables=variables, stream=stream, **engine_kwargs)
        result = engine.run()
        if not result.ok:
            failed = [item for item in result.tests if item.status == "failed"]
            details = "; ".join(f"{item.name}: {item.error}" for item in failed)
            details = details or result.error or "suite failed"
            pytest.fail(f"SnapAPI suite failed ({result.failed} failed): {details}")
        return result

    return _run


def pytest_runtest_setup(item):
    marker = item.get_closest_marker("snapapi")
    if marker is None or not marker.args:
        return
    path = marker.args[0]
    if "snapapi_run" not in item.fixturenames:
        return
    item.user_properties.append(("snapapi_path", str(Path(path))))


def __getattr__(name):
    # Kept for ``from snapapi.pytest_plugin import Engine`` without importing at load.
    if name in ("Engine", "SuiteResult"):
        from snapapi import engine

        return getattr(engine, name)
    raise AttributeError(name)


__all__ = ["Engine", "SuiteResult", "snapapi_run"]
