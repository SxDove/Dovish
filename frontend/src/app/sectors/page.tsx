"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import { getApiUrl } from "@/lib/get-api-url";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });
const API = getApiUrl();

interface SectorCard {
  code: string;
  name: string;
  attr: string;
  industry: string;
  price: number;
  change_pct: number | null;
  gain_5d: number | null;
  gain_10d: number | null;
  gain_20d: number | null;
  latest_date: string;
  slope: { a5: (number | null)[]; a10: (number | null)[]; a20: (number | null)[]; a30: (number | null)[] };
  dates: string[];
  open: number[];
  high: number[];
  low: number[];
  close: number[];
  ma1: (number | null)[];
  ma5: (number | null)[];
  ma10: (number | null)[];
  ma20: (number | null)[];
}

/* ─── 切图辅助（只取最近 60 根） ─── */
const _sl = (arr: any[]) => (arr?.length > 60 ? arr.slice(-60) : arr);

/* ─── 斜率筛选预设按钮（可多选组合，全不选 = 不过滤） ─── */
const PRESETS = [
  { id: "a5_gt0", key: "a5", label: "A5 > 0°", op: ">", val: 0 },
  { id: "a5_ltm8", key: "a5", label: "A5 < -8°", op: "<", val: -8 },
  { id: "a5_ltm15", key: "a5", label: "A5 < -15°", op: "<", val: -15 },
  { id: "a5_ltm30", key: "a5", label: "A5 < -30°", op: "<", val: -30 },
  { id: "a5_ltm45", key: "a5", label: "A5 < -45°", op: "<", val: -45 },
  { id: "a10_gt0", key: "a10", label: "A10 > 0°", op: ">", val: 0 },
  { id: "a10_lt0", key: "a10", label: "A10 < 0°", op: "<", val: 0 },
  { id: "a10_ltm15", key: "a10", label: "A10 < -15°", op: "<", val: -15 },
  { id: "a10_ltm30", key: "a10", label: "A10 < -30°", op: "<", val: -30 },
  { id: "a20_gt0", key: "a20", label: "A20 > 0°", op: ">", val: 0 },
  { id: "a20_gt10", key: "a20", label: "A20 > 10°", op: ">", val: 10 },
  { id: "a20_gt20", key: "a20", label: "A20 > 20°", op: ">", val: 20 },
  { id: "a20_gt30", key: "a20", label: "A20 > 30°", op: ">", val: 30 },
  { id: "a20_lt0", key: "a20", label: "A20 < 0°", op: "<", val: 0 },
  { id: "a30_gt0", key: "a30", label: "A30 > 0°", op: ">", val: 0 },
  { id: "a30_lt0", key: "a30", label: "A30 < 0°", op: "<", val: 0 },
] as const;

