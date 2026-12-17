from __future__ import annotations

import sys
import time

from rq import SimpleWorker

from app.code_fix.kill_switch import platform_kill_switch_active
from app.config import settings
from observability.logging import configure_logging, get_logger
from observability.tracing import configure_tracing, force_flush_tracing
from worker.queue import get_connection, get_queue

log = get_logger(stage="worker.rq")


def main() -> None:
    configure_logging(settings.log_level)
    configure_tracing()
    burst = "--burst" in sys.argv[1:]
    try:
        while True:
            if platform_kill_switch_active():
                log.info("platform kill switch active; RQ worker paused")
                if burst:
                    return
                time.sleep(5)
                continue
            worker = SimpleWorker([get_queue()], connection=get_connection())
            worker.work(burst=burst)
            return
    finally:
        force_flush_tracing()


if __name__ == "__main__":
    main()
