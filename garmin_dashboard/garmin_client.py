import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

TOKEN_FILENAME = "garmin_tokens.json"

# What a garminconnect endpoint raises when Garmin, not our code, failed.
# Garmin.connectapi (which every GarminSource endpoint goes through) translates
# requests' ConnectionError/Timeout/HTTPError and a body that isn't JSON into
# these, so the raw transport exceptions never reach sync —
# tests/test_garmin_client.py pins that translation against the installed
# library. A 401 becomes AUTH_ERRORS instead: the tokens are dead and every
# later call will fail the same way, so that one is not an endpoint failure.
ENDPOINT_ERRORS: tuple[type[Exception], ...] = (
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)
AUTH_ERRORS: tuple[type[Exception], ...] = (GarminConnectAuthenticationError,)


class GarminLinkError(Exception):
    """Linking failed — bad credentials, bad MFA code, or Garmin refused."""


class TokenExpiredError(Exception):
    """Stored tokens are missing or no longer accepted; the user must relink."""


@dataclass
class LinkResult:
    status: Literal["linked", "mfa_required"]
    # The live Garmin client, only for status="mfa_required". resume_login()
    # reads MFA state off this instance, so it cannot be serialized.
    pending_client: Any | None = None
    display_name: str | None = None


def token_path(tokens_dir: Path, user_id: int) -> Path:
    return tokens_dir / str(user_id)


def forget_tokens(tokens_dir: Path, user_id: int) -> None:
    shutil.rmtree(token_path(tokens_dir, user_id), ignore_errors=True)


def _display_name(client: Any) -> str | None:
    return client.get_full_name() or getattr(client, "display_name", None)


def _persist_tokens(client: Any, tokens_dir: Path, user_id: int) -> None:
    # No mkdir here: Client.dump() creates the directory 0o700 and the file
    # 0o600 itself. Pre-creating it under the process umask would leave the
    # refresh token readable by other local users.
    client.client.dump(str(token_path(tokens_dir, user_id)))


def start_link(
    email: str,
    password: str,
    tokens_dir: Path,
    user_id: int,
    factory: Callable[..., Any] = Garmin,
) -> LinkResult:
    client = factory(email=email, password=password, return_on_mfa=True)
    try:
        status, _ = client.login()
    except Exception as exc:
        raise GarminLinkError(str(exc)) from exc
    if status == "needs_mfa":
        return LinkResult(status="mfa_required", pending_client=client)
    _persist_tokens(client, tokens_dir, user_id)
    return LinkResult(status="linked", display_name=_display_name(client))


def complete_mfa(
    client: Any, mfa_code: str, tokens_dir: Path, user_id: int
) -> LinkResult:
    """Finish MFA on the same client `start_link` returned.

    `client_state` is passed positionally because resume_login requires the
    argument, but the installed implementation ignores it — the MFA session
    lives on `client`.
    """
    try:
        client.resume_login({}, mfa_code)
    except Exception as exc:
        raise GarminLinkError(f"MFA verification failed: {exc}") from exc
    _persist_tokens(client, tokens_dir, user_id)
    return LinkResult(status="linked", display_name=_display_name(client))


def load_client(
    tokens_dir: Path, user_id: int, factory: Callable[..., Any] = Garmin
) -> Garmin:
    """A logged-in client. Garmin is sync's production GarminSource."""
    destination = token_path(tokens_dir, user_id)
    if not (destination / TOKEN_FILENAME).exists():
        raise TokenExpiredError(f"No stored Garmin tokens for user {user_id}")
    client = factory()
    try:
        client.login(tokenstore=str(destination))
    except Exception as exc:
        raise TokenExpiredError(f"Stored Garmin tokens rejected: {exc}") from exc
    return client
