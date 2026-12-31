"""Chinese documentation attached to every ORM table and column.

PostgreSQL stores these strings as COMMENT metadata. DBeaver displays them in
the Properties/Description panels without affecting query results.
"""
from __future__ import annotations

from app.models.base import Base

TABLE_COMMENTS = {
    "instrument": "标的参考主数据：股票、基金、指数的统一代码与基础信息",
    "trade_calendar": "交易所交易日历：标记自然日是否为交易日",
    "ingestion_run": "数据同步审计：每次采集的参数、状态、行数和错误",
    "daily_price": "A股日线行情：标准化为人民币价格、股数和元金额",
    "etf_daily": "ETF与LOF日线行情：未复权价格、成交量和成交额，供板块总览使用",
    "adj_factor": "复权因子：用于把未复权价格换算为前复权或后复权价格",
    "daily_basic": "每日估值与交易指标：换手率、PE/PB、股本和市值",
    "index_daily": "指数日线行情：用于市场宽度和大盘趋势基准，目前存全指等权 932535.CSI",
    "income_statement": "上市公司利润表：核心指标及 Tushare 完整原始字段",
    "balance_sheet": "上市公司资产负债表：核心指标及完整原始字段",
    "cash_flow": "上市公司现金流量表：经营、投资、筹资现金流及原始字段",
    "financial_indicator": "上市公司财务指标：ROE、利润率、偿债能力、EPS 和同比增速",
}

_SOURCE = {
    "source": "数据来源标识，例如 tushare",
    "source_hash": "规范化源记录的 SHA-256 哈希，用于判断内容是否变化",
    "available_at": "保守可用时间（UTC）；历史查询只允许读取该时间不晚于 as_of 的记录",
    "ingested_at": "本条记录写入 Dovish 数据库的时间（UTC）",
    "updated_at": "本条记录最近一次被更新或覆盖的时间（UTC）",
}

