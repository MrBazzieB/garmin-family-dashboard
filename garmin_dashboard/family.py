"""Family sharing: the only module that reads another user's data.

Two rules hold everywhere here. A member's row carries a category of data only
if that member switched it on (family_sharing), and it is read by building a
UserData for that member after checking. Leaving a family, or switching a
category off, takes effect on the next request because nothing is copied.

Body composition, journal, coach chats, goals, routes and heart-rate detail
have no category: they cannot be shared at all.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_dashboard import activity_log, auth, chart_spec, db, records, windows
from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.goals import InvalidTransition, NotFound
from garmin_dashboard.user_data import UserData

Category = Literal["movement", "workouts", "sleep", "recovery"]
CATEGORIES: tuple[Category, ...] = get_args(Category)

INVITE_SECONDS = 7 * 24 * 3600
FEED_DAYS = 14
FEED_LIMIT = 20


# ---------------------------------------------------------------------------
# membership
# ---------------------------------------------------------------------------


def family_of(conn: ConnectionLike, user_id: int) -> str | None:
    row = conn.execute(
        "SELECT family_id FROM family_members WHERE user_id = ?", (user_id,)
    ).fetchone()
    return row["family_id"] if row else None


def _require_family(data: UserData) -> str:
    family_id = family_of(data.conn, data.user_id)
    if family_id is None:
        raise NotFound("You're not in a family yet")
    return family_id


def _add_member(conn: ConnectionLike, user_id: int, family_id: str) -> None:
    conn.execute(
        "INSERT INTO family_members (user_id, family_id) VALUES (?, ?)",
        (user_id, family_id),
    )


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def create_invite(data: UserData, to_family: bool) -> str:
    """A single-use link code, valid for a week: into the caller's family, or
    only onto this server. The first family invite starts the family. An older
    unused link of the same kind stops working, so there is only ever one of
    each to keep track of."""
    code = secrets.token_urlsafe(24)
    with db.transaction(data.conn):
        family_id = family_of(data.conn, data.user_id) if to_family else None
        if to_family and family_id is None:
            family_id = secrets.token_urlsafe(16)
            _add_member(data.conn, data.user_id, family_id)
        data.conn.execute(
            "DELETE FROM family_invites WHERE expires_at <= ?"
            " OR (user_id = ? AND (family_id IS NOT NULL) = ?)",
            (auth.now(), data.user_id, to_family),
        )
        data.conn.execute(
            "INSERT INTO family_invites (code_hash, user_id, family_id, expires_at)"
            " VALUES (?, ?, ?, ?)",
            (_hash(code), data.user_id, family_id, auth.now() + INVITE_SECONDS),
        )
    return code


@dataclass(frozen=True)
class Invite:
    invited_by: str
    family_id: str | None


def find_invite(conn: ConnectionLike, code: str) -> Invite:
    row = conn.execute(
        "SELECT COALESCE(u.display_name, u.username) AS invited_by, i.family_id"
        " FROM family_invites i JOIN users u ON u.id = i.user_id"
        " WHERE i.code_hash = ? AND i.expires_at > ?",
        (_hash(code), auth.now()),
    ).fetchone()
    if row is None:
        raise NotFound("This invite link has expired or was already used")
    return Invite(**dict(row))


def _spend(conn: ConnectionLike, code: str) -> None:
    conn.execute("DELETE FROM family_invites WHERE code_hash = ?", (_hash(code),))


def redeem_for_new_account(conn: ConnectionLike, user_id: int, code: str) -> None:
    """Use up the invite an account was just created with, whichever kind."""
    with db.transaction(conn):
        invite = find_invite(conn, code)
        _spend(conn, code)
        if invite.family_id is not None:
            _add_member(conn, user_id, invite.family_id)


def join(conn: ConnectionLike, user_id: int, code: str) -> None:
    """Add someone who already has an account to the invite's family."""
    with db.transaction(conn):
        invite = find_invite(conn, code)
        if invite.family_id is None:
            raise InvalidTransition(
                "This link is for creating an account, and you already have one"
            )
        current = family_of(conn, user_id)
        if current == invite.family_id:
            return
        if current is not None:
            raise InvalidTransition("Leave your current family before joining another")
        _spend(conn, code)
        _add_member(conn, user_id, invite.family_id)


