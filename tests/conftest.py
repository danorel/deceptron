"""Shared fixtures: a migrated PostgreSQL test database (from docker-compose.yml)."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from deceptron.storage.models import Base

# ---- Constants ----
TEST_URL = "postgresql+psycopg://deceptron:deceptron@127.0.0.1:5432/deceptron_test"


# ---- Fixtures ----
@pytest.fixture(scope="session")
def _fixture_engine():
    """Empty test database migrated with the real Alembic migrations; DATABASE_URL
    points at it for the whole session. Skips if compose is not running."""
    engine = create_engine(TEST_URL)
    try:
        engine.connect().close()
    except OperationalError:
        pytest.skip("test database not reachable: run `docker compose up -d`")
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    env = pytest.MonkeyPatch()
    env.setenv("DATABASE_URL", TEST_URL)
    command.upgrade(Config(toml_file="pyproject.toml"), "head")
    yield engine
    env.undo()
    engine.dispose()


@pytest.fixture
def _fixture_db(_fixture_engine):
    """The test database, emptied before each test."""
    with _fixture_engine.begin() as conn:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return _fixture_engine
