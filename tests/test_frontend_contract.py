"""The frontend hand-mirrors a few backend enums as single-line literal arrays.
Parse them here so a change on either side fails a test instead of drifting."""

import json
import re
import typing
from pathlib import Path

from garmin_dashboard.api.metrics import CATEGORIES
from garmin_dashboard.chart_spec import ChartSpec

LIB = Path(__file__).resolve().parent.parent / "frontend" / "src" / "lib"


def _ts_array(filename: str, name: str) -> list[str]:
    source = (LIB / filename).read_text()
    match = re.search(
        rf"^export const {name} = (\[.*\]) as const$", source, re.MULTILINE
    )
    assert match, f"{name} is not a single-line literal array in {filename}"
    return json.loads(match.group(1))


def _literal(field: str) -> list[str]:
    return list(typing.get_args(ChartSpec.model_fields[field].annotation))


def test_chart_ranges_match_chart_spec():
    assert _ts_array("chartSpecEnums.ts", "CHART_RANGES") == _literal("range")


def test_chart_kinds_match_chart_spec():
    assert _ts_array("chartSpecEnums.ts", "CHART_KINDS") == _literal("chart")


def test_granularities_match_chart_spec():
    assert _ts_array("chartSpecEnums.ts", "GRANULARITIES") == _literal("granularity")


def test_metric_categories_match_catalog():
    assert _ts_array("metricCategories.ts", "METRIC_CATEGORIES") == list(
        CATEGORIES.values()
    )
