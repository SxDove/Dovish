"""Live database overview and background incremental ingestion orchestration."""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
import logging
import re
import threading
import uuid

from sqlalchemy.orm import Session

from app.data_sources.tushare.normalization import fetched_now
from app.db.session import SessionLocal
from app.repositories.database_reader import SqlDatabaseRepository
from app.repositories.metadata_reader import SqlMetadataRepository
from app.services.ingestion import (
    EQUAL_WEIGHT_INDEX_CODE, EtfIngestionService, FinancialIngestionService,
    MarketIngestionService, MetadataIngestionService,
)

logger = logging.getLogger(__name__)
_CN = timezone(timedelta(hours=8))

DATASET_DEFINITIONS = (
    ("instrument", "证券主数据", "股票、基金、指数统一参考目录", "🏷️"),
    ("trade_calendar", "交易日历", "交易所开休市日历与交易日数量", "📅"),
    ("daily_price", "A 股日线", "未复权 OHLC、成交量与成交额", "📈"),
    ("adj_factor", "复权因子", "用于派生前复权与后复权价格", "🧮"),
    ("daily_basic", "每日指标", "换手率、估值、股本与市值", "📊"),
    ("index_daily", "指数基准", "全指等权与上证指数历史日线", "🧭"),
    ("etf_daily", "ETF / LOF 日线", "板块池 66 只基金的日线行情", "🧩"),
    ("income_statement", "利润表", "归母净利润、营收与完整原始字段", "💰"),
    ("balance_sheet", "资产负债表", "资产、负债、权益与原始字段", "🏦"),
    ("cash_flow", "现金流量表", "经营、投资、筹资现金流", "💵"),
    ("financial_indicator", "财务指标", "ROE、毛利率、EPS 与同比增速", "📐"),
)

SYNC_STEP_DEFINITIONS = (
    ("instruments", "证券主数据"),
    ("trade_calendar", "交易日历"),
    ("daily_price", "A 股日线"),
    ("adj_factor", "复权因子"),
    ("daily_basic", "每日指标"),
    ("index_daily", "指数基准"),
    ("etf_daily", "ETF / LOF 日线"),
    ("income_statement", "利润表"),
    ("balance_sheet", "资产负债表"),
    ("cash_flow", "现金流量表"),
    ("financial_indicator", "财务指标"),
)


def format_bytes(value: int | float | None) -> str:
    size = float(value or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size) < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit in {"B", "KB"} else f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} TB"


def _iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


class SyncAlreadyRunning(RuntimeError):
    pass


