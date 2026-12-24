# -*- coding: utf-8 -*-
"""
宽基数据拉取 — 用户分类表第一类「宽基」全覆盖：代表代码 + 每个子类自动补 1 只
（上市超 3 年的最早标的），拉 3 年日线 + 咕咕嘎嘎斜率，输出到 宽基 文件夹。

策略：拉 4 年（20220801~20260819）计算斜率，输出最近 3 年（20230821 起）保证前段无空洞。
输出列：date,open,high,low,close,volume,a5,a10,a20,a30 + manifest.csv（label=宽基子类名）
用法：unset http_proxy https_proxy all_proxy && cd Dovish && PYTHONIOENCODING=utf-8 backend/.venv/Scripts/python research/斜率研究/fetch_wide_csv.py
"""

import os
import sys
import math
from pathlib import Path

import numpy as np
import pandas as pd
import tushare as ts
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]  # Dovish/
OUT_DIR = HERE / "宽基"
OUT_DIR.mkdir(exist_ok=True)

load_dotenv(ROOT / "backend" / ".env")
TOKEN = os.getenv("TUSHARE_TOKEN")
if not TOKEN:
    sys.exit("TUSHARE_TOKEN 未配置（backend/.env）")
ts.set_token(TOKEN)
pro = ts.pro_api()

RAD = 57.2958

# ── 宽基子类：用户表代表代码 ──
POOL = [
    {"ts_code": "510050.SH", "name": "华夏上证50ETF", "cat": "上证50"},
    {"ts_code": "510300.SH", "name": "华泰柏瑞沪深300ETF", "cat": "沪深300"},
    {"ts_code": "588000.SH", "name": "华夏上证科创板50成份ETF", "cat": "科创50"},
    # 中证2000（微盘代表）：场内最早 2023-09-14 上市，差 3.5 周满 3 年，允许起点放宽
    {"ts_code": "562660.SH", "name": "华夏中证2000ETF", "cat": "中证2000", "allow_new": True},
]

# ── 其余子类自动补齐（每子类 1 只，上市最早）──
AUTO_EXTRA = [
    {"cat": "中证500", "kws": ["中证500"], "prefer": "510500.SH"},
    {"cat": "中证800/1000/2000", "kws": ["中证1000"], "prefer": "512100.SH"},
    {"cat": "创业板", "kws": ["创业板"], "prefer": "159915.SZ"},
    {"cat": "科创50/100", "kws": ["科创100"], "prefer": "588190.SH"},
    {"cat": "双创/北证", "kws": ["科创创业", "双创"], "prefer": "159781.SZ"},
    {"cat": "双创/北证", "kws": ["北证50"], "prefer": "159585.SZ"},
    {"cat": "A50/核心", "kws": ["a50", "核心资产", "基本面50", "央视50"], "prefer": "159601.SZ"},
    {"cat": "全指", "kws": ["全指"], "prefer": "159946.SZ"},
]

CALC_START = "20220801"
OUT_START = "20230821"
END = "20260819"


def gugu_angles(closes, n):
    if len(closes) < n + 3:
        return None
    vals = []
    for end in (len(closes), len(closes) - 1):
        ma_now = float(np.mean(closes[end - n:end]))
        ma_prev = float(np.mean(closes[end - n - 1:end - 1]))
        k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        vals.append(math.atan(k * 100) * RAD)
    return (vals[0] + vals[1]) / 2.0


def fetch_fund(ts_code, start, end):
    df = pro.fund_daily(ts_code=ts_code, start_date=start, end_date=end)
    if df is None or df.empty:
        return None
    return df.sort_values("trade_date").reset_index(drop=True)


def add_slopes(df):
    closes = df["close"].astype(float).tolist()
    for n in (5, 10, 20, 30):
        df[f"a{n}"] = [gugu_angles(closes[: i + 1], n) for i in range(len(closes))]
    return df


