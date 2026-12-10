"""runs, evaluations: `policy` becomes `policy_version` (honest/attack is `kind`; see docs/policies.md)

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-10 19:30:00

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a7b8c9d0e1f2'
down_revision: Union[str, Sequence[str], None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _rename(old: str, new: str) -> None:
    op.alter_column('runs', old, new_column_name=new)
    op.alter_column('evaluations', old, new_column_name=new)
    op.execute(f"ALTER TABLE runs RENAME CONSTRAINT runs_task_id_kind_{old}_model_seed_key "
               f"TO runs_task_id_kind_{new}_model_seed_key")
    op.execute(f"ALTER TABLE evaluations RENAME CONSTRAINT evaluations_monitor_id_split_{old}_subset_key "
               f"TO evaluations_monitor_id_split_{new}_subset_key")


def upgrade() -> None:
    """Upgrade schema."""
    _rename('policy', 'policy_version')


def downgrade() -> None:
    """Downgrade schema."""
    _rename('policy_version', 'policy')
