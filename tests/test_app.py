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


def test_frontend_dist_falls_back_to_the_working_directory(tmp_path, monkeypatch):
    """The Docker image installs the package into site-packages, so the build
    is not beside the package — it sits under the working directory.

    Without this fallback the image serves 404 for every non-API path: the API
    works, the dashboard never loads, and no other test notices because they all
    monkeypatch FRONTEND_DIST directly.
    """
    monkeypatch.setattr(
        garmin_dashboard.app,
        "_PACKAGE_DIST",
        tmp_path / "site-packages" / "frontend" / "dist",
    )
    dist = tmp_path / "app" / "frontend" / "dist"
    dist.mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "app")

    assert garmin_dashboard.app._find_frontend_dist() == dist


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


def test_app_starts_while_frontend_dist_is_half_built(settings, tmp_path, monkeypatch):
    """`vite build` empties dist/ before writing assets/; an app (or test)
    created in that window must not crash on the missing assets directory."""
    dist = tmp_path / "dist"
    dist.mkdir()
    monkeypatch.setattr(garmin_dashboard.app, "FRONTEND_DIST", dist)
    client = TestClient(create_app(settings))
    assert client.get("/api/setup/status").status_code == 200


def test_app_skips_the_spa_while_index_html_is_not_yet_written(
    settings, tmp_path, monkeypatch
):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    monkeypatch.setattr(garmin_dashboard.app, "FRONTEND_DIST", dist)
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 404


def test_spa_answers_503_if_index_html_vanishes_after_startup(
    settings, tmp_path, monkeypatch
):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html></html>")
    monkeypatch.setattr(garmin_dashboard.app, "FRONTEND_DIST", dist)
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    (dist / "index.html").unlink()
    assert client.get("/").status_code == 503


def test_spa_serves_root_static_files_but_not_outside_dist(tmp_path, monkeypatch):
    """Vite copies public/ (icons, the web app manifest) to the root of dist/;
    those must be served as files, not swallowed by the SPA fallback."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>SPA_MARKER</html>")
    (dist / "manifest.webmanifest").write_text('{"start_url": "/"}')
    (tmp_path / "secret.txt").write_text("SECRET")
    monkeypatch.setattr(garmin_dashboard.app, "FRONTEND_DIST", dist)

    with TestClient(create_app(Settings(data_dir=tmp_path / "data"))) as tc:
        manifest = tc.get("/manifest.webmanifest")
        assert manifest.status_code == 200
        assert manifest.json() == {"start_url": "/"}
        assert manifest.headers["content-type"] == "application/manifest+json"
        for probe in (
            "/..%2Fsecret.txt",
            "/%2e%2e/secret.txt",
            "/assets/../../secret.txt",
        ):
            assert "SECRET" not in tc.get(probe).text
        assert "SPA_MARKER" in tc.get("/plans/3").text


def test_spa_serves_only_plain_public_root_files(tmp_path, monkeypatch):
    """Only what Vite copies from public/ belongs at the root: no dotfiles
    (a stray .env), no directories, and a malformed name falls back to the
    SPA instead of a 500."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>SPA_MARKER</html>")
    (dist / "manifest.webmanifest").write_text('{"start_url": "/"}')
    (dist / "icon-192.png").write_bytes(b"PNG_ICON")
    (dist / ".env").write_text("SECRET=1")
    (dist / "icons").mkdir()
    monkeypatch.setattr(garmin_dashboard.app, "FRONTEND_DIST", dist)

    app = create_app(Settings(data_dir=tmp_path / "data"))
    with TestClient(app, raise_server_exceptions=False) as tc:
        assert tc.get("/manifest.webmanifest").json() == {"start_url": "/"}
        assert tc.get("/icon-192.png").content == b"PNG_ICON"
        for probe in ("/%00", "/a%00b", "/icons", "/icons/", "/.env", "/%2Eenv"):
            response = tc.get(probe)
            assert response.status_code == 200, probe
            assert "SPA_MARKER" in response.text, probe