COLUMN_COMMENTS = {
    "instrument": {
        "ts_code": "Tushare 统一证券代码，如 000001.SZ、600519.SH、510300.SH",
        "symbol": "不带交易所后缀的证券代码，如 000001",
        "name": "证券简称或基金/指数名称",
        "asset_type": "资产类型：stock 股票、fund 基金、index 指数",
        "exchange": "所属交易所或指数发布机构代码，如 SSE、SZSE、BSE、CSI",
        "market": "交易市场或板块分类，如主板、创业板、科创板",
        "industry": "股票所属 Tushare 行业分类；非股票或缺失时为空",
        "list_status": "上市状态：L 上市、D 退市、P 暂停上市",
        "list_date": "上市日期；指数或基金可能为空",
        "delist_date": "退市或终止日期；仍在交易时为空",
        "source_extra": "Tushare 原始参考信息 JSON，用于保留未单独建列的全部字段",
        **_SOURCE,
    },
    "trade_calendar": {
        "exchange": "交易所代码，目前主要同步 SSE 上交所",
        "cal_date": "自然日日期",
        "is_open": "是否为交易日：true 开市、false 休市",
        "pretrade_date": "上一个交易日日期，交易所未提供时为空",
        **_SOURCE,
    },
    "ingestion_run": {
        "id": "同步运行自增编号",
        "dataset": "同步数据集，如 instruments、daily_price、financial_indicator",
        "provider": "外部数据提供方，目前为 tushare",
        "status": "运行状态：running 执行中、success 成功、partial 部分失败、failed 失败",
        "started_at": "本次同步开始时间（UTC）",
        "finished_at": "本次同步结束时间（UTC）；仍在运行时为空",
        "rows_fetched": "本次从数据源获取到的记录数",
        "rows_written": "本次成功提交到数据库的记录数（upsert 也计入）",
        "request_params": "本次同步参数 JSON，如日期范围、数据集和并发数",
        "error_message": "失败或部分失败时的错误摘要；成功时为空",
    },
    "daily_price": {
        "ts_code": "证券代码，如 000001.SZ",
        "trade_date": "交易日期",
        "open_price_cny": "开盘价，单位：元（未复权）",
        "high_price_cny": "最高价，单位：元（未复权）",
        "low_price_cny": "最低价，单位：元（未复权）",
        "close_price_cny": "收盘价，单位：元（未复权）",
        "prev_close_price_cny": "前收盘价，单位：元（未复权）",
        "price_change_cny": "相对前收盘价的涨跌额，单位：元",
        "price_change_pct": "涨跌幅，单位：百分点；例如 1.23 表示上涨 1.23%",
        "volume_shares": "成交量，已从 Tushare 的“手”乘以 100 换算为股",
        "amount_cny": "成交额，已从 Tushare 的“千元”乘以 1000 换算为元",
        **_SOURCE,
    },
    "etf_daily": {
        "ts_code": "基金代码，如 518880.SH、159980.SZ",
        "trade_date": "基金交易日期",
        "open_price_cny": "开盘价，单位：元（未复权）",
        "high_price_cny": "最高价，单位：元（未复权）",
        "low_price_cny": "最低价，单位：元（未复权）",
        "close_price_cny": "收盘价，单位：元（未复权）",
        "prev_close_price_cny": "前收盘价，单位：元（未复权）",
        "price_change_cny": "相对前收盘价的涨跌额，单位：元",
        "price_change_pct": "涨跌幅，单位：百分点；例如 1.23 表示上涨 1.23%",
        "volume_shares": "成交量，已从 Tushare 的“手”乘以 100 换算为股",
        "amount_cny": "成交额，已从 Tushare 的“千元”乘以 1000 换算为元",
        **_SOURCE,
    },
    "adj_factor": {
        "ts_code": "证券代码",
        "trade_date": "交易日期",
        "adjustment_factor": "复权因子；复权价=未复权价×复权因子÷基准日复权因子",
        **_SOURCE,
    },
    "daily_basic": {
        "ts_code": "证券代码",
        "trade_date": "交易日期",
        "close_price_cny": "当日收盘价，单位：元",
        "turnover_rate_pct": "换手率，单位：百分点",
        "free_float_turnover_rate_pct": "自由流通股本换手率，单位：百分点",
        "volume_ratio": "量比：当日成交量与近期平均成交量之比",
        "pe_ratio": "市盈率（总市值/净利润）；亏损或缺失时为空",
        "pe_ttm_ratio": "滚动市盈率 TTM；亏损或缺失时为空",
        "pb_ratio": "市净率（总市值/归母净资产）",
        "ps_ratio": "市销率（总市值/营业收入）",
        "ps_ttm_ratio": "滚动市销率 TTM",
        "dividend_yield_pct": "股息率，单位：百分点",
        "dividend_yield_ttm_pct": "滚动股息率，单位：百分点",
        "total_shares": "总股本，已换算为股",
        "float_shares": "流通股本，已换算为股",
        "free_float_shares": "自由流通股本，已换算为股",
        "total_market_cap_cny": "总市值，已从万元换算为元",
        "circulating_market_cap_cny": "流通市值，已从万元换算为元",
        **_SOURCE,
    },
    "index_daily": {
        "ts_code": "指数代码，目前重点基准为 932535.CSI 全指等权",
        "trade_date": "指数行情交易日期",
        "open_points": "开盘点位，单位：点",
        "high_points": "最高点位，单位：点",
        "low_points": "最低点位，单位：点",
        "close_points": "收盘点位，单位：点；全指等权用于市场宽度 MA10 判断",
        "prev_close_points": "前收盘点位，单位：点",
        "change_points": "相对前收盘的涨跌点数",
        "price_change_pct": "指数涨跌幅，单位：百分点",
        "volume_shares": "成交量，按源单位换算为股；指数可能为空",
        "amount_cny": "成交额，换算为元；指数可能为空",
        **_SOURCE,
    },
    "income_statement": {
        "ts_code": "证券代码",
        "end_date": "报告期截止日，如 20260930 表示 2026 年三季报",
        "ann_date": "公告日期；用于区分不同披露批次",
        "report_type": "报表类型，Tushare report_type；1 为合并报表常用类型",
        "update_flag": "更新标记：0 原始或更正前、1 更新后；与公告日共同组成版本键",
        "f_ann_date": "实际公告日期；源数据缺失时为空",
        "comp_type": "公司类型代码，Tushare comp_type",
        "total_revenue_cny": "营业总收入，单位：元",
        "revenue_cny": "营业收入，单位：元",
        "operating_profit_cny": "营业利润，单位：元",
        "total_profit_cny": "利润总额，单位：元",
        "net_income_cny": "净利润（含少数股东损益），单位：元",
        "net_income_attributable_cny": "归属于母公司股东的净利润，单位：元",
        "basic_eps_cny": "基本每股收益，单位：元/股",
        "raw_payload": "Tushare 原始利润表完整字段 JSON，共保留源接口全部列",
        **_SOURCE,
    },
    "balance_sheet": {
        "ts_code": "证券代码",
        "end_date": "报告期截止日",
        "ann_date": "公告日期",
        "report_type": "报表类型，Tushare report_type",
        "update_flag": "更新标记：0 原始或更正前、1 更新后",
        "f_ann_date": "实际公告日期；源数据缺失时为空",
        "comp_type": "公司类型代码，Tushare comp_type",
        "total_assets_cny": "资产总计，单位：元",
        "total_liabilities_cny": "负债合计，单位：元",
        "total_equity_cny": "归属于母公司股东权益合计（不含少数股东权益），单位：元",
        "monetary_funds_cny": "货币资金，单位：元；银行等特殊行业可能为空",
        "accounts_receivable_cny": "应收账款，单位：元；特殊行业可能为空",
        "inventories_cny": "存货，单位：元；特殊行业可能为空",
        "fixed_assets_cny": "固定资产，单位：元",
        "raw_payload": "Tushare 原始资产负债表完整字段 JSON",
        **_SOURCE,
    },
    "cash_flow": {
        "ts_code": "证券代码",
        "end_date": "报告期截止日",
        "ann_date": "公告日期",
        "report_type": "报表类型，Tushare report_type",
        "update_flag": "更新标记：0 原始或更正前、1 更新后",
        "f_ann_date": "实际公告日期；源数据缺失时为空",
        "comp_type": "公司类型代码，Tushare comp_type",
        "operating_cash_flow_cny": "经营活动产生的现金流量净额，单位：元",
        "investing_cash_flow_cny": "投资活动产生的现金流量净额，单位：元",
        "financing_cash_flow_cny": "筹资活动产生的现金流量净额，单位：元",
        "net_cash_increase_cny": "现金及现金等价物净增加额，单位：元",
        "raw_payload": "Tushare 原始现金流量表完整字段 JSON",
        **_SOURCE,
    },
    "financial_indicator": {
        "ts_code": "证券代码",
        "end_date": "报告期截止日",
        "ann_date": "公告日期；同一报告期存在多条时取字段最完整的一条",
        "roe_pct": "净资产收益率 ROE，单位：百分点",
        "roe_waa_pct": "加权平均净资产收益率 ROE_WAA，单位：百分点",
        "roe_diluted_pct": "扣非加权净资产收益率，单位：百分点",
        "roa_pct": "总资产收益率 ROA，单位：百分点",
        "gross_margin_pct": "销售毛利率，单位：百分点",
        "net_margin_pct": "销售净利率，单位：百分点",
        "debt_to_assets_pct": "资产负债率，单位：百分点",
        "current_ratio": "流动比率，倍",
        "quick_ratio": "速动比率，倍",
        "eps_cny": "基本每股收益，单位：元/股",
        "bps_cny": "每股净资产，单位：元/股",
        "operating_cash_flow_per_share_cny": "每股经营活动现金流量，单位：元/股",
        "revenue_yoy_pct": "营业收入同比增长率，单位：百分点",
        "net_profit_yoy_pct": "净利润同比增长率，单位：百分点",
        "deducted_net_profit_yoy_pct": "扣除非经常性损益后的净利润同比增长率，单位：百分点",
        "raw_payload": "Tushare 原始财务指标完整字段 JSON，共保留源接口全部列",
        **_SOURCE,
    },
}


def apply_comments() -> None:
    for table_name, table_comment in TABLE_COMMENTS.items():
        table = Base.metadata.tables[table_name]
        columns = COLUMN_COMMENTS[table_name]
        actual = set(table.columns.keys())
        expected = set(columns)
        if actual != expected:
            raise RuntimeError(f"Chinese comments out of sync for {table_name}: missing={sorted(actual - expected)}, stale={sorted(expected - actual)}")
        table.comment = table_comment
        for column_name, comment in columns.items():
            table.c[column_name].comment = comment


apply_comments()
