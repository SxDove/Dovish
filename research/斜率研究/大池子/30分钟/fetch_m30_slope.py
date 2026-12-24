# -*- coding: utf-8 -*-
"""
大池子 ETF 30分钟K线 + 咕咕嘎嘎斜率 生成器
数据源: 腾讯分钟K线 (ifzq.gtimg.cn, m30, 最多800根 ≈ 5个月)
公式: 与 fetch_slope_csv.py 一致 (MA→LN→ATAN→两日平滑)
输出: XXX_30分斜率.csv (date=YYYYMMDDHHMM, open,high,low,close,volume, a5,a10,a20,a30)
"""
import os, sys, math, json, time, gzip
from pathlib import Path
import urllib.request
import pandas as pd
import numpy as np
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
RAD = 57.2958
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Referer": "https://gu.qq.com/"}

def tencent_min(code, period="m30", n=800, retries=3):
    pre = "sh" if code.startswith(("5", "6", "9")) else "sz"
    url = f"https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={pre}{code},{period},,{n}"
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=15) as r:
                d = r.read()
            try:
                j = json.loads(d.decode("utf-8"))
            except Exception:
                j = json.loads(gzip.decompress(d).decode("utf-8"))
            node = j["data"][f"{pre}{code}"]
            rows = node.get(period) or node.get("data") or []
            out = []
            for r0 in rows:
                # [time, open, close, high, low, volume, {}, turnover]
                out.append({"date": r0[0], "open": float(r0[1]), "close": float(r0[2]),
                            "high": float(r0[3]), "low": float(r0[4]), "volume": float(r0[5])})
            return out
        except Exception:
            time.sleep(1.0 * (i + 1))
    return []

def gugu_angles(closes, n):
    """咕咕嘎嘎 A_n: (ANG(t)+ANG(t-1))/2, 度°"""
    if len(closes) < n + 3:
        return None
    vals = []
    for end in (len(closes), len(closes) - 1):
        ma_now = float(np.mean(closes[end - n:end]))
        ma_prev = float(np.mean(closes[end - n - 1:end - 1]))
        k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        vals.append(math.atan(k * 100) * RAD)
    return (vals[0] + vals[1]) / 2.0

# 30分钟斜率窗口: 3/5=分时超快/快线, 20/40/60/80/120 = 5/10/15/20/30日线
SLOPE_WINDOWS = [(3, "a3"), (5, "a5"), (20, "a20"), (40, "a40"), (60, "a60"), (80, "a80"), (120, "a120")]
SLOPE_COLS = [c for _, c in SLOPE_WINDOWS]

def add_slopes(rows):
    closes = [r["close"] for r in rows]
    for i, r in enumerate(rows):
        for n, col in SLOPE_WINDOWS:
            r[col] = gugu_angles(closes[: i + 1], n)
    return rows

def main():
    # 收集大池子(上级目录)里所有 ETF 代码
    codes = []
    for f in sorted(HERE.parent.glob("*_三年斜率.csv")):
        codes.append(f.name.split("_")[0])
    if not codes:
        print("没找到 *_三年斜率.csv"); return
    print(f"共 {len(codes)} 只 ETF: {codes}")

    ok, fail = 0, []
    for code in codes:
        rows = tencent_min(code)
        if len(rows) < 60:
            fail.append(code)
            print(f"  ✗ {code}: 仅 {len(rows)} 根")
            continue
        rows = add_slopes(rows)
        df = pd.DataFrame(rows)
        df["date"] = df["date"].astype(str)
        out = df[["date", "open", "high", "low", "close", "volume"] + SLOPE_COLS]
        p = HERE / f"{code}_30分斜率.csv"
        out.to_csv(p, index=False, encoding="utf-8-sig", float_format="%.4f")
        n_nan = int(out[SLOPE_COLS].isna().sum().sum())
        print(f"  ✓ {code}: {len(out)} 根, 斜率空缺 {n_nan} → {p.name}")
        ok += 1
        time.sleep(0.25)
    print(f"\n完成: 成功 {ok}, 失败 {len(fail)} {fail}")

if __name__ == "__main__":
    main()
