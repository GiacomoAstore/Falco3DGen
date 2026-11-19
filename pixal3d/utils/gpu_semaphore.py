"""Thread-safe GPU execution semaphore and live busy/queue telemetry."""

from contextlib import contextmanager
import threading
from typing import Any, Dict, Iterator, List, Optional


class GpuBusyError(RuntimeError):
    """Raised when a non-blocking or timed GPU gate acquisition fails because the GPU is busy."""


class GpuExecutionGate:
    """
    Bounded-semaphore GPU gate that enforces bounded concurrency while exposing
    non-blocking queue and active-job telemetry via an independent state lock.
    """

    def __init__(self, max_concurrent: int = 1) -> None:
        if max_concurrent < 1:
            raise ValueError(f"max_concurrent must be >= 1, got {max_concurrent}")
        self._max_concurrent = int(max_concurrent)
        self._sem = threading.BoundedSemaphore(self._max_concurrent)
        # Keep telemetry state separate from the semaphore so status() never deadlocks
        # while a GPU job is running or queued.
        self._state_lock = threading.Lock()
        self._active_jobs: List[str] = []
        self._waiting: int = 0
        self._total_acquired: int = 0
        self._tls = threading.local()

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    @property
    def active_job(self) -> Optional[str]:
        with self._state_lock:
            return self._active_jobs[-1] if self._active_jobs else None

    @property
    def waiting_count(self) -> int:
        with self._state_lock:
            return self._waiting

    @property
    def is_busy(self) -> bool:
        with self._state_lock:
            return len(self._active_jobs) > 0

    def locked(self) -> bool:
        with self._state_lock:
            return len(self._active_jobs) >= self._max_concurrent

    def status(self) -> Dict[str, Any]:
        with self._state_lock:
            return {
                "gpu_busy": len(self._active_jobs) > 0,
                "gpu_active_job": self._active_jobs[-1] if self._active_jobs else None,
                "gpu_waiting": self._waiting,
                "gpu_max_concurrent": self._max_concurrent,
            }

    @contextmanager
    def acquire_job(
        self,
        job_name: str = "gpu_job",
        timeout: Optional[float] = None,
    ) -> Iterator[None]:
        clean_name = (job_name or "gpu_job").strip() or "gpu_job"
        with self._state_lock:
            self._waiting += 1

        acquired = False
        holder: Optional[str] = None
        try:
            if timeout is None:
                acquired = self._sem.acquire()
            elif timeout <= 0:
                acquired = self._sem.acquire(blocking=False)
            else:
                acquired = self._sem.acquire(blocking=True, timeout=float(timeout))
        finally:
            with self._state_lock:
                self._waiting = max(0, self._waiting - 1)
                if acquired:
                    self._active_jobs.append(clean_name)
                    self._total_acquired += 1
                else:
                    holder = self._active_jobs[-1] if self._active_jobs else None

        if not acquired:
            raise GpuBusyError(
                f"GPU occupata da '{holder or 'job attivo'}'; riprova al termine."
            )

        try:
            yield
        finally:
            with self._state_lock:
                if clean_name in self._active_jobs:
                    self._active_jobs.remove(clean_name)
                elif self._active_jobs:
                    self._active_jobs.pop()
            self._sem.release()

    @contextmanager
    def try_acquire_job(
        self,
        job_name: str = "gpu_job",
        timeout: float = 0.0,
    ) -> Iterator[None]:
        with self.acquire_job(job_name=job_name, timeout=timeout):
            yield

    def __enter__(self) -> "GpuExecutionGate":
        stack = getattr(self._tls, "cms", None)
        if stack is None:
            stack = []
            self._tls.cms = stack
        cm = self.acquire_job("gpu_job")
        cm.__enter__()
        stack.append(cm)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> Any:
        stack = getattr(self._tls, "cms", None)
        if not stack:
            return False
        cm = stack.pop()
        return cm.__exit__(exc_type, exc_val, exc_tb)
