"""Keep every test, and every process a test starts, away from a real hub."""

import os

import pytest

from robozium.hub import environment as env


@pytest.fixture(autouse=True)
def temporary_hub(tmp_path_factory, monkeypatch):
    root = tmp_path_factory.mktemp("hub") / "root"
    monkeypatch.setenv(env.HUB_ROOT, str(root))
    monkeypatch.setenv(env.TOOL_DATA_DIR, str(root / "tool-data"))


@pytest.fixture(autouse=True)
def saved_settings_stay_in_their_test():
    before = set(os.environ)
    yield
    for name in set(os.environ) - before:
        del os.environ[name]
