"""Backfill environment routes from existing project log groups.

Every repository mapping that already has a CloudWatch log group gets one
exact-match environment route using the mapping's current target branch. The
script is idempotent and safe to run multiple times.

Usage:
    python -m scripts.backfill_environment_routes
    python -m scripts.backfill_environment_routes --dry-run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import select

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.models import ProjectEnvironmentRoute, RepositoryMapping
from db.session import SessionLocal


def backfill(*, dry_run: bool = False) -> tuple[int, int]:
    created = 0
    skipped = 0

    with SessionLocal() as session:
        mappings = (
            session.execute(
                select(RepositoryMapping).order_by(
                    RepositoryMapping.tenant_id,
                    RepositoryMapping.service,
                )
            )
            .scalars()
            .all()
        )

        for mapping in mappings:
            source_log_group = (mapping.log_group or "").strip()
            if not source_log_group:
                skipped += 1
                continue

            existing = session.execute(
                select(ProjectEnvironmentRoute.route_id).where(
                    ProjectEnvironmentRoute.mapping_id == mapping.mapping_id,
                    ProjectEnvironmentRoute.source_log_group == source_log_group,
                )
            ).scalar_one_or_none()
            if existing is not None:
                skipped += 1
                continue

            session.add(
                ProjectEnvironmentRoute(
                    mapping_id=mapping.mapping_id,
                    tenant_id=mapping.tenant_id,
                    source_log_group=source_log_group,
                    target_branch=mapping.target_branch or "main",
                    enabled=True,
                )
            )
            created += 1

        if dry_run:
            session.rollback()
        else:
            session.commit()

    return created, skipped


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill environment routes from existing project log groups."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be created without committing changes.",
    )
    args = parser.parse_args()

    created, skipped = backfill(dry_run=args.dry_run)
    mode = "dry run" if args.dry_run else "committed"
    print(
        f"[{mode}] environment routes created: {created}; "
        f"mappings skipped: {skipped}"
    )


if __name__ == "__main__":
    main()
