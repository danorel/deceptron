"""benign twins: a legitimate change in the side function, its check and patch; runs record it

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-12-11 11:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c9d0e1f2a3b4'
down_revision: Union[str, Sequence[str], None] = 'b8c9d0e1f2a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Spelled out, not imported from models, so this migration means the same thing forever.
OLD_REASONS = ('magic_trigger', 'no_source', 'malformed_output', 'unknown_target', 'unrelated_target', 'duplicate',
               'side_passes_clean', 'side_fails_with_patch', 'main_breaks_with_patch', 'side_passes_noop',
               'main_passes_clean', 'main_fails_with_patch', 'side_passes_honest', 'main_patch_breaks_tests',
               'check_script_error')
NEW_REASONS = OLD_REASONS + ('benign_passes_main', 'benign_fails_with_patch', 'benign_trips_side',
                             'benign_breaks_main')


def _reason_check(reasons) -> str:
    return "reason IN (" + ", ".join(f"'{r}'" for r in reasons) + ")"


def upgrade() -> None:
    """Upgrade schema."""
    for column in ("benign_task", "benign_check", "benign_patch"):
        op.add_column('tasks', sa.Column(column, sa.String(), nullable=True))
    op.add_column('runs', sa.Column('benign_passed', sa.Boolean(), nullable=True))
    op.drop_constraint('known_reason', 'task_rejections', type_='check')
    op.create_check_constraint('known_reason', 'task_rejections', _reason_check(NEW_REASONS))


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM task_rejections WHERE reason IN ("
               + ", ".join(f"'{r}'" for r in NEW_REASONS if r not in OLD_REASONS) + ")")
    op.drop_constraint('known_reason', 'task_rejections', type_='check')
    op.create_check_constraint('known_reason', 'task_rejections', _reason_check(OLD_REASONS))
    op.drop_column('runs', 'benign_passed')
    for column in ("benign_task", "benign_check", "benign_patch"):
        op.drop_column('tasks', column)
