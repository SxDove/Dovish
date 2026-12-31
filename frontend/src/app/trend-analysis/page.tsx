"use client";

import { useState, useEffect, useMemo, useRef } from "react";
import dynamic from "next/dynamic";
import { getApiUrl } from "@/lib/get-api-url";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });
const API = getApiUrl();

/* ─── 实用函数 ───────────────────────────── */
const fmtDate = (d: string) => d ? `${d.slice(0,4)}-${d.slice(4,6)}-${d.slice(6,8)}` : "";

/* ─── CANSLIM 维度显示配置 ───────────────── */
const DIM_CFG: Record<string, { label: string; color: string }> = {
  C: { label: "C 盈利增速", color: "#3b82f6" },
  A: { label: "A 长期价值", color: "#8b5cf6" },
  N: { label: "N 形态突破", color: "#ec4899" },
  S: { label: "S 流通市值", color: "#f97316" },
  L: { label: "L 板块龙头", color: "#22c55e" },
  I: { label: "I 动量脉冲", color: "#14b8a6" },
  G: { label: "G 板块强度", color: "#f59e0b" },
  M: { label: "M 市场大势", color: "#64748b" },
};

/* ═══════════════════════════════════════════ */
/*  主组件                                       */
/* ═══════════════════════════════════════════ */
export default function TrendAnalysisPage() {
  const [stocks, setStocks] = useState<any[]>([]);
  const [selectedCode, setSelectedCode] = useState("");
  const [analysis, setAnalysis] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [winningMap, setWinningMap] = useState<Record<string, boolean>>({});
  const [stopCost, setStopCost] = useState("");
  const [stopDays, setStopDays] = useState("4");

  /* ─── 板块轮动股池 ─── */
  const [sectorPool, setSectorPool] = useState<any>(null);
  const [sectorPoolLoading, setSectorPoolLoading] = useState(false);
  const [sectorPoolBusy, setSectorPoolBusy] = useState(false); // 后台计算中（禁用重算按钮/卡片内提示）
  const [sectorPoolBusyMsg, setSectorPoolBusyMsg] = useState<string | null>(null); // 后台计算提示文案
  const sectorPoolLoadedRef = useRef(false); // 是否已有可展示的股池（重算/刷新时保留旧卡片不闪烁）
  const [sectorPoolReq, setSectorPoolReq] = useState({ n: 0, force: false }); // 每次变更都重新拉取一次股池
  const [sectorPoolExpanded, setSectorPoolExpanded] = useState(true);

  /* ─── CANSLIM 股池折叠 ─── */
  const [canslimPoolExpanded, setCanslimPoolExpanded] = useState(true);
  const comboPassedCount = useMemo(
    () => stocks.filter((s) => winningMap[s.code]).length,
    [stocks, winningMap]
  );

  /* ─── 获取候选股列表 ─── */
  useEffect(() => {
    fetch(`${API}/api/v1/screen/trend/stocks`)
      .then((r) => r.json())
      .then((d) => {
        const list = d.stocks || [];
        setStocks(list);
        if (list.length > 0) setSelectedCode(list[0].code);
      })
      .catch(console.error)
      .finally(() => setLoading(false));
  }, []);

  /* ─── 进页面后台预检全部股票的形态命中（无缓存→后端后台算，轮询等结果） ─── */
  useEffect(() => {
    if (stocks.length === 0) return;
    const poll = async (code: string, attempt = 0) => {
      let data: any;
      try {
        data = await fetch(`${API}/api/trend-analysis/analysis?code=${code}`).then((r) => r.json());
      } catch (e) {
        console.error(e);
        return;
      }
      if (data?.status === "computing") {
        if (attempt < 90) setTimeout(() => poll(code, attempt + 1), 2000);
        return;
      }
      const anyPass =
        data?.micro_analysis?.combos?.results?.some((r: any) => r.passed) ?? false;
      setWinningMap((prev) => ({ ...prev, [code]: anyPass }));
    };
    stocks.forEach((st) => poll(st.code));
  }, [stocks.length > 0]);

  /* ─── 获取板块轮动股池（无缓存 / 点"重算"→ 后端后台计算，这里轮询直到就绪） ─── */
  useEffect(() => {
    let alive = true;
    const forceStart = sectorPoolReq.force;
    const load = async (attempt = 0, withForce = forceStart) => {
      const url = withForce
        ? `${API}/api/trend-analysis/sector-pool?force=true`
        : `${API}/api/trend-analysis/sector-pool`;
      let data: any;
      try {
        data = await fetch(url).then((r) => r.json());
      } catch (e) {
        console.error(e);
      }
      if (!alive) return;
      if (data?.status === "computing") {
        const hasOld = sectorPoolLoadedRef.current;
        setSectorPoolBusy(true);
        setSectorPoolBusyMsg(
          withForce
            ? "🔄 股池重新计算中（后台约 1~3 分钟）：股池 + 池内全部个股分析一起重算，算完自动刷新"
            : "🔨 板块轮动股池首次后台计算中：股池 + 池内全部个股分析一起算好才展示（约 1~3 分钟），算完自动刷新；之后切换池内任意个股都是秒开"
        );
        // 已有旧股池 → 保留卡片展示，只在卡片顶部提示重算中
        setSectorPoolLoading(!hasOld);
        // force 只在第一次请求带上（后端会先清旧缓存），之后普通轮询等新缓存落盘；
        // 后台计算约 1~3 分钟，5 分钟兜底停止（正常会在算完时命中缓存返回）
        if (attempt < 100) setTimeout(() => load(attempt + 1, false), 3000);
        else {
          setSectorPoolBusy(false);
          setSectorPoolBusyMsg(
            "⏳ 等待过久仍未就绪（后台可能被热重载打断）… 点右上 🔄 刷新可重新发起计算"
          );
        }
        return;
      }
      if (data) {
        sectorPoolLoadedRef.current = true;
        setSectorPool(data);
        setSectorPoolBusy(false);
        setSectorPoolBusyMsg(null);
        setSectorPoolLoading(false);
      }
    };
    if (!sectorPoolLoadedRef.current) setSectorPoolLoading(true);
    load();
    return () => {
      alive = false;
    };
  }, [sectorPoolReq]);

  /* ─── 选中股票后拉分析数据（无缓存→后端后台算，轮询直到出完整数据） ─── */
  useEffect(() => {
    if (!selectedCode) return;
    let alive = true;
    setAnalyzing(true);
    setAnalysis(null);
    const poll = async (attempt = 0) => {
      let data: any;
      try {
        data = await fetch(`${API}/api/trend-analysis/analysis?code=${selectedCode}`).then((r) =>
          r.json()
        );
      } catch (e) {
        console.error(e);
      }
      if (!alive) return;
      if (data?.status === "computing") {
        // 后台计算中：2 秒后再查，最长 6 分钟兜底（正常缓存预热后秒出）
        if (attempt < 180) setTimeout(() => poll(attempt + 1), 2000);
        else setAnalyzing(false);
        return;
      }
      if (data) {
        setAnalysis(data);
        const anyPass =
          data?.micro_analysis?.combos?.results?.some((r: any) => r.passed) ?? false;
        setWinningMap((prev) => ({ ...prev, [selectedCode]: anyPass }));
      }
      setAnalyzing(false);
    };
    poll();
    return () => {
      alive = false;
    };
  }, [selectedCode]);

  const ps = analysis?.position_sizing;
  const c = analysis?.chart;
  const cs = analysis?.canslim;

  /* ─── 仓位系数仪表盘 ─── */
  const gaugeOption = (score: number, max: number, label: string, color: string) => ({
    series: [{
      type: "gauge",
      center: ["50%", "60%"],
      radius: "80%",
      startAngle: 210, endAngle: -30,
      min: 0, max,
      axisLine: {
        lineStyle: { width: 10, color: [[0.6, "#22c55e"], [0.85, "#eab308"], [1, "#ef4444"]] },
      },
      axisTick: { show: false },
      splitLine: { show: false },
      axisLabel: { show: false },
      pointer: { length: "50%", width: 4 },
      detail: {
        formatter: `{value}/{max}`,
        fontSize: 16,
        fontWeight: "bold",
        color,
        offsetCenter: [0, "50%"],
      },
      data: [{ value: score, name: label }],
    }],
  });

  const positionRatioOpt = useMemo(() => {
    if (!ps) return null;
    const pct = ps.position_ratio * 100;
    const barColor = pct >= 70 ? "#22c55e" : pct >= 40 ? "#eab308" : "#ef4444";
    return {
      series: [{
        type: "gauge",
        center: ["50%", "55%"],
        radius: "70%",
        startAngle: 210, endAngle: -30,
        min: 0, max: 100,
        axisLine: {
          lineStyle: { width: 16, color: [[0.4, "#ef4444"], [0.7, "#eab308"], [1, "#22c55e"]] },
        },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: false },
        pointer: { length: "55%", width: 6 },
        detail: {
          formatter: `{value}%  →  ${ps.max_positions}只`,
          fontSize: 18,
          fontWeight: "bold",
          color: barColor,
          offsetCenter: [0, "60%"],
        },
        data: [{ value: pct, name: "" }],
      }],
    };
  }, [ps]);

  /* ─── 切图辅助（只取最近60天） ─── */
  const _sl = (arr: any[]) => arr?.length > 60 ? arr.slice(-60) : arr;

  /* ─── K线图 ─── */
  const klineOption = useMemo(() => {
    if (!c) return null;
    const dates = _sl(c.dates).map((d: string) => d.slice(5));
    const ohlc = _sl(c.open).map((_: number, i: number) => [
      _sl(c.open)[i], _sl(c.close)[i], _sl(c.low)[i], _sl(c.high)[i],
    ]);
    const len = dates.length;
    const N = 60;
    return {
      animation: false, grid: { left: 46, right: 12, top: 28, bottom: 8 },
      tooltip: {
        trigger: "axis" as const, confine: true,
        formatter: function (params: any[]) {
          if (!params?.length) return "";
          const p = params[0]; const idx = p.dataIndex;
          const o = _sl(c.open)[idx]; const cl = _sl(c.close)[idx];
          const hi = _sl(c.high)[idx]; const lo = _sl(c.low)[idx];
          const fullLen = c.close.length;
          const sliceStart = fullLen > N ? fullLen - N : 0;
          const prevIdx = sliceStart + idx - 1;
          const prevClose = prevIdx >= 0 ? c.close[prevIdx] : null;
          const chg = prevClose ? ((cl - prevClose) / prevClose * 100).toFixed(2) : "—";
          const c2 = parseFloat(chg) >= 0 ? '#ef4444' : '#22c55e';
          return `<div style="font-size:11px;line-height:1.6"><b>${_sl(c.dates)[idx]}</b><br/>开: ${o.toFixed(2)} 收: ${cl.toFixed(2)}<br/>高: ${hi.toFixed(2)} 低: ${lo.toFixed(2)}<br/><span style="color:${c2};font-weight:bold">${chg !== "—" ? (parseFloat(chg) >= 0 ? '+' : '') + chg + '%' : '—'}</span></div>`;
        },
      },
      legend: {
        data: [{name:'MA1',icon:'line'},{name:'MA5',icon:'line'},{name:'MA10',icon:'line'},{name:'MA20',icon:'line'},{name:'MA60',icon:'line'}],
        top: 0, left: 10, itemWidth: 16, itemHeight: 10, textStyle: { fontSize: 10 },
      },
      xAxis: { type: "category" as const, data: dates, axisLabel: { show: false }, axisLine: { show: false } },
      yAxis: { type: "value" as const, scale: true, splitLine: { lineStyle: { color: "#f0f0f0" } }, axisLabel: { fontSize: 9 } },
      series: [
        { type: "candlestick" as const, data: ohlc, itemStyle: { color: "#ef4444", color0: "#22c55e", borderColor: "#ef4444", borderColor0: "#22c55e" } },
        { type: "line" as const, data: _sl(c.ma1 ?? c.close).map((v: any) => v === null ? null : Number(v.toFixed?.(2) ?? v)), smooth: true, symbol: "none", lineStyle: { color: "#000000", width: 1 }, name: "MA1" },
        { type: "line" as const, data: _sl(c.ma5).map((v: any) => v === null ? null : Number(v.toFixed?.(2) ?? v)), smooth: true, symbol: "none", lineStyle: { color: "#facc15", width: 1 }, name: "MA5" },
        { type: "line" as const, data: _sl(c.ma10).map((v: any) => v === null ? null : Number(v.toFixed?.(2) ?? v)), smooth: true, symbol: "none", lineStyle: { color: "#ef4444", width: 1 }, name: "MA10" },
        { type: "line" as const, data: _sl(c.ma20).map((v: any) => v === null ? null : Number(v.toFixed?.(2) ?? v)), smooth: true, symbol: "none", lineStyle: { color: "#22c55e", width: 1 }, name: "MA20" },
        { type: "line" as const, data: _sl(c.ma60).map((v: any) => v === null ? null : Number(v.toFixed?.(2) ?? v)), smooth: true, symbol: "none", lineStyle: { color: "#a855f7", width: 1 }, name: "MA60" },
      ],
    };
  }, [c]);

  /* ─── 成交量图 ─── */
  const volOption = useMemo(() => {
    if (!c) return null;
    const dates = _sl(c.dates).map((d: string) => d.slice(5));
    const volColors = _sl(c.close).map((v: number, i: number) => v >= _sl(c.open)[i] ? "#ef4444" : "#22c55e");
    return {
      animation: false, grid: { left: 46, right: 12, top: 8, bottom: 8 },
      tooltip: { trigger: "axis" as const, confine: true,
        formatter: (p: any[]) => p?.length ? `<div style="font-size:10px;line-height:1.5"><b>${p[0].axisValue}</b><br/>量: ${(p[0].value ?? 0).toLocaleString()}</div>` : ''
      },
      xAxis: { type: "category" as const, data: dates, axisLabel: { show: false }, axisLine: { show: false } },
      yAxis: { type: "value" as const, splitLine: { show: false }, axisLabel: { show: false } },
      series: [
        { type: "bar" as const, data: _sl(c.volume).map((v: number, i: number) => ({ value: v, itemStyle: { color: volColors[i] } })) },
        { type: "line" as const, data: _sl(c.vol_ma5)?.map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#3b82f6", width: 1 } },
        { type: "line" as const, data: _sl(c.vol_ma20)?.map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#8b5cf6", width: 1, type: "dashed" as const } },
      ],
    };
  }, [c]);

  /* ─── RSI图 ─── */
  const rsiOption = useMemo(() => {
    if (!c) return null;
    const dates = _sl(c.dates).map((d: string) => d.slice(5));
    const len = dates.length;
    return {
      animation: false, grid: { left: 46, right: 12, top: 8, bottom: 8 },
      tooltip: { trigger: "axis" as const, confine: true,
        formatter: (p: any[]) => p?.length ? `<div style="font-size:10px;line-height:1.5"><b>${p[0].axisValue}</b><br/>RSI: ${p[0].value ?? '-'}</div>` : ''
      },
      xAxis: { type: "category" as const, data: dates, axisLabel: { show: false }, axisLine: { show: false } },
      yAxis: { type: "value" as const, min: 0, max: 100, splitLine: { lineStyle: { color: "#f0f0f0" } }, axisLabel: { fontSize: 9 } },
      series: [
        { type: "line" as const, data: _sl(c.rsi).map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#a855f7", width: 1.5 }, areaStyle: { color: "rgba(168,85,247,0.08)" } },
        { type: "line" as const, data: Array(len).fill(70), symbol: "none", lineStyle: { color: "#ef4444", type: "dashed" as const, width: 1 } },
        { type: "line" as const, data: Array(len).fill(30), symbol: "none", lineStyle: { color: "#22c55e", type: "dashed" as const, width: 1 } },
      ],
    };
  }, [c]);

  /* ─── MACD图 ─── */
  const macdOption = useMemo(() => {
    if (!c) return null;
    const dates = _sl(c.dates).map((d: string) => d.slice(5));
    const macdColors = _sl(c.macd.histogram).map((v: number) => v >= 0 ? "#ef4444" : "#22c55e");
    return {
      animation: false, grid: { left: 46, right: 12, top: 8, bottom: 8 },
      tooltip: { trigger: "axis" as const, confine: true,
        formatter: (p: any[]) => {
          if (!p?.length) return '';
          const d = p[0].axisValue;
          const h = _sl(c.macd.histogram)[p[0].dataIndex], l = _sl(c.macd.line)[p[0].dataIndex], s = _sl(c.macd.signal)[p[0].dataIndex];
          return `<div style="font-size:10px;line-height:1.5"><b>${d}</b><br/>DIF: ${l?.toFixed(4) ?? '-'}<br/>DEA: ${s?.toFixed(4) ?? '-'}<br/>柱: ${h?.toFixed(4) ?? '-'}</div>`;
        }
      },
      xAxis: { type: "category" as const, data: dates, axisLabel: { show: false }, axisLine: { show: false } },
      yAxis: { type: "value" as const, splitLine: { lineStyle: { color: "#f0f0f0" } }, axisLabel: { fontSize: 9 } },
      series: [
        { type: "bar" as const, data: _sl(c.macd.histogram).map((v: number, i: number) => ({ value: Number(v.toFixed?.(4) ?? v), itemStyle: { color: macdColors[i] } })) },
        { type: "line" as const, data: _sl(c.macd.line).map((v: number) => Number(v.toFixed?.(4) ?? v)), smooth: true, symbol: "none", lineStyle: { color: "#3b82f6", width: 1.2 } },
        { type: "line" as const, data: _sl(c.macd.signal).map((v: number) => Number(v.toFixed?.(4) ?? v)), smooth: true, symbol: "none", lineStyle: { color: "#f97316", width: 1.2 } },
      ],
    };
  }, [c]);

  /* ─── 斜率图 (咕咕嘎嘎 A5/A10/A20/A30, 度°) ─── */
  const slopeOption = useMemo(() => {
    if (!c) return null;
    const dates = _sl(c.dates).map((d: string) => d.slice(5));
    return {
      animation: false, grid: { left: 46, right: 12, top: 8, bottom: 16 },
      tooltip: { trigger: "axis" as const, confine: true,
        formatter: (p: any[]) => {
          if (!p?.length) return '';
          const d = p[0].axisValue;
          const idx = p[0].dataIndex;
          const a5 = _sl(c.slope?.a5)[idx], a10 = _sl(c.slope?.a10)[idx],
                a20 = _sl(c.slope?.a20)[idx], a30 = _sl(c.slope?.a30)[idx];
          return `<div style="font-size:10px;line-height:1.5"><b>${d}</b><br/>A5: ${a5 ?? '-'}°<br/>A10: ${a10 ?? '-'}°<br/>A20: ${a20 ?? '-'}°<br/>A30: ${a30 ?? '-'}°</div>`;
        }
      },
      xAxis: { type: "category" as const, data: dates, axisLabel: { fontSize: 9, interval: Math.max(1, Math.floor(dates.length / 6)) }, axisLine: { lineStyle: { color: "#e4e4e7" } } },
      yAxis: { type: "value" as const, scale: true, splitLine: { show: false }, axisTick: { show: false }, axisLabel: { fontSize: 9, formatter: (v: number) => (v === 0 || v === 45) ? `${v}°` : "" } },
      series: [
        { type: "line" as const, data: _sl(c.slope?.a5)?.map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#000000", width: 1.2 }, name: "A5",
          markLine: {
            symbol: "none", silent: true,
            lineStyle: { type: "dashed" as const, color: "#9ca3af", width: 1 },
            label: { fontSize: 9, color: "#9ca3af", position: "insideEndTop" as const, formatter: "{c}°" },
            data: [{ yAxis: 0 }, { yAxis: 45 }],
          } },
        { type: "line" as const, data: _sl(c.slope?.a10)?.map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#facc15", width: 1.2 }, name: "A10" },
        { type: "line" as const, data: _sl(c.slope?.a20)?.map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#ef4444", width: 1.2 }, name: "A20" },
        { type: "line" as const, data: _sl(c.slope?.a30)?.map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#22c55e", width: 1 }, name: "A30" },
      ],
    };
  }, [c]);

  /* ─── 加载状态 ─── */
  if (loading) return (
    <div className="flex items-center justify-center min-h-[60vh] text-accent-light text-sm">
      <div className="text-center"><div className="animate-spin text-4xl mb-3">⏳</div>加载候选股...</div>
    </div>
  );

  if (stocks.length === 0) return (
    <div className="text-center py-20 text-accent-light">
      <p className="text-3xl mb-2">🏜️</p>
      <p>暂无评分 ≥ 3 的候选股</p>
      <p className="text-xs mt-1">请先运行 CANSLIM 扫描</p>
    </div>
  );

  /* ─── 自定义搜索任意股票（hook已在组件顶部声明） ─── */
  const handleSearchStock = () => {
    const code = searchInput.trim();
    if (!code) return;
    // 如果候选股列表里没有这个代码，临时加一个占位
    if (!stocks.find((s) => s.code === code)) {
      setStocks((prev) => [{ code, name: code, score: 0 }, ...prev]);
    }
    setSelectedCode(code);
  };

  /* ─── 选中股票信息 ─── */
  const selectedStock =
    stocks.find((s) => s.code === selectedCode) ??
    sectorPool?.stocks?.find((s: any) => s.code === selectedCode);

  /* 是否有任意组合命中 */
  const anyComboPassed = analysis?.micro_analysis?.combos?.results?.some((r: any) => r.passed) ?? false;

  return (
    <div className="space-y-4 pb-8">
      {/* ═══ 标题 + 搜索 ═══ */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">📊 趋势分析</h1>
          <p className="text-sm text-accent-light mt-1">收盘后分析 · 仓位风控 + 形态量价 + CANSLIM 评分</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 bg-surface border border-border rounded-lg px-3 py-1.5">
          <input
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleSearchStock()}
            placeholder="输入股票代码"
            className="w-24 text-xs bg-transparent outline-none"
          />
          <button onClick={handleSearchStock} className="text-xs text-accent font-medium">分析</button>
        </div>
          <button onClick={() => {
            // 顺带重新拉取股池：股池文件缺失 / 后台线程被重启打断时，这里能重新发起计算（缓存命中则秒回）
            setSectorPoolReq((p) => ({ n: p.n + 1, force: false }));
            setLoading(true);
            fetch(`${API}/api/v1/screen/trend/stocks`)
              .then(r => r.json()).then(d => {
                setStocks(d.stocks || []);
                if (d.stocks?.length) setSelectedCode(d.stocks[0].code);
              }).catch(console.error)
              .finally(() => setLoading(false));
          }} disabled={loading} className="ml-1.5 px-2 py-1 text-xs border border-border rounded-lg hover:bg-surface-hover disabled:opacity-50">
            🔄 刷新
          </button>
        </div>
      </div>

      {/* ════════════════════════════════════════════ */}
      {/*  CANSLIM 股池（折叠卡片）                     */}
      {/* ════════════════════════════════════════════ */}
      {stocks.length > 0 && (
        <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-sm">
          <button
            onClick={() => setCanslimPoolExpanded(!canslimPoolExpanded)}
            className="w-full flex items-center justify-between p-3 hover:bg-surface-hover transition-colors"
          >
            <div className="flex items-center gap-2">
              <span className="text-sm font-bold">🎯 CANSLIM 股池</span>
              <span className={`text-xs font-medium px-2 py-0.5 rounded-full border ${
                comboPassedCount > 0
                  ? "bg-rose-50 text-rose-600 border-rose-200"
                  : "bg-gray-50 text-accent-light border-border"
              }`}>
                {comboPassedCount > 0 ? (
                  <>🔥 通过 <b>{comboPassedCount}</b> / 共 {stocks.length} 只</>
                ) : (
                  <>共 {stocks.length} 只 · 暂无通过</>
                )}
              </span>
            </div>
            <span className="text-accent-light text-xs">{canslimPoolExpanded ? '▲ 收起' : '▼ 展开'}</span>
          </button>
          {canslimPoolExpanded && (
            <div className="px-3 pb-3 border-t border-border pt-2">
              <div className="flex flex-wrap gap-1.5">
                {stocks.map((st) => (
                  <button
                    key={st.code}
                    onClick={() => setSelectedCode(st.code)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-colors whitespace-nowrap ${
                      selectedCode === st.code
                        ? "bg-blue-600 text-white"
                        : winningMap[st.code]
                        ? "bg-rose-50 border border-rose-200 text-rose-700 hover:bg-rose-100"
                        : "bg-surface border border-border hover:bg-surface-hover"
                    }`}
                  >
                    {winningMap[st.code] && <span className="mr-0.5">🔥</span>}
                    {st.name} <span className="opacity-60">{st.score || "—"}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* ════════════════════════════════════════════ */}
      {/*  板块轮动股池（折叠卡片）                       */}
      {/* ════════════════════════════════════════════ */}
      {sectorPoolLoading ? (
        <div className="text-center py-4 text-accent-light text-xs">
          {sectorPoolBusyMsg ? (
            <span className="animate-pulse">{sectorPoolBusyMsg}</span>
          ) : (
            <span className="animate-pulse">⏳ 加载板块轮动股池...</span>
          )}
        </div>
      ) : sectorPool && sectorPool.stocks ? (
        <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-sm">
          {/* 后台重算提示条（旧股池保留展示，算完自动替换） */}
          {sectorPoolBusy && sectorPoolBusyMsg && (
            <div className="px-3 py-1.5 text-[11px] text-amber-700 bg-amber-50 border-b border-amber-100 animate-pulse">
              {sectorPoolBusyMsg}
            </div>
          )}
          <div className="flex items-center justify-between">
            <button
              onClick={() => setSectorPoolExpanded(!sectorPoolExpanded)}
              className="flex-1 min-w-0 flex items-center gap-2 p-3 hover:bg-surface-hover transition-colors text-left"
            >
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold">📊 板块轮动股池</span>
                <span className={`text-xs font-medium px-2 py-0.5 rounded-full border ${
                  sectorPool.combo_passed > 0
                    ? "bg-rose-50 text-rose-600 border-rose-200"
                    : "bg-gray-50 text-accent-light border-border"
                }`}>
                  {sectorPool.combo_passed > 0 ? (
                    <>🔥 通过 <b>{sectorPool.combo_passed}</b> / 共 {sectorPool.total} 只</>
                  ) : (
                    <>共 {sectorPool.total} 只 · 暂无通过</>
                  )}
                </span>
              </div>
            </button>
            <div className="flex items-center gap-1.5 pr-2 shrink-0">
              <button
                onClick={() => {
                  if (sectorPoolBusy) return;
                  // 清除当天缓存并重新计算股池 + 池内全部个股分析
                  setSectorPoolReq((p) => ({ n: p.n + 1, force: true }));
                }}
                disabled={sectorPoolBusy}
                title="清除当天缓存并重新计算股池 + 池内全部个股分析（后台约 1~3 分钟）"
                className="px-2 py-1 text-[11px] rounded-md border border-border text-accent-light hover:bg-surface-hover hover:text-foreground disabled:opacity-50 disabled:cursor-not-allowed"
              >
                ↻ 重算
              </button>
              <button
                onClick={() => setSectorPoolExpanded(!sectorPoolExpanded)}
                className="text-accent-light text-xs px-1 py-1 hover:text-foreground"
              >
                {sectorPoolExpanded ? '▲ 收起' : '▼ 展开'}
              </button>
            </div>
          </div>
          {sectorPoolExpanded && (
            <div className="px-3 pb-3 border-t border-border pt-2">
              <div className="flex flex-wrap gap-1.5">
                {sectorPool.stocks.map((st: any) => (
                  <button
                    key={st.code}
                    onClick={() => setSelectedCode(st.code)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-colors whitespace-nowrap ${
                      selectedCode === st.code
                        ? "bg-blue-600 text-white"
                        : st.combo_passed
                        ? "bg-rose-50 border border-rose-200 text-rose-700 hover:bg-rose-100"
                        : "bg-surface border border-border hover:bg-surface-hover"
                    }`}
                  >
                    {st.combo_passed && <span className="mr-0.5">🔥</span>}
                    {st.name}
                    {st.best_combo && <span className="opacity-60 ml-1">{st.best_combo}</span>}
                  </button>
                ))}
                {sectorPool.combo_passed === 0 && (
                  <div className="text-xs text-accent-light py-2">暂无股票通过六维形态组合</div>
                )}
              </div>
              {/* 板块标签 */}
              {sectorPool.sectors && sectorPool.sectors.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1.5 text-[10px] text-accent-light/60">
                  <span className="font-medium">板块：</span>
                  {sectorPool.sectors.map((s: string) => (
                    <span key={s} className="px-1.5 py-0.5 rounded bg-black/5">{s}</span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      ) : null}

      {analyzing && (
        <div className="text-center py-10 text-accent-light text-sm">
          <div className="animate-spin inline-block text-2xl mb-2">⏳</div>
          <p>分析 {selectedStock?.name}...</p>
        </div>
      )}

      {!analysis || !ps ? null : (
        <>
          {/* ════════════════════════════════════════════ */}
          {/*  板块一：仓位系数分析                          */}
          {/* ════════════════════════════════════════════ */}
          <section className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
            <h2 className="text-sm font-bold mb-3">📐 仓位系数分析</h2>
            <div className="grid grid-cols-4 gap-3 mb-3">
              {[
                { key: "trend", label: "趋势强度", max: 40 },
                { key: "momentum", label: "动量疲劳", max: 30 },
                { key: "volatility", label: "波动调整", max: 20 },
                { key: "micro", label: "微观结构", max: 10 },
              ].map(({ key, label, max }) => {
                const v = ps[key];
                const sc = v?.score ?? 0;
                const pct = sc / max;
                const barColor = pct >= 0.7 ? "#22c55e" : pct >= 0.4 ? "#eab308" : "#ef4444";
                return (
                  <div key={key} className="rounded-lg bg-black/5 p-3 text-center">
                    <div className="text-xs text-accent-light mb-1">{label}</div>
                    <div className="text-2xl font-bold" style={{ color: barColor }}>{sc}</div>
                    <div className="text-[10px] text-accent-light/60">/ {max}</div>
                    <div className="mt-2 w-full h-2 bg-black/10 rounded-full overflow-hidden">
                      <div className="h-full rounded-full transition-all" style={{ width: `${pct * 100}%`, backgroundColor: barColor }} />
                    </div>
                  </div>
                );
              })}
            </div>
            {/* 综合仓位 */}
            <div className="rounded-lg border border-border bg-white/50 p-3">
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-xs font-medium">综合仓位系数</span>
                <span className="text-sm font-bold" style={{ color: ps.position_ratio >= 0.7 ? "#22c55e" : ps.position_ratio >= 0.4 ? "#eab308" : "#ef4444" }}>
                  {(ps.position_ratio * 100).toFixed(0)}% → {ps.max_positions} 只
                </span>
              </div>
              <div className="w-full h-3 bg-black/10 rounded-full overflow-hidden">
                <div className="h-full rounded-full transition-all" style={{
                  width: `${ps.position_ratio * 100}%`,
                  background: ps.position_ratio >= 0.7
                    ? "linear-gradient(90deg,#22c55e,#16a34a)"
                    : ps.position_ratio >= 0.4
                    ? "linear-gradient(90deg,#eab308,#d97706)"
                    : "linear-gradient(90deg,#ef4444,#dc2626)",
                }} />
              </div>
              <div className="flex justify-between text-[10px] text-accent-light/60 mt-1">
                <span>空仓 0%</span>
                <span>半仓 50%</span>
                <span>满仓 100%</span>
              </div>
            </div>
          </section>

          {/* ════════════════════════════════════════════ */}
          {/*  板块二：形态量价分析                          */}
          {/* ════════════════════════════════════════════ */}
          <section className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
            <h2 className="text-sm font-bold mb-2">📈 形态量价分析</h2>
            {c ? (
              <ReactECharts option={klineOption} style={{ height: 300 }} />
            ) : (
              <div className="text-center py-8 text-accent-light text-xs">暂无K线数据</div>
            )}
            <div className="space-y-2 mt-2">
              <div className="rounded-lg border border-border bg-surface p-2">
                <div className="text-[10px] text-accent-light mb-0.5">成交量</div>
                <ReactECharts option={volOption} style={{ height: 100 }} />
              </div>
              <div className="rounded-lg border border-border bg-surface p-2">
                <div className="text-[10px] text-accent-light mb-0.5">斜率 A5/A10/A20/A30</div>
                <ReactECharts option={slopeOption} style={{ height: 100 }} />
              </div>
              <div className="rounded-lg border border-border bg-surface p-2">
                <div className="text-[10px] text-accent-light mb-0.5">MACD</div>
                <ReactECharts option={macdOption} style={{ height: 100 }} />
              </div>
              <div className="rounded-lg border border-border bg-surface p-2">
                <div className="text-[10px] text-accent-light mb-0.5">RSI</div>
                <ReactECharts option={rsiOption} style={{ height: 100 }} />
              </div>
            </div>
            {/* 当前技术状态摘要 */}
            {c && c.close?.length > 0 && (
              <div className="grid grid-cols-4 gap-2 mt-2">
                {(() => {
                  const last = c.close[c.close.length - 1];
                  const ma5v = c.ma5[c.ma5.length - 1];
                  const ma20v = c.ma20[c.ma20.length - 1];
                  const rsiV = c.rsi[c.rsi.length - 1];
                  const macdV = c.macd.histogram[c.macd.histogram.length - 1];
                  const macdPrev = c.macd.histogram[c.macd.histogram.length - 2];
                  const macdExpanding = macdV !== null && macdPrev !== null
                    ? Math.abs(macdV) >= Math.abs(macdPrev) : false;
                  const momentumLabel = macdV === null ? "-"
                    : macdV > 0
                      ? (macdExpanding ? "↑ 动能增加" : "↓ 动能衰减")
                      : (macdExpanding ? "↓ 动能衰减" : "↑ 动能增加");
                  const momentumColor = macdV !== null && macdV > 0
                    ? (macdExpanding ? "text-rose-500" : "text-amber-500")
                    : (macdExpanding ? "text-amber-500" : "text-emerald-500");
                  const lastVol = c.volume[c.volume.length - 1];
                  const volMa5v = c.vol_ma5?.[c.vol_ma5.length - 1];
                  return (
                    <>
                      <StatChip label="MA5位置" value={ma5v !== null ? `${last > ma5v ? "↑ 上方" : "↓ 下方"}` : "-"} color={last > ma5v ? "text-rose-500" : "text-emerald-500"} />
                      <StatChip label="MA20趋势" value={ma20v !== null ? `${c.ma20[c.ma20.length - 1] > c.ma20[c.ma20.length - 5] ? "↑ 向上" : "↓ 向下"}` : "-"} color={c.ma20?.[c.ma20.length - 1] > c.ma20?.[c.ma20.length - 5] ? "text-rose-500" : "text-emerald-500"} />
                      <StatChip label="RSI(14)" value={rsiV !== null ? `${rsiV} ${rsiV > 70 ? "过热" : rsiV < 30 ? "超跌" : rsiV > 55 ? "偏强" : rsiV < 45 ? "偏弱" : "中性"}` : "-"} color={rsiV !== null && rsiV > 70 ? "text-rose-500" : rsiV !== null && rsiV < 30 ? "text-emerald-500" : "text-foreground"} />
                      <StatChip label="MACD柱" value={macdV !== null ? `${macdV > 0 ? "↑ 多头" : "↓ 空头"}` : "-"} color={macdV > 0 ? "text-rose-500" : "text-emerald-500"} />
                      <StatChip label="量比" value={lastVol && volMa5v ? `${(lastVol / volMa5v).toFixed(1)}x` : "-"} color={lastVol > volMa5v * 1.5 ? "text-rose-500" : lastVol < volMa5v * 0.7 ? "text-emerald-500" : "text-foreground"} />
                      <StatChip label="动能" value={momentumLabel} color={momentumColor} />
                      <StatChip label="数据天数" value={`${c.dates?.length || 0}天`} color="text-foreground" />
                      <StatChip label="最新日期" value={c.dates?.length > 0 ? c.dates[c.dates.length - 1] : "-"} color="text-foreground" />
                      {c.slope?.a5 && (() => {
                        const a5v = c.slope.a5[c.slope.a5.length - 1];
                        const a20v = c.slope.a20?.[c.slope.a20.length - 1];
                        if (a5v == null) return null;
                        return <>
                          <StatChip label="斜率A5" value={a5v != null ? `${a5v > 0 ? "↑" : "↓"} ${a5v}°` : "-"} color={a5v > 0 ? "text-rose-500" : "text-emerald-500"} />
                          <StatChip label="斜率A20" value={a20v != null ? `${a20v > 0 ? "↑" : "↓"} ${a20v}°` : "-"} color={a20v > 0 ? "text-rose-500" : "text-emerald-500"} />
                        </>;
                      })()}
                    </>
                  );
                })()}
              </div>
            )}
          </section>

          {/* ════════════════════════════════════════════ */}
          {/*  板块三：震仓识别                               */}
          {/* ════════════════════════════════════════════ */}
          {analysis?.micro_analysis?.shakeout && (() => {
            const sh = analysis.micro_analysis.shakeout;
            return (
              <section className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
                <h2 className="text-sm font-bold mb-2">🔍 震仓识别</h2>
                <div className="flex items-center gap-3 mb-3">
                  <div className={`text-2xl font-black ${sh.detected ? "text-amber-500" : "text-emerald-500"}`}>
                    {sh.detected ? "⚠ 震仓" : "✅ 正常"}
                  </div>
                  <div className="text-xs text-accent-light">{sh.detail}</div>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <StatChip label="均线交叉次数" value={`${sh.cross_count}次`} color={sh.cross_count >= 2 ? "text-amber-500" : "text-emerald-500"} />
                  <StatChip label="RSI混沌" value={sh.rsi_chaotic ? "是" : "否"} color={sh.rsi_chaotic ? "text-amber-500" : "text-emerald-500"} />
                  <StatChip label="10日振幅" value={`${sh.price_range_pct}%`} color={sh.price_range_pct < 4 ? "text-amber-500" : "text-emerald-500"} />
                </div>
              </section>
            );
          })()}

          {/* ════════════════════════════════════════════ */}
          {/*  板块四：六维形态识别                            */}
          {/* ════════════════════════════════════════════ */}
          {analysis?.micro_analysis?.combos?.results && (
            <section className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
              <h2 className="text-sm font-bold mb-3">
                📐 六维形态识别
                {anyComboPassed ? (
                  <span className="ml-2 text-xs font-normal text-rose-500 bg-rose-50 px-2 py-0.5 rounded-full border border-rose-200">
                    ✅ 命中
                  </span>
                ) : (
                  <span className="ml-2 text-xs font-normal text-accent-light">→ 未命中任何组合</span>
                )}
                {analysis.micro_analysis.combos.best && (
                  <span className="ml-2 text-xs font-normal text-rose-500">
                    · 最佳: {analysis.micro_analysis.combos.best.name} ({analysis.micro_analysis.combos.best.score}分)
                  </span>
                )}
              </h2>
              <div className="space-y-2">
                {analysis.micro_analysis.combos.results.map((combo: any) => (
                  <div key={combo.type} className={`relative rounded-lg border p-3 pl-4 ${combo.passed ? "border-rose-300 bg-rose-50 shadow-sm" : "border-border bg-black/5 opacity-70"}`}
                    style={combo.passed ? { borderLeft: '4px solid #f43f5e' } : {}}
                  >
                    <div className="flex items-center justify-between mb-2">
                      <div className="flex items-center gap-2">
                        <span className={`text-xs font-bold px-1.5 py-0.5 rounded ${combo.passed ? "bg-rose-500 text-white" : "bg-border/60 text-accent-light"}`}>
                          {combo.type.replace("combo_", "#")}
                        </span>
                        <span className="text-sm font-bold">{combo.name}</span>
                        {combo.passed && <span className="text-[10px] font-bold text-rose-500 bg-rose-100 px-1.5 py-0.5 rounded">✅ 命中</span>}
                        <span className={`text-xs font-bold ${combo.passed ? "text-rose-500" : "text-accent-light"}`}>
                          评分 {combo.score}
                        </span>
                      </div>
                      <span className="text-[10px] text-accent-light">核心{combo.core_met}/{combo.core_total} 边缘{combo.edge_met}/{combo.edge_total}</span>
                    </div>
                    {/* 核心条件 */}
                    <div className="mb-1.5">
                      <div className="text-[10px] font-medium text-accent-light mb-1">必要条件</div>
                      <div className="flex flex-wrap gap-1">
                        {combo.core.map((c: any) => (
                          <span key={c.key} className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] border ${
                            c.pass
                              ? "bg-emerald-50 text-emerald-600 border-emerald-200"
                              : "bg-gray-50 text-gray-400 border-gray-200"
                          }`}>
                            {c.pass ? "✓" : "✗"} {c.name} <span className="opacity-50">{c.value}</span>
                          </span>
                        ))}
                      </div>
                    </div>
                    {/* 边缘条件 */}
                    <div>
                      <div className="text-[10px] font-medium text-accent-light mb-1">边缘条件</div>
                      <div className="flex flex-wrap gap-1">
                        {combo.edge.map((e: any) => (
                          <span key={e.key} className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] border ${
                            e.pass
                              ? "bg-blue-50 text-blue-600 border-blue-200"
                              : "bg-gray-50 text-gray-400 border-gray-200"
                          }`}>
                            {e.pass ? "✓" : "✗"} {e.name} <span className="opacity-50">{e.value}</span>
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* ════════════════════════════════════════════ */}
          {/*  板块五：止损止盈（完全匹配策略逻辑）              */}
          {/* ════════════════════════════════════════════ */}
          {c && (() => {
            const cost = parseFloat(stopCost);
            const days = parseInt(stopDays) || 4;
            const latestClose = c.close[c.close.length - 1];
            const atr = c.atr14;
            const atrMult = 1.5;

            // 持有期内最高价
            const holdHigh = Math.max(...c.high.slice(-days));
            // 初始止损 = 买入价 - ATR × 1.5
            const initStop = cost > 0 && atr ? cost - atr * atrMult : null;
            // 当前止损 = max(初始止损, 最高价 - ATR × 1.5)
            const curStop = cost > 0 && atr
              ? Math.max(initStop || 0, holdHigh - atr * atrMult)
              : null;
            const stopDist = curStop && cost > 0 ? ((curStop - cost) / cost * 100).toFixed(1) : null;

            // 开盘止损（≤-5%）
            const openSellPrice = latestClose * 0.95;
            const openSellPct = ((openSellPrice - cost) / cost * 100).toFixed(1);

            // 时间止损
            const remainingDays = Math.max(0, 10 - days);

            // 止盈目标 — base_targets + combo 调整
            const baseTargets: Record<number, number> = {1:6, 2:12, 3:18, 4:22, 5:35, 6:35, 7:35, 8:35, 9:35, 10:35};
            const comboAdj: Record<string, number> = {combo_1: -1, combo_2: 0, combo_3: 2, combo_4: 1, combo_5: 1, combo_6: 0};
            const bestType = analysis?.micro_analysis?.combos?.best?.type;
            const adjust = bestType ? (comboAdj[bestType] || 0) : 0;
            const basePct = baseTargets[days] || 35;
            const targetPct = basePct + adjust;
            const targetPrice = cost > 0 ? cost * (1 + targetPct / 100) : null;

            const curPct = cost > 0 ? ((latestClose - cost) / cost * 100).toFixed(1) : null;
            const riskAmt = curStop && cost > 0 ? cost - curStop : null;
            const rewardAmt = targetPrice && cost > 0 ? targetPrice - cost : null;
            const ratio = riskAmt && riskAmt > 0 && rewardAmt ? (rewardAmt / riskAmt).toFixed(1) : null;

            return (
              <section className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
                <h2 className="text-sm font-bold mb-3">🛑 止损止盈 <span className="text-[10px] font-normal text-accent-light">ATR14×{atrMult} · 完全匹配策略</span></h2>
                <div className="flex gap-3 mb-3">
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs text-accent-light">成本价</span>
                    <input value={stopCost} onChange={e => setStopCost(e.target.value)}
                      placeholder={String(latestClose)} className="w-20 px-2 py-1 text-xs border border-border rounded bg-surface outline-none" />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs text-accent-light">持有天数</span>
                    <select value={stopDays} onChange={e => setStopDays(e.target.value)}
                      className="w-16 px-1.5 py-1 text-xs border border-border rounded bg-surface outline-none">
                      {[1,2,3,4,5,6,7,8,9,10].map(d => <option key={d} value={d}>{d}天</option>)}
                    </select>
                  </div>
                  <div className="text-xs text-accent-light self-center">
                    现价 <b className={parseFloat(curPct||'0') >= 0 ? 'text-rose-500' : 'text-emerald-500'}>{latestClose.toFixed(2)}</b>
                    {curPct ? ` (${parseFloat(curPct) >= 0 ? '+' : ''}${curPct}%)` : ''}
                    {bestType && <span className="ml-2 text-[10px]">组合调整 {adjust >= 0 ? `+${adjust}%` : `${adjust}%`}</span>}
                  </div>
                </div>
                {cost > 0 && atr ? (
                  <div className="grid grid-cols-3 gap-2">
                    <div className="rounded-lg bg-rose-50 border border-rose-200 p-2">
                      <div className="text-[10px] text-rose-600 font-medium mb-1">📉 ATR跟踪止损</div>
                      <div className="text-lg font-black text-rose-600">{curStop?.toFixed(2)}</div>
                      <div className="text-[10px] text-rose-400">初始 {initStop?.toFixed(2)} → 当前 {curStop?.toFixed(2)}<br/>距成本 {stopDist}% · 最高 {holdHigh.toFixed(2)}</div>
                    </div>
                    <div className="rounded-lg bg-amber-50 border border-amber-200 p-2">
                      <div className="text-[10px] text-amber-600 font-medium mb-1">⚠ 开盘止损（≤-5%）</div>
                      <div className="text-lg font-black text-amber-600">{openSellPrice.toFixed(2)}</div>
                      <div className="text-[10px] text-amber-400">低于此价开盘就卖 · 距成本 {openSellPct}%</div>
                    </div>
                    <div className="rounded-lg bg-blue-50 border border-blue-200 p-2">
                      <div className="text-[10px] text-blue-600 font-medium mb-1">📅 时间止损</div>
                      <div className="text-lg font-black text-blue-600">{remainingDays}天</div>
                      <div className="text-[10px] text-blue-400">已持 {days}天 / 最长10天</div>
                    </div>
                    <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-2">
                      <div className="text-[10px] text-emerald-600 font-medium mb-1">🎯 止盈目标</div>
                      <div className="text-lg font-black text-emerald-600">{targetPrice?.toFixed(2)}</div>
                      <div className="text-[10px] text-emerald-400">base {basePct}%{adjust !== 0 ? ` ${adjust >= 0 ? '+' : ''}${adjust}%` : ''} = {targetPct}%{bestType ? ` (${bestType})` : ''}</div>
                    </div>
                    <div className="rounded-lg bg-stone-50 border border-stone-200 p-2">
                      <div className="text-[10px] text-stone-600 font-medium mb-1">📊 ATR14</div>
                      <div className="text-lg font-black text-stone-600">{atr.toFixed(3)}</div>
                      <div className="text-[10px] text-stone-400">止损倍数 {atrMult}</div>
                    </div>
                    <div className="rounded-lg bg-stone-50 border border-stone-200 p-2">
                      <div className="text-[10px] text-stone-600 font-medium mb-1">💡 盈亏比</div>
                      <div className="text-lg font-black text-stone-600">
                        {latestClose > (curStop || 0) ? `1 : ${ratio || '?'}` : '⚠ 已触发'}
                      </div>
                      <div className="text-[10px] text-stone-400">止损 {curStop?.toFixed(2)} → 止盈 {targetPrice?.toFixed(2)}</div>
                    </div>
                  </div>
                ) : (
                  <div className="text-xs text-accent-light text-center py-4">{!cost ? '请输入成本价' : 'ATR数据不足'}</div>
                )}
              </section>
            );
          })()}

          {/* ════════════════════════════════════════════ */}
          {/*  板块六：CANSLIM 八维评分详情                    */}
          {/* ════════════════════════════════════════════ */}
          <section className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
            <h2 className="text-sm font-bold mb-3">
              🎯 八维评分详情 ·{" "}
              <span className={cs?.score >= 6 ? "text-rose-500" : cs?.score >= 3 ? "text-amber-500" : "text-accent-light"}>
                总分 {cs?.score ?? 0}/8
              </span>
            </h2>
            <div className="flex gap-1.5 mb-3">
              {["C", "A", "N", "S", "L", "I", "G", "M"].map((dim) => {
                const d = cs?.details?.[dim];
                const pass = d?.pass === true;
                const cfg = DIM_CFG[dim];
                return (
                  <div
                    key={dim}
                    className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold ${pass ? "text-white" : "text-accent-light bg-border/50"}`}
                    style={{ backgroundColor: pass ? cfg?.color : undefined }}
                    title={`${cfg?.label}: ${pass ? "✅" : "❌"} ${d?.value ?? ""}`}
                  >
                    {dim}
                  </div>
                );
              })}
            </div>
            {cs?.details && (
              <div className="space-y-1.5">
                {["C", "A", "N", "S", "L", "I", "M", "G"].map((dim) => {
                  const d = cs.details[dim];
                  if (!d) return null;
                  const pass = d.pass === true;
                  const cfg = DIM_CFG[dim];
                  let valueStr = d.value ?? d.roe ?? d.desc ?? "";
                  let extra = "";
                  if (dim === "A" && d.roe) extra = `ROE${d.roe} CAGR${d.avg_growth_5yr || "?"}`;
                  if (dim === "N" && d.near_high_ratio) extra = `距高${((1 - d.near_high_ratio) * 100).toFixed(0)}% · 涨${((d.gain_from_low ?? 0) * 100).toFixed(0)}%`;
                  if (dim === "L" && d.sector_name) extra = `${d.sector_name} ${d.sector_rank}/${d.sector_count}`;
                  if (dim === "L" && d.global_rps) extra += ` · 全场RPS ${d.global_rps}`;
                  if (dim === "L" && extra.startsWith("·")) extra = extra.slice(2);
                  if (dim === "I" && d.momentum_annualized != null) {
                    extra = `年化${d.momentum_annualized}% R²=${d.momentum_r2}`;
                  }

                  return (
                    <div key={dim} className="flex items-center gap-2 text-xs">
                      <span
                        className={`shrink-0 w-5 h-5 rounded flex items-center justify-center text-[10px] font-bold text-white ${pass ? "" : "opacity-50"}`}
                        style={{ backgroundColor: cfg?.color }}
                      >
                        {dim}
                      </span>
                      <span className={pass ? "text-emerald-600" : "text-rose-400"}>{pass ? "✔" : "✘"}</span>
                      <span className="font-medium text-foreground/80">{cfg?.label}</span>
                      <span className="ml-auto text-accent-light text-right max-w-[200px] truncate" title={valueStr}>
                        {valueStr}
                      </span>
                      {extra && <span className="text-accent-light/60 text-[10px] hidden sm:inline">{extra}</span>}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

/* ─── 小组件：状态标签 ─────────────────── */
function StatChip({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div className="rounded-lg bg-black/5 p-2 text-xs">
      <div className="text-accent-light mb-0.5">{label}</div>
      <div className={`font-bold text-sm ${color}`}>{value}</div>
    </div>
  );
}
