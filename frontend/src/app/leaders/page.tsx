"use client";

import { useEffect, useState, useCallback, useMemo } from "react";

const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const CACHE_KEY = "leaders_hot_stocks";
const CACHE_TTL = 120_000; // 2 分钟

/* ─── 前端缓存工具 ─────────────────────────── */
function cacheGet<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const { data, ts } = JSON.parse(raw);
    if (Date.now() - ts > CACHE_TTL) {
      localStorage.removeItem(key);
      return null;
    }
    return data as T;
  } catch {
    return null;
  }
}
function cacheSet<T>(key: string, data: T) {
  try {
    localStorage.setItem(key, JSON.stringify({ data, ts: Date.now() }));
  } catch { /* localStorage 满则静默忽略 */ }
}

interface LeaderStock {
  rank: number; code: string; name: string;
  price?: number; change_pct: number; tags?: string[];
}

export default function LeadersPage() {
  const [stocks, setStocks] = useState<LeaderStock[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // 智能选股
  const [query, setQuery] = useState("");
  const [screenResult, setScreenResult] = useState<any>(null);
  const [screenLoading, setScreenLoading] = useState(false);

  const fetchHot = useCallback(async (force = false) => {
    if (!force) {
      const cached = cacheGet<LeaderStock[]>(CACHE_KEY);
      if (cached) { setStocks(cached); setLoading(false); return; }
    }
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`${API}/api/pool/hot`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      const list = data.stocks || [];
      setStocks(list);
      cacheSet(CACHE_KEY, list);
    } catch (e: any) {
      setError(e.message || "加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchHot(); }, [fetchHot]);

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
      setScreenResult([{ error: e.message }]);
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

  /* ─── 渲染 ─────────────────────────────────── */
  if (loading && stocks.length === 0) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="text-center">
          <div className="animate-spin text-3xl mb-2">⚙️</div>
          <p className="text-sm text-accent-light">加载中...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">🔥 龙头股</h1>
        <p className="text-sm text-accent-light mt-1">
          热门题材人气排行 · 支持条件筛选
        </p>
      </div>

      {/* ─── 综合榜单 ─── */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden">
        <div className="p-3 border-b border-border flex items-center justify-between">
          <h2 className="text-sm font-semibold">🏆 热门龙头综合榜</h2>
          <button
            onClick={() => fetchHot(true)}
            disabled={loading}
            className="text-xs text-accent-light hover:text-foreground disabled:opacity-40"
          >
            {loading ? "加载中…" : "🔄 刷新"}
          </button>
        </div>

        {error ? (
          <div className="text-center py-10 text-sm text-rose-500">
            ❌ {error}
            <button onClick={() => fetchHot(true)} className="ml-2 underline">
              重试
            </button>
          </div>
        ) : stocks.length === 0 ? (
          <div className="text-center py-10 text-sm text-accent-light">
            暂无数据
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-accent-light">
                  <th className="text-left py-2.5 px-3 w-8">#</th>
                  <th className="text-left py-2.5 px-3">名称</th>
                  <th className="text-left py-2.5 px-3">代码</th>
                  <th className="text-right py-2.5 px-3">最新价</th>
                  <th className="text-right py-2.5 px-3">涨跌幅</th>
                  <th className="text-left py-2.5 px-3">所属题材</th>
                </tr>
              </thead>
              <tbody>
                {stocks.map(s => (
                  <tr
                    key={s.rank}
                    className="border-b border-border/50 last:border-0 hover:bg-surface-hover transition-colors"
                  >
                    <td className="py-2.5 px-3 text-accent-light font-mono text-[11px]">
                      {s.rank}
                    </td>
                    <td className="py-2.5 px-3 font-medium">{s.name}</td>
                    <td className="py-2.5 px-3 text-accent-light font-mono text-[11px]">
                      {s.code}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono">
                      {s.price?.toFixed(2) ?? "-"}
                    </td>
                    <td
                      className={`py-2.5 px-3 text-right font-semibold font-mono ${
                        s.change_pct >= 0 ? "text-rose-500" : "text-emerald-500"
                      }`}
                    >
                      {s.change_pct >= 0 ? "+" : ""}
                      {s.change_pct.toFixed(2)}%
                    </td>
                    <td className="py-2.5 px-3">
                      <div className="flex flex-wrap gap-1">
                        {(s.tags || []).slice(0, 4).map(t => (
                          <span
                            key={t}
                            className="inline-block text-[10px] px-1.5 py-0.5 rounded bg-border/40 text-accent-light leading-normal"
                          >
                            {t}
                          </span>
                        ))}
                        {(s.tags || []).length > 4 && (
                          <span className="text-[10px] text-accent-light/50">
                            +{s.tags!.length - 4}
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* 统计脚注 */}
        <div className="px-3 py-2 border-t border-border text-[10px] text-accent-light/50 flex justify-between">
          <span>共 {stocks.length} 只热门股</span>
          <span>数据 2 分钟内缓存 · 点击刷新获取最新</span>
        </div>
      </div>

      {/* ─── 智能筛选器 ─── */}
      <div className="rounded-xl border border-border bg-surface p-4">
        <h2 className="text-sm font-semibold mb-1">🔍 智能选股</h2>
        <p className="text-xs text-accent-light mb-3">
          输入自然语言条件快速筛选 A 股，例如：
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
                    {(screenResult.rows || screenResult).slice(0, 10).map((row: any, i: number) => (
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
