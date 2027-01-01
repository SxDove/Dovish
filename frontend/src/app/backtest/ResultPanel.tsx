"use client";

import dynamic from "next/dynamic";
import type { BacktestResult } from "./types";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });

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
  const benchmark = String(result.request.benchmark_code || "932535.CSI");
  return {
    animation: false,
    tooltip: { trigger: "axis", valueFormatter: (value: number) => fmtMoney(value) },
    legend: { top: 4, data: ["策略净值", `${benchmark} 基准`], textStyle: { color: "#78716c", fontSize: 11 } },
    grid: { left: 72, right: 24, top: 42, bottom: 42 },
    xAxis: { type: "category", data: result.equity_curve.map(item => item.date), boundaryGap: false, axisLabel: { color: "#a8a29e", fontSize: 10 }, axisLine: { lineStyle: { color: "#e4e4e7" } } },
    yAxis: { type: "value", scale: true, axisLabel: { color: "#a8a29e", fontSize: 10, formatter: (value: number) => `${(value / 10000).toFixed(0)}万` }, splitLine: { lineStyle: { color: "#f1f0ef" } } },
    series: [
      { name: "策略净值", type: "line", data: result.equity_curve.map(item => item.equity), showSymbol: false, smooth: false, lineStyle: { color: "#2563eb", width: 2 }, areaStyle: { color: "rgba(37,99,235,0.08)" } },
      { name: `${benchmark} 基准`, type: "line", data: result.equity_curve.map(item => item.benchmark_equity), showSymbol: false, smooth: false, connectNulls: true, lineStyle: { color: "#a8a29e", width: 1.5, type: "dashed" } },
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

export default function BacktestResultPanel({ result }: { result: BacktestResult }) {
  const m = result.metrics;

  const exportSummary = () => {
    downloadCsv(`backtest-summary-${result.backtest_end}.csv`, [
      ["策略", "版本", "回测记录", "开始", "结束", "累计收益%", "年化收益%", "年化波动%", "最大回撤%", "最大回撤天数", "夏普", "Sortino", "Calmar", "日胜率%", "日盈亏比", "Alpha年化%", "Beta", "周胜率%", "最差单周%", "几何超额收益%", "交易笔数", "委托笔数", "拒单笔数", "总换手%", "年化换手倍"],
      [result.strategy_name || "自定义策略", result.version_no ? `V${result.version_no}` : "", result.run_id ?? "", result.backtest_start, result.backtest_end, m.cumulative_return_pct, m.annualized_return_pct, m.annualized_volatility_pct, m.max_drawdown_pct, m.max_drawdown_duration_observations ?? "", m.sharpe_ratio, m.sortino_ratio, m.calmar_ratio, m.daily_win_rate_pct ?? "", m.daily_profit_loss_ratio ?? "", m.alpha_annual_pct ?? "", m.beta ?? "", m.weekly_win_rate_pct, m.worst_week_return_pct, m.excess_cumulative_return_pct, m.trade_count, m.order_count ?? "", m.rejected_order_count ?? "", m.turnover_total_pct ?? "", m.turnover_annual_x ?? ""],
    ]);
  };

  const exportTrades = () => {
    downloadCsv(`backtest-trades-${result.backtest_end}.csv`, [
      ["日期", "代码", "名称", "行业", "方向", "成交价", "股数", "成交金额", "佣金", "印花税", "费用", "平仓盈亏", "原因"],
      ...result.trades.map(item => [item.date, item.ts_code, item.name || item.ts_code, item.industry || "", item.side === "BUY" ? "买入" : "卖出", item.price, item.quantity, item.amount, item.commission ?? "", item.tax ?? "", item.cost, item.pnl ?? "", item.reason]),
    ]);
  };

  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-center gap-2 rounded-2xl border border-border bg-white/80 px-4 py-3 text-xs text-accent-light">
        <span className="rounded-lg bg-amber-100 px-2 py-1 font-mono font-bold text-amber-800">#{result.run_id ?? "—"}</span>
        <span className="font-medium text-foreground">{result.strategy_name || "自定义策略"} · V{result.version_no ?? "?"}</span>
        <span>·</span><span>{result.backtest_start} → {result.backtest_end}</span><span>·</span><span>{result.equity_curve.length} 个交易日 / {m.trade_count} 笔交易</span>
        {result.duration_ms != null && <span>· {(result.duration_ms / 1000).toFixed(2)} 秒</span>}
        <span className="ml-auto flex gap-2"><button onClick={exportSummary} className="rounded-lg border border-border bg-surface px-3 py-1.5 hover:bg-surface-hover">⬇ 汇总 CSV</button><button onClick={exportTrades} className="rounded-lg border border-border bg-surface px-3 py-1.5 hover:bg-surface-hover">⬇ 交易 CSV</button></span>
      </section>

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        {[
          { label: "累计收益", value: fmt(m.cumulative_return_pct, 2, "%"), color: colorByReturn(m.cumulative_return_pct) },
          { label: "年化收益", value: fmt(m.annualized_return_pct, 2, "%"), color: colorByReturn(m.annualized_return_pct) },
          { label: "最大回撤", value: fmt(m.max_drawdown_pct, 2, "%"), color: "text-emerald-600" },
          { label: "夏普比率", value: fmt(m.sharpe_ratio, 3), color: "text-foreground" },
          { label: "Sortino", value: fmt(m.sortino_ratio, 3), color: "text-foreground" },
          { label: "Calmar", value: fmt(m.calmar_ratio, 3), color: "text-foreground" },
        ].map(item => <div key={item.label} className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><div className="text-xs text-accent-light">{item.label}</div><div className={`mt-2 font-mono text-2xl font-bold ${item.color}`}>{item.value}</div></div>)}
      </section>

      <section className="grid gap-4 xl:grid-cols-[1.35fr_0.65fr]">
        <div className="space-y-4">
          <div className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><div className="mb-2 flex items-center justify-between"><h2 className="text-sm font-bold">📈 策略净值 vs 基准</h2><span className="text-[11px] text-accent-light">基准：{String(result.request.benchmark_code || "932535.CSI")}</span></div><ReactECharts option={equityChartOption(result)} style={{ height: 300 }} /></div>
          <div className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><div className="mb-2 flex items-center justify-between"><h2 className="text-sm font-bold">📉 回撤曲线</h2><span className="text-[11px] text-accent-light">最大回撤持续 {m.max_drawdown_duration_observations ?? m.max_drawdown_underwater_observations} 个交易日</span></div><ReactECharts option={drawdownChartOption(result)} style={{ height: 210 }} /></div>
        </div>
        <div className="space-y-3 rounded-2xl border border-border bg-white/90 p-4 shadow-sm">
          <h2 className="text-sm font-bold">📊 绩效明细</h2>
          {[
            ["年化波动率", fmt(m.annualized_volatility_pct, 2, "%")], ["日胜率", fmt(m.daily_win_rate_pct, 2, "%")], ["日盈亏比", fmt(m.daily_profit_loss_ratio, 3)], ["Alpha年化", fmt(m.alpha_annual_pct, 2, "%")], ["Beta", fmt(m.beta, 3)], ["周胜率", fmt(m.weekly_win_rate_pct, 2, "%")], ["最差单周", fmt(m.worst_week_return_pct, 2, "%")], ["最好单周", fmt(m.best_week_return_pct, 2, "%")], ["几何超额收益", fmt(m.excess_cumulative_return_pct, 2, "%")], ["年平均换手（倍）", fmt(m.turnover_annual_x, 3)], ["总换手", fmt(m.turnover_total_pct, 1, "%")], ["委托 / 拒单", `${m.order_count ?? "—"} / ${m.rejected_order_count ?? "—"}`], ["基准累计收益", fmt(m.benchmark?.cumulative_return_pct, 2, "%")], ["基准最大回撤", fmt(m.benchmark?.max_drawdown_pct, 2, "%")], ["基准夏普", fmt(m.benchmark?.sharpe_ratio, 3)], ["最终权益", fmtMoney(result.equity_curve.at(-1)?.equity)], ["期末现金", fmtMoney(result.equity_curve.at(-1)?.cash)],
          ].map(([label, value]) => <div key={label} className="flex items-center justify-between border-b border-border/60 pb-2 text-xs last:border-0"><span className="text-accent-light">{label}</span><span className="font-mono font-semibold text-foreground">{value}</span></div>)}
          <div className="rounded-xl bg-amber-50 p-3 text-[11px] leading-5 text-amber-900"><b>口径提示</b><p className="mt-1">指标以250个交易日折年化并把初始资金作为净值第0点。撮合按未复权真实价格，含T+1、整手、成交量上限、最低佣金、印花税、滑点与昨收推算涨跌停；尚未接入分红现金、配股与分钟触价路径。</p></div>
        </div>
      </section>

      {result.logs && result.logs.length > 0 && <section className="overflow-hidden rounded-2xl border border-border bg-[#1c1917] shadow-sm"><div className="flex items-center justify-between border-b border-stone-700 px-4 py-3 text-stone-200"><h2 className="text-sm font-bold">📝 策略运行日志</h2><span className="text-[11px] text-stone-400">最近 {result.logs.length} 条</span></div><pre className="max-h-64 overflow-auto whitespace-pre-wrap px-4 py-3 font-mono text-[11px] leading-5 text-stone-300">{result.logs.join("\n")}</pre></section>}

      <section className="overflow-hidden rounded-2xl border border-border bg-white/90 shadow-sm">
        <div className="flex items-center justify-between border-b border-border/70 px-4 py-3"><h2 className="text-sm font-bold">🧾 交易明细</h2><span className="text-[11px] text-accent-light">共 {result.trades.length} 笔 · 未复权成交价 / 整数股</span></div>
        <div className="max-h-[460px] overflow-auto"><table className="w-full min-w-[900px] text-left text-xs"><thead className="sticky top-0 bg-stone-50 text-[11px] text-accent-light"><tr><th className="px-4 py-2.5">日期</th><th className="px-3 py-2.5">股票</th><th className="px-3 py-2.5">行业</th><th className="px-3 py-2.5">方向</th><th className="px-3 py-2.5 text-right">成交价</th><th className="px-3 py-2.5 text-right">股数</th><th className="px-3 py-2.5 text-right">金额</th><th className="px-4 py-2.5 text-right">费用</th></tr></thead><tbody className="divide-y divide-border/60">{result.trades.map((item, i) => <tr key={`${item.date}-${item.ts_code}-${item.side}-${i}`} className="hover:bg-stone-50/60"><td className="px-4 py-2 font-mono text-[11px]">{item.date}</td><td className="px-3 py-2"><b>{item.name || item.ts_code}</b> <span className="font-mono text-[10px] text-accent-light">{item.ts_code}</span></td><td className="px-3 py-2 text-[11px] text-accent-light">{item.industry || "—"}</td><td className="px-3 py-2"><span className={`rounded-md px-2 py-0.5 text-[10px] font-semibold ${item.side === "BUY" ? "bg-rose-50 text-rose-600" : "bg-emerald-50 text-emerald-700"}`}>{item.side === "BUY" ? "买入" : "卖出"}</span></td><td className="px-3 py-2 text-right font-mono">{item.price.toFixed(4)}</td><td className="px-3 py-2 text-right font-mono text-[11px]">{item.quantity.toFixed(0)}</td><td className="px-3 py-2 text-right font-mono">{fmtMoney(item.amount)}</td><td className="px-4 py-2 text-right font-mono text-[11px]">{fmtMoney(item.cost)}</td></tr>)}</tbody></table></div>
      </section>

      {result.orders && result.orders.length > 0 && <section className="overflow-hidden rounded-2xl border border-border bg-white/90 shadow-sm">
        <details><summary className="flex cursor-pointer items-center justify-between px-4 py-3"><h2 className="text-sm font-bold">📨 委托与拒单原因</h2><span className="text-[11px] text-accent-light">共 {result.orders.length} 笔 · 成交 {result.orders.filter(item => item.status === "held" || item.status === "filled").length} · 拒绝 {result.orders.filter(item => item.status === "rejected").length}</span></summary>
          <div className="max-h-80 overflow-auto border-t border-border/70"><table className="w-full min-w-[900px] text-left text-xs"><thead className="sticky top-0 bg-stone-50 text-[11px] text-accent-light"><tr><th className="px-4 py-2.5">时间</th><th className="px-3 py-2.5">股票</th><th className="px-3 py-2.5">方向</th><th className="px-3 py-2.5">类型</th><th className="px-3 py-2.5 text-right">委托 / 成交</th><th className="px-3 py-2.5 text-right">价格</th><th className="px-3 py-2.5">状态</th><th className="px-4 py-2.5">原因</th></tr></thead><tbody className="divide-y divide-border/60">{result.orders.map(item => <tr key={item.order_id}><td className="px-4 py-2 font-mono text-[10px]">{item.time.replace("T", " ")}</td><td className="px-3 py-2 font-mono text-[11px]">{item.ts_code}</td><td className="px-3 py-2">{item.side === "buy" ? "买入" : "卖出"}</td><td className="px-3 py-2 text-[11px]">{item.style === "limit" ? `限价 ${item.limit_price}` : "市价"}</td><td className="px-3 py-2 text-right font-mono text-[11px]">{item.amount.toFixed(0)} / {item.filled.toFixed(0)}</td><td className="px-3 py-2 text-right font-mono text-[11px]">{item.price == null ? "—" : item.price.toFixed(3)}</td><td className="px-3 py-2 text-[11px]">{item.status === "held" || item.status === "filled" ? "已成交" : item.status === "rejected" ? "已拒绝" : item.status}</td><td className="px-4 py-2 text-[11px] text-accent-light">{item.reason || "—"}</td></tr>)}</tbody></table></div>
        </details>
      </section>}

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><h2 className="text-sm font-bold">📦 期末持仓（{result.open_positions.length}）</h2><div className="mt-3 overflow-hidden rounded-xl border border-border/70"><table className="w-full text-left text-xs"><thead className="bg-stone-50 text-[11px] text-accent-light"><tr><th className="px-3 py-2">股票</th><th className="px-3 py-2">行业</th><th className="px-3 py-2 text-right">持股数</th><th className="px-3 py-2 text-right">最新标记价</th></tr></thead><tbody className="divide-y divide-border/60">{result.open_positions.map(item => <tr key={item.ts_code}><td className="px-3 py-2"><b>{item.name || item.ts_code}</b> <span className="font-mono text-[10px] text-accent-light">{item.ts_code}</span></td><td className="px-3 py-2 text-[11px] text-accent-light">{item.industry || "—"}</td><td className="px-3 py-2 text-right font-mono text-[11px]">{item.units.toFixed(0)}</td><td className="px-3 py-2 text-right font-mono text-[11px]">{item.last_mark.toFixed(4)}</td></tr>)}</tbody></table></div></div>
        <div className="rounded-2xl border border-border bg-white/90 p-4 shadow-sm"><h2 className="text-sm font-bold">📋 引擎假设与边界</h2><ul className="mt-3 space-y-2 text-xs leading-5 text-accent-light">{result.assumptions.map(item => <li key={item} className="flex gap-2"><span className="text-amber-500">•</span><span>{item}</span></li>)}</ul></div>
      </section>
    </div>
  );
}
