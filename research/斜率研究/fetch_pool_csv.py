# -*- coding: utf-8 -*-
"""
大池子数据拉取 — 用户分类表全覆盖：第三列 23 只代码全部 + 第二列每个行业自动补 1 只
（上市超 3 年的最早标的），拉 3 年日线 + 咕咕嘎嘎斜率，输出到大池子文件夹。

策略：拉 4 年（20220801~20260819）计算斜率，输出最近 3 年（20230821 起）保证前段无空洞。
输出列：date,open,high,low,close,volume,a5,a10,a20,a30 + manifest.csv（label=品类名）
用法：unset http_proxy https_proxy all_proxy && cd Dovish && PYTHONIOENCODING=utf-8 backend/.venv/Scripts/python research/斜率研究/fetch_pool_csv.py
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
OUT_DIR = HERE / "大池子"
OUT_DIR.mkdir(exist_ok=True)

load_dotenv(ROOT / "backend" / ".env")
TOKEN = os.getenv("TUSHARE_TOKEN")
if not TOKEN:
    sys.exit("TUSHARE_TOKEN 未配置（backend/.env）")
ts.set_token(TOKEN)
pro = ts.pro_api()

RAD = 57.2958

# ── 用户分类表第三列：全部代码（516010 出现两处只拉一次，以真实名称为准） ──
POOL = [
    {"ts_code": "512890.SH", "name": "华泰柏瑞中证红利低波动ETF", "cat": "策略"},
    {"ts_code": "515080.SH", "name": "中证红利ETF", "cat": "策略"},
    {"ts_code": "512690.SH", "name": "鹏华中证酒ETF", "cat": "消费"},
    {"ts_code": "516010.SH", "name": "物流ETF", "cat": "交运公用"},
    {"ts_code": "512010.SH", "name": "易方达沪深300医药卫生ETF", "cat": "医药"},
    {"ts_code": "159992.SZ", "name": "创新药ETF", "cat": "医药"},
    {"ts_code": "562500.SH", "name": "华夏中证机器人ETF", "cat": "科技"},
    {"ts_code": "516920.SH", "name": "汇添富中证芯片产业ETF", "cat": "科技"},
    {"ts_code": "515050.SH", "name": "华夏中证5G通信主题ETF", "cat": "科技"},
    {"ts_code": "515790.SH", "name": "华泰柏瑞中证光伏产业ETF", "cat": "新能源"},
    {"ts_code": "159755.SZ", "name": "电池ETF", "cat": "新能源"},
    {"ts_code": "516160.SH", "name": "新能源ETF", "cat": "新能源"},
    {"ts_code": "512660.SH", "name": "国泰中证军工ETF", "cat": "高端制造"},
    {"ts_code": "159667.SZ", "name": "国泰中证机床ETF", "cat": "高端制造"},
    {"ts_code": "512400.SH", "name": "南方中证申万有色金属ETF", "cat": "周期"},
    {"ts_code": "515220.SH", "name": "国泰中证煤炭ETF", "cat": "周期"},
    {"ts_code": "512880.SH", "name": "国泰中证全指证券公司ETF", "cat": "金融"},
    {"ts_code": "512800.SH", "name": "华宝中证银行ETF", "cat": "金融"},
    {"ts_code": "159611.SZ", "name": "广发中证全指电力公用事业ETF", "cat": "交运公用"},
    {"ts_code": "513100.SH", "name": "国泰纳斯达克100ETF(QDII)", "cat": "海外"},
    {"ts_code": "513180.SH", "name": "华夏恒生科技ETF(QDII)", "cat": "海外"},
    {"ts_code": "518880.SH", "name": "华安易富黄金ETF", "cat": "商品"},
    {"ts_code": "159985.SZ", "name": "华夏饲料豆粕期货ETF", "cat": "商品"},
]

# ── 第二列行业补齐（第三列没给代码的行业，每行业 1 只）
# prefer = 优先代码（验证名称含关键词后采用）；排除 联接/混合/FOF（非场内ETF）
AUTO_EXTRA = [
    {"cat": "消费", "kws": ["家电"], "prefer": "159996.SZ"},
    {"cat": "消费", "kws": ["农业", "养殖"], "prefer": "159825.SZ"},
    {"cat": "医药", "kws": ["中药"], "prefer": "159647.SZ"},
    {"cat": "医药", "kws": ["器械", "cxo"], "prefer": "159883.SZ"},
    {"cat": "科技", "kws": ["电子", "信息技术"], "prefer": "159997.SZ"},
    {"cat": "科技", "kws": ["软件", "云计算"], "prefer": "159852.SZ"},
    {"cat": "科技", "kws": ["人工智能"], "prefer": "159819.SZ"},
    {"cat": "科技", "kws": ["传媒", "游戏"], "prefer": "512980.SH"},
    {"cat": "科技", "kws": ["vr", "元宇宙", "虚拟现实"], "prefer": "159786.SZ"},
    {"cat": "新能源", "kws": ["风电", "氢能", "碳中和", "环保"], "prefer": "512580.SH"},
    {"cat": "高端制造", "kws": ["电力设备", "输配电"], "allow_lof": True},
    {"cat": "周期", "kws": ["稀土"], "prefer": "516780.SH"},
    {"cat": "周期", "kws": ["钢铁"], "prefer": "515210.SH"},
    {"cat": "周期", "kws": ["石油", "油气"], "prefer": "159697.SZ"},
    {"cat": "周期", "kws": ["建材", "基建", "房地产", "地产"], "prefer": "512200.SH"},
    {"cat": "金融", "kws": ["非银"], "prefer": "512070.SH"},
    {"cat": "海外", "kws": ["标普"], "prefer": "513500.SH"},
    {"cat": "海外", "kws": ["日经", "日本", "德国", "法国", "沙特"], "prefer": "513000.SH"},
    {"cat": "商品", "kws": ["白银"], "allow_lof": True, "prefer": "161226.SZ"},
    {"cat": "商品", "kws": ["原油"], "allow_lof": True, "prefer": "501018.SH"},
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
    """已有 23 只 + 自动补齐行业（prefer 优先，排除联接/混合/FOF），返回 target 列表。"""
    targets = [dict(t) for t in POOL]
    funds = pro.fund_basic(market="E", fund_type="ETF", status="L",
                           fields="ts_code,name,list_date")
    funds["list_date"] = pd.to_datetime(funds["list_date"], format="%Y%m%d", errors="coerce")
    # 默认排除 联接/混合/FOF/LOF（非标准场内 ETF）；allow_lof 的行业放宽
    def _pool_filter(a):
        return (funds if a.get("allow_lof")
                else funds[~funds["name"].str.contains("联接|混合|FOF|LOF", regex=True)])
    old = funds[funds["list_date"] < pd.Timestamp("20230821")]  # >3年
    old_codes = {t["ts_code"].split(".")[0] for t in targets}
    print(f"全市场场内ETF {len(funds)} 只，上市超3年 {len(old)} 只\n")
    for a in AUTO_EXTRA:
        pool = _pool_filter(a)
        pool_old = pool[pool["list_date"] < pd.Timestamp("20230821")]
        pick = None
        # 1) prefer 代码：存在且名称含关键词则采用
        if a.get("prefer"):
            p = pool_old[pool_old["ts_code"] == a["prefer"]]
            if not p.empty and any(k in p.iloc[0]["name"].lower() for k in a["kws"]):
                pick = p.iloc[0]
        # 2) 自动：关键词匹配，上市最早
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
        if first > OUT_START:
            print(f"起点 {first} ✗ 上市不足 3 年，跳过")
            skipped.append((code, f"起点{first}"))
            continue
        print(f"起点 {first} ✓")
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
    print(f"\n大池子 {len(rows)} 只 → {OUT_DIR}/manifest.csv")
    if skipped:
        print("跳过:")
        for c, why in skipped:
            print(f"  {c}: {why}")


if __name__ == "__main__":
    main()