def leave(conn: ConnectionLike, user_id: int) -> None:
    """Out, with everything that was visible because of being in: sharing
    choices, open invites, challenge entries, and cheers in both directions.
    Challenges they started go to whoever has been in the family longest, so
    there is always someone who can end one."""
    with db.transaction(conn):
        family_id = family_of(conn, user_id)
        heir = next((m for m, _ in _members(conn, family_id) if m != user_id), None)
        if heir is None:
            conn.execute("DELETE FROM family_challenges WHERE user_id = ?", (user_id,))
        else:
            conn.execute(
                "UPDATE family_challenges SET user_id = ? WHERE user_id = ?",
                (heir, user_id),
            )
        for sql in (
            "DELETE FROM family_members WHERE user_id = ?",
            "DELETE FROM family_sharing WHERE user_id = ?",
            "DELETE FROM family_invites WHERE user_id = ? AND family_id IS NOT NULL",
            "DELETE FROM family_challenge_members WHERE user_id = ?",
            "DELETE FROM family_cheers WHERE user_id = ?",
            "DELETE FROM family_cheers WHERE owner_id = ?",
        ):
            conn.execute(sql, (user_id,))


# ---------------------------------------------------------------------------
# sharing
# ---------------------------------------------------------------------------


def shared_categories(conn: ConnectionLike, user_id: int) -> list[Category]:
    chosen = {
        row["category"]
        for row in conn.execute(
            "SELECT category FROM family_sharing WHERE user_id = ?", (user_id,)
        )
    }
    return [c for c in CATEGORIES if c in chosen]


def set_sharing(data: UserData, categories: list[Category]) -> None:
    _require_family(data)
    with db.transaction(data.conn):
        data.conn.execute(
            "DELETE FROM family_sharing WHERE user_id = ?", (data.user_id,)
        )
        data.conn.executemany(
            "INSERT INTO family_sharing (user_id, category) VALUES (?, ?)",
            [(data.user_id, c) for c in dict.fromkeys(categories)],
        )


# ---------------------------------------------------------------------------
# the board
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DaySteps:
    date: str
    steps: int | None


@dataclass(frozen=True)
class Movement:
    steps_today: int | None
    step_goal: int | None
    steps_this_week: int
    streak: int
    days: list[DaySteps]


@dataclass(frozen=True)
class Workouts:
    count_this_week: int
    minutes_this_week: int
    km_this_week: float


@dataclass(frozen=True)
class SleepShare:
    last_night_hours: float | None
    last_night_score: int | None
    week_average_hours: float | None


@dataclass(frozen=True)
class Recovery:
    readiness: int | None
    body_battery: int | None
    resting_hr: int | None


@dataclass(frozen=True)
class Member:
    user_id: int
    name: str
    is_me: bool
    movement: Movement | None
    workouts: Workouts | None
    sleep: SleepShare | None
    recovery: Recovery | None


@dataclass(frozen=True)
class FeedItem:
    owner_id: int
    owner_name: str
    activity_id: str
    is_mine: bool
    name: str | None
    sport: str
    date: str
    start_time_local: str | None
    duration_seconds: float | None
    distance_m: float | None
    cheers: list[str]
    cheered_by_me: bool


def _members(conn: ConnectionLike, family_id: str | None) -> list[tuple[int, str]]:
    """(user id, name), longest-standing first."""
    rows = conn.execute(
        "SELECT m.user_id, COALESCE(u.display_name, u.username) AS name"
        " FROM family_members m JOIN users u ON u.id = m.user_id"
        " WHERE m.family_id = ? ORDER BY m.joined_at, m.user_id",
        (family_id,),
    ).fetchall()
    return [(row["user_id"], row["name"]) for row in rows]


