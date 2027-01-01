from __future__ import annotations

from app.agent.tools import research
from app.agent.tools.base import AgentToolContext


def _context():
    return AgentToolContext(session=object())  # type: ignore[arg-type]


def _passing_details(failed: str | None = None):
    details = {key: {"pass": key != failed} for key in research._DIMENSIONS}
    details["RPS"] = 99.4
    return details


def test_canslim_tool_filters_all_dimensions_and_returns_compact_rows(monkeypatch):
    class StubCanslim:
        def __init__(self, _session):
            pass

        def screen(self, trade_date=None, min_score=5):
            return {
                "stocks": [
                    {"ts_code": "600001.SH", "name": "甲", "industry": "银行", "score": 7, "price": 10, "change_pct": 1, "details": _passing_details("A")},
                    {"ts_code": "600002.SH", "name": "乙", "industry": "计算机", "score": 8, "price": 20, "change_pct": 2, "details": _passing_details()},
                ],
                "meta": {"trade_date": "2026-12-30", "market_ok": True, "market_state": "正常", "top_sectors": ["计算机"], "total_high_score": 2},
            }

    monkeypatch.setattr(research, "CanslimScreeningService", StubCanslim)
    result = research._canslim(research.CanslimArgs(all_dims_pass=True, limit=10), _context())
    assert result["matched_before_limit"] == 1
    assert [item["ts_code"] for item in result["stocks"]] == ["600002.SH"]
    assert all(result["stocks"][0]["pass"].values())
    assert result["total_high_score"] == 2
    assert "stocks_all" not in result


def test_industry_tool_normalizes_ratio_to_percent_and_sorts(monkeypatch):
    class StubCanslim:
        def __init__(self, _session):
            pass

        def sector_rankings(self, trade_date=None):
            return {"rankings": {
                "计算机": {"d5": -0.01, "d10": 0.01, "d20": 0.01, "avg": 0.003333},
                "银行": {"d5": 0.02, "d10": 0.03, "d20": 0.03, "avg": 0.026667},
            }}

    monkeypatch.setattr(research, "CanslimScreeningService", StubCanslim)
    result = research._industries(research.IndustryArgs(limit=1), _context())
    assert result["unit"] == "percent"
    assert result["ranking_count"] == 2
    assert result["rankings"] == [{"industry": "银行", "d5_pct": 2.0, "d10_pct": 3.0, "d20_pct": 3.0, "avg_pct": 2.6667}]


def test_etf_tool_uses_scalar_slope_tail_and_sorts_requested_metric(monkeypatch):
    class StubEtf:
        def __init__(self, _session):
            pass

        def overview(self, trade_date=None):
            base = {"attr": "行业", "industry": "金融", "price": 1, "change_pct": 0.1, "gain_10d": 1, "gain_20d": 2, "slope": {"a5": [1, 2]}}
            return {"date": "20261230", "total": 2, "stocks": [
                {**base, "code": "000001", "name": "慢", "gain_5d": None},
                {**base, "code": "512800", "name": "快", "gain_5d": 3.18},
            ]}

    monkeypatch.setattr(research, "EtfScreeningService", StubEtf)
    result = research._etf(research.EtfArgs(sort_by="gain_5d", limit=2), _context())
    assert [item["code"] for item in result["funds"]] == ["512800", "000001"]
    assert result["funds"][0]["slopes"] == {"a5": 2}
    assert "date" in result and "open" not in result["funds"][0]


def test_trend_tool_drops_series_arrays_before_model_context(monkeypatch):
    class StubTrend:
        def __init__(self, _session):
            pass

        def analyze(self, code, trade_date=None):
            return {
                "ts_code": code, "trade_date": "2026-12-30", "position_sizing": {"position_ratio": 0.4},
                "chart": {"dates": ["2026-12-30"], "close": [10.0, 11.0], "ma10": [9.0, 10.0], "trend": {"label": "多头"}, "summary": "趋势向上"},
                "micro_analysis": {"score": 80}, "canslim": {"score": 6},
            }

    monkeypatch.setattr(research, "TrendScreeningService", StubTrend)
    result = research._trend(research.TrendArgs(ts_code="600519.SH"), _context())
    assert result["chart"] == {"trend": {"label": "多头"}, "summary": "趋势向上"}
    assert result["canslim"]["score"] == 6


def test_backtest_tools_exclude_raw_curves_and_untyped_fields(monkeypatch):
    class StubBacktest:
        def __init__(self, _session):
            pass

        def list_runs(self, strategy_id=None, status=None, limit=10):
            return {"count": 1, "items": [{
                "run_id": 21, "strategy_name": "CANSLIM", "status": "success", "progress_message": "x" * 1000,
                "metrics": {"cumulative_return_pct": 19.715, "equity_curve": [1, 2, 3]}, "raw_payload": "x" * 1000,
            }]}

        def get_run(self, run_id):
            return {
                "run_id": run_id, "strategy_name": "CANSLIM", "status": "success", "metrics": {"max_drawdown_pct": 24.6214, "unknown_series": [1, 2]},
                "open_positions": [{"code": "600519.SH"}], "corporate_actions": [], "trade_log": ["x"],
            }

    monkeypatch.setattr(research, "BacktestLibraryService", StubBacktest)
    listed = research._backtest_list(research.BacktestListArgs(limit=1), _context())
    assert listed["items"][0]["metrics"] == {"cumulative_return_pct": 19.715}
    assert "progress_message" not in listed["items"][0] and "raw_payload" not in listed["items"][0]
    result = research._backtest_result(research.BacktestResultArgs(run_id=21), _context())
    assert result["metrics"] == {"max_drawdown_pct": 24.6214}
    assert result["open_positions"] == [{"code": "600519.SH"}]
    assert "trade_log" not in result


def test_news_tool_survives_null_content_and_preserves_source(monkeypatch):
    class StubNews:
        def get_global_news(self, limit=50, category=""):
            return {"news": [{"title": "快讯", "content": None, "time": "2026-12-30", "category": category, "source": "东财"}]}

    monkeypatch.setattr(research, "news_service", StubNews())
    result = research._news(research.NewsArgs(scope="global", category="股票", limit=3), _context())
    assert result["news"][0]["summary"] == ""
    assert result["source"] == "eastmoney"
    assert result["news"][0]["category"] == "股票"
