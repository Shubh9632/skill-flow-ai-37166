"""
circuit_breaker.py — Simple async circuit breaker for external API calls.

States:
  CLOSED  → requests pass through normally
  OPEN    → requests immediately fail with CircuitOpenError (no network call)
  HALF_OPEN → one probe request is allowed through; success → CLOSED, fail → OPEN

Usage:
    cb = CircuitBreaker(name="groq", failure_threshold=5, recovery_timeout=30)

    async with cb:
        response = await call_external_api()

    # Or functional style:
    result = await cb.call(my_coroutine())
"""

import asyncio
import logging
import time
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    CLOSED    = "closed"
    OPEN      = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(Exception):
    """Raised when a call is blocked because the circuit is OPEN."""
    def __init__(self, circuit_name: str, retry_after: int):
        self.circuit_name = circuit_name
        self.retry_after  = retry_after
        super().__init__(f"Circuit '{circuit_name}' is OPEN. Retry after {retry_after}s.")


class CircuitBreaker:
    """
    Thread-safe (asyncio) circuit breaker.

    Args:
        name:              Identifier used in logs.
        failure_threshold: How many consecutive failures before opening.
        recovery_timeout:  Seconds to wait in OPEN state before probing.
        success_threshold: How many consecutive successes in HALF_OPEN to close.
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        recovery_timeout:  int = 30,
        success_threshold: int = 2,
    ):
        self.name              = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout  = recovery_timeout
        self.success_threshold = success_threshold

        self._state            = CircuitState.CLOSED
        self._failure_count    = 0
        self._success_count    = 0
        self._opened_at: Optional[float] = None
        self._lock             = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        return self._state

    @property
    def is_open(self) -> bool:
        return self._state == CircuitState.OPEN

    def _retry_after(self) -> int:
        if self._opened_at is None:
            return 0
        elapsed = time.monotonic() - self._opened_at
        return max(0, int(self.recovery_timeout - elapsed))

    async def _check_state(self) -> None:
        async with self._lock:
            if self._state == CircuitState.OPEN:
                elapsed = time.monotonic() - (self._opened_at or 0)
                if elapsed >= self.recovery_timeout:
                    self._state = CircuitState.HALF_OPEN
                    self._success_count = 0
                    logger.info("Circuit '%s' → HALF_OPEN (probing)", self.name)
                else:
                    raise CircuitOpenError(self.name, self._retry_after())

    async def _on_success(self) -> None:
        async with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self.success_threshold:
                    self._state         = CircuitState.CLOSED
                    self._failure_count = 0
                    self._opened_at     = None
                    logger.info("Circuit '%s' → CLOSED (recovered)", self.name)
                    asyncio.create_task(self._record_state("closed"))
            elif self._state == CircuitState.CLOSED:
                self._failure_count = 0   # reset on any success

    async def _on_failure(self) -> None:
        async with self._lock:
            self._failure_count += 1
            self._success_count = 0

            if self._state == CircuitState.HALF_OPEN or \
               self._failure_count >= self.failure_threshold:
                self._state     = CircuitState.OPEN
                self._opened_at = time.monotonic()
                logger.error(
                    "Circuit '%s' → OPEN after %d failure(s). Pausing for %ds.",
                    self.name, self._failure_count, self.recovery_timeout,
                )
                asyncio.create_task(self._record_state("open"))

    async def _record_state(self, state: str) -> None:
        """Fire-and-forget: push state change to metrics without blocking."""
        try:
            from app.services import metrics  # lazy import avoids circular dep
            await metrics.record_circuit_state(self.name, state)
        except Exception:
            pass   # metrics must never crash the circuit breaker

    async def call(self, coro):
        """Execute an awaitable through the circuit breaker."""
        await self._check_state()
        try:
            result = await coro
            await self._on_success()
            return result
        except CircuitOpenError:
            raise
        except Exception as exc:
            await self._on_failure()
            raise exc

    # Context-manager support (for use with `async with cb:`)
    async def __aenter__(self):
        await self._check_state()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None or exc_type is CircuitOpenError:
            if exc_type is None:
                await self._on_success()
            return False   # don't suppress
        await self._on_failure()
        return False


# ---------------------------------------------------------------------------
# Pre-built breakers for known external services
# ---------------------------------------------------------------------------

groq_breaker = CircuitBreaker(
    name="groq",
    failure_threshold=5,
    recovery_timeout=60,    # pause for 60s after 5 consecutive failures
    success_threshold=2,
)

jsearch_breaker = CircuitBreaker(
    name="jsearch",
    failure_threshold=5,
    recovery_timeout=30,
    success_threshold=1,
)
