"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getApiUrl } from "@/lib/get-api-url";

// echarts-for-react exposes an imperative instance through ref; next/dynamic's ref typing omits it.
const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false }) as any;
const API = getApiUrl();

interface Chain { name: string; color: string; }
interface TrendData {
  d5: number | null;
  d10: number | null;
  d20: number | null;
  weighted: number | null;
}
interface NodeData {
  id: string;
  name: string;
  chains: { chain: string; level: string }[];
  pct: number | null;
  trend?: TrendData | null;
}
interface EdgeData { from: string; to: string; type: "chain" | "cross"; chain?: string; }
interface Graph { chains: Chain[]; nodes: NodeData[]; edges: EdgeData[]; total: number; }

export default function IndustryChainPage() {
  const [graph, setGraph] = useState<Graph | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [focusChain, setFocusChain] = useState<string | null>(null); // 链筛选
  const [showCross, setShowCross] = useState(true); // 跨链边开关
  const [highlightNode, setHighlightNode] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [view, setView] = useState<"cluster" | "chain" | "force">("cluster"); // 布局: 团块/泳道/力导向
  const [colorMode, setColorMode] = useState<"category" | "trend">("category"); // 着色: 按大类 / 按红绿涨跌(加权涨幅)
  const [strength, setStrength] = useState<number | null>(null); // 红绿模式强度高亮阈值(%): null=关, 5/10/15/20
  const chartRef = useRef<any>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const zoomRef = useRef(1);

  useEffect(() => {
    fetch(`${API}/api/industry-chain`)
      .then((r) => r.json())
      .then((d) => setGraph(d))
      .catch((e) => setError(String(e)))
      .finally(() => setLoading(false));
  }, []);

  // 阻止鼠标滚轮被 ECharts graph roam 吃掉 → 页面正常滚动, 缩放改用按钮/捏合
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const stop = (e: WheelEvent) => { e.stopPropagation(); };
    el.addEventListener("wheel", stop, { passive: true, capture: true });
    return () => el.removeEventListener("wheel", stop, { capture: true } as any);
  }, []);

  // 手动缩放 (graph roam: 用 setOption 保存/恢复 zoom)
  const applyZoom = useCallback((factor: number) => {
    const inst = chartRef.current?.getEchartsInstance?.();
    if (!inst) return;
    zoomRef.current = Math.min(4, Math.max(0.4, zoomRef.current * factor));
    inst.setOption({ series: [{ zoom: zoomRef.current }] });
  }, []);
  const resetZoom = useCallback(() => {
    const inst = chartRef.current?.getEchartsInstance?.();
    if (!inst) return;
    zoomRef.current = 1;
    inst.setOption({ series: [{ zoom: 1, center: undefined }] });
  }, []);

  // 节点所属链 → 主色
  const chainColor = useMemo(() => {
    const m: Record<string, string> = {};
    (graph?.chains || []).forEach((c) => (m[c.name] = c.color));
    return m;
  }, [graph]);

  const primaryChain = useCallback((node: NodeData) => node.chains[0]?.chain || "", []);
  const nodeColor = useCallback((node: NodeData) => chainColor[primaryChain(node)] || "#64748b", [chainColor, primaryChain]);

  // 红绿涨跌着色: 红=涨, 绿=跌, 深度=5/10/20日加权涨幅强度(±8% 视为最深)
  const trendColor = useCallback((node: NodeData) => {
    const w = node.trend?.weighted;
    if (w == null || !isFinite(w)) return "#94a3b8"; // 无数据灰
    const t = Math.max(-1, Math.min(1, w / 8));      // 归一化 -1..1, 8% 封顶
    const a = Math.abs(t);
    // 涨: 浅粉→深红; 跌: 浅绿→深绿 (提高最小浓度, 让弱强度也看得出方向)
    const base = t >= 0 ? [199, 30, 30] : [10, 110, 52];
    const lo = [252, 245, 245];
    const mix = lo.map((x, i) => Math.round(x + (base[i] - x) * (0.35 + a * 0.65)));
    return `rgb(${mix[0]},${mix[1]},${mix[2]})`;
  }, []);

  // ── 泳道布局坐标: 行=主链序号(y), 行内按 上/中/下 分组, 组内横向排开(x) ──
  const laneLayout = useMemo(() => {
    if (!graph) return null;
    const laneOrder = graph.chains.map((c) => c.name); // 图例顺序=泳道顺序
    const rowGap = 130;                 // 纵向行距
    const levelX = { 上游: 0, 中游: 220, 下游: 440 }; // 三个层级的横向起始
    const xGap = 70;                    // 同层级内节点间距
    // 先把每个主链的节点按层级分组
    const byLane: Record<string, Record<string, NodeData[]>> = {};
    graph.nodes.forEach((n) => {
      const lane = primaryChain(n);
      const lv = n.chains[0]?.level || "中游";
      (byLane[lane] ||= { 上游: [], 中游: [], 下游: [] })[lv].push(n);
    });
    const raw: Record<string, { x: number; y: number }> = {};
    graph.nodes.forEach((n) => {
      const row = laneOrder.indexOf(primaryChain(n));
      const lv = n.chains[0]?.level || "中游";
      const group = byLane[primaryChain(n)]?.[lv] || [];
      const idx = group.indexOf(n);
      raw[n.id] = { x: levelX[lv as keyof typeof levelX] + idx * xGap, y: row * rowGap };
    });
    // 归一化到 [0,100], 让 layout:none 自动适配画布 & 居中
    let maxX = 0, maxY = 0;
    Object.values(raw).forEach((p) => { maxX = Math.max(maxX, p.x); maxY = Math.max(maxY, p.y); });
    const pos: Record<string, { x: number; y: number }> = {};
    Object.entries(raw).forEach(([id, p]) => {
      pos[id] = { x: maxX ? (p.x / maxX) * 100 : 0, y: maxY ? (p.y / maxY) * 100 : 0 };
    });
    return pos;
  }, [graph, primaryChain]);

  // ── 团块布局坐标: 每条链一个团块, 团块按网格横向排布, 团内按 上游/中游/下游 三横排, 每行内横向铺开 ──
  const clusterLayout = useMemo(() => {
    if (!graph) return null;
    const laneOrder = graph.chains.map((c) => c.name);
    const colPerRow = 2;                              // 每行团块数(横向, 少列让节点间距够大不叠)
    const levelRowY = { 上游: 0, 中游: 170, 下游: 340 }; // 团内 3 横排纵向起点(行距够大不叠)
    const xGap = 190;                                 // 同排内节点横向间距(> 节点直径+标签宽)
    const blockGapX = 220, blockGapY = 190;           // 团块间距
    const byLane: Record<string, Record<string, NodeData[]>> = {};
    graph.nodes.forEach((n) => {
      const lane = primaryChain(n);
      const lv = n.chains[0]?.level || "中游";
      (byLane[lane] ||= { 上游: [], 中游: [], 下游: [] })[lv].push(n);
    });
    // 团块统一宽度 = 该团最长排节点数决定; 为对齐网格取所有团块统一宽(maxW)
    const widths = laneOrder.map((lane) => {
      const g = byLane[lane] || { 上游: [], 中游: [], 下游: [] };
      const maxLen = Math.max(g.上游.length, g.中游.length, g.下游.length, 1);
      return maxLen * xGap + 120;
    });
    const maxW = Math.max(...widths);
    // 团块高度统一 = 上/中/下游 3 排占位
    const blockH = levelRowY.下游 + 180;
    const raw: Record<string, { x: number; y: number }> = {};
    const blockAnchor: Record<string, { x: number; y: number }> = {}; // 链名 -> 团块左上角
    laneOrder.forEach((lane, gi) => {
      const gx = (gi % colPerRow) * (maxW + blockGapX);   // 团块左上角 x
      const gy = Math.floor(gi / colPerRow) * (blockH + blockGapY); // 团块左上角 y
      blockAnchor[lane] = { x: gx, y: gy };
      const grp = byLane[lane] || { 上游: [], 中游: [], 下游: [] };
      (["上游", "中游", "下游"] as const).forEach((lv) => {
        (grp[lv] || []).forEach((n, idx) => {
          raw[n.id] = {
            x: gx + 60 + idx * xGap,                      // 团内该排横向展开
            y: gy + 40 + levelRowY[lv],                   // 团内该排纵向位置
          };
        });
      });
    });
    // 归一化到 [0,100]
    let maxX = 0, maxY = 0;
    Object.values(raw).forEach((p) => { maxX = Math.max(maxX, p.x); maxY = Math.max(maxY, p.y); });
    const pos: Record<string, { x: number; y: number }> = {};
    Object.entries(raw).forEach(([id, p]) => {
      pos[id] = { x: maxX ? (p.x / maxX) * 100 : 0, y: maxY ? (p.y / maxY) * 100 : 0 };
    });
    const anchors: Record<string, { x: number; y: number }> = {};
    Object.entries(blockAnchor).forEach(([lane, p]) => {
      anchors[lane] = { x: maxX ? (p.x / maxX) * 100 : 0, y: maxY ? (p.y / maxY) * 100 : 0 };
    });
    return { pos, anchors };
  }, [graph, primaryChain]);

  const option = useMemo(() => {
    if (!graph) return null;
    const colors = chainColor;
    const isLane = view === "chain";
    const isCluster = view === "cluster";
    const isForce = view === "force";
    const fixed = isCluster ? clusterLayout?.pos : isLane ? laneLayout : null; // 固定布局(团块/泳道)
    const nodes = graph.nodes.map((n) => {
      const dim = highlightNode !== null && n.id !== highlightNode &&
        !graph.edges.some((e) => (e.from === highlightNode && e.to === n.id) || (e.to === highlightNode && e.from === n.id));
      const dimCross = focusChain && !n.chains.some((c) => c.chain === focusChain);
      const show = (focusChain ? !dimCross : true) && (highlightNode === null ? true : !dim);
      const color = colorMode === "trend" ? trendColor(n) : nodeColor(n);
      const lp = fixed?.[n.id];
      // 红绿模式强度高亮: 加权涨幅 >= 阈值 的节点突出, 未达标变淡
      const isTrend = colorMode === "trend";
      const w = n.trend?.weighted;
      const passStrength = strength != null && isTrend && w != null && w >= strength;
      const failStrength = strength != null && isTrend && !passStrength;
      const size = passStrength ? 50 : 38;                    // 达标节点放大
      const style: any = {
        color,
        opacity: show ? (failStrength ? 0.22 : 1) : 0.15,     // 未达标淡化
        borderColor: passStrength ? "#f59e0b" : "#fff",       // 达标加金色描边
        borderWidth: passStrength ? 3 : 1.5,
      };
      if (passStrength) {
        style.shadowBlur = 18;
        style.shadowColor = "#f59e0b";
      }
      const base = {
        id: n.id, name: n.name, value: n.pct,
        category: primaryChain(n),
        symbolSize: size,
        itemStyle: style,
        label: { show: true, formatter: () => {
          // 红绿模式显示加权涨幅, 其它模式显示当日涨幅
          const v = isTrend ? w : n.pct;
          const pctStr = v == null ? "" : ` ${v > 0 ? "+" : ""}${v.toFixed(2)}%`;
          return `${n.name}\n${pctStr}`;
        }, fontSize: passStrength ? 13 : 12, color: "#333", lineHeight: 15, fontWeight: passStrength ? 700 : 500 },
      };
      return fixed && lp ? { ...base, x: lp.x, y: lp.y, fixed: true } : base;
    });
    // 团块视图: 在每个团块左上角放大类标签(不可见圆点 + 文字)
    const labelNodes: any[] = [];
    if (isCluster && clusterLayout?.anchors) {
      graph.chains.forEach((c) => {
        const a = clusterLayout.anchors?.[c.name];
        if (!a) return;
        labelNodes.push({
          id: `__label_${c.name}`, name: c.name, category: c.name,
          x: a.x, y: a.y,
          fixed: true, silent: true,
          symbolSize: 0,
          itemStyle: { color: "transparent" },
          label: {
            show: true,
            formatter: c.name,
            position: "top",
            fontSize: 15, fontWeight: 700, color: c.color,
            textBorderColor: "#fff", textBorderWidth: 2,
            textShadowBlur: 3, textShadowColor: "rgba(0,0,0,0.15)",
            padding: [4, 8],
            backgroundColor: "rgba(255,255,255,0.85)",
            borderRadius: 6,
          },
          // 大类标签会挡住下方团的第一个节点, 把 label 提得更高些
          labelLayout: { hideOverlap: false },
        });
      });
    }
    const allNodes = [...nodes, ...labelNodes];
    const edges = graph.edges
      .filter((e) => {
        // 团块视图: 团内不画链内边, 只保留团间跨链指向线
        if (isCluster && e.type === "chain") return false;
        if (!showCross && e.type === "cross") return false;
        if (focusChain) {
          const f = graph.nodes.find((n) => n.id === e.from);
          const t = graph.nodes.find((n) => n.id === e.to);
          return f?.chains.some((c) => c.chain === focusChain) || t?.chains.some((c) => c.chain === focusChain);
        }
        return true;
      })
      .map((e) => {
        const dim = highlightNode !== null && e.from !== highlightNode && e.to !== highlightNode;
        const color = e.type === "cross" ? "#94a3b8" : (e.chain ? colors[e.chain] || "#cbd5e1" : "#cbd5e1");
        // 固定布局(团块/泳道): 团内链内边细淡不干扰, 跨链边保持清晰的"组间指向线"; 力导向两者都正常
        const baseOpacity = dim ? 0.1 : e.type === "cross" ? 0.55 : 0.75;
        const opacity = fixed ? (dim ? 0.08 : e.type === "cross" ? 0.85 : 0.28) : baseOpacity;
        return {
          source: e.from, target: e.to,
          lineStyle: {
            color, width: e.type === "cross" ? (fixed ? 2.4 : 1.4) : 2,
            type: e.type === "cross" ? "dashed" as const : "solid" as const,
            opacity,
            curveness: e.type === "cross" ? 0.25 : 0.08,
          },
        };
      });

    // 泳道(layout none, 固定坐标) 或 力导向(layout force)
    return {
      tooltip: { trigger: "item", confine: true, backgroundColor: "#fff", borderColor: "#e2e8f0",
        formatter: (p: any) => {
          const d = p.data;
          const name = d.name || p.name;
          const node = graph.nodes.find((n) => n.id === name);
          if (!node) return name;
          const chains = node.chains.map((c) => `${c.chain}·${c.level}`).join(" / ");
          const pct = node.pct == null ? "-" : `${node.pct > 0 ? "+" : ""}${node.pct.toFixed(2)}%`;
          const tr = node.trend;
          const fmtGain = (value: number | null | undefined) => value == null
            ? "-"
            : `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;
          const trendHtml = tr
            ? `<br/>5日: ${fmtGain(tr.d5)} &nbsp; 10日: ${fmtGain(tr.d10)}<br/>20日: ${fmtGain(tr.d20)} &nbsp; <b>加权: ${fmtGain(tr.weighted)}</b>`
            : "";
          const todayHtml = colorMode === "trend"
            ? `<br/>今日: ${pct}${trendHtml}`
            : `<br/>今日: ${pct}`;
          return `<div style="font-size:12px;line-height:1.7"><b>${node.name}</b>${todayHtml}<br/>归属: ${chains}</div>`;
        } },
      legend: { data: graph.chains.map((c) => c.name), textStyle: { fontSize: 11 }, top: 0, type: "scroll" },
      series: [{
        type: "graph",
        layout: fixed ? ("none" as const) : ("force" as const),
        roam: true,
        draggable: true,
        categories: graph.chains.map((c) => ({ name: c.name, itemStyle: { color: c.color } })),
        data: allNodes,
        links: edges,
        label: { show: true },
        // 固定布局(团块/泳道)靠间距防止标签重叠, 全显示名字; 力导向才躲重叠
        ...(isForce ? { labelLayout: { hideOverlap: true } } : { labelLayout: { hideOverlap: false } }),
        ...(isForce ? { force: { initLayout: "circular", repulsion: 260, edgeLength: [90, 210], gravity: 0.12, friction: 0.6, layoutAnimation: true } } : {}),
        emphasis: { focus: "adjacency", scale: 1.4, lineStyle: { width: 3 } },
      }],
    };
  }, [graph, chainColor, nodeColor, trendColor, colorMode, strength, primaryChain, highlightNode, focusChain, showCross, view, laneLayout, clusterLayout]);

  const handleClick = useCallback((params: any) => {
    if (params.dataType === "node") {
      const id = params.data.id || params.data.name;
      setHighlightNode((prev) => (prev === id ? null : id));
    } else {
      setHighlightNode(null);
    }
  }, []);

  if (loading) return <div className="py-20 text-center text-accent-light">加载产业链…</div>;
  if (error) return <div className="py-20 text-center text-rose-500">加载失败: {error}</div>;
  if (!graph) return <div className="py-20 text-center text-accent-light">暂无数据</div>;

  const filteredNodes = graph.nodes.filter((n) =>
    !focusChain || n.chains.some((c) => c.chain === focusChain));
  const filteredEdges = graph.edges.filter((e) => {
    if (!showCross && e.type === "cross") return false;
    if (focusChain) {
      const f = graph.nodes.find((n) => n.id === e.from);
      const t = graph.nodes.find((n) => n.id === e.to);
      return f?.chains.some((c) => c.chain === focusChain) || t?.chains.some((c) => c.chain === focusChain);
    }
    return true;
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-lg font-bold mr-2">🕸️ 产业链行业大观</h1>
        <span className="text-xs text-accent-light">{graph.total} 行业 · {graph.chains.length} 链 · {filteredEdges.length} 关系</span>
      </div>

      {/* 链筛选 */}
      <div className="flex flex-wrap gap-1.5">
        <button onClick={() => setFocusChain(null)}
          className={`rounded-full px-3 py-1 text-xs border ${!focusChain ? "bg-foreground text-background border-foreground" : "border-border text-accent-light hover:bg-surface-hover"}`}>
          全部
        </button>
        {graph.chains.map((c) => (
          <button key={c.name} onClick={() => setFocusChain(focusChain === c.name ? null : c.name)}
            style={{ borderColor: c.color }}
            className={`rounded-full px-3 py-1 text-xs border ${focusChain === c.name ? "text-white" : "text-accent-light hover:bg-surface-hover"}`}
            title={`${c.name}: ${graph.nodes.filter((n) => n.chains.some((x) => x.chain === c.name)).length} 行业`}>
            {c.name}
          </button>
        ))}
      </div>

      {/* 控制 */}
      <div className="flex flex-wrap items-center gap-3 text-xs text-accent-light">
        <div className="flex items-center gap-1 rounded-lg border border-border p-0.5 bg-surface-hover/50">
          <button onClick={() => setView("cluster")}
            className={`px-2.5 py-1 rounded-md text-xs leading-none ${view === "cluster" ? "bg-foreground text-background" : "hover:bg-surface-hover"}`}>
            团块
          </button>
          <button onClick={() => setView("chain")}
            className={`px-2.5 py-1 rounded-md text-xs leading-none ${view === "chain" ? "bg-foreground text-background" : "hover:bg-surface-hover"}`}>
            泳道
          </button>
          <button onClick={() => setView("force")}
            className={`px-2.5 py-1 rounded-md text-xs leading-none ${view === "force" ? "bg-foreground text-background" : "hover:bg-surface-hover"}`}>
            力导向
          </button>
        </div>
        <div className="flex items-center gap-1 rounded-lg border border-border p-0.5 bg-surface-hover/50">
          <button onClick={() => setColorMode("category")}
            className={`px-2.5 py-1 rounded-md text-xs leading-none ${colorMode === "category" ? "bg-foreground text-background" : "hover:bg-surface-hover"}`}>
            按大类
          </button>
          <button onClick={() => setColorMode("trend")}
            title="红=涨 绿=跌, 颜色深浅=5/10/20日加权涨幅强度"
            className={`px-2.5 py-1 rounded-md text-xs leading-none ${colorMode === "trend" ? "bg-foreground text-background" : "hover:bg-surface-hover"}`}>
            红绿涨跌
          </button>
        </div>
        {colorMode === "trend" && (
          <div className="flex items-center gap-1 rounded-lg border border-border p-0.5 bg-surface-hover/50">
            <span className="px-1 text-accent-light/70">强度</span>
            {[5, 10, 15, 20].map((v) => (
              <button key={v} onClick={() => setStrength(strength === v ? null : v)}
                title={`高亮加权涨幅 ≥ ${v}% 的板块`}
                className={`px-2 py-1 rounded-md text-xs leading-none ${strength === v ? "bg-foreground text-background" : "hover:bg-surface-hover"}`}>
                {v}
              </button>
            ))}
          </div>
        )}
        <label className="flex items-center gap-1 cursor-pointer">
          <input type="checkbox" checked={showCross} onChange={(e) => setShowCross(e.target.checked)} />
          跨链边
        </label>
        <label className="flex items-center gap-1">
          搜索
          <input value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder="输入行业名…" className="border border-border rounded px-2 py-0.5 text-xs bg-surface" />
        </label>
        <div className="flex items-center gap-1">
          <button onClick={() => applyZoom(1.25)} title="放大"
            className="border border-border rounded px-1.5 py-0.5 text-xs leading-none hover:bg-surface-hover">＋</button>
          <button onClick={() => applyZoom(0.8)} title="缩小"
            className="border border-border rounded px-1.5 py-0.5 text-xs leading-none hover:bg-surface-hover">－</button>
          <button onClick={resetZoom} title="重置视图"
            className="border border-border rounded px-1.5 py-0.5 text-xs leading-none hover:bg-surface-hover">重置</button>
        </div>
        {highlightNode && <button onClick={() => setHighlightNode(null)} className="text-rose-500 hover:underline">清除高亮</button>}
        <span className="ml-auto text-[11px] text-accent-light/70">滚轮滚动页面(不再缩放) · 用上方按钮缩放 · 拖拽节点 · 点击行业高亮上下游(含跨链)</span>
      </div>

      <div ref={wrapRef} className="rounded-lg border border-border/70 bg-surface overflow-x-hidden overflow-y-auto" style={{ height: "calc((100vh - 230px) * 2)", minHeight: 420 }}>
        <ReactECharts ref={chartRef} option={option} style={{ height: "100%", width: "100%" }}
          onEvents={{ click: handleClick }} />
      </div>

      {/* 跨链枢纽提示 */}
      <div className="text-xs text-accent-light">
        <b>跨链枢纽（属于 ≥2 条链的行业）</b>：{graph.nodes.filter((n) => n.chains.length > 1).map((n) => n.name).join("、") || "无"}
      </div>
    </div>
  );
}
