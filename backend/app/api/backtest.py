"""Deterministic backtest endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.backtest.contracts import BacktestRequest
from app.backtest.engine import BacktestDataError, IndustryDropBacktestEngine
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/backtests", tags=["backtests"])


@router.post("/runs")
def run_single_backtest(request: BacktestRequest, db: Session = Depends(get_db)):
    """Run one explicit industry-decline reversal configuration synchronously."""
    try:
        return IndustryDropBacktestEngine(db).run(request)
    except BacktestDataError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
