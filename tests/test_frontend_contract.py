"""The metric categories are the one backend enum the OpenAPI schema can't
carry (MetricInfo.category is a plain string), so the frontend mirrors them by
hand. Parse that array here so a change on either side fails a test instead of
drifting. Everything else reaches the frontend through frontend/openapi.json;
see tests/test_openapi_snapshot.py."""

import json
import re
from pathlib import Path

from garmin_dashboard.api.metrics import CATEGORIES

SOURCE = (
    Path(__file__).resolve().parent.parent
    / "frontend"
    / "src"
    / "lib"
    / "metricCategories.ts"
)


def _ts_string_array(source: str, name: str) -> list[str]:
    match = re.search(rf"export const {name} = \[(.*?)\] as const", source, re.DOTALL)
    assert match, f"{name} is not an `[...] as const` array in {SOURCE.name}"
    body = match.group(1)
    strings = re.findall(r'"(?:[^"\\]|\\.)*"', body)
    leftover = re.sub(r'"(?:[^"\\]|\\.)*"', "", body)
    assert not leftover.replace(",", "").strip(), (
        f"{name} in {SOURCE.name} must hold only double-quoted string literals"
    )
    return [json.loads(s) for s in strings]


def test_metric_categories_match_catalog():
    assert _ts_string_array(SOURCE.read_text(), "METRIC_CATEGORIES") == list(
        CATEGORIES.values()
    )


def test_parser_accepts_a_multiline_array():
    source = 'export const X = [\n  "a, b",\n  "c\\"d",\n] as const\n'
    assert _ts_string_array(source, "X") == ["a, b", 'c"d']
