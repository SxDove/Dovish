# Tushare 权限矩阵

实测日期：2026-12-28。使用项目当前 Token，以最小只读窗口调用；Token 未写入文档。权限会随积分、套餐和 Tushare 调整变化，定期运行：

```powershell
backend/.venv/Scripts/python.exe backend/scripts/probe_tushare_permissions.py
```

官方入口：

- 股票数据总览：https://tushare.pro/document/2?doc_id=14
- ETF 专题：https://tushare.pro/document/2?doc_id=384
- 债券大宗交易 bond_blk：https://tushare.pro/document/2?doc_id=271（当前非核心需求且账号无权限）

## 当前实测结果

| 能力 | Tushare 接口 | 实测 | 当前定位 |
|---|---|---|---|
| 股票列表 | stock_basic | 可用，5,585 条 | P0 主数据 |
| 交易日历 | trade_cal | 可用 | P0 时间基准 |
| 日线 | daily | 可用 | P0 核心行情 |
| 每日指标 | daily_basic | 可用 | P0 估值/市值/换手 |
| 复权因子 | adj_factor | 可用 | P0 复权计算 |
| 周线/月线 | weekly、monthly | 可用 | P1，可由日线聚合或直取 |
| 涨跌停价 | stk_limit | 可用 | P1 交易约束 |
| 停复牌 | suspend_d | 调用成功，样本期空 | 扩大样本后再确认数据覆盖 |
| 利润表 | income | 可用 | P0 财务 |
| 资产负债表 | balancesheet | 可用 | P0 财务 |
| 现金流量表 | cashflow | 可用 | P0 财务 |
| 财务指标 | fina_indicator | 可用 | P0 财务 |
| 主营业务构成 | fina_mainbz | 可用 | P1 |
| 业绩预告/快报 | forecast、express | 调用成功，样本期空 | 扩大样本确认 |
| 指数基础/日线 | index_basic、index_daily | 可用 | P0 基准与大盘 |
| 基金/ETF 基础与行情 | fund_basic、fund_daily | 可用 | P0 ETF |
| 基金净值 | fund_nav | 可用 | P1 |
| 个股资金流 | moneyflow | 可用 | P0 可替代现有东财资金的候选 |
| 沪深股通资金 | moneyflow_hsgt | 可用 | P1 |
| 融资融券 | margin | 可用 | P1 |
| 龙虎榜 | top_list | 可用 | P1 |
| 涨跌停统计 | limit_list_d | 无权限 | 暂不可用；现有打板相关功能不能假设可用 |
| 分钟行情 | stk_mins | 小样本可用 | P1；入库前核对积分、历史范围和复权口径 |
| 同花顺概念/行业 | ths_index | 无权限 | 暂不可用，产业链热度暂保留过渡实现 |
| 重大新闻 | major_news | 无权限 | 新闻缺失原因；个股新闻接口返回空 + warning，不再静默降级 |
| 新闻快讯 | news | 无权限 | 后续独立评估新闻源，不混入核心行情层 |
| 债券大宗交易 | bond_blk | 无权限 | 非当前范围，需要 5000 积分 |

## 使用规则

- P0 接口进入第一批 Ingestion：stock_basic、trade_cal、daily、daily_basic、adj_factor、income、balancesheet、cashflow、fina_indicator、index_basic、index_daily、fund_basic、fund_daily、moneyflow。
- ETF 专题入口是目录页，实际入库必须细化为 fund_basic/fund_daily/fund_nav 等具体接口并保存字段文档链接。
- 空结果不等于无权限。对 suspend_d、forecast、express 应使用更大历史窗口及已知有事件的证券复测。
- 任何接口出现“没有接口/权限/积分”错误时记录为 source_capability=no_permission，不得自动切换未登记来源。
- 分钟/高频数据先评估积分、调用次数和存储量，不能直接把 stk_mins 接入全市场轮询。
- Tushare 新闻无权限时，财经快讯页面现有的东方财富/妙想实现属于过渡依赖；新 Agent 的新闻证据层必须等新闻 Provider 决策后再开发。
