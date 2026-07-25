from fastapi.testclient import TestClient

import garmin_dashboard.app
from garmin_dashboard.app import create_app
from garmin_dashboard.config import Settings


def test_unknown_api_path_returns_404_not_the_spa(client):
    assert client.get("/api/nope").status_code == 404


def test_openapi_schema_is_available(client):
    assert client.get("/openapi.json").status_code == 200


def test_health_endpoint_reports_ok(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"


def test_spa_serves_index_and_guards_api_paths(tmp_path, monkeypatch):
    """A catch-all that swallows /api paths turns API errors into silent HTML 200s.

    This test verifies two halves of the SPA handler contract:
    1. Unknown non-API paths (e.g. /dashboard) return 200 with index.html content.
    2. Unknown /api/* paths return 404, not HTML.

    The monkeypatch replaces FRONTEND_DIST before create_app() reads it, so the
    static-file branch is exercised without a real frontend build.
    """
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>SPA_MARKER</html>")

    monkeypatch.setattr(garmin_dashboard.app, "FRONTEND_DIST", dist)

    data_dir = tmp_path / "data"
    spa_app = create_app(Settings(data_dir=data_dir))

    with TestClient(spa_app) as tc:
        resp = tc.get("/dashboard")
        assert resp.status_code == 200
        assert "SPA_MARKER" in resp.text

        assert tc.get("/api/nope").status_code == 404
