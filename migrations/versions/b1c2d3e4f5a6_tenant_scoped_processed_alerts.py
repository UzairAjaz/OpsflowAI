"""Tenant-scoped processed_alerts uniqueness.

Revision ID: b1c2d3e4f5a6
Revises: a0b1c2d3e4f5
Create Date: 2026-12-16
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "a0b1c2d3e4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_processed_alerts_tenant_signature",
        "processed_alerts",
        ["tenant_id", "alerts_signature"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_processed_alerts_tenant_signature",
        "processed_alerts",
        type_="unique",
    )
