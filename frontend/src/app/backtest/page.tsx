"use client";

import { useEffect, useMemo, useState } from "react";
import { getApiUrl } from "@/lib/get-api-url";
import BacktestResultPanel from "./ResultPanel";
import type {
  BacktestForm, BacktestResult, ListResponse, RunSummary, StrategyDetail,
  StrategySummary, StrategyVersionDetail, StrategyVersionSummary,
} from "./types";

const API = getApiUrl();

const DEFAULT_FORM: BacktestForm = {
  start_date: "2025-12-30",
  end_date: "2026-12-30",
  initial_capital: 1_000_000,
  commission_bps: 3,
  stamp_duty_sell_bps: 5,
  slippage_bps: 5,
  risk_free_rate: 0,
  benchmark_code: "932535.CSI",
};

const DEFAULT_CODE = `from jqdata import *

def initialize(context):
    # 可自由修改股票池、因子、调仓周期与买卖条件
    g.pool = ["600519.SH", "000858.SZ", "601318.SH", "600036.SH", "000333.SZ"]
    g.hold_num = 2
    run_weekly(rebalance, weekday=1, time="open")


def rebalance(context):
    scores = []
    for code in g.pool:
        hist = attribute_history(code, 20, ["close"], fq="post")
        if len(hist) < 20:
            continue
        ret = hist["close"].iloc[-1] / hist["close"].iloc[0] - 1
        scores.append((ret, code))
    scores.sort(reverse=True)
    targets = [code for _, code in scores[:g.hold_num]]
    for code in list(context.portfolio.positions):
        if code not in targets:
            order_target_value(code, 0)
    if targets:
        target_value = context.portfolio.total_value / len(targets)
        for code in targets:
            order_target_value(code, target_value)
`;

async function apiRequest<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(API + path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options?.headers || {}) },
  });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const detail = (payload as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") throw new Error(detail);
    if (Array.isArray(detail)) {
      throw new Error(detail.map((item) => {
        const row = item as { msg?: string; loc?: unknown[] };
        return (row.loc ? row.loc.join(".") + ": " : "") + (row.msg || "参数错误");
      }).join("；"));
    }
    throw new Error("HTTP " + response.status);
  }
  return payload as T;
}

function shortDate(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replace("T", " ").slice(0, 16);
}

function durationLabel(ms: number | null | undefined): string {
  if (ms == null) return "—";
  return ms < 1000 ? ms + " ms" : (ms / 1000).toFixed(2) + " s";
}

