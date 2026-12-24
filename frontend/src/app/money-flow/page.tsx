"use client";

import { useState, useEffect, useMemo } from "react";
import dynamic from "next/dynamic";
import { getApiUrl } from "@/lib/get-api-url";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });
const API = getApiUrl();

/* ─── 实用函数 ───────────────────────────── */
const fmtDate = (d: string) => d ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}` : "";
/* fmtWan 的输入单位是「万元」（用于 today_flow 等已是万元的字段） */
const fmtWan = (v: number) => v >= 10000 ? `${(v / 10000).toFixed(2)}亿` : `${v.toFixed(0)}万`;
/* fmtMoney 的输入单位是「元」（用于 cost_analysis 的金额字段） */
const fmtMoney = (v: number | null | undefined) => {
  if (v == null) return "—";
  const abs = Math.abs(v);
  if (abs >= 1e8) return `${(v / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${(v / 1e4).toFixed(0)}万`;
  return `${v.toFixed(0)}元`;
};
const fmtPrice = (v: number | null | undefined) => (v == null ? "—" : `${v}元`);

/* ═══════════════════════════════════════════ */
/*  主组件                                       */
/* ═══════════════════════════════════════════ */
export default function MoneyFlowPage() {
  const [code, setCode] = useState("600519");
  const [inputCode, setInputCode] = useState("600519");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [warning, setWarning] = useState("");

  /* ─── 获取数据 ─── */
  const fetchData = async (stockCode: string, forceRefresh = false) => {
    setLoading(true);
    setError("");
    setWarning("");
    try {
      // 添加时间戳防止浏览器缓存，forceRefresh=true时强制刷新后端缓存
      const ts = Date.now();
      const refreshParam = forceRefresh ? '&refresh=1' : '';
      const res = await fetch(`${API}/api/money-flow/analysis?code=${stockCode}${refreshParam}&_t=${ts}`);
      const d = await res.json();
      if (d.error) {
        setError(d.error);
      } else {
        setData(d);
        if (d.warning) {
          setWarning(d.warning);
        }
      }
    } catch (e: any) {
      setError(e.message || "请求失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (code) fetchData(code);
  }, [code]);

  const handleSearch = () => {
    const c = inputCode.trim();
    if (c && c.length === 6) {
      setCode(c);
    }
  };

  /* ─── 切图辅助（只取最近60天） ─── */
  const _sl = (arr: any[]) => arr?.length > 60 ? arr.slice(-60) : arr;

  /* ─── K线图 ─── */
  const klineOption = useMemo(() => {
    if (!data?.chart) return null;
    const c = data.chart;
    const dates = _sl(c.dates).map((d: string) => d.slice(5));
    const ohlc = _sl(c.open).map((_: number, i: number) => [
      _sl(c.open)[i], _sl(c.close)[i], _sl(c.low)[i], _sl(c.high)[i],
    ]);
    return {
      animation: false,
      grid: { left: 60, right: 20, top: 28, bottom: 8 },
      tooltip: {
        trigger: "axis" as const,
        confine: true,
        formatter: function (params: any[]) {
          if (!params?.length) return "";
          const p = params[0];
          const idx = p.dataIndex;
          const o = _sl(c.open)[idx];
          const cl = _sl(c.close)[idx];
          const hi = _sl(c.high)[idx];
          const lo = _sl(c.low)[idx];
          return `<div style="font-size:11px;line-height:1.6">
            <b>${_sl(c.dates)[idx]}</b><br/>
            开: ${o.toFixed(2)} 收: ${cl.toFixed(2)}<br/>
            高: ${hi.toFixed(2)} 低: ${lo.toFixed(2)}
          </div>`;
        },
      },
      legend: {
        data: [{ name: 'MA5', icon: 'line' }, { name: 'MA10', icon: 'line' }, { name: 'MA20', icon: 'line' }, { name: 'MA60', icon: 'line' }],
        top: 0, left: 10, itemWidth: 16, itemHeight: 10, textStyle: { fontSize: 10 },
      },
      xAxis: { type: "category" as const, data: dates, axisLabel: { show: false }, axisLine: { show: false } },
      yAxis: { type: "value" as const, scale: true, splitLine: { lineStyle: { color: "#f0f0f0" } }, axisLabel: { fontSize: 9 } },
      series: [
        {
          type: "candlestick" as const,
          data: ohlc,
          itemStyle: { color: "#ef4444", color0: "#22c55e", borderColor: "#ef4444", borderColor0: "#22c55e" },
        },
        { type: "line" as const, data: _sl(c.ma5).map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#facc15", width: 1 }, name: "MA5" },
        { type: "line" as const, data: _sl(c.ma10).map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#ef4444", width: 1 }, name: "MA10" },
        { type: "line" as const, data: _sl(c.ma20).map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#22c55e", width: 1 }, name: "MA20" },
        { type: "line" as const, data: _sl(c.ma60).map((v: any) => v === null ? null : v), smooth: true, symbol: "none", lineStyle: { color: "#a855f7", width: 1 }, name: "MA60" },
      ],
    };
  }, [data]);

  /* ─── 资金流入流出对比图 ─── */
  const fundFlowOption = useMemo(() => {
    if (!data?.fund_flow) return null;
    const flow = _sl(data.fund_flow);
    const dates = flow.map((d: any) => d.date.slice(5));
    const institutional = flow.map((d: any) => ((d.super_net + d.large_net) / 1e4).toFixed(2));
    const retail = flow.map((d: any) => ((d.mid_net + d.small_net) / 1e4).toFixed(2));

    return {
      animation: false,
      grid: { left: 60, right: 20, top: 28, bottom: 24 },
      tooltip: {
        trigger: "axis" as const,
        confine: true,
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const d = params[0].axisValue;
          let html = `<div style="font-size:11px;line-height:1.6"><b>${d}</b><br/>`;
          params.forEach((p: any) => {
            const color = p.seriesName === "主力净流入" ? "#ef4444" : "#3b82f6";
            html += `<span style="color:${color}">${p.seriesName}: ${p.value}万</span><br/>`;
          });
          html += `</div>`;
          return html;
        },
      },
      legend: {
        data: [{ name: '主力净流入', icon: 'rect' }, { name: '散户净流入', icon: 'rect' }],
        top: 0, left: 10, itemWidth: 16, itemHeight: 10, textStyle: { fontSize: 10 },
      },
      xAxis: {
        type: "category" as const,
        data: dates,
        axisLabel: { fontSize: 9, interval: Math.max(1, Math.floor(dates.length / 6)) },
        axisLine: { lineStyle: { color: "#e4e4e7" } },
      },
      yAxis: {
        type: "value" as const,
        splitLine: { lineStyle: { color: "#f0f0f0" } },
        axisLabel: { fontSize: 9, formatter: (v: number) => `${v}万` },
      },
      series: [
        {
          name: "主力净流入",
          type: "bar" as const,
          data: institutional.map((v: string) => ({
            value: parseFloat(v),
            itemStyle: { color: parseFloat(v) >= 0 ? "#ef4444" : "#22c55e" },
          })),
        },
        {
          name: "散户净流入",
          type: "bar" as const,
          data: retail.map((v: string) => ({
            value: parseFloat(v),
            itemStyle: { color: parseFloat(v) >= 0 ? "#3b82f6" : "#f97316" },
          })),
        },
      ],
    };
  }, [data]);

  /* ─── 主力/散户累计净流入趋势图 ─── */
  const cumsumOption = useMemo(() => {
    if (!data?.cost_analysis?.daily_cumsum) return null;
    const { dates, institutional, retail } = data.cost_analysis.daily_cumsum;
    const slicedDates = _sl(dates).map((d: string) => d.slice(5));

    return {
      animation: false,
      grid: { left: 60, right: 20, top: 28, bottom: 24 },
      tooltip: {
        trigger: "axis" as const,
        confine: true,
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const d = params[0].axisValue;
          let html = `<div style="font-size:11px;line-height:1.6"><b>${d}</b><br/>`;
          params.forEach((p: any) => {
            const color = p.seriesName === "主力累计" ? "#ef4444" : "#3b82f6";
            html += `<span style="color:${color}">${p.seriesName}: ${p.value}万</span><br/>`;
          });
          html += `</div>`;
          return html;
        },
      },
      legend: {
        data: [{ name: '主力累计', icon: 'line' }, { name: '散户累计', icon: 'line' }],
        top: 0, left: 10, itemWidth: 16, itemHeight: 10, textStyle: { fontSize: 10 },
      },
      xAxis: {
        type: "category" as const,
        data: slicedDates,
        axisLabel: { fontSize: 9, interval: Math.max(1, Math.floor(slicedDates.length / 6)) },
        axisLine: { lineStyle: { color: "#e4e4e7" } },
      },
      yAxis: {
        type: "value" as const,
        splitLine: { lineStyle: { color: "#f0f0f0" } },
        axisLabel: { fontSize: 9, formatter: (v: number) => `${v}万` },
      },
      series: [
        {
          name: "主力累计",
          type: "line" as const,
          data: _sl(institutional),
          smooth: true,
          symbol: "none",
          lineStyle: { color: "#ef4444", width: 2 },
          areaStyle: { color: "rgba(239, 68, 68, 0.1)" },
        },
        {
          name: "散户累计",
          type: "line" as const,
          data: _sl(retail),
          smooth: true,
          symbol: "none",
          lineStyle: { color: "#3b82f6", width: 2 },
          areaStyle: { color: "rgba(59, 130, 246, 0.1)" },
        },
      ],
    };
  }, [data]);

  /* ─── 主力买卖均价对比图 ─── */
  const costOption = useMemo(() => {
    if (!data?.cost_analysis?.recent_20d) return null;
    const ca = data.cost_analysis.recent_20d;
    const currentPrice = ca.current_price ?? (data.chart?.close?.slice(-1)[0] || 0);

    // 价格为 null（该方向区间内未发生）时用 0 占位，并在标签上标记
    const buyP = ca.inst_buy_price ?? 0;
    const sellP = ca.inst_sell_price ?? 0;

    return {
      animation: false,
      grid: { left: 70, right: 20, top: 28, bottom: 8 },
      tooltip: {
        trigger: "axis" as const,
        confine: true,
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const idx = params[0].dataIndex;
          const rows = [
            ["主力净买入均价", ca.inst_buy_price, ca.inst_buy_days, ca.inst_buy_amount],
            ["主力净卖出均价", ca.inst_sell_price, ca.inst_sell_days, ca.inst_sell_amount],
            ["当前价格", currentPrice, null, null],
          ];
          const r = rows[idx];
          if (!r) return "";
          let html = `<div style="font-size:11px;line-height:1.6">`;
          html += `<b>${r[0]}</b><br/>`;
          html += r[1] == null ? `区间内无此类交易日<br/>` : `价格: ${r[1]} 元<br/>`;
          if (r[2] != null) html += `天数: ${r[2]} 天<br/>`;
          if (r[3] != null) html += `金额: ${(r[3] / 1e8).toFixed(2)} 亿<br/>`;
          html += `</div>`;
          return html;
        },
      },
      xAxis: {
        type: "category" as const,
        data: ["主力净买入均价", "主力净卖出均价", "当前价格"],
        axisLabel: { fontSize: 10 },
      },
      yAxis: {
        type: "value" as const,
        scale: true,
        splitLine: { lineStyle: { color: "#f0f0f0" } },
        axisLabel: { fontSize: 9, formatter: (v: number) => `${v}元` },
      },
      series: [
        {
          type: "bar" as const,
          barWidth: "45%",
          data: [
            { value: buyP, itemStyle: { color: "#ef4444" } },
            { value: sellP, itemStyle: { color: "#22c55e" } },
            { value: currentPrice, itemStyle: { color: "#f97316" } },
          ],
          label: {
            show: true,
            position: "top" as const,
            formatter: (p: any) => {
              if (p.dataIndex === 0 && ca.inst_buy_price == null) return "—";
              if (p.dataIndex === 1 && ca.inst_sell_price == null) return "—";
              return `${p.value}元`;
            },
            fontSize: 11,
          },
        },
      ],
    };
  }, [data]);

  /* ─── 主力/散户成本走势（滚动20日折线） ─── */
  const costTrendOption = useMemo(() => {
    if (!data?.cost_analysis?.cost_series?.dates?.length) return null;
    const cs = data.cost_analysis.cost_series;
    const dates = cs.dates.map((d: string) =>
      d && d.length === 8 ? `${d.slice(4, 6)}-${d.slice(6, 8)}` : d
    );

    return {
      animation: false,
      grid: { left: 62, right: 20, top: 30, bottom: 24 },
      tooltip: {
        trigger: "axis" as const,
        confine: true,
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const idx = params[0].dataIndex;
          let html = `<div style="font-size:11px;line-height:1.6"><b>${cs.dates[idx]}</b><br/>`;
          params.forEach((p: any) => {
            if (p.value == null) return;
            html += `${p.marker}${p.seriesName}: <b>${p.value}元</b><br/>`;
          });
          const iv = cs.inst[idx], rv = cs.retail[idx];
          if (iv != null && rv != null) {
            const diff = (iv - rv).toFixed(2);
            html += `<span style="color:#888">主力 − 散户 = ${diff}元</span><br/>`;
            html += `<span style="color:#888">${
              iv < rv ? "主力买得更便宜" : "散户买得更便宜"
            }</span>`;
          }
          html += `</div>`;
          return html;
        },
      },
      legend: {
        data: ["主力成本", "散户成本", "股价"],
        top: 0, left: 10, itemWidth: 16, itemHeight: 10, textStyle: { fontSize: 10 },
      },
      xAxis: {
        type: "category" as const,
        data: dates,
        axisLabel: {
          fontSize: 9,
          interval: Math.max(0, Math.floor(dates.length / 8) - 1),
        },
        axisLine: { lineStyle: { color: "#e5e7eb" } },
      },
      yAxis: {
        type: "value" as const,
        scale: true,
        splitLine: { lineStyle: { color: "#f0f0f0" } },
        axisLabel: { fontSize: 9, formatter: (v: number) => `${v}元` },
      },
      series: [
        {
          name: "主力成本", type: "line" as const, data: cs.inst,
          smooth: true, symbol: "none", connectNulls: false,
          lineStyle: { width: 2, color: "#ef4444" },
          itemStyle: { color: "#ef4444" },
        },
        {
          name: "散户成本", type: "line" as const, data: cs.retail,
          smooth: true, symbol: "none", connectNulls: false,
          lineStyle: { width: 2, color: "#3b82f6" },
          itemStyle: { color: "#3b82f6" },
        },
        {
          name: "股价", type: "line" as const, data: cs.price,
          smooth: true, symbol: "none",
          lineStyle: { width: 1.5, color: "#f97316", type: "dashed" as const },
          itemStyle: { color: "#f97316" },
        },
      ],
    };
  }, [data]);

  /* ─── 加载状态 ─── */
  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh] text-accent-light text-sm">
        <div className="text-center">
          <div className="animate-spin text-4xl mb-3">⏳</div>
          加载资金流向数据...
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center justify-center min-h-[60vh] text-accent-light text-sm">
        <div className="text-center">
          <p className="text-3xl mb-2">❌</p>
          <p>{error}</p>
          <button
            onClick={() => fetchData(code)}
            className="mt-4 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
          >
            重试
          </button>
        </div>
      </div>
    );
  }

  if (!data) return null;

  const ca = data.cost_analysis?.recent_20d;
  const tf = data.today_flow;

  return (
    <div className="space-y-4 pb-8">
      {/* ═══ 标题 + 搜索 ═══ */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">💰 资金流向分析</h1>
          <p className="text-sm text-accent-light mt-1">
            东财数据源 · 主力/散户成本对比 · 120日四档资金流
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 bg-surface border border-border rounded-lg px-3 py-1.5">
            <input
              value={inputCode}
              onChange={(e) => setInputCode(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleSearch()}
              placeholder="输入股票代码"
              className="w-24 text-xs bg-transparent outline-none"
            />
            <button onClick={handleSearch} className="text-xs text-accent font-medium">
              分析
            </button>
          </div>
          <button
            onClick={() => fetchData(code, true)}
            disabled={loading}
            className="ml-1.5 px-2 py-1 text-xs border border-border rounded-lg hover:bg-surface-hover disabled:opacity-50"
          >
            🔄 刷新
          </button>
        </div>
      </div>

      {/* ═══ 警告信息 ═══ */}
      {warning && (
        <div className="rounded-xl border border-yellow-300 bg-yellow-50 p-3 text-sm text-yellow-800">
          ⚠️ {warning}
        </div>
      )}

      {/* ═══ 今日资金流概览 ═══ */}
      {tf && Object.keys(tf).length > 0 && (
        <div className="grid grid-cols-3 gap-3">
          <div className="rounded-xl border border-border bg-surface p-4 text-center">
            <div className="text-xs text-accent-light mb-1">今日主力净流入</div>
            <div className={`text-2xl font-bold ${tf.total_main >= 0 ? "text-rose-600" : "text-green-600"}`}>
              {tf.total_main >= 0 ? "+" : ""}{tf.total_main}万
            </div>
          </div>
          <div className="rounded-xl border border-border bg-surface p-4 text-center">
            <div className="text-xs text-accent-light mb-1">今日散户净流入</div>
            <div className={`text-2xl font-bold ${tf.total_retail >= 0 ? "text-blue-600" : "text-orange-600"}`}>
              {tf.total_retail >= 0 ? "+" : ""}{tf.total_retail}万
            </div>
          </div>
          <div className="rounded-xl border border-border bg-surface p-4 text-center">
            <div className="text-xs text-accent-light mb-1">今日机构净流入</div>
            <div className={`text-2xl font-bold ${tf.total_institutional >= 0 ? "text-rose-600" : "text-green-600"}`}>
              {tf.total_institutional >= 0 ? "+" : ""}{tf.total_institutional}万
            </div>
          </div>
        </div>
      )}

      {/* ═══ 20日主力买卖均价 ═══ */}
      {ca && (
        <div className="rounded-xl border border-border bg-surface p-4">
          <div className="flex items-baseline justify-between mb-3">
            <h2 className="text-sm font-bold">📊 近20日主力买卖均价</h2>
            <span className="text-xs text-accent-light">
              {ca.date_start && ca.date_end ? `${ca.date_start} ~ ${ca.date_end}` : ""}
            </span>
          </div>

          <div className="grid grid-cols-4 gap-4">
            {/* 主力净买入均价 */}
            <div>
              <div className="text-xs text-accent-light">主力净买入均价</div>
              <div className="text-lg font-bold text-rose-600">
                {fmtPrice(ca.inst_buy_price)}
              </div>
              <div className="text-xs text-accent-light/70 mt-0.5">
                {ca.inst_buy_days ?? 0}天 · {fmtMoney(ca.inst_buy_amount)}
              </div>
            </div>

            {/* 主力净卖出均价 */}
            <div>
              <div className="text-xs text-accent-light">主力净卖出均价</div>
              <div className="text-lg font-bold text-green-600">
                {fmtPrice(ca.inst_sell_price)}
              </div>
              <div className="text-xs text-accent-light/70 mt-0.5">
                {ca.inst_sell_days ?? 0}天 · {fmtMoney(ca.inst_sell_amount)}
              </div>
            </div>

            {/* 买卖价差 */}
            <div>
              <div className="text-xs text-accent-light">买卖价差</div>
              <div className={`text-lg font-bold ${
                ca.inst_spread == null ? "text-accent-light"
                  : ca.inst_spread > 0 ? "text-rose-600" : "text-green-600"
              }`}>
                {ca.inst_spread == null ? "—" : `${ca.inst_spread > 0 ? "+" : ""}${ca.inst_spread}元`}
              </div>
              <div className="text-xs text-accent-light/70 mt-0.5">
                {ca.inst_spread == null
                  ? "缺一个方向"
                  : ca.inst_spread > 0 ? "卖价高于买价" : "卖价低于买价"}
              </div>
            </div>

            {/* 主力净流入 */}
            <div>
              <div className="text-xs text-accent-light">主力累计净流入</div>
              <div className={`text-lg font-bold ${
                (ca.inst_net ?? 0) >= 0 ? "text-rose-600" : "text-green-600"
              }`}>
                {fmtMoney(ca.inst_net)}
              </div>
              <div className="text-xs text-accent-light/70 mt-0.5">
                现价 {ca.current_price}元
                {ca.inst_vs_price != null &&
                  `（较买均价 ${ca.inst_vs_price > 0 ? "+" : ""}${ca.inst_vs_price}%）`}
              </div>
            </div>
          </div>

          {/* 口径提示 */}
          <div className="mt-3 text-xs text-accent-light/70 leading-relaxed">
            「净买入均价」= 区间内所有<b>净买入日</b>按金额加权的成交均价，
            衡量主力在哪些价位吸筹；<b>不等于持仓成本</b>（区间前的底仓未计入）。
            {ca.inst_spread != null && ca.inst_spread > 0 && (
              <span className="text-rose-600">
                {" "}本期卖价高于买价 {ca.inst_spread} 元，主力在高抛低吸。
              </span>
            )}
          </div>

          {/* 均价对比图 */}
          <div className="mt-4">
            <ReactECharts
              option={costOption}
              style={{ height: 200 }}
              opts={{ renderer: "svg" }}
            />
          </div>
        </div>
      )}

      {/* ═══ 主力/散户成本走势（折线） ═══ */}
      {costTrendOption && (
        <div className="rounded-xl border border-border bg-surface p-4">
          <div className="flex items-baseline justify-between mb-3">
            <h2 className="text-sm font-bold">📉 主力/散户成本走势（滚动20日）</h2>
            <span className="text-xs text-accent-light">线更低 = 买得更便宜</span>
          </div>
          <ReactECharts
            option={costTrendOption}
            style={{ height: 260 }}
            opts={{ renderer: "svg" }}
          />
          <div className="mt-2 text-xs text-accent-light/70 leading-relaxed">
            「成本」= 截至该日、回看 20 个交易日内<b>净买入日</b>的金额加权均价。
            红线（主力）低于蓝线（散户）说明主力买得比散户便宜；
            股价跌破两条线时主力和散户同时浮亏。
          </div>
        </div>
      )}

      {/* ═══ K线图 ═══ */}
      <div className="rounded-xl border border-border bg-surface p-4">
        <h2 className="text-sm font-bold mb-3">📈 K线走势（近60日）</h2>
        <ReactECharts
          option={klineOption}
          style={{ height: 300 }}
          opts={{ renderer: "svg" }}
        />
      </div>

      {/* ═══ 资金流入流出对比图 ═══ */}
      <div className="rounded-xl border border-border bg-surface p-4">
        <h2 className="text-sm font-bold mb-3">💰 资金流入流出对比（近60日）</h2>
        <ReactECharts
          option={fundFlowOption}
          style={{ height: 250 }}
          opts={{ renderer: "svg" }}
        />
      </div>

      {/* ═══ 主力/散户累计净流入趋势 ═══ */}
      <div className="rounded-xl border border-border bg-surface p-4">
        <h2 className="text-sm font-bold mb-3">📊 主力/散户累计净流入趋势（近20日）</h2>
        <ReactECharts
          option={cumsumOption}
          style={{ height: 250 }}
          opts={{ renderer: "svg" }}
        />
      </div>

      {/* ═══ 数据说明 ═══ */}
      <div className="rounded-xl border border-border bg-surface p-4">
        <h2 className="text-sm font-bold mb-3">📝 数据说明</h2>
        <div className="text-xs text-accent-light space-y-2">
          <p><b>主力</b> = 超大单 + 大单（单笔成交额 ≥ 20万元）</p>
          <p><b>散户</b> = 中单 + 小单（单笔成交额 &lt; 20万元）</p>
          <p>
            <b>主力净买入均价</b> = 近20日所有「主力净买入日」按净流入金额加权的成交均价，
            反映主力在哪些价位吸筹
          </p>
          <p>
            <b>主力净卖出均价</b> = 近20日所有「主力净卖出日」按净流出金额加权的成交均价，
            反映主力在哪些价位派发
          </p>
          <p>
            <b>买卖价差</b> = 净卖出均价 − 净买入均价。
            为正说明主力在更高的价位卖出（高抛低吸），为负则相反
          </p>
          <p className="text-accent-light/70">
            ⚠️ <b>注意</b>：这里的「均价」<u>不等于持仓成本</u> ——
            区间之前建立的底仓不参与计算，东财日级数据也未拆分买入额/卖出额，
            因此无法还原真实的持仓成本，请只把它当作「主力近期操作价位」的参考
          </p>
          <p className="text-accent-light/70">
            ⚠️ 散户净流入恒等于 −主力净流入（有买必有卖），
            所以「散户净买入均价」在数值上等同于「主力净卖出均价」，这是资金流的镜像关系
          </p>
          <p><b>数据源</b>：东方财富 push2 / push2his 资金流接口（东财数据）</p>
          <p><b>更新频率</b>：日级数据每日收盘后更新，分钟级数据盘中实时更新</p>
        </div>
      </div>
    </div>
  );
}
