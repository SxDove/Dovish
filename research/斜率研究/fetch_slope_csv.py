# -*- coding: utf-8 -*-
"""
拉取 ETF 一年日线 + 咕咕嘎嘎角度斜率（TDX移植），输出 CSV 到本文件夹。

公式（咕咕嘎嘎3.0 模块2，见同目录 咕咕嘎嘎斜率公式.md）：
    MA_n(t)   = mean(close[t-n+1 .. t])
    K(t)      = LN( MA_n(t) / MA_n(t-1) )
    ANG_n(t)  = ATAN( K(t) × 100 ) × 57.2958
    A_n(t)    = ( ANG_n(t) + ANG_n(t-1) ) / 2        # 两日平滑

策略：拉 2 年数据计算，输出最近 1 年（保证全年斜率都有值，前段无空洞）。
用法：
    cd backend && .venv/Scripts/python ../research/斜率研究/fetch_slope_csv.py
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
ROOT = HERE.parents[1]  # Dovish/（斜率研究 → research → Dovish）
load_dotenv(ROOT / "backend" / ".env")

TOKEN = os.getenv("TUSHARE_TOKEN")
if not TOKEN:
    sys.exit("TUSHARE_TOKEN 未配置（backend/.env）")
ts.set_token(TOKEN)
pro = ts.pro_api()

RAD = 57.2958  # 180/π

# 目标：代码、名称、性格标签、计算起始（2年前）、输出起始（1年前）
# 按"性格"分类选代表：高波动成长 / 慢牛消费 / 周期快牛 / 商品避险 /
# 海外长牛 / 低波对照 / 强势主题 / 高β脉冲 / 公用防守 / 医药慢周期
TARGETS = [
    {"ts_code": "562500.SH", "name": "华夏中证机器人ETF", "label": "高波动成长·机器人"},
    {"ts_code": "516920.SH", "name": "汇添富中证芯片产业ETF", "label": "高波动成长·芯片"},
    {"ts_code": "512690.SH", "name": "鹏华中证酒ETF", "label": "慢牛消费"},
    {"ts_code": "515220.SH", "name": "国泰中证煤炭ETF", "label": "周期快牛"},
    {"ts_code": "518880.SH", "name": "华安易富黄金ETF", "label": "商品避险"},
    {"ts_code": "513100.SH", "name": "国泰纳斯达克100ETF(QDII)", "label": "海外长牛T+0"},
    {"ts_code": "512890.SH", "name": "华泰柏瑞中证红利低波动ETF", "label": "低波对照"},
    {"ts_code": "512660.SH", "name": "国泰中证军工ETF", "label": "强势主题"},
    {"ts_code": "512880.SH", "name": "国泰中证全指证券公司ETF", "label": "高β脉冲"},
    {"ts_code": "159611.SZ", "name": "广发中证全指电力公用事业ETF", "label": "公用防守"},
    {"ts_code": "512010.SH", "name": "易方达沪深300医药卫生ETF", "label": "医药慢周期"},
]
END = "20260819"


def gugu_angles(closes, n):
    """咕咕嘎嘎 A_n（两日平滑角度，度°）。数据不足返回 None。"""
    if len(closes) < n + 3:
        return None
    vals = []
    for end in (len(closes), len(closes) - 1):  # 今日 + 昨日
        ma_now = float(np.mean(closes[end - n:end]))
        ma_prev = float(np.mean(closes[end - n - 1:end - 1]))
        k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        vals.append(math.atan(k * 100) * RAD)
    return (vals[0] + vals[1]) / 2.0


def fetch_fund(ts_code, start, end):
    """拉 ETF 日线（fund_daily），按日期升序返回。"""
    df = pro.fund_daily(ts_code=ts_code, start_date=start, end_date=end)
    if df is None or df.empty:
        sys.exit(f"{ts_code} 无数据返回，检查积分权限（fund_daily 需≥120积分）")
    return df.sort_values("trade_date").reset_index(drop=True)


def add_slopes(df):
    """逐日滚动计算 a5/a10/a20/a30 角度斜率。"""
    closes = df["close"].astype(float).tolist()
    for n in (5, 10, 20, 30):
        df[f"a{n}"] = [gugu_angles(closes[: i + 1], n) for i in range(len(closes))]
    return df


def main():
    rows = []
    for t in TARGETS:
        code = t["ts_code"]
        calc_start = t.get("calc_start", "20240801")
        out_start = t.get("out_start", "20250819")
        print(f"拉取 {code} {t['name']}（{t['label']}） {calc_start}~{END} ...")
        df = fetch_fund(code, calc_start, END)
        df = add_slopes(df)
        out = df[df["trade_date"] >= out_start].copy()
        out = out.rename(columns={"trade_date": "date", "vol": "volume"})
        cols = ["date", "open", "high", "low", "close", "volume",
                "a5", "a10", "a20", "a30"]
        out = out[cols]
        csv_path = HERE / f"{code.split('.')[0]}_一年斜率.csv"
        n_rows = len(out)
        n_nan = int(out[["a5", "a10", "a20", "a30"]].isna().sum().sum())
        try:
            out.to_csv(csv_path, index=False, encoding="utf-8-sig", float_format="%.4f")
            print(f"  ✓ {code.split('.')[0]} {t['label']}: {n_rows} 行，斜率空缺 {n_nan} 个 → {csv_path.name}")
        except PermissionError:
            print(f"  ✗ {code.split('.')[0]} 文件被占用（可能在 Excel/编辑器中打开），跳过写入")
        rows.append({"code": code.split(".")[0], "name": t["name"], "label": t["label"],
                     "rows": n_rows})

    # 写样本清单（供分析脚本读取性格标签）
    manifest = pd.DataFrame(rows)
    manifest.to_csv(HERE / "manifest.csv", index=False, encoding="utf-8-sig")
    print(f"\n样本清单 {len(rows)} 只 → manifest.csv")


if __name__ == "__main__":
    main()
