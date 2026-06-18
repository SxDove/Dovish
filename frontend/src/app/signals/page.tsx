"use client";

import { useState, useEffect, useMemo } from "react";
import dynamic from "next/dynamic";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });
const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

interface CanslimStock { code: string; name: string; }

export default function SignalsPage() {
  const [code, setCode] = useState("");
  const [input, setInput] = useState("");
  const [panel, setPanel] = useState<any>(null);
  const [marketOv, setMarketOv] = useState<any>(null);
  const [sectorData, setSectorData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [canslimStocks, setCanslimStocks] = useState<CanslimStock[]>([]);
  const [availableDates, setAvailableDates] = useState<any[]>([]);
  const [currentDate, setCurrentDate] = useState("");
  const [showDatePicker, setShowDatePicker] = useState(false);
  const [stockVerdicts, setStockVerdicts] = useState<Record<string, string>>({});
  const actionColor = (act: string) =>
    act === "买入" || act === "持有" ? "bg-rose-50 border-rose-200 text-rose-600" :
    act === "减半" ? "bg-amber-50 border-amber-200 text-amber-600" :
    act === "卖出" ? "bg-emerald-50 border-emerald-200 text-emerald-600" :
    "bg-stone-50 border-stone-200 text-stone-400";

  const fetchCanslimStocks = async (d?: string) => {
    try {
      let url = `${API}/api/canslim/screen`;
      if (d) url += `?date=${d}`;
      const res = await fetch(url);
      const data = await res.json();
      const stocks = (data.stocks || []).map((s: any) => ({ code: s.code, name: s.name }));
      setCanslimStocks(stocks);
      // 批量拉取个股结论颜色
      stocks.forEach((st: any) => {
        const pUrl = `${API}/api/signals/panel?code=${st.code}${d ? `&date=${d}` : ''}`;
        fetch(pUrl).then(r => r.json()).then(p => {
          if (p?.signals?.verdict?.action) {
            setStockVerdicts(prev => ({ ...prev, [st.code]: p.signals.verdict.action }));
          }
        }).catch(() => {});
      });
      if (stocks.length > 0 && !code) {
        setCode(stocks[0].code); setInput(stocks[0].code);
        fetchPanel(stocks[0].code, d);
      }
    } catch (_) {}
  };

  const fetchPanel = async (c: string, d?: string) => {
    setLoading(true);
    try {
      let url = `${API}/api/signals/panel?code=${c}`;
      if (d) url += `&date=${d}`;
      const res = await fetch(url);
      const data = await res.json();
      setPanel(data);
      if (data?.signals?.verdict?.action) {
        setStockVerdicts(prev => ({ ...prev, [c]: data.signals.verdict.action }));
      }
    } catch (_) {} finally { setLoading(false); }
  };

  useEffect(() => {
    fetchCanslimStocks();
    fetch(`${API}/api/canslim/dates`).then(r => r.json()).then(d => { setAvailableDates(d.dates || []); }).catch(() => {});
    fetch(`${API}/api/signals/market`).then(r => r.json()).then(d => { setMarketOv(d); }).catch(() => {});
    fetch(`${API}/api/canslim/sectors`).then(r => r.json()).then(d => { setSectorData(d); }).catch(() => {});
  }, []);

  const s = panel?.signals || {};
  const verdict = s.verdict;
  const act = verdict?.action || verdict?.decision || "观望";
  const actColor = act === "买入" || act === "持有" ? "bg-rose-50 border-rose-200 text-rose-600" : act === "减半" ? "bg-amber-50 border-amber-200 text-amber-600" : act === "卖出" ? "bg-emerald-50 border-emerald-200 text-emerald-600" : "bg-stone-50 border-stone-200 text-stone-400";
  const dateLabels = (s.dates || []).slice(-60).map((d: string, i: number) => i % 10 === 0 ? d.slice(2) : "");

  // 情感标签
  const macd = s.macd || {}; const mh = macd.histogram || 0; const me = macd.histogram_expanding;
  const macdTxt = mh > 0 ? "向上" : mh < 0 ? "向下" : "走平";
  const macdClr = mh > 0 && me ? "text-rose-500" : mh < 0 && me ? "text-emerald-500" : "text-foreground";

  const rv = s.rsi?.value || 50;
  const rsiTxt = rv >= 70 ? "过热小心" : rv <= 30 ? "超跌机会" : rv >= 55 ? "偏强" : rv <= 45 ? "偏弱" : "中性";
  const rsiClr = rv >= 70 ? "text-emerald-500" : rv <= 30 ? "text-rose-500" : rv >= 55 ? "text-rose-500" : rv <= 45 ? "text-emerald-500" : "text-foreground";

  const sk = s.stoch?.k || 50; const sd = s.stoch?.d || 50;
  const stochTxt = sk < 20 ? "超卖反弹" : sk > 80 ? "超买回调" : sk > sd ? "可做多" : sk < sd ? "可做空" : "中性";
  const stochClr = sk < 20 ? "text-rose-500" : sk > 80 ? "text-emerald-500" : sk > sd ? "text-rose-500" : sk < sd ? "text-emerald-500" : "text-foreground";

  const vr = s.volume?.ratio || 1;
  const volTxt = vr > 1.5 ? "放量配合" : vr > 1.2 ? "温和放量" : vr < 0.5 ? "缩量冷清" : "量能正常";
  const volClr = vr > 1.5 ? "text-rose-500" : vr < 0.5 ? "text-emerald-500" : "text-foreground";

  const av = s.adx?.value || 0; const ad = s.adx?.direction || "";
  const adxTxt = av >= 25 ? (ad === "偏多" ? "趋势上行" : "趋势下行") : "震荡盘整";
  const adxClr = av >= 25 && ad === "偏多" ? "text-rose-500" : av >= 25 && ad === "偏空" ? "text-emerald-500" : "text-foreground";

  const delTxt = s.delta?.side || "-";
  const delClr = delTxt.includes("买入") ? "text-rose-500" : delTxt.includes("卖出") ? "text-emerald-500" : "text-foreground";

  const dimCard = (label: string, value: any, color: string, extra?: string) => (
    <div className="rounded-lg bg-black/5 p-3 text-xs">
      <div className="text-accent-light mb-0.5">{label}</div>
      <div className="flex items-center gap-1.5">
        <span className={"font-bold text-sm " + color}>{value}</span>
        {extra && <span className="text-accent-light/60">{extra}</span>}
      </div>
    </div>
  );

  const ewoOption = useMemo(() => {
    const ewo = s.ewo?.raw || [];
    if (!ewo.length) return null;
    return { grid: { left: 50, right: 16, top: 10, bottom: 24 }, xAxis: { type: "category" as const, data: dateLabels, axisLabel: { fontSize: 9, interval: 0 } }, yAxis: { type: "value" as const, splitLine: { lineStyle: { color: "#e4e4e7" } } }, series: [{ type: "bar", data: ewo.slice(-60).map((v: number) => ({ value: Number(v.toFixed(2)), itemStyle: { color: v >= 0 ? "#f43f5e" : "#22c55e" } })) }] };
  }, [s.ewo?.raw, dateLabels.join()]);

  const trendOption = useMemo(() => {
    const ama = s.trend?.raw_ama || []; const close = s.trend?.raw_close || [];
    if (!ama.length) return null;
    return { grid: { left: 50, right: 20, top: 10, bottom: 28 }, xAxis: { type: "category" as const, data: dateLabels, axisLabel: { fontSize: 9, interval: 0 } }, yAxis: { type: "value" as const, scale: true, splitLine: { lineStyle: { color: "#f0f0f0" } } }, series: [{ type: "line", data: close.slice(-60).map((v: number) => Number(v.toFixed(2))), smooth: false, lineStyle: { color: "#1c1917", width: 1.5 }, symbol: "circle", symbolSize: 2 }, { type: "line", data: ama.slice(-60).map((v: number) => Number(v.toFixed(2))), smooth: true, lineStyle: { color: "#3b82f6", width: 2 }, symbol: "none" }] };
  }, [s.trend?.raw_ama, s.trend?.raw_close, dateLabels.join()]);

  const perOption = useMemo(() => {
    const gap = s.per?.raw_gap_z || [];
    if (!gap.length) return null;
    return { grid: { left: 50, right: 16, top: 10, bottom: 24 }, xAxis: { type: "category" as const, data: dateLabels, axisLabel: { fontSize: 9, interval: 0 } }, yAxis: { type: "value" as const, splitLine: { lineStyle: { color: "#e4e4e7" } } }, series: [{ type: "line", data: gap.slice(-60).map((v: number) => Number(v.toFixed(2))), smooth: true, lineStyle: { color: "#a855f7", width: 1.5 }, symbol: "none" }, { type: "line", data: Array(60).fill(2), lineStyle: { color: "#f43f5e", type: "dashed" as const, width: 1 }, symbol: "none" }, { type: "line", data: Array(60).fill(-2), lineStyle: { color: "#22c55e", type: "dashed" as const, width: 1 }, symbol: "none" }] };
  }, [s.per?.raw_gap_z, dateLabels.join()]);

  const ampeOption = useMemo(() => {
    const v = s.ampe?.value ?? 0; const c = v > 0.6 ? "#ef4444" : v > 0.3 ? "#eab308" : "#22c55e";
    return { series: [{ type: "gauge", center: ["50%", "55%"], radius: "75%", startAngle: 210, endAngle: -30, min: 0, max: 1, axisLine: { lineStyle: { width: 14, color: [[0.3, "#22c55e"], [0.6, "#eab308"], [1, "#ef4444"]] } }, pointer: { length: "55%", width: 5 }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false }, detail: { formatter: "{value}" + (v >= 0.7 ? " 高压" : v >= 0.4 ? " 中压" : " 低压"), fontSize: 14, fontWeight: "bold", color: c, offsetCenter: [0, "60%"] }, data: [{ value: Number(v.toFixed(2)), name: "" }] }] };
  }, [s.ampe?.value]);

  return (
    <div className="space-y-5 pb-8">
      <div className="flex items-center justify-between">
        <div><h1 className="text-xl font-bold">信号分析</h1><p className="text-sm text-accent-light mt-1">CANSLIM 选股 · 信号工具</p></div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <button onClick={() => setShowDatePicker(!showDatePicker)} className="px-2.5 py-1.5 text-xs border border-border rounded-lg hover:bg-surface-hover">📅 {currentDate ? currentDate.slice(2) : "今日"}</button>
            {showDatePicker && (<div className="absolute right-0 top-full mt-1 bg-surface border border-border rounded-xl shadow-lg z-10 min-w-[120px] overflow-hidden">
              <button onClick={() => { setCurrentDate(""); setShowDatePicker(false); fetchCanslimStocks(""); }} className="w-full text-left px-3 py-2 text-xs hover:bg-surface-hover border-b border-border/50">📅 最新</button>
              {availableDates.map((d: any) => (<button key={d.date} onClick={() => { setCurrentDate(d.date); setShowDatePicker(false); fetchCanslimStocks(d.date); }} className="w-full text-left px-3 py-2 text-xs hover:bg-surface-hover border-b border-border/50 last:border-0">{d.date.slice(0,4)+"-"+d.date.slice(4,6)+"-"+d.date.slice(6,8)} ({d.count}只)</button>))}
            </div>)}
          </div>
          <div className="flex items-center gap-1.5 bg-surface border border-border rounded-lg px-3 py-1.5">
            <input value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => e.key === "Enter" && code && fetchPanel(input, currentDate)} placeholder="代码" className="w-20 text-xs bg-transparent outline-none" />
            <button onClick={() => code && fetchPanel(input, currentDate)} disabled={loading} className="text-xs text-accent font-medium disabled:opacity-40">{loading ? "..." : "分析"}</button>
          </div>
        </div>
      </div>

      {canslimStocks.length > 0 && (<div className="flex flex-wrap gap-1.5">{canslimStocks.map(st => (
        <button key={st.code} onClick={() => (setCode(st.code), setInput(st.code), fetchPanel(st.code, currentDate))} className={"px-2.5 py-1 rounded-lg text-xs font-medium transition-colors whitespace-nowrap " + (code === st.code ? "bg-blue-600 text-white" : actionColor(stockVerdicts[st.code]) + " border hover:opacity-80")}>{st.name}</button>
      ))}</div>)}

      {panel?.error ? (<div className="text-center py-16 text-accent-light text-sm">{panel.error}</div>) : !panel ? (<div className="text-center py-16 text-accent-light text-sm">加载中...</div>) : (<>
        {verdict && (<div className={"rounded-xl border shadow-sm overflow-hidden " + (act === "买入" || act === "持有" ? "bg-rose-50 border-rose-200" : act === "减半" ? "bg-amber-50 border-amber-200" : act === "卖出" ? "bg-emerald-50 border-emerald-200" : "bg-stone-50 border-stone-200")}>
          <div className="flex items-stretch">
            <div className="flex-1 p-4">
              <div className="flex items-center gap-3 text-xs mb-2">
                <span className="text-accent-light/60">昨日 {s.prev?.action || "-"}</span><span className="text-accent-light/30">→</span>
                <span className="text-accent-light/60">今日 {act}</span><span className="text-accent-light/30">|</span>
                <span className={s.confluence?.bias === "偏多" ? "text-rose-500 font-medium" : s.confluence?.bias === "偏空" ? "text-emerald-500 font-medium" : "text-accent-light"}>{s.confluence?.bias || ""}</span>
                <span className="text-accent-light/60">共振 {s.confluence?.confluence || "-"}</span>
                {verdict.confidence > 0 && <span className="font-medium text-accent-light">{verdict.confidence}%</span>}
              </div>
              <div className="flex flex-wrap gap-1">{verdict.steps?.map((step: any, i: number) => (
                <span key={i} className={"px-1.5 py-0.5 rounded text-[10px] font-medium border " + (step.passed ? "bg-emerald-50 text-emerald-600 border-emerald-200" : "bg-gray-50 text-gray-400 border-gray-200")}>{step.passed ? "✓" : "✗"}{step.name}</span>
              ))}</div>
            </div>
            <div className="flex items-center px-6"><span className={"text-3xl font-black tracking-tight px-4 py-2 " + actColor}>{act}</span></div>
          </div>
        </div>)}

        {/* Step 1-7 */}
        <div className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
          <h2 className="text-sm font-bold mb-3">1. 市场环境</h2>
          <div className="grid grid-cols-3 gap-2">
            {dimCard("状态", (s.regime?.regime || "-") + (s.adx?.value ? " (ADX=" + s.adx.value + ")" : ""), "text-foreground")}
            {dimCard("风险", s.regime?.risk || "-", "text-foreground")}
            {dimCard("建议", s.regime?.advice || "-", "text-foreground")}
          </div>
        </div>

        <div className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
          <h2 className="text-sm font-bold mb-3">2. 动态趋势结构</h2>
          <div className="grid grid-cols-3 gap-2 mb-3">
            {dimCard("当前位置", s.trend?.position || "-", "text-foreground")}
            {dimCard("支撑位", s.trend?.support ? "" + s.trend.support : "-", "text-foreground")}
            {dimCard("阻力位", s.trend?.resistance ? "" + s.trend.resistance : "-", "text-foreground")}
          </div>
          {trendOption && <ReactECharts option={trendOption} style={{ height: 300 }} />}
        </div>

        <div className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
          <h2 className="text-sm font-bold mb-3">3. 概率趋势引擎</h2>
          <div className="grid grid-cols-4 gap-2 mb-3">
            {dimCard("MACD", macdTxt, macdClr, macd.histogram?.toFixed(2))}
            {dimCard("RSI", rsiTxt, rsiClr, "" + (s.rsi?.value || ""))}
            {dimCard("Stoch", stochTxt, stochClr, "K" + (s.stoch?.k || "") + " D" + (s.stoch?.d || ""))}
            {dimCard("Volume", volTxt, volClr, (s.volume?.ratio?.toFixed(1) || "-") + "x")}
            {dimCard("ADX", adxTxt, adxClr, "" + (s.adx?.value || ""))}
            {dimCard("Delta", delTxt, delClr)}
            {dimCard("共振度", s.confluence?.confluence || "-", "text-foreground", s.confluence?.confidence + "%")}
            {dimCard("方向倾向", s.confluence?.bias || "-", s.confluence?.bias === "偏多" ? "text-rose-500" : s.confluence?.bias === "偏空" ? "text-emerald-500" : "text-foreground")}
          </div>
        </div>

        <div className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
          <h2 className="text-sm font-bold mb-3">4. EWO 动量震荡器</h2>
          <div className="grid grid-cols-2 gap-2 mb-3">
            {dimCard("方向", s.ewo?.direction || "-", s.ewo?.direction === "偏多" ? "text-rose-500" : s.ewo?.direction === "偏空" ? "text-emerald-500" : "text-foreground", (s.ewo?.value?.toFixed(2) || ""))}
            {dimCard("动能", s.ewo?.expanding ? "扩张中" : "衰减中", s.ewo?.expanding ? "text-rose-500" : "text-foreground")}
          </div>
          {ewoOption && <ReactECharts option={ewoOption} style={{ height: 140 }} />}
        </div>

        <div className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
          <h2 className="text-sm font-bold mb-3">5. Phase Exhaustion Reversal</h2>
          <div className="grid grid-cols-2 gap-2 mb-3">
            {dimCard("状态", s.per?.state_desc || "-", "text-foreground")}
            {dimCard("相位差距 Z", "" + (s.per?.latest_gap_z || ""), "text-foreground")}
          </div>
          {perOption && <ReactECharts option={perOption} style={{ height: 140 }} />}
        </div>

        <div className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
          <h2 className="text-sm font-bold mb-3">6. AMPE <span className="text-accent-light/50 font-normal text-[10px]">参考</span></h2>
          <div className="grid grid-cols-2 gap-4">
            <div><div className="text-xs text-accent-light mb-1">综合压力值</div><div style={{ height: 180 }}>{ampeOption && <ReactECharts option={ampeOption} style={{ height: 180 }} />}</div></div>
            <div className="space-y-2">
              <div className="text-xs text-accent-light mb-1">四大分量</div>
              {[["趋势压力",s.ampe?.components?.trend,s.ampe?.weights?.trend],["动量压力",s.ampe?.components?.momentum,s.ampe?.weights?.momentum],["流动性压力",s.ampe?.components?.liquidity,s.ampe?.weights?.liquidity],["压缩压力",s.ampe?.components?.compression,s.ampe?.weights?.compression]].map(([n,v,w]) => (
                <div key={n} className="text-xs">
                  <div className="flex justify-between mb-0.5"><span className="text-accent-light">{n}</span><span className="font-medium">{typeof v==="number"?v.toFixed(2):"-"}</span></div>
                  <div className="w-full h-1.5 bg-black/5 rounded-full overflow-hidden"><div className="h-full rounded-full" style={{width:((v||0)*100)+"%",backgroundColor:(v||0)>0.6?"#ef4444":(v||0)>0.3?"#eab308":"#22c55e"}}/></div>
                  <div className="text-accent-light/60 mt-0.5">权重 {(w*100).toFixed(0)}%</div>
                </div>
              ))}
            </div>
          </div>
          <div className="grid grid-cols-3 gap-2 mt-3">
            {[{l:"市态",v:s.ampe?.state+(s.ampe?.state_detail?.roc_recent?" (R"+s.ampe?.state_detail?.roc_recent.toFixed(2)+"/M"+s.ampe?.state_detail?.roc_median?.toFixed(2)+")":"")},{l:"流动性",v:s.ampe?.liquidity_side||"-"},{l:"耗竭",v:s.ampe?.exhaustion||"无"}].map(d => (
              <div key={d.l} className="rounded-lg bg-black/5 p-2 text-xs"><div className="text-accent-light">{d.l}</div><div className="font-bold text-sm">{d.v}</div></div>
            ))}
          </div>
        </div>

        {/* Step 8: GPZ */}
        {s.gpz && s.gpz.levels && (<div className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
          <h2 className="text-sm font-bold mb-3">7. GPZ 动态关键区间 <span className="text-accent-light/50 font-normal text-[10px]">参考</span></h2>
          <div className="text-xs text-accent-light mb-3">当前价 {s.gpz.current} · 所在区 {s.gpz.zone}</div>
          <div className="space-y-1">{s.gpz.levels.map((lv:any) => (
            <div key={lv.name} className="flex items-center gap-2 text-xs">
              <div className="w-6 h-6 rounded flex items-center justify-center font-bold text-[10px] text-white" style={{backgroundColor: lv.color==='red'?'#ef4444':lv.color==='orange'?'#f97316':lv.color==='green'?'#22c55e':lv.color==='darkgreen'?'#16a34a':'#6b7280'}}>{lv.name}</div>
              <span className="font-medium">{lv.value}</span>
              <span className={"text-accent-light/60 " + (Math.abs(lv.value - s.gpz.current) < (s.gpz.r3 - s.gpz.s3) * 0.05 ? 'font-bold text-rose-500' : '')}>{lv.name==='PP'?'中枢':lv.name.startsWith('R')?'阻力':'支撑'}</span>
            </div>
          ))}</div>
        </div>)}

        {marketOv && marketOv.indices && (<div className="rounded-xl border border-border bg-gradient-to-b from-surface to-surface/80 shadow-sm p-4">
          <h2 className="text-sm font-bold mb-3">8. 大盘总览 <span className="text-accent-light/50 font-normal text-[10px]">参考</span></h2>
          <div className="flex items-center gap-2 text-xs mb-3">
            <span className="text-accent-light">综合:</span>
            <span className={"font-bold "+(marketOv.overview==="偏多"?"text-rose-500":marketOv.overview==="偏空"?"text-emerald-500":"text-accent-light")}>{marketOv.overview}</span>
            <span className="text-accent-light/60">({marketOv.bullish_count}/{marketOv.total})</span>
          </div>
          <div className="grid grid-cols-5 gap-2">{marketOv.indices.map((idx:any) => (
            <div key={idx.code} className="rounded-lg bg-black/5 p-2 text-xs">
              <div className="font-medium mb-0.5">{idx.index}</div>
              <div className={idx.status==="偏多"?"text-rose-500":idx.status==="偏空"?"text-emerald-500":"text-accent-light"}>{idx.status}</div>
              <div className="text-accent-light/60">R{idx.rsi} A{idx.adx}</div>
            </div>
          ))}</div>
        </div>)}
      </>)}
    </div>
  );
}
