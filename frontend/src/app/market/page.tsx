"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { getApiUrl } from "@/lib/get-api-url";

const API = getApiUrl();

/* ═══════════════════════════════════════════ */
/*  大盘日历：交割日 / 月末季末 / 节日 / 财报    */
/*  数据源：GET /api/market-calendar?month=YYYYMM */
/* ═══════════════════════════════════════════ */

type DayInfo = {
  date: string;        // YYYY-MM-DD
  is_trade: boolean;
  holiday: string | null;
  adjust: boolean;     // 调休上班（周末开盘）
  futures: boolean;    // 股指期货交割日
  etf_option: boolean; // ETF 期权到期日
  a50: boolean;        // SGX A50 结算日
  month_end: boolean;
  quarter_end: boolean;
  report: boolean;     // 财报披露截止
};

const WEEK_CN = ["一", "二", "三", "四", "五", "六", "日"];

type WeekStat = { weekday: number; name: string; avg_pct: number; win_rate: number; count: number };
type WeekEffect = { index_name: string; years: number; months: number; end_date: string; stats: WeekStat[]; label: string };

/* ── 日内效应：上午 vs 下午 + 日内形态（同花顺） ── */
type SessionStat = {
  date: string;
  am_pct: number | null;
  pm_pct: number | null;
  am_vol_share: number | null;
  am_high: number | null; am_low: number | null;
  pm_high: number | null; pm_low: number | null;
};
type PctAgg = { avg: number | null; win_rate: number | null; count: number };
type ShapeStat = { name: string; count: number; avg_pct: number };
type IntradayEffect = {
  index_name: string;
  end_date: string | null;
  sessions: SessionStat[];
  am_pct: PctAgg;
  pm_pct: PctAgg;
  bias: string | null;
  shapes: ShapeStat[];
  shape_total: number;
  note: string;
};

/* 星期效应窗口：月窗口（1/3/6 月）+ 年窗口（1/3/5/10 年） */
const WEEK_WINDOWS: { label: string; m?: number; y?: number }[] = [
  { label: "1月", m: 1 },
  { label: "3月", m: 3 },
  { label: "6月", m: 6 },
  { label: "1年", y: 1 },
  { label: "3年", y: 3 },
  { label: "5年", y: 5 },
  { label: "10年", y: 10 },
];

/* 徽章优先级（格子小，最多展示 2 个） */
const badgePrio = (d: DayInfo): { key: string; cls: string; txt: string }[] => {
  const bs: { key: string; cls: string; txt: string }[] = [];
  if (d.holiday) bs.push({ key: "holiday", cls: "bg-emerald-50 text-emerald-600 border-emerald-200", txt: `🎉${d.holiday}` });
  if (d.futures) bs.push({ key: "futures", cls: "bg-red-50 text-red-600 border-red-200", txt: "🔥期指" });
  if (d.a50) bs.push({ key: "a50", cls: "bg-cyan-50 text-cyan-600 border-cyan-200", txt: "🇸🇬A50" });
  if (d.etf_option) bs.push({ key: "etf", cls: "bg-amber-50 text-amber-600 border-amber-200", txt: "⚡期权" });
  if (d.report) bs.push({ key: "report", cls: "bg-violet-50 text-violet-600 border-violet-200", txt: "📊财报" });
  if (d.quarter_end) bs.push({ key: "qend", cls: "bg-blue-100 text-blue-700 border-blue-300", txt: "季末" });
  else if (d.month_end) bs.push({ key: "mend", cls: "bg-sky-50 text-sky-600 border-sky-200", txt: "月末" });
  if (d.adjust) bs.push({ key: "adjust", cls: "bg-yellow-50 text-yellow-700 border-yellow-200", txt: "调休" });
  return bs.slice(0, 2);
};

