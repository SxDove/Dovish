# Dovish 量化研究平台

Dovish 是一个由 Next.js 前端和 FastAPI 后端组成的 A 股量化分析与策略研究项目。应用代码、研究报告、运行数据和个人资料按用途分区保存。

## 从这里开始

- 日常启动：运行根目录的 `start.bat`，前端地址为 `http://localhost:3000`，后端文档为 `http://127.0.0.1:8000/docs`。
- 系统监控台：`http://localhost:3000/monitor`。`start.bat` 会在前后端就绪后自动打开监控台和首页。
- 新机器部署与后端分层：阅读 [docs/开发文档.md](docs/开发文档.md)。
- 浏览全部目录：打开 `docs/项目目录.html`。该页面由 `tools/build_project_catalog.py` 根据当前文件生成。
- 查看整理记录：阅读 `docs/整理记录-20261224.md`。
- 参与后端/数据开发：先阅读 [docs/开发文档.md](docs/开发文档.md)，其中统一包含本地 PostgreSQL、数据契约、配置项、Tushare 权限矩阵与清理记录。

## 目录职责

| 目录 | 职责 |
| --- | --- |
| `frontend/` | Next.js 16、React 19、TypeScript、ECharts 页面、系统监控台与应用内 API 路由 |
| `backend/` | 分层 FastAPI 服务：`core` 基础设施、`data_sources` 数据源、`models/db` 表结构、`repositories` SQL 读写、`services` 编排、`api` 薄路由；旧混写实现隔离在 `legacy` |
| `research/` | PTrade/聚宽策略、专题研究、回测脚本、导出报告与 API 摘录 |
| `docs/` | 部署文档、架构图、速查资料、清理记录与可视化目录 |
| `tools/` | 当前使用的因子校验与行业数据辅助脚本 |
| `personal/` | 408/考研资料、营养与中医表生成器、简历资料；不参与应用运行 |
| `archive/` | 旧源码备份、历史设计草稿和冗余内容；仅用于追溯 |

## 数据与配置边界

- **Tushare 是核心数据源**。AkShare 运行代码、降级分支、依赖和路由已经移除。
- **结构化数据主链路已切到云端 PostgreSQL**：`backend/scripts/sync_data.py` 负责元数据、全 A 股日线/复权/每日指标和三年财务数据的幂等增量同步；旧页面缓存仍处于迁移过渡期。
- `/leaders` 使用的妙想选股 `/api/mx/screener` 仍作为过渡能力保留；资金流、全球快讯、产业链、日内效应等仍被页面使用的东财/同花顺代码也暂时保留，统一登记在 [docs/开发文档.md](docs/开发文档.md)。
- 新数据层采用 PostgreSQL；旧 `backend/data/cache/` 与 `data/cache/` JSON 缓存只做兼容，不再新增依赖。
- 本地 PostgreSQL 使用根目录 `compose.yaml`，默认仅绑定 `127.0.0.1:5432`；配置变量见 [docs/开发文档.md](docs/开发文档.md)。
- 当前本地项目的 `backend/.env` 已改为连接云端 PostgreSQL：`start.bat` 会先通过 `dovish-cloud-db` SSH 配置建立本机 `127.0.0.1:15432` → 云端 `127.0.0.1:5432` 隧道。云端部署说明见 [docs/开发文档.md](docs/开发文档.md)。
- 东方财富 Cookie 位于 `backend/data/private/eastmoney_cookies.txt`，已被忽略，不应提交或外传。
- `backend/app/legacy/http/industry_chain.py` 与 `tools/ths_industries.py` 不再保存硬编码 Cookie，使用同花顺相关功能前需设置环境变量 `THS_COOKIE`。
- 妙想选股过渡脚本不再内置默认 Key，只从 `EM_API_KEY` 环境变量读取；缺失时明确返回不可用。
- `frontend/node_modules/`、`frontend/.next/`、`backend/.venv/` 及本地工具目录属于环境产物，不纳入目录导航的默认视图。

## 重新生成目录页

```powershell
python tools/build_project_catalog.py
```

脚本只扫描当前工作区并重写 `docs/项目目录.html`。

## 系统监控台

监控台位于 `/monitor`，后端状态接口为 `/api/monitor/status`：

- 核心探针每 10 秒检查后端健康、过渡选股目录和本地任务状态。
- 业务探针每 60 秒检查快讯、产业链、资金流和新闻等只读接口，并缓存一分钟。
- 全市场扫描、研报生成、强制刷新和 POST 接口采用被动观测，真实页面调用后自动记录状态、HTTP 码与耗时。
- 前端页面由浏览器同源探活，每 30 秒更新一次。
- 同花顺相关接口依赖本机环境变量 `THS_COOKIE`，缺失时监控台会把对应接口标为异常并显示原因。
