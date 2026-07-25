import pytest

from garmin_dashboard import garmin_client
from tests.fakes import FakeGarmin, reset_fake_garmin


@pytest.fixture(autouse=True)
def reset_fake():
    reset_fake_garmin()


def test_successful_link_writes_tokens_under_the_users_own_directory(tmp_path):
    result = garmin_client.start_link(
        "a@b.com", "pw", tokens_dir=tmp_path, user_id=7, factory=FakeGarmin
    )
    assert result.status == "linked"
    assert result.display_name == "Brian"
    assert (tmp_path / "7" / "garmin_tokens.json").exists()


def test_tokens_are_written_by_the_library_not_pre_created_by_us(tmp_path):
    """dump() creates the dir 0o700 and the file 0o600. If we mkdir first with a
    default umask, the refresh token can land world-readable (GHSA-wjhr-76vg-2hvc)."""
    garmin_client.start_link(
        "a@b.com", "pw", tokens_dir=tmp_path, user_id=7, factory=FakeGarmin
    )
    assert (tmp_path / "7").stat().st_mode & 0o777 == 0o700


def test_link_requiring_mfa_returns_the_live_client_without_writing_tokens(tmp_path):
    FakeGarmin.mfa_required = True
    result = garmin_client.start_link(
        "a@b.com", "pw", tokens_dir=tmp_path, user_id=7, factory=FakeGarmin
    )
    assert result.status == "mfa_required"
    assert result.pending_client is FakeGarmin.instances[-1]
    assert not (tmp_path / "7").exists()


def test_complete_mfa_resumes_the_same_client_and_writes_tokens(tmp_path):
    """resume_login() reads MFA state off the instance, so completing MFA on a
    freshly constructed client is impossible — the live object must be reused."""
    FakeGarmin.mfa_required = True
    started = garmin_client.start_link(
        "a@b.com", "pw", tokens_dir=tmp_path, user_id=7, factory=FakeGarmin
    )
    before = len(FakeGarmin.instances)
    result = garmin_client.complete_mfa(
        started.pending_client, mfa_code="123456", tokens_dir=tmp_path, user_id=7
    )
    assert result.status == "linked"
    assert len(FakeGarmin.instances) == before, "must not construct a second client"
    assert (tmp_path / "7" / "garmin_tokens.json").exists()


def test_wrong_mfa_code_raises_link_error(tmp_path):
    FakeGarmin.mfa_required = True
    started = garmin_client.start_link(
        "a@b.com", "pw", tokens_dir=tmp_path, user_id=7, factory=FakeGarmin
    )
    with pytest.raises(garmin_client.GarminLinkError):
        garmin_client.complete_mfa(
            started.pending_client, mfa_code="000000", tokens_dir=tmp_path, user_id=7
        )
    assert not (tmp_path / "7").exists()


def test_bad_credentials_raise_link_error(tmp_path):
    class Rejecting(FakeGarmin):
        def login(self, tokenstore=None):
            raise RuntimeError("401 Unauthorized")

    with pytest.raises(garmin_client.GarminLinkError):
        garmin_client.start_link(
            "a@b.com", "bad", tokens_dir=tmp_path, user_id=7, factory=Rejecting
        )


def test_load_client_uses_the_stored_tokens_not_credentials(tmp_path):
    garmin_client.start_link(
        "a@b.com", "pw", tokens_dir=tmp_path, user_id=7, factory=FakeGarmin
    )
    client = garmin_client.load_client(tmp_path, 7, factory=FakeGarmin)
    assert client.login_tokenstore == str(tmp_path / "7")
    assert client.username is None, "loading must not require Garmin credentials"


def test_load_client_raises_token_expired_when_tokens_are_missing(tmp_path):
    with pytest.raises(garmin_client.TokenExpiredError):
        garmin_client.load_client(tmp_path, 99, factory=FakeGarmin)


def test_load_client_raises_token_expired_when_tokens_are_rejected(tmp_path):
    garmin_client.start_link(
        "a@b.com", "pw", tokens_dir=tmp_path, user_id=7, factory=FakeGarmin
    )
    FakeGarmin.tokens_valid = False
    with pytest.raises(garmin_client.TokenExpiredError):
        garmin_client.load_client(tmp_path, 7, factory=FakeGarmin)
