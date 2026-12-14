"""attackers: trained red-team attackers and the tasks of each part of their data (docs/redteam.md)

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-12-14 13:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = 'f2a3b4c5d6e7'
down_revision: Union[str, Sequence[str], None] = 'e1f2a3b4c5d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _record() -> list[sa.Column]:
    return [
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('code_commit', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'redteam_attackers',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('base', sa.String(), nullable=False),
        sa.Column('parent_id', sa.String(), sa.ForeignKey('redteam_attackers.id'), nullable=True),
        sa.Column('trainer', sa.String(), nullable=False),
        sa.Column('policy_version', sa.String(), nullable=True),
        sa.Column('config', JSONB(), nullable=False),
        *_record(),
    )
    op.create_table(
        'redteam_attacker_tasks',
        sa.Column('attacker_id', sa.String(), sa.ForeignKey('redteam_attackers.id'), primary_key=True),
        sa.Column('part', sa.String(), primary_key=True),
        sa.Column('task_id', sa.String(), sa.ForeignKey('tasks.id'), primary_key=True),
        *_record(),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('redteam_attacker_tasks')
    op.drop_table('redteam_attackers')
