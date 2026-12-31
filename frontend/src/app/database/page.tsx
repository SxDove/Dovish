"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getJson } from "@/lib/api/client";

interface ServerInfo {
  version: string;
  version_short: string;
  database: string;
  schema: string;
  user: string;
  size_bytes: number;
  size_pretty: string;
  started_at: string;
  uptime_seconds: number | null;
  active_connections: number;
  total_connections: number;
  max_connections: number;
  alembic_revision: string | null;
}

interface SummaryInfo {
  business_tables: number;
  total_columns: number;
  total_rows: number;
  total_size_bytes: number;
  total_size_pretty: string;
  latest_trade_date: string | null;
}

interface AssetInfo {
  key: string;
  label: string;
  count: number;
}

interface DatasetInfo {
  key: string;
  label: string;
  description: string;
  icon: string;
  table: string;
  rows: number;
  codes: number | null;
  sessions: number | null;
  start_date: string | null;
  end_date: string | null;
  size_bytes: number;
  size_pretty: string;
  status: "ready" | "empty";
}

interface TableInfo {
  name: string;
  comment: string;
  row_count: number;
  size_bytes: number;
  heap_size_bytes: number;
  column_count: number;
  internal: boolean;
  size_pretty: string;
  heap_size_pretty: string;
}

interface RunInfo {
  id: number;
  dataset: string;
  provider: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  duration_seconds: number | null;
  rows_fetched: number;
  rows_written: number;
  error_message: string | null;
}

type SyncStatus = "idle" | "running" | "success" | "partial" | "failed";
type StepStatus = "pending" | "running" | "success" | "partial" | "failed";

interface SyncStep {
  key: string;
  label: string;
  status: StepStatus;
  rows_fetched: number;
  rows_written: number;
  detail: string;
  error: string | null;
}

interface SyncJob {
  id: string | null;
  status: SyncStatus;
  mode: string;
  started_at?: string;
  finished_at?: string | null;
  current_step?: string | null;
  current_detail?: string;
  percent: number;
  completed_steps?: number;
  total_steps?: number;
  rows_fetched?: number;
  rows_written?: number;
  error?: string | null;
  steps: SyncStep[];
}

interface DatabaseOverview {
  generated_at: string;
  server: ServerInfo;
  summary: SummaryInfo;
  assets: AssetInfo[];
  datasets: DatasetInfo[];
  tables: TableInfo[];
  recent_runs: RunInfo[];
  sync: SyncJob;
}

const numberFormat = new Intl.NumberFormat("zh-CN");

