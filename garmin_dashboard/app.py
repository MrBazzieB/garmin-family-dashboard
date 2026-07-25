from fastapi import FastAPI

from garmin_dashboard import auth, db
from garmin_dashboard.api import auth as auth_api
from garmin_dashboard.api import metrics as metrics_api
from garmin_dashboard.api import setup as setup_api
from garmin_dashboard.api import sync as sync_api
from garmin_dashboard.config import Settings


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="Garmin Family Dashboard")
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    app.state.settings = settings
    app.state.conn = conn
    app.state.session_secret = auth.load_or_create_secret(settings.session_secret_path)
    app.include_router(auth_api.router)
    app.include_router(setup_api.router)
    app.include_router(sync_api.router)
    app.include_router(metrics_api.router)
    return app
