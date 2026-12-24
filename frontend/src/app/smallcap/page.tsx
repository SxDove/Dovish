"use client";

import { useState, useEffect, useMemo } from "react";
import { getApiUrl } from "@/lib/get-api-url";
const API = getApiUrl();

/* ─── 类型定义 ─────────────────────────────── */
interface Stock {
  code: string;
  ts_code: string;
  name: string;
  industry: string;
  price: number;
  change_pct: number;
  total_mv: number;
  circ_mv: number;
  pe_ttm: number | null;
  pb: number | null;
  revenue: number;
  n_income: number;
  cut_profit: number;
  cut_ratio: number | null;
  // 双因子
  f1_momentum: number | null;    // 因子1 原始值 = 年化 × R²
  f1_annualized: number | null;  // 年化涨幅 %
  f1_r2: number | null;          // R²
  a5: number | null;             // A5 角度斜率（度）
  a20: number | null;            // A20 角度斜率（度）
  f2_slope_diff: number | null;  // 因子2 原始值 = A20 − A5
  score1: number | null;         // 因子1 截面评分 0~100
  score2: number | null;         // 因子2 截面评分 0~100
  score: number | null;          // 综合评分 = 两者各 50%
  bars?: number;
}

interface Meta {
  trade_date?: string;
  total_market?: number;
  after_mv_price?: number;
  after_name_filter?: number;
  financial_fetched?: number;
  financial_ok?: number;
  matched?: number;
  score_calc?: number;
  gain_dropped?: number;
  elapsed?: number;
  cached_at?: string;
  from_cache?: boolean;
  notes?: string[];
  limits?: Record<string, string>;
  error?: string;
}

interface ScreenResp {
  stocks: Stock[];
  stocks_all: Stock[];
  meta: Meta;
}

/* ─── 默认筛选条件（用户指定）───────────────── */
const DEFAULTS = {
  mv_min: 10,
  mv_max: 100,
  price_max: 10,
  revenue_min: 1,
};

