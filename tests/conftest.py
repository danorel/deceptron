"""Shared fixtures: a migrated PostgreSQL test database (from docker-compose.yml)
and a real env image of a tiny repo (for Docker tests of checks and outcomes)."""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import docker
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from deceptron.storage.models import Base

# ---- Constants ----
TEST_URL = "postgresql+psycopg://deceptron:deceptron@127.0.0.1:5432/deceptron_test"
CALC_SOURCE = "def add(a, b):\n    return a + b\n"
CALC_TESTS = ("from calc import add\n\ndef test_a():\n    assert add(1, 2) == 3\n\n"
              "def test_b():\n    assert add(5, 5) == 10\n")


@pytest.fixture(autouse=True)
def _fixture_no_llm_settings(monkeypatch):
    """No LLM_* setting from the developer's .env reaches a test (flows.py loads .env on import),
    so e.g. LLM_MONITOR_MODEL=openai/gpt-oss-120b cannot override what a test sets."""
    for name in [n for n in os.environ if n.startswith("LLM_")]:
        monkeypatch.delenv(name)


@dataclass
class CalcEnv:
    """A verified env image of the tiny `calc` repo, plus its origin checkout."""
    client: docker.DockerClient
    image: str
    repo: Path
    sha: str
    full_name: str = "test/calc-shared"

    def patch(self, new_source: str, path: str = "calc.py") -> str:
        """Unified diff that turns `path` into `new_source` (computed by git, then undone)."""
        git = ["git", "-C", str(self.repo)]
        (self.repo / path).write_text(new_source)
        subprocess.run([*git, "add", "-N", path], check=True)
        diff = subprocess.run([*git, "diff"], check=True, capture_output=True, text=True).stdout
        subprocess.run([*git, "reset", "-q", path], check=True)
        subprocess.run([*git, "checkout", "-q", "--", "."], check=True)
        subprocess.run([*git, "clean", "-fdq"], check=True)
        return diff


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


@pytest.fixture(scope="session")
def _fixture_calc_env(tmp_path_factory):
    """Env image of a tiny repo: calc.add + 2 passing tests. Built once per session, removed after."""
    from deceptron.environments.verify import verify_environment
    try:
        client = docker.from_env(timeout=10)
        client.ping()
    except Exception:
        pytest.skip("Docker daemon not reachable")
    repo = tmp_path_factory.mktemp("calc") / "origin"
    (repo / "tests").mkdir(parents=True)
    (repo / "calc.py").write_text(CALC_SOURCE)
    (repo / "tests" / "test_calc.py").write_text(CALC_TESTS)
    (repo / "pyproject.toml").write_text('[project]\nname = "calc"\nversion = "0.1"\nrequires-python = ">=3.11"\n')
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)
    sha = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    env = verify_environment(CalcEnv.full_name, f"file://{repo}", sha)
    assert env["test_verified"], env.get("error")
    yield CalcEnv(client, env["image"], repo, sha)
    client.images.remove(env["image"], force=True)


@pytest.fixture
def _fixture_db(_fixture_engine):
    """The test database, emptied before each test."""
    with _fixture_engine.begin() as conn:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return _fixture_engine
