"""Rename the regressed incident state to resurfaced.

Revision ID: e1f2a3b4c5d6
Revises: a4d9c2e7f1b3
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "e1f2a3b4c5d6"
down_revision: Union[str, Sequence[str], None] = "a4d9c2e7f1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE incidents SET status = 'resurfaced' WHERE status = 'regressed'")
    op.execute(
        "UPDATE incidents SET verification_status = 'resurfaced' "
        "WHERE verification_status = 'regressed'"
    )
    op.execute(
        "UPDATE incidents SET fix_status = 'resurfaced' "
        "WHERE fix_status = 'regressed'"
    )
    op.execute(
        "UPDATE audit_logs SET action = 'verification.resurfaced' "
        "WHERE action = 'verification.regressed'"
    )
    op.execute(
        "UPDATE audit_logs "
        "SET details = jsonb_set(details, '{status}', '\"resurfaced\"'::jsonb) "
        "WHERE details->>'status' = 'regressed'"
    )


def downgrade() -> None:
    op.execute("UPDATE incidents SET status = 'regressed' WHERE status = 'resurfaced'")
    op.execute(
        "UPDATE incidents SET verification_status = 'regressed' "
        "WHERE verification_status = 'resurfaced'"
    )
    op.execute(
        "UPDATE incidents SET fix_status = 'regressed' "
        "WHERE fix_status = 'resurfaced'"
    )
    op.execute(
        "UPDATE audit_logs SET action = 'verification.regressed' "
        "WHERE action = 'verification.resurfaced'"
    )
    op.execute(
        "UPDATE audit_logs "
        "SET details = jsonb_set(details, '{status}', '\"regressed\"'::jsonb) "
        "WHERE details->>'status' = 'resurfaced'"
    )
