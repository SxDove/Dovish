"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getApiUrl } from "@/lib/get-api-url";

const API = getApiUrl();
const CORE_INTERVAL = 10_000;
const BUSINESS_INTERVAL = 60_000;
const FRONTEND_INTERVAL = 30_000;

type ProbeStatus = "healthy" | "warning" | "error" | "timeout" | "unreachable" | "unknown";
type StatusFilter = "all" | "healthy" | "issues" | "unknown";

interface ApiRouteStatus {
  key: string;
  method: string;
  path: string;
  label: string;
  description: string;
  group: string;
  status: ProbeStatus;
  http_status: number | null;
  latency_ms: number | null;
  checked_at: string | null;
  message: string | null;
  source: "probe" | "traffic" | "none";
  probe_id: string | null;
  probe_tier: "core" | "business" | null;
  sample_path: string | null;
  requests_total: number;
  requests_ok: number;
  requests_failed: number;
}

interface MonitorResponse {
  generated_at: string;
  service: { name: string; version: string; status: string; uptime_seconds: number };
  scope: string;
  probes: ApiRouteStatus[];
  routes: ApiRouteStatus[];
  total_routes: number;
}

interface FrontendItem {
  id: string;
  label: string;
  path: string;
  displayPath?: string;
  method: "HEAD" | "GET" | "POST";
  kind: "页面" | "接口";
  description: string;
  passive?: boolean;
  timeoutMs?: number;
}

interface FrontendStatus extends FrontendItem {
  status: "healthy" | "error" | "unknown";
  http_status: number | null;
  latency_ms: number | null;
  checked_at: string | null;
  message: string;
}

const FRONTEND_ITEMS: FrontendItem[] = [
  { id: "home", label: "首页", path: "/", method: "HEAD", kind: "页面", description: "Dovish 总览入口" },
  { id: "market", label: "大盘", path: "/market", method: "HEAD", kind: "页面", description: "大盘与市场温度" },
  { id: "trend", label: "趋势", path: "/trend-analysis", method: "HEAD", kind: "页面", description: "趋势分析工作台" },
  { id: "sectors", label: "板块", path: "/sectors", method: "HEAD", kind: "页面", description: "板块 ETF 总览" },
  { id: "industry", label: "产业链", path: "/industry-chain", method: "HEAD", kind: "页面", description: "产业链行业关系图" },
  { id: "leaders", label: "龙头", path: "/leaders", method: "HEAD", kind: "页面", description: "龙头与热点追踪" },
  { id: "smallcap", label: "小市值", path: "/smallcap", method: "HEAD", kind: "页面", description: "小市值筛选" },
  { id: "technical", label: "技术", path: "/technical", method: "HEAD", kind: "页面", description: "CANSLIM 技术评分" },
  { id: "flow", label: "资金流", path: "/money-flow", method: "HEAD", kind: "页面", description: "资金流向分析" },
  { id: "news", label: "新闻", path: "/news", method: "HEAD", kind: "页面", description: "市场与个股资讯" },
  { id: "chat", label: "聊天", path: "/chat", method: "HEAD", kind: "页面", description: "AI 量化助手" },
  { id: "monitor", label: "监控台", path: "/monitor", method: "HEAD", kind: "页面", description: "系统与接口监控" },
  { id: "news-api", label: "新闻搜索代理", path: "/api/news/search?stock_code=600519&limit=1", displayPath: "/api/news/search", method: "GET", kind: "接口", description: "Next.js 转发到后端新闻接口", timeoutMs: 25_000 },
  { id: "chat-api", label: "聊天代理", path: "/api/chat", method: "POST", kind: "接口", description: "POST 接口，有真实聊天请求时才验证", passive: true },
];

const STATUS_META: Record<ProbeStatus | "unknown", { label: string; badge: string; dot: string; row: string }> = {
  healthy: { label: "正常", badge: "bg-emerald-50 text-emerald-700 border-emerald-200", dot: "bg-emerald-500", row: "border-l-emerald-400" },
  warning: { label: "警告", badge: "bg-amber-50 text-amber-700 border-amber-200", dot: "bg-amber-500", row: "border-l-amber-400" },
  error: { label: "异常", badge: "bg-rose-50 text-rose-700 border-rose-200", dot: "bg-rose-500", row: "border-l-rose-400" },
  timeout: { label: "超时", badge: "bg-rose-50 text-rose-700 border-rose-200", dot: "bg-rose-500", row: "border-l-rose-400" },
  unreachable: { label: "不可达", badge: "bg-rose-50 text-rose-700 border-rose-200", dot: "bg-rose-500", row: "border-l-rose-400" },
  unknown: { label: "待检测", badge: "bg-stone-50 text-stone-500 border-stone-200", dot: "bg-stone-300", row: "border-l-stone-200" },
};

