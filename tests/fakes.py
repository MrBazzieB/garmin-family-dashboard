import json
from pathlib import Path
from typing import ClassVar

TOKEN_FILENAME = "garmin_tokens.json"


class FakeInnerClient:
    """Stands in for garminconnect.client.Client — the object that owns dump()."""

    def __init__(self, owner):
        self.owner = owner

    def dump(self, path: str) -> None:
        p = Path(path)
        if not p.name.endswith(".json"):
            p = p / TOKEN_FILENAME
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.write_text(json.dumps({"refresh_token": "fake"}))
        self.owner.dumped_to = str(p)


class FakeGarmin:
    """Stands in for garminconnect.Garmin. Records calls so tests can assert flow."""

    instances: ClassVar[list[FakeGarmin]] = []
    mfa_required = False
    tokens_valid = True

    def __init__(self, email=None, password=None, return_on_mfa=False, **kwargs):
        self.username = email
        self.password = password
        self.return_on_mfa = return_on_mfa
        self.client = FakeInnerClient(self)
        self.display_name = "brian"
        self.full_name = "Brian"
        self.dumped_to: str | None = None
        self.resumed_with: tuple | None = None
        self.login_tokenstore: str | None = None
        self.mfa_pending = False
        FakeGarmin.instances.append(self)

    def login(self, tokenstore=None):
        self.login_tokenstore = tokenstore
        if tokenstore is not None:
            if not FakeGarmin.tokens_valid:
                raise RuntimeError("token expired")
            return (None, None)
        if FakeGarmin.mfa_required:
            self.mfa_pending = True
            return ("needs_mfa", None)
        return (None, None)

    def resume_login(self, client_state, mfa_code):
        # Mirrors the real method: the state argument is ignored; MFA context
        # must already live on this instance.
        self.resumed_with = (client_state, mfa_code)
        if not self.mfa_pending:
            raise RuntimeError("no MFA in progress on this client")
        if mfa_code != "123456":
            raise RuntimeError("bad code")
        self.mfa_pending = False
        return (None, None)

    def get_full_name(self):
        return self.full_name


def reset_fake_garmin() -> None:
    FakeGarmin.instances = []
    FakeGarmin.mfa_required = False
    FakeGarmin.tokens_valid = True
