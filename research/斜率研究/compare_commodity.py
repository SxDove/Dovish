# -*- coding: utf-8 -*-
"""
商品/黄金对标研究（2026-08）：
  159980 有色期货ETF vs 512400 有色股票ETF —— 真商品 vs 国内股票
  黄金股（159562 黄金股ETF / 600547 山东黄金）vs 黄金ETF 518880 —— 股票贝塔 vs 金价
用法：unset http_proxy https_proxy all_proxy && cd 斜率研究 && PYTHONIOENCODING=utf-8 ../../backend/.venv/Scripts/python compare_commodity.py
"""

from pathlib import Path
import sys

import pandas as pd
import numpy as np

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.data_sources.tushare.client import get_client  # noqa: E402

ts_client = get_client()

HERE = Path(__file__).resolve().parent
START, END = "20230821", "20260819"

TARGETS = {
    "159980.SZ": "有色期货ETF(上期所铜铝锌铅镍锡)",
    "512400.SH": "有色股票ETF(中证申万有色)",
    "518880.SH": "黄金ETF(金价)",
    "159562.SZ": "黄金股ETF(沪深港黄金产业)",
    "600547.SH": "山东黄金(黄金股龙头)",
    "510300.SH": "沪深300(大盘对照)",
}


def load_ts(code, start=START, end=END):
    df = ts_client.daily(ts_code=code, start_date=start, end_date=end)
    if df is None or df.empty:
        return None
    df = df[::-1].reset_index(drop=True)  # tushare 降序 → 升序
    df["date"] = pd.to_datetime(df["trade_date"], format="%Y%m%d")
    df["ret"] = df["close"].pct_change()
    return df.set_index("date")


def stats(d, label):
    n = len(d)
    cum = float((1 + d["ret"].fillna(0)).prod())
    ann = cum ** (252 / n) - 1
    nav = (1 + d["ret"].fillna(0)).cumprod()
    mdd = float((nav / nav.cummax() - 1).min())
    print(f"  {label:<28} {d.index[0].date()}~{d.index[-1].date()} {n:>4}条  累计{cum:+8.1%}  年化{ann:+7.1%}  回撤{mdd:7.1%}")


dfs = {}
for code, name in TARGETS.items():
    d = load_ts(code)
    if d is None or len(d) < 50:
        print(f"✗ {code} {name}: 无数据（试 fund_daily 兜底）")
        d2 = ts_client.fund_daily(ts_code=code, start_date=START, end_date=END)
        if d2 is not None and not d2.empty:
            d2 = d2[::-1].reset_index(drop=True)
            d2["date"] = pd.to_datetime(d2["trade_date"], format="%Y%m%d")
            d2["ret"] = d2["close"].pct_change()
            d = d2.set_index("date")
    if d is None or len(d) < 50:
        print(f"✗✗ {code} {name}: 仍无数据")
        continue
    dfs[code] = d
    stats(d, f"✓ {code} {name}")

if not dfs:
    raise SystemExit("全部无数据")

# 相关系数矩阵（共同窗口）
rets = pd.DataFrame({code: d["ret"] for code, d in dfs.items()}).dropna()
print(f"\n相关系数矩阵（共同窗口 {rets.index[0].date()} ~ {rets.index[-1].date()}，{len(rets)}天）")
print(rets.corr().round(3).to_string())

def align_pair(a, b):
    return pd.concat([a.rename("x"), b.rename("y")], axis=1, join="inner").dropna()

print("\n—— 关键问题 1：159980 有色期货 vs 512400 有色股票 差别大吗 ——")
if "159980.SZ" in dfs and "512400.SH" in dfs:
    c = dfs["159980.SZ"]["ret"].corr(dfs["512400.SH"]["ret"])
    print(f"  日收益相关系数 = {c:.3f}")
    pr = align_pair(dfs["512400.SH"]["ret"], dfs["159980.SZ"]["ret"])
    beta, alpha = np.polyfit(pr["x"], pr["y"], 1)
    print(f"  159980 = {beta:.2f} × 512400 + {alpha*100:+.2f}%/日（beta<1=期货波动更小）")

print("\n—— 关键问题 2：黄金股 vs 黄金 差别大吗 ——")
if "159562.SZ" in dfs and "518880.SH" in dfs:
    c = dfs["159562.SZ"]["ret"].corr(dfs["518880.SH"]["ret"])
    print(f"  159562黄金股 vs 518880黄金  日收益相关系数 = {c:.3f}")
    pr = align_pair(dfs["518880.SH"]["ret"], dfs["159562.SZ"]["ret"])
    beta, alpha = np.polyfit(pr["x"], pr["y"], 1)
    print(f"  黄金股 = {beta:.2f} × 金价 + {alpha*100:+.2f}%/日（beta=对金价弹性）")
    # 黄金股对大盘的暴露（黄金股跑不跑得过 510300？）
    c2 = dfs["159562.SZ"]["ret"].corr(dfs["510300.SH"]["ret"]) if "510300.SH" in dfs else float("nan")
    c3 = dfs["518880.SH"]["ret"].corr(dfs["510300.SH"]["ret"]) if "510300.SH" in dfs else float("nan")
    print(f"  与沪深300相关性：黄金股 {c2:.3f} vs 黄金 {c3:.3f}（越接近0越避险）")
    # 对齐窗口（159562 成立 2024-01 起）收益对比
    pr = align_pair(dfs["159562.SZ"]["ret"], dfs["518880.SH"]["ret"])
    for col, label in (("x", "159562黄金股"), ("y", "518880黄金")):
        cum = float((1 + pr[col]).prod())
        n = len(pr)
        ann = cum ** (252 / n) - 1
        nav = (1 + pr[col]).cumprod()
        mdd = float((nav / nav.cummax() - 1).min())
        print(f"  对齐窗口 {pr.index[0].date()}~{pr.index[-1].date()} {n}天：{label:<10} 累计{cum:+8.1%} 年化{ann:+7.1%} 回撤{mdd:7.1%}")

print("\n—— 与沪深300 相关性（避险属性总览） ——")
if "510300.SH" in dfs:
    for code, name in TARGETS.items():
        if code in dfs and code != "510300.SH":
            c = dfs[code]["ret"].corr(dfs["510300.SH"]["ret"])
            print(f"  {name:<28} 与沪深300 相关系数 = {c:+.3f}")

# 黄金股指数（159562 跟踪中证沪深港黄金产业股票指数 931238.CSI）拉指数对比可选
print("\n—— 窗口对齐收益对比（截至 2026-08-19） ——")
for code, name in TARGETS.items():
    if code in dfs:
        d = dfs[code]
        cum = float((1 + d["ret"].fillna(0)).prod())
        print(f"  {name:<28} 成立以来累计 {cum:+.1%}")
