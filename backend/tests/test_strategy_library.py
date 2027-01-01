from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.backtest.script_contracts import SavedBacktestRequest
from app.backtest.script_runtime import StrategyExecutionError
from app.backtest.strategy_contracts import StrategyCreateRequest, StrategyUpdateRequest, StrategyVersionCreateRequest
from app.models.backtest import BacktestRun, Strategy, StrategyVersion
from app.services.backtest_library import (
    ArchivedStrategy,
    BacktestExecutionError,
    BacktestLibraryService,
    BacktestRunNotFound,
    DuplicateStrategyVersion,
    INTERRUPTED_MESSAGE,
    StrategyNotFound,
)


class FakeSession:
    def __init__(self):
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1


class FakeRepository:
    def __init__(self):
        self.strategies: dict[int, Strategy] = {}
        self.versions: dict[int, StrategyVersion] = {}
        self.runs: dict[int, BacktestRun] = {}

    def add_strategy(self, *, name, description, tags, status, now):
        item = Strategy(id=len(self.strategies) + 1, name=name, description=description, tags=list(tags), status=status, created_at=now, updated_at=now)
        self.strategies[item.id] = item
        return item

    def get_strategy(self, strategy_id):
        return self.strategies.get(strategy_id)

    def get_strategy_by_name(self, name):
        return next((item for item in self.strategies.values() if item.name == name), None)

    def list_strategies(self, status=None):
        items = sorted(self.strategies.values(), key=lambda item: (item.updated_at, item.id), reverse=True)
        return [item for item in items if status is None or item.status == status]

    def purge_strategy(self, strategy_id):
        self.strategies.pop(strategy_id, None)
        for key in [key for key, item in self.versions.items() if item.strategy_id == strategy_id]:
            self.versions.pop(key)
        for key in [key for key, item in self.runs.items() if item.strategy_id == strategy_id]:
            self.runs.pop(key)

    def add_version(self, *, strategy_id, version_no, code, code_sha256, change_note, source, sdk_version, now):
        item = StrategyVersion(
            id=len(self.versions) + 1, strategy_id=strategy_id, version_no=version_no, code=code,
            code_sha256=code_sha256, change_note=change_note, source=source, sdk_version=sdk_version, created_at=now,
        )
        self.versions[item.id] = item
        return item

    def get_version(self, version_id):
        return self.versions.get(version_id)

    def latest_version(self, strategy_id):
        items = [item for item in self.versions.values() if item.strategy_id == strategy_id]
        return max(items, key=lambda item: item.version_no, default=None)

    def list_versions(self, strategy_id):
        return sorted((item for item in self.versions.values() if item.strategy_id == strategy_id), key=lambda item: item.version_no, reverse=True)

    def count_versions(self, strategy_id):
        return sum(item.strategy_id == strategy_id for item in self.versions.values())

    def add_run(self, *, strategy_id, strategy_version_id, engine_version, start_date, end_date, initial_capital, request_params, now):
        item = BacktestRun(
            id=len(self.runs) + 1, strategy_id=strategy_id, strategy_version_id=strategy_version_id, status="running",
            engine_version=engine_version, start_date=start_date, end_date=end_date,
            initial_capital=Decimal(str(initial_capital)), request_params=request_params,
            created_at=now, finished_at=None,
        )
        self.runs[item.id] = item
        return item

    def get_run(self, run_id):
        return self.runs.get(run_id)

    def list_running_runs(self):
        return [item for item in self.runs.values() if item.status == "running"]

    def list_runs(self, strategy_id=None, status=None, limit=50, offset=0):
        items = sorted(self.runs.values(), key=lambda item: (item.created_at, item.id), reverse=True)
        items = [item for item in items if (strategy_id is None or item.strategy_id == strategy_id) and (status is None or item.status == status)]
        return items[offset:offset + limit]

    def latest_run(self, strategy_id):
        return next((item for item in self.list_runs(strategy_id=strategy_id, limit=1)), None)

    def count_runs(self, strategy_id):
        return sum(item.strategy_id == strategy_id for item in self.runs.values())


class SuccessRuntime:
    def run(self):
        return {
            "status": "ok", "strategy": "custom_script",
            "request": {"initial_capital": 100000.0},
            "backtest_start": "2026-01-05", "backtest_end": "2026-01-06",
            "metrics": {"cumulative_return_pct": 1.25, "trade_count": 2},
            "equity_curve": [{"date": "2026-01-05", "equity": 100000}, {"date": "2026-01-06", "equity": 101250}],
            "trades": [], "orders": [], "open_positions": [], "logs": [], "records": [], "assumptions": [],
        }


class FailedRuntime:
    def run(self):
        raise StrategyExecutionError("策略在 2026-01-05 执行失败: ValueError: bad signal")


