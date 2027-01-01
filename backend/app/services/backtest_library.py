"""Application service for strategy library, immutable versions and run history."""
from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
import time
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.backtest.script_contracts import SavedBacktestRequest, ScriptBacktestRequest
from app.backtest.script_runtime import StrategyExecutionError, StrategyRuntime
from app.backtest.strategy_contracts import StrategyCreateRequest, StrategyUpdateRequest, StrategyVersionCreateRequest
from app.models.backtest import BacktestRun, Strategy, StrategyVersion
from app.repositories.strategy_store import StrategyRepository


ENGINE_VERSION = "dovish_script_v2"
STRATEGY_SDK_VERSION = "dovish-script-api-v2"


class StrategyLibraryError(RuntimeError):
    pass


class StrategyNotFound(StrategyLibraryError):
    pass


class StrategyVersionNotFound(StrategyLibraryError):
    pass


class BacktestRunNotFound(StrategyLibraryError):
    pass


class DuplicateStrategyName(StrategyLibraryError):
    pass


class DuplicateStrategyVersion(StrategyLibraryError):
    pass


class ArchivedStrategy(StrategyLibraryError):
    pass


class BacktestExecutionError(StrategyLibraryError):
    def __init__(self, run_id: int, message: str):
        super().__init__(message)
        self.run_id = run_id


class BacktestInternalError(StrategyLibraryError):
    def __init__(self, run_id: int, message: str):
        super().__init__(message)
        self.run_id = run_id