export default function SectorsPage() {
  const [stocks, setStocks] = useState<SectorCard[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sortAsc, setSortAsc] = useState(false); // 默认降序（价高在前）
  const [sel, setSel] = useState<string[]>([]); // 已点选的筛选条件 id
  const [refreshing, setRefreshing] = useState(false); // 强制刷新中

  useEffect(() => {
    fetch(`${API}/api/v1/sectors/overview`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d) => setStocks(d.stocks || []))
      .catch((e) => setError(e.message || "加载失败"))
      .finally(() => setLoading(false));
  }, []);

  // 重新读取云端 PostgreSQL 中已同步的最新数据
  const refresh = () => {
    setRefreshing(true);
    setError("");
    fetch(`${API}/api/v1/sectors/overview`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d) => setStocks(d.stocks || []))
      .catch((e) => setError(e.message || "刷新失败"))
      .finally(() => setRefreshing(false));
  };

  // 按最后一日的收盘涨跌幅升/降序（change_pct 为空排最后）
  const sorted = useMemo(() => {
    const cv = (s: SectorCard) => s.change_pct ?? -Infinity;
    return [...stocks].sort((a, b) => (sortAsc ? cv(a) - cv(b) : cv(b) - cv(a)));
  }, [stocks, sortAsc]);

  // 斜率最新值（数组末尾非 null）
  const lastSlope = (s: SectorCard, k: "a5" | "a10" | "a20" | "a30") => {
    const arr = s.slope?.[k];
    if (!arr) return null;
    for (let i = arr.length - 1; i >= 0; i--) if (arr[i] != null) return arr[i];
    return null;
  };

  // 按筛选条件过滤（AND 组合，全不选 = 全部）
  const filtered = useMemo(() => {
    if (sel.length === 0) return sorted;
    return sorted.filter((s) =>
      sel.every((id) => {
        const p = PRESETS.find((pp) => pp.id === id)!;
        const v = lastSlope(s, p.key);
        return v != null && (p.op === ">" ? v > p.val : v < p.val);
      })
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sorted, sel]);

  // 5/10/20 日涨幅前 6
  const gainTop = useMemo(() => {
    const top = (key: "gain_5d" | "gain_10d" | "gain_20d") =>
      [...stocks]
        .filter((s) => s[key] != null)
        .sort((a, b) => (b[key] ?? -Infinity) - (a[key] ?? -Infinity))
        .slice(0, 6);
    return [
      { label: "5日", key: "gain_5d" as const, list: top("gain_5d") },
      { label: "10日", key: "gain_10d" as const, list: top("gain_10d") },
      { label: "20日", key: "gain_20d" as const, list: top("gain_20d") },
    ];
  }, [stocks]);

  /* ─── K线图（蜡烛 + MA1/5/10/20） ─── */
  const klineOption = (c: SectorCard) => {
    const dates = _sl(c.dates).map((d: string) => d.slice(5));
    const ohlc = _sl(c.open).map((_: number, i: number) => [
      _sl(c.open)[i], _sl(c.close)[i], _sl(c.low)[i], _sl(c.high)[i],
    ]);
    const line = (arr: any, color: string) => ({
      type: "line" as const,
      data: _sl(arr).map((v: any) => (v === null ? null : Number(v))),
      smooth: true,
      symbol: "none",
      lineStyle: { color, width: 1 },
    });
    return {
      animation: false,
      grid: { left: 4, right: 4, top: 6, bottom: 4 },
      tooltip: {
        trigger: "axis" as const,
        confine: true,
        formatter: function (params: any[]) {
          if (!params?.length) return "";
          const p = params[0];
          const idx = p.dataIndex;
          const o = _sl(c.open)[idx], cl = _sl(c.close)[idx];
          const hi = _sl(c.high)[idx], lo = _sl(c.low)[idx];
          const prev = _sl(c.close)[idx - 1];
          const chg = prev ? ((cl - prev) / prev * 100).toFixed(2) : "—";
          const c2 = parseFloat(chg) >= 0 ? "#ef4444" : "#22c55e";
          return `<div style="font-size:11px;line-height:1.6"><b>${_sl(c.dates)[idx]}</b><br/>开: ${o} 收: ${cl}<br/>高: ${hi} 低: ${lo}<br/><span style="color:${c2};font-weight:bold">${chg !== "—" ? (parseFloat(chg) >= 0 ? "+" : "") + chg + "%" : "—"}</span></div>`;
        },
      },
      xAxis: { type: "category" as const, data: dates, axisLabel: { show: false }, axisLine: { show: false }, axisTick: { show: false } },
      yAxis: { type: "value" as const, scale: true, splitLine: { show: false }, axisLabel: { show: false } },
      series: [
        { type: "candlestick" as const, data: ohlc, itemStyle: { color: "#ef4444", color0: "#22c55e", borderColor: "#ef4444", borderColor0: "#22c55e" } },
        line(c.ma1 ?? c.close, "#000000"),
        line(c.ma5, "#facc15"),
        line(c.ma10, "#ef4444"),
        line(c.ma20, "#22c55e"),
      ],
    };
  };

  /* ─── 斜率副图（咕咕嘎嘎 A5/A10/A20/A30, 度°，与趋势页一致） ─── */
  const slopeOption = (c: SectorCard) => {
    const dates = _sl(c.dates).map((d: string) => d.slice(5));
    return {
      animation: false,
      grid: { left: 2, right: 2, top: 4, bottom: 2 },
      tooltip: {
        trigger: "axis" as const,
        confine: true,
        formatter: (p: any[]) => {
          if (!p?.length) return "";
          const idx = p[0].dataIndex;
          const a5 = _sl(c.slope?.a5)[idx], a10 = _sl(c.slope?.a10)[idx],
                a20 = _sl(c.slope?.a20)[idx], a30 = _sl(c.slope?.a30)[idx];
          return `<div style="font-size:10px;line-height:1.5"><b>${_sl(c.dates)[idx]}</b><br/>A5: ${a5 ?? "-"}°<br/>A10: ${a10 ?? "-"}°<br/>A20: ${a20 ?? "-"}°<br/>A30: ${a30 ?? "-"}°</div>`;
        },
      },
      xAxis: { type: "category" as const, data: dates, axisLabel: { show: false }, axisLine: { show: false }, axisTick: { show: false } },
      yAxis: { type: "value" as const, scale: true, splitLine: { show: false }, axisTick: { show: false }, axisLabel: { show: false } },
      series: [
        { type: "line" as const, data: _sl(c.slope?.a5)?.map((v: any) => (v === null ? null : Number(v))), smooth: true, symbol: "none", lineStyle: { color: "#000000", width: 1 }, name: "A5",
          markLine: {
            symbol: "none", silent: true,
            lineStyle: { type: "dashed" as const, color: "#9ca3af", width: 1 },
            label: { fontSize: 9, color: "#9ca3af", position: "insideEndTop" as const, formatter: "{c}°" },
            data: [{ yAxis: 0 }, { yAxis: 45 }, { yAxis: -45 }],
          } },
        { type: "line" as const, data: _sl(c.slope?.a10)?.map((v: any) => (v === null ? null : Number(v))), smooth: true, symbol: "none", lineStyle: { color: "#facc15", width: 1 }, name: "A10" },
        { type: "line" as const, data: _sl(c.slope?.a20)?.map((v: any) => (v === null ? null : Number(v))), smooth: true, symbol: "none", lineStyle: { color: "#ef4444", width: 1 }, name: "A20" },
        { type: "line" as const, data: _sl(c.slope?.a30)?.map((v: any) => (v === null ? null : Number(v))), smooth: true, symbol: "none", lineStyle: { color: "#22c55e", width: 1 }, name: "A30" },
      ],
    };
  };

  const priceColor = (v: number | null) => (v == null ? "" : v >= 0 ? "text-rose-500" : "text-emerald-500");

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">🧩 板块 ETF</h1>
          <p className="text-sm text-accent-light mt-1">
            {stocks.length} 只 · 大宗商品/海外/港股/行业主题 · K线 MA1/5/10/20 · 咕咕嘎嘎斜率
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setSortAsc(!sortAsc)}
            className="rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-accent-light hover:text-foreground transition-colors"
          >
            {sortAsc ? "↑ 升序（涨幅低在前）" : "↓ 降序（涨幅高在前）"}
          </button>
          <button
            onClick={refresh}
            disabled={refreshing}
            className="rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-accent-light hover:text-foreground transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {refreshing ? "⏳ 更新中..." : "🔄 刷新"}
          </button>
        </div>
      </div>

      {/* ═══ 斜率筛选按钮（可多选组合，全不选 = 不过滤） ═══ */}
      <div className="rounded-xl border border-border bg-surface p-3 flex items-center gap-2 flex-wrap">
        <span className="text-xs font-bold mr-1">🔍 筛选</span>
        {PRESETS.map((p) => (
          <button
            key={p.id}
            onClick={() =>
              setSel((prev) =>
                prev.includes(p.id) ? prev.filter((x) => x !== p.id) : [...prev, p.id]
              )
            }
            className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-colors ${
              sel.includes(p.id)
                ? "bg-blue-600 text-white"
                : "bg-surface border border-border hover:bg-surface-hover text-accent-light"
            }`}
          >
            {p.label}
          </button>
        ))}
        {sel.length > 0 && (
          <button
            onClick={() => setSel([])}
            className="text-xs text-accent-light hover:text-foreground px-2 py-1"
          >
            ✕ 清除
          </button>
        )}
        <span className="text-[10px] text-accent-light/60 ml-auto">
          筛出 {filtered.length} / {stocks.length} 只
        </span>
      </div>

      {loading && (
        <div className="flex items-center justify-center h-64">
          <div className="text-center">
            <div className="animate-spin text-3xl mb-2">⚙️</div>
            <p className="text-sm text-accent-light">加载中...</p>
          </div>
        </div>
      )}

      {error && (
        <div className="text-center py-10 text-sm text-rose-500">
          ❌ {error}
        </div>
      )}

      {!loading && !error && (
        <>
          {/* ═══ 涨幅统计：5/10/20日 前6名 ═══ */}
          <div className="rounded-xl border border-border bg-surface p-3">
            <div className="text-sm font-bold mb-2">🏆 涨幅榜（前6）</div>
            <div className="grid grid-cols-3 gap-3">
              {gainTop.map(({ label, key, list }) => (
                <div key={key} className="rounded-lg bg-black/5 p-2.5">
                  <div className="text-xs font-medium text-accent-light mb-1.5">{label}涨幅</div>
                  <div className="space-y-1">
                    {list.length === 0 && <div className="text-[10px] text-accent-light">暂无数据</div>}
                    {list.map((s, i) => (
                      <div key={s.code} className="flex items-center justify-between gap-2 text-xs">
                        <span className="min-w-0 truncate">
                          <span className="font-bold text-accent-light/70">{i + 1}.</span>{" "}
                          {s.name}
                          <span className="text-[10px] text-accent-light/50 ml-1">{s.code}</span>
                        </span>
                        <span className={`shrink-0 font-mono font-semibold ${priceColor(s[key])}`}>
                          {s[key]! >= 0 ? "+" : ""}{s[key]!.toFixed(2)}%
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-3">
          {filtered.map((c) => (
            <div key={c.code} className="rounded-xl border border-border bg-surface p-3 flex items-center gap-4">
              {/* 左：信息 */}
              <div className="w-44 shrink-0 flex flex-col gap-1.5">
                <div className="text-sm font-semibold truncate">
                  {c.name} <span className="text-[10px] text-accent-light font-mono font-normal">{c.code}</span>
                </div>
                <div className="flex items-baseline gap-2">
                  <span className="text-lg font-bold font-mono">{c.price.toFixed(3)}</span>
                  <span className={`text-xs font-semibold font-mono ${priceColor(c.change_pct)}`}>
                    {c.change_pct != null && (c.change_pct >= 0 ? "+" : "")}{c.change_pct != null ? c.change_pct.toFixed(2) : "-"}%
                  </span>
                </div>
                {/* 5/10/20 日涨幅 */}
                <div className="flex flex-col gap-0.5">
                  {([["5日", c.gain_5d], ["10日", c.gain_10d], ["20日", c.gain_20d]] as const).map(
                    ([label, v]) => (
                      <div key={label} className="flex items-center justify-between text-[10px]">
                        <span className="text-accent-light">{label}</span>
                        <span className={`font-mono font-semibold ${priceColor(v)}`}>
                          {v != null ? `${v >= 0 ? "+" : ""}${v.toFixed(2)}%` : "-"}
                        </span>
                      </div>
                    )
                  )}
                </div>
              </div>

              {/* 中：K线图（6成宽） */}
              <div className="flex-[6] min-w-0">
                <ReactECharts option={klineOption(c)} style={{ height: 120 }} />
              </div>

              {/* 右：斜率副图 A5/A10/A20/A30 + 0°/45°虚线（4成宽） */}
              <div className="flex-[4] shrink-0">
                <ReactECharts option={slopeOption(c)} style={{ height: 120 }} />
              </div>
            </div>
          ))}
          </div>
        </>
      )}
    </div>
  );
}
