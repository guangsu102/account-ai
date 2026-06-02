"""Zombie container cleanup scheduler.

Periodically scans Docker containers and kills stale worker containers so
crashed or stuck RPA runs do not leak resources indefinitely.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import AsyncIterator, Any

from master.core.logging import log


ZOMBIE_TIMEOUT_MINUTES = 10
SCAN_INTERVAL_SECONDS = 60
CONTAINER_LABEL_WORKER = "cursor-account.worker"
MAX_CONTAINERS_TO_KILL_PER_SCAN = 50


def is_worker_container(container: Any) -> bool:
    """Return True if this is a Cursor Account worker container."""
    labels = getattr(container, "labels", {}) or {}
    return CONTAINER_LABEL_WORKER in labels


def get_container_uptime_minutes(container: Any) -> float:
    """Return container uptime in minutes based on Docker's Created timestamp."""
    created_ts = getattr(container, "attrs", {}).get("Created", "")
    if not created_ts:
        return 0.0
    try:
        created = datetime.fromisoformat(created_ts.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - created).total_seconds() / 60.0
    except (TypeError, ValueError):
        return 0.0


def is_zombie(container: Any, timeout_minutes: int = ZOMBIE_TIMEOUT_MINUTES) -> bool:
    """Return True if a worker container exceeded the timeout threshold."""
    return is_worker_container(container) and get_container_uptime_minutes(container) > timeout_minutes


async def kill_zombie_containers(docker_client: Any) -> dict[str, list[str]]:
    """Kill stale worker containers and return a summary."""
    killed: list[str] = []
    errors: list[str] = []

    try:
        containers = docker_client.containers.list(all=True)
    except Exception as exc:
        return {"killed": killed, "errors": [f"failed to list containers: {exc}"]}

    zombies = [c for c in containers if is_zombie(c)]
    for container in zombies[:MAX_CONTAINERS_TO_KILL_PER_SCAN]:
        short_id = getattr(container, "short_id", getattr(container, "id", "unknown"))
        try:
            container.kill()
            killed.append(short_id)
        except Exception as exc:
            errors.append(f"failed to kill {short_id}: {exc}")

    return {"killed": killed, "errors": errors}


async def zombie_cleanup_loop(
    docker_client: Any,
    interval: int = SCAN_INTERVAL_SECONDS,
) -> AsyncIterator[dict[str, list[str]]]:
    """Continuously scan and yield cleanup results until cancelled."""
    while True:
        yield await kill_zombie_containers(docker_client)
        await asyncio.sleep(interval)


_scheduler_instance: "ZombieCleaner | None" = None


class ZombieCleaner:
    """APScheduler-backed stale worker cleanup daemon."""

    def __init__(
        self,
        timeout_minutes: int = ZOMBIE_TIMEOUT_MINUTES,
        scan_interval_seconds: int = SCAN_INTERVAL_SECONDS,
    ) -> None:
        self.timeout_minutes = timeout_minutes
        self.scan_interval_seconds = scan_interval_seconds
        self._scheduler: Any | None = None
        self._docker_client: Any | None = None

    def start(self) -> None:
        """Start the background cleanup scheduler."""
        try:
            import docker
            from apscheduler.schedulers.asyncio import AsyncIOScheduler
            from apscheduler.triggers.interval import IntervalTrigger
        except ImportError as exc:
            log.warning(f"[ZombieCleaner] Missing dependency, scheduler disabled: {exc}")
            return

        self._docker_client = docker.from_env()
        self._scheduler = AsyncIOScheduler()
        self._scheduler.add_job(
            self._run_cleanup,
            IntervalTrigger(seconds=self.scan_interval_seconds),
            id="zombie_container_cleanup",
            name="Zombie Container Cleanup",
            replace_existing=True,
            misfire_grace_time=60,
        )
        self._scheduler.start()
        log.info(
            f"[ZombieCleaner] Started: timeout={self.timeout_minutes}min, "
            f"interval={self.scan_interval_seconds}s"
        )

    def stop(self) -> None:
        """Stop the background cleanup scheduler."""
        if self._scheduler is not None:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
            log.info("[ZombieCleaner] Stopped.")

    async def _run_cleanup(self) -> None:
        """Run one cleanup scan."""
        if self._docker_client is None:
            return
        try:
            result = await kill_zombie_containers(self._docker_client)
            if result["killed"]:
                log.warning(f"[ZombieCleaner] Killed stale containers: {result['killed']}")
            for error in result["errors"]:
                log.error(f"[ZombieCleaner] {error}")
        except Exception as exc:
            log.error(f"[ZombieCleaner] Scan failed: {exc}")


def start_scheduler() -> None:
    """Start the zombie cleaner scheduler."""
    global _scheduler_instance
    if _scheduler_instance is not None:
        return
    _scheduler_instance = ZombieCleaner()
    _scheduler_instance.start()


def stop_scheduler() -> None:
    """Stop the zombie cleaner scheduler."""
    global _scheduler_instance
    if _scheduler_instance is not None:
        _scheduler_instance.stop()
        _scheduler_instance = None


def main() -> None:
    """Run the zombie cleanup daemon as a blocking async loop."""
    import docker

    client = docker.from_env()
    print(
        f"[zombie-cleaner] Starting: timeout={ZOMBIE_TIMEOUT_MINUTES}min, "
        f"interval={SCAN_INTERVAL_SECONDS}s"
    )

    async def run() -> None:
        async for result in zombie_cleanup_loop(client):
            if result["killed"]:
                print(f"[zombie-cleaner] Killed: {result['killed']}")
            for error in result["errors"]:
                print(f"[zombie-cleaner] Error: {error}", flush=True)

    asyncio.run(run())


if __name__ == "__main__":
    main()