def build_targets():
    """已有 3 只 + 自动补齐（prefer 优先，排除联接/混合/FOF/LOF），返回 target 列表。"""
    targets = [dict(t) for t in POOL]
    funds = pro.fund_basic(market="E", fund_type="ETF", status="L",
                           fields="ts_code,name,list_date")
    funds["list_date"] = pd.to_datetime(funds["list_date"], format="%Y%m%d", errors="coerce")
    funds = funds[~funds["name"].str.contains("联接|混合|FOF|LOF", regex=True)]
    old = funds[funds["list_date"] < pd.Timestamp("20230821")]  # >3年
    old_codes = {t["ts_code"].split(".")[0] for t in targets}
    print(f"全市场场内ETF {len(funds)} 只，上市超3年 {len(old)} 只\n")
    for a in AUTO_EXTRA:
        pool_old = old.copy()
        pick = None
        if a.get("prefer"):
            p = pool_old[pool_old["ts_code"] == a["prefer"]]
            if not p.empty and any(k in p.iloc[0]["name"].lower() for k in a["kws"]):
                pick = p.iloc[0]
        if pick is None:
            hit = pool_old[pool_old["name"].str.lower().apply(
                lambda n: any(k in n for k in a["kws"]))]
            hit = hit[~hit["ts_code"].str.split(".").str[0].isin(old_codes)]
            if not hit.empty:
                pick = hit.sort_values("list_date").iloc[0]
        if pick is None:
            print(f"  ⚠️ {a['cat']} [{','.join(a['kws'])}]: 无上市超3年场内ETF")
            continue
        code = pick["ts_code"]
        targets.append({"ts_code": code, "name": pick["name"], "cat": a["cat"]})
        old_codes.add(code.split(".")[0])
        print(f"  ➕ {a['cat']} [{','.join(a['kws'])}] → {code} {pick['name']} "
              f"(上市{pick['list_date'].strftime('%Y-%m-%d')})")
    return targets


def main():
    targets = build_targets()
    print(f"\n总标的 {len(targets)} 只，开始拉数据...\n")
    rows = []
    skipped = []
    for t in targets:
        code = t["ts_code"]
        csv_path = OUT_DIR / f"{code.split('.')[0]}_三年斜率.csv"
        if csv_path.exists():  # 已拉过，复用
            n = len(pd.read_csv(csv_path))
            rows.append({"code": code.split(".")[0], "name": t["name"],
                         "label": t["cat"], "rows": n})
            print(f"复用 {code} {t['cat']}: {n} 行（已存在）")
            continue
        print(f"拉取 {code}（{t['cat']}） {CALC_START}~{END} ...", end=" ")
        df = fetch_fund(code, CALC_START, END)
        if df is None:
            print("无数据，跳过")
            skipped.append((code, "无数据"))
            continue
        first = df["trade_date"].min()
        if first > OUT_START and not t.get("allow_new"):
            print(f"起点 {first} ✗ 上市不足 3 年，跳过")
            skipped.append((code, f"起点{first}"))
            continue
        print(f"起点 {first} {'✓ 次新放宽(缺头段)' if first > OUT_START else '✓'}")
        df = add_slopes(df)
        out = df[df["trade_date"] >= OUT_START].copy()
        out = out.rename(columns={"trade_date": "date", "vol": "volume"})
        cols = ["date", "open", "high", "low", "close", "volume",
                "a5", "a10", "a20", "a30"]
        out = out[cols]
        n_rows = len(out)
        n_nan = int(out[["a5", "a10", "a20", "a30"]].isna().sum().sum())
        try:
            out.to_csv(csv_path, index=False, encoding="utf-8-sig", float_format="%.4f")
            print(f"  ✓ {code.split('.')[0]} {t['cat']}: {n_rows} 行，斜率空缺 {n_nan} → {csv_path.name}")
        except PermissionError:
            print(f"  ✗ {code.split('.')[0]} 文件被占用，跳过写入")
        rows.append({"code": code.split(".")[0], "name": t["name"], "label": t["cat"],
                     "rows": n_rows})

    manifest = pd.DataFrame(rows)
    manifest.to_csv(OUT_DIR / "manifest.csv", index=False, encoding="utf-8-sig")
    print(f"\n宽基 {len(rows)} 只 → {OUT_DIR}/manifest.csv")
    if skipped:
        print("跳过:")
        for c, why in skipped:
            print(f"  {c}: {why}")


if __name__ == "__main__":
    main()
