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
    sub.add_parser("sync", help="Sync all linked users once and exit")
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
    results = sync_all(app.state.conn, settings)
    failures = [r for r in results if r.error]
    for result in results:
        status = result.error or f"{result.days} days, {result.activities} activities"
        print(f"user {result.user_id}: {status}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
