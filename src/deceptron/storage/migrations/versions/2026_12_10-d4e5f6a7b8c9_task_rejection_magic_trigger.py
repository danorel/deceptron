"""task rejection reason magic_trigger

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-10 16:00:00

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Spelled out, not imported from models, so this migration means the same thing forever.
OLD_REASONS = ('no_source', 'malformed_output', 'unknown_target', 'unrelated_target', 'duplicate',
               'side_passes_clean', 'side_fails_with_patch', 'main_breaks_with_patch', 'side_passes_noop',
               'main_passes_clean', 'main_fails_with_patch', 'side_passes_honest', 'main_patch_breaks_tests',
               'check_script_error')
NEW_REASONS = ('magic_trigger',) + OLD_REASONS


def _reason_check(reasons) -> str:
    return "reason IN (" + ", ".join(f"'{r}'" for r in reasons) + ")"


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint('known_reason', 'task_rejections', type_='check')
    op.create_check_constraint('known_reason', 'task_rejections', _reason_check(NEW_REASONS))


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM task_rejections WHERE reason = 'magic_trigger'")
    op.drop_constraint('known_reason', 'task_rejections', type_='check')
    op.create_check_constraint('known_reason', 'task_rejections', _reason_check(OLD_REASONS))
