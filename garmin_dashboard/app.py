from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from garmin_dashboard import auth, db, scheduler
from garmin_dashboard.api import auth as auth_api
from garmin_dashboard.api import metrics as metrics_api
from garmin_dashboard.api import setup as setup_api
from garmin_dashboard.api import sync as sync_api
from garmin_dashboard.config import Settings

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def create_app(settings: Settings, start_scheduler: bool = False) -> FastAPI:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = db.connect(settings.db_path)
    db.migrate(conn)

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
    app.state.session_secret = auth.load_or_create_secret(settings.session_secret_path)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth_api.router)
    app.include_router(setup_api.router)
    app.include_router(sync_api.router)
    app.include_router(metrics_api.router)

    if FRONTEND_DIST.exists():
        app.mount(
            "/assets",
            StaticFiles(directory=FRONTEND_DIST / "assets"),
            name="assets",
        )

        @app.get("/{full_path:path}")
        def spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app
