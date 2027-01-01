"""Backend health probes and route inventory for the Dovish monitor console."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import time
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.routing import APIRoute
import httpx

from app.core.monitoring import iso_now, request_snapshots, uptime_seconds

router = APIRouter(prefix="/api/monitor", tags=["monitor"])

CORE_TTL_SECONDS = 2.0
BUSINESS_TTL_SECONDS = 60.0


@dataclass(frozen=True)
class ProbeSpec:
    id: str
    label: str
    group: str
    method: str
    route_path: str
    request_path: str
    tier: Literal["core", "business"]
    timeout: float
    note: str = ""


# Only read-only and bounded endpoints belong here. Heavy scans and write operations
# are intentionally tracked passively from real application traffic.
PROBE_SPECS: tuple[ProbeSpec, ...] = (
    ProbeSpec("root", "API 根路径", "系统", "GET", "/", "/", "core", 5),
    ProbeSpec("health", "后端健康检查", "系统", "GET", "/health", "/health", "core", 5),
    ProbeSpec("database_ready", "云端数据库只读探针", "数据库", "GET", "/api/v1/instruments", "/api/v1/instruments?limit=1", "core", 8),
    ProbeSpec("canslim_dates", "CANSLIM 可用交易日", "CANSLIM", "GET", "/api/v1/screen/canslim/dates", "/api/v1/screen/canslim/dates?limit=1", "core", 8),
    ProbeSpec("global_news", "全球财经快讯", "全球资讯", "GET", "/api/global-news", "/api/global-news?limit=1", "business", 12),
    ProbeSpec("news_search", "个股新闻搜索", "新闻", "GET", "/api/news/search", "/api/news/search?stock_code=600519&limit=1", "business", 18),
)

PROBE_BY_KEY = {f"{spec.method} {spec.route_path}": spec for spec in PROBE_SPECS}
_LAST_RESULTS: dict[str, dict[str, Any]] = {}
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

GROUP_LABELS = {
    "system": "系统",
    "canslim": "CANSLIM",
    "global-news": "全球资讯",
    "database-query": "云端数据库查询",
    "database-console": "数据库控制台",
    "agent": "Agent",
    "backtests": "回测研究",
    "news": "新闻",
}

ROUTE_LABELS = {
    "GET /": "API 根路径",
    "GET /health": "后端健康检查",
    "GET /api/v1/instruments": "证券主数据",
    "GET /api/v1/instruments/{ts_code}": "单个证券主数据",
    "GET /api/v1/database/overview": "数据库实时详情",
    "GET /api/v1/database/sync": "数据库同步进度",
    "POST /api/v1/database/sync": "数据库增量同步",
    "GET /api/v1/agent/capabilities": "Agent 能力与工具清单",
    "POST /api/v1/backtests/script-runs": "自由 Python 策略回测",
    "GET /api/v1/strategies": "策略库列表",
    "POST /api/v1/strategies": "新建策略与 V1",
    "GET /api/v1/strategies/{strategy_id}": "策略详情与最新代码",
    "PATCH /api/v1/strategies/{strategy_id}": "更新策略元数据或归档",
    "DELETE /api/v1/strategies/{strategy_id}": "彻底删除策略及版本回测历史",
    "GET /api/v1/strategies/{strategy_id}/versions": "策略版本历史",
    "POST /api/v1/strategies/{strategy_id}/versions": "保存不可变策略版本",
    "GET /api/v1/strategies/{strategy_id}/versions/{version_id}": "读取策略版本源码",
    "POST /api/v1/strategies/{strategy_id}/backtests": "运行并保存策略回测",
    "GET /api/v1/strategies/{strategy_id}/backtests": "策略回测历史",
    "GET /api/v1/backtests/runs": "全部回测历史",
    "GET /api/v1/backtests/runs/{run_id}": "重开单次回测快照",
    "GET /api/global-news": "全球财经快讯",
    "GET /api/news/search": "个股新闻搜索",
    "GET /api/v1/screen/canslim": "CANSLIM 全市场扫描",
    "GET /api/v1/screen/canslim/dates": "CANSLIM 可用交易日",
    "GET /api/v1/screen/canslim/sectors": "CANSLIM 板块强度",
    "GET /api/v1/screen/canslim/lookup/{code}": "CANSLIM 个股查询",
    "GET /api/v1/screen/smallcap": "小市值全市场扫描",
    "GET /api/v1/sectors/overview": "板块 ETF 总览（云端 PostgreSQL）",
    "GET /api/v1/screen/trend/stocks": "趋势股池",
    "GET /api/v1/screen/trend/analysis/{code}": "个股趋势分析",
    "GET /api/v1/screen/trend/sector-pool": "板块轮动股池",
    "GET /api/v1/market-calendar": "大盘日历",
    "GET /api/v1/market-calendar/weekly-effect": "星期效应统计",
}

def _short_text(value: Any, limit: int = 180) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _payload_error(payload: Any) -> tuple[str | None, str | None]:
    """Return (error, warning) found in an API's JSON response."""
    if not isinstance(payload, dict):
        return None, None
    error = payload.get("error")
    if isinstance(error, str) and error.strip():
        return _short_text(error), None
    if error not in (None, False, "", [], {}):
        return _short_text(error), None
    state = str(payload.get("status", "")).lower()
    if state in {"error", "failed", "failure"}:
        return _short_text(payload.get("message") or payload.get("detail") or f"返回状态 {state}"), None
    if payload.get("success") is False:
        return _short_text(payload.get("message") or payload.get("detail") or "success=false"), None
    warning = payload.get("warning")
    if isinstance(warning, str) and warning.strip():
        return None, _short_text(warning)
    return None, None


