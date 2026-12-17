from datetime import date

import pytest
from fastapi.testclient import TestClient

from garmin_dashboard.api import deps
from garmin_dashboard.app import create_app
from garmin_dashboard.config import Settings
from tests.clock import NOW, TODAY


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(data_dir=tmp_path)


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


@pytest.fixture
def pinned_today(app) -> date:
    """Pin the request clock (deps.now) to tests.clock.NOW; returns its date."""
    app.dependency_overrides[deps.now] = lambda: NOW
    return TODAY
