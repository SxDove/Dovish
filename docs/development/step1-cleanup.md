# 第一阶段清理记录

## 已删除

- backend/app/api/akshare_proxy.py：AkShare 与通用 Tushare 任意函数代理全部删除。
- services/canslim.py：AkShare 降级和腾讯行情兜底删除，Tushare 失败时明确返回失败。
- api/news.py：AkShare 新闻降级删除，只保留 Tushare，major_news 不可用时返回空结果和 warning。
- backend/scripts/analyze_leaders.py、_probe_mootdx_idx.py、backend/data/leader_analysis.json：无运行时引用，删除。
- backend/app/api/chat.py：空占位文件，删除。
- 妙想 14 个技能中的 13 个未使用技能及全部旧生成 CSV（backend/app/data/mx_screener）。
- backend/uv.lock：旧锁文件仍包含 AkShare/PyTorch 等，已经不适用于新依赖；网络恢复后通过 uv lock 重建。
- 运行依赖移除：akshare、torch、torch-geometric、mootdx、stockstats、hmmlearn、redis、openai、openpyxl 等未直接使用的包。完整直接依赖见 backend/requirements.txt。

## 保留的过渡依赖

| 能力 | 当前实现 | 保留原因 | 退出条件 |
|---|---|---|---|
| 智能选股 | /api/mx/screener → 妙想 mx-stocks-screener | /leaders 页面正在调用 | 用 Tushare 筛选能力替换并验收前端 |
| 资金流 | api/money_flow.py → 东财 + 同花顺 K 线 | /money-flow 页面正在使用 | moneyflow 数据入库并完成指标一致性验证 |
| 全球快讯 | api/global_news.py → 东财 7×24 | /news 页面正在使用 | 新闻 Provider 决策完成并接入 |
| 产业链热度 | api/industry_chain.py → 同花顺板块 | /industry-chain 页面正在使用 | 建立 Tushare 行业/ETF 可替代图或决定下线 |
| 日内效应 | market_calendar 的 THS 5 分钟 K 线 | /market 页面正在使用 | 用 stk_mins 验证可替代性 |

保留不等于推荐：这些模块已标记 legacy/transitional，禁止新功能依赖；后续迁移需独立验收。

## 安全说明

旧 mx_skills 中曾存在默认东方财富 API Key，虽然已从当前工作区删除，但它仍存在于历史 Git 提交中。应立即在东方财富侧撤销/轮换该 Key，不要继续把旧 Key 当作有效秘密。仓库为公开仓库，单纯删除文件不能清除 Git 历史中的秘密。

## 当前未做

- 尚未创建业务表与 Alembic migration；下一步先实现 P0 主数据/日线 schema。
- 尚未把现有页面 API 迁移到 Repository；它们继续使用旧 JSON 缓存。
- 本地 Docker Desktop 已修复并处于 running 状态；`dovish-postgres` 使用 PostgreSQL 17.12，容器状态 healthy，`scripts/check_postgres.py` 连接验证通过。
- 当前网络访问 Docker Hub 不稳定，所以 compose.yaml 使用 AWS ECR Public 托管的官方 Docker Library 镜像 `public.ecr.aws/docker/library/postgres:17-alpine`。
- 云机 2C2G 暂不作为开发数据库环境；应先在本机完成 schema、迁移和测试，再制作精简镜像上云。
