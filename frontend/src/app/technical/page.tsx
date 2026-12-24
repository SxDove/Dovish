"use client";

import { useEffect, useState } from "react";
import { getApiUrl } from "@/lib/get-api-url";
const API = getApiUrl();

/* ─── 类型 ─────────────────────────────────── */
interface ScoreDetail {
  pass: boolean;
  value?: string | number;
  desc: string;
  threshold?: string;
  pattern?: string;
  roe?: string;
  avg_growth_5yr?: string;
  near_high_ratio?: number;
  gain_from_low?: number;
  detail?: number;
  detail_roe?: number;
  detail_avg5?: number;
  global_rps?: number | string | null;
  sector_name?: string | null;
  sector_rank?: number | null;
  sector_count?: number | null;
  momentum_annualized?: number | string | null;
  momentum_r2?: number | string | null;
}

interface StockItem {
  industry?: string;
  code: string;
  name: string;
  score: number;
  price?: number | null;
  details: Record<string, ScoreDetail> & {
    流通市值: string;
    换手率: string;
    RPS: number;
  };
}

interface Meta {
  status?: string;
  error?: string | null;
  total_screened: number;
  total_all: number;
  total_rps_base?: number;
  elapsed: number;
  cached_at: string;
  top_n?: number;
  total_high_score?: number;
  high_score_threshold?: number;
  rps_window: number;
  market_cap_range: string;
  turnover_range: string;
  market_ok: boolean;
  market_state?: string;
  market_count?: number;
  market_tip?: string;
  filter_stats?: Record<string, number>;
  sector_rankings?: Record<string, any>;
}

/* ─── 维度标签配置 ────────────────────────── */
const DIM_LABELS: Record<string, { label: string; color: string }> = {
  C: { label: "C 盈利增速", color: "#3b82f6" },
  A: { label: "A 长期价值", color: "#8b5cf6" },
  N: { label: "N 形态突破", color: "#ec4899" },
  S: { label: "S 流通市值", color: "#f97316" },
  L: { label: "L 板块龙头", color: "#22c55e" },
  I: { label: "I 动量脉冲", color: "#14b8a6" },
  G: { label: "G 板块强度", color: "#f59e0b" },
  M: { label: "M 市场大势", color: "#64748b" },
};

const DIM_ORDER = ["C", "A", "N", "S", "L", "I", "G", "M"];