function fmtLatency(value: number | null): string {
  if (value == null) return "—";
  return value >= 1000 ? (value / 1000).toFixed(2) + " s" : Math.round(value) + " ms";
}

function fmtTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleTimeString("zh-CN", { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function fmtUptime(seconds: number | undefined): string {
  if (seconds == null) return "—";
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return h + " 小时 " + m + " 分";
  if (m > 0) return m + " 分 " + s + " 秒";
  return s + " 秒";
}

function isIssue(status: ProbeStatus): boolean {
  return status === "error" || status === "timeout" || status === "unreachable";
}

function sourceLabel(route: ApiRouteStatus): string {
  if (route.source === "probe" && route.probe_tier === "core") return "自动探针";
  if (route.source === "probe" && route.probe_tier === "business") return "业务探针";
  if (route.source === "traffic") return "真实请求";
  return "—";
}

function StatusBadge({ status, pulsing = false }: { status: ProbeStatus; pulsing?: boolean }) {
  const meta = STATUS_META[status];
  return (
    <span className={"inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-1 text-[10px] font-bold " + meta.badge}>
      <span className={"inline-block h-2 w-2 rounded-full " + meta.dot + (pulsing ? " animate-pulse" : "")} />
      {meta.label}
    </span>
  );
}

function StatCard({ label, value, sub, tone = "slate" }: { label: string; value: string; sub: string; tone?: "green" | "red" | "amber" | "blue" | "slate" }) {
  const tones = {
    green: "bg-emerald-50 text-emerald-700",
    red: "bg-rose-50 text-rose-700",
    amber: "bg-amber-50 text-amber-700",
    blue: "bg-sky-50 text-sky-700",
    slate: "bg-stone-100 text-stone-600",
  };
  return (
    <div className="rounded-2xl border border-border bg-white p-4 shadow-[0_1px_2px_rgba(28,25,23,0.04)]">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[11px] font-medium uppercase tracking-[0.12em] text-accent-light">{label}</div>
          <div className="mt-1.5 text-2xl font-bold tracking-tight text-foreground">{value}</div>
        </div>
        <span className={"mt-0.5 flex h-8 w-8 items-center justify-center rounded-xl text-sm font-bold " + tones[tone]}>•</span>
      </div>
      <div className="mt-2 text-xs text-accent-light">{sub}</div>
    </div>
  );
}

export default function MonitorPage() {
  const [data, setData] = useState<MonitorResponse | null>(null);
  const [backendUp, setBackendUp] = useState<boolean | null>(null);
  const [backendLatency, setBackendLatency] = useState<number | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [frontendStatuses, setFrontendStatuses] = useState<FrontendStatus[]>([]);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [coreLoading, setCoreLoading] = useState(false);
  const [businessLoading, setBusinessLoading] = useState(false);
  const [frontendLoading, setFrontendLoading] = useState(false);
  const [manualLoading, setManualLoading] = useState(false);
  const [lastRefresh, setLastRefresh] = useState<Date | null>(null);
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [search, setSearch] = useState("");

  const aliveRef = useRef(true);
  const coreBusy = useRef(false);
  const businessBusy = useRef(false);
  const frontendBusy = useRef(false);

  useEffect(() => {
    aliveRef.current = true;
    return () => { aliveRef.current = false; };
  }, []);

  const checkCore = useCallback(async (force = false) => {
    if (coreBusy.current) return;
    coreBusy.current = true;
    setCoreLoading(true);
    const started = performance.now();
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12_000);
    try {
      const res = await fetch(API + "/api/monitor/status?scope=core" + (force ? "&force=true" : ""), { cache: "no-store", signal: controller.signal });
      if (!res.ok) throw new Error("监控接口返回 HTTP " + res.status);
      const payload = await res.json() as MonitorResponse;
      if (!aliveRef.current) return;
      setData(payload);
      setBackendUp(true);
      setBackendError(null);
      setBackendLatency(Math.round(performance.now() - started));
      setLastRefresh(new Date());
    } catch (error) {
      if (!aliveRef.current) return;
      const message = error instanceof Error && error.name === "AbortError" ? "后端检查超时" : error instanceof Error ? error.message : String(error);
      setBackendUp(false);
      setBackendError(message);
      setBackendLatency(null);
    } finally {
      clearTimeout(timer);
      coreBusy.current = false;
      if (aliveRef.current) setCoreLoading(false);
    }
  }, []);

  const checkBusiness = useCallback(async (force = false) => {
    if (businessBusy.current) return;
    businessBusy.current = true;
    setBusinessLoading(true);
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 28_000);
    try {
      const res = await fetch(API + "/api/monitor/status?scope=business" + (force ? "&force=true" : ""), { cache: "no-store", signal: controller.signal });
      if (!res.ok) throw new Error("业务探针返回 HTTP " + res.status);
      const payload = await res.json() as MonitorResponse;
      if (!aliveRef.current) return;
      setData(payload);
      setBackendUp(true);
      setBackendError(null);
      setLastRefresh(new Date());
    } catch (error) {
      if (!aliveRef.current) return;
      setBackendUp(false);
      setBackendError(error instanceof Error && error.name === "AbortError" ? "业务探针请求超时" : error instanceof Error ? error.message : String(error));
    } finally {
      clearTimeout(timer);
      businessBusy.current = false;
      if (aliveRef.current) setBusinessLoading(false);
    }
  }, []);

  const checkFrontend = useCallback(async () => {
    if (frontendBusy.current) return;
    frontendBusy.current = true;
    setFrontendLoading(true);
    const active = FRONTEND_ITEMS.filter((item) => !item.passive);
    const results: FrontendStatus[] = [];

    for (let i = 0; i < active.length; i += 4) {
      const batch = active.slice(i, i + 4);
      const settled = await Promise.all(batch.map(async (item): Promise<FrontendStatus> => {
        const started = performance.now();
        const checkedAt = new Date().toISOString();
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), item.timeoutMs ?? 12_000);
        try {
          let res = await fetch(item.path, { method: item.method, cache: "no-store", signal: controller.signal });
          if (res.status === 405 && item.method === "HEAD") {
            res = await fetch(item.path, { method: "GET", cache: "no-store", signal: controller.signal });
          }
          const ok = res.ok;
          return {
            ...item,
            status: ok ? "healthy" : "error",
            http_status: res.status,
            latency_ms: Math.round(performance.now() - started),
            checked_at: checkedAt,
            message: ok ? "响应正常" : ("HTTP " + res.status + " " + res.statusText).trim(),
          };
        } catch (error) {
          const aborted = error instanceof Error && error.name === "AbortError";
          return {
            ...item,
            status: "error",
            http_status: null,
            latency_ms: Math.round(performance.now() - started),
            checked_at: checkedAt,
            message: aborted ? "检测超时" : error instanceof Error ? error.message : String(error),
          };
        } finally {
          clearTimeout(timer);
        }
      }));
      results.push(...settled);
    }

    const passive: FrontendStatus[] = FRONTEND_ITEMS.filter((item) => item.passive).map((item) => ({
      ...item,
      status: "unknown",
      http_status: null,
      latency_ms: null,
      checked_at: null,
      message: "尚无真实请求，暂不主动触发",
    }));
    if (!aliveRef.current) return;
    const order = new Map(FRONTEND_ITEMS.map((item, index) => [item.id, index]));
    setFrontendStatuses([...results, ...passive].sort((a, b) => (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0)));
    frontendBusy.current = false;
    setFrontendLoading(false);
  }, []);

  useEffect(() => {
    void checkCore();
    void checkFrontend();
    const businessTimer = setTimeout(() => { void checkBusiness(false); }, 300);
    return () => clearTimeout(businessTimer);
  }, [checkCore, checkBusiness, checkFrontend]);

  useEffect(() => {
    if (!autoRefresh) return;
    const coreTimer = setInterval(() => {
      if (!document.hidden) void checkCore();
    }, CORE_INTERVAL);
    const businessTimer = setInterval(() => {
      if (!document.hidden) void checkBusiness(false);
    }, BUSINESS_INTERVAL);
    const frontendTimer = setInterval(() => {
      if (!document.hidden) void checkFrontend();
    }, FRONTEND_INTERVAL);
    return () => {
      clearInterval(coreTimer);
      clearInterval(businessTimer);
      clearInterval(frontendTimer);
    };
  }, [autoRefresh, checkCore, checkBusiness, checkFrontend]);

  const refreshAll = useCallback(async () => {
    if (manualLoading) return;
    setManualLoading(true);
    await checkCore(true);
    await Promise.all([checkBusiness(true), checkFrontend()]);
    if (aliveRef.current) setManualLoading(false);
  }, [manualLoading, checkCore, checkBusiness, checkFrontend]);

  const routes = data?.routes ?? [];
  const stats = useMemo(() => {
    const healthy = routes.filter((r) => r.status === "healthy").length;
    const warnings = routes.filter((r) => r.status === "warning").length;
    const issues = routes.filter((r) => isIssue(r.status)).length;
    const unknown = routes.filter((r) => r.status === "unknown").length;
    const core = routes.filter((r) => r.probe_tier === "core");
    const coreHealthy = core.filter((r) => r.status === "healthy").length;
    const business = routes.filter((r) => r.probe_tier === "business");
    const businessHealthy = business.filter((r) => r.status === "healthy").length;
    const frontPages = frontendStatuses.filter((r) => r.kind === "页面");
    const frontHealthy = frontPages.filter((r) => r.status === "healthy").length;
    const frontChecked = frontPages.filter((r) => r.status !== "unknown").length;
    return { healthy, warnings, issues, unknown, core, coreHealthy, business, businessHealthy, frontPages, frontHealthy, frontChecked };
  }, [routes, frontendStatuses]);

  const visibleRoutes = useMemo(() => {
    const q = search.trim().toLowerCase();
    return routes.filter((route) => {
      if (filter === "healthy" && route.status !== "healthy" && route.status !== "warning") return false;
      if (filter === "issues" && !isIssue(route.status)) return false;
      if (filter === "unknown" && route.status !== "unknown") return false;
      if (!q) return true;
      return [route.method, route.path, route.label, route.group, route.description].join(" ").toLowerCase().includes(q);
    });
  }, [routes, filter, search]);

  const overall = backendUp === false
    ? { label: "后端不可达", sub: backendError ?? "无法连接监控接口", color: "bg-rose-500", text: "text-rose-100", border: "border-rose-300/25" }
    : stats.issues > 0
      ? { label: "发现 " + stats.issues + " 个异常", sub: "核心服务在线，但存在需要处理的失败接口", color: "bg-amber-400", text: "text-amber-100", border: "border-amber-300/25" }
      : stats.warnings > 0
        ? { label: "服务在线，有警告", sub: stats.warnings + " 个接口返回警告信息", color: "bg-amber-400", text: "text-amber-100", border: "border-amber-300/25" }
        : backendUp === null
          ? { label: "正在连接服务", sub: "首次检测正在进行", color: "bg-sky-400", text: "text-sky-100", border: "border-sky-300/25" }
          : { label: "系统运行正常", sub: stats.unknown > 0 ? "已检测接口全部通过，其余接口按真实请求补充状态" : "所有已登记接口均通过检测", color: "bg-emerald-400", text: "text-emerald-100", border: "border-emerald-300/25" };

  const checkedRoutes = routes.length - stats.unknown;
  const filterItems: { key: StatusFilter; label: string; count: number }[] = [
    { key: "all", label: "全部", count: routes.length },
    { key: "healthy", label: "正常", count: stats.healthy + stats.warnings },
    { key: "issues", label: "异常", count: stats.issues },
    { key: "unknown", label: "待检测", count: stats.unknown },
  ];

  return (
    <div className="mx-auto max-w-[1440px] space-y-5 pb-8 fade-in">
      <section className="relative overflow-hidden rounded-3xl border border-white/10 bg-gradient-to-br from-[#10251e] via-[#173b2f] to-[#102c36] p-6 text-white shadow-[0_24px_70px_rgba(16,37,30,0.22)] sm:p-7">
        <div className="pointer-events-none absolute -right-20 -top-28 h-72 w-72 rounded-full bg-emerald-400/15 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-36 left-1/3 h-72 w-72 rounded-full bg-sky-400/10 blur-3xl" />
        <div className="relative flex flex-col justify-between gap-6 lg:flex-row lg:items-end">
          <div>
            <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.22em] text-emerald-200/80">
              <span className="inline-block h-1.5 w-6 rounded-full bg-emerald-300/80" />
              Dovish Observability
            </div>
            <h1 className="mt-3 font-serif text-3xl font-semibold tracking-tight sm:text-4xl">系统监控台</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-emerald-50/70">
              实时检查前端页面、FastAPI 接口与关键数据链路。异常接口优先展示，重接口与写接口通过真实请求补充状态。
            </p>
            <div className={"mt-5 inline-flex items-center gap-3 rounded-2xl border bg-black/15 px-4 py-2.5 backdrop-blur-sm " + overall.border}>
              <span className="relative flex h-3 w-3">
                <span className={"absolute inline-flex h-full w-full rounded-full opacity-40 " + overall.color + ((coreLoading || manualLoading) ? " animate-ping" : "")} />
                <span className={"relative inline-flex h-3 w-3 rounded-full " + overall.color} />
              </span>
              <div>
                <div className="text-sm font-semibold">{overall.label}</div>
                <div className={"text-[11px] " + overall.text}>{overall.sub}</div>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => setAutoRefresh((v) => !v)}
              className={"rounded-xl border px-3.5 py-2 text-xs font-medium transition-colors " + (autoRefresh ? "border-emerald-300/30 bg-emerald-400/15 text-emerald-50 hover:bg-emerald-400/20" : "border-white/15 bg-white/5 text-white/60 hover:bg-white/10")}
              title="自动刷新核心探针、业务探针与前端页面"
            >
              <span className={"mr-2 inline-block h-1.5 w-1.5 rounded-full " + (autoRefresh ? "bg-emerald-300" : "bg-white/40")} />
              自动刷新 {autoRefresh ? "开" : "关"}
            </button>
            <button
              onClick={() => { void refreshAll(); }}
              disabled={manualLoading}
              className="rounded-xl bg-white px-4 py-2 text-xs font-bold text-[#173b2f] shadow-lg shadow-black/10 transition hover:bg-emerald-50 disabled:cursor-wait disabled:opacity-70"
            >
              {manualLoading ? "全面检测中…" : "立即全面检测"}
            </button>
          </div>
        </div>

        <div className="relative mt-6 flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-white/10 pt-4 text-[11px] text-emerald-50/55">
          <span>后端版本 {data?.service.version ?? "—"}</span>
          <span>运行 {fmtUptime(data?.service.uptime_seconds)}</span>
          <span>监控响应 {fmtLatency(backendLatency)}</span>
          <span>最近刷新 {lastRefresh ? lastRefresh.toLocaleTimeString("zh-CN", { hour12: false }) : "等待首次检测"}</span>
        </div>
      </section>

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="后端服务" value={backendUp === true ? "在线" : backendUp === false ? "离线" : "连接中"} sub={backendUp === true ? "监控接口 " + fmtLatency(backendLatency) : backendError ?? "正在请求 /api/monitor/status"} tone={backendUp === true ? "green" : backendUp === false ? "red" : "slate"} />
        <StatCard label="核心探针" value={stats.coreHealthy + " / " + (stats.core.length || 9)} sub="本地轻量接口，每 10 秒自动检查" tone={stats.core.length > 0 && stats.coreHealthy === stats.core.length ? "green" : stats.core.length > 0 ? "red" : "slate"} />
        <StatCard label="后端接口" value={checkedRoutes + " / " + (routes.length || "—")} sub={stats.healthy + " 正常 · " + stats.issues + " 异常 · " + stats.unknown + " 待实测"} tone={backendUp === false || stats.issues > 0 ? "red" : stats.warnings > 0 ? "amber" : checkedRoutes > 0 ? "green" : "blue"} />
        <StatCard label="前端页面" value={stats.frontHealthy + " / " + (stats.frontChecked || 12)} sub={frontendLoading ? "正在由浏览器逐个检查…" : "页面探活每 30 秒自动更新"} tone={stats.frontChecked > 0 && stats.frontHealthy === stats.frontChecked ? "green" : stats.frontChecked > 0 ? "red" : "slate"} />
      </section>

      <section className="overflow-hidden rounded-3xl border border-border bg-white shadow-sm">
        <div className="border-b border-border px-5 py-4 sm:px-6">
          <div className="flex flex-col justify-between gap-3 lg:flex-row lg:items-center">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-bold">后端 API 通断</h2>
                <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-semibold text-stone-500">{routes.length} 个路由</span>
                {businessLoading && <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-medium text-sky-600">业务探针检测中…</span>}
              </div>
              <p className="mt-1 text-xs text-accent-light">探针会主动验证只读接口；POST 与重计算接口在真实访问后自动记录成功或失败。</p>
            </div>
            <div className="relative w-full lg:w-64">
              <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="搜索路径、名称或分组…" className="w-full rounded-xl border border-border bg-stone-50 py-2 pl-9 pr-3 text-xs outline-none transition focus:border-emerald-400 focus:bg-white focus:ring-2 focus:ring-emerald-100" />
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-sm text-accent-light">⌕</span>
            </div>
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-1.5">
            {filterItems.map((item) => (
              <button key={item.key} onClick={() => setFilter(item.key)} className={"rounded-lg px-3 py-1.5 text-xs font-medium transition " + (filter === item.key ? "bg-[#173b2f] text-white shadow-sm" : "bg-stone-100 text-stone-600 hover:bg-stone-200")}>
                {item.label} <span className={"ml-1 tabular-nums " + (filter === item.key ? "text-white/65" : "text-stone-400")}>{item.count}</span>
              </button>
            ))}
            <span className="ml-auto hidden text-[11px] text-accent-light sm:inline">异常优先排序 · “立即全面检测”会强制重测全部探针</span>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[960px] border-collapse text-left">
            <thead className="bg-stone-50/80 text-[10px] font-semibold uppercase tracking-[0.1em] text-accent-light">
              <tr>
                <th className="w-28 px-5 py-3">状态</th>
                <th className="px-3 py-3">接口</th>
                <th className="w-28 px-3 py-3">分组</th>
                <th className="w-20 px-3 py-3">HTTP</th>
                <th className="w-24 px-3 py-3">耗时</th>
                <th className="w-24 px-3 py-3">监测方式</th>
                <th className="w-24 px-3 py-3">流量</th>
                <th className="w-24 px-5 py-3">最近检查</th>
              </tr>
            </thead>
            <tbody>
              {visibleRoutes.map((route) => {
                const meta = STATUS_META[route.status];
                const bad = isIssue(route.status) || route.status === "warning";
                const pulsing = route.source === "probe" && (route.probe_tier === "business" ? businessLoading : coreLoading);
                return (
                  <tr key={route.key} className={"border-t border-border/80 border-l-2 align-top transition-colors hover:bg-stone-50/70 " + meta.row}>
                    <td className="px-5 py-3"><StatusBadge status={route.status} pulsing={pulsing} /></td>
                    <td className="px-3 py-3">
                      <div className="flex items-start gap-2.5">
                        <span className={"mt-0.5 w-11 shrink-0 rounded-md px-1.5 py-0.5 text-center font-mono text-[9px] font-bold " + (route.method === "GET" ? "bg-sky-50 text-sky-700" : "bg-amber-50 text-amber-700")}>{route.method}</span>
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                            <span className="text-[13px] font-semibold text-foreground">{route.label}</span>
                            <code className="font-mono text-[11px] text-accent-light">{route.path}</code>
                          </div>
                          {bad && route.message && <div className={"mt-1 max-w-2xl text-[11px] " + (route.status === "warning" ? "text-amber-600" : "text-rose-600")}>{route.message}</div>}
                          {route.status === "unknown" && <div className="mt-1 text-[11px] text-stone-400">{route.description || "暂无自动探针，等待真实页面请求后补充状态"}</div>}
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3 text-xs text-stone-600">{route.group}</td>
                    <td className="px-3 py-3 font-mono text-xs text-stone-600">{route.http_status ?? "—"}</td>
                    <td className="px-3 py-3 font-mono text-xs tabular-nums text-stone-600">{fmtLatency(route.latency_ms)}</td>
                    <td className="px-3 py-3 text-[11px] text-stone-500">{sourceLabel(route)}</td>
                    <td className="px-3 py-3 text-[11px] tabular-nums text-stone-500">{route.requests_total > 0 ? <span title={"成功 " + route.requests_ok + " / 失败 " + route.requests_failed}>{route.requests_total} 次</span> : "—"}</td>
                    <td className="px-5 py-3 font-mono text-[11px] tabular-nums text-stone-500">{fmtTime(route.checked_at)}</td>
                  </tr>
                );
              })}
              {visibleRoutes.length === 0 && <tr><td colSpan={8} className="px-6 py-14 text-center text-sm text-accent-light">{data ? "当前筛选条件下没有匹配的接口" : "正在等待后端监控数据…"}</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      <section className="rounded-3xl border border-border bg-white p-5 shadow-sm sm:p-6">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold">前端页面与代理接口</h2>
              <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-semibold text-stone-500">{frontendStatuses.length || FRONTEND_ITEMS.length} 项</span>
              {frontendLoading && <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-medium text-sky-600">浏览器检查中…</span>}
            </div>
            <p className="mt-1 text-xs text-accent-light">由当前浏览器同源请求验证；GET/HEAD 页面主动探活，POST 代理不自动调用。</p>
          </div>
          <button onClick={() => { void checkFrontend(); }} disabled={frontendLoading} className="self-start rounded-xl border border-border bg-white px-3 py-1.5 text-xs font-medium text-stone-600 transition hover:bg-stone-50 disabled:opacity-50">刷新前端检查</button>
        </div>

        <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {(frontendStatuses.length ? frontendStatuses : FRONTEND_ITEMS.map((item) => ({ ...item, status: "unknown" as const, http_status: null, latency_ms: null, checked_at: null, message: "等待检查" }))).map((item) => {
            const meta = STATUS_META[item.status];
            return (
              <div key={item.id} className={"relative overflow-hidden rounded-2xl border border-border border-l-2 bg-stone-50/50 p-4 " + meta.row}>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className={"inline-flex h-5 w-9 items-center justify-center rounded-md font-mono text-[8px] font-bold " + (item.method === "POST" ? "bg-amber-100 text-amber-700" : item.method === "GET" ? "bg-sky-100 text-sky-700" : "bg-stone-200 text-stone-600")}>{item.method}</span>
                      <span className="truncate text-sm font-semibold text-foreground">{item.label}</span>
                    </div>
                    <code className="mt-1.5 block truncate font-mono text-[10px] text-accent-light" title={item.path}>{item.displayPath ?? item.path}</code>
                  </div>
                  <span className={"inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-bold " + meta.badge}>
                    <span className={"inline-block h-2 w-2 rounded-full " + meta.dot + (frontendLoading && item.status !== "unknown" ? " animate-pulse" : "")} />
                    {meta.label}
                  </span>
                </div>
                <p className="mt-2 text-[11px] leading-5 text-stone-500">{item.description}</p>
                <div className="mt-3 flex items-center justify-between gap-2 border-t border-border/70 pt-2.5 font-mono text-[10px] text-stone-400">
                  <span>{item.kind} · {item.http_status ? "HTTP " + item.http_status : item.message}</span>
                  <span>{item.status === "unknown" ? "被动观测" : fmtLatency(item.latency_ms)}</span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="grid gap-3 md:grid-cols-3">
        {[
          { n: "01", title: "核心探针", desc: "每 10 秒检查后端健康、技能目录、数据代理目录与扫描状态，不访问外部行情源。" },
          { n: "02", title: "业务数据探针", desc: "每 60 秒检查快讯、产业链、资金流和新闻等只读接口，结果在后端缓存一分钟。" },
          { n: "03", title: "被动观测", desc: "全市场扫描、研报生成、强制刷新和 POST 接口不自动触发；页面真实调用后自动记录状态与耗时。" },
        ].map((item) => (
          <div key={item.n} className="rounded-2xl border border-border/80 bg-white/70 p-4">
            <div className="font-mono text-[10px] font-bold tracking-[0.16em] text-emerald-600">{item.n}</div>
            <div className="mt-1.5 text-sm font-bold">{item.title}</div>
            <p className="mt-1.5 text-xs leading-5 text-accent-light">{item.desc}</p>
          </div>
        ))}
      </section>

      {backendUp === false && <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs leading-5 text-rose-700">后端监控接口不可达：请确认 http://127.0.0.1:8000 已启动。当前页面的前端状态仍然有效，后端数据为上次成功检测的缓存展示。</div>}
    </div>
  );
}

