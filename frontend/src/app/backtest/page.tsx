"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import { getApiUrl } from "@/lib/get-api-url";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });
const API = getApiUrl();

type StockScope = "" | "per_industry" | "across_selected";

interface BacktestForm {
  n: number;
  m: number;
  p: number;
  stock_scope: StockScope;
  start_date: string;
  end_date: string;
  initial_capital: number;
  commission_bps: number;
  stamp_duty_sell_bps: number;
  slippage_bps: number;
  risk_free_rate: number;
}

interface Metrics {
  observations: number;
  cumulative_return_pct: number | null;
  annualized_return_pct: number | null;
  annualized_volatility_pct: number | null;
  max_drawdown_pct: number;
  max_drawdown_underwater_observations: number;
  sharpe_ratio: number | null;
  sortino_ratio: number | null;
  calmar_ratio: number | null;
  weekly_win_rate_pct: number | null;
  best_week_return_pct: number | null;
  worst_week_return_pct: number | null;
  weekly_observations: number;
  trade_count: number;
  rebalance_count: number;
  turnover_total_pct: number;
  average_rebalance_turnover_pct: number | null;
  excess_cumulative_return_pct: number | null;
  benchmark: Metrics | null;
}

interface EquityPoint {
  date: string;
  equity: number;
  cash: number;
  holdings_value: number;
  benchmark_equity: number | null;
}

interface TradeRow {
  date: string;
  ts_code: string;
  name: string;
  industry: string;
  side: "BUY" | "SELL";
  price: number;
  quantity: number;
  amount: number;
  cost: number;
  reason: string;
}

interface IndustrySignal {
  name: string;
  return: number;
  return_pct: number;
}

interface RebalanceRow {
  signal_date: string;
  execution_date: string;
  lookback_base_date: string;
  selected_industries: IndustrySignal[];
  selected_codes: string[];
  target_holdings: string[];
  frozen_codes: string[];
  investable_value: number;
}

interface OpenPosition {
  ts_code: string;
  name: string;
  industry: string;
  units: number;
  last_mark: number;
}

interface BacktestResult {
  status: string;
  strategy: string;
  request: Record<string, unknown>;
  industry_standard: string;
  data_start: string;
  data_end: string;
  backtest_start: string;
  backtest_end: string;
  rebalance_count: number;
  metrics: Metrics;
  equity_curve: EquityPoint[];
  trades: TradeRow[];
  rebalances: RebalanceRow[];
  open_positions: OpenPosition[];
  assumptions: string[];
}

const DEFAULT_FORM: BacktestForm = {
  n: 60,
  m: 2,
  p: 3,
  stock_scope: "",
  start_date: "2025-12-30",
  end_date: "2026-12-30",
  initial_capital: 1_000_000,
  commission_bps: 3,
  stamp_duty_sell_bps: 5,
  slippage_bps: 5,
  risk_free_rate: 0,
};

const fmt = (value: number | null | undefined, digits = 2, suffix = "") => value == null ? "—" : `${value.toFixed(digits)}${suffix}`;
const fmtMoney = (value: number | null | undefined) => value == null ? "—" : `¥${value.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}`;
const colorByReturn = (value: number | null | undefined) => value == null ? "text-accent-light" : value >= 0 ? "text-rose-500" : "text-emerald-600";

function drawdownSeries(values: (number | null)[]): (number | null)[] {
  let peak = -Infinity;
  return values.map(value => {
    if (value == null) return null;
    peak = Math.max(peak, value);
    return peak > 0 ? Number(((value / peak - 1) * 100).toFixed(3)) : 0;
  });
}

function csvCell(value: unknown): string {
  return `"${String(value ?? "").replace(/"/g, '""')}"`;
}

