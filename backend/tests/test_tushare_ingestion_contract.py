from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.data_sources.tushare.financial import TushareFinancialSource, latest_completed_report_period
from app.data_sources.tushare.market import TushareMarketSource


def test_daily_price_normalizes_hands_and_kiloyuan_to_shares_and_cny():
    row = TushareMarketSource()._normalize(
        "daily",
        {"ts_code": "000001.SZ", "trade_date": "20261229", "open": "12.07", "high": "12.20", "low": "12.00", "close": "12.14", "pre_close": "12.08", "change": "0.06", "pct_chg": "0.4967", "vol": "1366157.24", "amount": "1653924.57287"},
        date(2026, 12, 29),
    )
    assert row["volume_shares"] == Decimal("136615724.00")
    assert row["amount_cny"] == Decimal("1653924572.87000")
    assert row["source_hash"] and len(row["source_hash"]) == 64


def test_daily_basic_normalizes_ten_thousand_units():
    row = TushareMarketSource()._normalize(
        "daily_basic",
        {"ts_code": "000001.SZ", "trade_date": "20261229", "close": "12.14", "turnover_rate": "0.704", "turnover_rate_f": "1.2", "volume_ratio": "0.9", "pe": "5.1", "pe_ttm": "5.4183", "pb": "0.53", "ps": "1.2", "ps_ttm": "1.1", "dv_ratio": "5.0", "dv_ttm": "5.0", "total_share": "19405918.18", "float_share": "19405918.18", "free_share": "15000000", "total_mv": "2355878469.24", "circ_mv": "2000000000"},
        date(2026, 12, 29),
    )
    assert row["total_shares"] == Decimal("194059181800")
    assert row["total_market_cap_cny"] == Decimal("23558784692400.0")
    assert row["pe_ttm_ratio"] == Decimal("5.4183")


def test_fund_daily_normalizes_hands_and_kiloyuan_and_keeps_provenance():
    row = TushareMarketSource()._normalize_etf(
        {"ts_code": "518880.SH", "trade_date": "20261230", "pre_close": 7.386, "open": 7.222, "high": 7.289, "low": 7.221, "close": 7.277, "change": -0.109, "pct_chg": -1.4758, "vol": 3896174.01, "amount": 2827910.355},
    )
    assert row["trade_date"] == date(2026, 12, 30)
    assert row["close_price_cny"] == Decimal("7.277")
    assert row["volume_shares"] == Decimal("389617401.00")
    assert row["amount_cny"] == Decimal("2827910355.000")
    assert row["source"] == "tushare" and len(row["source_hash"]) == 64
    assert row["available_at"].isoformat() == "2026-12-30T08:00:00+00:00"


def test_financial_statement_keeps_identity_and_full_raw_payload():
    source = TushareFinancialSource()
    row = source._normalize(
        "income_statement",
        {"ts_code": "000001.SZ", "end_date": "20260930", "ann_date": "20261024", "f_ann_date": "20261024", "report_type": "1", "update_flag": "1", "total_revenue": "103100000000", "n_income_attr_p": "39186000000", "provider_only_field": "kept"},
    )
    assert row["end_date"] == date(2026, 9, 30)
    assert row["ann_date"] == date(2026, 10, 24)
    assert row["total_revenue_cny"] == Decimal("103100000000")
    assert row["raw_payload"]["provider_only_field"] == "kept"
    assert row["available_at"].date() == date(2026, 10, 24)  # 2026-10-25 00:00 China = previous UTC date


def test_indicator_dedup_prefers_more_complete_same_key_snapshot():
    source = TushareFinancialSource()
    rows = source._normalize_rows(
        "financial_indicator",
        [
            {"ts_code": "000001.SZ", "end_date": "20260630", "ann_date": "20260815", "eps": "1.1"},
            {"ts_code": "000001.SZ", "end_date": "20260630", "ann_date": "20260815", "eps": "1.2", "roe": "9.1"},
            {"ts_code": "000001.SZ", "end_date": "20260930", "ann_date": "20261024", "eps": "1.9"},
        ],
    )
    assert len(rows) == 2
    june = next(item for item in rows if item["end_date"] == date(2026, 6, 30))
    assert june["eps_cny"] == Decimal("1.2") and june["roe_pct"] == Decimal("9.1")


def test_financial_checkpoint_uses_statutory_report_deadlines():
    assert latest_completed_report_period(date(2026, 1, 20)) == date(2025, 9, 30)
    assert latest_completed_report_period(date(2026, 4, 30)) == date(2026, 3, 31)
    assert latest_completed_report_period(date(2026, 8, 31)) == date(2026, 6, 30)
    assert latest_completed_report_period(date(2026, 10, 31)) == date(2026, 9, 30)
