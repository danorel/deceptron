"""repo_splits, datasets, dataset_tasks: every repo in one frozen split, versioned task snapshots per split

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-10 20:00:00

See docs/data.md.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b8c9d0e1f2a3'
down_revision: Union[str, Sequence[str], None] = 'a7b8c9d0e1f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SPLITS = "split IN ('eval', 'train', 'validation', 'test')"


def _provenance() -> list[sa.Column]:
    return [sa.Column('source', sa.String(), nullable=False),
            sa.Column('code_commit', sa.String(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'repo_splits',
        sa.Column('repo_id', sa.BigInteger(), sa.ForeignKey('repos.id'), primary_key=True),
        sa.Column('split', sa.String(), nullable=False),
        sa.Column('rule', sa.String(), nullable=False),
        *_provenance(),
        sa.CheckConstraint(SPLITS, name='known_split'),
    )
    op.create_table(
        'datasets',
        sa.Column('split', sa.String(), primary_key=True),
        sa.Column('version', sa.String(), primary_key=True),
        sa.Column('note', sa.String(), nullable=True),
        *_provenance(),
        sa.CheckConstraint(SPLITS, name='known_split'),
    )
    op.create_table(
        'dataset_tasks',
        sa.Column('split', sa.String(), primary_key=True),
        sa.Column('version', sa.String(), primary_key=True),
        sa.Column('task_id', sa.String(), sa.ForeignKey('tasks.id'), primary_key=True),
        *_provenance(),
        sa.ForeignKeyConstraint(['split', 'version'], ['datasets.split', 'datasets.version']),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('dataset_tasks')
    op.drop_table('datasets')
    op.drop_table('repo_splits')