def member_ids(data: UserData) -> list[int]:
    """The caller's family, themselves included; just them without one."""
    family_id = family_of(data.conn, data.user_id)
    if family_id is None:
        return [data.user_id]
    return [user_id for user_id, _ in _members(data.conn, family_id)]


def _movement(member: UserData) -> Movement:
    start, end = windows.calendar_period("week", member.today)
    steps = {
        row["date"]: row
        for row in member.conn.execute(
            "SELECT date, steps, step_goal FROM daily_summary"
            " WHERE user_id = ? AND date BETWEEN ? AND ?",
            (member.user_id, start, end),
        )
    }
    today = steps.get(member.today.isoformat())
    return Movement(
        steps_today=today["steps"] if today else None,
        step_goal=today["step_goal"] if today else None,
        steps_this_week=sum(row["steps"] or 0 for row in steps.values()),
        streak=records.step_goal_streak(member).current,
        days=[
            DaySteps(day, steps[day]["steps"] if day in steps else None)
            for day in (windows.shift(start, n) for n in range(7))
        ],
    )


def _workouts(member: UserData) -> Workouts:
    start, end = windows.calendar_period("week", member.today)
    totals = activity_log.totals(member, activity_log.Filters(start=start, end=end))
    return Workouts(
        totals.count,
        round(totals.duration_seconds / 60),
        round(totals.distance_m / 1000, 1),
    )


def _sleep(member: UserData) -> SleepShare:
    row = member.conn.execute(
        "SELECT total_seconds, sleep_score FROM sleep WHERE user_id = ? AND date = ?",
        (member.user_id, member.today.isoformat()),
    ).fetchone()
    average = member.rolling_avg("sleep_hours", 7)
    return SleepShare(
        round(row["total_seconds"] / 3600, 1) if row and row["total_seconds"] else None,
        row["sleep_score"] if row else None,
        None if average is None else round(average, 1),
    )


def _recovery(member: UserData) -> Recovery:
    today = member.today.isoformat()
    row = member.conn.execute(
        "SELECT resting_hr, body_battery_current FROM daily_summary"
        " WHERE user_id = ? AND date = ?",
        (member.user_id, today),
    ).fetchone()
    readiness = member.latest_readiness()
    return Recovery(
        readiness.score if readiness and readiness.date == today else None,
        row["body_battery_current"] if row else None,
        row["resting_hr"] if row else None,
    )


def board(data: UserData) -> list[Member]:
    """Every member with only what they share. The caller's own row goes through
    the same filter, so it shows exactly what the others see."""
    out = []
    for user_id, name in _members(data.conn, _require_family(data)):
        member = UserData(data.conn, user_id, data.now)
        shared = shared_categories(data.conn, user_id)
        out.append(
            Member(
                user_id=user_id,
                name=name,
                is_me=user_id == data.user_id,
                movement=_movement(member) if "movement" in shared else None,
                workouts=_workouts(member) if "workouts" in shared else None,
                sleep=_sleep(member) if "sleep" in shared else None,
                recovery=_recovery(member) if "recovery" in shared else None,
            )
        )
    return out


def feed(data: UserData) -> list[FeedItem]:
    """The family's recent workouts, newest first, from members sharing them."""
    since = windows.shift(data.today.isoformat(), -FEED_DAYS)
    members = _members(data.conn, _require_family(data))
    names = dict(members)
    items = []
    for user_id, name in members:
        if "workouts" not in shared_categories(data.conn, user_id):
            continue
        member = UserData(data.conn, user_id, data.now)
        for act in activity_log.search(
            member, activity_log.Filters(start=since), "newest", FEED_LIMIT, 0
        ):
            cheers = [
                row["user_id"]
                for row in data.conn.execute(
                    "SELECT user_id FROM family_cheers"
                    " WHERE owner_id = ? AND activity_id = ?",
                    (user_id, act["activity_id"]),
                )
                if row["user_id"] in names
            ]
            items.append(
                FeedItem(
                    owner_id=user_id,
                    owner_name=name,
                    is_mine=user_id == data.user_id,
                    cheers=[names[c] for c in cheers],
                    cheered_by_me=data.user_id in cheers,
                    **{
                        key: act[key]
                        for key in (
                            "activity_id",
                            "name",
                            "sport",
                            "date",
                            "start_time_local",
                            "duration_seconds",
                            "distance_m",
                        )
                    },
                )
            )
    items.sort(key=lambda i: (i.date, i.start_time_local or ""), reverse=True)
    return items[:FEED_LIMIT]