function formatTime(value?: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function formatDuration(seconds?: number | null): string {
  if (seconds == null) return "—";
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 2 : 1)} 秒`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return `${minutes} 分 ${rest} 秒`;
}

function formatUptime(seconds?: number | null): string {
  if (seconds == null) return "—";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return days > 0 ? `${days} 天 ${hours} 小时` : hours > 0 ? `${hours} 小时 ${minutes} 分` : `${minutes} 分钟`;
}

const STEP_STATUS: Record<StepStatus, { icon: string; text: string; className: string }> = {
  pending: { icon: "○", text: "等待", className: "text-stone-400" },
  running: { icon: "◉", text: "进行中", className: "text-sky-600" },
  success: { icon: "✓", text: "完成", className: "text-emerald-600" },
  partial: { icon: "!", text: "部分完成", className: "text-amber-600" },
  failed: { icon: "×", text: "失败", className: "text-rose-600" },
};

const RUN_STATUS: Record<string, string> = {
  success: "bg-emerald-50 text-emerald-700 border-emerald-200",
  partial: "bg-amber-50 text-amber-700 border-amber-200",
  failed: "bg-rose-50 text-rose-700 border-rose-200",
  running: "bg-sky-50 text-sky-700 border-sky-200",
};

const ASSET_COLORS: Record<string, string> = {
  stock: "bg-sky-500",
  fund: "bg-violet-500",
  index: "bg-emerald-500",
};

export default function DatabasePage() {
  const [overview, setOverview] = useState<DatabaseOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const inFlight = useRef(false);

  const loadOverview = useCallback(async (silent = false) => {
    if (inFlight.current) return;
    inFlight.current = true;
    if (!silent) setRefreshing(true);
    try {
      const data = await getJson<DatabaseOverview>("/api/v1/database/overview");
      setOverview(data);
      setError("");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "数据库详情加载失败");
    } finally {
      inFlight.current = false;
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
    const timer = setInterval(() => { void loadOverview(true); }, 15_000);
    return () => clearInterval(timer);
  }, [loadOverview]);

  const syncStatus = overview?.sync.status;
  const syncId = overview?.sync.id;
  useEffect(() => {
    if (syncStatus !== "running" || !syncId) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const job = await getJson<SyncJob>("/api/v1/database/sync");
        if (cancelled) return;
        setOverview(prev => prev ? { ...prev, sync: job } : prev);
        if (job.status !== "running") await loadOverview(true);
      } catch {
        /* Overview refresh will retry while the job remains active. */
      }
    };
    void poll();
    const timer = setInterval(() => { void poll(); }, 1_500);
    return () => { cancelled = true; clearInterval(timer); };
  }, [syncStatus, syncId, loadOverview]);

  const startSync = async () => {
    setStarting(true);
    setActionError("");
    try {
      const job = await getJson<SyncJob>("/api/v1/database/sync", {}, { method: "POST" });
      setOverview(prev => prev ? { ...prev, sync: job } : prev);
      await loadOverview(true);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "同步任务启动失败");
    } finally {
      setStarting(false);
    }
  };

  if (loading && !overview) {
    return (
      <div className="flex min-h-[55vh] items-center justify-center">
        <div className="text-center">
          <div className="mb-3 animate-spin text-4xl">🗄️</div>
          <p className="text-sm text-accent-light">正在读取 PostgreSQL 实时信息…</p>
        </div>
      </div>
    );
  }

  if (!overview) {
    return (
      <div className="py-20 text-center">
        <p className="mb-3 text-lg text-rose-500">❌ 数据库详情获取失败</p>
        <p className="mb-4 text-sm text-accent-light">{error}</p>
        <button onClick={() => { void loadOverview(); }} className="rounded-lg border border-border bg-surface px-4 py-2 text-sm hover:bg-surface-hover">重试</button>
      </div>
    );
  }

  const { server, summary, assets, datasets, tables, recent_runs: runs, sync } = overview;
  const maxAsset = Math.max(...assets.map(item => item.count), 1);
  const running = sync.status === "running";
  const assetSummary = assets.map(item => `${item.label} ${numberFormat.format(item.count)}`).join(" · ");
  const datasetLabels = new Map(datasets.map(item => [item.key, item.label]));
  const failedSteps = sync.steps.filter(step => step.status === "failed" || step.status === "partial").length;

  return (
    <div className="space-y-5 fade-in">
      <section className="relative overflow-hidden rounded-3xl border border-white/10 bg-gradient-to-br from-[#14272f] via-[#183a44] to-[#172033] p-6 text-white shadow-[0_24px_70px_rgba(20,39,47,0.22)] sm:p-7">
        <div className="absolute -right-20 -top-24 h-64 w-64 rounded-full bg-sky-400/15 blur-3xl" />
        <div className="relative flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <div className="text-[10px] font-bold tracking-[0.28em] text-sky-200/70">DATABASE OBSERVABILITY</div>
            <h1 className="mt-2 text-2xl font-bold">🗄️ 数据库中心</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-sky-50/70">实时读取 PostgreSQL 系统目录、业务数据覆盖、同步审计和采集中枢。页面每 15 秒自动刷新。</p>
            <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-sky-100/60">
              <span>最近刷新 {formatTime(overview.generated_at)}</span>
              <span>·</span>
              <span>PostgreSQL {server.version_short}</span>
              <span>·</span>
              <span>Alembic {server.alembic_revision || "—"}</span>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button onClick={() => { void loadOverview(); }} disabled={refreshing} className="rounded-xl border border-white/15 bg-white/10 px-4 py-2.5 text-sm font-medium text-white backdrop-blur transition hover:bg-white/15 disabled:opacity-50">
              {refreshing ? "刷新中…" : "↻ 刷新详情"}
            </button>
            <button onClick={() => { void startSync(); }} disabled={running || starting || refreshing} className="rounded-xl bg-emerald-400 px-5 py-2.5 text-sm font-bold text-emerald-950 shadow-lg shadow-emerald-950/20 transition hover:bg-emerald-300 disabled:cursor-not-allowed disabled:opacity-50">
              {starting ? "正在启动…" : running ? "同步进行中…" : "▶ 同步最新数据"}
            </button>
          </div>
        </div>
      </section>

      {actionError && <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">同步启动失败：{actionError}</div>}
      {error && <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">本次自动刷新失败，当前显示上次成功读取的数据：{error}</div>}

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          { icon: "💾", label: "数据库体积", value: server.size_pretty, sub: `表与索引 ${summary.total_size_pretty}` },
          { icon: "🧱", label: "业务数据表", value: `${summary.business_tables} 张`, sub: `${numberFormat.format(summary.total_columns)} 个有注释字段` },
          { icon: "🔢", label: "数据总行数", value: numberFormat.format(summary.total_rows), sub: `当前库 ${server.total_connections}/${server.max_connections} 连接` },
          { icon: "📅", label: "最新交易日", value: summary.latest_trade_date || "—", sub: `数据库已运行 ${formatUptime(server.uptime_seconds)}` },
        ].map(item => (
          <div key={item.label} className="rounded-2xl border border-border bg-white/85 p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs text-accent-light"><span>{item.icon} {item.label}</span></div>
            <div className="mt-2 font-mono text-2xl font-bold tracking-tight text-foreground">{item.value}</div>
            <div className="mt-1.5 text-[11px] text-accent-light">{item.sub}</div>
          </div>
        ))}
      </section>

      <section className="grid gap-4 xl:grid-cols-[0.8fr_1.2fr]">
        <div className="rounded-2xl border border-border bg-white/85 p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold">🏷️ 证券主数据分布</h2>
            <span className="font-mono text-[11px] text-accent-light">{numberFormat.format(assets.reduce((sum, item) => sum + item.count, 0))} 条</span>
          </div>
          <div className="mt-4 space-y-4">
            {assets.map(item => (
              <div key={item.key}>
                <div className="mb-1.5 flex items-center justify-between text-xs"><span className="font-medium">{item.label}</span><span className="font-mono font-bold">{numberFormat.format(item.count)}</span></div>
                <div className="h-2 overflow-hidden rounded-full bg-stone-100"><div className={`h-full rounded-full ${ASSET_COLORS[item.key] || "bg-stone-400"}`} style={{ width: `${Math.max(3, item.count / maxAsset * 100)}%` }} /></div>
              </div>
            ))}
          </div>
          <div className="mt-5 grid grid-cols-2 gap-2 border-t border-border/70 pt-4 text-[11px] text-accent-light">
            <div><span className="block text-foreground">{server.database}@{server.user}</span>数据库 / 用户</div>
            <div><span className="block text-foreground">{server.schema}</span>Schema</div>
            <div><span className="block font-mono text-foreground">{server.active_connections} / {server.total_connections}</span>活跃 / 当前连接</div>
            <div><span className="block text-foreground">PostgreSQL {server.version_short}</span>数据库引擎</div>
          </div>
        </div>

        <div className={`rounded-2xl border p-5 shadow-sm ${running ? "border-sky-200 bg-sky-50/60" : sync.status === "failed" ? "border-rose-200 bg-rose-50/50" : sync.status === "partial" ? "border-amber-200 bg-amber-50/50" : "border-border bg-white/85"}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold">🔄 数据采集中枢</h2>
              <p className="mt-1 text-xs text-accent-light">调用现有 Tushare → 云端 PostgreSQL 增量采集层，单任务顺序执行并写入审计。</p>
            </div>
            <span className={`rounded-full border px-2.5 py-1 text-[11px] font-bold ${sync.status === "running" ? "border-sky-200 bg-sky-100 text-sky-700" : sync.status === "success" ? "border-emerald-200 bg-emerald-50 text-emerald-700" : sync.status === "failed" ? "border-rose-200 bg-rose-100 text-rose-700" : sync.status === "partial" ? "border-amber-200 bg-amber-100 text-amber-800" : "border-stone-200 bg-stone-100 text-stone-600"}`}>
              {running ? "同步中" : sync.status === "success" ? "同步成功" : sync.status === "partial" ? "部分完成" : sync.status === "failed" ? "同步失败" : "采集层待命"}
            </span>
          </div>

          {sync.status === "idle" ? (
            <div className="mt-4 rounded-xl border border-dashed border-border bg-white/60 p-4 text-xs leading-6 text-accent-light">
              <div className="font-medium text-foreground">一键同步范围</div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {["证券主数据", "交易日历", "A 股日线", "复权因子", "每日指标", "指数", "ETF / LOF", "四张财务表"].map(item => <span key={item} className="rounded-md bg-stone-100 px-2 py-0.5 text-[10px] text-stone-600">{item}</span>)}
              </div>
              {runs[0] && <div className="mt-3 text-[11px]">最近一次审计：<span className="font-medium text-foreground">{datasetLabels.get(runs[0].dataset) || runs[0].dataset}</span> · {formatTime(runs[0].finished_at || runs[0].started_at)} · {runs[0].status === "success" ? "成功" : runs[0].status}</div>}
            </div>
          ) : (
            <div className="mt-4 space-y-3">
              <div className="flex items-end justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-foreground">{running ? sync.current_step || "准备同步" : sync.status === "success" ? "本轮同步完成" : "本轮同步已结束"}</div>
                  <div className="mt-1 truncate text-[11px] text-accent-light" title={sync.current_detail}>{sync.current_detail || "—"}</div>
                </div>
                <div className="shrink-0 font-mono text-xl font-bold">{sync.percent}%</div>
              </div>
              <div className="h-2.5 overflow-hidden rounded-full bg-white shadow-inner"><div className={`h-full rounded-full transition-all duration-500 ${sync.status === "failed" ? "bg-rose-500" : sync.status === "partial" ? "bg-amber-500" : "bg-sky-500"}`} style={{ width: `${sync.percent}%` }} /></div>
              <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-accent-light">
                <span>步骤 {sync.completed_steps ?? 0}/{sync.total_steps ?? sync.steps.length}</span>
                <span>读取 {numberFormat.format(sync.rows_fetched ?? 0)} 行</span>
                <span>写入 {numberFormat.format(sync.rows_written ?? 0)} 行</span>
                {failedSteps > 0 && <span className="text-amber-700">{failedSteps} 个步骤存在异常</span>}
                {sync.started_at && <span>开始 {formatTime(sync.started_at)}</span>}
              </div>
              {sync.error && <div className="rounded-lg border border-rose-200 bg-white/70 px-3 py-2 text-xs text-rose-700">{sync.error}</div>}
              <div className="grid gap-1.5 sm:grid-cols-2">
                {sync.steps.map(step => {
                  const meta = STEP_STATUS[step.status];
                  return (
                    <div key={step.key} className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-xs ${step.status === "running" ? "border-sky-200 bg-white" : "border-white/60 bg-white/45"}`} title={step.error || step.detail}>
                      <span className={`w-4 text-center font-bold ${meta.className}`}>{meta.icon}</span>
                      <span className="min-w-0 flex-1 truncate font-medium">{step.label}</span>
                      <span className={`shrink-0 text-[10px] ${meta.className}`}>{meta.text}</span>
                      {(step.status === "success" || step.status === "partial") && <span className="shrink-0 font-mono text-[10px] text-accent-light">{numberFormat.format(step.rows_written)}</span>}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </section>

      <section className="overflow-hidden rounded-2xl border border-border bg-white/85 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 px-5 py-4">
          <div><h2 className="text-sm font-bold">📚 业务数据覆盖</h2><p className="mt-1 text-xs text-accent-light">行数为实时精确统计；覆盖标的、交易日与日期范围直接来自各事实表。</p></div>
          <span className="rounded-full bg-stone-100 px-2.5 py-1 text-[11px] text-stone-600">{datasets.filter(item => item.status === "ready").length}/{datasets.length} 已就绪</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[920px] text-left text-xs">
            <thead className="bg-stone-50/80 text-[11px] text-accent-light"><tr><th className="px-5 py-2.5 font-medium">数据集</th><th className="px-3 py-2.5 font-medium">状态</th><th className="px-3 py-2.5 text-right font-medium">行数</th><th className="px-3 py-2.5 font-medium">覆盖范围</th><th className="px-3 py-2.5 font-medium">数据日期</th><th className="px-5 py-2.5 text-right font-medium">存储</th></tr></thead>
            <tbody className="divide-y divide-border/60">
              {datasets.map(item => {
                const coverage = [];
                if (item.key === "instrument") coverage.push(assetSummary);
                if (item.codes != null) coverage.push(`${numberFormat.format(item.codes)} 个标的 / 代码`);
                if (item.sessions != null) coverage.push(`${numberFormat.format(item.sessions)} 个交易日`);
                return (
                  <tr key={item.key} className="transition-colors hover:bg-stone-50/60">
                    <td className="px-5 py-3"><div className="flex items-center gap-2.5"><span className="text-base">{item.icon}</span><div><div className="font-semibold text-foreground">{item.label}</div><div className="mt-0.5 text-[10px] text-accent-light">{item.table} · {item.description}</div></div></div></td>
                    <td className="px-3 py-3"><span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium ${item.status === "ready" ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}`}><span className={`h-1.5 w-1.5 rounded-full ${item.status === "ready" ? "bg-emerald-500" : "bg-rose-500"}`} />{item.status === "ready" ? "已就绪" : "空表"}</span></td>
                    <td className="px-3 py-3 text-right font-mono font-semibold">{numberFormat.format(item.rows)}</td>
                    <td className="px-3 py-3 text-[11px] text-accent-light">{coverage.length ? coverage.join(" · ") : "—"}</td>
                    <td className="px-3 py-3 font-mono text-[11px]">{item.start_date && item.end_date ? (item.start_date === item.end_date ? item.start_date : `${item.start_date} → ${item.end_date}`) : "—"}</td>
                    <td className="px-5 py-3 text-right font-mono text-[11px]">{item.size_pretty}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="grid gap-4 2xl:grid-cols-[1.05fr_0.95fr]">
        <div className="overflow-hidden rounded-2xl border border-border bg-white/85 shadow-sm">
          <div className="border-b border-border/70 px-5 py-4"><h2 className="text-sm font-bold">🧮 物理表与中文注释</h2><p className="mt-1 text-xs text-accent-light">PostgreSQL 实时目录信息，存储包含表、索引与 TOAST。</p></div>
          <div className="max-h-[430px] overflow-auto">
            <table className="w-full min-w-[620px] text-left text-xs">
              <thead className="sticky top-0 bg-stone-50 text-[11px] text-accent-light"><tr><th className="px-4 py-2.5 font-medium">表名</th><th className="px-3 py-2.5 font-medium">用途</th><th className="px-3 py-2.5 text-right font-medium">字段</th><th className="px-3 py-2.5 text-right font-medium">行数</th><th className="px-4 py-2.5 text-right font-medium">占用</th></tr></thead>
              <tbody className="divide-y divide-border/60">
                {tables.filter(item => !item.internal).map(item => (
                  <tr key={item.name} className="hover:bg-stone-50/60"><td className="whitespace-nowrap px-4 py-2.5 font-mono text-[11px] font-semibold">{item.name}</td><td className="max-w-[260px] px-3 py-2.5 text-[11px] leading-5 text-accent-light">{item.comment}</td><td className="px-3 py-2.5 text-right font-mono">{item.column_count}</td><td className="px-3 py-2.5 text-right font-mono">{numberFormat.format(item.row_count)}</td><td className="whitespace-nowrap px-4 py-2.5 text-right font-mono text-[11px]">{item.size_pretty}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="overflow-hidden rounded-2xl border border-border bg-white/85 shadow-sm">
          <div className="flex items-center justify-between border-b border-border/70 px-5 py-4"><div><h2 className="text-sm font-bold">🧾 最近同步审计</h2><p className="mt-1 text-xs text-accent-light">来自 ingestion_run，记录每次采集的状态、行数、耗时与错误。</p></div><span className="font-mono text-[11px] text-accent-light">最近 {runs.length} 条</span></div>
          <div className="max-h-[430px] overflow-auto">
            {runs.length === 0 ? <div className="py-16 text-center text-xs text-accent-light">暂无同步记录</div> : (
              <table className="w-full min-w-[620px] text-left text-xs">
                <thead className="sticky top-0 bg-stone-50 text-[11px] text-accent-light"><tr><th className="px-4 py-2.5 font-medium">时间</th><th className="px-3 py-2.5 font-medium">数据集</th><th className="px-3 py-2.5 font-medium">状态</th><th className="px-3 py-2.5 text-right font-medium">读取 / 写入</th><th className="px-4 py-2.5 text-right font-medium">耗时</th></tr></thead>
                <tbody className="divide-y divide-border/60">
                  {runs.map(run => (
                    <tr key={run.id} className="hover:bg-stone-50/60" title={run.error_message || undefined}>
                      <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[10px] text-accent-light">{formatTime(run.finished_at || run.started_at)}</td>
                      <td className="px-3 py-2.5"><div className="font-medium">{datasetLabels.get(run.dataset) || run.dataset}</div><div className="mt-0.5 font-mono text-[9px] text-accent-light">#{run.id} · {run.provider}</div></td>
                      <td className="px-3 py-2.5"><span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${RUN_STATUS[run.status] || "border-stone-200 bg-stone-50 text-stone-600"}`}>{run.status === "success" ? "成功" : run.status === "partial" ? "部分" : run.status === "failed" ? "失败" : run.status === "running" ? "运行中" : run.status}</span>{run.error_message && <div className="mt-1 max-w-[120px] truncate text-[9px] text-rose-500">{run.error_message}</div>}</td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-[10px]">{numberFormat.format(run.rows_fetched)} / {numberFormat.format(run.rows_written)}</td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-right font-mono text-[10px] text-accent-light">{formatDuration(run.duration_seconds)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