class DatabaseSyncManager:
    """Runs one incremental collection job at a time using the existing ingestion layer."""

    def __init__(self):
        self._lock = threading.RLock()
        self._job: dict | None = None

    def snapshot(self) -> dict:
        with self._lock:
            if self._job is None:
                return {"id": None, "status": "idle", "mode": "incremental", "percent": 0, "steps": []}
            return deepcopy(self._job)

    def start(self) -> dict:
        with self._lock:
            if self._job and self._job["status"] == "running":
                raise SyncAlreadyRunning("同步任务正在进行中")
            job_id = uuid.uuid4().hex[:12]
            now = fetched_now()
            self._job = {
                "id": job_id,
                "status": "running",
                "mode": "incremental",
                "started_at": now.isoformat(),
                "finished_at": None,
                "current_step": "准备同步",
                "current_detail": "正在检查云端数据库与交易日",
                "percent": 0,
                "completed_steps": 0,
                "total_steps": len(SYNC_STEP_DEFINITIONS),
                "rows_fetched": 0,
                "rows_written": 0,
                "error": None,
                "steps": [
                    {"key": key, "label": label, "status": "pending", "rows_fetched": 0, "rows_written": 0, "detail": "", "error": None}
                    for key, label in SYNC_STEP_DEFINITIONS
                ],
            }
            job = deepcopy(self._job)
        threading.Thread(target=self._run, args=(job_id,), name=f"dovish-sync-{job_id}", daemon=True).start()
        return job

    def _mutate(self, job_id: str, callback) -> None:
        with self._lock:
            if self._job and self._job["id"] == job_id:
                callback(self._job)

    def _start_step(self, job_id: str, key: str) -> None:
        def update(job: dict):
            step = next(item for item in job["steps"] if item["key"] == key)
            step["status"] = "running"
            step["detail"] = "正在请求并写入数据…"
            job["current_step"] = step["label"]
            job["current_detail"] = step["detail"]
            job["percent"] = max(job["percent"], round(job["completed_steps"] / job["total_steps"] * 100))
        self._mutate(job_id, update)

    def _detail_callback(self, job_id: str, key: str):
        def update_detail(message: str) -> None:
            def update(job: dict):
                step = next(item for item in job["steps"] if item["key"] == key)
                step["detail"] = message[:260]
                job["current_detail"] = message[:260]
                match = re.search(r"\[(\d+)/(\d+)]", message)
                if match and int(match.group(2)) > 0:
                    fraction = min(1.0, int(match.group(1)) / int(match.group(2)))
                    job["percent"] = min(99, round((job["completed_steps"] + fraction) / job["total_steps"] * 100))
            self._mutate(job_id, update)
        return update_detail

    def _finish_step(self, job_id: str, key: str, outcomes: list, error: Exception | None = None) -> str:
        result = {"status": "failed" if error else "success"}
        def update(job: dict):
            step = next(item for item in job["steps"] if item["key"] == key)
            if error is not None:
                step["status"] = "failed"
                step["error"] = f"{type(error).__name__}: {str(error)[:500]}"
                step["detail"] = "同步失败"
                result["status"] = "failed"
            else:
                fetched = sum(item.rows_fetched for item in outcomes)
                written = sum(item.rows_written for item in outcomes)
                statuses = {item.status for item in outcomes}
                step["rows_fetched"] = fetched
                step["rows_written"] = written
                step["run_ids"] = [item.run_id for item in outcomes]
                step["detail"] = f"读取 {fetched:,} 行 · 写入 {written:,} 行"
                if statuses == {"success"}:
                    step["status"] = "success"
                elif "partial" in statuses or "failed" in statuses:
                    step["status"] = "partial"
                    step["error"] = "部分分区失败，详见 ingestion_run"
                else:
                    step["status"] = "partial"
                job["rows_fetched"] += fetched
                job["rows_written"] += written
                result["status"] = step["status"]
            job["completed_steps"] += 1
            job["percent"] = round(job["completed_steps"] / job["total_steps"] * 100)
            job["current_detail"] = step["detail"]
        self._mutate(job_id, update)
        return result["status"]

    @staticmethod
    def _latest_completed_trade_date() -> date:
        now = datetime.now(_CN)
        candidate = now.date() if now.time() >= time(16, 30) else now.date() - timedelta(days=1)
        with SessionLocal() as session:
            days = SqlMetadataRepository(session).get_trade_days(candidate - timedelta(days=15), candidate, "SSE", True)
        return days[-1].cal_date if days else candidate

    @staticmethod
    def _years_before(value: date, years: int) -> date:
        try:
            return value.replace(year=value.year - years)
        except ValueError:
            return value.replace(year=value.year - years, day=28)

    def _execute_step(self, key: str, market_start: date, end: date, financial_start: date, callback, meta, market, etf, financial) -> list:
        if key == "instruments":
            return [meta.sync_instruments()]
        if key == "trade_calendar":
            return [meta.sync_trade_calendar(date(end.year - 1, 1, 1), date(end.year + 1, 12, 31), ["SSE"])]
        if key in {"daily_price", "adj_factor", "daily_basic"}:
            return [market.sync_dataset(key, market_start, end, on_progress=callback)]
        if key == "index_daily":
            return [market.sync_index_daily(EQUAL_WEIGHT_INDEX_CODE, market_start, end), market.sync_index_daily("000001.SH", market_start, end)]
        if key == "etf_daily":
            return [etf.sync_etf_daily(market_start, end, on_progress=callback)]
        return [financial.sync_dataset(key, financial_start, end, on_progress=callback, workers=4)]

    def _run(self, job_id: str) -> None:
        failed = 0
        succeeded = 0
        fatal_error: Exception | None = None
        try:
            end = self._latest_completed_trade_date()
            market_start = end - timedelta(days=365)
            financial_start = self._years_before(end, 3)
            meta = MetadataIngestionService()
            market = MarketIngestionService()
            etf = EtfIngestionService()
            financial = FinancialIngestionService()
            for key, _ in SYNC_STEP_DEFINITIONS:
                self._start_step(job_id, key)
                callback = self._detail_callback(job_id, key)
                try:
                    outcomes = self._execute_step(key, market_start, end, financial_start, callback, meta, market, etf, financial)
                    status = self._finish_step(job_id, key, outcomes)
                    if status == "success":
                        succeeded += 1
                    else:
                        failed += 1
                except Exception as exc:
                    logger.exception("Database sync step failed: %s", key)
                    self._finish_step(job_id, key, [], error=exc)
                    failed += 1
        except Exception as exc:
            logger.exception("Database sync job failed before completion")
            fatal_error = exc
        finally:
            final_status = "failed" if fatal_error or (failed and not succeeded) else "partial" if failed else "success"
            def finish(job: dict):
                job["status"] = final_status
                job["finished_at"] = fetched_now().isoformat()
                job["current_step"] = None
                job["current_detail"] = "同步完成" if final_status == "success" else "同步结束，存在失败项" if final_status == "partial" else "同步失败"
                job["error"] = str(fatal_error) if fatal_error else ("存在失败步骤" if failed else None)
                if fatal_error:
                    job["percent"] = round(job["completed_steps"] / job["total_steps"] * 100)
                else:
                    job["percent"] = 100
            self._mutate(job_id, finish)


