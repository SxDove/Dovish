"""User-authored script backtest endpoint."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi import Query
from sqlalchemy.orm import Session

from app.backtest.script_contracts import ScriptBacktestRequest
from app.backtest.script_runtime import StrategyExecutionError, StrategyRuntime
from app.db.session import get_db
from app.services.backtest_library import BacktestLibraryService, BacktestRunNotFound

router = APIRouter(prefix="/api/v1/backtests", tags=["backtests"])


@router.post("/script-runs")
def run_script_backtest(request: ScriptBacktestRequest, db: Session = Depends(get_db)):
    """Run a user-authored daily strategy in the restricted self-built event loop."""
    try:
        return StrategyRuntime(db, request).run()
    except StrategyExecutionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/runs")
def list_all_backtest_runs(
    status: str | None = Query(default=None, pattern="^(running|success|failed)$"),
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """List persisted strategy backtests, newest first."""
    return BacktestLibraryService(db).list_runs(status=status, limit=limit, offset=offset)


@router.get("/runs/{run_id}")
def get_backtest_run(run_id: int, db: Session = Depends(get_db)):
    """Reopen one persisted run with its exact result snapshot."""
    try:
        return BacktestLibraryService(db).get_run(run_id)
    except BacktestRunNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
