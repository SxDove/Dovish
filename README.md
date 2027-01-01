# Dovish 量化研究平台

Dovish 是一个由 Next.js 前端和 FastAPI 后端组成的 A 股量化分析与策略研究项目。应用代码、研究报告、运行数据和个人资料按用途分区保存。

## 从这里开始

- 日常启动：运行根目录的 `start.bat`，前端地址为 `http://localhost:3000`，后端文档为 `http://localhost:8000/docs`。本地 API 统一走 `localhost`，避免 VS Code 的云主机端口转发占用 `127.0.0.1`。
- 系统监控台：`http://localhost:3000/monitor`。`start.bat` 会在前后端就绪后自动打开监控台和首页。
- 数据库中心：`http://localhost:3000/database`。实时查看 PostgreSQL 体积、表行数、数据覆盖与同步审计，并可一键触发采集层增量同步。
- 新机器部署与后端分层：阅读 [docs/开发文档.md](docs/开发文档.md)。
- 浏览全部目录：打开 `docs/项目目录.html`。该页面由 `tools/build_project_catalog.py` 根据当前文件生成。
- 查看整理记录：阅读 `docs/整理记录-20261224.md`。
- 参与后端/数据开发：先阅读 [docs/开发文档.md](docs/开发文档.md)，其中统一包含本地 PostgreSQL、数据契约、配置项、Tushare 权限矩阵与清理记录。

## 目录职责

| 目录 | 职责 |
| --- | --- |
| `frontend/` | Next.js 16、React 19、TypeScript、ECharts 页面、系统监控台与应用内 API 路由 |
| `backend/` | 干净的正式分层 FastAPI 服务：`core` 基础设施、`data_sources` 数据源、`models/db` 表结构、`repositories` SQL 读写、`services` 编排、`api` 薄路由；已无 `legacy` 过渡目录 |
| `research/` | PTrade/聚宽策略、专题研究、回测脚本、导出报告与 API 摘录 |
| `docs/` | 部署文档、架构图、速查资料、清理记录与可视化目录 |
| `tools/` | 当前使用的因子校验与行业数据辅助脚本 |
| `personal/` | 408/考研资料、营养与中医表生成器、简历资料；不参与应用运行 |
| `archive/` | 旧源码备份、历史设计草稿和冗余内容；仅用于追溯 |

## 数据与配置边界

- **Tushare 是核心数据源**。AkShare 运行代码、降级分支、依赖和路由已经移除。
- **结构化数据主链路已切到云端 PostgreSQL**：`backend/scripts/sync_data.py` 负责元数据、全 A 股日线/复权/每日指标、66 只 ETF/LOF 日线、全指等权与上证指数日线和三年财务数据的幂等同步。`/sectors` 已改读 `/api/v1/sectors/overview`，查询期不访问 Tushare。
- **数据库中心**：`/database` 每 15 秒读取 `/api/v1/database/overview`；`POST /api/v1/database/sync` 在后台按步骤调用 `IngestionService`，通过 `/api/v1/database/sync` 返回实时进度，结果写入 `ingestion_run`。
- **Agent 脚手架**：`backend/app/agent/` 已落地类型化工具契约、注册表与 3 个真实只读 PostgreSQL 工具；`GET /api/v1/agent/capabilities` 可查看能力清单。当前前端 `/api/agent` 仍是临时模型网关，正式运行时与证据审计按开发文档的 Agent 专项方案推进。
- **聚宽式回测研究实验室**：`http://localhost:3000/backtest` 只保留自由 Python 策略代码模式。自研日频事件循环按 `joinquant_pilot` 的交易语义实现了 `from jqdata import *` 兼容、`run_daily/run_weekly/run_monthly`（周期内第 n 个交易日、负数倒数、HH:MM 与偏移时间）、`get_price/history/attribute_history`（原始/前复权/后复权且禁止读取未来行情）、`set_option/set_order_cost/set_slippage`、T+1、100 股整手、成交量参与率、最低佣金、印花税和滑点。撮合用未复权真实价格，包含昨收与板块规则推算的涨跌停限制；指标采用 250 个交易日、初始资金净值第 0 点、日胜率/盈亏比、单边年化换手及 Alpha/Beta。申万 2021 一级历史成分 API 保留给策略代码主动调用，页面可导出汇总/交易 CSV 并展开委托与拒单原因。
- **资金流与妙想选股已整体移除**：后端路由、数据源、前端页面、导航、监控探针、环境变量与本地 Cookie 均已删除；新闻链路保留，包括 `/news`、`/api/global-news` 与 `/api/news/search`。
- **旧后端已清零**：`app/legacy` 的旧算法、兼容路由和 1,800 多个旧筛选缓存全部删除；CANSLIM 的日期、板块强度、个股查询也已迁入正式 `/api/v1/screen/canslim/*`。
- 结构化事实全部采用云端 PostgreSQL；仅保留的新闻功能使用 `core/cache.py` 做小幅 TTL 缓存，不保存业务事实。
- 本地 PostgreSQL 使用根目录 `compose.yaml`，默认仅绑定 `127.0.0.1:5432`；配置变量见 [docs/开发文档.md](docs/开发文档.md)。
- 当前本地项目的 `backend/.env` 已改为连接云端 PostgreSQL：`start.bat` 会先通过 `dovish-cloud-db` SSH 配置建立本机 `127.0.0.1:15432` → 云端 `127.0.0.1:5432` 隧道。云端部署说明见 [docs/开发文档.md](docs/开发文档.md)。
- 同花顺代码、Cookie 配置、日内效应、产业链与对应页面已全部移除；新闻采用正式分层：东财 7×24 全球快讯经 `data_sources/eastmoney/global_news.py → services/news.py → api/news.py` 提供，不接入资金流或选股逻辑。
- `frontend/node_modules/`、`frontend/.next/`、`backend/.venv/` 及本地工具目录属于环境产物，不纳入目录导航的默认视图。

## 重新生成目录页

```powershell
python tools/build_project_catalog.py
```

脚本只扫描当前工作区并重写 `docs/项目目录.html`。

## 系统监控台

监控台位于 `/monitor`，后端状态接口为 `/api/monitor/status`：

- 核心探针每 10 秒检查后端健康、云端 PostgreSQL 只读访问与 CANSLIM 可用交易日。
- 业务探针每 60 秒检查全球快讯与个股新闻等只读接口，并缓存一分钟。
- 全市场扫描、个股诊断与 POST 接口采用被动观测，真实页面调用后自动记录状态、HTTP 码与耗时。
- 前端页面由浏览器同源探活，每 30 秒更新一次。
