"""Row builders for tests that need days of data rather than one row."""

from datetime import date, timedelta

from tests.clock import TODAY


def day(offset: int, today: date = TODAY) -> str:
    """The date `offset` days before today."""
    return (today - timedelta(days=offset)).isoformat()


def put(conn, table: str, user_id: int, **values) -> None:
    columns = {"user_id": user_id} | values
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)})"
        f" VALUES ({', '.join('?' for _ in columns)})",
        list(columns.values()),
    )


def activity(conn, user_id: int, activity_id: str, offset: int = 0, **values) -> None:
    put(
        conn,
        "activities",
        user_id,
        **{
            "activity_id": activity_id,
            "date": day(offset),
            "start_time_local": f"{day(offset)} 07:00:00",
            "activity_type": "running",
            "name": f"Run {activity_id}",
            "duration_seconds": 1800,
            "distance_m": 5000,
            "avg_speed_mps": 2.8,
        }
        | values,
    )