function downloadCsv(filename: string, rows: unknown[][]): void {
  const content = "\ufeff" + rows.map(row => row.map(csvCell).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8;" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function equityChartOption(result: BacktestResult) {
  const dates = result.equity_curve.map(item => item.date);
  return {
    animation: false,
    tooltip: {
      trigger: "axis",
      valueFormatter: (value: number) => fmtMoney(value),
    },
    legend: { top: 4, data: ["策略净值", `${result.request.benchmark_code || "932535.CSI"} 基准`], textStyle: { color: "#78716c", fontSize: 11 } },
    grid: { left: 72, right: 24, top: 42, bottom: 42 },
    xAxis: { type: "category", data: dates, boundaryGap: false, axisLabel: { color: "#a8a29e", fontSize: 10 }, axisLine: { lineStyle: { color: "#e4e4e7" } } },
    yAxis: { type: "value", scale: true, axisLabel: { color: "#a8a29e", fontSize: 10, formatter: (value: number) => `${(value / 10000).toFixed(0)}万` }, splitLine: { lineStyle: { color: "#f1f0ef" } } },
    series: [
      { name: "策略净值", type: "line", data: result.equity_curve.map(item => item.equity), showSymbol: false, smooth: false, lineStyle: { color: "#2563eb", width: 2 }, areaStyle: { color: "rgba(37,99,235,0.08)" } },
      { name: `${result.request.benchmark_code || "932535.CSI"} 基准`, type: "line", data: result.equity_curve.map(item => item.benchmark_equity), showSymbol: false, smooth: false, connectNulls: true, lineStyle: { color: "#a8a29e", width: 1.5, type: "dashed" } },
    ],
  };
}

function drawdownChartOption(result: BacktestResult) {
  return {
    animation: false,
    tooltip: { trigger: "axis", valueFormatter: (value: number | null) => value == null ? "—" : `${Number(value).toFixed(2)}%` },
    legend: { top: 4, data: ["策略回撤", "基准回撤"], textStyle: { color: "#78716c", fontSize: 11 } },
    grid: { left: 56, right: 24, top: 42, bottom: 38 },
    xAxis: { type: "category", data: result.equity_curve.map(item => item.date), boundaryGap: false, axisLabel: { color: "#a8a29e", fontSize: 10 }, axisLine: { lineStyle: { color: "#e4e4e7" } } },
    yAxis: { type: "value", max: 0, axisLabel: { color: "#a8a29e", fontSize: 10, formatter: "{value}%" }, splitLine: { lineStyle: { color: "#f1f0ef" } } },
    series: [
      { name: "策略回撤", type: "line", data: drawdownSeries(result.equity_curve.map(item => item.equity)), showSymbol: false, lineStyle: { color: "#ef4444", width: 1.5 }, areaStyle: { color: "rgba(239,68,68,0.13)" } },
      { name: "基准回撤", type: "line", data: drawdownSeries(result.equity_curve.map(item => item.benchmark_equity)), showSymbol: false, connectNulls: true, lineStyle: { color: "#a8a29e", width: 1.3, type: "dashed" } },
    ],
  };
}

export default function BacktestPage() {
  const [form, setForm] = useState<BacktestForm>(DEFAULT_FORM);
  const [result, setResult] = useState<BacktestResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const updateNumber = (key: keyof BacktestForm, value: string) => {
    setForm(prev => ({ ...prev, [key]: Number(value) }));
  };

  const run = async () => {
    if (!form.stock_scope) {
      setError("必须先确认 p 的口径：每个行业各选 p 只，还是入选行业合计选 p 只");
      return;
    }
    if (!(form.start_date < form.end_date)) {
      setError("开始日期必须早于结束日期");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/backtests/runs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...form, strategy: "industry_drop_reversal", benchmark_code: "932535.CSI", exclude_st: true }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : `HTTP ${response.status}`);
      setResult(payload as BacktestResult);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "回测失败");
    } finally {
      setLoading(false);
    }
  };

  const exportSummary = () => {
    if (!result) return;
    const m = result.metrics;
    downloadCsv(`backtest-summary-${result.backtest_end}.csv`, [
      ["策略", "n", "m", "p", "选股口径", "开始", "结束", "累计收益%", "年化收益%", "年化波动%", "最大回撤%", "夏普", "Sortino", "Calmar", "周胜率%", "最差单周%", "超额收益%", "交易笔数", "总换手%"],
      [result.strategy, result.request.n, result.request.m, result.request.p, result.request.stock_scope, result.backtest_start, result.backtest_end, m.cumulative_return_pct, m.annualized_return_pct, m.annualized_volatility_pct, m.max_drawdown_pct, m.sharpe_ratio, m.sortino_ratio, m.calmar_ratio, m.weekly_win_rate_pct, m.worst_week_return_pct, m.excess_cumulative_return_pct, m.trade_count, m.turnover_total_pct],
    ]);
  };

  const exportTrades = () => {
    if (!result) return;
    downloadCsv(`backtest-trades-${result.backtest_end}.csv`, [
      ["日期", "代码", "名称", "行业", "方向", "复权价格", "份额", "金额", "费用", "原因"],
      ...result.trades.map(item => [item.date, item.ts_code, item.name, item.industry, item.side === "BUY" ? "买入" : "卖出", item.price, item.quantity, item.amount, item.cost, item.reason]),
    ]);
  };

  return (
    <div className="space-y-5 fade-in">
      <section className="rounded-3xl border border-white/10 bg-gradient-to-br from-[#261b12] via-[#3d2b1d] to-[#1f2937] p-6 text-white shadow-[0_24px_70px_rgba(38,27,18,0.22)] sm:p-7">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <div className="text-[10px] font-bold tracking-[0.28em] text-amber-200/70">BACKTEST RESEARCH LAB</div>
            <h1 className="mt-2 text-2xl font-bold">🧪 回测研究</h1>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-amber-50/70">行业跌幅反转策略 · 复权总回报 · 周度信号 · 次日开盘调仓。回测由确定性引擎执行，模型只负责以后解析和汇报。</p>
          </div>
          <span className="w-fit rounded-full border border-amber-200/20 bg-amber-300/10 px-3 py-1 text-xs text-amber-100">单组引擎 v1</span>
        </div>
      </section>

      <section className="rounded-2xl border border-border bg-white/90 p-5 shadow-sm">
        <div className="mb-4 flex items-center justify-between">
          <div><h2 className="text-sm font-bold">参数配置</h2><p className="mt-1 text-xs text-accent-light">行业分类复用 CANSLIM G：当前 Tushare stock_basic.industry 快照，行业内等权。</p></div>
          <span className="rounded-full bg-stone-100 px-2.5 py-1 text-[11px] text-stone-600">A 股全市场 · 剔除 ST</span>
        </div>
        <fieldset disabled={loading} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7">
            {([['n', '观察窗口 n', '交易日', 5, 250], ['m', '最差行业数 m', '个行业', 1, 100], ['p', '选股数 p', '只', 1, 50]] as const).map(([key, label, unit, min, max]) => (
              <label key={key} className="block text-xs text-accent-light">{label}<div className="mt-1.5 flex items-center rounded-xl border border-border bg-background px-3"><input type="number" min={min} max={max} value={form[key]} onChange={e => updateNumber(key, e.target.value)} className="w-full bg-transparent py-2.5 font-mono text-sm text-foreground outline-none" /><span className="ml-1 shrink-0 whitespace-nowrap text-[10px]">{unit}</span></div></label>
            ))}
            <label className="block text-xs text-accent-light">回测开始<input type="date" value={form.start_date} onChange={e => setForm(prev => ({ ...prev, start_date: e.target.value }))} className="mt-1.5 w-full rounded-xl border border-border bg-background px-3 py-2.5 text-sm outline-none" /></label>
            <label className="block text-xs text-accent-light">回测结束<input type="date" value={form.end_date} onChange={e => setForm(prev => ({ ...prev, end_date: e.target.value }))} className="mt-1.5 w-full rounded-xl border border-border bg-background px-2 py-2.5 text-sm outline-none" /></label>
          </div>

          <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3">
            <div className="text-xs font-semibold text-amber-900">必须先确认选股口径</div>
            <div className="mt-2 grid gap-2 md:grid-cols-2">
              <label className={`flex cursor-pointer items-start gap-2 rounded-lg border p-2.5 text-xs ${form.stock_scope === "per_industry" ? "border-amber-400 bg-white" : "border-amber-200/80 bg-white/50"}`}>
                <input type="radio" name="scope" checked={form.stock_scope === "per_industry"} onChange={() => setForm(prev => ({ ...prev, stock_scope: "per_industry" }))} className="mt-0.5" />
                <span><b>每个行业各选 p 只</b><small className="mt-1 block text-accent-light">m=2,p=3 时最多 6 只；行业分散更均匀。</small></span>
              </label>
              <label className={`flex cursor-pointer items-start gap-2 rounded-lg border p-2.5 text-xs ${form.stock_scope === "across_selected" ? "border-amber-400 bg-white" : "border-amber-200/80 bg-white/50"}`}>
                <input type="radio" name="scope" checked={form.stock_scope === "across_selected"} onChange={() => setForm(prev => ({ ...prev, stock_scope: "across_selected" }))} className="mt-0.5" />
                <span><b>入选行业合计选 p 只</b><small className="mt-1 block text-accent-light">m=2,p=3 时合计 3 只，全部在入选行业内按跌幅排序。</small></span>
              </label>
            </div>
            {!form.stock_scope && <div className="mt-2 text-[11px] text-amber-800">未选择口径，不能开始回测——这就是 Agent 未来的歧义断点。</div>}
          </div>

          <details className="rounded-xl border border-border bg-stone-50/60 p-3 text-xs">
            <summary className="cursor-pointer font-medium text-foreground">高级参数：资金、交易成本与无风险利率</summary>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <label>初始资金<input type="number" value={form.initial_capital} onChange={e => updateNumber("initial_capital", e.target.value)} className="mt-1 w-full rounded-lg border border-border bg-white px-2.5 py-2 font-mono outline-none" /></label>
              <label>佣金 bps<input type="number" value={form.commission_bps} onChange={e => updateNumber("commission_bps", e.target.value)} className="mt-1 w-full rounded-lg border border-border bg-white px-2.5 py-2 font-mono outline-none" /></label>
              <label>卖出印花税 bps<input type="number" value={form.stamp_duty_sell_bps} onChange={e => updateNumber("stamp_duty_sell_bps", e.target.value)} className="mt-1 w-full rounded-lg border border-border bg-white px-2.5 py-2 font-mono outline-none" /></label>
              <label>滑点 bps<input type="number" value={form.slippage_bps} onChange={e => updateNumber("slippage_bps", e.target.value)} className="mt-1 w-full rounded-lg border border-border bg-white px-2.5 py-2 font-mono outline-none" /></label>
              <label>无风险利率（小数）<input type="number" step="0.001" value={form.risk_free_rate} onChange={e => updateNumber("risk_free_rate", e.target.value)} className="mt-1 w-full rounded-lg border border-border bg-white px-2.5 py-2 font-mono outline-none" /></label>
            </div>
          </details>

          <div className="flex flex-wrap items-center gap-3">
            <button type="button" onClick={() => { void run(); }} disabled={loading || !form.stock_scope} className="rounded-xl bg-amber-600 px-5 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-amber-700 disabled:cursor-not-allowed disabled:opacity-40">{loading ? "⏳ 回测计算中…" : "▶ 开始回测"}</button>
            <button type="button" onClick={() => { setForm(DEFAULT_FORM); setResult(null); setError(""); }} disabled={loading} className="rounded-xl border border-border bg-surface px-4 py-2.5 text-sm text-accent-light hover:bg-surface-hover disabled:opacity-40">重置</button>
            <span className="text-[11px] text-accent-light">单组同步计算通常需要数十秒；参数网格和异步任务将在下一阶段加入。</span>
          </div>
        </fieldset>
        {error && <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">❌ {error}</div>}
      </section>

      {loading && <section className="rounded-2xl border border-sky-200 bg-sky-50 p-5 text-sm text-sky-800"><div className="flex items-center gap-3"><span className="inline-block h-5 w-5 animate-spin rounded-full border-2 border-sky-500 border-t-transparent" /><div><b>正在执行确定性回测</b><p className="mt-1 text-xs text-sky-700/80">读取复权行情 → 计算 60 日行业等权收益 → 筛选最差行业和个股 → 模拟每周调仓、费用与净值。</p></div></div></section>}

      {result && (
        <>
          <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            {[
              { label: "累计收益", value: fmt(result.metrics.cumulative_return_pct, 2, "%"), color: colorByReturn(result.metrics.cumulative_return_pct) },
              { label: "年化收益", value: fmt(result.metrics.annualized_return_pct, 2, "%"), color: colorByReturn(result.metrics.annualized_return_pct) },
              { label: "最大回撤", value: fmt(result.metrics.max_drawdown_pct, 2, "%"), color: "text-emerald-600" },
              { label: "夏普比率", value: fmt(result.metrics.sharpe_ratio, 3), color: "text-foreground" },
              { label: "Sortino", value: fmt(result.metrics.sortino_ratio, 3), color: "text-foreground" },
              { label: "Calmar", value: fmt(result.metrics.calmar_ratio, 3), color: "text-foreground" },
            ].map(item => <div key={item.label} className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><div className="text-xs text-accent-light">{item.label}</div><div className={`mt-2 font-mono text-2xl font-bold ${item.color}`}>{item.value}</div></div>)}
          </section>

          <section className="flex flex-wrap items-center gap-2 rounded-2xl border border-border bg-white/80 px-4 py-3 text-xs text-accent-light">
            <span className="font-medium text-foreground">n={String(result.request.n)} · m={String(result.request.m)} · p={String(result.request.p)} · {result.request.stock_scope === "per_industry" ? "每行业各 p 只" : "入选行业合计 p 只"}</span>
            <span>·</span><span>{result.backtest_start} → {result.backtest_end}</span><span>·</span><span>{result.rebalance_count} 次调仓 / {result.metrics.trade_count} 笔交易</span>
            <span className="ml-auto flex gap-2"><button onClick={exportSummary} className="rounded-lg border border-border bg-surface px-3 py-1.5 hover:bg-surface-hover">⬇ 汇总 CSV</button><button onClick={exportTrades} className="rounded-lg border border-border bg-surface px-3 py-1.5 hover:bg-surface-hover">⬇ 交易 CSV</button></span>
          </section>

          <section className="grid gap-4 xl:grid-cols-[1.35fr_0.65fr]">
            <div className="space-y-4">
              <div className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><div className="mb-2 flex items-center justify-between"><h2 className="text-sm font-bold">📈 策略净值 vs 基准</h2><span className="text-[11px] text-accent-light">基准：{String(result.request.benchmark_code)}</span></div><ReactECharts option={equityChartOption(result)} style={{ height: 300 }} /></div>
              <div className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><div className="mb-2 flex items-center justify-between"><h2 className="text-sm font-bold">📉 回撤曲线</h2><span className="text-[11px] text-accent-light">最长水下 {result.metrics.max_drawdown_underwater_observations} 个交易日</span></div><ReactECharts option={drawdownChartOption(result)} style={{ height: 210 }} /></div>
            </div>
            <div className="space-y-3 rounded-2xl border border-border bg-white/90 p-4 shadow-sm">
              <h2 className="text-sm font-bold">📊 绩效明细</h2>
              {[
                ["年化波动率", fmt(result.metrics.annualized_volatility_pct, 2, "%")], ["周胜率", fmt(result.metrics.weekly_win_rate_pct, 2, "%")], ["最差单周", fmt(result.metrics.worst_week_return_pct, 2, "%")], ["最好单周", fmt(result.metrics.best_week_return_pct, 2, "%")], ["相对累计超额", fmt(result.metrics.excess_cumulative_return_pct, 2, "%")], ["平均每次调仓换手", fmt(result.metrics.average_rebalance_turnover_pct, 1, "%")], ["总换手", fmt(result.metrics.turnover_total_pct, 1, "%")], ["基准累计收益", fmt(result.metrics.benchmark?.cumulative_return_pct, 2, "%")], ["基准最大回撤", fmt(result.metrics.benchmark?.max_drawdown_pct, 2, "%")], ["基准夏普", fmt(result.metrics.benchmark?.sharpe_ratio, 3)], ["最终权益", fmtMoney(result.equity_curve.at(-1)?.equity)], ["期末现金", fmtMoney(result.equity_curve.at(-1)?.cash)],
              ].map(([label, value]) => <div key={label} className="flex items-center justify-between border-b border-border/60 pb-2 text-xs last:border-0"><span className="text-accent-light">{label}</span><span className="font-mono font-semibold text-foreground">{value}</span></div>)}
              <div className="rounded-xl bg-amber-50 p-3 text-[11px] leading-5 text-amber-900"><b>口径提示</b><p className="mt-1">行业分类为当前 Tushare 快照回填历史，存在分类漂移；使用后复权价格单位分数份额，暂未模拟整手及涨跌停成交限制。</p></div>
            </div>
          </section>

          <section className="overflow-hidden rounded-2xl border border-border bg-white/90 shadow-sm">
            <div className="flex items-center justify-between border-b border-border/70 px-4 py-3"><h2 className="text-sm font-bold">🔁 周度调仓记录</h2><span className="text-[11px] text-accent-light">信号日收盘计算 → 次一交易日开盘执行</span></div>
            <div className="max-h-80 overflow-auto"><table className="w-full min-w-[900px] text-left text-xs"><thead className="sticky top-0 bg-stone-50 text-[11px] text-accent-light"><tr><th className="px-4 py-2.5">信号日</th><th className="px-3 py-2.5">执行日</th><th className="px-3 py-2.5">最差行业</th><th className="px-3 py-2.5">入选股票</th><th className="px-3 py-2.5 text-right">可投资金</th><th className="px-4 py-2.5">停牌冻结</th></tr></thead><tbody className="divide-y divide-border/60">{result.rebalances.map(item => <tr key={item.execution_date} className="hover:bg-stone-50/60"><td className="px-4 py-2.5 font-mono text-[11px]">{item.signal_date}</td><td className="px-3 py-2.5 font-mono text-[11px] font-semibold">{item.execution_date}</td><td className="px-3 py-2.5">{item.selected_industries.map(ind => <span key={ind.name} className="mr-1 inline-block rounded bg-rose-50 px-1.5 py-0.5 text-[10px] text-rose-700">{ind.name} {ind.return_pct.toFixed(1)}%</span>)}</td><td className="px-3 py-2.5 font-mono text-[10px]">{item.selected_codes.map(code => code.split(".")[0]).join(" · ")}</td><td className="px-3 py-2.5 text-right font-mono text-[11px]">{fmtMoney(item.investable_value)}</td><td className="px-4 py-2.5 text-[10px] text-accent-light">{item.frozen_codes.join(", ") || "—"}</td></tr>)}</tbody></table></div>
          </section>

          <section className="overflow-hidden rounded-2xl border border-border bg-white/90 shadow-sm">
            <div className="flex items-center justify-between border-b border-border/70 px-4 py-3"><h2 className="text-sm font-bold">🧾 交易明细</h2><span className="text-[11px] text-accent-light">共 {result.trades.length} 笔 · 复权价格单位</span></div>
            <div className="max-h-[460px] overflow-auto"><table className="w-full min-w-[900px] text-left text-xs"><thead className="sticky top-0 bg-stone-50 text-[11px] text-accent-light"><tr><th className="px-4 py-2.5">日期</th><th className="px-3 py-2.5">股票</th><th className="px-3 py-2.5">行业</th><th className="px-3 py-2.5">方向</th><th className="px-3 py-2.5 text-right">价格</th><th className="px-3 py-2.5 text-right">份额</th><th className="px-3 py-2.5 text-right">金额</th><th className="px-4 py-2.5 text-right">费用</th></tr></thead><tbody className="divide-y divide-border/60">{result.trades.map((item, i) => <tr key={`${item.date}-${item.ts_code}-${item.side}-${i}`} className="hover:bg-stone-50/60"><td className="px-4 py-2 font-mono text-[11px]">{item.date}</td><td className="px-3 py-2"><b>{item.name}</b> <span className="font-mono text-[10px] text-accent-light">{item.ts_code}</span></td><td className="px-3 py-2 text-[11px] text-accent-light">{item.industry}</td><td className="px-3 py-2"><span className={`rounded-md px-2 py-0.5 text-[10px] font-semibold ${item.side === "BUY" ? "bg-rose-50 text-rose-600" : "bg-emerald-50 text-emerald-700"}`}>{item.side === "BUY" ? "买入" : "卖出"}</span></td><td className="px-3 py-2 text-right font-mono">{item.price.toFixed(4)}</td><td className="px-3 py-2 text-right font-mono text-[11px]">{item.quantity.toFixed(2)}</td><td className="px-3 py-2 text-right font-mono">{fmtMoney(item.amount)}</td><td className="px-4 py-2 text-right font-mono text-[11px]">{fmtMoney(item.cost)}</td></tr>)}</tbody></table></div>
          </section>

          <section className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><h2 className="text-sm font-bold">📦 期末持仓（{result.open_positions.length}）</h2><div className="mt-3 overflow-hidden rounded-xl border border-border/70"><table className="w-full text-left text-xs"><thead className="bg-stone-50 text-[11px] text-accent-light"><tr><th className="px-3 py-2">股票</th><th className="px-3 py-2">行业</th><th className="px-3 py-2 text-right">复权份额</th><th className="px-3 py-2 text-right">最新标记价</th></tr></thead><tbody className="divide-y divide-border/60">{result.open_positions.map(item => <tr key={item.ts_code}><td className="px-3 py-2"><b>{item.name}</b> <span className="font-mono text-[10px] text-accent-light">{item.ts_code}</span></td><td className="px-3 py-2 text-[11px] text-accent-light">{item.industry}</td><td className="px-3 py-2 text-right font-mono text-[11px]">{item.units.toFixed(2)}</td><td className="px-3 py-2 text-right font-mono text-[11px]">{item.last_mark.toFixed(4)}</td></tr>)}</tbody></table></div></div>
            <div className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><h2 className="text-sm font-bold">📋 引擎假设与边界</h2><ul className="mt-3 space-y-2 text-xs leading-5 text-accent-light">{result.assumptions.map(item => <li key={item} className="flex gap-2"><span className="text-amber-500">•</span><span>{item}</span></li>)}</ul></div>
          </section>
        </>
      )}
    </div>
  );
}
