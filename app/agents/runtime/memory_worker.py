from __future__ import annotations

import argparse
import json
import sys

from app.agents.runtime.memory import backfill_memory
from app.config import settings
from observability.logging import configure_logging, get_logger
from observability.tracing import configure_tracing, force_flush_tracing

log = get_logger(stage="agents.memory.worker")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill OpsFlow institutional memory from existing records"
    )
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Ingest existing incidents, fixes, health findings, and fix outcomes",
    )
    parser.add_argument("--tenant-id", help="Limit backfill to one tenant")
    parser.add_argument("--incident-limit", type=int, default=None)
    parser.add_argument("--health-limit", type=int, default=None)
    args = parser.parse_args()

    configure_logging(settings.log_level)
    configure_tracing()
    try:
        if args.backfill or len(sys.argv) == 1:
            result = backfill_memory(
                tenant_id=args.tenant_id,
                incident_limit=args.incident_limit,
                health_limit=args.health_limit,
            )
            print(json.dumps(result, indent=2, default=str))
            return
        parser.print_help()
    finally:
        force_flush_tracing()


if __name__ == "__main__":
    main()
