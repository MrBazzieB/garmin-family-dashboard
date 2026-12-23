import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class PerThreadConnection:
    """A thread-safe SQLite handle that gives each thread its own connection.

    Background: FastAPI runs synchronous endpoints in a threadpool.  When every
    request shared a single sqlite3.Connection (check_same_thread=False), cursor
    state interleaved across threads, producing 629 exceptions and 465 corrupted
    rows in a 16-thread × 200-read stress run:
        EXC: InterfaceError: bad parameter or other API misuse
        EXC: IndexError: tuple index out of range
        BAD: row=None / row with id=None

    The fix: each thread opens its own connection on first use.  __getattr__
    forwards every attribute access — execute, executemany, executescript, cursor,
    commit, close, etc. — to that thread's connection, so every call site works
    unchanged.

    Threadpool connections are never closed: those threads live as long as the process,
    so the count is bounded by the pool size (FastAPI's default is 40), not by
    request volume.  A pool that hands out and reclaims connections would be the
    wrong trade here — SQLite connections are cheap and the process is restarted
    by the container, not long-lived enough to matter.
    """

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._local = threading.local()

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = connect(self._db_path)
            self._local.conn = conn
        return conn

    def close(self) -> None:
        """Close this thread's connection. For threads that end before the
        process does; the next use from this thread opens a new one."""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            self._local.conn = None
            conn.close()

    def __getattr__(self, name: str):
        return getattr(self._conn(), name)


# Type alias for callers that accept either a plain connection (used by migrate()
# and tests) or the per-thread wrapper (used by app.state.conn and the scheduler).
# There is no mypy in this project's gate, but wrong annotations mislead readers.
ConnectionLike = sqlite3.Connection | PerThreadConnection


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


@contextmanager
def transaction(conn: ConnectionLike) -> Iterator[None]:
    """Explicit BEGIN/COMMIT: connections are autocommit (isolation_level=None),
    so a multi-statement write is only atomic inside this block.

    BEGIN IMMEDIATE takes the write lock before the first read, so a
    check-then-write inside the block can't interleave with another
    connection's write: competing writers wait (busy_timeout), then see the
    committed result. Nesting is supported, so a transition can call another
    module's write inside its own transaction: an inner block is a SAVEPOINT
    (an exception caught before the outer block ends undoes only the inner
    writes) and only the outermost block commits."""
    if conn.in_transaction:
        conn.execute("SAVEPOINT nested")
        try:
            yield
        except BaseException:
            conn.execute("ROLLBACK TO nested")
            conn.execute("RELEASE nested")
            raise
        conn.execute("RELEASE nested")
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def migrate(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
    current = row["v"] or 0
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = int(path.name.split("_", 1)[0])
        if version <= current:
            continue
        conn.executescript(path.read_text())
        conn.execute("INSERT INTO schema_version (version) VALUES (?)", (version,))
        current = version
    return current
