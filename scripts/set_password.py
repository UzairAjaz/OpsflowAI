"""Set a password for an existing OpsFlow user.

Usage:
    python -m scripts.set_password --email user@example.com
    python -m scripts.set_password --email user@example.com --password "..."

Use this once after upgrading an existing single-tenant deployment, because
legacy users were created without password hashes.
"""

from __future__ import annotations

import argparse
import getpass
from datetime import datetime, timezone

from sqlalchemy import func, select

from api.services.auth import hash_password, normalize_role
from db.models import Membership, User
from db.session import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser(description="Set an OpsFlow user password")
    parser.add_argument("--email", required=True, help="User email")
    parser.add_argument(
        "--password",
        default=None,
        help="New password (omit to be prompted securely)",
    )
    parser.add_argument("--name", default=None, help="Optional display name")
    args = parser.parse_args()

    password = args.password or getpass.getpass("New password: ")
    if not password:
        raise SystemExit("Password cannot be empty")

    email = args.email.strip().lower()
    with SessionLocal() as session:
        user = session.execute(
            select(User).where(func.lower(User.email) == email)
        ).scalar_one_or_none()
        if user is None:
            raise SystemExit(f"User not found: {email}")

        user.password_hash = hash_password(password)
        user.is_active = True
        if user.email_verified_at is None:
            user.email_verified_at = datetime.now(timezone.utc)
        if args.name:
            user.display_name = args.name
        if session.execute(
            select(Membership).where(
                Membership.user_id == user.user_id,
                Membership.tenant_id == user.tenant_id,
            )
        ).scalar_one_or_none() is None:
            session.add(
                Membership(
                    user_id=user.user_id,
                    tenant_id=user.tenant_id,
                    role=normalize_role(user.role),
                    status="active",
                )
            )
        session.commit()

    print(f"Password updated for {email}")


if __name__ == "__main__":
    main()
