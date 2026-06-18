"use client";

import { useState, useEffect, useMemo } from "react";
import dynamic from "next/dynamic";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });

const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

interface GnnItem {
  code: string; name?: string; themes: string[];
  price?: number; change_pct?: number;
  orig_sentiment: number; gnn_gain: number; fusion_score: number;
}

const FIXED_COLORS = [
  "#3b82f6","#8b5cf6","#a855f7","#d946ef","#ec4899",
  "#f43f5e","#f97316","#eab308","#22c55e","#10b981",
  "#14b8a6","#06b6d4","#0ea5e9","#6366f1","#ef4444",
  "#78716c","#f59e0b","#d97706","#64748b","#a78bfa",
];

function themeColor(theme: string, idx: number): string {
  const known: Record<string,string> = {
    "半导体":"#3b82f6","算力硬件":"#8b5cf6","人工智能":"#a855f7","AI应用":"#d946ef",
    "人形机器人":"#ec4899","低空经济":"#f43f5e","商业航天":"#f97316","量子科技":"#eab308",
    "锂电池":"#22c55e","新能源汽车":"#10b981","光伏":"#14b8a6","储能":"#06b6d4",
    "固态电池":"#0ea5e9","稀土永磁":"#6366f1","有色金属":"#8b5cf6","军工":"#ef4444",
    "高端装备":"#78716c","创新药":"#f59e0b","中药":"#d97706","消费电子":"#3b82f6",
    "食品饮料":"#f43f5e","券商":"#f97316","银行":"#64748b","数据要素":"#a78bfa","信创":"#8b5cf6",
  };
  if (known[theme]) return known[theme];
  return FIXED_COLORS[idx % FIXED_COLORS.length];
}

