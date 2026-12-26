from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL

from backend.db.connection import ROOT, build_engine


@pytest.fixture
def database(monkeypatch):
    with TemporaryDirectory(prefix="applymind-test-") as directory:
        path = Path(directory) / "tracker.db"
        monkeypatch.setenv("DATABASE_URL", str(URL.create("sqlite", database=str(path))))
        config = Config(str(ROOT / "alembic.ini"))
        command.upgrade(config, "head")
        engine = build_engine()
        try:
            yield engine, config
        finally:
            engine.dispose()
    assert not path.exists()
