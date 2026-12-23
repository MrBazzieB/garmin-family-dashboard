"""One sync per user at a time, and how far along it is.

Every sync goes through sync_user, which claims the user here first: the
scheduled run, "Sync now", and the first history pull can't overlap and double
the Garmin calls. In memory only: a restart ends the sync and forgets it, so
nothing is ever stuck as running.
"""

import threading
from dataclasses import dataclass
from pathlib import Path


class Cancelled(Exception):
    """The account being synced was deleted; stop at the next step."""


@dataclass(eq=False)
class Progress:
    """`done` of `total` steps within the current stage; total 0 means the
    stage has no countable steps."""

    stage: str = "starting"
    done: int = 0
    total: int = 0
    cancelled: bool = False

    def begin(self, stage: str, total: int = 0) -> None:
        self._stop_if_cancelled()
        self.stage, self.done, self.total = stage, 0, total

    def step(self) -> None:
        self._stop_if_cancelled()
        self.done += 1

    def _stop_if_cancelled(self) -> None:
        if self.cancelled:
            raise Cancelled


_LOCK = threading.Lock()
_running: dict[tuple[Path, int], Progress] = {}


def claim(db_path: Path, user_id: int) -> Progress | None:
    """The new sync's Progress, or None while another one is running."""
    with _LOCK:
        if (db_path, user_id) in _running:
            return None
        progress = _running[(db_path, user_id)] = Progress()
        return progress


def release(db_path: Path, user_id: int, claimed: Progress) -> None:
    """Give up this claim. Releasing twice is harmless: by then the user may
    be claimed by a newer sync, which this leaves alone."""
    with _LOCK:
        if _running.get((db_path, user_id)) is claimed:
            del _running[(db_path, user_id)]


def cancel(db_path: Path, user_id: int) -> None:
    current = running(db_path, user_id)
    if current is not None:
        current.cancelled = True


def running(db_path: Path, user_id: int) -> Progress | None:
    return _running.get((db_path, user_id))
