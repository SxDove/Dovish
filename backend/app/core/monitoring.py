"""Lightweight in-process request telemetry for the Dovish monitor."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from threading import Lock
import time
from typing import Any

_LOCAL_TZ = timezone(timedelta(hours=8))
_PROCESS_STARTED = time.monotonic()
_LOCK = Lock()
_REQUESTS: dict[tuple[str, str], dict[str, Any]] = {}


def local_now() -> datetime:
    return datetime.now(_LOCAL_TZ)


def iso_now() -> str:
    return local_now().isoformat(timespec="seconds")


def uptime_seconds() -> float:
    return round(time.monotonic() - _PROCESS_STARTED, 1)


def record_request(method: str, route_path: str, status_code: int, duration_ms: float) -> None:
    """Store the latest outcome and counters for one registered request route."""
    key = (method.upper(), route_path)
    now = time.time()
    with _LOCK:
        item = _REQUESTS.setdefault(
            key,
            {
                "requests_total": 0,
                "requests_ok": 0,
                "requests_failed": 0,
                "last_status": None,
                "last_latency_ms": None,
                "last_checked_at": None,
                "last_ts": 0.0,
            },
        )
        item["requests_total"] += 1
        if status_code < 400:
            item["requests_ok"] += 1
        else:
            item["requests_failed"] += 1
        item["last_status"] = int(status_code)
        item["last_latency_ms"] = round(float(duration_ms), 1)
        item["last_checked_at"] = local_now().isoformat(timespec="seconds")
        item["last_ts"] = now


def request_snapshots() -> dict[str, dict[str, Any]]:
    """Return a detached snapshot keyed by 'METHOD /route/{param}'."""
    with _LOCK:
        return {f"{method} {path}": dict(value) for (method, path), value in _REQUESTS.items()}


def should_track(request) -> bool:
    path = request.url.path
    if request.headers.get("x-dovish-monitor") == "1":
        return False
    if path.startswith("/api/monitor"):
        return False
    if request.method in {"OPTIONS", "HEAD"}:
        return False
    return path in {"/", "/health"} or path.startswith("/api/")


def install_request_monitor(app) -> None:
    """Install FastAPI middleware that passively tracks real API traffic."""
    import anyio

    @app.middleware("http")
    async def dovish_request_monitor(request, call_next):
        if not should_track(request):
            return await call_next(request)

        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            route_path = getattr(route, "path", request.url.path)
            elapsed_ms = (time.perf_counter() - started) * 1000
            await anyio.to_thread.run_sync(
                record_request, request.method.upper(), route_path, status_code, elapsed_ms
            )
