"""Contracts for user-authored daily strategy scripts and saved executions."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, model_validator


class BacktestConfigRequest(BaseModel):
    start_date: date
    end_date: date
    initial_capital: float = Field(default=1_000_000.0, gt=0)
    commission_bps: float = Field(default=3.0, ge=0, le=500)
    stamp_duty_sell_bps: float = Field(default=5.0, ge=0, le=500)
    slippage_bps: float = Field(default=5.0, ge=0, le=500)
    min_commission: float = Field(default=5.0, ge=0, le=1000)
    volume_ratio: float = Field(default=0.25, gt=0, le=1)
    risk_free_rate: float = Field(default=0.0, ge=0, le=1)
    benchmark_code: str = "932535.CSI"

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_date >= self.end_date:
            raise ValueError("start_date must be before end_date")
        return self


class ScriptBacktestRequest(BacktestConfigRequest):
    code: str = Field(min_length=20, max_length=50_000, description="包含 initialize(context) 的策略 Python 代码")


class SavedBacktestRequest(BacktestConfigRequest):
    strategy_version_id: int = Field(gt=0, description="要执行的不可变策略版本主键")
