"""HTTP endpoints for the persistent strategy library and its run history."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.backtest.script_contracts import SavedBacktestRequest
from app.backtest.strategy_contracts import StrategyCreateRequest, StrategyUpdateRequest, StrategyVersionCreateRequest
from app.db.session import get_db
from app.services.backtest_library import (
    ArchivedStrategy,
    BacktestExecutionError,
    BacktestInternalError,
    BacktestLibraryService,
    DuplicateStrategyName,
    DuplicateStrategyVersion,
    StrategyNotFound,
    StrategyVersionNotFound,
)

router = APIRouter(prefix="/api/v1/strategies", tags=["strategies"])


def _service(db: Session = Depends(get_db)) -> BacktestLibraryService:
    return BacktestLibraryService(db)


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(exc))


@router.get("")
def list_strategies(status: str | None = Query(default=None, pattern="^(active|archived)$"), service: BacktestLibraryService = Depends(_service)):
    return service.list_strategies(status)


@router.post("", status_code=201)
def create_strategy(request: StrategyCreateRequest, service: BacktestLibraryService = Depends(_service)):
    try:
        return service.create_strategy(request)
    except DuplicateStrategyName as exc:
        raise _conflict(exc) from exc


@router.get("/{strategy_id}")
def get_strategy(strategy_id: int, service: BacktestLibraryService = Depends(_service)):
    try:
        return service.get_strategy(strategy_id)
    except StrategyNotFound as exc:
        raise _not_found(exc) from exc


@router.patch("/{strategy_id}")
def update_strategy(strategy_id: int, request: StrategyUpdateRequest, service: BacktestLibraryService = Depends(_service)):
    try:
        return service.update_strategy(strategy_id, request)
    except StrategyNotFound as exc:
        raise _not_found(exc) from exc
    except DuplicateStrategyName as exc:
        raise _conflict(exc) from exc


@router.delete("/{strategy_id}")
def delete_strategy(strategy_id: int, service: BacktestLibraryService = Depends(_service)):
    """Permanently delete a strategy, its versions and its backtest history."""
    try:
        return service.delete_strategy(strategy_id)
    except StrategyNotFound as exc:
        raise _not_found(exc) from exc


@router.get("/{strategy_id}/versions")
def list_versions(strategy_id: int, service: BacktestLibraryService = Depends(_service)):
    try:
        return service.list_versions(strategy_id)
    except StrategyNotFound as exc:
        raise _not_found(exc) from exc


@router.post("/{strategy_id}/versions", status_code=201)
def create_version(strategy_id: int, request: StrategyVersionCreateRequest, service: BacktestLibraryService = Depends(_service)):
    try:
        return service.create_version(strategy_id, request)
    except StrategyNotFound as exc:
        raise _not_found(exc) from exc
    except (DuplicateStrategyVersion, ArchivedStrategy) as exc:
        raise _conflict(exc) from exc


@router.get("/{strategy_id}/versions/{version_id}")
def get_version(strategy_id: int, version_id: int, service: BacktestLibraryService = Depends(_service)):
    try:
        return service.get_version(strategy_id, version_id)
    except (StrategyNotFound, StrategyVersionNotFound) as exc:
        raise _not_found(exc) from exc


@router.post("/{strategy_id}/backtests", status_code=201)
def run_saved_backtest(strategy_id: int, request: SavedBacktestRequest, service: BacktestLibraryService = Depends(_service)):
    try:
        return service.run_backtest(strategy_id, request)
    except (StrategyNotFound, StrategyVersionNotFound) as exc:
        raise _not_found(exc) from exc
    except ArchivedStrategy as exc:
        raise _conflict(exc) from exc
    except BacktestExecutionError as exc:
        raise HTTPException(status_code=422, detail=f"{exc}（已保存失败记录 #{exc.run_id}）") from exc
    except BacktestInternalError as exc:
        raise HTTPException(status_code=500, detail=f"回测内部错误（已保存失败记录 #{exc.run_id}）") from exc


@router.get("/{strategy_id}/backtests")
def list_strategy_backtests(
    strategy_id: int, status: str | None = Query(default=None, pattern="^(running|success|failed)$"),
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    service: BacktestLibraryService = Depends(_service),
):
    try:
        return service.list_runs(strategy_id=strategy_id, status=status, limit=limit, offset=offset)
    except StrategyNotFound as exc:
        raise _not_found(exc) from exc
