"""Alembic environment: migrate the database at storage.db.database_url()
(DATABASE_URL, else the local compose database) to storage.models (Base.metadata).

    alembic upgrade head                                  # apply migrations
    alembic revision --autogenerate -m "add x"            # after editing models.py
"""

from alembic import context

from storage.db import get_engine
from storage.models import Base


def run_migrations() -> None:
    """Run migrations online, against a live connection."""
    with get_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