class BacktestLibraryService:
    def __init__(
        self, session: Session, *, repository: StrategyRepository | None = None,
        runtime_factory: Callable[[Session, ScriptBacktestRequest], StrategyRuntime] | None = None,
    ):
        self.session = session
        self.repo = repository or StrategyRepository(session)
        self.runtime_factory = runtime_factory or StrategyRuntime

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    @staticmethod
    def _iso(value: datetime | None) -> str | None:
        return value.isoformat() if value is not None else None

    @staticmethod
    def _code_hash(code: str) -> str:
        return sha256(code.encode("utf-8")).hexdigest()

    def _version_dict(self, version: StrategyVersion, *, include_code: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "version_id": version.id,
            "strategy_id": version.strategy_id,
            "version_no": version.version_no,
            "code_sha256": version.code_sha256,
            "change_note": version.change_note,
            "source": version.source,
            "sdk_version": version.sdk_version,
            "created_at": self._iso(version.created_at),
        }
        if include_code:
            payload["code"] = version.code
        return payload

    def _run_summary(self, run: BacktestRun) -> dict[str, Any]:
        strategy = self.repo.get_strategy(run.strategy_id)
        version = self.repo.get_version(run.strategy_version_id)
        total_days = run.total_days
        processed_days = run.processed_days or 0
        progress_pct = 100.0 if run.status == "success" else (
            round(min(100.0, processed_days / total_days * 100.0), 1) if total_days else 0.0
        )
        return {
            "run_id": run.id,
            "strategy_id": run.strategy_id,
            "strategy_name": strategy.name if strategy else f"#{run.strategy_id}",
            "strategy_version_id": run.strategy_version_id,
            "version_no": version.version_no if version else None,
            "status": run.status,
            "engine_version": run.engine_version,
            "start_date": run.start_date.isoformat(),
            "end_date": run.end_date.isoformat(),
            "data_start": run.data_start.isoformat() if run.data_start else None,
            "data_end": run.data_end.isoformat() if run.data_end else None,
            "initial_capital": float(run.initial_capital),
            "metrics": run.metrics,
            "error_message": run.error_message,
            "duration_ms": run.duration_ms,
            "total_days": total_days,
            "processed_days": processed_days,
            "current_date": run.current_date.isoformat() if run.current_date else None,
            "progress_pct": progress_pct,
            "progress_message": run.progress_message,
            "created_at": self._iso(run.created_at),
            "finished_at": self._iso(run.finished_at),
        }

    def _strategy_summary(self, strategy: Strategy) -> dict[str, Any]:
        latest = self.repo.latest_version(strategy.id)
        latest_run = self.repo.latest_run(strategy.id)
        return {
            "id": strategy.id,
            "name": strategy.name,
            "description": strategy.description,
            "tags": list(strategy.tags or []),
            "status": strategy.status,
            "version_count": self.repo.count_versions(strategy.id),
            "backtest_count": self.repo.count_runs(strategy.id),
            "latest_version": self._version_dict(latest) if latest else None,
            "last_run": self._run_summary(latest_run) if latest_run else None,
            "created_at": self._iso(strategy.created_at),
            "updated_at": self._iso(strategy.updated_at),
        }

    def _get_strategy_or_raise(self, strategy_id: int) -> Strategy:
        strategy = self.repo.get_strategy(strategy_id)
        if strategy is None:
            raise StrategyNotFound(f"策略不存在: {strategy_id}")
        return strategy

    # ------------------------------------------------------------------ strategy CRUD
    def list_strategies(self, status: str | None = None) -> dict[str, Any]:
        items = [self._strategy_summary(item) for item in self.repo.list_strategies(status)]
        return {"count": len(items), "items": items}

    def get_strategy(self, strategy_id: int) -> dict[str, Any]:
        strategy = self._get_strategy_or_raise(strategy_id)
        payload = self._strategy_summary(strategy)
        latest = self.repo.latest_version(strategy.id)
        payload["latest_version"] = self._version_dict(latest, include_code=True) if latest else None
        return payload

    def create_strategy(self, request: StrategyCreateRequest) -> dict[str, Any]:
        if self.repo.get_strategy_by_name(request.name) is not None:
            raise DuplicateStrategyName(f"策略名称已存在: {request.name}")
        now = self._now()
        strategy = self.repo.add_strategy(
            name=request.name, description=request.description, tags=request.tags, status="active", now=now,
        )
        self.repo.add_version(
            strategy_id=strategy.id, version_no=1, code=request.code, code_sha256=self._code_hash(request.code),
            change_note=request.change_note, source=request.source, sdk_version=STRATEGY_SDK_VERSION, now=now,
        )
        self.session.commit()
        return self.get_strategy(strategy.id)

    def update_strategy(self, strategy_id: int, request: StrategyUpdateRequest) -> dict[str, Any]:
        strategy = self._get_strategy_or_raise(strategy_id)
        changes = {key: value for key, value in request.model_dump(exclude_unset=True).items() if value is not None}
        if "name" in changes and changes["name"] != strategy.name:
            duplicate = self.repo.get_strategy_by_name(changes["name"])
            if duplicate is not None and duplicate.id != strategy.id:
                raise DuplicateStrategyName(f"策略名称已存在: {changes['name']}")
        for key, value in changes.items():
            setattr(strategy, key, list(value) if key == "tags" and value is not None else value)
        strategy.updated_at = self._now()
        self.session.commit()
        return self.get_strategy(strategy.id)

    def delete_strategy(self, strategy_id: int) -> dict[str, Any]:
        """Permanently delete a strategy, all of its versions and all backtest runs."""
        strategy = self._get_strategy_or_raise(strategy_id)
        run_count = self.repo.count_runs(strategy_id)
        version_count = self.repo.count_versions(strategy_id)
        self.repo.purge_strategy(strategy_id)
        self.session.commit()
        return {
            "strategy_id": strategy_id,
            "deleted": True,
            "mode": "hard_delete",
            "deleted_versions": version_count,
            "deleted_runs": run_count,
            "message": "策略、全部不可变版本与回测历史已彻底删除",
        }

    # ------------------------------------------------------------------ immutable versions
    def list_versions(self, strategy_id: int) -> dict[str, Any]:
        self._get_strategy_or_raise(strategy_id)
        versions = [self._version_dict(item) for item in self.repo.list_versions(strategy_id)]
        return {"count": len(versions), "items": versions}

    def get_version(self, strategy_id: int, version_id: int) -> dict[str, Any]:
        self._get_strategy_or_raise(strategy_id)
        version = self.repo.get_version(version_id)
        if version is None or version.strategy_id != strategy_id:
            raise StrategyVersionNotFound(f"策略版本不存在: {version_id}")
        return self._version_dict(version, include_code=True)

    def create_version(self, strategy_id: int, request: StrategyVersionCreateRequest) -> dict[str, Any]:
        strategy = self._get_strategy_or_raise(strategy_id)
        if strategy.status != "active":
            raise ArchivedStrategy("只有可用策略可以创建新版本")
        latest = self.repo.latest_version(strategy_id)
        code_hash = self._code_hash(request.code)
        if latest is not None and latest.code_sha256 == code_hash:
            raise DuplicateStrategyVersion("代码与最新版本完全一致，无需创建新版本")
        now = self._now()
        version = self.repo.add_version(
            strategy_id=strategy_id, version_no=(latest.version_no + 1) if latest else 1,
            code=request.code, code_sha256=code_hash, change_note=request.change_note,
            source=request.source, sdk_version=STRATEGY_SDK_VERSION, now=now,
        )
        strategy.updated_at = now
        self.session.commit()
        return self._version_dict(version, include_code=True)

    # ------------------------------------------------------------------ run orchestration
    def run_backtest(self, strategy_id: int, request: SavedBacktestRequest) -> dict[str, Any]:
        strategy = self._get_strategy_or_raise(strategy_id)
        if strategy.status != "active":
            raise ArchivedStrategy("只有可用策略可以运行回测")
        version = self.repo.get_version(request.strategy_version_id)
        if version is None or version.strategy_id != strategy_id:
            raise StrategyVersionNotFound(f"策略版本不存在或不属于该策略: {request.strategy_version_id}")
        config = request.model_dump(mode="json", exclude={"strategy_version_id"})
        script_request = ScriptBacktestRequest(code=version.code, **config)
        request_params = script_request.model_dump(mode="json", exclude={"code"})
        started = self._now()
        run = self.repo.add_run(
            strategy_id=strategy_id, strategy_version_id=version.id, engine_version=ENGINE_VERSION,
            start_date=request.start_date, end_date=request.end_date,
            initial_capital=request.initial_capital, request_params=request_params, now=started,
        )
        # Commit the running row first: even a strategy syntax/runtime failure remains auditable.
        self.session.commit()

        last_progress_flush = 0.0

        def on_progress(processed: int, total: int, current_day, _equity: float) -> None:
            nonlocal last_progress_flush
            run.total_days = total
            run.processed_days = processed
            run.current_date = current_day
            run.progress_message = f"正在回测 {current_day.isoformat()}"
            now = time.monotonic()
            # Day callbacks are cheap, but committing every simulated day over
            # the cloud tunnel delays a one-year run by a minute. Flush at most
            # roughly once per second while always flushing the first/final day.
            if processed == 1 or processed == total or now - last_progress_flush >= 0.75:
                last_progress_flush = now
                self.session.commit()

        try:
            runtime = self.runtime_factory(self.session, script_request, on_progress)
            if hasattr(runtime, "trade_days"):
                run.total_days = len(runtime.trade_days)
                run.progress_message = "初始化策略并读取数据"
                self.session.commit()
            result = runtime.run()
        except StrategyExecutionError as exc:
            finished = self._now()
            run.status = "failed"
            run.error_message = str(exc)
            run.progress_message = "回测执行失败"
            run.finished_at = finished
            run.duration_ms = max(0, int((finished - started).total_seconds() * 1000))
            self.session.commit()
            raise BacktestExecutionError(run.id, str(exc)) from exc
        except Exception as exc:
            finished = self._now()
            run.status = "failed"
            run.error_message = f"{type(exc).__name__}: {exc}"
            run.progress_message = "回测执行失败"
            run.finished_at = finished
            run.duration_ms = max(0, int((finished - started).total_seconds() * 1000))
            self.session.commit()
            raise BacktestInternalError(run.id, f"{type(exc).__name__}: {exc}") from exc

        finished = self._now()
        duration_ms = max(0, int((finished - started).total_seconds() * 1000))
        payload = {
            **result,
            "run_id": run.id,
            "strategy_id": strategy.id,
            "strategy_name": strategy.name,
            "strategy_version_id": version.id,
            "version_no": version.version_no,
            "version_change_note": version.change_note,
            "run_created_at": started.isoformat(),
            "run_finished_at": finished.isoformat(),
            "duration_ms": duration_ms,
        }
        run.status = "success"
        run.data_start = datetime.fromisoformat(result["backtest_start"]).date()
        run.data_end = datetime.fromisoformat(result["backtest_end"]).date()
        run.metrics = result["metrics"]
        run.result_payload = payload
        run.error_message = None
        run.progress_message = "回测完成"
        if run.total_days:
            run.processed_days = run.total_days
        run.current_date = run.data_end
        run.finished_at = finished
        run.duration_ms = duration_ms
        strategy.updated_at = finished
        self.session.commit()
        return payload

    def list_runs(
        self, strategy_id: int | None = None, status: str | None = None, limit: int = 50, offset: int = 0,
    ) -> dict[str, Any]:
        if strategy_id is not None:
            self._get_strategy_or_raise(strategy_id)
        runs = [self._run_summary(item) for item in self.repo.list_runs(strategy_id=strategy_id, status=status, limit=limit, offset=offset)]
        return {"count": len(runs), "items": runs}

    def get_run(self, run_id: int) -> dict[str, Any]:
        run = self.repo.get_run(run_id)
        if run is None:
            raise BacktestRunNotFound(f"回测记录不存在: {run_id}")
        summary = self._run_summary(run)
        if run.result_payload is not None:
            return run.result_payload
        return {
            "status": run.status,
            "run_id": run.id,
            "strategy_id": run.strategy_id,
            "strategy_version_id": run.strategy_version_id,
            "error": run.error_message or "回测尚未成功完成",
            "run": summary,
        }
