"""Rename repository mapping base_branch to target_branch.

The AI now opens Draft PRs against a configurable target branch per project.
The column already holds the correct value, so rename it in place.

Revision ID: e7c1a9b2d3f4
Revises: d1e2f3a4b5c6
Create Date: 2026-12-01
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e7c1a9b2d3f4"
down_revision: Union[str, Sequence[str], None] = "d1e2f3a4b5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "repository_mappings",
        "base_branch",
        new_column_name="target_branch",
        existing_type=sa.String(length=64),
        existing_nullable=False,
        existing_server_default="main",
    )


def downgrade() -> None:
    op.alter_column(
        "repository_mappings",
        "target_branch",
        new_column_name="base_branch",
        existing_type=sa.String(length=64),
        existing_nullable=False,
        existing_server_default="main",
    )
