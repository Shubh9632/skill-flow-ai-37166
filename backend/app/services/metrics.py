"""
metrics.py — Lightweight in-memory observability for Skill-Flow-AI.

Tracks:
  • total requests / responses / errors per minute
  • per-endpoint breakdown (requests, errors, avg latency)
  • rate-limit hits per endpoint
  • external API failure counts per service
  • circuit-breaker state changes

Thread-safe (asyncio-safe) via asyncio.Lock.

No external dependencies — intentionally lightweight.
Swap for Prometheus later by replacing record_* calls.
"""

import asyncio
import logging
import time
from collections import defaultdict
from typing import Dict, Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Alert thresholds
# ---------------------------------------------------------------------------
_ERROR_RATE_WARN_THRESHOLD  = 0.20   # warn if >20% of recent requests fail
_RATE_LIMIT_SPIKE_WINDOW    = 60     # seconds
_RATE_LIMIT_SPIKE_THRESHOLD = 10     # warn if >10 rate-limits in 60 s

# ---------------------------------------------------------------------------
# Internal state — all mutation goes through _lock
# ---------------------------------------------------------------------------
_lock = asyncio.Lock()

_counters: Dict[str, int] = {
    "total_requests":   0,
    "total_responses":  0,
    "total_errors":     0,
    "total_rate_limited": 0,
}

# Per-endpoint: {path: {requests, errors, rate_limited, total_latency_ms}}
_endpoints: Dict[str, Dict[str, float]] = defaultdict(
    lambda: {"requests": 0, "errors": 0, "rate_limited": 0, "total_latency_ms": 0.0}
)

# External API failure counters: {service_name: count}
_api_failures: Dict[str, int] = defaultdict(int)

# Circuit-breaker state snapshots: {name: "CLOSED"|"OPEN"|"HALF_OPEN"}
_cb_states: Dict[str, str] = {}

# Sliding-window for rate-limit spike detection: [timestamp, ...]
_rate_limit_times: list = []

# Recent request window for error-rate alerts: [(ts, is_error), ...]
_recent_requests: list = []
_RECENT_WINDOW = 120   # seconds to keep in rolling window


# ---------------------------------------------------------------------------
# Record helpers — all async, called from middleware / services
# ---------------------------------------------------------------------------

async def record_request(path: str) -> None:
    async with _lock:
        _counters["total_requests"] += 1
        _endpoints[path]["requests"] += 1
        _recent_requests.append((time.monotonic(), False))
        _evict_recent()


async def record_response(path: str, status_code: int, latency_ms: float, user_id: str = "anonymous") -> None:
    is_error = status_code >= 500
    async with _lock:
        _counters["total_responses"] += 1
        ep = _endpoints[path]
        ep["total_latency_ms"] += latency_ms
        if is_error:
            _counters["total_errors"] += 1
            ep["errors"] += 1

        # Update the most-recent entry's is_error flag
        if _recent_requests:
            ts, _ = _recent_requests[-1]
            _recent_requests[-1] = (ts, is_error)

        _evict_recent()

    if is_error:
        await _check_error_rate(path)


async def record_rate_limited(bucket: str) -> None:
    async with _lock:
        _counters["total_rate_limited"] += 1
        _endpoints[bucket]["rate_limited"] += 1
        now = time.monotonic()
        _rate_limit_times.append(now)
        # Evict old entries
        cutoff = now - _RATE_LIMIT_SPIKE_WINDOW
        while _rate_limit_times and _rate_limit_times[0] < cutoff:
            _rate_limit_times.pop(0)
        spike_count = len(_rate_limit_times)

    if spike_count >= _RATE_LIMIT_SPIKE_THRESHOLD:
        logger.warning(
            "ALERT: rate-limit spike — %d hits in last %ds on bucket=%s",
            spike_count, _RATE_LIMIT_SPIKE_WINDOW, bucket,
        )


async def record_api_failure(service: str) -> None:
    async with _lock:
        _api_failures[service] += 1
    logger.warning("External API failure recorded for service=%s", service)


async def record_circuit_state(name: str, state: str) -> None:
    async with _lock:
        previous = _cb_states.get(name)
        _cb_states[name] = state

    if state == "open" and previous != "open":
        logger.warning(
            "ALERT: circuit breaker '%s' → OPEN. External service may be degraded.", name
        )
    elif state == "closed" and previous == "open":
        logger.info("Circuit breaker '%s' recovered → CLOSED.", name)


# ---------------------------------------------------------------------------
# Snapshot — safe to call from /metrics endpoint
# ---------------------------------------------------------------------------

async def get_snapshot() -> Dict[str, Any]:
    async with _lock:
        endpoints_out: Dict[str, Any] = {}
        for path, ep in _endpoints.items():
            reqs = ep["requests"]
            avg_lat = (ep["total_latency_ms"] / reqs) if reqs else 0.0
            error_rate = (ep["errors"] / reqs) if reqs else 0.0
            endpoints_out[path] = {
                "requests":     int(reqs),
                "errors":       int(ep["errors"]),
                "rate_limited": int(ep["rate_limited"]),
                "avg_latency_ms": round(avg_lat, 1),
                "error_rate":   round(error_rate, 3),
            }

        # Error rate across recent rolling window
        _evict_recent()
        recent_total = len(_recent_requests)
        recent_errors = sum(1 for _, e in _recent_requests if e)
        rolling_error_rate = (recent_errors / recent_total) if recent_total else 0.0

        return {
            "total_requests":    _counters["total_requests"],
            "total_responses":   _counters["total_responses"],
            "total_errors":      _counters["total_errors"],
            "total_rate_limited":_counters["total_rate_limited"],
            "rolling_error_rate":round(rolling_error_rate, 3),
            "rolling_window_secs": _RECENT_WINDOW,
            "api_failures":      dict(_api_failures),
            "circuit_breakers":  dict(_cb_states),
            "endpoints":         endpoints_out,
        }


# ---------------------------------------------------------------------------
# Internal helpers (must be called under _lock)
# ---------------------------------------------------------------------------

def _evict_recent() -> None:
    cutoff = time.monotonic() - _RECENT_WINDOW
    while _recent_requests and _recent_requests[0][0] < cutoff:
        _recent_requests.pop(0)


# ---------------------------------------------------------------------------
# Alert: error rate check
# ---------------------------------------------------------------------------

async def _check_error_rate(path: str) -> None:
    async with _lock:
        _evict_recent()
        total  = len(_recent_requests)
        errors = sum(1 for _, e in _recent_requests if e)

    if total >= 10:   # only alert when we have a meaningful sample
        rate = errors / total
        if rate > _ERROR_RATE_WARN_THRESHOLD:
            logger.warning(
                "ALERT: high error rate %.0f%% (%d/%d requests in last %ds). Last endpoint: %s",
                rate * 100, errors, total, _RECENT_WINDOW, path,
            )