async def _run_probe(app, spec: ProbeSpec) -> dict[str, Any]:
    started = time.perf_counter()
    timeout = httpx.Timeout(spec.timeout)
    checked_at = iso_now()
    try:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://dovish.monitor.internal",
            timeout=timeout,
            follow_redirects=False,
        ) as client:
            response = await client.request(
                spec.method,
                spec.request_path,
                headers={"X-Dovish-Monitor": "1", "Accept": "application/json"},
            )
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        http_status = response.status_code
        try:
            payload = response.json()
        except Exception:
            payload = None
        payload_error, payload_warning = _payload_error(payload)

        if http_status >= 400:
            detail = None
            if isinstance(payload, dict):
                detail = payload.get("detail") or payload.get("message") or payload.get("error")
            message = _short_text(detail) or f"HTTP {http_status} {response.reason_phrase}".strip()
            status = "error"
        elif payload_error:
            status, message = "error", payload_error
        elif payload_warning:
            status, message = "warning", f"响应正常，但返回警告：{payload_warning}"
        else:
            status, message = "healthy", "响应正常"
        return {
            "id": spec.id,
            "label": spec.label,
            "group": spec.group,
            "tier": spec.tier,
            "method": spec.method,
            "route_path": spec.route_path,
            "request_path": spec.request_path,
            "ok": status in {"healthy", "warning"},
            "status": status,
            "http_status": http_status,
            "latency_ms": elapsed_ms,
            "checked_at": checked_at,
            "message": message,
            "source": "probe",
        }
    except httpx.TimeoutException:
        return {
            "id": spec.id,
            "label": spec.label,
            "group": spec.group,
            "tier": spec.tier,
            "method": spec.method,
            "route_path": spec.route_path,
            "request_path": spec.request_path,
            "ok": False,
            "status": "timeout",
            "http_status": None,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "checked_at": checked_at,
            "message": f"检测超时（{spec.timeout:g} 秒）",
            "source": "probe",
        }
    except Exception as exc:
        return {
            "id": spec.id,
            "label": spec.label,
            "group": spec.group,
            "tier": spec.tier,
            "method": spec.method,
            "route_path": spec.route_path,
            "request_path": spec.request_path,
            "ok": False,
            "status": "unreachable",
            "http_status": None,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "checked_at": checked_at,
            "message": _short_text(f"请求失败：{type(exc).__name__}: {exc}"),
            "source": "probe",
        }


async def _execute_probes(app, specs: list[ProbeSpec], force: bool) -> list[dict[str, Any]]:
    now = time.monotonic()
    results: dict[str, dict[str, Any]] = {}
    pending: list[ProbeSpec] = []
    for spec in specs:
        cached = _CACHE.get(spec.id)
        if not force and cached and cached[0] > now:
            results[spec.id] = cached[1]
        else:
            pending.append(spec)

    if pending:
        fresh = await asyncio.gather(*(_run_probe(app, spec) for spec in pending))
        recorded_at = time.monotonic()
        for spec, result in zip(pending, fresh):
            ttl = CORE_TTL_SECONDS if spec.tier == "core" else BUSINESS_TTL_SECONDS
            _CACHE[spec.id] = (recorded_at + ttl, result)
            _LAST_RESULTS[spec.id] = result
            results[spec.id] = result
    return [results[spec.id] for spec in specs]


