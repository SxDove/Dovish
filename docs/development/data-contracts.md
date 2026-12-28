# 数据契约与存储规范

## 核心决策

采用混合存储，不再让散落 JSON 充当主数据库：

| 数据类别 | 存储 | 规则 |
|---|---|---|
| 证券主数据、日历、行情、估值、财务、ETF/指数、资金流 | PostgreSQL | 规范化、可约束、可版本化、可增量同步 |
| 因子、指标、信号、回测结果 | PostgreSQL，后续大数据集可转 Parquet | 必须带公式版本和输入版本 |
| Agent 会话、消息、工具调用、证据、验证结果 | PostgreSQL | 支持恢复、审计、回放 |
| 新闻/公告/PDF/网页原文、原始 API 响应 | 文件系统卷，未来可替换对象存储 | 原文不可变，按哈希寻址 |
| 热点与短时 TTL | 内存，后续需要多实例才用 Redis | 不保存系统唯一真相 |

JSON 仅保留给原始快照、调试导出、小体积配置和测试夹具，不作为标准数据仓库。

## 通用字段规范

- 内部字段使用 snake_case 英文名；前端展示名只在 DTO 层转换。
- 证券统一使用 Tushare ts_code，例如 600519.SH、000001.SZ、510300.SH。
- 数据库 trade_date/end_date 使用 DATE；created_at/available_at 使用带时区 TIMESTAMPTZ，统一存 UTC 或 Asia/Shanghai 后显式转换。
- 金额、成交量必须显式带单位后缀：amount_cny、volume_shares、market_cap_cny；禁止无单位 amount/vol 进入规范表。
- 百分比字段使用 _pct 后缀并存百分点值（1.23 表示 1.23%）；比例使用 _ratio（0.0123）。
- NULL 表示缺失；禁止用 0 冒充缺失。每条记录保留 source、ingested_at 和源数据主键/哈希。
- 所有写入幂等；唯一键冲突时按版本策略更新或插入修订，不直接覆盖无法追溯的历史值。

## 时间边界

每项历史数据至少考虑四个时间：

1. event_date/report_period：事件或报告所属日期。
2. published_at/ann_date：公开披露时间。
3. available_at：保守的可使用时间。日线收盘数据通常当日收盘后才能用；财报无具体披露时刻时保守到下一可交易时点。
4. ingested_at：Dovish 实际采集时间。

所有历史查询必须传 as_of。Repository 只返回 available_at <= as_of 的记录。回测日线信号使用 T 日收盘数据时，成交只能发生在 T+1 或更后的可交易时点。测试必须包含未来数据不变性：修改 as_of 之后的数据不得改变之前的查询与回测结果。

## 原始快照格式

第一阶段本地目录：

```text
backend/data/raw/tushare/<api_name>/<trade_date or period>/<request_hash>.json.gz
```

每个文件为封套格式：

```json
{
  "schema_version": 1,
  "source": "tushare",
  "api_name": "daily",
  "params": {"ts_code": "000001.SZ", "start_date": "20261221", "end_date": "20261228"},
  "fetched_at": "2026-12-28T12:00:00+08:00",
  "available_at": "2026-12-28T15:00:00+08:00",
  "checksum_sha256": "...",
  "payload": []
}
```

params 不得包含 Token。原始数据按源单位保存，规范化转换在 Ingestion 层完成，并写转换版本。

## 逻辑表规划

| 领域 | 表 | 关键约束 |
|---|---|---|
| 主数据 | instrument | ts_code 主键，asset_type=stock/etf/index |
| 日历 | trade_calendar | exchange + cal_date 主键，is_open、pretrade_date |
| 行情 | daily_price | ts_code + trade_date 主键，OHLC、volume_shares、amount_cny |
| 估值 | daily_basic | ts_code + trade_date 主键，PE/PB、换手率、市值 |
| 复权 | adj_factor | ts_code + trade_date 主键 |
| ETF/指数 | etf_daily、etf_nav、index_daily | 分别保留自身代码空间 |
| 财务 | financial_indicator、income_statement、balance_sheet、cash_flow | ts_code + end_date + report_type + revision_no |
| 资金流 | money_flow_daily | ts_code + trade_date 主键，统一净流入单位 |
| 因子 | factor_definition、factor_value | factor_code + version；值按 ts_code + trade_date |
| 回测 | strategy_definition、backtest_run、backtest_trade、backtest_equity | run_id 关联参数、数据版本与结果 |
| Agent | research_session、message、tool_call、evidence、claim、verification | 全链路可追溯到 session/run/evidence |
| 运维 | ingestion_run、data_quality_issue、source_capability | 记录权限、同步窗口、错误、最后成功时间 |

当前阶段先冻结逻辑契约，具体 SQLAlchemy 模型与 Alembic migration 在下一小步实现；不得先建一组无约束 JSON 列代替结构化字段。

## 缓存策略

- 原始 Tushare 数据是事实记录，不用 TTL；用 available_at、数据版本和增量同步判断新鲜度。
- 股票列表/交易日历：每日同步或版本变更更新。
- 日线/每日指标/基金/指数行情：收盘后按交易日同步，幂等 upsert。
- 财报：按公告与修订追加版本，禁止覆盖旧版本。
- 指标/因子：键包含 ts_code、trade_date、factor_code、factor_version、input_version。
- 新闻原文永久保留；摘要、情感、事件、向量是可重算派生数据，带模型和 prompt 版本。
- Agent 会话与证据不可当缓存清理；报告可按 run_id 重放。
- TTL 缓存只用于短期加速，任何缓存丢失都不能导致事实数据永久丢失。

## 过渡期缓存清单

当前代码仍存在 app/cache.py 的 data/cache、canslim/sectors/trend 的 backend/data/cache 专用 JSON、进程内进度状态。它们只用于兼容现有页面：

- 禁止新增使用这些路径的模块；
- 后续逐个迁移到 PostgreSQL Repository；
- 2027 年新 Agent/回测代码不得依赖这些 JSON；
- 清理旧缓存前必须确认对应 API 已迁移并有回归测试。