class ProgressRuntime:
    def __init__(self, progress_callback):
        self.progress_callback = progress_callback
        self.trade_days = [date(2026, 1, 5), date(2026, 1, 6)]
        self.calls = []

    def run(self):
        for index, day in enumerate(self.trade_days, start=1):
            self.calls.append((index, len(self.trade_days), day))
            self.progress_callback(index, len(self.trade_days), day, 100000.0 + index)
        return SuccessRuntime().run()


def request(code: str) -> StrategyCreateRequest:
    return StrategyCreateRequest(name="二十日动量", description="测试策略", tags=["动量", "周频", "动量"], code=code, change_note="初版")


def test_strategy_versions_are_append_only_and_duplicate_latest_is_rejected():
    repo = FakeRepository()
    session = FakeSession()
    service = BacktestLibraryService(session, repository=repo)
    code_v1 = "from jqdata import *\ndef initialize(context):\n    run_weekly(rebalance, 1, 'open')\ndef rebalance(context):\n    pass\n"
    created = service.create_strategy(request(code_v1))
    assert created["id"] == 1 and created["version_count"] == 1
    assert created["tags"] == ["动量", "周频"]
    assert created["latest_version"]["version_no"] == 1
    assert created["latest_version"]["code"] == code_v1
    assert len(created["latest_version"]["code_sha256"]) == 64

    code_v2 = code_v1.replace("pass", "order_target_value('600000.SH', 10000)")
    second = service.create_version(1, StrategyVersionCreateRequest(code=code_v2, change_note="加入下单"))
    assert second["version_no"] == 2
    assert repo.get_version(1).code == code_v1  # old source is never overwritten
    assert service.get_version(1, 1)["code"] == code_v1
    assert service.get_version(1, 2)["code_sha256"] != created["latest_version"]["code_sha256"]
    assert [item["version_no"] for item in service.list_versions(1)["items"]] == [2, 1]

    with pytest.raises(DuplicateStrategyVersion):
        service.create_version(1, StrategyVersionCreateRequest(code=code_v2, change_note="重复保存"))


def test_archived_strategy_rejects_new_versions_and_runs():
    repo = FakeRepository()
    service = BacktestLibraryService(FakeSession(), repository=repo, runtime_factory=lambda *_: SuccessRuntime())
    code = "def initialize(context):\n    run_daily(tick)\ndef tick(context):\n    pass\n"
    service.create_strategy(request(code))
    archived = service.update_strategy(1, StrategyUpdateRequest(status="archived", description="研究完成"))
    assert archived["status"] == "archived" and archived["description"] == "研究完成"
    with pytest.raises(ArchivedStrategy):
        service.create_version(1, StrategyVersionCreateRequest(code=code + "\n# changed"))
    with pytest.raises(ArchivedStrategy):
        service.run_backtest(1, SavedBacktestRequest(strategy_version_id=1, start_date=date(2026, 1, 5), end_date=date(2026, 1, 6)))


def test_backtest_success_is_persisted_with_version_link_and_reopens_exactly():
    repo = FakeRepository()
    service = BacktestLibraryService(FakeSession(), repository=repo, runtime_factory=lambda *_: SuccessRuntime())
    code = "def initialize(context):\n    run_daily(tick)\ndef tick(context):\n    pass\n"
    service.create_strategy(request(code))
    payload = service.run_backtest(1, SavedBacktestRequest(strategy_version_id=1, start_date=date(2026, 1, 5), end_date=date(2026, 1, 6), initial_capital=100000))
    run = repo.get_run(payload["run_id"])
    assert run.status == "success" and run.strategy_version_id == 1
    assert run.data_start == date(2026, 1, 5) and run.data_end == date(2026, 1, 6)
    assert run.metrics["cumulative_return_pct"] == 1.25
    assert run.result_payload["run_id"] == run.id and run.result_payload["version_no"] == 1
    assert payload["strategy_name"] == "二十日动量" and payload["equity_curve"][-1]["equity"] == 101250
    reopened = service.get_run(run.id)
    assert reopened == run.result_payload
    listing = service.list_runs(strategy_id=1)
    assert listing["count"] == 1
    assert listing["items"][0]["version_no"] == 1
    assert listing["items"][0]["metrics"]["trade_count"] == 2


def test_failed_strategy_execution_stays_in_history_with_error_reason():
    repo = FakeRepository()
    service = BacktestLibraryService(FakeSession(), repository=repo, runtime_factory=lambda *_: FailedRuntime())
    code = "def initialize(context):\n    run_daily(tick)\ndef tick(context):\n    pass\n"
    service.create_strategy(request(code))
    with pytest.raises(BacktestExecutionError) as raised:
        service.run_backtest(1, SavedBacktestRequest(strategy_version_id=1, start_date=date(2026, 1, 5), end_date=date(2026, 1, 6)))
    run = repo.get_run(raised.value.run_id)
    assert run.status == "failed" and run.result_payload is None
    assert "bad signal" in run.error_message and run.finished_at is not None
    reopened = service.get_run(run.id)
    assert reopened["status"] == "failed" and "bad signal" in reopened["error"]