/* ─── 主组件 ───────────────────────────────── */
export default function CanslimPage() {
  const [stocks, setStocks] = useState<StockItem[]>([]);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [priceFilter, setPriceFilter] = useState<null | 50 | 100>(null);
  const [page, setPage] = useState(1);
  const PAGE_SIZE = 20;
  const [selected, setSelected] = useState<StockItem | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [computing, setComputing] = useState(false);
  const [savedFullStocks, setSavedFullStocks] = useState<StockItem[] | null>(null); // 缓存完整列表
  const [savedFullMeta, setSavedFullMeta] = useState<Meta | null>(null);
  const [progress, setProgress] = useState({ pct: 0, step: "", message: "等待后端响应..." });
  const [currentDate, setCurrentDate] = useState("");
  const [availableDates, setAvailableDates] = useState<any[]>([]);
  const [showDatePicker, setShowDatePicker] = useState(false);

  const today = new Date().toISOString().slice(0, 10).replace(/-/g, "");

  const fetchData = async (force = false, date = "") => {
    setLoading(true);
    setError(null);
    let startedComputing = false;  // 本地标记，避免 React 状态时序问题
    try {
      const params = new URLSearchParams();
      if (force) params.set("force", "true");
      if (date && date !== today) params.set("date", date);
      const qs = params.toString();
      const url = `${API}/api/canslim/screen${qs ? "?" + qs : ""}`;
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();

      // 异步计算已启动 → 进入轮询等待模式
      if (data.meta?.status === "computing") {
        startedComputing = true;
        setComputing(true);
        return; // 由 polling useEffect 接管
      }

      // 高分股票池：优先用 stocks_all（全量）过滤 score>=5，兼容新旧缓存
      const pool = (data.stocks_all || data.stocks || []).filter((s: StockItem) => s.score >= 5);
      setStocks(pool);
      setMeta(data.meta || null);
      setError(data.meta?.error || null);
      setCurrentDate(date || today);
    } catch (e: any) {
      setError(e.message || "获取数据失败");
    } finally {
      if (!startedComputing) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  };

  // 后台计算轮询：每 1.5s 检查计算状态，完成后再拉数据
  useEffect(() => {
    if (!computing) return;
    let cancelled = false;

    const poll = async () => {
      try {
        // 轮询进度
        const pr = await fetch(`${API}/api/canslim/progress`);
        setProgress(await pr.json());

        // 检查完成状态
        const sr = await fetch(`${API}/api/canslim/status`);
        const st = await sr.json();
        if (st.error) {
          setError(st.error);
          setComputing(false);
          setLoading(false);
          setRefreshing(false);
          return;
        }
        if (st.done) {
          // 计算完成 → 获取新缓存结果
          cancelled = true;
          setComputing(false);
          const res = await fetch(`${API}/api/canslim/screen`);
          const data = await res.json();
          const pool2 = (data.stocks_all || data.stocks || []).filter((s: StockItem) => s.score >= 5);
          setStocks(pool2);
          setMeta(data.meta || null);
          setError(data.meta?.error || null);
          setLoading(false);
          setRefreshing(false);
        }
      } catch { /* ignore */ }
    };

    // 立即执行一次 + 每 1.5s 轮询
    poll();
    const timer = setInterval(() => {
      if (!cancelled) poll();
    }, 1500);

    // 超时保护：5 分钟后放弃
    const timeout = setTimeout(() => {
      if (!cancelled) {
        cancelled = true;
        setComputing(false);
        setLoading(false);
        setRefreshing(false);
        setError("计算超时（超过5分钟），请重试");
      }
    }, 300000); // 5min

    return () => {
      cancelled = true;
      clearInterval(timer);
      clearTimeout(timeout);
    };
  }, [computing]);

  const fetchDates = async () => {
    try {
      const r = await fetch(`${API}/api/canslim/dates`);
      const d = await r.json();
      setAvailableDates(d.dates || []);
    } catch { /* ignore */ }
  };

  const lookupStock = async (code: string) => {
    if (!code.trim()) return;
    // 保存当前列表，供"返回列表"使用
    if (stocks.length !== 1) {
      setSavedFullStocks([...stocks]);
      setSavedFullMeta(meta ? {...meta} : null);
    }
    try {
      const r = await fetch(`${API}/api/canslim/lookup?code=${code.trim()}`);
      const d = await r.json();
      if (d.found) {
        setStocks([d.stock]);
        setMeta({...d.meta, cached_at: d.cache_date || d.meta?.cached_at || ""});
        setError(null);
      } else {
        setError(d.msg + ' (' + code + ')');
        setStocks([]);
      }
    } catch { setError('查询失败'); }
  };

  // "返回列表"：恢复保存的完整列表，不走 API
  const goBackToList = () => {
    if (savedFullStocks) {
      setStocks(savedFullStocks);
      setMeta(savedFullMeta);
      setSavedFullStocks(null);
      setSavedFullMeta(null);
      setError(null);
    } else {
      fetchData();
    }
  };

  // 轮询进度
  useEffect(() => {
    if (!loading) return;
    const timer = setInterval(async () => {
      try {
        const r = await fetch(`${API}/api/canslim/progress`);
        setProgress(await r.json());
      } catch { /* ignore */ }
    }, 1500);
    return () => clearInterval(timer);
  }, [loading]);

  // 初始化：加载今天数据 + 获取缓存日期列表
  useEffect(() => {
    fetchData();
    fetchDates();
  }, []);

  const handleRefresh = () => {
    setRefreshing(true);
    fetchData(true);
  };

  const switchDate = (date: string) => {
    setShowDatePicker(false);
    if (date === currentDate) return;
    fetchData(false, date);
  };

  function fmtDate(d: string) {
    if (!d) return "";
    return `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`;
  }

  function dateLabel(d: string) {
    if (d === today) return `今天 (${fmtDate(d)})`;
    if (d === String(Number(today) - 1)) return `昨天 (${fmtDate(d)})`;
    if (d === String(Number(today) - 2)) return `前天 (${fmtDate(d)})`;
    return fmtDate(d);
  }

  /* ─── 加载状态（带进度条） ─── */
  if (loading) return (
    <div className="flex items-center justify-center min-h-[60vh]">
      <div className="w-full max-w-md text-center">
        <div className="animate-spin text-5xl mb-5">⚙️</div>
        <div className="w-full bg-border/40 rounded-full h-3 mb-3 overflow-hidden">
          <div
            className="h-full bg-gradient-to-r from-blue-500 to-purple-500 rounded-full transition-all duration-700 ease-out"
            style={{ width: `${Math.max(2, progress.pct)}%` }}
          />
        </div>
        <p className="text-accent-light text-sm">{progress.message || "CANSLIM 全市场扫描中..."}</p>
        <p className="text-xs text-accent-light/60 mt-2">
          {progress.pct > 0 ? `${progress.pct}%` : "每天只算一次，已缓存则直接读取"}
        </p>
        <p className="text-[10px] text-accent-light/40 mt-1">
          正在获取全市场实时数据和财务数据（并发扫描，请耐心等待）
        </p>
      </div>
    </div>
  );

  if (error) return (
    <div className="text-center py-20">
      <p className="text-rose-500 text-lg mb-2">❌ 获取失败</p>
      <p className="text-accent-light text-sm mb-4">{error}</p>
      <button onClick={() => fetchData()} className="px-4 py-2 bg-surface border border-border rounded-lg text-sm hover:bg-surface-hover">重试</button>
    </div>
  );

  // 股价筛选（基于高分股票池），同时按 score 降序 + RPS 降序确保顺序正确
  const sortedStocks = [...stocks].sort((a, b) =>
    b.score - a.score || (b.details?.RPS || 0) - (a.details?.RPS || 0)
  );
  const filteredStocks = priceFilter
    ? sortedStocks.filter(s => s.price != null && s.price < priceFilter)
    : sortedStocks;
  const totalPages = Math.max(1, Math.ceil(filteredStocks.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const paginatedStocks = filteredStocks.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  return (
    <div className="space-y-5">

      {/* ─── 标题区域 + 日期切换 ─── */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">📊 CANSLIM 选股结果</h1>
          <p className="text-sm text-accent-light mt-1">
            欧奈尔七维度打分系统 · 基于 tushare Pro 实时数据
            {currentDate && <span className="ml-2 text-xs">📅 {fmtDate(currentDate)}</span>}
            {stocks.length === 1 && <button onClick={goBackToList} className="ml-2 text-xs text-blue-500 hover:text-blue-700">返回列表</button>}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {/* 日期选择器 */}
          <div className="relative">
            <button
              onClick={() => setShowDatePicker(!showDatePicker)}
              className="px-3 py-1.5 text-xs border border-border rounded-lg hover:bg-surface-hover flex items-center gap-1"
            >
              📅 {dateLabel(currentDate || today)}
            </button>
            {showDatePicker && (
              <div className="absolute right-0 top-full mt-1 bg-surface border border-border rounded-xl shadow-lg z-10 min-w-[140px] overflow-hidden">
                {availableDates.length === 0 && (
                  <div className="px-3 py-2 text-xs text-accent-light">暂无历史缓存</div>
                )}
                {availableDates.map((d: any) => (
                  <button
                    key={d.date}
                    onClick={() => switchDate(d.date)}
                    className={`w-full text-left px-3 py-2 text-xs hover:bg-surface-hover border-b border-border/50 last:border-0
                      ${d.date === currentDate ? "bg-blue-50 text-blue-600 font-medium" : "text-accent-light"}`}
                  >
                    <div>{dateLabel(d.date)}</div>
                    <div className="text-[10px] opacity-60">{d.count} 只 · {d.cached_at}</div>
                  </button>
                ))}
                {availableDates.length > 0 && currentDate !== today && (
                  <button
                    onClick={() => switchDate(today)}
                    className="w-full text-left px-3 py-2 text-xs text-blue-600 hover:bg-blue-50 border-t border-border font-medium"
                  >
                    ⬆ 返回今天
                  </button>
                )}
              </div>
            )}
          </div>
          <div className="flex items-center gap-1.5 bg-surface border border-border rounded-lg px-2 py-1">
            <input id="stockSearch" defaultValue="" placeholder="代码"
              onKeyDown={e => e.key === 'Enter' && lookupStock((e.target as HTMLInputElement).value)}
              className="w-16 text-xs bg-transparent outline-none" />
            <button onClick={() => {
              const inp = document.getElementById('stockSearch') as HTMLInputElement;
              if (inp) lookupStock(inp.value);
            }} className="text-xs text-accent font-medium">搜索</button>
          </div>
          <button
            onClick={handleRefresh}
            disabled={refreshing || loading}
            className="px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-surface-hover disabled:opacity-50"
          >
            {refreshing ? "刷新中..." : "🔄 刷新"}
          </button>
        </div>
      </div>

      {/* ─── 市场弱势提示 ─── */}
      {meta && !meta.market_ok && (
        <div className="rounded-lg bg-rose-50 border border-rose-200 p-3 text-xs text-rose-700">
          ⚠️ {meta.market_tip || "市场走弱（" + meta.market_count + "/4指数站上MA10）"}
        </div>
      )}

      {/* ─── 统计卡片 ─── */}
      {meta && (
        <div className="grid grid-cols-6 gap-3">
          {[
            ["📈 覆盖范围", `${meta.total_all} 只`, "全市场基础池"],
            ["📊 RPS 基数", `${meta.total_rps_base || '~'} 只`, "全市场排名基准"],
            ["🎯 通过筛选", `${meta.total_screened} 只`, "通过C/A门控+评分≥3"],
            ["⭐ 高分股票", `${meta.total_high_score ?? "?"} 只`, "通过筛选内≥5"],
            ["💵 当前显示", `${paginatedStocks.length}/${filteredStocks.length} 只`, priceFilter ? `股价 < ${priceFilter}元 · 第${safePage}页` : `全部高分 · 第${safePage}页`],
            ["⏱ 计算耗时", `${meta.elapsed} 秒`, meta.cached_at],
          ].map(([icon, val, sub]) => (
            <div key={icon as string} className="rounded-xl border border-border bg-surface p-3">
              <div className="text-xs text-accent-light">{icon}</div>
              <div className="text-lg font-bold mt-0.5">{val}</div>
              <div className="text-xs text-accent-light mt-0.5">{sub}</div>
            </div>
          ))}
        </div>
      )}

      {/* ─── 过滤漏斗 ─── */}
      {meta && (
        <div className="rounded-xl border border-border bg-surface overflow-hidden">
          <div className="flex items-center justify-between px-3 py-1.5 bg-blue-50/50 border-b border-border/60">
            <span className="text-[11px] font-semibold text-blue-700">📊 过滤漏斗</span>
            <span className="text-[10px] text-accent-light/60">{meta.cached_at}</span>
          </div>
          <div className="p-3 text-xs">
            {meta.filter_stats && (
              <div className="flex flex-wrap items-center gap-x-1 gap-y-1">
                {Object.entries(meta.filter_stats).map(([step, count], i) => (
                  <span key={step} className="inline-flex items-center gap-1">
                    {i > 0 && <span className="text-border/60 text-[10px]">→</span>}
                    <span className="inline-flex items-baseline gap-0.5 px-1.5 py-0.5 rounded bg-border/20">
                      {step} <b className="text-foreground/80">{count}</b>
                    </span>
                  </span>
                ))}
              </div>
            )}
            {meta.market_tip && (
              <div className="mt-2 text-[10px] text-accent-light/60">{meta.market_tip}</div>
            )}
          </div>
        </div>
      )}

      {/* ─── 股价筛选按钮 ─── */}
      {meta && (meta.total_high_score ?? 0) > 0 && (
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-accent-light font-medium">💵 股价筛选：</span>
          {([null, 100, 50] as const).map(v => (
            <button key={v ?? "all"} onClick={() => { setPriceFilter(v); setPage(1); }}
              className={`px-2.5 py-1 text-xs rounded-lg border transition-colors
                ${priceFilter === v
                  ? "bg-accent text-white border-accent"
                  : "bg-surface text-accent-light border-border hover:border-accent/40"}`}>
              {v === null ? "全部" : `< ${v}元`}
            </button>
          ))}
          {priceFilter && <span className="text-[10px] text-accent-light ml-1">过滤后 {filteredStocks.length} 只</span>}
        </div>
      )}

      {/* ─── 股票卡列表 ─── */}
      {filteredStocks.length === 0 ? (
        <div className="text-center py-16 text-accent-light">
          <p className="text-2xl mb-2">🏜️</p>
          <p>暂无股票通过筛选</p>
          <p className="text-xs mt-1">市场大势偏弱或基本面条件过于严格</p>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          {paginatedStocks.map((stock) => {
            const rank = filteredStocks.indexOf(stock) + 1;
            return (
            <div
              key={stock.code}
              className="rounded-xl border border-border bg-surface p-4 hover:border-accent/30 cursor-pointer transition-colors"
              onClick={() => setSelected(selected?.code === stock.code ? null : stock)}
            >
              {/* 头部 */}
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center justify-center w-5 h-5 rounded text-[10px] font-bold bg-border/50 text-accent-light">
                    {rank}
                  </span>
                  <span className="font-bold text-sm">{stock.name}</span>
                  <span className="text-accent-light text-xs">{stock.code}</span>
                </div>
                <div className={`text-lg font-bold ${stock.score >= 6 ? "text-rose-500" : stock.score >= 3 ? "text-amber-500" : "text-accent-light"}`}>
                  {stock.score}/8
                </div>
              </div>

              {/* 维度圆点 */}
              <div className="flex gap-1.5 mb-2">
                {DIM_ORDER.map(dim => {
                  const d = stock.details[dim];
                  const pass = d?.pass === true;
                  return (
                    <div
                      key={dim}
                      className={`w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-bold
                        ${pass ? "text-white" : "text-accent-light bg-border/50"}`}
                      style={{ backgroundColor: pass ? DIM_LABELS[dim]?.color : undefined }}
                      title={`${DIM_LABELS[dim]?.label}: ${pass ? "✅" : "❌"}`}
                    >
                      {dim}
                    </div>
                  );
                })}
              </div>

              {/* 关键指标 */}
              <div className="flex gap-4 text-xs text-accent-light">
                <span>💰 {stock.details['流通市值']}</span>
                <span>💵 {stock.price?.toFixed(2)}</span>
                <span>🏭 {stock.industry || '-' }</span>
                <span>📊 RPS {stock.details['RPS']?.toFixed(1)}</span>
                <span>🔄 {stock.details['换手率']}</span>
              </div>

              {/* 展开详情 */}
              {selected?.code === stock.code && (
                <div className="mt-3 pt-3 border-t border-border space-y-1.5">
                  {DIM_ORDER.map(dim => {
                    const d = stock.details[dim];
                    if (!d) return null;
                    let extra = "";
                    if (dim === "N" && d.near_high_ratio) {
                      const gainPct = d.gain_from_low != null ? (d.gain_from_low * 100).toFixed(0) : "-";
                      extra = `距高${(100 - d.near_high_ratio * 100).toFixed(0)}% 涨${gainPct}%`;
                    }
                    if (dim === "A" && d.roe)
                      extra = `ROE${d.roe} CAGR${d.avg_growth_5yr || "暂无"}`;
                    if (dim === "L" && d.sector_rank != null && d.sector_count) {
                      const pct = (d.sector_rank / d.sector_count * 100).toFixed(0);
                      extra = `${d.sector_name || ""} 板块内 ${d.sector_rank}/${d.sector_count} (前${pct}%)`;
                    }
                    if (dim === "L" && !d.sector_count && d.sector_name) {
                      extra = `${d.sector_name || ""}`;
                    }
                    if (dim === "I" && d.momentum_annualized != null) {
                      extra = `年化${d.momentum_annualized}% R²=${d.momentum_r2}`;
                    }
                    return (
                      <div key={dim} className="flex items-center gap-2 text-xs">
                        <span className={`shrink-0 w-5 h-5 rounded flex items-center justify-center text-[10px] font-bold text-white ${d.pass ? '' : 'opacity-50'}`}
                          style={{ backgroundColor: DIM_LABELS[dim]?.color }}>
                          {dim}
                        </span>
                        <span className={d.pass ? "text-emerald-600" : "text-rose-400"}>{d.pass ? "✔" : "✘"}</span>
                        <span className="font-medium text-foreground/80">{DIM_LABELS[dim]?.label}</span>
                        <span className="ml-auto text-accent-light">
                          {dim === "L"
                            ? `板块RPS ${d.value ?? ""} (全场 ${d.global_rps ?? ""})`
                            : d.value ?? d.roe ?? ""}
                          {dim === "L" && extra && (
                            <span className="ml-1.5 text-gray-400 text-[10px]">| {extra}</span>
                          )}
                        </span>
                        {dim !== "L" && extra && <span className="text-gray-500 text-[10px] ml-1">{extra}</span>}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
          })}
        </div>
      )}

      {/* ─── 分页导航 ─── */}
      {filteredStocks.length > PAGE_SIZE && (
        <div className="flex items-center justify-between text-xs text-accent-light">
          <span>共 {filteredStocks.length} 只，第 {safePage}/{totalPages} 页</span>
          <div className="flex gap-1">
            <button onClick={() => setPage(p => Math.max(1, p - 1))} disabled={safePage <= 1}
              className="px-2.5 py-1 rounded border border-border disabled:opacity-30 hover:bg-surface-hover">
              ← 上一页
            </button>
            {Array.from({ length: Math.min(totalPages, 7) }, (_, i) => {
              let pageNum: number;
              if (totalPages <= 7) {
                pageNum = i + 1;
              } else if (safePage <= 4) {
                pageNum = i + 1;
              } else if (safePage >= totalPages - 3) {
                pageNum = totalPages - 6 + i;
              } else {
                pageNum = safePage - 3 + i;
              }
              return (
                <button key={pageNum} onClick={() => setPage(pageNum)}
                  className={`px-2 py-1 rounded border ${safePage === pageNum ? "bg-accent text-white border-accent" : "border-border hover:bg-surface-hover"}`}>
                  {pageNum}
                </button>
              );
            })}
            <button onClick={() => setPage(p => Math.min(totalPages, p + 1))} disabled={safePage >= totalPages}
              className="px-2.5 py-1 rounded border border-border disabled:opacity-30 hover:bg-surface-hover">
              下一页 →
            </button>
          </div>
        </div>
      )}

      {/* ─── G: 板块强度排名 ─── */}
      {meta?.sector_rankings && Object.keys(meta.sector_rankings).length > 0 && (
        <div className="rounded-xl border border-border bg-surface p-4">
          <div className="text-sm font-bold mb-3">📊 板块强度排名（G维度）</div>
          <div className="grid grid-cols-3 gap-4">
            {Object.entries(meta.sector_rankings).map(([period, list]: [string, any]) => (
              <div key={period}>
                <div className="text-xs text-accent-light mb-2 font-medium">{period}涨幅</div>
                <div className="space-y-1">
                  {(list as [string, number][]).map(([name, val], i) => (
                    <div key={name} className="flex items-center gap-2 text-xs">
                      <span className="w-4 h-4 rounded-full bg-blue-600 text-white flex items-center justify-center text-[9px] font-bold">{i + 1}</span>
                      <span className="flex-1">{name}</span>
                      <span className={val >= 0 ? "text-rose-500 font-medium" : "text-emerald-500 font-medium"}>{val > 0 ? "+" : ""}{val.toFixed(2)}%</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ─── 底部方法说明 ─── */}
      <div className="rounded-xl border border-border bg-surface p-4 text-xs text-accent-light leading-relaxed">
        <strong className="text-foreground">📖 CANSLIM 八维度详解</strong>
        <div className="mt-2 grid grid-cols-2 gap-x-6 gap-y-2">
          {Object.entries(DIM_LABELS).map(([k, v]) => {
            const desc: Record<string, string> = {
              C: "最近单季扣非净利润同比增长 ≥ 25%（排除一次性收益干扰）",
              A: "净资产收益率 ROE ≥ 17% 且 近3年净利润复合增速 ≥ 20%（长期盈利能力）",
              N: "接近52周新高（当前价/250日最高价 ≥ 85%）",
              S: "流通市值 50~500 亿元，避免过小仙股和过大拉不动的巨无霸",
              L: "板块内RPS前20%龙头（同板块内按RPS排序去后50%，前20%亮灯）",
              I: "25日动量得分 0-100（五福双翼算法：年化×R²，平方权重）",
              G: "所属行业在5/10/20日板块涨幅均排名前6，资金在往这个行业流",
              M: "4指数MA10法：沪深300/中证1000/创业板指/上证指数中≥2个站上10日均线则大势正常",
            };
            return (
              <div key={k}>
                <span className="font-semibold text-foreground">{v.label}</span>
                <p className="text-accent-light/70">{desc[k]}</p>
              </div>
            );
          })}
        </div>
        <p className="mt-3 text-accent-light/50">
          数据来源: tushare Pro 实时行情 | 策略参考: 威廉·欧奈尔 CANSLIM 系统
        </p>
      </div>
    </div>
  );
}
