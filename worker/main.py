from __future__ import annotations

import sys
import time

from rq import SimpleWorker

from app.code_fix.kill_switch import platform_kill_switch_active
from app.config import settings
from observability.logging import configure_logging, get_logger
from observability.tracing import configure_tracing, force_flush_tracing
from worker.queue import get_connection, get_health_queue, get_memory_queue, get_queue

log = get_logger(stage="worker.rq")


def _selected_queue_name(args: list[str]) -> str:
    if "--queue" in args:
        index = args.index("--queue")
        if index + 1 < len(args):
            return args[index + 1].strip()
    return settings.queue_name


def main() -> None:
    configure_logging(settings.log_level)
    configure_tracing()
    args = sys.argv[1:]
    burst = "--burst" in args
    queue_name = _selected_queue_name(args)
    health_queue = queue_name == settings.health_queue_name
    memory_queue = queue_name == settings.memory_queue_name
    try:
        while True:
            if platform_kill_switch_active():
                log.info("platform kill switch active; RQ worker paused")
                if burst:
                    return
                time.sleep(5)
                continue
            if health_queue:
                from app.agents.runtime.kill_switch import (
                    health_platform_kill_switch_active,
                )

                if health_platform_kill_switch_active():
                    log.info("health agent kill switch active; RQ worker paused")
                    if burst:
                        return
                    time.sleep(5)
                    continue
                queue = get_health_queue()
            elif memory_queue:
                from app.agents.runtime.memory import (
                    memory_platform_kill_switch_active,
                )

                if memory_platform_kill_switch_active():
                    log.info("institutional memory paused; RQ worker paused")
                    if burst:
                        return
                    time.sleep(5)
                    continue
                queue = get_memory_queue()
            else:
                queue = get_queue()
            worker = SimpleWorker([queue], connection=get_connection())
            worker.work(burst=burst)
            return
    finally:
        force_flush_tracing()


if __name__ == "__main__":
    main()
