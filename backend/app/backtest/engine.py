"""Single-configuration industry-decline reversal backtest over PostgreSQL facts.

The engine is intentionally deterministic: tests can replay it from stored data,
and the Agent only schedules it and explains its outputs.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.backtest.contracts import BacktestRequest
from app.backtest.metrics import performance_metrics
from app.repositories.market_reader import SqlMarketRepository
from app.repositories.industry_reader import SqlIndustryRepository
from app.repositories.metadata_reader import SqlMetadataRepository
from app.services.analytics.sector import equal_weight_industry_returns, rank_industries


class BacktestDataError(ValueError):
    pass


class IndustryDropBacktestEngine:
    def __init__(self, session: Session):
        self.session = session
        self.market = SqlMarketRepository(session)
        self.metadata = SqlMetadataRepository(session)
        self.industry = SqlIndustryRepository(session)

    @staticmethod
    def _pct(value: float) -> float:
        return round(value * 100.0, 4)

    def _weekly_execution_pairs(self, request: BacktestRequest, all_dates: list[date]) -> list[tuple[int, date, date]]:
        pairs = []
        for index in range(request.n, len(all_dates) - 1):
            signal_day, execution_day = all_dates[index], all_dates[index + 1]
            signal_week = signal_day.isocalendar()[:2]
            next_week = execution_day.isocalendar()[:2]
            if signal_week != next_week and request.start_date <= execution_day <= request.end_date:
                pairs.append((index, signal_day, execution_day))
        return pairs

    def _build_signals(self, request: BacktestRequest, all_dates: list[date], pairs: list[tuple[int, date, date]]) -> list[dict[str, Any]]:
        if not pairs:
            raise BacktestDataError("没有可执行的周度调仓日；请扩大日期范围或缩短观察窗口 n")
        snapshot_dates = sorted({day for index, signal_day, _ in pairs for day in (signal_day, all_dates[index - request.n])})
        snapshots: dict[date, dict[str, float]] = defaultdict(dict)
        for code, day, adjusted_close in self.market.get_adjusted_close_snapshots(snapshot_dates):
            if adjusted_close is not None:
                snapshots[day][code] = float(adjusted_close)

        instruments = {item.ts_code: item for item in self.metadata.list_instruments(asset_type="stock", list_status="L")}
        plans = []
        for index, signal_day, execution_day in pairs:
            base_day = all_dates[index - request.n]
            current, base = snapshots.get(signal_day, {}), snapshots.get(base_day, {})
            industry_by_code = self.industry.industry_map_as_of(signal_day)
            stock_returns: dict[str, float] = {}
            for code, price in current.items():
                previous = base.get(code)
                instrument = instruments.get(code)
                if previous is None or previous <= 0 or price <= 0 or instrument is None:
                    continue
                if request.exclude_st and ("ST" in instrument.name.upper() or "退" in instrument.name):
                    continue
                if instrument.list_date is not None and instrument.list_date > base_day:
                    continue
                stock_returns[code] = price / previous - 1.0

            industry_returns = equal_weight_industry_returns(stock_returns, industry_by_code)
            ranked_industries = rank_industries(industry_returns, ascending=True)
            selected_industries = ranked_industries[: request.m]
            selected_industry_names = [name for name, _ in selected_industries]
            selected_codes: list[str] = []
            if request.stock_scope == "per_industry":
                for industry in selected_industry_names:
                    members = sorted(
                        ((code, value) for code, value in stock_returns.items() if industry_by_code.get(code) == industry),
                        key=lambda item: (item[1], item[0]),
                    )
                    selected_codes.extend(code for code, _ in members[: request.p])
            else:
                pool = [
                    (code, value)
                    for code, value in stock_returns.items()
                    if industry_by_code.get(code) in selected_industry_names
                ]
                pool.sort(key=lambda item: (item[1], item[0]))
                selected_codes = [code for code, _ in pool[: request.p]]

            plans.append({
                "signal_date": signal_day,
                "execution_date": execution_day,
                "lookback_base_date": base_day,
                "selected_industries": [
                    {"name": name, "return": value, "return_pct": self._pct(value)} for name, value in selected_industries
                ],
                "selected_codes": list(dict.fromkeys(selected_codes)),
                "stock_returns": stock_returns,
                "industry_returns_count": len(industry_returns),
            })
        return plans

    def _load_bars(self, codes: list[str], start: date, end: date) -> dict[tuple[str, date], dict[str, float]]:
        bars = {}
        for code, day, open_price, high, low, close, _volume in self.market.get_adjusted_ohlc_for_codes(codes, start, end):
            bars[(code, day)] = {
                "open": float(open_price) if open_price is not None else 0.0,
                "high": float(high) if high is not None else 0.0,
                "low": float(low) if low is not None else 0.0,
                "close": float(close) if close is not None else 0.0,
            }
        return bars

    def _benchmark(self, request: BacktestRequest, days: list[date]) -> dict[date, float]:
        rows = self.market.get_index_daily(request.benchmark_code, request.start_date, request.end_date)
        return {row.trade_date: float(row.close_points) for row in rows if row.close_points is not None}

    def run(self, request: BacktestRequest) -> dict[str, Any]:
        history_start = request.start_date - timedelta(days=request.n * 2 + 60)
        all_dates = sorted(self.market.existing_trade_dates("daily_price", history_start, request.end_date))
        if len(all_dates) <= request.n + 1:
            raise BacktestDataError("历史交易日不足，无法完成观察窗口和调仓")
        pairs = self._weekly_execution_pairs(request, all_dates)
        plans = self._build_signals(request, all_dates, pairs)
        execution_map = {plan["execution_date"]: plan for plan in plans}
        selected_codes = sorted({code for plan in plans for code in plan["selected_codes"]})
        bars = self._load_bars(selected_codes, request.start_date, request.end_date)
        instruments = {item.ts_code: item for item in self.metadata.list_instruments(asset_type="stock", list_status="L")}
        benchmark_prices = self._benchmark(request, all_dates)
        backtest_days = [day for day in all_dates if request.start_date <= day <= request.end_date]
        if not backtest_days:
            raise BacktestDataError("回测区间内没有交易数据")

        cash = request.initial_capital
        holdings: dict[str, float] = {}
        last_mark: dict[str, float] = {}
        trades: list[dict[str, Any]] = []
        equity_curve: list[dict[str, Any]] = []
        rebalance_log: list[dict[str, Any]] = []
        turnover_notional = 0.0
        executed_rebalances = 0
        buy_rate = (request.commission_bps + request.slippage_bps) / 10_000.0
        sell_rate = (request.commission_bps + request.stamp_duty_sell_bps + request.slippage_bps) / 10_000.0
        benchmark_base = next((benchmark_prices[day] for day in backtest_days if day in benchmark_prices and benchmark_prices[day] > 0), None)
        benchmark_last = benchmark_base

        for day in backtest_days:
            plan = execution_map.get(day)
            if plan is not None:
                selected = plan["selected_codes"]
                tradeable_targets = [code for code in selected if (code, day) in bars and bars[(code, day)]["open"] > 0]
                frozen = [code for code in holdings if (code, day) not in bars or bars[(code, day)]["open"] <= 0]
                total_open_before = cash
                for code, units in holdings.items():
                    price = bars[(code, day)]["open"] if code not in frozen else last_mark.get(code, 0.0)
                    total_open_before += units * price
                frozen_value = sum(holdings[code] * last_mark.get(code, 0.0) for code in frozen)
                investable_value = max(0.0, total_open_before - frozen_value)
                target_value = investable_value / len(tradeable_targets) if tradeable_targets else 0.0
                desired_units = {code: target_value / bars[(code, day)]["open"] for code in tradeable_targets}

                # Sell reductions first, then buy increases with the proceeds after costs.
                for code in list(holdings):
                    if code in frozen:
                        continue
                    current_units = holdings[code]
                    desired = desired_units.get(code, 0.0)
                    if desired + 1e-10 < current_units:
                        sold_units = current_units - desired
                        price = bars[(code, day)]["open"]
                        gross = sold_units * price
                        cost = gross * sell_rate
                        cash += gross - cost
                        turnover_notional += gross
                        instrument = instruments.get(code)
                        trades.append({
                            "date": day.isoformat(), "ts_code": code, "name": instrument.name if instrument else code,
                            "industry": instrument.industry if instrument else "", "side": "SELL", "price": round(price, 6),
                            "quantity": round(sold_units, 6), "amount": round(gross, 2), "cost": round(cost, 2), "reason": "weekly_rebalance",
                        })
                        if desired <= 1e-10:
                            holdings.pop(code, None)
                        else:
                            holdings[code] = desired

                pending_buys = []
                for code, desired in desired_units.items():
                    current_units = holdings.get(code, 0.0)
                    if desired > current_units + 1e-10:
                        needed_units = desired - current_units
                        price = bars[(code, day)]["open"]
                        pending_buys.append((code, price, needed_units, needed_units * price))
                required_cash = sum(gross * (1.0 + buy_rate) for *_, gross in pending_buys)
                scale = min(1.0, cash / required_cash) if required_cash > 0 and cash > 0 else 0.0
                for code, price, needed_units, gross in pending_buys:
                    if scale <= 0:
                        break
                    gross *= scale
                    units = gross / price
                    cost = gross * buy_rate
                    cash -= gross + cost
                    holdings[code] = holdings.get(code, 0.0) + units
                    turnover_notional += gross
                    instrument = instruments.get(code)
                    trades.append({
                        "date": day.isoformat(), "ts_code": code, "name": instrument.name if instrument else code,
                        "industry": instrument.industry if instrument else "", "side": "BUY", "price": round(price, 6),
                        "quantity": round(units, 6), "amount": round(gross, 2), "cost": round(cost, 2), "reason": "weekly_rebalance",
                    })
                executed_rebalances += 1
                rebalance_log.append({
                    "signal_date": plan["signal_date"].isoformat(), "execution_date": day.isoformat(),
                    "lookback_base_date": plan["lookback_base_date"].isoformat(), "selected_industries": plan["selected_industries"],
                    "selected_codes": selected, "target_holdings": tradeable_targets, "frozen_codes": frozen,
                    "investable_value": round(investable_value, 2),
                })

            for code in holdings:
                bar = bars.get((code, day))
                if bar and bar["close"] > 0:
                    last_mark[code] = bar["close"]
            holdings_value = sum(units * last_mark.get(code, 0.0) for code, units in holdings.items())
            equity = cash + holdings_value
            if day in benchmark_prices:
                benchmark_last = benchmark_prices[day]
            benchmark_equity = request.initial_capital * benchmark_last / benchmark_base if benchmark_base and benchmark_last else None
            equity_curve.append({
                "date": day.isoformat(), "equity": round(equity, 2), "cash": round(cash, 2),
                "holdings_value": round(holdings_value, 2), "benchmark_equity": round(benchmark_equity, 2) if benchmark_equity is not None else None,
            })

        dates = [date.fromisoformat(item["date"]) for item in equity_curve]
        aligned_benchmark = [item["benchmark_equity"] for item in equity_curve]
        strategy_metrics = performance_metrics(
            [item["equity"] for item in equity_curve], dates,
            risk_free_rate=request.risk_free_rate,
            initial_equity=request.initial_capital,
            benchmark_equity=aligned_benchmark if all(value is not None for value in aligned_benchmark) else None,
        )
        benchmark_values = [item["benchmark_equity"] for item in equity_curve if item["benchmark_equity"] is not None]
        benchmark_dates = [item_date for item_date, item in zip(dates, equity_curve) if item["benchmark_equity"] is not None]
        benchmark_metrics = performance_metrics(benchmark_values, benchmark_dates, risk_free_rate=request.risk_free_rate) if len(benchmark_values) >= 2 else None
        excess_cumulative = strategy_metrics.get("geometric_excess_return_pct")
        if excess_cumulative is None and strategy_metrics["cumulative_return_pct"] is not None and benchmark_metrics and benchmark_metrics["cumulative_return_pct"] is not None:
            excess_cumulative = round(strategy_metrics["cumulative_return_pct"] - benchmark_metrics["cumulative_return_pct"], 4)
        strategy_metrics.update({
            "trade_count": len(trades),
            "rebalance_count": executed_rebalances,
            "turnover_total_pct": round(turnover_notional / request.initial_capital * 100, 2),
            "average_rebalance_turnover_pct": round(turnover_notional / request.initial_capital / executed_rebalances * 100, 2) if executed_rebalances else None,
            "benchmark": benchmark_metrics,
            "excess_cumulative_return_pct": excess_cumulative,
        })
        return {
            "status": "ok",
            "strategy": request.strategy,
            "request": request.model_dump(mode="json"),
            "industry_standard": "SW2021_L1_membership_as_of_signal_date",
            "data_start": all_dates[0].isoformat(), "data_end": all_dates[-1].isoformat(),
            "backtest_start": backtest_days[0].isoformat(), "backtest_end": backtest_days[-1].isoformat(),
            "rebalance_count": executed_rebalances,
            "metrics": strategy_metrics,
            "equity_curve": equity_curve,
            "trades": trades,
            "rebalances": rebalance_log,
            "open_positions": [
                {"ts_code": code, "name": instruments[code].name if code in instruments else code, "industry": instruments[code].industry if code in instruments else "", "units": round(units, 6), "last_mark": round(last_mark.get(code, 0.0), 6)}
                for code, units in holdings.items()
            ],
            "assumptions": [
                "行业分类使用申万2021版一级行业，并按申万成分纳入/剔除日期还原每个信号日当时成分",
                "行业与个股信号均使用复权后总回报；行业内等权汇总",
                "每周最后一个交易日收盘形成信号，下一交易日开盘调仓",
                "使用后复权价格单位的分数份额，不模拟100股整手与涨跌停成交限制",
                "停牌无法成交的已有持仓保留，买入现金按可交易目标缩放",
                "佣金、卖出印花税、滑点按配置 bps 计入；未模拟最低5元佣金",
            ],
        }