export default function BacktestPage() {
  const [strategies, setStrategies] = useState<StrategySummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<StrategyDetail | null>(null);
  const [versions, setVersions] = useState<StrategyVersionSummary[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<StrategyVersionDetail | null>(null);
  const [code, setCode] = useState(DEFAULT_CODE);
  const [changeNote, setChangeNote] = useState("");
  const [form, setForm] = useState<BacktestForm>(DEFAULT_FORM);
  const [result, setResult] = useState<BacktestResult | null>(null);

  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [savingVersion, setSavingVersion] = useState(false);
  const [runningBacktest, setRunningBacktest] = useState(false);
  const [openingRunId, setOpeningRunId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newTags, setNewTags] = useState("");
  const [newCode, setNewCode] = useState(DEFAULT_CODE);
  const [creating, setCreating] = useState(false);
  const [showEdit, setShowEdit] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editTags, setEditTags] = useState("");
  const [savingMeta, setSavingMeta] = useState(false);

  const dirty = Boolean(selectedVersion && code !== selectedVersion.code);
  const archived = detail?.status === "archived";
  const nextVersionNo = (detail?.version_count || 0) + 1;

  const selectedStrategy = useMemo(
    () => strategies.find((item) => item.id === selectedId) || detail,
    [strategies, selectedId, detail],
  );
  const runningRun = useMemo(() => runs.find((item) => item.status === "running") || null, [runs]);
  const backtestBusy = runningBacktest || Boolean(runningRun);
  const reattachedRunId = runningRun?.run_id ?? null;

  const refreshStrategyList = async (preferredId?: number) => {
    const data = await apiRequest<ListResponse<StrategySummary>>("/api/v1/strategies");
    setStrategies(data.items);
    return data.items.find((item) => item.id === (preferredId ?? selectedId)) || data.items[0] || null;
  };

  const refreshRuns = async (strategyId: number) => {
    const data = await apiRequest<ListResponse<RunSummary>>("/api/v1/strategies/" + strategyId + "/backtests?limit=100");
    setRuns(data.items);
    return data.items;
  };

  const openRun = async (runId: number, quiet = false) => {
    setOpeningRunId(runId);
    if (!quiet) {
      setError("");
      setNotice("");
    }
    try {
      const payload = await apiRequest<BacktestResult | { status: string; error?: string }>("/api/v1/backtests/runs/" + runId);
      if ("equity_curve" in payload && "metrics" in payload) {
        setResult(payload);
      } else {
        setResult(null);
        if (!quiet) setError(payload.error || "该回测没有成功结果");
      }
    } catch (err: unknown) {
      if (!quiet) setError(err instanceof Error ? err.message : "历史结果读取失败");
    } finally {
      setOpeningRunId(null);
    }
  };

  const loadStrategy = async (strategyId: number) => {
    setSelectedId(strategyId);
    setLoadingDetail(true);
    setError("");
    setNotice("");
    setResult(null);
    try {
      const [strategy, versionData, runData] = await Promise.all([
        apiRequest<StrategyDetail>("/api/v1/strategies/" + strategyId),
        apiRequest<ListResponse<StrategyVersionSummary>>("/api/v1/strategies/" + strategyId + "/versions"),
        apiRequest<ListResponse<RunSummary>>("/api/v1/strategies/" + strategyId + "/backtests?limit=100"),
      ]);
      setDetail(strategy);
      setVersions(versionData.items);
      setRuns(runData.items);
      setSelectedVersion(strategy.latest_version);
      setCode(strategy.latest_version?.code || DEFAULT_CODE);
      setChangeNote("");
      const latestSuccess = runData.items.find((item) => item.status === "success");
      if (latestSuccess) await openRun(latestSuccess.run_id, true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "策略加载失败");
    } finally {
      setLoadingDetail(false);
    }
  };

  const bootstrap = async () => {
    setLoadingList(true);
    try {
      const data = await apiRequest<ListResponse<StrategySummary>>("/api/v1/strategies");
      setStrategies(data.items);
      if (data.items.length > 0) await loadStrategy(data.items[0].id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "策略库加载失败");
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    void bootstrap();
  }, []);

  useEffect(() => {
    // A page refresh drops the original POST promise, but the synchronous server
    // task can still be alive. Reattach polling until that run reaches a terminal state.
    if (!detail?.id || reattachedRunId == null || runningBacktest) return;
    let polling = false;
    const timer = window.setInterval(() => {
      if (polling) return;
      polling = true;
      void refreshRuns(detail.id).catch(() => undefined).finally(() => { polling = false; });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [detail?.id, reattachedRunId, runningBacktest]);

  const createStrategy = async () => {
    if (!newName.trim()) {
      setError("请填写策略名称");
      return;
    }
    if (newCode.trim().length < 20) {
      setError("策略代码太短");
      return;
    }
    setCreating(true);
    setError("");
    try {
      const created = await apiRequest<StrategyDetail>("/api/v1/strategies", {
        method: "POST",
        body: JSON.stringify({
          name: newName.trim(),
          description: newDescription.trim(),
          tags: newTags.split(/[,，]/).map((item) => item.trim()).filter(Boolean),
          code: newCode,
          change_note: "初始版本",
          source: "manual",
        }),
      });
      setShowCreate(false);
      setNewName("");
      setNewDescription("");
      setNewTags("");
      setNewCode(DEFAULT_CODE);
      await refreshStrategyList(created.id);
      await loadStrategy(created.id);
      setNotice("策略已创建，初始版本为 V1");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "新建策略失败");
    } finally {
      setCreating(false);
    }
  };

  const selectVersion = async (versionId: number) => {
    if (!detail) return;
    if (dirty && !window.confirm("当前代码有未保存修改，切换版本会放弃这些修改。继续吗？")) return;
    setError("");
    setNotice("");
    try {
      const version = await apiRequest<StrategyVersionDetail>("/api/v1/strategies/" + detail.id + "/versions/" + versionId);
      setSelectedVersion(version);
      setCode(version.code);
      setChangeNote("");
      setResult(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "版本读取失败");
    }
  };

  const saveVersion = async () => {
    if (!detail || archived) return;
    setSavingVersion(true);
    setError("");
    setNotice("");
    try {
      const version = await apiRequest<StrategyVersionDetail>("/api/v1/strategies/" + detail.id + "/versions", {
        method: "POST",
        body: JSON.stringify({ code, change_note: changeNote.trim() || "更新策略代码", source: "manual" }),
      });
      setSelectedVersion(version);
      setChangeNote("");
      const [strategy, versionData] = await Promise.all([
        apiRequest<StrategyDetail>("/api/v1/strategies/" + detail.id),
        apiRequest<ListResponse<StrategyVersionSummary>>("/api/v1/strategies/" + detail.id + "/versions"),
      ]);
      setDetail(strategy);
      setVersions(versionData.items);
      await refreshStrategyList(detail.id);
      setNotice("已保存不可变版本 V" + version.version_no);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "版本保存失败");
    } finally {
      setSavingVersion(false);
    }
  };

  const updateNumber = (key: keyof BacktestForm, value: string) => {
    setForm((prev) => ({ ...prev, [key]: Number(value) }));
  };

  const runBacktest = async () => {
    if (!detail || !selectedVersion) return;
    if (dirty) {
      setError("代码有未保存修改。请先保存为新版本，再运行回测。");
      return;
    }
    if (!(form.start_date < form.end_date)) {
      setError("开始日期必须早于结束日期");
      return;
    }
    setRunningBacktest(true);
    setError("");
    setNotice("");
    let polling = false;
    const timer = window.setInterval(() => {
      if (polling) return;
      polling = true;
      void refreshRuns(detail.id).catch(() => undefined).finally(() => { polling = false; });
    }, 750);
    try {
      const payload = await apiRequest<BacktestResult>("/api/v1/strategies/" + detail.id + "/backtests", {
        method: "POST",
        body: JSON.stringify({ ...form, strategy_version_id: selectedVersion.version_id }),
      });
      setResult(payload);
      setNotice("回测完成，已保存为记录 #" + payload.run_id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "回测失败");
      setResult(null);
    } finally {
      window.clearInterval(timer);
      setRunningBacktest(false);
      try {
        await Promise.all([refreshRuns(detail.id), refreshStrategyList(detail.id)]);
      } catch {
        // The primary operation already reported its own status.
      }
    }
  };

  const archiveStrategy = async () => {
    if (!detail || archived) return;
    if (!window.confirm("归档后不能运行回测或创建新版本，历史版本与回测仍保留。继续吗？")) return;
    try {
      await apiRequest<StrategyDetail>("/api/v1/strategies/" + detail.id, {
        method: "PATCH",
        body: JSON.stringify({ status: "archived" }),
      });
      await loadStrategy(detail.id);
      await refreshStrategyList(detail.id);
      setNotice("策略已归档，历史记录仍可查看");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "归档失败");
    }
  };

  const openEditMetadata = () => {
    if (!detail) return;
    setEditName(detail.name);
    setEditDescription(detail.description);
    setEditTags(detail.tags.join(", "));
    setError("");
    setShowEdit(true);
  };

  const saveMetadata = async () => {
    if (!detail || !editName.trim()) {
      setError("策略名称不能为空");
      return;
    }
    setSavingMeta(true);
    setError("");
    setNotice("");
    try {
      const updated = await apiRequest<StrategyDetail>("/api/v1/strategies/" + detail.id, {
        method: "PATCH",
        body: JSON.stringify({
          name: editName.trim(),
          description: editDescription.trim(),
          tags: editTags.split(/[,，]/).map((item) => item.trim()).filter(Boolean),
        }),
      });
      setDetail(updated);
      setShowEdit(false);
      await refreshStrategyList(detail.id);
      setNotice("策略名称、说明与标签已更新");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "策略信息更新失败");
    } finally {
      setSavingMeta(false);
    }
  };

  const deleteStrategy = async () => {
    if (!detail) return;
    if (!window.confirm("确定彻底删除策略「" + detail.name + "」吗？\n\n该策略的全部版本和回测历史会一并永久删除，操作不可恢复。")) return;
    setError("");
    setNotice("");
    try {
      const response = await apiRequest<{ deleted: boolean; deleted_versions: number; deleted_runs: number }>("/api/v1/strategies/" + detail.id, { method: "DELETE" });
      const list = await apiRequest<ListResponse<StrategySummary>>("/api/v1/strategies");
      setStrategies(list.items);
      setSelectedId(null);
      setDetail(null);
      setVersions([]);
      setRuns([]);
      setSelectedVersion(null);
      setResult(null);
      if (list.items[0]) await loadStrategy(list.items[0].id);
      setNotice("策略已彻底删除，同时删除 " + response.deleted_versions + " 个版本和 " + response.deleted_runs + " 条回测记录");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "策略删除失败");
    }
  };

  return (
    <div className="space-y-5 fade-in">
      <section className="rounded-3xl border border-white/10 bg-gradient-to-br from-[#261b12] via-[#3d2b1d] to-[#1f2937] p-6 text-white shadow-[0_24px_70px_rgba(38,27,18,0.22)] sm:p-7">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <div className="text-[10px] font-bold tracking-[0.28em] text-amber-200/70">STRATEGY LIBRARY · BACKTEST ARCHIVE</div>
            <h1 className="mt-2 text-2xl font-bold">🧪 策略库与回测实验室</h1>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-amber-50/70">策略代码只增不改，每次保存产生独立版本；每次回测绑定具体版本并保留完整结果，随时可以重新打开、导出和比较。</p>
          </div>
          <span className="w-fit rounded-full border border-amber-200/20 bg-amber-300/10 px-3 py-1 text-xs text-amber-100">Script Engine v2 · PostgreSQL</span>
        </div>
      </section>

      {(error || notice) && (
        <div className={(error ? "border-rose-200 bg-rose-50 text-rose-700" : "border-emerald-200 bg-emerald-50 text-emerald-700") + " rounded-2xl border px-4 py-3 text-sm"}>
          {error ? "❌ " + error : "✅ " + notice}
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-[260px_minmax(0,1fr)]">
        <aside className="h-fit rounded-2xl border border-border bg-white/90 p-3 shadow-sm xl:sticky xl:top-4">
          <div className="mb-3 flex items-center justify-between px-1">
            <div><h2 className="text-sm font-bold">策略库</h2><p className="mt-0.5 text-[10px] text-accent-light">{strategies.length} 个策略 · 源码版本永久保留</p></div>
            <button type="button" onClick={() => { setShowCreate(true); setError(""); }} className="rounded-lg bg-amber-600 px-2.5 py-1.5 text-[11px] font-bold text-white hover:bg-amber-700">＋ 新建</button>
          </div>
          {loadingList ? <div className="px-2 py-8 text-center text-xs text-accent-light">正在读取策略库…</div> : null}
          {!loadingList && strategies.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border px-3 py-8 text-center">
              <div className="text-2xl">📚</div><p className="mt-2 text-xs font-semibold">还没有保存的策略</p><p className="mt-1 text-[11px] leading-5 text-accent-light">新建一个策略，V1 会自动成为不可变初始版本。</p>
            </div>
          ) : null}
          <div className="max-h-[620px] space-y-2 overflow-auto pr-1">
            {strategies.map((item) => {
              const active = item.id === selectedId;
              return (
                <button key={item.id} type="button" onClick={() => { void loadStrategy(item.id); }} disabled={loadingDetail || backtestBusy}
                  className={"w-full rounded-xl border p-3 text-left transition " + (active ? "border-amber-400 bg-amber-50/80 shadow-sm" : "border-transparent bg-stone-50/70 hover:border-border hover:bg-white") + (item.status === "archived" ? " opacity-65" : "")}>
                  <div className="flex items-start justify-between gap-2"><span className="truncate text-xs font-bold text-foreground">{item.name}</span><span className={"shrink-0 rounded px-1.5 py-0.5 text-[9px] font-bold " + (item.status === "archived" ? "bg-stone-200 text-stone-600" : "bg-emerald-100 text-emerald-700")}>{item.status === "archived" ? "已归档" : "可用"}</span></div>
                  {item.description && <p className="mt-1 line-clamp-2 text-[10px] leading-4 text-accent-light">{item.description}</p>}
                  <div className="mt-2 flex flex-wrap gap-1">{item.tags.slice(0, 3).map((tag) => <span key={tag} className="rounded bg-white px-1.5 py-0.5 text-[9px] text-accent-light ring-1 ring-border/70">{tag}</span>)}</div>
                  <div className="mt-2 flex items-center justify-between text-[10px] text-accent-light"><span>最新 V{item.latest_version?.version_no ?? "—"}</span><span>{item.backtest_count} 次回测</span></div>
                  {item.last_run && <div className="mt-1 truncate text-[9px] text-accent-light">最近：{item.last_run.status === "success" ? "✓" : item.last_run.status === "failed" ? "✕" : "…"} {item.last_run.metrics?.cumulative_return_pct != null ? Number(item.last_run.metrics.cumulative_return_pct).toFixed(2) + "%" : shortDate(item.last_run.created_at)}</div>}
                </button>
              );
            })}
          </div>
        </aside>

        <main className="min-w-0 space-y-4">
          {!selectedId && !loadingList && (
            <section className="rounded-2xl border border-dashed border-border bg-white/70 p-12 text-center"><div className="text-4xl">🧭</div><h2 className="mt-3 text-base font-bold">从策略库开始</h2><p className="mx-auto mt-2 max-w-md text-xs leading-5 text-accent-light">选择左侧已有策略，或新建一个策略。页面不会覆盖旧代码：修改后保存会生成 V2、V3，每次回测都固定在某个版本上。</p></section>
          )}

          {selectedId && (loadingDetail || !detail) && <section className="rounded-2xl border border-border bg-white/80 p-10 text-center text-sm text-accent-light">正在读取策略详情、版本与回测历史…</section>}

          {detail && !loadingDetail && (
            <>
              <section className="rounded-2xl border border-border bg-white/90 p-5 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div><div className="flex items-center gap-2"><h2 className="text-lg font-bold">{detail.name}</h2><span className="rounded bg-amber-100 px-2 py-0.5 font-mono text-[10px] font-bold text-amber-800">V{selectedVersion?.version_no ?? detail.latest_version?.version_no}</span>{dirty && <span className="rounded bg-rose-100 px-2 py-0.5 text-[10px] font-bold text-rose-700">未保存修改</span>}{archived && <span className="rounded bg-stone-200 px-2 py-0.5 text-[10px] font-bold text-stone-600">已归档</span>}</div><p className="mt-1 max-w-2xl text-xs leading-5 text-accent-light">{detail.description || "暂无策略说明"}</p></div>
                  <div className="text-right text-[10px] leading-5 text-accent-light"><div>{detail.version_count} 个不可变版本 · {detail.backtest_count} 条回测档案</div><div className="font-mono">{selectedVersion ? selectedVersion.code_sha256.slice(0, 16) : "—"}…</div></div>
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-1.5">{detail.tags.map((tag) => <span key={tag} className="rounded-full border border-border bg-stone-50 px-2 py-0.5 text-[10px] text-accent-light">{tag}</span>)}<span className="ml-auto text-[10px] text-accent-light">当前编辑基线：{selectedVersion ? "V" + selectedVersion.version_no + " · " + selectedVersion.change_note : "无版本"}</span><button type="button" onClick={openEditMetadata} disabled={backtestBusy} className="rounded-lg border border-border px-2.5 py-1 text-[10px] text-accent-light hover:bg-surface-hover disabled:opacity-40">编辑信息</button></div>
              </section>

              <section className="rounded-2xl border border-border bg-white/90 p-5 shadow-sm">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><div><h2 className="text-sm font-bold">策略代码与回测参数</h2><p className="mt-1 text-xs text-accent-light">编辑器内容只是工作副本；只有保存为版本后才会进入回测与历史记录。</p></div>{dirty && <button type="button" onClick={() => { setCode(selectedVersion?.code || ""); setChangeNote(""); }} className="rounded-lg border border-border px-3 py-1.5 text-[11px] text-accent-light hover:bg-surface-hover">还原当前版本代码</button>}</div>
                <div className="grid gap-4 xl:grid-cols-[1.45fr_0.55fr]">
                  <div><div className="mb-2 flex items-center justify-between text-xs"><span className="font-semibold">Python 策略代码</span><span className="font-mono text-[10px] text-accent-light">Dovish Strategy API · 日频</span></div><textarea value={code} onChange={(event) => setCode(event.target.value)} disabled={backtestBusy || archived} spellCheck={false} className="h-[410px] w-full resize-y rounded-xl border border-stone-700 bg-[#1c1917] p-4 font-mono text-[12px] leading-5 text-stone-100 outline-none ring-amber-500/30 focus:ring-2 disabled:opacity-60" /></div>
                  <div className="rounded-xl border border-border bg-stone-50 p-4 text-xs leading-5 text-accent-light">
                    <h3 className="font-bold text-foreground">可用策略 API</h3>
                    <div className="mt-3 space-y-2">
                      <p><code className="text-amber-700">initialize / before_trading_start / handle_data / after_trading_end</code><br />完整日频生命周期；run_* 与同刻钩子按时间排序。</p>
                      <p><code className="text-amber-700">run_daily / run_weekly / run_monthly</code><br />周期内第 n 个交易日、负数倒数、HH:MM 与偏移时间。</p>
                      <p><code className="text-amber-700">set_option / set_order_cost / set_slippage</code><br />成交量参与率、佣金印花税与固定/比例滑点。</p>
                      <p><code className="text-amber-700">attribute_history / history / get_price</code><br />原始、前复权、后复权序列，并限制当前时点可见范围。</p>
                      <p><code className="text-amber-700">get_current_data / get_trade_days / get_industry</code><br />当前快照、交易日历与信号日申万历史行业。</p>
                      <p><code className="text-amber-700">order / order_value / order_target_percent</code><br />真实价格撮合，支持市价、日频限价、委托与成交查询。</p>
                    </div>
                    <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-[10px] text-amber-900">兼容 from jqdata import *、numpy/pandas 与 timedelta；其余导入、while、class、文件/网络与动态执行被禁用。</div>
                  </div>
                </div>

                <div className="mt-4 grid gap-3 rounded-xl border border-border bg-stone-50/70 p-3 sm:grid-cols-[minmax(0,1fr)_auto]">
                  <input value={changeNote} onChange={(event) => setChangeNote(event.target.value)} disabled={archived || savingVersion} maxLength={1000} placeholder={"版本说明（例如：调整动量窗口；保存后生成 V" + nextVersionNo + "）"} className="w-full rounded-xl border border-border bg-white px-3 py-2.5 text-sm outline-none focus:border-amber-400" />
                  <button type="button" onClick={() => { void saveVersion(); }} disabled={savingVersion || archived || !dirty || code.trim().length < 20} className="rounded-xl bg-stone-900 px-5 py-2.5 text-sm font-bold text-white hover:bg-stone-700 disabled:cursor-not-allowed disabled:opacity-35">{savingVersion ? "保存中…" : "保存为不可变版本 V" + nextVersionNo}</button>
                </div>

                <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7">
                  <label className="block text-xs text-accent-light">回测开始<input type="date" value={form.start_date} onChange={(event) => setForm((prev) => ({ ...prev, start_date: event.target.value }))} className="mt-1.5 w-full rounded-xl border border-border bg-background px-2 py-2.5 text-sm outline-none" /></label>
                  <label className="block text-xs text-accent-light">回测结束<input type="date" value={form.end_date} onChange={(event) => setForm((prev) => ({ ...prev, end_date: event.target.value }))} className="mt-1.5 w-full rounded-xl border border-border bg-background px-2 py-2.5 text-sm outline-none" /></label>
                  <label className="block text-xs text-accent-light">初始资金<input type="number" value={form.initial_capital} onChange={(event) => updateNumber("initial_capital", event.target.value)} className="mt-1.5 w-full rounded-xl border border-border bg-background px-3 py-2.5 font-mono text-sm outline-none" /></label>
                  <label className="block text-xs text-accent-light">佣金 bps<input type="number" value={form.commission_bps} onChange={(event) => updateNumber("commission_bps", event.target.value)} className="mt-1.5 w-full rounded-xl border border-border bg-background px-3 py-2.5 font-mono text-sm outline-none" /></label>
                  <label className="block text-xs text-accent-light">卖出印花税 bps<input type="number" value={form.stamp_duty_sell_bps} onChange={(event) => updateNumber("stamp_duty_sell_bps", event.target.value)} className="mt-1.5 w-full rounded-xl border border-border bg-background px-3 py-2.5 font-mono text-sm outline-none" /></label>
                  <label className="block text-xs text-accent-light">滑点 bps<input type="number" value={form.slippage_bps} onChange={(event) => updateNumber("slippage_bps", event.target.value)} className="mt-1.5 w-full rounded-xl border border-border bg-background px-3 py-2.5 font-mono text-sm outline-none" /></label>
                  <label className="block text-xs text-accent-light">无风险利率<input type="number" step="0.001" value={form.risk_free_rate} onChange={(event) => updateNumber("risk_free_rate", event.target.value)} className="mt-1.5 w-full rounded-xl border border-border bg-background px-3 py-2.5 font-mono text-sm outline-none" /></label>
                </div>
                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <button type="button" onClick={() => { void runBacktest(); }} disabled={backtestBusy || dirty || archived || !selectedVersion} className="rounded-xl bg-amber-600 px-5 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-amber-700 disabled:cursor-not-allowed disabled:opacity-40">{runningBacktest ? "⏳ 回测并保存中…" : runningRun ? "已重新接上运行中的回测" : dirty ? "请先保存新版本" : "▶ 运行 V" + (selectedVersion?.version_no ?? "?") + " 回测"}</button>
                  <span className="text-[11px] text-accent-light">基准：{form.benchmark_code} · 回测绑定 V{selectedVersion?.version_no ?? "?"}，不会读取编辑器里未保存的内容</span>
                  <div className="ml-auto flex gap-2">{!archived && <button type="button" onClick={() => { void archiveStrategy(); }} className="rounded-lg border border-border px-3 py-1.5 text-[11px] text-accent-light hover:bg-surface-hover">归档</button>}<button type="button" onClick={() => { void deleteStrategy(); }} disabled={backtestBusy || savingVersion} className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-[11px] font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-40">删除策略</button></div>
                </div>
                {backtestBusy && <div className="mt-4 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-xs text-sky-900"><div className="flex items-center justify-between gap-3"><b>{runningRun ? "回测记录 #" + runningRun.run_id + " · " + (runningRun.progress_message || "正在运行") : "正在创建回测任务并初始化策略…"}</b><span className="font-mono font-bold">{runningRun ? runningRun.progress_pct.toFixed(1) + "%" : "…"}</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-sky-100"><div className="h-full rounded-full bg-sky-500 transition-all duration-500" style={{ width: (runningRun?.progress_pct || 0) + "%" }} /></div><div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-sky-700"><span>当前模拟日期：{runningRun?.current_date || (runningRun?.progress_message || "等待引擎启动")}</span><span>{runningRun?.total_days ? runningRun.processed_days + " / " + runningRun.total_days + " 个交易日" : "正在读取交易日历"}</span></div></div>}
              </section>

              <div className="grid gap-4 lg:grid-cols-2">
                <section className="overflow-hidden rounded-2xl border border-border bg-white/90 shadow-sm">
                  <div className="flex items-center justify-between border-b border-border/70 px-4 py-3"><div><h2 className="text-sm font-bold">🕘 版本历史</h2><p className="mt-0.5 text-[10px] text-accent-light">点击某个版本可载入其原始代码</p></div><span className="text-[10px] text-accent-light">不可变</span></div>
                  <div className="max-h-80 divide-y divide-border/60 overflow-auto">
                    {versions.map((version) => {
                      const active = version.version_id === selectedVersion?.version_id;
                      return <button key={version.version_id} type="button" onClick={() => { void selectVersion(version.version_id); }} className={"block w-full px-4 py-3 text-left transition hover:bg-stone-50 " + (active ? "bg-amber-50/70" : "")}><div className="flex items-center justify-between gap-2"><div className="flex items-center gap-2"><span className="rounded bg-stone-900 px-2 py-0.5 font-mono text-[10px] font-bold text-white">V{version.version_no}</span><span className="text-xs font-semibold">{version.change_note || "未填写说明"}</span></div><span className="text-[10px] text-accent-light">{version.source === "agent" ? "Agent" : "手工"}</span></div><div className="mt-1 flex items-center justify-between text-[10px] text-accent-light"><span>{shortDate(version.created_at)}</span><span className="font-mono">{version.code_sha256.slice(0, 10)}…</span></div></button>;
                    })}
                  </div>
                </section>

                <section className="overflow-hidden rounded-2xl border border-border bg-white/90 shadow-sm">
                  <div className="flex items-center justify-between border-b border-border/70 px-4 py-3"><div><h2 className="text-sm font-bold">🗂 回测历史</h2><p className="mt-0.5 text-[10px] text-accent-light">每次运行都固定版本并保存完整结果</p></div><button type="button" onClick={() => { if (detail) void refreshRuns(detail.id); }} className="rounded-lg border border-border px-2 py-1 text-[10px] text-accent-light hover:bg-surface-hover">刷新</button></div>
                  <div className="max-h-80 divide-y divide-border/60 overflow-auto">
                    {runs.length === 0 ? <div className="px-4 py-10 text-center text-xs text-accent-light">还没有回测记录。先保存版本，再运行一次。</div> : runs.map((run) => {
                      const active = result?.run_id === run.run_id;
                      const statusStyle = run.status === "success" ? "bg-emerald-100 text-emerald-700" : run.status === "failed" ? "bg-rose-100 text-rose-700" : "bg-sky-100 text-sky-700";
                      return <button key={run.run_id} type="button" onClick={() => { void openRun(run.run_id); }} disabled={openingRunId === run.run_id} className={"block w-full px-4 py-3 text-left transition hover:bg-stone-50 disabled:opacity-60 " + (active ? "bg-amber-50/70" : "")}>
                        <div className="flex items-center justify-between gap-2"><div className="flex items-center gap-2"><span className="font-mono text-xs font-bold">#{run.run_id}</span><span className="rounded bg-stone-900 px-1.5 py-0.5 font-mono text-[9px] font-bold text-white">V{run.version_no ?? "?"}</span><span className={"rounded px-1.5 py-0.5 text-[9px] font-bold " + statusStyle}>{run.status === "success" ? "成功" : run.status === "failed" ? "失败" : "执行中"}</span></div><span className="text-[10px] text-accent-light">{durationLabel(run.duration_ms)}</span></div>
                        <div className="mt-1 flex items-center justify-between text-[10px] text-accent-light"><span>{run.start_date} → {run.end_date}</span><span>{shortDate(run.created_at)}</span></div>
                        {run.status === "running" && <div className="mt-2 rounded-lg bg-sky-50 p-2 text-[10px] text-sky-800"><div className="flex items-center justify-between"><span>{run.current_date ? "已测到 " + run.current_date : (run.progress_message || "正在初始化")}</span><span className="font-mono font-bold">{run.progress_pct.toFixed(1)}%</span></div><div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-sky-100"><div className="h-full rounded-full bg-sky-500 transition-all duration-500" style={{ width: run.progress_pct + "%" }} /></div><div className="mt-1 text-right">{run.total_days ? run.processed_days + " / " + run.total_days + " 个交易日" : "读取交易日历中"}</div></div>}
                        {run.status === "success" && run.metrics && <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 font-mono text-[10px]"><span className={Number(run.metrics.cumulative_return_pct || 0) >= 0 ? "text-rose-600" : "text-emerald-600"}>收益 {Number(run.metrics.cumulative_return_pct || 0).toFixed(2)}%</span><span>回撤 {Number(run.metrics.max_drawdown_pct || 0).toFixed(2)}%</span><span>夏普 {run.metrics.sharpe_ratio == null ? "—" : Number(run.metrics.sharpe_ratio).toFixed(3)}</span><span>{run.metrics.trade_count ?? 0} 笔交易</span></div>}
                        {run.status === "failed" && <div className="mt-1 line-clamp-2 text-[10px] text-rose-600">{run.error_message || "策略执行失败"}</div>}
                      </button>;
                    })}
                  </div>
                </section>
              </div>
            </>
          )}

          {openingRunId != null && <section className="rounded-2xl border border-border bg-white/80 p-5 text-center text-xs text-accent-light">正在从 PostgreSQL 恢复回测记录 #{openingRunId}…</section>}
          {result && <section className="space-y-3"><div className="flex items-end justify-between"><div><h2 className="text-base font-bold">当前查看的回测</h2><p className="mt-1 text-xs text-accent-light">这是历史快照，不会随代码或参数编辑而变化。</p></div></div><BacktestResultPanel result={result} /></section>}
        </main>
      </div>

      {showEdit && detail && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/50 p-4 backdrop-blur-sm">
          <div className="w-full max-w-xl rounded-2xl border border-border bg-white p-5 shadow-2xl">
            <div className="flex items-start justify-between"><div><h2 className="text-lg font-bold">编辑策略信息</h2><p className="mt-1 text-xs text-accent-light">这里只修改策略库元数据，不会改变任何不可变代码版本。</p></div><button type="button" onClick={() => setShowEdit(false)} disabled={savingMeta} className="rounded-lg px-2 py-1 text-lg text-accent-light hover:bg-stone-100">×</button></div>
            {error && <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">❌ {error}</div>}
            <div className="mt-4 space-y-3">
              <label className="block text-xs text-accent-light">策略名称<input autoFocus value={editName} onChange={(event) => setEditName(event.target.value)} maxLength={120} className="mt-1.5 w-full rounded-xl border border-border px-3 py-2.5 text-sm text-foreground outline-none focus:border-amber-400" /></label>
              <label className="block text-xs text-accent-light">标签（逗号分隔）<input value={editTags} onChange={(event) => setEditTags(event.target.value)} className="mt-1.5 w-full rounded-xl border border-border px-3 py-2.5 text-sm text-foreground outline-none focus:border-amber-400" /></label>
              <label className="block text-xs text-accent-light">策略说明<textarea value={editDescription} onChange={(event) => setEditDescription(event.target.value)} rows={4} className="mt-1.5 w-full resize-y rounded-xl border border-border px-3 py-2.5 text-sm text-foreground outline-none focus:border-amber-400" /></label>
            </div>
            <div className="mt-4 flex justify-end gap-2"><button type="button" onClick={() => setShowEdit(false)} disabled={savingMeta} className="rounded-xl border border-border px-4 py-2 text-sm text-accent-light hover:bg-stone-50">取消</button><button type="button" onClick={() => { void saveMetadata(); }} disabled={savingMeta || !editName.trim()} className="rounded-xl bg-stone-900 px-5 py-2 text-sm font-bold text-white hover:bg-stone-700 disabled:cursor-not-allowed disabled:opacity-40">{savingMeta ? "保存中…" : "保存策略信息"}</button></div>
          </div>
        </div>
      )}

      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/50 p-4 backdrop-blur-sm">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-auto rounded-2xl border border-border bg-white p-5 shadow-2xl">
            <div className="flex items-start justify-between"><div><h2 className="text-lg font-bold">新建策略</h2><p className="mt-1 text-xs text-accent-light">创建策略的同时会保存不可变的 V1，随后可以继续修改并生成 V2。</p></div><button type="button" onClick={() => setShowCreate(false)} disabled={creating} className="rounded-lg px-2 py-1 text-lg text-accent-light hover:bg-stone-100">×</button></div>
            {error && <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">❌ {error}</div>}
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className="text-xs text-accent-light">策略名称<input autoFocus value={newName} onChange={(event) => setNewName(event.target.value)} maxLength={120} placeholder="例如：二十日动量轮动" className="mt-1.5 w-full rounded-xl border border-border px-3 py-2.5 text-sm text-foreground outline-none focus:border-amber-400" /></label>
              <label className="text-xs text-accent-light">标签（逗号分隔）<input value={newTags} onChange={(event) => setNewTags(event.target.value)} placeholder="动量, 周频, 沪深300" className="mt-1.5 w-full rounded-xl border border-border px-3 py-2.5 text-sm text-foreground outline-none focus:border-amber-400" /></label>
              <label className="text-xs text-accent-light sm:col-span-2">策略说明<textarea value={newDescription} onChange={(event) => setNewDescription(event.target.value)} rows={2} placeholder="研究假设、适用市场环境与主要风险" className="mt-1.5 w-full resize-y rounded-xl border border-border px-3 py-2.5 text-sm text-foreground outline-none focus:border-amber-400" /></label>
              <label className="text-xs text-accent-light sm:col-span-2">初始策略代码<textarea value={newCode} onChange={(event) => setNewCode(event.target.value)} spellCheck={false} className="mt-1.5 h-72 w-full resize-y rounded-xl border border-stone-700 bg-[#1c1917] p-4 font-mono text-xs leading-5 text-stone-100 outline-none ring-amber-500/30 focus:ring-2" /></label>
            </div>
            <div className="mt-4 flex justify-end gap-2"><button type="button" onClick={() => setShowCreate(false)} disabled={creating} className="rounded-xl border border-border px-4 py-2 text-sm text-accent-light hover:bg-stone-50">取消</button><button type="button" onClick={() => { void createStrategy(); }} disabled={creating || !newName.trim() || newCode.trim().length < 20} className="rounded-xl bg-amber-600 px-5 py-2 text-sm font-bold text-white hover:bg-amber-700 disabled:cursor-not-allowed disabled:opacity-40">{creating ? "创建中…" : "创建策略并保存 V1"}</button></div>
          </div>
        </div>
      )}
    </div>
  );
}
