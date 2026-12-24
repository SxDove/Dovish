"use client";

import { useState, useMemo } from "react";
import { getApiUrl } from "@/lib/get-api-url";
const API = getApiUrl();

interface ScreenResult {
  rows?: Record<string, string>[];
  row_count?: number;
  error?: string;
}

export default function LeadersPage() {
  // 智能选股
  const [query, setQuery] = useState("");
  const [screenResult, setScreenResult] = useState<ScreenResult | null>(null);
  const [screenLoading, setScreenLoading] = useState(false);

  async function handleScreen() {
    if (!query.trim()) return;
    setScreenLoading(true);
    setScreenResult(null);
    try {
      const res = await fetch(`${API}/api/mx/screener`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: query.trim(), select_type: "A股" }),
      });
      if (!res.ok) throw new Error(`请求失败: ${res.status}`);
      const data = await res.json();
      setScreenResult(data);
    } catch (e: any) {
      setScreenResult({ error: e.message });
    } finally {
      setScreenLoading(false);
    }
  }

  function fmt(val: any): string {
    if (val == null) return "-";
    const s = String(val);
    return s.length > 30 ? s.slice(0, 30) + "…" : s;
  }

  /* ─── 智能选股列名精简 ─────────────────── */
  const SCREENER_COLUMNS: Record<string, string> = {
    "序号": "#",
    "代码": "代码",
    "名称": "名称",
    "最新价(元)": "最新价",
    "涨跌幅(%)": "涨跌幅",
    "总市值(元)": "总市值",
    "市盈率(动)(倍)": "市盈率",
    "换手率(%)": "换手率",
    "概念": "题材",
  };

  /** 把啰嗦的列名精简一下 */
  function cleanColName(name: string): string {
    // "最新价(元) 2026.06.18" → "最新价"
    const cleaned = name.replace(/\(.*?\)/g, "").replace(/\d{4}\.\d{2}\.\d{2}/g, "").trim();
    return SCREENER_COLUMNS[cleaned] || SCREENER_COLUMNS[name] || cleaned || name;
  }

  /** 只保留我们关心的列 */
  const screenerColumns = useMemo(() => {
    if (!screenResult?.rows?.length) return [];
    const row = screenResult.rows[0];
    const keys = Object.keys(row);
    const wanted = ["序号", "代码", "名称", "最新价", "涨跌幅", "总市值", "市盈率", "换手率", "概念"];
    // 模糊匹配：在 row 的 key 里找包含 wanted 中任一词的
    return keys.filter(k => wanted.some(w => k.includes(w))).slice(0, 8);
  }, [screenResult]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">🔍 智能选股</h1>
        <p className="text-sm text-accent-light mt-1">
          输入自然语言条件快速筛选 A 股
        </p>
      </div>

      {/* ─── 智能筛选器 ─── */}
      <div className="rounded-xl border border-border bg-surface p-4">
        <p className="text-xs text-accent-light mb-3">
          例如：
          <span className="inline-block mt-0.5 space-x-2">
            <code className="px-1.5 py-0.5 rounded bg-border/40 text-[11px]">半导体龙头</code>
            <code className="px-1.5 py-0.5 rounded bg-border/40 text-[11px]">股价大于100</code>
            <code className="px-1.5 py-0.5 rounded bg-border/40 text-[11px]">市盈率低于20</code>
          </span>
        </p>
        <div className="flex gap-2">
          <input
            value={query}
            onChange={e => setQuery(e.target.value)}
            onKeyDown={e => e.key === "Enter" && handleScreen()}
            placeholder='输入条件，如 "半导体龙头" "股价大于100"'
            className="flex-1 rounded-lg border border-border bg-white px-3 py-2 text-sm outline-none focus:border-blue-400 transition-colors"
          />
          <button
            onClick={handleScreen}
            disabled={screenLoading}
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm text-white hover:bg-blue-700 disabled:opacity-50 transition-colors shrink-0"
          >
            {screenLoading ? "查询中…" : "查询"}
          </button>
        </div>
        {screenResult && (
          <div className="mt-3">
            {screenResult.error ? (
              <div className="text-sm text-rose-500">错误: {screenResult.error}</div>
            ) : screenResult.row_count === 0 ? (
              <div className="text-sm text-accent-light">无匹配结果</div>
            ) : (
              <div className="overflow-x-auto">
                <div className="text-xs text-accent-light mb-2">
                  共 {screenResult.row_count} 条结果
                </div>
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-accent-light">
                      {screenerColumns.map(col => (
                        <th key={col} className="py-2 pr-2 text-left whitespace-nowrap">
                          {cleanColName(col)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {(screenResult.rows || []).slice(0, 10).map((row: any, i: number) => (
                      <tr key={i} className="border-b border-border/50 hover:bg-surface-hover/50">
                        {screenerColumns.map(col => (
                          <td key={col} className="py-2 pr-2 whitespace-nowrap max-w-[200px] truncate" title={row[col]}>
                            {fmt(row[col])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
