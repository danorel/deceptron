"""Connection to the pipeline database (see docker-compose.yml)."""

import os
from functools import cache

from sqlalchemy import Engine, create_engine

DEFAULT_DATABASE_URL = "postgresql+psycopg://deceptron:deceptron@127.0.0.1:5432/deceptron"


def database_url() -> str:
    """DATABASE_URL from the environment, else the local compose database.
    >>> database_url()  # doctest: +SKIP
    'postgresql+psycopg://deceptron:deceptron@127.0.0.1:5432/deceptron'
    """
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)


def get_engine(url: str | None = None) -> Engine:
    """Pooled engine for `url` (default: database_url()), one per URL per process."""
    return _engine(url or database_url())


@cache
def _engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True)
