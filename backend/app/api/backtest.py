"""Deterministic backtest endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.backtest.contracts import BacktestRequest
from app.backtest.engine import BacktestDataError, IndustryDropBacktestEngine
from app.backtest.script_contracts import ScriptBacktestRequest
from app.backtest.script_runtime import StrategyExecutionError, StrategyRuntime
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/backtests", tags=["backtests"])


@router.post("/runs")
def run_single_backtest(request: BacktestRequest, db: Session = Depends(get_db)):
    """Run one explicit industry-decline reversal configuration synchronously."""
    try:
        return IndustryDropBacktestEngine(db).run(request)
    except BacktestDataError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/script-runs")
def run_script_backtest(request: ScriptBacktestRequest, db: Session = Depends(get_db)):
    """Run a user-authored daily strategy in the restricted self-built event loop."""
    try:
        return StrategyRuntime(db, request).run()
    except StrategyExecutionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
