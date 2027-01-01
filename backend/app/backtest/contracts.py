"""Typed request contracts for deterministic backtests."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class BacktestRequest(BaseModel):
    strategy: Literal["industry_drop_reversal"] = "industry_drop_reversal"
    n: int = Field(ge=5, le=250, description="股票与行业跌幅观察窗口（交易日）")
    m: int = Field(ge=1, le=100, description="选择跌幅最大的行业数量")
    p: int = Field(ge=1, le=50, description="选股数量；含义由 stock_scope 决定")
    stock_scope: Literal["per_industry", "across_selected"] = Field(
        description="per_industry=每个入选行业各选p只；across_selected=入选行业合计选p只",
    )
    start_date: date
    end_date: date
    initial_capital: float = Field(default=1_000_000.0, gt=0)
    commission_bps: float = Field(default=3.0, ge=0, le=500)
    stamp_duty_sell_bps: float = Field(default=5.0, ge=0, le=500)
    slippage_bps: float = Field(default=5.0, ge=0, le=500)
    risk_free_rate: float = Field(default=0.0, ge=0, le=1)
    benchmark_code: str = "932535.CSI"
    exclude_st: bool = True

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_date >= self.end_date:
            raise ValueError("start_date must be before end_date")
        return self