export default function DashboardPage() {
  const [gnn, setGnn] = useState<GnnItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchData = (refreshGnn = false) => {
    setLoading(true);
    setError(null);
    const gnnUrl = `${API}/api/pool/gnn-propagation?source=all${refreshGnn ? "&refresh=true" : ""}`;
    fetch(gnnUrl).then(r => r.json()).then(g => {
      if (g.error) { setError(g.error); return; }
      setGnn(g.results || []);
    }).catch(() => setError("网络错误")).finally(() => setLoading(false));
  };

  useEffect(() => { fetchData(); }, []);

  const posCount = useMemo(() => gnn.filter(i => i.fusion_score > 0).length, [gnn]);
  const negCount = useMemo(() => gnn.filter(i => i.fusion_score < 0).length, [gnn]);

  // ── ECharts 力导向图 ──
  const graphOption = useMemo(() => {
    const nodes = gnn.map((item, idx) => ({
      id: item.code,
      name: item.name || item.code,
      value: item.fusion_score,
      itemStyle: {
        color: item.fusion_score > 0 ? "#ef4444" : item.fusion_score < 0 ? "#22c55e" : "#64748b",
      },
      symbolSize: Math.max(20, Math.min(60, Math.abs(item.fusion_score) * 15 + 20)),
    }));

    const themes = new Set<string>();
    gnn.forEach(item => item.themes.forEach(t => themes.add(t)));
    const themeNodes = Array.from(themes).map((t, idx) => ({
      id: `theme:${t}`,
      name: t,
      symbolSize: 14,
      itemStyle: { color: themeColor(t, idx) },
      label: { show: true, fontSize: 10 },
    }));

    const edges: { source: string; target: string; lineStyle: { color: string; width: number; opacity: number } }[] = [];
    gnn.forEach(item => {
      item.themes.forEach(t => {
        edges.push({
          source: item.code,
          target: `theme:${t}`,
          lineStyle: {
            color: item.fusion_score > 0 ? "#ef4444" : "#22c55e",
            width: Math.max(1, Math.abs(item.fusion_score)),
            opacity: 0.5,
          },
        });
      });
    });

    return {
      title: { text: "GNN 情绪传播图", textStyle: { fontSize: 14, color: "#64748b" }, left: "center" },
      tooltip: {},
      series: [{
        type: "graph", layout: "force", roam: true, draggable: true,
        data: [...nodes, ...themeNodes],
        edges,
        force: { repulsion: 300, edgeLength: 100 },
        lineStyle: { color: "source", curveness: 0.3 },
        label: { show: true, fontSize: 10, color: "#334155" },
      }],
    };
  }, [gnn]);

  // ── 情绪柱状图 ──
  const barOption = useMemo(() => ({
    title: { text: "融合情绪得分 (Fusion Score)", textStyle: { fontSize: 14, color: "#64748b" }, left: "center" },
    tooltip: { trigger: "axis" as const },
    grid: { left: 60, right: 20, top: 40, bottom: 40 },
    xAxis: {
      type: "category" as const,
      data: gnn.map(i => i.name || i.code),
      axisLabel: { rotate: 45, fontSize: 10, interval: 0, width: 60, overflow: "truncate" as const },
    },
    yAxis: { type: "value" as const },
    series: [{
      type: "bar",
      data: gnn.map(i => ({
        value: i.fusion_score.toFixed(2),
        itemStyle: { color: i.fusion_score > 0 ? "#ef4444" : "#22c55e" },
      })),
    }],
  }), [gnn]);

  if (loading) return (
    <div className="flex items-center justify-center h-64">
      <div className="text-center">
        <div className="animate-spin text-4xl mb-3">⚙️</div>
        <p className="text-sm text-accent-light">加载中...</p>
      </div>
    </div>
  );

  if (error) return (
    <div className="text-center py-20">
      <p className="text-rose-500 text-lg mb-2">❌ 加载失败</p>
      <p className="text-accent-light text-sm mb-4">{error}</p>
      <p className="text-xs text-accent-light/60 mb-4">提示：先去技术页运行 CANSLIM 扫描</p>
      <button onClick={fetchData} className="px-4 py-2 bg-surface border border-border rounded-lg text-sm hover:bg-surface-hover">重试</button>
    </div>
  );

  return (
    <div className="space-y-6">
      {/* ─── 统计卡片 ─── */}
      <div className="grid grid-cols-3 gap-3">
        {[
          ["📈 CANSLIM", `${gnn.length} 只`, "七维度选股"],
          ["🟢 正向情绪", `${posCount} 只`, "fusion_score > 0"],
          ["🔴 负向情绪", `${negCount} 只`, "fusion_score < 0"],
        ].map(([icon, val, sub]) => (
          <div key={icon as string} className="rounded-xl border border-border bg-surface p-3">
            <div className="text-xs text-accent-light">{icon}</div>
            <div className="text-lg font-bold mt-0.5">{val}</div>
            <div className="text-xs text-accent-light mt-0.5">{sub}</div>
          </div>
        ))}
      </div>

      {/* ─── 刷新按钮 ─── */}
      <div className="flex items-center justify-between">
        <div className="text-xs text-accent-light/60">
          数据来源：CANSLIM 七维度选股（{gnn.length} 只）
        </div>
        <button onClick={() => fetchData(true)}
          className="px-3 py-1.5 text-xs border border-border rounded-lg hover:bg-surface-hover flex items-center gap-1">
          🔄 刷新 GNN 分析
        </button>
      </div>

      {/* ─── GNN 图 ─── */}
      {gnn.length > 0 && (
        <div className="rounded-xl border border-border bg-surface p-4">
          <ReactECharts option={graphOption} style={{ height: 420 }} />
        </div>
      )}

      {/* ─── 情绪柱状图 ─── */}
      {gnn.length > 0 && (
        <div className="rounded-xl border border-border bg-surface p-4">
          <ReactECharts option={barOption} style={{ height: 300 }} />
        </div>
      )}

      {/* ─── 个股详情 ─── */}
      {gnn.length > 0 && (
        <div className="rounded-xl border border-border bg-surface overflow-hidden">
          <div className="p-3 border-b border-border">
            <h2 className="text-sm font-semibold">🧬 GNN 传播详情</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-accent-light">
                  <th className="text-left py-2.5 px-3">名称</th>
                  <th className="text-left py-2.5 px-3">题材</th>
                  <th className="text-right py-2.5 px-3">价格</th>
                  <th className="text-right py-2.5 px-3">涨跌幅</th>
                  <th className="text-right py-2.5 px-3">原始情绪</th>
                  <th className="text-right py-2.5 px-3">GNN增益</th>
                  <th className="text-right py-2.5 px-3">融合得分</th>
                </tr>
              </thead>
              <tbody>
                {gnn.map(item => (
                  <tr key={item.code} className="border-b border-border/50 hover:bg-surface-hover">
                    <td className="py-2 px-3 font-medium">{item.name || item.code}</td>
                    <td className="py-2 px-3 text-accent-light">
                      <div className="flex flex-wrap gap-1">
                        {(item.themes || []).slice(0, 3).map(t => (
                          <span key={t} className="text-[10px] px-1.5 py-0.5 rounded" style={{ backgroundColor: themeColor(t, 0) + "20", color: themeColor(t, 0) }}>{t}</span>
                        ))}
                      </div>
                    </td>
                    <td className="py-2 px-3 text-right">{item.price?.toFixed(2) ?? "-"}</td>
                    <td className={`py-2 px-3 text-right ${(item.change_pct ?? 0) >= 0 ? "text-rose-500" : "text-emerald-500"}`}>
                      {item.change_pct != null ? `${item.change_pct >= 0 ? "+" : ""}${item.change_pct.toFixed(2)}%` : "-"}
                    </td>
                    <td className="py-2 px-3 text-right">{item.orig_sentiment.toFixed(2)}</td>
                    <td className="py-2 px-3 text-right">{item.gnn_gain.toFixed(2)}</td>
                    <td className={`py-2 px-3 text-right font-bold ${item.fusion_score > 0 ? "text-rose-500" : "text-emerald-500"}`}>
                      {item.fusion_score.toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {null}
    </div>
  );
}
