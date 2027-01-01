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
- **正式投研 Agent Runtime**：`/agent` 已切到后端正式 API。模型可调用 11 个白名单只读业务工具（主数据、行情、财报、CANSLIM、小市值、趋势、申万行业强弱、ETF、近期新闻、回测历史与结果）和受控澄清工具；参数有实质歧义时 run 进入 `waiting_user`，回答后沿用同一 run/checkpoint 恢复。会话、消息、运行、步骤、工具调用和原始证据均已落 PostgreSQL。`backend/app/agent/evaluation.py` 维护 50 条黄金问题，覆盖 11 个类别；确定性指标检查工具选择、澄清/完成、数值一致性和无依据数字代理率，`--judge` 再提供独立的逐句断言审计。会话列表支持永久删除，数据库级联清除该会话的消息、运行、步骤、工具调用和证据；运行中的会话会拒绝删除。当前不自动交易、不改策略、不写数据库。
- **聚宽式回测研究实验室**：`http://localhost:3000/backtest` 现在是带持久化的策略工作台，只保留自由 Python 策略代码模式。`strategy` 保存策略库元数据，`strategy_version` 以只增不改的不可变版本保存源码（PostgreSQL 触发器阻止普通 UPDATE/DELETE），`backtest_run` 绑定策略版本并保存参数、成功/失败状态、指标与完整结果快照。页面支持完整的策略 CRUD、保存 V2/V3、运行指定版本、查看全部历史与永久删除；回测运行时每个交易日回调都会更新数据库中的当前模拟日期、已处理/总交易日和百分比，网页据此显示实时进度条与“已测到某日”；刷新页面会重新接上仍在运行的任务，后端重启则会把失去执行线程的 `running` 记录改为 `failed` 并写明中断原因，避免永久停在执行中。自研日频引擎保留 T+1、整手、成交量、佣金印花税、滑点、日频限价、推算涨跌停、复权与未来时点边界，以及 250 日聚宽口径指标。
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

## Agent 能力抽测

从 `backend/` 执行以下命令验证黄金集或运行真实 DeepSeek 抽测。实时评测会自动删除临时会话，不污染 `/agent` 历史；完整报告写入 `docs/agent-evaluation-report.json`。

```powershell
.venv\Scripts\python.exe -X utf8 scripts\evaluate_agent.py --validate-only --output ..\docs\agent-golden-set.json
.venv\Scripts\python.exe -X utf8 scripts\evaluate_agent.py --live --ids p01,c02,r01,e01,b03,q01
.venv\Scripts\python.exe -X utf8 scripts\evaluate_agent.py --live --ids p01,c02,r01 --judge --output ..\docs\agent-evaluation-report.json
```

`unsupported_numeric_claim_rate` 是可重复的保守数值代理：日期、证券代码、表格序号会被剔除，证据中的数值支持单位换算和常见舍入；由证据现算的比率仍可能被误报，所以它是待复核上限。`claim_grounding` 是外部 LLM 的逐句语义审计，报告会单独标注 `model_dependent=true`，不能替代人工复核。