database_sync_manager = DatabaseSyncManager()


class DatabaseService:
    def __init__(self, session: Session):
        self.repository = SqlDatabaseRepository(session)

    def overview(self) -> dict:
        server = self.repository.server_info()
        tables = self.repository.table_stats()
        coverage = self.repository.dataset_coverage()
        assets_raw = self.repository.asset_counts()
        business_tables = [item for item in tables if not item["internal"]]
        for item in tables:
            item["size_pretty"] = format_bytes(item["size_bytes"])
            item["heap_size_pretty"] = format_bytes(item["heap_size_bytes"])
        tables_by_name = {item["name"]: item for item in tables}
        datasets = []
        for key, label, description, icon in DATASET_DEFINITIONS:
            raw = coverage.get(key, {})
            table = tables_by_name.get(key, {})
            rows = int(raw.get("rows") or table.get("row_count") or 0)
            datasets.append({
                "key": key,
                "label": label,
                "description": description,
                "icon": icon,
                "table": key,
                "rows": rows,
                "codes": int(raw["codes"]) if raw.get("codes") is not None else None,
                "sessions": int(raw["sessions"]) if raw.get("sessions") is not None else None,
                "start_date": _iso(raw.get("start_date")),
                "end_date": _iso(raw.get("end_date")),
                "latest_updated": _iso(raw.get("latest_updated")),
                "size_bytes": table.get("size_bytes", 0),
                "size_pretty": table.get("size_pretty", "0 B"),
                "status": "ready" if rows > 0 else "empty",
            })
        asset_labels = {"stock": "股票", "fund": "基金", "index": "指数"}
        assets = [{"key": item["asset_type"], "label": asset_labels.get(item["asset_type"], item["asset_type"]), "count": int(item["count"])} for item in assets_raw]
        runs = []
        for item in self.repository.recent_runs(20):
            duration = None
            if item.finished_at and item.started_at:
                duration = max(0.0, round((item.finished_at - item.started_at).total_seconds(), 2))
            runs.append({
                "id": item.id, "dataset": item.dataset, "provider": item.provider, "status": item.status,
                "started_at": _iso(item.started_at), "finished_at": _iso(item.finished_at), "duration_seconds": duration,
                "rows_fetched": item.rows_fetched, "rows_written": item.rows_written, "error_message": item.error_message,
            })
        started_at = server.get("started_at")
        now = datetime.now(timezone.utc)
        db_uptime = round((now - started_at).total_seconds()) if isinstance(started_at, datetime) else None
        version_match = re.search(r"PostgreSQL\s+([0-9.]+)", str(server.get("version", "")))
        server_payload = {
            "version": server["version"],
            "version_short": version_match.group(1) if version_match else "PostgreSQL",
            "database": server["database_name"], "schema": server["schema_name"], "user": server["user_name"],
            "size_bytes": int(server["database_size_bytes"]), "size_pretty": server["database_size_pretty"],
            "started_at": _iso(started_at), "uptime_seconds": db_uptime,
            "active_connections": int(server["active_connections"]), "total_connections": int(server["total_connections"]),
            "max_connections": int(server["max_connections"]), "alembic_revision": server["alembic_revision"],
        }
        daily = coverage.get("daily_price", {})
        latest_trade_date = _iso(daily.get("end_date"))
        summary = {
            "business_tables": len(business_tables), "total_columns": sum(item["column_count"] for item in business_tables),
            "total_rows": sum(item["row_count"] for item in business_tables), "total_size_bytes": sum(item["size_bytes"] for item in business_tables),
            "total_size_pretty": format_bytes(sum(item["size_bytes"] for item in business_tables)), "latest_trade_date": latest_trade_date,
        }
        return {
            "generated_at": fetched_now().isoformat(), "server": server_payload, "summary": summary, "assets": assets,
            "datasets": datasets, "tables": tables, "recent_runs": runs, "sync": database_sync_manager.snapshot(),
        }