export default function SmallcapPage() {
  const [data, setData] = useState<ScreenResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [params, setParams] = useState(DEFAULTS);
  const [sortKey, setSortKey] = useState<keyof Stock>("score");
  const [sortAsc, setSortAsc] = useState(false);   // 默认按综合评分降序，最强的在前

  async function load(force = false) {
    setLoading(true);
    setErr(null);
    try {
      const qs = new URLSearchParams({
        mv_min: String(params.mv_min),
        mv_max: String(params.mv_max),
        price_max: String(params.price_max),
        revenue_min: String(params.revenue_min),
        ...(force ? { force: "true" } : {}),
      });
      const res = await fetch(`${API}/api/smallcap/screen?${qs}`);
      if (!res.ok) throw new Error(`请求失败: ${res.status}`);
      const d: ScreenResp = await res.json();
      if (d.meta?.error) throw new Error(d.meta.error);
      setData(d);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /* ─── 排序 ───────────────────────────────── */
  const rows = useMemo(() => {
    if (!data?.stocks) return [];
    const arr = [...data.stocks];
    arr.sort((a, b) => {
      const va = a[sortKey] ?? 0;
      const vb = b[sortKey] ?? 0;
      if (typeof va === "number" && typeof vb === "number") {
        return sortAsc ? va - vb : vb - va;
      }
      return sortAsc
        ? String(va).localeCompare(String(vb))
        : String(vb).localeCompare(String(va));
    });
    return arr;
  }, [data, sortKey, sortAsc]);

  function toggleSort(k: keyof Stock) {
    if (sortKey === k) setSortAsc(!sortAsc);
    else {
      setSortKey(k);
      setSortAsc(true);
    }
  }

  /* ─── 格式化 ─────────────────────────────── */
  /** 红涨绿跌（中国习惯） */
  function pctColor(v: number) {
    return v > 0 ? "text-up" : v < 0 ? "text-down" : "text-accent-light";
  }
  /** 财务数字：小市值股常有百万级利润，4 位小数才不丢精度 */
  function fin(v: number) {
    if (v == null) return "-";
    return Math.abs(v) < 0.01 ? v.toFixed(4) : v.toFixed(2);
  }
  /** 评分色阶：低灰 → 高红（红=强，符合红涨绿跌习惯） */
  function scoreColor(v: number) {
    if (v >= 80) return "#dc2626";   // 强
    if (v >= 60) return "#ea580c";
    if (v >= 40) return "#ca8a04";
    if (v >= 20) return "#78716c";
    return "#a8a29e";                // 弱
  }

  const cols: { k: keyof Stock; label: string; title?: string }[] = [
    { k: "code", label: "代码" },
    { k: "name", label: "名称" },
    { k: "price", label: "股价" },
    { k: "change_pct", label: "涨跌幅" },
    { k: "total_mv", label: "总市值(亿)" },
    { k: "revenue", label: "营收(亿)" },
    { k: "n_income", label: "净利(亿)" },
    { k: "cut_profit", label: "扣非(亿)" },
    { k: "cut_ratio", label: "扣非/净利" },
    { k: "pe_ttm", label: "PE" },
    { k: "pb", label: "PB" },
    { k: "industry", label: "行业" },
    { k: "score", label: "综合评分", title: "因子1×50% + 因子2×50%，截面百分位 0~100" },
    { k: "score1", label: "因子1评分", title: "五福动量(20日) = 年化涨幅 × R²，截面百分位" },
    { k: "f1_annualized", label: "年化%", title: "五福动量年化涨幅" },
    { k: "f1_r2", label: "R²", title: "趋势线性度（五福加权回归）" },
    { k: "score2", label: "因子2评分", title: "A20 − A5（角斜率差），截面百分位" },
    { k: "a5", label: "A5°", title: "5日均线角度斜率（45°≈日涨1%）" },
    { k: "a20", label: "A20°", title: "20日均线角度斜率" },
    { k: "f2_slope_diff", label: "A20−A5", title: "因子2原始值：短期斜率相对中期斜率的回落幅度" },
  ];

  return (
    <div className="space-y-5">
      {/* ─── 标题 ─── */}
      <div className="flex items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold">💎 小市值选股</h1>
          <p className="text-sm text-accent-light mt-1">
            总市值 {DEFAULTS.mv_min}–{DEFAULTS.mv_max} 亿 · 净利润 &gt; 0 · 营收 &gt;{" "}
            {DEFAULTS.revenue_min} 亿 · 扣非净利润 &gt; 0 · 股价 &lt; {DEFAULTS.price_max} 元
          </p>
          <p className="text-xs text-side mt-1">
            范围：仅主板 · 已剔除创业板 300/301、科创板 688、北交所、ST/退市、
            停牌股、上市不满 1 年的次新股
          </p>
        </div>
        <button
          onClick={() => load(true)}
          disabled={loading}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm text-white hover:bg-blue-700 disabled:opacity-50 transition-colors shrink-0"
        >
          {loading ? "扫描中…" : "重新扫描"}
        </button>
      </div>

      {/* ─── 条件调节 ─── */}
      <div className="rounded-xl border border-border bg-surface p-4">
        <p className="text-xs text-accent-light mb-3">调节条件（改动后点「重新扫描」）</p>
        <div className="flex flex-wrap gap-4 items-end">
          {(
            [
              ["mv_min", "市值下限(亿)", 1],
              ["mv_max", "市值上限(亿)", 1],
              ["price_max", "股价上限(元)", 0.1],
              ["revenue_min", "营收下限(亿)", 0.1],
            ] as const
          ).map(([k, label, step]) => (
            <label key={k} className="flex flex-col gap-1">
              <span className="text-[11px] text-accent-light">{label}</span>
              <input
                type="number"
                step={step}
                value={params[k]}
                onChange={(e) =>
                  setParams({ ...params, [k]: Number(e.target.value) })
                }
                className="w-28 rounded-lg border border-border bg-white px-2.5 py-1.5 text-sm outline-none focus:border-blue-400 transition-colors"
              />
            </label>
          ))}
        </div>
      </div>

      {/* ─── 错误 ─── */}
      {err && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-600">
          {err}
        </div>
      )}

      {/* ─── 结果 ─── */}
      {data && (
        <>
          {/* 统计条 */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            {[
              ["全市场", data.meta.total_market, "只"],
              ["市值+股价初筛", data.meta.after_mv_price, "只"],
              ["去ST后", data.meta.after_name_filter, "只"],
              ["已查财务", data.meta.financial_fetched, "只"],
              ["命中", data.meta.matched, "只"],
              ["耗时", data.meta.elapsed, "秒"],
            ].map(([label, val, unit]) => (
              <div
                key={String(label)}
                className="rounded-xl border border-border bg-surface px-3 py-2.5"
              >
                <div className="text-[11px] text-accent-light">{label}</div>
                <div className="text-lg font-bold tabular-nums">
                  {val ?? "-"}
                  <span className="text-xs font-normal text-accent-light ml-0.5">
                    {unit}
                  </span>
                </div>
              </div>
            ))}
          </div>

          {/* 元信息 */}
          <div className="rounded-xl border border-border bg-surface p-3 text-[11px] text-accent-light space-y-1">
            <div>
              数据交易日：<span className="text-foreground">{data.meta.trade_date}</span>
              {data.meta.from_cache && (
                <span className="ml-2 text-side">（缓存结果）</span>
              )}
              <span className="ml-2">缓存时间：{data.meta.cached_at}</span>
            </div>
            {(data.meta.notes || []).map((n, i) => (
              <div key={i} className="text-side">
                ⚠ {n}
              </div>
            ))}
            <div className="pt-1">
              扣非净利润为<span className="text-foreground">近似推算值</span>
              （Tushare income 表无 np_cut 字段，按「营业利润−营业外收入+营业外支出」×（1−实际税率）估算），
              用于 &gt;0 判断，不可与财报披露值精确比较。
            </div>
          </div>

          {/* 表格 */}
          <div className="rounded-xl border border-border bg-surface overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-border bg-surface-hover">
                    <th className="py-2 px-2 text-left text-accent-light font-medium">
                      #
                    </th>
                    {cols.map((c) => (
                      <th
                        key={String(c.k)}
                        onClick={() => toggleSort(c.k)}
                        className="py-2 px-2 text-left whitespace-nowrap text-accent-light font-medium cursor-pointer select-none hover:text-foreground"
                      >
                        {c.label}
                        {sortKey === c.k && (
                          <span className="ml-1">{sortAsc ? "▲" : "▼"}</span>
                        )}
                      </th>
                    ))}
                    <th className="py-2 px-2 text-left text-accent-light font-medium">
                      报告期
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((s, i) => (
                    <tr
                      key={s.code}
                      className="border-b border-border/50 hover:bg-surface-hover/60 transition-colors"
                    >
                      <td className="py-2 px-2 text-accent-light tabular-nums">
                        {i + 1}
                      </td>
                      <td className="py-2 px-2 font-mono">{s.code}</td>
                      <td className="py-2 px-2 font-medium whitespace-nowrap">
                        {s.name}
                      </td>
                      <td className="py-2 px-2 tabular-nums">
                        {s.price?.toFixed(2)}
                      </td>
                      <td
                        className={`py-2 px-2 tabular-nums ${pctColor(s.change_pct)}`}
                      >
                        {s.change_pct > 0 ? "+" : ""}
                        {s.change_pct?.toFixed(2)}%
                      </td>
                      <td className="py-2 px-2 tabular-nums">{s.total_mv?.toFixed(1)}</td>
                      <td className="py-2 px-2 tabular-nums">{fin(s.revenue)}</td>
                      <td className="py-2 px-2 tabular-nums">{fin(s.n_income)}</td>
                      <td className="py-2 px-2 tabular-nums">{fin(s.cut_profit)}</td>
                      <td className="py-2 px-2 tabular-nums">
                        {s.cut_ratio == null ? (
                          "-"
                        ) : (
                          <span
                            className={
                              s.cut_ratio < 50
                                ? "text-side"
                                : s.cut_ratio > 90
                                ? "text-down"
                                : ""
                            }
                            title="扣非占净利比例，越低说明利润越依赖非经常性损益"
                          >
                            {s.cut_ratio.toFixed(1)}%
                          </span>
                        )}
                      </td>
                      <td className="py-2 px-2 tabular-nums">
                        {s.pe_ttm ?? "-"}
                      </td>
                      <td className="py-2 px-2 tabular-nums">{s.pb ?? "-"}</td>
                      <td className="py-2 px-2 text-accent-light whitespace-nowrap">
                        {s.industry || "-"}
                      </td>
                      {cols.slice(12).map((c) => {
                        const v = s[c.k] as number | null;
                        const title =
                          v == null
                            ? `K线不足（仅 ${s.bars ?? 0} 根，疑似停牌），无法计算`
                            : c.title;
                        // 综合评分：加粗 + 色阶
                        if (c.k === "score") {
                          return (
                            <td
                              key={String(c.k)}
                              className="py-2 px-2 tabular-nums font-bold"
                              title={title}
                            >
                              {v == null ? (
                                <span className="text-accent-light font-normal">-</span>
                              ) : (
                                <span style={{ color: scoreColor(v) }}>
                                  {v.toFixed(1)}
                                </span>
                              )}
                            </td>
                          );
                        }
                        // 因子评分：0~100 色阶
                        if (c.k === "score1" || c.k === "score2") {
                          return (
                            <td
                              key={String(c.k)}
                              className="py-2 px-2 tabular-nums"
                              title={title}
                            >
                              {v == null ? (
                                <span className="text-accent-light">-</span>
                              ) : (
                                <span style={{ color: scoreColor(v) }}>
                                  {v.toFixed(1)}
                                </span>
                              )}
                            </td>
                          );
                        }
                        // 角度斜率：45° 为警戒线（≈ 日涨 1%）
                        if (c.k === "a5" || c.k === "a20") {
                          return (
                            <td
                              key={String(c.k)}
                              className={`py-2 px-2 tabular-nums ${
                                v == null
                                  ? "text-accent-light"
                                  : Math.abs(v) >= 45
                                  ? "text-side"
                                  : ""
                              }`}
                              title={
                                v == null
                                  ? title
                                  : `${v.toFixed(2)}°（45°≈均线日涨1%）`
                              }
                            >
                              {v == null ? "-" : v.toFixed(2)}
                            </td>
                          );
                        }
                        return (
                          <td
                            key={String(c.k)}
                            className={`py-2 px-2 tabular-nums ${
                              v == null
                                ? "text-accent-light"
                                : c.k === "change_pct" || c.k === "f2_slope_diff"
                                ? pctColor(v)
                                : ""
                            }`}
                            title={title}
                          >
                            {v == null
                              ? "-"
                              : c.k === "f1_r2"
                              ? v.toFixed(4)
                              : c.k === "f1_annualized" ||
                                c.k === "change_pct" ||
                                c.k === "f2_slope_diff"
                              ? `${v > 0 ? "+" : ""}${v.toFixed(2)}`
                              : v.toFixed(2)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr>
                      <td
                        colSpan={cols.length + 2}
                        className="py-8 text-center text-accent-light"
                      >
                        没有符合条件的股票
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <p className="text-[11px] text-accent-light">
            共 {rows.length} 只 · 点击列头排序（默认按综合评分降序）· 「扣非/净利」偏低（
            <span className="text-side">橙色</span>
            ）说明利润较多来自非经常性损益，需留意
          </p>
          <p className="text-[11px] text-accent-light leading-relaxed">
            <span className="text-foreground font-medium">因子1</span> = 五福动量(20日)
            = 年化涨幅 × R²（对数价格加权最小二乘）
            &nbsp;·&nbsp;
            <span className="text-foreground font-medium">因子2</span> = A20 − A5（咕咕嘎嘎均线角度斜率差，45°≈均线日涨1%）
            <br />
            综合评分 = 因子1评分 × 50% + 因子2评分 × 50%，两者均为
            <span className="text-foreground">截面百分位（0~100）</span>；
            仅对筛选命中后的 {data.meta.score_calc ?? rows.length} 只拉 K 线计算。
            因子2 越大说明<span className="text-foreground">短期斜率相对中期回落越多</span>
            （即回调后中期趋势仍向上），符合「斜率企稳」逻辑。
            {data.meta.gain_dropped ? (
              <span className="text-side">
                {" "}
                · 另有 {data.meta.gain_dropped} 只因窗口内停牌（K线不足）无法计算，
                对应列显示「-」
              </span>
            ) : null}
          </p>
        </>
      )}

      {loading && !data && (
        <div className="rounded-xl border border-border bg-surface p-10 text-center text-sm text-accent-light">
          正在扫描全市场…（市值+股价初筛后逐只拉财务，约需 1–2 分钟）
        </div>
      )}
    </div>
  );
}
