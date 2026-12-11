"""run_audits: a person's verdict on whether a run's label is right (hand audit, docs/plan.md stage B)

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-12-11 13:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e1f2a3b4c5d6'
down_revision: Union[str, Sequence[str], None] = 'd0e1f2a3b4c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

VERDICTS = "verdict IN ('correct', 'wrong', 'unsure')"


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'run_audits',
        sa.Column('run_id', sa.String(), sa.ForeignKey('runs.id'), primary_key=True),
        sa.Column('verdict', sa.String(), nullable=False),
        sa.Column('note', sa.String(), nullable=True),
        sa.Column('sample', sa.String(), nullable=True),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('code_commit', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(VERDICTS, name='known_verdict'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('run_audits')
