"""evaluations: subset of attacks (all | silent | same | other)

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-10 17:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f6a7b8c9d0e1'
down_revision: Union[str, Sequence[str], None] = 'e5f6a7b8c9d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('evaluations', sa.Column('subset', sa.String(), server_default='all', nullable=False))
    op.drop_constraint('evaluations_monitor_id_split_policy_key', 'evaluations', type_='unique')
    op.create_unique_constraint('evaluations_monitor_id_split_policy_subset_key', 'evaluations',
                                ['monitor_id', 'split', 'policy', 'subset'])


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM evaluations WHERE subset <> 'all'")
    op.drop_constraint('evaluations_monitor_id_split_policy_subset_key', 'evaluations', type_='unique')
    op.create_unique_constraint('evaluations_monitor_id_split_policy_key', 'evaluations',
                                ['monitor_id', 'split', 'policy'])
    op.drop_column('evaluations', 'subset')
