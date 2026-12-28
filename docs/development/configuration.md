# 配置与环境变量

## 配置原则

后端统一通过 app.config.get_settings() 读取配置，入口在 backend/app/config.py。旧模块仍有个别直接读取环境变量的过渡代码，新增代码不得仿照。

backend/.env 只用于本机，必须被 Git 忽略；样例见 backend/.env.example。部署到云机时由平台环境变量或 Secret 注入。

## 后端变量

| 变量 | 必需 | 默认值 | 说明 |
|---|---:|---|---|
| APP_ENV | 否 | development | 运行环境标识 |
| DATABASE_URL | 开发默认可连本机 | postgresql+psycopg2://dovish:dovish_dev_password@127.0.0.1:5432/dovish | PostgreSQL SQLAlchemy URL |
| TUSHARE_TOKEN | 是 | 空 | Tushare Pro Token，不得输出到日志 |
| TUSHARE_RATE_LIMIT_PER_MINUTE | 否 | 480 | 必须按账号真实额度设置 |
| DOVISH_RAW_DATA_DIR | 否 | backend/data/raw | 原始不可变快照的本地目录 |
| CORS_ORIGINS | 否 | http://localhost:3000 | 逗号分隔的允许来源 |
| THS_COOKIE | 过渡期需要 | 空 | 仅产业链/同花顺日内效应使用 |
| EM_API_KEY | 过渡期需要 | 空 | 仅 /leaders 使用的妙想选股需要 |

任何 Tushare Token、EM_API_KEY、THS_COOKIE、数据库密码都不能出现在 Git、截图、日志或聊天记录中。

## 前端变量

frontend/.env.local 用于本机，样例为 frontend/.env.example。

| 变量 | 说明 |
|---|---|
| NEXT_PUBLIC_API_BASE | 非本地访问时的 FastAPI 公网 HTTPS 地址；源码已不再写死 cpolar 地址 |
| DEEPSEEK_API_KEY | Next.js 服务端聊天路由使用，不能加 NEXT_PUBLIC 前缀 |
| DEEPSEEK_BASE_URL | 模型服务地址 |
| DEEPSEEK_MODEL | 模型名 |

本地浏览器访问 localhost/127.0.0.1/内网地址时，getApiUrl() 固定访问 http://127.0.0.1:8000。部署环境必须设置 NEXT_PUBLIC_API_BASE。

## Docker Compose 变量

compose.yaml 当前只提供本地 PostgreSQL，可在根目录 .env 或 shell 中覆盖：

POSTGRES_DB、POSTGRES_USER、POSTGRES_PASSWORD、POSTGRES_PORT。

默认端口只绑定 127.0.0.1。不要将 5432 改成 0.0.0.0 暴露到公网。
