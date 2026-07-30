import pytest
from pydantic import ValidationError

from garmin_dashboard import auth, intraday


def _seed(conn, user_id, series="heart_rate", date="2026-07-29", points=None):
    conn.execute(
        "INSERT OR REPLACE INTO intraday_day (user_id, date, series, point_count)"
        " VALUES (?, ?, ?, ?)",
        (user_id, date, series, len(points or [])),
    )
    conn.executemany(
        "INSERT INTO intraday_point (user_id, date, series, offset_seconds, value)"
        " VALUES (?, ?, ?, ?, ?)",
        [(user_id, date, series, offset, value) for offset, value in (points or [])],
    )


def test_unknown_series_rejected_with_catalogue_error():
    with pytest.raises(ValidationError, match="heart_rate"):
        intraday.IntradaySpec(date="2026-07-29", series=["steps"])


def test_bad_date_rejected():
    with pytest.raises(ValidationError):
        intraday.IntradaySpec(date="not-a-date")


def test_date_normalised_to_iso():
    # fromisoformat accepts compact forms like 20260729, which would compare
    # wrongly against the DB's YYYY-MM-DD text dates.
    assert intraday.IntradaySpec(date="20260729").date == "2026-07-29"


def test_series_defaults_to_all_five():
    spec = intraday.IntradaySpec(date="2026-07-29")
    assert spec.series == list(intraday.INTRADAY_SERIES)


def test_small_day_returned_raw(conn):
    user_id = auth.create_user(conn, "a", "pw123456")
    _seed(conn, user_id, points=[(0, 60.0), (120, 62.0), (240, None)])
    spec = intraday.IntradaySpec(date="2026-07-29", series=["heart_rate"])
    [series] = intraday.execute(conn, user_id, spec)
    assert series.label == "Heart rate"
    assert [(p.offset_seconds, p.value) for p in series.points] == [
        (0, 60.0),
        (120, 62.0),
        (240, None),
    ]


def test_downsamples_to_target_and_preserves_peak(conn):
    user_id = auth.create_user(conn, "a", "pw123456")
    # 720 points at 2-min cadence, flat 50 except a 4-point plateau of 150
    # aligned to one bucket (offsets 12000..12360 all fall in bucket 25 at
    # 480-second width).
    points = [(i * 120, 150.0 if 100 <= i <= 103 else 50.0) for i in range(720)]
    _seed(conn, user_id, points=points)
    spec = intraday.IntradaySpec(date="2026-07-29", series=["heart_rate"])
    [series] = intraday.execute(conn, user_id, spec)
    assert len(series.points) <= intraday.TARGET_POINTS
    values = [p.value for p in series.points if p.value is not None]
    # AVG within one bucket of pure plateau: the peak survives bucketing.
    assert max(values) == 150.0
    assert min(values) == 50.0


def test_bucket_width_not_caller_controllable(conn):
    user_id = auth.create_user(conn, "a", "pw123456")
    points = [(i * 120, 50.0) for i in range(720)]
    _seed(conn, user_id, points=points)
    spec = intraday.IntradaySpec.model_validate(
        {"date": "2026-07-29", "series": ["heart_rate"], "target": 100000, "bucket": 1}
    )
    [series] = intraday.execute(conn, user_id, spec)
    assert len(series.points) <= intraday.TARGET_POINTS


def test_execute_scopes_to_user(conn):
    user_a = auth.create_user(conn, "a", "pw123456")
    user_b = auth.create_user(conn, "b", "pw123456")
    _seed(conn, user_b, points=[(0, 99.0)])
    spec = intraday.IntradaySpec(date="2026-07-29", series=["heart_rate"])
    [series] = intraday.execute(conn, user_a, spec)
    assert series.points == []


def test_execute_scopes_to_user_aggregate_path(conn):
    # Forces the aggregate branch (720 points > TARGET_POINTS=180) and confirms
    # that user_a cannot see user_b's data even when the downsampling path is taken.
    user_a = auth.create_user(conn, "a", "pw123456")
    user_b = auth.create_user(conn, "b", "pw123456")
    _seed(conn, user_b, points=[(i * 120, 99.0) for i in range(720)])
    spec = intraday.IntradaySpec(date="2026-07-29", series=["heart_rate"])
    [series] = intraday.execute(conn, user_a, spec)
    assert series.points == []


def test_spec_has_no_user_id_field():
    # Scoping is injected by execute() from the session. A user_id field on the
    # spec would let a caller (or, in M13, a model) pick whose data to read.
    assert "user_id" not in intraday.IntradaySpec.model_fields
