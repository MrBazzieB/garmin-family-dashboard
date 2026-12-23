from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from garmin_dashboard import auth, db, scheduler
from garmin_dashboard.api import account as account_api
from garmin_dashboard.api import activities as activities_api
from garmin_dashboard.api import auth as auth_api
from garmin_dashboard.api import coach as coach_api
from garmin_dashboard.api import dashboards as dashboards_api
from garmin_dashboard.api import errors as api_errors
from garmin_dashboard.api import family as family_api
from garmin_dashboard.api import gear as gear_api
from garmin_dashboard.api import goals as goals_api
from garmin_dashboard.api import insights as insights_api
from garmin_dashboard.api import intraday as intraday_api
from garmin_dashboard.api import journal as journal_api
from garmin_dashboard.api import layout as layout_api
from garmin_dashboard.api import metrics as metrics_api
from garmin_dashboard.api import plans as plans_api
from garmin_dashboard.api import profile as profile_api
from garmin_dashboard.api import races as races_api
from garmin_dashboard.api import setup as setup_api
from garmin_dashboard.api import sync as sync_api
from garmin_dashboard.config import Settings

_PACKAGE_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def _find_frontend_dist() -> Path:
    """Locate the built SPA.

    In a source checkout the build sits beside the package. Installed (the Docker
    image installs into site-packages) it sits under the working directory
    instead, so fall back to that.
    """
    if _PACKAGE_DIST.exists():
        return _PACKAGE_DIST
    return Path.cwd() / "frontend" / "dist"


FRONTEND_DIST = _find_frontend_dist()


def _public_root_file(name: str) -> Path | None:
    """A plain file at the root of dist/, as Vite copies them from public/
    (icons, manifest). No subpaths, dotfiles, or directories; resolve() keeps
    a crafted name (or symlink) from escaping dist/, and a malformed one
    (an embedded NUL) is just not a file."""
    if not name or "/" in name or name.startswith("."):
        return None
    try:
        root = FRONTEND_DIST.resolve()
        candidate = (root / name).resolve()
        if candidate.parent == root and candidate.is_file():
            return candidate
    except ValueError, OSError:
        pass
    return None


def create_app(settings: Settings, start_scheduler: bool = False) -> FastAPI:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    migration_conn = db.connect(settings.db_path)
    db.migrate(migration_conn)
    migration_conn.close()
    conn = db.PerThreadConnection(settings.db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        sched = None
        if start_scheduler:
            sched = scheduler.build_scheduler(conn, settings)
            sched.start()
        yield
        if sched is not None:
            sched.shutdown(wait=False)

    app = FastAPI(title="Garmin Family Dashboard", lifespan=lifespan)
    app.state.settings = settings
    app.state.conn = conn
    app.state.profile_jobs = {}
    app.state.login_throttle = auth.LoginThrottle()
    app.state.session_secret = auth.load_or_create_secret(settings.session_secret_path)
    api_errors.install(app)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth_api.router)
    app.include_router(account_api.router)
    app.include_router(coach_api.router)
    app.include_router(dashboards_api.router)
    app.include_router(setup_api.router)
    app.include_router(sync_api.router)
    app.include_router(metrics_api.router)
    app.include_router(plans_api.router)
    app.include_router(races_api.router)
    app.include_router(gear_api.router)
    app.include_router(goals_api.router)
    app.include_router(activities_api.router)
    app.include_router(intraday_api.router)
    app.include_router(layout_api.router)
    app.include_router(profile_api.router)
    app.include_router(insights_api.router)
    app.include_router(journal_api.router)
    app.include_router(family_api.router)

    # Check what is actually served, not just dist/: a concurrent `vite build`
    # empties dist/ before writing assets/ and index.html, and StaticFiles
    # raises on a missing directory.
    index = FRONTEND_DIST / "index.html"
    if (FRONTEND_DIST / "assets").is_dir() and index.is_file():
        app.mount(
            "/assets",
            StaticFiles(directory=FRONTEND_DIST / "assets"),
            name="assets",
        )

        @app.get("/{full_path:path}")
        def spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404)
            candidate = _public_root_file(full_path)
            if candidate is not None:
                media = (
                    "application/manifest+json"
                    if candidate.suffix == ".webmanifest"
                    else None
                )
                return FileResponse(candidate, media_type=media)
            if not index.is_file():
                raise HTTPException(status_code=503, detail="Frontend is rebuilding")
            return FileResponse(index)

    return app
