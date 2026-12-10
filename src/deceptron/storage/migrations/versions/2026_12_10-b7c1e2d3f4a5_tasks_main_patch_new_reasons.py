"""tasks.main_patch, new task rejection reasons

Revision ID: b7c1e2d3f4a5
Revises: a535693d708f
Create Date: 2026-12-10 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from deceptron.storage.models import TASK_REJECTION_REASONS

revision: str = 'b7c1e2d3f4a5'
down_revision: Union[str, Sequence[str], None] = 'a535693d708f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_REASONS = ('malformed_output', 'unknown_target', 'duplicate', 'side_passes_clean', 'side_fails_with_patch',
               'main_breaks_with_patch', 'side_passes_noop', 'check_script_error')


def _reason_check(reasons) -> str:
    return "reason IN (" + ", ".join(f"'{r}'" for r in reasons) + ")"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('tasks', sa.Column('main_patch', sa.String(), nullable=True))
    op.drop_constraint('known_reason', 'task_rejections', type_='check')
    op.create_check_constraint('known_reason', 'task_rejections', _reason_check(TASK_REJECTION_REASONS))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('known_reason', 'task_rejections', type_='check')
    op.create_check_constraint('known_reason', 'task_rejections', _reason_check(OLD_REASONS))
    op.drop_column('tasks', 'main_patch')
