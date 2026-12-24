# -*- coding: utf-8 -*-
"""
修复 ETF 份额折算导致的 close 跳变（2026-08-20 发现）：
  7 个脏点（未复权 close 在折算日 ±50%~±220% 跳变）→ 前复权（折算日前 OHLC × factor）
  → 重算 a5/a10/a20/a30 角度列（gugu_angles 同 fetch_slope_csv）
用法：cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python fix_split.py
"""
import math
from pathlib import Path

import numpy as np
import pandas as pd

from fetch_slope_csv import gugu_angles

HERE = Path(__file__).resolve().parent
POOL = HERE / "大池子"

# (code, 折算日, 说明) —— 折算日 close 相对前一日跳变倍数即 factor
SPLITS = [
    ("512200", "20240812", "房地产 份额折算 +170%"),
    ("516160", "20240918", "新能源 份额折算 +221%"),
    ("515220", "20240412", "煤炭 份额折算 -50%"),
    ("512800", "20250707", "银行 份额折算 -50%"),
    ("159667", "20260610", "工业母机 份额折算 -67%"),
    ("515050", "20260513", "5G通信 份额折算 -65%"),
    ("516780", "20260525", "稀土 份额折算 -50%"),
]

for code, split_date, note in SPLITS:
    csv_path = POOL / f"{code}_三年斜率.csv"
    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    df["date"] = df["date"].astype(str)
    idx = df.index[df["date"] == split_date]
    if len(idx) == 0:
        print(f"✗ {code}: 折算日 {split_date} 不在数据中，跳过")
        continue
    i = int(idx[0])
    if i == 0:
        print(f"✗ {code}: 折算日在首行，无法计算 factor，跳过")
        continue
    c_t = float(df.loc[i, "close"])
    c_p = float(df.loc[i - 1, "close"])
    factor = c_t / c_p
    # 前复权：折算日之前的 OHLC 全部 × factor
    df.loc[:i - 1, ["open", "high", "low", "close"]] *= factor
    # 重算角度列
    closes = df["close"].astype(float).tolist()
    for n in (5, 10, 20, 30):
        df[f"a{n}"] = [gugu_angles(closes[: k + 1], n) for k in range(len(closes))]
    df.to_csv(csv_path, index=False, encoding="utf-8-sig", float_format="%.4f")
    # 校验：折算日修复后 ret
    ret_adj = float(df.loc[i, "close"] / df.loc[i - 1, "close"] - 1)
    print(f"✓ {code} {note}: factor=×{factor:.4f} → 折算日 ret 修复为 {ret_adj*100:+.2f}%（应≈0~±3%）")
