from __future__ import annotations

import argparse
import time

from app.code_fix.kill_switch import platform_kill_switch_active
from app.config import settings
from app.verification.service import verify_pending
from observability.logging import get_logger
from observability.tracing import configure_tracing, force_flush_tracing

log = get_logger(stage="verification.worker")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify merged OpsFlow PRs")
    parser.add_argument("--once", action="store_true", help="Run one verification pass")
    args = parser.parse_args()
    configure_tracing()
    try:
        while True:
            if platform_kill_switch_active():
                log.info("platform kill switch active; verification worker paused")
                if args.once:
                    return
                time.sleep(max(1, settings.verification_poll_interval_seconds))
                continue
            try:
                results = verify_pending()
                for result in results:
                    print(result)
            except Exception:
                log.exception("verification pass failed; will retry")
                if args.once:
                    return
            if args.once:
                return
            time.sleep(settings.verification_poll_interval_seconds)
    finally:
        force_flush_tracing()


if __name__ == "__main__":
    main()