def cheer(data: UserData, owner_id: int, activity_id: str, on: bool) -> None:
    """Only for a workout the caller can see in the feed; anything else is the
    same 404 as one that doesn't exist."""
    family_id = _require_family(data)
    visible = (
        owner_id != data.user_id
        and family_of(data.conn, owner_id) == family_id
        and "workouts" in shared_categories(data.conn, owner_id)
        and data.conn.execute(
            "SELECT 1 FROM activities WHERE user_id = ? AND activity_id = ?",
            (owner_id, activity_id),
        ).fetchone()
    )
    if not visible:
        raise NotFound("Workout not found")
    key = (data.user_id, owner_id, activity_id)
    if on:
        data.conn.execute(
            "INSERT OR IGNORE INTO family_cheers (user_id, owner_id, activity_id)"
            " VALUES (?, ?, ?)",
            key,
        )
    else:
        data.conn.execute(
            "DELETE FROM family_cheers"
            " WHERE user_id = ? AND owner_id = ? AND activity_id = ?",
            key,
        )


# ---------------------------------------------------------------------------
# challenges
# ---------------------------------------------------------------------------

# Totals only: "most steps" and "10,000 minutes together" add up across people;
# an average or a heart rate doesn't.
CHALLENGE_METRICS = (
    "steps",
    "distance_km",
    "floors_climbed",
    "active_minutes",
    "activity_duration_hours",
    "activity_distance_km",
)
MAX_CHALLENGE_DAYS = 92
# Finished challenges stay on the page this long, so there is time to gloat.
FINISHED_DAYS = 14


class ChallengeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=60)
    metric: str
    mode: Literal["race", "together"]
    target: float | None = Field(default=None, gt=0)
    start_date: str
    end_date: str

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value

    @field_validator("metric")
    @classmethod
    def countable_metric(cls, value: str) -> str:
        if value not in CHALLENGE_METRICS:
            raise ValueError(f"metric must be one of {', '.join(CHALLENGE_METRICS)}")
        return value

    @field_validator("start_date", "end_date")
    @classmethod
    def iso_date(cls, value: str) -> str:
        return windows.parse_day(value).isoformat()

    @model_validator(mode="after")
    def window_and_target(self) -> ChallengeSpec:
        days = windows.parse_day(self.end_date) - windows.parse_day(self.start_date)
        if not timedelta(0) <= days < timedelta(days=MAX_CHALLENGE_DAYS):
            raise ValueError(
                f"a challenge runs for 1 to {MAX_CHALLENGE_DAYS} days,"
                " ending on or after its start"
            )
        if self.mode == "together" and self.target is None:
            raise ValueError("a shared challenge needs a target")
        return self


@dataclass(frozen=True)
class Entrant:
    user_id: int
    name: str
    is_me: bool
    total: float


@dataclass(frozen=True)
class Challenge:
    id: int
    name: str
    metric: str
    label: str
    unit: str
    mode: Literal["race", "together"]
    target: float | None
    start_date: str
    end_date: str
    status: Literal["upcoming", "running", "finished"]
    days_left: int
    # Highest total first.
    entrants: list[Entrant]
    total: float
    joined: bool
    mine: bool


def _total(member: UserData, metric: str, start: str, end: str) -> float:
    m = chart_spec.METRICS[metric]
    row = member.conn.execute(
        f"SELECT TOTAL({m.column}) AS total FROM {m.table}"
        " WHERE user_id = ? AND date BETWEEN ? AND ?",
        (member.user_id, start, end),
    ).fetchone()
    return round(row["total"] * m.scale, 1)


