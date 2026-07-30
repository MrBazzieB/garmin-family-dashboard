import argparse
import logging
import sys

import uvicorn

from garmin_dashboard.app import create_app
from garmin_dashboard.config import load_settings
from garmin_dashboard.sync import sync_all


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
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    settings = load_settings()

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
            f" {result.details} details, {result.intraday} intraday days"
        )
        print(f"user {result.user_id}: {status}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
