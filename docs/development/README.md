# Dovish 开发指南

本目录是后续数据平台、Agent、回测和研究实验的开发入口。文档与代码一起版本管理；接口、表结构或数据口径发生变化时，必须同步修改文档。

## 当前阶段

第一阶段：基础治理。

- 结构化数据的目标存储是 PostgreSQL。
- Tushare 是核心行情、财务、ETF、指数和资金流数据源。
- AkShare 已从运行代码、依赖和监控路由中移除。
- 东方财富妙想仅保留 /api/mx/screener，因为它仍被 /leaders 页面调用；其余妙想能力已删除。
- 东方财富/同花顺中仍被现有页面使用的资金流、全球快讯、产业链、日内效应暂时作为过渡依赖保留，不新增引用。
- 现有 JSON 文件缓存处于冻结状态：只允许旧代码读取，新功能禁止继续增加散落 JSON 缓存。

## 本地环境

要求 Python 3.13、Node.js 20+、Docker Desktop。数据库采用 Docker Compose，本地不直接安装 PostgreSQL，避免 Windows 服务、版本和开发机配置互相污染。

```powershell
# 先启动 Docker Desktop，然后在本仓库根目录执行
docker compose up -d postgres
docker compose ps
backend\.venv\Scripts\python.exe backend\scripts\check_postgres.py
```

连接参数默认值：

```text
Host: 127.0.0.1
Port: 5432
Database: dovish
User: dovish
Password: dovish_dev_password
SQLAlchemy URL: postgresql+psycopg2://dovish:dovish_dev_password@127.0.0.1:5432/dovish
```

默认密码只用于本机。首次使用时在 backend/.env 中设置 DATABASE_URL；云端必须改用强密码和平台 Secret。停止数据库使用 docker compose stop postgres，删除数据卷属于破坏性操作，日常不要执行 docker compose down -v。

## 后端启动

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

依赖以 backend/requirements.txt 为运行依赖基线，开发工具在 backend/requirements-dev.txt。backend/pyproject.toml 是 uv 元数据，不再包含 AkShare、PyTorch、Torch Geometric、Redis 或 OpenAI Python SDK。

## 开发流程

每个功能按以下顺序提交：

1. 写清问题、数据来源、权限和使用场景。
2. 定义输入输出契约与 as_of 时间口径。
3. 设计表结构或原始文件格式，再写迁移。
4. 先写数据适配器和 Repository，再接计算服务。
5. 最后暴露 API、Agent 工具或页面。
6. 补充单元测试、数据质量检查、监控和文档。

禁止事项：

- 禁止在 API 路由、指标函数或 Agent 工具里直接调用 Tushare。
- 禁止用 LLM 计算收益率、估值、均线或财务比率。
- 禁止覆盖历史财报版本或把最新数据回填到历史时点。
- 禁止把 Token、Cookie、API Key 写入源码、测试夹具、日志或 Docker 镜像。
- 禁止新增未登记的数据源或第二条静默降级链。
- 禁止让 Agent 自由拼 SQL；只能调用类型明确的工具。

## 文档规范

- 运行手册：docs/development/README.md 与 configuration.md。
- 数据口径：docs/development/data-contracts.md。
- 外部权限：docs/development/tushare-permission-matrix.md。
- 本轮清理记录：docs/development/step1-cleanup.md。
- 重大技术决策使用 ADR：背景 → 决策 → 备选方案 → 后果 → 回退方式。

每份接口文档至少包含：负责人/状态、输入、输出、字段单位、时间边界、错误语义、权限要求、测试样例和变更记录。FastAPI 自动文档 /docs 只补充接口形式，不替代这些业务口径。

## Definition of Done

一个后端功能完成必须同时满足：

- 数据来源和权限已经实测；
- schema/migration 已提交，重复执行幂等；
- 有成功、空数据、权限不足和超时测试；
- 返回值带 source、available_at/ingested_at 或数据版本；
- 不污染未来信息；
- 有日志与监控指标；
- 文档与代码一致。