export default function MarketPage() {
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [days, setDays] = useState<DayInfo[] | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  const ym = `${year}${String(month).padStart(2, "0")}`;

  const load = useCallback(async () => {
    setLoading(true);
    setErr("");
    try {
      const r = await fetch(`${API}/api/market-calendar?month=${ym}`);
      const j = await r.json();
      if (j.error) throw new Error(j.error);
      setDays(j.days);
    } catch (e) {
      setErr(`日历拉取失败：${e instanceof Error ? e.message : e}`);
      setDays(null);
    } finally {
      setLoading(false);
    }
  }, [ym]);

  useEffect(() => {
    load();
  }, [load]);

  /* ── 星期效应：上证指数近 N 月/年（默认 5 年覆盖一轮完整牛熊） ── */
  const [week, setWeek] = useState<WeekEffect | null>(null);
  const [weekErr, setWeekErr] = useState("");
  const [weekWin, setWeekWin] = useState<{ label: string; m?: number; y?: number }>({ label: "5年", y: 5 });

  useEffect(() => {
    setWeek(null);
    setWeekErr("");
    const q = weekWin.m ? `months=${weekWin.m}` : `years=${weekWin.y}`;
    fetch(`${API}/api/market-calendar/weekly-effect?${q}`)
      .then((r) => r.json())
      .then((j) => {
        if (j.error) setWeekErr(j.error);
        else setWeek({ ...j, label: weekWin.label });
      })
      .catch(() => setWeekErr("星期效应拉取失败"));
  }, [weekWin]);

  /* ── 日内效应：上证指数 上午vs下午 + 日内形态（同花顺） ── */
  const [intraday, setIntraday] = useState<IntradayEffect | null>(null);
  const [intradayErr, setIntradayErr] = useState("");
  useEffect(() => {
    setIntraday(null);
    setIntradayErr("");
    fetch(`${API}/api/market-calendar/intraday-effect?index=000001.SH`)
      .then((r) => r.json())
      .then((j) => {
        if (j.error) setIntradayErr(j.error);
        else setIntraday(j);
      })
      .catch(() => setIntradayErr("日内效应拉取失败"));
  }, []);

  const todayWd = (now.getDay() + 6) % 7;
  const weekMax = week && week.stats.length > 0
    ? Math.max(...week.stats.map((s) => Math.abs(s.avg_pct)), 0.05)
    : 1;

  const shift = (d: number) => {
    const dt = new Date(year, month - 1 + d, 1);
    setYear(dt.getFullYear());
    setMonth(dt.getMonth() + 1);
  };
  const backToday = () => {
    setYear(now.getFullYear());
    setMonth(now.getMonth() + 1);
  };

  /* 首日星期偏移（周一开头）+ 本月天数 */
  const grid = useMemo(() => {
    const first = new Date(year, month - 1, 1);
    const offset = (first.getDay() + 6) % 7;
    const nDays = new Date(year, month, 0).getDate();
    return { offset, nDays };
  }, [year, month]);

  const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;

  /* 本月事件列表（右侧）：只展示有标注的日子，普通周末休市不列 */
  const events = useMemo(() => {
    if (!days) return [];
    return days.filter((d) => badgePrio(d).length > 0).map((d) => {
      const dt = new Date(d.date + "T00:00:00");
      const bs = badgePrio(d);
      return {
        ...d,
        weekday: WEEK_CN[(dt.getDay() + 6) % 7],
        monthday: dt.getDate(),
        badges: bs,
      };
    });
  }, [days]);

  return (
    <div className="space-y-4">
      {/* 标题 + 月份切换 */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-bold">📆 大盘日历</h1>
          <span className="text-sm text-accent-light">交割日 · 月末季末 · 节日 · 财报</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button onClick={() => shift(-1)} className="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-surface-hover">‹</button>
          <span className="min-w-28 text-center text-base font-bold">
            {year} 年 {month} 月
          </span>
          <button onClick={() => shift(1)} className="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-surface-hover">›</button>
          <button
            onClick={backToday}
            className={`ml-2 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
              year === now.getFullYear() && month === now.getMonth() + 1
                ? "bg-stone-200 text-accent-light cursor-default"
                : "bg-accent text-white hover:bg-accent-hover"
            }`}
          >
            回今天
          </button>
        </div>
      </div>

      {/* 图例 */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-xl border border-border bg-white px-4 py-2.5 text-xs">
        <span className="font-semibold text-accent-light">图例</span>
        <span className="flex items-center gap-1"><span className="rounded border border-red-200 bg-red-50 px-1.5 py-0.5 text-red-600">🔥期指</span>每月第三个周五</span>
        <span className="flex items-center gap-1"><span className="rounded border border-cyan-200 bg-cyan-50 px-1.5 py-0.5 text-cyan-600">🇸🇬A50</span>倒数第二个交易日</span>
        <span className="flex items-center gap-1"><span className="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-amber-600">⚡期权</span>每月第四个周三</span>
        <span className="flex items-center gap-1"><span className="rounded border border-violet-200 bg-violet-50 px-1.5 py-0.5 text-violet-600">📊财报</span>4/30 · 8/31 · 10/31 截止</span>
        <span className="flex items-center gap-1"><span className="rounded border border-sky-200 bg-sky-50 px-1.5 py-0.5 text-sky-600">📅月末</span>每季末加标</span>
        <span className="flex items-center gap-1"><span className="rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-emerald-600">🎉节日</span>休市</span>
        <span className="flex items-center gap-1"><span className="rounded border border-yellow-200 bg-yellow-50 px-1.5 py-0.5 text-yellow-700">调休</span>周末开盘</span>
        <span className="text-accent-light">· 交割/财报遇休市顺延至下一交易日 · 休市格子为灰色</span>
      </div>

      {err && <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-600">{err}</div>}

      <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
        {/* ── 月历网格 ── */}
        <div className="rounded-xl border border-border bg-white p-3">
          <div className="grid grid-cols-7 gap-1.5">
            {WEEK_CN.map((w, i) => (
              <div key={w} className={`pb-1 text-center text-xs font-semibold ${i >= 5 ? "text-red-400" : "text-accent-light"}`}>
                周{w}
              </div>
            ))}
            {Array.from({ length: grid.offset }).map((_, i) => (
              <div key={`e${i}`} />
            ))}
            {Array.from({ length: grid.nDays }).map((_, i) => {
              const dd = i + 1;
              const iso = `${year}-${String(month).padStart(2, "0")}-${String(dd).padStart(2, "0")}`;
              const d = days?.find((x) => x.date === iso);
              if (!d) {
                return <div key={iso} className="min-h-20 rounded-lg border border-dashed border-border/60" />;
              }
              const wd = (new Date(iso + "T00:00:00").getDay() + 6) % 7;
              const isToday = iso === todayStr;
              const isWeekend = wd >= 5;
              const bs = badgePrio(d);
              const extra = (d.holiday ? 1 : 0) + (d.futures ? 1 : 0) + (d.a50 ? 1 : 0) + (d.etf_option ? 1 : 0) + (d.report ? 1 : 0) + (d.month_end ? 1 : 0) + (d.adjust ? 1 : 0);
              return (
                <div
                  key={iso}
                  className={`min-h-20 rounded-lg border p-1.5 transition-colors ${
                    isToday
                      ? "border-orange-400 bg-orange-50/60 ring-2 ring-orange-300/60"
                      : d.is_trade
                        ? "border-border bg-white hover:bg-surface-hover"
                        : "border-border bg-stone-50/70"
                  }`}
                >
                  <div className={`flex items-center justify-between text-xs ${isToday ? "font-bold text-orange-600" : isWeekend && d.is_trade ? "text-red-400" : d.is_trade ? "text-stone-700" : "text-stone-400"}`}>
                    <span>{dd}</span>
                    {!d.is_trade && <span className="text-[10px]">休</span>}
                    {d.is_trade && isToday && <span className="text-[10px]">今</span>}
                  </div>
                  <div className="mt-1 space-y-0.5">
                    {bs.map((b) => (
                      <div key={b.key} className={`rounded border px-1 py-px text-[10px] leading-4 ${b.cls}`}>
                        {b.txt}
                      </div>
                    ))}
                    {bs.length < 2 && extra > bs.length && (
                      <div className="text-[10px] text-accent-light">+{extra - bs.length}</div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* ── 本月事件列表 ── */}
        <div className="flex flex-col gap-3">
          <div className="rounded-xl border border-border bg-white p-4">
            <h2 className="mb-2 text-sm font-bold text-accent-light">本月事件</h2>
            <div className="max-h-96 space-y-1 overflow-y-auto pr-1">
              {loading && <p className="py-6 text-center text-xs text-accent-light">加载中…</p>}
              {!loading && events.length === 0 && <p className="py-6 text-center text-xs text-accent-light">本月无特殊标注</p>}
              {!loading && events.map((e) => (
                <div key={e.date} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-surface-hover">
                  <span className="w-20 shrink-0 text-accent-light">
                    {e.monthday}日 · 周{e.weekday}
                  </span>
                  <div className="flex flex-wrap gap-1">
                    {e.badges.map((b) => (
                      <span key={b.key} className={`rounded border px-1 py-px ${b.cls}`}>{b.txt}</span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-border bg-white p-4 text-xs leading-6 text-accent-light">
            <h2 className="mb-1 text-sm font-bold text-accent-light">规则速览</h2>
            <p>· 股指期货交割日 = 每月第三个周五（遇节假日顺延下一交易日）</p>
            <p>· SGX A50 结算日 = 每月倒数第二个交易日（隔夜盘影响次日 A 股开盘）</p>
            <p>· ETF 期权到期日 = 每月第四个周三（上交所，顺延规则同上）</p>
            <p>· 财报截止：4/30 年报+一季报、8/31 中报、10/31 三季报（遇周末顺延）</p>
            <p>· 月末资金面收紧，季末更甚；交割周波动加大</p>
          </div>
        </div>
      </div>

      {/* ── 星期效应 ── */}
      <div className="rounded-xl border border-border bg-white p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold">📊 星期效应</h2>
          <div className="flex items-center gap-2 text-xs">
            <span className="text-accent-light">
              {week ? `${week.index_name} · 近${week.label}（至 ${week.end_date?.slice(0, 4)}-${week.end_date?.slice(4, 6)}-${week.end_date?.slice(6, 8)}）` : "加载中…"}
            </span>
            <div className="flex overflow-hidden rounded-lg border border-border">
              {WEEK_WINDOWS.map((w) => (
                <button
                  key={w.label}
                  onClick={() => setWeekWin(w)}
                  className={`px-2 py-1 transition-colors ${weekWin.label === w.label ? "bg-accent text-white" : "hover:bg-surface-hover"}`}
                >
                  {w.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {weekErr && <p className="text-xs text-red-500">{weekErr}</p>}
        {week && (
          <>
            <div className="grid grid-cols-5 gap-2">
              {week.stats.map((s) => (
                <div
                  key={s.weekday}
                  className={`rounded-lg border p-3 text-center transition-colors ${
                    todayWd === s.weekday
                      ? "border-orange-400 bg-orange-50/60 ring-2 ring-orange-300/60"
                      : "border-border bg-white"
                  }`}
                >
                  <div className="text-xs font-semibold text-accent-light">
                    {s.name}
                    {todayWd === s.weekday && <span className="ml-1 text-orange-500">今</span>}
                  </div>
                  <div className={`text-xl font-bold ${s.avg_pct >= 0 ? "text-up" : "text-down"}`}>
                    {s.avg_pct > 0 ? "+" : ""}{s.avg_pct}%
                  </div>
                  <div className="text-xs text-accent-light">胜率 {s.win_rate}%</div>
                  <div className="relative mt-2 h-1.5 rounded bg-stone-100">
                    <div className="absolute left-1/2 top-0 h-full w-px bg-stone-300" />
                    <div
                      className={`absolute top-0 h-full rounded ${s.avg_pct >= 0 ? "left-1/2 bg-up" : "right-1/2 bg-down"}`}
                      style={{ width: `${Math.min(100, (Math.abs(s.avg_pct) / weekMax) * 50)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-2 text-[11px] text-accent-light">
              平均涨跌幅 vs 0 的中位线（左侧绿=跌、右侧红=涨）；样本 {week.stats[0]?.count ?? 0}~{week.stats[week.stats.length - 1]?.count ?? 0} 天/星期 · 涨红跌绿为 A 股配色
            </p>
          </>
        )}
      </div>

      {/* ── 日内效应：上午 vs 下午 + 日内形态（同花顺） ── */}
      <div className="rounded-xl border border-border bg-white p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold">📉 日内效应</h2>
          <span className="text-xs text-accent-light">
            {intraday ? `${intraday.index_name} · 上午(09:35-11:30) vs 下午(13:05-15:00) · 近${intraday.sessions.length}个交易日` : "加载中…"}
          </span>
        </div>

        {intradayErr && <p className="text-xs text-red-500">{intradayErr}</p>}
        {intraday && (
          <>
            {/* 上午 / 下午 对比 */}
            <div className="grid gap-3 sm:grid-cols-2">
              {[
                { label: "上午", agg: intraday.am_pct, hint: "09:35-11:30" },
                { label: "下午", agg: intraday.pm_pct, hint: "13:05-15:00" },
              ].map((seg) => (
                <div key={seg.label} className="rounded-lg border border-border bg-white p-3">
                  <div className="flex items-center justify-between text-xs font-semibold text-accent-light">
                    <span>{seg.label}段</span>
                    <span className="font-normal text-accent-light/70">{seg.hint}</span>
                  </div>
                  <div className="mt-1 flex items-center gap-3">
                    <div className={`text-2xl font-bold ${(seg.agg.avg ?? 0) >= 0 ? "text-up" : "text-down"}`}>
                      {seg.agg.avg == null ? "—" : `${seg.agg.avg > 0 ? "+" : ""}${seg.agg.avg}%`}
                    </div>
                    <div className="text-xs text-accent-light">
                      胜率 <span className="font-semibold text-stone-800">{seg.agg.win_rate ?? "—"}%</span>
                      <span className="ml-1 text-accent-light/60">({seg.agg.count}天)</span>
                    </div>
                  </div>
                  <div className="relative mt-2 h-1.5 rounded bg-stone-100">
                    <div className="absolute left-1/2 top-0 h-full w-px bg-stone-300" />
                    <div
                      className={`absolute top-0 h-full rounded ${(seg.agg.avg ?? 0) >= 0 ? "left-1/2 bg-up" : "right-1/2 bg-down"}`}
                      style={{ width: `${Math.min(100, (Math.abs(seg.agg.avg ?? 0) / weekMax) * 50)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>

            {/* 综合结论 */}
            {intraday.bias && (
              <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-xs text-amber-700">
                日内偏好：{intraday.bias} · 样本仅近 {intraday.sessions.length} 个完整交易日，参考性有限
              </p>
            )}

            {/* 逐日明细 */}
            <div className="mt-4">
              <h3 className="mb-2 text-xs font-semibold text-accent-light">逐日明细（同花顺5分K线）</h3>
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-border text-left text-accent-light">
                    <th className="py-1.5 font-medium">日期</th>
                    <th className="py-1.5 text-right font-medium">上午%</th>
                    <th className="py-1.5 text-right font-medium">下午%</th>
                    <th className="py-1.5 text-right font-medium">上午量占比</th>
                    <th className="py-1.5 text-right font-medium">日内波动</th>
                  </tr>
                </thead>
                <tbody>
                  {intraday.sessions.map((s) => (
                    <tr key={s.date} className="border-b border-border/60">
                      <td className="py-1.5 font-medium text-stone-700">{s.date}</td>
                      <td className={`py-1.5 text-right font-semibold ${(s.am_pct ?? 0) >= 0 ? "text-up" : "text-down"}`}>
                        {s.am_pct == null ? "—" : `${s.am_pct > 0 ? "+" : ""}${s.am_pct}%`}
                      </td>
                      <td className={`py-1.5 text-right font-semibold ${(s.pm_pct ?? 0) >= 0 ? "text-up" : "text-down"}`}>
                        {s.pm_pct == null ? "—" : `${s.pm_pct > 0 ? "+" : ""}${s.pm_pct}%`}
                      </td>
                      <td className="py-1.5 text-right text-accent-light">
                        {s.am_vol_share == null ? "—" : `${s.am_vol_share}%`}
                      </td>
                      <td className="py-1.5 text-right text-accent-light">
                        {s.am_low != null && s.pm_high != null
                          ? `${(s.pm_high - s.am_low).toFixed(1)}`
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* 日内形态分布（近8个月日线） */}
            {intraday.shapes.length > 0 && (
              <div className="mt-4">
                <h3 className="mb-2 text-xs font-semibold text-accent-light">
                  日内形态分布（近 {intraday.shape_total} 个交易日 · 日线）
                </h3>
                <div className="grid gap-1.5 sm:grid-cols-2">
                  {intraday.shapes.map((sh) => (
                    <div key={sh.name} className="flex items-center gap-2 text-xs">
                      <span className="w-24 shrink-0 text-stone-700">{sh.name}</span>
                      <div className="relative h-1.5 flex-1 rounded bg-stone-100">
                        <div
                          className="absolute left-0 top-0 h-full rounded bg-accent/70"
                          style={{ width: `${(sh.count / intraday.shape_total) * 100}%` }}
                        />
                      </div>
                      <span className="w-24 shrink-0 text-right text-accent-light">
                        {sh.count}天 · {sh.avg_pct > 0 ? "+" : ""}{sh.avg_pct}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <p className="mt-3 text-[11px] leading-4 text-accent-light">{intraday.note}</p>
          </>
        )}
      </div>
    </div>
  );
}
