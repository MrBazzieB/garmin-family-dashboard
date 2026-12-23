import argparse
import logging
import secrets
import sys
from pathlib import Path

import uvicorn

from garmin_dashboard import account
from garmin_dashboard.app import create_app
from garmin_dashboard.config import Settings, load_settings
from garmin_dashboard.sync import sync_all


def _run_demo(data_dir: Path, host: str, port: int) -> int:
    from garmin_dashboard import demo

    settings = Settings(data_dir=data_dir, port=port, refresh_after_minutes=0)
    app = create_app(settings)
    conn = app.state.conn
    settings.garmin_source = lambda user_id: demo.source_for(conn, user_id)
    # flush: under Docker stdout is a pipe, and these are the only sign-in hint.
    print("Preparing a demo family (a few seconds the first time)…", flush=True)
    demo.seed(conn, settings)
    print(
        f"Open http://localhost:{port} and sign in as alex, sam or maya."
        f" The password is {demo.PASSWORD}",
        flush=True,
    )
    uvicorn.run(app, host=host, port=port)
    return 0


def _reset_password(settings: Settings, username: str) -> int:
    conn = create_app(settings).state.conn
    row = conn.execute(
        "SELECT id FROM users WHERE username = ?", (username,)
    ).fetchone()
    if row is None:
        print(f"No account called {username!r}", file=sys.stderr)
        return 1
    password = secrets.token_urlsafe(12)
    account.change_password(conn, int(row["id"]), password, keep_session=None)
    print(f"New password for {username}: {password}")
    print("Signed out everywhere. Change it under Settings after signing in.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="garmin-dashboard")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="Run the web server")
    sync_parser = sub.add_parser("sync", help="Sync all linked users once and exit")
    sync_parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="How many days back to sync (default: 7). Use a larger window to"
        " backfill history; 365 days costs roughly 1,850 Garmin calls per user.",
    )
    reset_parser = sub.add_parser(
        "reset-password", help="Give an account a new random password"
    )
    reset_parser.add_argument("username")
    demo_parser = sub.add_parser(
        "demo", help="Try it with a made-up family; no Garmin account needed"
    )
    demo_parser.add_argument("--data-dir", type=Path, default=Path("demo-data"))
    demo_parser.add_argument("--port", type=int, default=8124)
    demo_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Default: this machine only, since everyone knows the demo password."
        " Use 0.0.0.0 inside a container.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    if args.command == "demo":
        return _run_demo(args.data_dir, args.host, args.port)
    settings = load_settings()
    if args.command == "reset-password":
        return _reset_password(settings, args.username)

    if args.command == "serve":
        app = create_app(settings, start_scheduler=True)
        uvicorn.run(app, host="0.0.0.0", port=settings.port)
        return 0

    app = create_app(settings)
    results = sync_all(app.state.conn, settings, days=args.days)
    failures = [r for r in results if r.error]
    for result in results:
        status = result.error or (
            f"{result.days} days, {result.activities} activities,"
            f" {result.details} details, {result.tracks} tracks,"
            f" {result.intraday} intraday days"
        )
        print(f"user {result.user_id}: {status}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
