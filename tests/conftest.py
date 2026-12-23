from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from garmin_dashboard.api import deps
from garmin_dashboard.api import sync as sync_api
from garmin_dashboard.app import create_app
from garmin_dashboard.config import Settings
from tests.clock import NOW, TODAY


@pytest.fixture
def settings(tmp_path) -> Settings:
    # Open, unlike the default: most tests create accounts to test something
    # else. tests/test_family.py covers invite-only.
    return Settings(data_dir=tmp_path, allow_registration=True)


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def conn(app):
    return app.state.conn


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


class HeldThreads:
    """Stands in for the threads syncs run in. Nothing runs until run() is
    called, so a test can look at the moment in between."""

    def __init__(self):
        self.started = []

    def thread(self, target, args, daemon):
        assert daemon, "a sync must not keep the server from stopping"
        return SimpleNamespace(start=lambda: self.started.append((target, args)))

    def run(self) -> None:
        while self.started:
            target, args = self.started.pop(0)
            target(*args)


@pytest.fixture
def held_syncs(monkeypatch) -> HeldThreads:
    held = HeldThreads()
    monkeypatch.setattr(sync_api, "Thread", held.thread)
    return held


@pytest.fixture
def pinned_today(app) -> date:
    """Pin the request clock (deps.now) to tests.clock.NOW; returns its date."""
    app.dependency_overrides[deps.now] = lambda: NOW
    return TODAY
