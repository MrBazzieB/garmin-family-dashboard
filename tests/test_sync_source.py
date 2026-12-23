"""The GarminSource protocol is the whole interface sync has to Garmin. These
tests pin the production adapter (garminconnect.Garmin) to it, so a renamed
or re-signatured upstream method fails here rather than syncing silent gaps."""

import inspect
import typing

import pytest
from garminconnect import Garmin

from garmin_dashboard.sync.source import GarminSource
from tests.garmin_fakes import DEFAULT_PAYLOADS, FakeGarminSource

ENDPOINTS = sorted(typing.get_protocol_members(GarminSource))


def _call_shape(name: str) -> tuple[list[str], dict[str, bool]]:
    """The arguments sync passes to an endpoint, as declared by the protocol."""
    params = list(inspect.signature(getattr(GarminSource, name)).parameters.values())
    positional = [
        100 if p.annotation in (int, "int") else "2026-07-29"
        for p in params[1:]
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]
    keywords = {p.name: True for p in params if p.kind is p.KEYWORD_ONLY}
    return positional, keywords


def test_the_protocol_lists_the_endpoints_sync_uses():
    assert len(ENDPOINTS) == 30
    assert "get_activities_by_date" in ENDPOINTS
    # Deliberately absent: these duplicate data another endpoint already
    # returns (intensity minutes ride in stats_and_body; body battery intraday
    # rides in the stress payload).
    for name in (
        "get_intensity_minutes_data",
        "get_body_battery",
        "get_body_battery_events",
    ):
        assert name not in ENDPOINTS


def test_every_endpoint_is_a_read():
    """Sync mirrors Garmin read-only. A write method on the protocol would be
    one call away from editing a user's Garmin account."""
    for name in ENDPOINTS:
        assert name.startswith("get_") or name == "connectapi", name


@pytest.mark.parametrize("name", ENDPOINTS)
def test_garminconnect_provides_every_endpoint(name):
    method = getattr(Garmin, name, None)
    assert callable(method), f"garminconnect.Garmin has no {name}()"
    positional, keywords = _call_shape(name)
    try:
        inspect.signature(method).bind(object(), *positional, **keywords)
    except TypeError as exc:
        pytest.fail(
            f"Garmin.{name}{inspect.signature(method)} rejects sync's call: {exc}"
        )


@pytest.mark.parametrize("name", ENDPOINTS)
def test_the_fake_implements_every_endpoint_with_the_protocols_call_shape(name):
    method = getattr(FakeGarminSource, name)
    positional, keywords = _call_shape(name)
    inspect.signature(method).bind(object(), *positional, **keywords)
    assert name in DEFAULT_PAYLOADS


def test_the_fake_serves_nothing_the_protocol_does_not_declare():
    """Otherwise a test could pass against an endpoint production lacks."""
    served = {
        name
        for name in vars(FakeGarminSource)
        if name.startswith("get_") or name == "connectapi"
    }
    assert served == set(ENDPOINTS)
    assert set(DEFAULT_PAYLOADS) == set(ENDPOINTS)
