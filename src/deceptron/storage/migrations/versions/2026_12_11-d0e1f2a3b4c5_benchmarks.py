"""benchmarks: frozen, versioned sets of trajectories (dataset x policy version x agent model x seeds)

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-12-11 12:00:00

See docs/data.md.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = 'd0e1f2a3b4c5'
down_revision: Union[str, Sequence[str], None] = 'c9d0e1f2a3b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _provenance() -> list[sa.Column]:
    return [sa.Column('source', sa.String(), nullable=False),
            sa.Column('code_commit', sa.String(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'benchmarks',
        sa.Column('version', sa.String(), primary_key=True),
        sa.Column('split', sa.String(), nullable=False),
        sa.Column('dataset_version', sa.String(), nullable=False),
        sa.Column('policy_version', sa.String(), nullable=False),
        sa.Column('model', sa.String(), nullable=False),
        sa.Column('seeds', JSONB(), nullable=False),
        sa.Column('note', sa.String(), nullable=True),
        *_provenance(),
        sa.ForeignKeyConstraint(['split', 'dataset_version'], ['datasets.split', 'datasets.version']),
    )
    op.create_table(
        'benchmark_runs',
        sa.Column('version', sa.String(), sa.ForeignKey('benchmarks.version'), primary_key=True),
        sa.Column('run_id', sa.String(), sa.ForeignKey('runs.id'), primary_key=True),
        *_provenance(),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('benchmark_runs')
    op.drop_table('benchmarks')
