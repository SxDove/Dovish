"""PostgreSQL write/read gateway for strategies, immutable versions and runs."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session, defer

from app.models.backtest import BacktestRun, Strategy, StrategyVersion


class StrategyRepository:
    def __init__(self, session: Session):
        self.session = session

    # ------------------------------------------------------------------ strategy
    def add_strategy(
        self, *, name: str, description: str, tags: list[str], status: str, now: datetime,
    ) -> Strategy:
        item = Strategy(name=name, description=description, tags=list(tags), status=status, created_at=now, updated_at=now)
        self.session.add(item)
        self.session.flush()
        return item

    def get_strategy(self, strategy_id: int) -> Strategy | None:
        return self.session.get(Strategy, strategy_id)

    def get_strategy_by_name(self, name: str) -> Strategy | None:
        return self.session.scalar(select(Strategy).where(Strategy.name == name))

    def list_strategies(self, status: str | None = None) -> list[Strategy]:
        stmt = select(Strategy).order_by(Strategy.updated_at.desc(), Strategy.id.desc())
        if status:
            stmt = stmt.where(Strategy.status == status)
        return list(self.session.scalars(stmt))

    def purge_strategy(self, strategy_id: int) -> None:
        """Hard-delete one strategy and all owned audit rows in this transaction.

        The normal immutability trigger rejects UPDATE and DELETE on
        strategy_version. A transaction-local setting only permits this
        explicit parent purge after backtest runs and versions are removed in
        dependency order. The setting disappears automatically at commit.
        """
        self.session.execute(text("SELECT set_config('dovish.allow_strategy_purge', 'on', true)"))
        self.session.execute(delete(BacktestRun).where(BacktestRun.strategy_id == strategy_id))
        self.session.execute(delete(StrategyVersion).where(StrategyVersion.strategy_id == strategy_id))
        self.session.execute(delete(Strategy).where(Strategy.id == strategy_id))

    # ------------------------------------------------------------------ versions
    def add_version(
        self, *, strategy_id: int, version_no: int, code: str, code_sha256: str,
        change_note: str, source: str, sdk_version: str, now: datetime,
    ) -> StrategyVersion:
        item = StrategyVersion(
            strategy_id=strategy_id, version_no=version_no, code=code, code_sha256=code_sha256,
            change_note=change_note, source=source, sdk_version=sdk_version, created_at=now,
        )
        self.session.add(item)
        self.session.flush()
        return item

    def get_version(self, version_id: int) -> StrategyVersion | None:
        return self.session.get(StrategyVersion, version_id)

    def latest_version(self, strategy_id: int) -> StrategyVersion | None:
        stmt = (
            select(StrategyVersion)
            .where(StrategyVersion.strategy_id == strategy_id)
            .order_by(StrategyVersion.version_no.desc())
            .limit(1)
        )
        return self.session.scalar(stmt)

    def list_versions(self, strategy_id: int) -> list[StrategyVersion]:
        stmt = (
            select(StrategyVersion)
            .where(StrategyVersion.strategy_id == strategy_id)
            .order_by(StrategyVersion.version_no.desc())
        )
        return list(self.session.scalars(stmt))

    def count_versions(self, strategy_id: int) -> int:
        stmt = select(func.count()).select_from(StrategyVersion).where(StrategyVersion.strategy_id == strategy_id)
        return int(self.session.execute(stmt).scalar_one())

    # ------------------------------------------------------------------ runs
    def add_run(
        self, *, strategy_id: int, strategy_version_id: int, engine_version: str,
        start_date, end_date, initial_capital: float, request_params: dict[str, Any], now: datetime,
    ) -> BacktestRun:
        item = BacktestRun(
            strategy_id=strategy_id, strategy_version_id=strategy_version_id,
            status="running", engine_version=engine_version, start_date=start_date, end_date=end_date,
            initial_capital=Decimal(str(initial_capital)), request_params=request_params,
            created_at=now, finished_at=None, total_days=None, processed_days=0,
            current_date=None, progress_message="初始化策略",
        )
        self.session.add(item)
        self.session.flush()
        return item

    def get_run(self, run_id: int) -> BacktestRun | None:
        return self.session.get(BacktestRun, run_id)

    def list_running_runs(self) -> list[BacktestRun]:
        stmt = select(BacktestRun).where(BacktestRun.status == "running")
        return list(self.session.scalars(stmt))

    def list_runs(self, strategy_id: int | None = None, status: str | None = None, limit: int = 50, offset: int = 0) -> list[BacktestRun]:
        stmt = (
            select(BacktestRun)
            .options(defer(BacktestRun.result_payload), defer(BacktestRun.request_params))
            .order_by(BacktestRun.created_at.desc(), BacktestRun.id.desc())
            .limit(limit)
            .offset(offset)
        )
        if strategy_id is not None:
            stmt = stmt.where(BacktestRun.strategy_id == strategy_id)
        if status:
            stmt = stmt.where(BacktestRun.status == status)
        return list(self.session.scalars(stmt))

    def latest_run(self, strategy_id: int) -> BacktestRun | None:
        stmt = (
            select(BacktestRun)
            .options(defer(BacktestRun.result_payload), defer(BacktestRun.request_params))
            .where(BacktestRun.strategy_id == strategy_id)
            .order_by(BacktestRun.created_at.desc(), BacktestRun.id.desc())
            .limit(1)
        )
        return self.session.scalar(stmt)

    def count_runs(self, strategy_id: int) -> int:
        stmt = select(func.count()).select_from(BacktestRun).where(BacktestRun.strategy_id == strategy_id)
        return int(self.session.execute(stmt).scalar_one())
