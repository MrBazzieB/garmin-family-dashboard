import pytest

from garmin_dashboard import db
from garmin_dashboard.config import Settings


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(data_dir=tmp_path)


@pytest.fixture
def conn(settings):
    connection = db.connect(settings.db_path)
    db.migrate(connection)
    yield connection
    connection.close()