def challenges(data: UserData) -> list[Challenge]:
    """Running first, then upcoming, then recently finished."""
    family_id = _require_family(data)
    names = dict(_members(data.conn, family_id))
    today = data.today.isoformat()
    rows = data.conn.execute(
        "SELECT * FROM family_challenges WHERE family_id = ? AND end_date >= ?"
        " ORDER BY end_date, id",
        (family_id, windows.shift(today, -FINISHED_DAYS)),
    ).fetchall()
    out = []
    for row in rows:
        joined = data.conn.execute(
            "SELECT user_id FROM family_challenge_members WHERE challenge_id = ?",
            (row["id"],),
        ).fetchall()
        entrants = [
            Entrant(
                user_id,
                names[user_id],
                user_id == data.user_id,
                _total(
                    UserData(data.conn, user_id, data.now),
                    row["metric"],
                    row["start_date"],
                    row["end_date"],
                ),
            )
            for user_id in (j["user_id"] for j in joined)
            if user_id in names
        ]
        entrants.sort(key=lambda e: (-e.total, e.name))
        m = chart_spec.METRICS[row["metric"]]
        status = "running"
        if row["start_date"] > today:
            status = "upcoming"
        elif row["end_date"] < today:
            status = "finished"
        end = windows.parse_day(row["end_date"])
        out.append(
            Challenge(
                id=row["id"],
                name=row["name"],
                metric=row["metric"],
                label=m.label,
                unit=m.unit,
                mode=row["mode"],
                target=row["target"],
                start_date=row["start_date"],
                end_date=row["end_date"],
                status=status,
                days_left=max(0, (end - data.today).days + 1),
                entrants=entrants,
                total=round(sum(e.total for e in entrants), 1),
                joined=any(e.is_me for e in entrants),
                mine=row["user_id"] == data.user_id,
            )
        )
    order = {"running": 0, "upcoming": 1, "finished": 2}
    return sorted(out, key=lambda c: order[c.status])


def create_challenge(data: UserData, spec: ChallengeSpec) -> None:
    """Whoever starts a challenge is in it."""
    family_id = _require_family(data)
    with db.transaction(data.conn):
        row = data.conn.execute(
            "INSERT INTO family_challenges (user_id, family_id, name, metric, mode,"
            " target, start_date, end_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " RETURNING id",
            (
                data.user_id,
                family_id,
                spec.name,
                spec.metric,
                spec.mode,
                spec.target if spec.mode == "together" else None,
                spec.start_date,
                spec.end_date,
            ),
        ).fetchone()
        data.conn.execute(
            "INSERT INTO family_challenge_members (challenge_id, user_id)"
            " VALUES (?, ?)",
            (row["id"], data.user_id),
        )


def _challenge_id(data: UserData, challenge_id: int, mine: bool = False) -> int:
    sql = "SELECT id FROM family_challenges WHERE id = ? AND family_id = ?"
    params = [challenge_id, _require_family(data)]
    if mine:
        sql += " AND user_id = ?"
        params.append(data.user_id)
    row = data.conn.execute(sql, params).fetchone()
    if row is None:
        raise NotFound("Challenge not found")
    return row["id"]


def join_challenge(data: UserData, challenge_id: int, on: bool) -> None:
    key = (_challenge_id(data, challenge_id), data.user_id)
    if on:
        data.conn.execute(
            "INSERT OR IGNORE INTO family_challenge_members (challenge_id, user_id)"
            " VALUES (?, ?)",
            key,
        )
    else:
        data.conn.execute(
            "DELETE FROM family_challenge_members"
            " WHERE challenge_id = ? AND user_id = ?",
            key,
        )


def delete_challenge(data: UserData, challenge_id: int) -> None:
    """Only by whoever started it."""
    data.conn.execute(
        "DELETE FROM family_challenges WHERE id = ?",
        (_challenge_id(data, challenge_id, mine=True),),
    )