def _route_description(route: APIRoute) -> str:
    doc = getattr(route, "description", None) or route.endpoint.__doc__ or ""
    for line in str(doc).splitlines():
        clean = line.strip()
        if clean:
            return _short_text(clean, 220)
    return ""


def _route_label(key: str, method: str, path: str, route: APIRoute) -> str:
    if key in ROUTE_LABELS:
        return ROUTE_LABELS[key]
    summary = getattr(route, "summary", None)
    if summary and summary not in {route.name, route.endpoint.__name__}:
        return _short_text(summary, 60)
    return route.name.replace("_", " ")


def _route_inventory(app, traffic: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    routes: list[dict[str, Any]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        tags = list(route.tags or [])
        if "monitor" in tags:
            continue
        methods = sorted(method for method in route.methods if method not in {"HEAD", "OPTIONS"})
        for method in methods:
            key = f"{method} {route.path}"
            spec = PROBE_BY_KEY.get(key)
            traffic_item = traffic.get(key, {})
            probe = _LAST_RESULTS.get(spec.id) if spec else None
            if probe:
                status = probe["status"]
                http_status = probe["http_status"]
                latency_ms = probe["latency_ms"]
                checked_at = probe["checked_at"]
                source = "probe"
                message = probe["message"]
            elif traffic_item.get("last_status") is not None:
                last_status = int(traffic_item["last_status"])
                status = "healthy" if last_status < 400 else "error"
                http_status = last_status
                latency_ms = traffic_item.get("last_latency_ms")
                checked_at = traffic_item.get("last_checked_at")
                source = "traffic"
                message = "最近一次真实请求成功" if status == "healthy" else f"最近一次真实请求返回 HTTP {last_status}"
            else:
                status = "unknown"
                http_status = latency_ms = checked_at = message = None
                source = "none"

            tag = tags[0] if tags else "system"
            group = spec.group if spec else GROUP_LABELS.get(tag, tag)
            routes.append(
                {
                    "key": key,
                    "method": method,
                    "path": route.path,
                    "label": _route_label(key, method, route.path, route),
                    "description": _route_description(route),
                    "group": group,
                    "status": status,
                    "http_status": http_status,
                    "latency_ms": latency_ms,
                    "checked_at": checked_at,
                    "message": message,
                    "source": source,
                    "probe_id": spec.id if spec else None,
                    "probe_tier": spec.tier if spec else None,
                    "sample_path": spec.request_path if spec else None,
                    "requests_total": int(traffic_item.get("requests_total", 0)),
                    "requests_ok": int(traffic_item.get("requests_ok", 0)),
                    "requests_failed": int(traffic_item.get("requests_failed", 0)),
                }
            )
    return routes


@router.get("/status")
async def monitor_status(
    request: Request,
    scope: Literal["core", "business", "all"] = Query("core"),
    force: bool = Query(False),
) -> dict[str, Any]:
    """Return live backend probe results and the full registered API route inventory."""
    if scope == "core":
        specs = [spec for spec in PROBE_SPECS if spec.tier == "core"]
    elif scope == "business":
        specs = [spec for spec in PROBE_SPECS if spec.tier == "business"]
    else:
        specs = list(PROBE_SPECS)

    probe_results = await _execute_probes(request.app, specs, force)
    routes = _route_inventory(request.app, request_snapshots())
    severity = {"error": 0, "timeout": 0, "unreachable": 0, "warning": 1, "healthy": 2, "unknown": 3}
    routes.sort(key=lambda item: (severity.get(item["status"], 9), item["method"] != "GET", item["path"]))
    return {
        "generated_at": iso_now(),
        "service": {
            "name": request.app.title,
            "version": request.app.version,
            "status": "online",
            "uptime_seconds": uptime_seconds(),
        },
        "scope": scope,
        "probes": probe_results,
        "routes": routes,
        "total_routes": len(routes),
    }

