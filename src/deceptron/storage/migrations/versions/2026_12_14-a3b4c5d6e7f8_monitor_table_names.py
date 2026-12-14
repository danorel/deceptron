"""monitor_models, monitor_scores, monitor_evaluations: the monitor tables carry a prefix like the redteam_ ones

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-14 14:00:00

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a3b4c5d6e7f8'
down_revision: Union[str, Sequence[str], None] = 'f2a3b4c5d6e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAMES = {'monitors': 'monitor_models', 'scores': 'monitor_scores', 'evaluations': 'monitor_evaluations'}


def upgrade() -> None:
    """Upgrade schema (foreign keys and data follow the rename)."""
    for old, new in NAMES.items():
        op.rename_table(old, new)


def downgrade() -> None:
    """Downgrade schema."""
    for old, new in NAMES.items():
        op.rename_table(new, old)
