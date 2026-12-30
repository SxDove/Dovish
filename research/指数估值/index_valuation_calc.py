# -*- coding: utf-8 -*-
"""
指数估值计算（纯 Tushare）
========================================
背景（实测结论，2026-11-23）：

  1. Tushare 官方带 PE/PB 的指数只有 **15 个**（index_dailybasic），
     单次返回上限 3000 行，需按区间分片才能取全历史。
  2. 官方不给 PE/PB 的指数（中证100/全指/2000/红利等），可以自己算：
     index_weight（成分股+权重）× daily_basic（个股 PE/PB/总市值）。
  3. 自算 **PB 与官方完全一致**（偏差 0.0~0.3%），
     自算 **PE 会系统性低估**：daily_basic 的 pe 对亏损股返回 NaN
     （不在 1450 只），负净利润无法进分母 → 成分股越多、小票越多低估越重：
       上证50 -1.0% / 沪深300 -4.9% / 中证500 -19.0% / 中证1000 -26.8%
     → 需要精确 PE 的指数只能用官方 15 个；自算 PE 只能当「盈利股口径」参考。

用法：
  from index_valuation_calc import index_pe_pb
  index_pe_pb("000985.CSI", "20261123")
"""
import sys
import time
from pathlib import Path

import pandas as pd
import tushare as ts
from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
load_dotenv(BACKEND_ROOT / ".env")


def _pro():
    tok = [l.split("=", 1)[1].strip()
           for l in (BACKEND_ROOT / ".env").read_text(encoding="utf-8").splitlines()
           if l.startswith("TUSHARE_TOKEN=")][0]
    ts.set_token(tok)
    return ts.pro_api()


def latest_weight_date(pro, index_code: str, end_date: str) -> str | None:
    """index_weight 是月度快照，往前找最近一期"""
    wt = pro.index_weight(index_code=index_code,
                          start_date=str(int(end_date[:4]) - 1) + "0101",
                          end_date=end_date)
    if wt is None or not len(wt):
        return None
    return str(wt["trade_date"].max())


def index_pe_pb(index_code: str, trade_date: str, pro=None, with_pe=True) -> dict:
    """用成分股权重 × 个股 daily_basic 自算指数 PE/PB（市值加权整体法）。

    返回 {pe, pe_ttm, pb, weight_date, n_constituent, n_used, coverage}
    PB 可信；PE 为「盈利股口径」，会低于官方整体法口径。
    """
    pro = pro or _pro()
    wd = latest_weight_date(pro, index_code, trade_date)
    if wd is None:
        return {"error": f"{index_code} 无 index_weight 数据"}

    wt = pro.index_weight(index_code=index_code, start_date=wd, end_date=wd)
    wt = wt.rename(columns={"con_code": "ts_code"})
    db = pro.daily_basic(trade_date=trade_date, fields="ts_code,total_mv,pe,pe_ttm,pb")
    m = wt.merge(db, on="ts_code", how="inner")
    m = m[m["total_mv"] > 0]
    if not len(m):
        return {"error": "成分股与 daily_basic 无交集（非交易日？）"}

    def agg(col):
        s = m[m[col].notna() & (m[col] > 0)]
        if not len(s):
            return None
        return round(float(s["total_mv"].sum() / (s["total_mv"] / s[col]).sum()), 4)

    return {
        "index_code": index_code,
        "trade_date": trade_date,
        "weight_date": wd,
        "n_constituent": len(wt),
        "n_used": int(m["total_mv"].gt(0).sum()),
        "coverage": round(len(m) / len(wt), 4),
        "pe": agg("pe") if with_pe else None,
        "pe_ttm": agg("pe_ttm") if with_pe else None,
        "pb": agg("pb"),
        "note": "PE 为盈利股口径（亏损股 pe=NaN 未计入分母），低于官方整体法",
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pro = _pro()
    for code in ["000985.CSI", "932000.CSI", "000903.SH", "000922.CSI", "000010.SH"]:
        print(index_pe_pb(code, "20261123", pro=pro))
        time.sleep(1.3)
