"""frontend/openapi.json is the contract the frontend's API types are
generated from. It must match what the app serves, so a response-model change
fails here until the snapshot and the generated types are refreshed."""

from scripts.export_openapi import SNAPSHOT, render

REGENERATE = (
    "uv run python scripts/export_openapi.py && (cd frontend && npm run gen:api)"
)


def test_openapi_snapshot_is_current():
    assert SNAPSHOT.exists(), (
        f"{SNAPSHOT} is missing; run from the repo root: {REGENERATE}"
    )
    assert SNAPSHOT.read_text() == render(), (
        f"{SNAPSHOT.name} is out of date with the app's OpenAPI schema. "
        f"Run from the repo root: {REGENERATE}"
    )
