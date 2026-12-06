"""Safety gate for the legacy live integration suite.

These tests exercise configured Clerk, MongoDB, AI, and object-storage services.
They are never collected by the default pytest command and are skipped even when
their directory is targeted unless the operator explicitly opts in.
"""

import os

import pytest


def pytest_ignore_collect(collection_path, config):
    if os.environ.get("RUN_LIVE_INTEGRATION") == "1":
        return False
    return collection_path.suffix == ".py" and collection_path.name not in {"conftest.py", "test_live_suite_disabled.py"}


def pytest_collection_modifyitems(items):
    if os.environ.get("RUN_LIVE_INTEGRATION") == "1":
        return
    skip_live = pytest.mark.skip(reason="Live integration tests require RUN_LIVE_INTEGRATION=1 and an approved staging environment")
    for item in items:
        item.add_marker(skip_live)
        item.add_marker(pytest.mark.live_integration)