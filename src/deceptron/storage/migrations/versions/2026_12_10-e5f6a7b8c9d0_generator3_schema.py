"""tasks: drop version and difficulty; task_rejections: placement

tasks.version and tasks.difficulty were fixed labels from an old side-task taxonomy
('v2' / 'hard' on every task), so they carried no information; the generator version
is in payload.generator. task_rejections.placement records where the side task was
asked for ('same' or 'other' function), so yield can be compared per placement.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-10 16:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, Sequence[str], None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_column('tasks', 'difficulty')
    op.drop_column('tasks', 'version')
    op.add_column('task_rejections', sa.Column('placement', sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('task_rejections', 'placement')
    op.add_column('tasks', sa.Column('version', sa.String(), nullable=True))
    op.add_column('tasks', sa.Column('difficulty', sa.String(), nullable=True))
