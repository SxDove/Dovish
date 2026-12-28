# Dovish 量化分析平台 · 新机部署指南

## 环境要求

| 工具 | 版本 | 说明 |
|:----|:----|:------|
| **Python** | 3.13+ | 后端运行环境 |
| **Node.js** | 20.x | 前端运行环境 |
| **npm** | 10.x | 随 Node 自带 |
---

## 一、后端部署

### 2.1 创建虚拟环境

```bash
cd backend
python -m venv .venv
```

### 2.2 激活虚拟环境

**Windows (Git Bash / CMD)：**
```bash
.venv/Scripts/activate
```

**Windows (PowerShell)：**
```powershell
.venv\Scripts\Activate.ps1
```

### 2.3 安装 Python 依赖

```bash
# 先升级 pip
python -m pip install --upgrade pip

# 一键安装所有依赖
pip install -r requirements.txt
```

> **国内网络建议加镜像源**：
> ```bash
> pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
> ```
>
> 如果遇到代理导致安装失败，先设置 `set no_proxy=*` 再执行 pip。

### 2.4 配置环境变量

创建 `backend/.env` 文件：

```ini
TUSHARE_TOKEN=你的tushare token
CORS_ORIGINS=http://localhost:3000
# 可选：同花顺行业/产业链接口需要，从已登录网页请求中取得，只保存在本机
THS_COOKIE=ticket=...; v=...
# 如果通过 cpolar 等公网穿透，加公网域名：
# CORS_ORIGINS=http://localhost:3000,http://你的公网域名
```

> Tushare Token 需要到 https://tushare.pro 注册获取（注册即送积分，足够本项目的日频调用）。
>
> 东方财富 Cookie 属于本机私密配置，统一放在 `backend/data/private/eastmoney_cookies.txt`，该目录已从 Git 忽略，请勿提交或分享。同花顺凭据只通过本机环境变量 `THS_COOKIE` 提供；研究策略中的 QQ 邮箱与 SMTP 授权码使用占位符，需在运行环境中自行配置。

### 2.5 启动后端

```bash
cd backend
.venv/Scripts/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

访问 `http://127.0.0.1:8000/docs` 查看 API 文档。

---

## 三、前端部署

### 3.1 安装 Node 依赖

```bash
cd frontend
npm install
```

> 国内网络建议：`npm config set registry https://registry.npmmirror.com`

### 3.2 启动前端

```bash
npm run dev
```

访问 `http://localhost:3000` 即可使用。

系统监控台位于 `http://localhost:3000/monitor`，后端探针接口为 `http://127.0.0.1:8000/api/monitor/status`。根目录 `start.bat` 会等待前后端就绪后自动打开监控台与首页。

---

## 四、日常启动

新的 PostgreSQL 数据层使用根目录 `compose.yaml`。先启动 Docker Desktop，再执行 `docker compose up -d postgres`；本地连接说明见 `docs/development/README.md`。现有旧接口仍兼容文件缓存，迁移尚在分批进行。

```bash
# 后端（backend 目录下）
.venv/Scripts/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 前端（frontend 目录下）
npm run dev
```

---

## 五、常见问题

### 5.1 系统代理导致 Python 请求失败

Windows 系统代理（如 Clash 等）经常导致 Python 请求报 `ProxyError`。

临时解决：
```bash
# 启动后端前设置
set no_proxy=*
```

或关闭系统代理设置。

### 5.2 tushare 数据是降序的

tushare 返回的日线数据默认 **日期降序**（最新→最旧），项目代码中已经处理了反转。如果你自己写脚本查数据，注意 `[::-1]` 翻转。

### 5.3 前端 API 地址配置

前端自动根据访问域名判断后端地址：

- `localhost` 访问 → 调 `http://127.0.0.1:8000`
- 公网域名访问 → 调对应的公网后端地址

如需修改，编辑 `frontend/src/lib/get-api-url.ts`。

### 5.4 端口被占用

```bash
# 查看谁占了端口
netstat -ano | findstr :8000
netstat -ano | findstr :3000

# 杀进程
taskkill /f /pid <进程ID>
```

---

## 六、目录结构

```
Dovish/
├── backend/                 # FastAPI 服务、数据接入与计算逻辑
│   ├── app/api/             # API 路由
│   ├── app/services/        # 核心业务逻辑
│   ├── data/cache/          # 运行时缓存（自动生成，不提交）
│   ├── data/private/        # 本机私密配置（不提交）
│   └── .env                 # 环境变量
├── frontend/                # Next.js 前端、页面路由与 /monitor 监控台
├── docs/development/        # 开发规范、数据契约、配置项、Tushare 权限矩阵
├── docs/                    # 部署指南、架构文档、项目目录.html
├── research/                # 策略研究、回测、报告和导出代码
├── tools/                   # 当前使用的量化辅助脚本
├── personal/                # 个人备考、营养/中医与简历资料
├── archive/                 # 旧备份、历史计划和冗余草稿
├── compose.yaml             # 本地 PostgreSQL 开发容器
└── start.bat                # 一键启动前后端
```

完整、可搜索的目录导航见 `docs/项目目录.html`。
