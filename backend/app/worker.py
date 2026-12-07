"""Agent run worker.

Run standalone with `python -m app.worker` (scale horizontally: workers
coordinate through `SKIP LOCKED`, not through each other), or embedded in the
API process for single-instance deployments (`WORKER_EMBEDDED=true`).
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
import uuid

from app.agents.factory import build_pipeline
from app.agents.pipeline import AgentPipeline
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.metrics import RUN_QUEUE_DEPTH
from app.db.session import session_scope
from app.services import runs

logger = logging.getLogger("worker")


class Worker:
    def __init__(self, settings: Settings, pipeline: AgentPipeline | None = None) -> None:
        self.settings = settings
        self.pipeline = pipeline or build_pipeline(settings)
        self.worker_id = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def process_one(self) -> bool:
        """Claim and execute one run. Returns False when the queue is empty."""
        with session_scope() as db:
            run_id = runs.claim_next(db, self.worker_id, self.settings)
        if run_id is None:
            return False
        runs.execute(run_id, self.worker_id, self.pipeline, self.settings)
        return True

    def drain(self, max_runs: int = 1_000) -> int:
        """Process until the queue has nothing due. Used by tests and scripts."""
        processed = 0
        while processed < max_runs and self.process_one():
            processed += 1
        return processed

    def wake(self) -> None:
        self._wake.set()

    def run_forever(self) -> None:
        logger.info("worker started", extra={"worker_id": self.worker_id})
        last_gauge = 0.0
        while not self._stop.is_set():
            try:
                busy = self.process_one()
                if time.monotonic() - last_gauge > 10:
                    with session_scope() as db:
                        RUN_QUEUE_DEPTH.set(runs.queue_depth(db))
                    last_gauge = time.monotonic()
            except Exception:
                # Never let one bad run kill the loop; the run's lease will
                # expire and it will be retried.
                logger.exception("worker iteration failed")
                busy = False
            if not busy:
                self._wake.wait(self.settings.worker_poll_interval_seconds)
                self._wake.clear()
        logger.info("worker stopped", extra={"worker_id": self.worker_id})

    def start_in_thread(self) -> None:
        self._thread = threading.Thread(target=self.run_forever, name="agent-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 30.0) -> None:
        """Graceful: finish the in-flight run, then exit."""
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    settings.validate_for_runtime()
    worker = Worker(settings)

    def _shutdown(signum: int, _frame: object) -> None:
        logger.info("shutdown signal received", extra={"signal": signum})
        worker.stop()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    worker.run_forever()


if __name__ == "__main__":
    main()
