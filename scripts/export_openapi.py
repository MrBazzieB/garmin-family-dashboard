"""Write the API's OpenAPI schema to frontend/openapi.json.

The frontend generates its API types from that file (`npm run gen:api`), and
tests/test_openapi_snapshot.py fails when it falls behind the app. Regenerate
with, from the repo root:

    uv run python scripts/export_openapi.py && (cd frontend && npm run gen:api)
"""

import json
import tempfile
from pathlib import Path

from garmin_dashboard.app import create_app
from garmin_dashboard.config import Settings

SNAPSHOT = Path(__file__).resolve().parent.parent / "frontend" / "openapi.json"


def openapi_schema() -> dict:
    with tempfile.TemporaryDirectory() as data_dir:
        schema = create_app(Settings(data_dir=Path(data_dir))).openapi()
    # The SPA catch-all route exists only once the frontend is built; the
    # contract is the /api surface either way.
    schema["paths"] = {
        path: item for path, item in schema["paths"].items() if path.startswith("/api/")
    }
    return schema


def render() -> str:
    return json.dumps(openapi_schema(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    SNAPSHOT.write_text(render())
    print(f"wrote {SNAPSHOT}")


if __name__ == "__main__":
    main()