def test_backtest_progress_is_committed_day_by_day_and_returned_in_history():
    repo = FakeRepository()
    holder: dict[str, ProgressRuntime] = {}

    def factory(_session, _request, callback):
        runtime = ProgressRuntime(callback)
        holder["runtime"] = runtime
        return runtime

    service = BacktestLibraryService(FakeSession(), repository=repo, runtime_factory=factory)
    code = "def initialize(context):\n    run_daily(tick)\ndef tick(context):\n    pass\n"
    service.create_strategy(request(code))
    payload = service.run_backtest(1, SavedBacktestRequest(strategy_version_id=1, start_date=date(2026, 1, 5), end_date=date(2026, 1, 6)))
    run = repo.get_run(payload["run_id"])
    assert holder["runtime"].calls == [(1, 2, date(2026, 1, 5)), (2, 2, date(2026, 1, 6))]
    assert run.total_days == 2 and run.processed_days == 2
    assert run.current_date == date(2026, 1, 6)
    assert run.progress_message == "回测完成"
    summary = service.list_runs(strategy_id=1)["items"][0]
    assert summary["progress_pct"] == 100.0
    assert summary["processed_days"] == 2 and summary["current_date"] == "2026-01-06"


def test_hard_delete_removes_strategy_versions_and_run_audit():
    repo = FakeRepository()
    service = BacktestLibraryService(FakeSession(), repository=repo, runtime_factory=lambda *_: SuccessRuntime())
    code = "def initialize(context):\n    run_daily(tick)\ndef tick(context):\n    pass\n"
    service.create_strategy(request(code))
    service.create_version(1, StrategyVersionCreateRequest(code=code + "\n# v2", change_note="第二版"))
    payload = service.run_backtest(1, SavedBacktestRequest(strategy_version_id=2, start_date=date(2026, 1, 5), end_date=date(2026, 1, 6)))
    deleted = service.delete_strategy(1)
    assert deleted["deleted"] is True and deleted["mode"] == "hard_delete"
    assert deleted["deleted_versions"] == 2 and deleted["deleted_runs"] == 1
    assert service.list_strategies()["count"] == 0
    with pytest.raises(StrategyNotFound):
        service.get_strategy(1)
    with pytest.raises(BacktestRunNotFound):
        service.get_run(payload["run_id"])
    assert repo.strategies == {} and repo.versions == {} and repo.runs == {}
    with pytest.raises(StrategyNotFound):
        service.create_version(1, StrategyVersionCreateRequest(code=code + "\n# v3"))


def test_orphaned_running_backtest_is_marked_failed_after_process_restart():
    repo = FakeRepository()
    service = BacktestLibraryService(FakeSession(), repository=repo, runtime_factory=lambda *_: SuccessRuntime())
    code = "def initialize(context):\n    run_daily(tick)\ndef tick(context):\n    pass\n"
    service.create_strategy(request(code))
    orphan = repo.add_run(
        strategy_id=1, strategy_version_id=1, engine_version="dovish_script_v3",
        start_date=date(2024, 2, 1), end_date=date(2026, 12, 30), initial_capital=1_000_000,
        request_params={}, now=datetime.now(UTC),
    )
    orphan.total_days = 704
    orphan.processed_days = 209
    orphan.progress_message = "正在回测 2024-12-16"
    assert service.recover_interrupted_runs() == [orphan.id]
    assert orphan.status == "failed" and orphan.result_payload is None
    assert orphan.error_message == INTERRUPTED_MESSAGE
    assert orphan.progress_message == "服务重启，回测已中断"
    assert orphan.finished_at is not None and orphan.duration_ms is not None
    reopened = service.get_run(orphan.id)
    assert reopened["status"] == "failed" and "服务进程重启" in reopened["error"]


def test_live_backtest_is_not_recovered_as_orphan_while_its_worker_is_active():
    repo = FakeRepository()
    holder = {}

    class InspectingRuntime:
        def run(self):
            holder["during"] = service.list_runs(strategy_id=1)["items"][0]
            return SuccessRuntime().run()

    service = BacktestLibraryService(FakeSession(), repository=repo, runtime_factory=lambda *_: InspectingRuntime())
    code = "def initialize(context):\n    run_daily(tick)\ndef tick(context):\n    pass\n"
    service.create_strategy(request(code))
    payload = service.run_backtest(1, SavedBacktestRequest(strategy_version_id=1, start_date=date(2026, 1, 5), end_date=date(2026, 1, 6)))
    assert holder["during"]["status"] == "running"
    assert repo.get_run(payload["run_id"]).status == "success"


def test_strategy_library_http_routes_are_registered():
    from app.main import app

    paths = set(app.openapi()["paths"])
    assert {
        "/api/v1/strategies", "/api/v1/strategies/{strategy_id}",
        "/api/v1/strategies/{strategy_id}/versions", "/api/v1/strategies/{strategy_id}/versions/{version_id}",
        "/api/v1/strategies/{strategy_id}/backtests", "/api/v1/backtests/runs", "/api/v1/backtests/runs/{run_id}",
    } <= paths
