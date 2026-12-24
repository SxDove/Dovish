# -*- coding: utf-8 -*-
"""
Tushare 指数 PE/PB 能力探测
===========================
回答四个问题：
  1. 指数一共多少个（分市场）
  2. 有多少指数的 PE/PB 能查到
  3. PE/PB 历史有多长（最早交易日）
  4. 国外/海外指数有没有 PE/PB 数据

用法（backend 目录）：
  .venv\\Scripts\\python.exe scripts\\probe_index_pepb.py
结果同时写入 scripts\\_probe_index_pepb_result.json
"""
import json
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd
import tushare as ts
from dotenv import load_dotenv

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent          # backend/
load_dotenv(ROOT / ".env")
OUT = Path(__file__).resolve().parent / "_probe_index_pepb_result.json"

SLEEP = 0.7          # 每次调用间隔，防限流
RESULT = {"probed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


def call(label, fn, **kw):
    """统一调用入口：节流 + 容错，返回 (ok, df/err)"""
    time.sleep(SLEEP)
    try:
        df = fn(**kw)
        n = 0 if df is None else len(df)
        print(f"  [OK] {label}({kw}) -> {n} 行")
        return True, df
    except Exception as e:
        print(f"  [FAIL] {label}({kw}) -> {type(e).__name__}: {str(e)[:160]}")
        return False, str(e)


def main():
    token = (ROOT / ".env").read_text(encoding="utf-8")
    tok = [l.split("=", 1)[1].strip() for l in token.splitlines() if l.startswith("TUSHARE_TOKEN=")][0]
    ts.set_token(tok)
    pro = ts.pro_api()
    print(f"tushare {ts.__version__}\n")

    # ══════════════════════════════════════════════════
    #  1. 指数总数：按 market 分别统计
    # ══════════════════════════════════════════════════
    print("═══ 1. index_basic 各市场指数数量 ═══")
    markets = ["SSE", "SZSE", "CSI", "CICC", "SW", "MSCI", "OTH"]
    counts, all_idx = {}, {}
    for m in markets:
        ok, df = call("index_basic", pro.index_basic, market=m)
        if ok and df is not None and len(df):
            counts[m] = len(df)
            all_idx[m] = df[["ts_code", "name", "market", "list_date"]].to_dict("records")
        else:
            counts[m] = 0
    RESULT["index_basic_counts"] = counts
    RESULT["index_total"] = sum(counts.values())
    print(f"\n  合计 {RESULT['index_total']} 个指数：{counts}\n")

    # 也试一下不带 market（默认可能返回沪市）
    ok, df_all = call("index_basic", pro.index_basic)
    if ok and df_all is not None:
        RESULT["index_basic_no_market_rows"] = len(df_all)

    # ══════════════════════════════════════════════════
    #  2. 最新交易日：先用 000300.SH 找
    # ══════════════════════════════════════════════════
    print("═══ 2. 找最新有数据的交易日 ═══")
    latest = None
    for d in pd.bdate_range(end=datetime.now().date(), periods=12)[::-1]:
        ds = d.strftime("%Y%m%d")
        ok, df = call("index_dailybasic", pro.index_dailybasic, ts_code="000300.SH",
                      start_date=ds, end_date=ds)
        if ok and df is not None and len(df):
            latest = ds
            print(f"  最新交易日 = {latest}")
            RESULT["latest_trade_date"] = latest
            RESULT["sample_row_000300"] = df.iloc[0].to_dict()
            break
    if latest is None:
        print("!! 拿不到任何 index_dailybasic 数据，后续中断")
        OUT.write_text(json.dumps(RESULT, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        return

    # ══════════════════════════════════════════════════
    #  3. 关键测试：能否按 trade_date 拉全市场指数的 PE/PB
    # ══════════════════════════════════════════════════
    print("\n═══ 3. index_dailybasic 只传 trade_date（一次拿全部） ═══")
    ok, df_td = call("index_dailybasic", pro.index_dailybasic, trade_date=latest)
    if ok and df_td is not None and len(df_td):
        RESULT["by_trade_date"] = {
            "supported": True,
            "rows": len(df_td),
            "with_pe": int(df_td["pe"].notna().sum()) if "pe" in df_td.columns else 0,
            "with_pb": int(df_td["pb"].notna().sum()) if "pb" in df_td.columns else 0,
            "columns": list(df_td.columns),
        }
        pe_rows = df_td[df_td["pe"].notna()] if "pe" in df_td.columns else df_td.iloc[0:0]
        RESULT["by_trade_date"]["codes"] = pe_rows["ts_code"].tolist()
        print(f"  一次拿到 {len(df_td)} 个指数，其中有 PE 的 {len(pe_rows)} 个")
        print("  有 PE 的指数：" + ", ".join(pe_rows["ts_code"].tolist()))
        df_td.to_csv(Path(__file__).resolve().parent / "_probe_idx_pepb_all.csv",
                     index=False, encoding="utf-8-sig")
    else:
        RESULT["by_trade_date"] = {"supported": False, "error": str(df_td)}

    # ══════════════════════════════════════════════════
    #  4. 逐指数探：有没有 PE/PB + 历史起点
    # ══════════════════════════════════════════════════
    print("\n═══ 4. 代表性指数的历史长度 ═══")
    probes = [
        ("000001.SH", "上证指数"), ("000016.SH", "上证50"), ("000010.SH", "上证180"),
        ("000300.SH", "沪深300"), ("000905.SH", "中证500"), ("000852.SH", "中证1000"),
        ("000903.SH", "中证100"), ("000922.SH", "中证红利"), ("000985.CSI", "中证全指"),
        ("399001.SZ", "深证成指"), ("399006.SZ", "创业板指"), ("399005.SZ", "中小100"),
        ("399106.SZ", "深证综指"), ("932000.CSI", "中证2000"), ("000688.SH", "科创50"),
        ("H30533.CSI", "中证港股通"), ("000005.SH", "上证商业指数"),
    ]
    hist = {}
    for code, name in probes:
        ok, df = call("index_dailybasic", pro.index_dailybasic, ts_code=code,
                      start_date="19900101", end_date=latest)
        if ok and df is not None and len(df):
            df = df.sort_values("trade_date")
            has_pe = bool(df["pe"].notna().any()) if "pe" in df.columns else False
            has_pb = bool(df["pb"].notna().any()) if "pb" in df.columns else False
            hist[code] = {
                "name": name, "rows": len(df),
                "first": str(df["trade_date"].iloc[0]), "last": str(df["trade_date"].iloc[-1]),
                "has_pe": has_pe, "has_pb": has_pb,
                "pe_min": float(df["pe"].min()) if has_pe else None,
                "pe_max": float(df["pe"].max()) if has_pe else None,
                "pe_last": float(df["pe"].iloc[-1]) if has_pe else None,
                "pb_last": float(df["pb"].iloc[-1]) if has_pb else None,
            }
            print(f"    {code} {name}: {len(df)} 行 {hist[code]['first']}~{hist[code]['last']} "
                  f"PE={'✓' if has_pe else '✗'} PB={'✓' if has_pb else '✗'} 最新PE={hist[code]['pe_last']}")
        else:
            hist[code] = {"name": name, "error": str(df)[:120]}
    RESULT["history"] = hist

    # ══════════════════════════════════════════════════
    #  5. 海外指数：index_global
    # ══════════════════════════════════════════════════
    print("\n═══ 5. 海外指数 index_global ═══")
    glob = {}
    for code in ["XIN9", "HSI", "SPX", "DJI", "IXIC", "N225", "KS11", "AS51", "SENSEX", "FTSE", "DAX", "CAC40"]:
        ok, df = call("index_global", pro.index_global, ts_code=code,
                      start_date="20250101", end_date=latest)
        if ok and df is not None and len(df):
            df = df.sort_values("trade_date")
            glob[code] = {"rows": len(df), "columns": list(df.columns),
                          "first": str(df["trade_date"].iloc[0]),
                          "last": str(df["trade_date"].iloc[-1])}
            print(f"    {code}: {len(df)} 行, 字段={list(df.columns)}")
        else:
            glob[code] = {"error": str(df)[:120]}
    RESULT["index_global"] = glob

    OUT.write_text(json.dumps(RESULT, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\n结果已写入 {OUT}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
