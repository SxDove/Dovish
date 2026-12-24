# -*- coding: utf-8 -*-
"""v14 交易记录导出: 每日a80最强前10池 + 小乖离15° + 止损3%"""
import sys, csv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
DATA_DIR = Path(r"C:\Users\86134\Desktop\Dovish\research\斜率研究\大池子\30分钟")
FEE = 0.0002

def load(code):
    rows = []
    with open(DATA_DIR / f"{code}_30分斜率.csv", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append({"date": r["date"], "close": float(r["close"]),
                    "a5": float(r["a5"]) if r["a5"] else None,
                    "a20": float(r["a20"]) if r["a20"] else None,
                    "a60": float(r["a60"]) if r["a60"] else None,
                    "a80": float(r["a80"]) if r["a80"] else None})
            except (ValueError, KeyError): pass
    return rows

def bt_log(rows_all, pool_size, th, stop_pt, batch=0.25, max_pos=0.8):
    codes = list(rows_all)
    n = min(len(rows_all[c]) for c in codes)
    pos = {c: 0.0 for c in codes}; entry = {c: None for c in codes}; entry_amt = {c: 0.0 for c in codes}
    cash = 1.0; trades = wins = 0
    prev_s = {c: None for c in codes}
    cur_pool = None; cur_day = None
    log = []
    for i in range(n):
        day = rows_all[codes[0]][i]["date"][:8]
        if day != cur_day:
            qual = [(rows_all[c][i]["a80"], c) for c in codes
                    if rows_all[c][i]["a80"] is not None and rows_all[c][i]["a80"] > 0]
            qual.sort(reverse=True)
            cur_pool = set(c for _, c in qual[:pool_size])
            cur_day = day
        pool = cur_pool
        for c in codes:
            r = rows_all[c][i]
            a5, a20, a60, a80 = r["a5"], r["a20"], r["a60"], r["a80"]
            if None in (a5, a20, a60, a80):
                prev_s[c] = None; continue
            small = a5 - a60
            ps = prev_s[c]
            bottom = (ps is not None) and (small >= ps)
            top = (ps is not None) and (small <= ps)
            # 趋势止损
            if pos[c] > 0 and a20 < -1.0:
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                pnl = (r["close"]/entry[c]-1)*100 if entry[c] else 0
                if r["close"] > entry[c]: wins += 1
                log.append(["趋势止损", c, r["date"], r["close"], round(pos[c],3), round(pnl,2)])
                pos[c] = 0.0; entry[c] = None; entry_amt[c] = 0.0
            # 单笔止损
            if pos[c] > 0 and entry[c] is not None and r["close"] < entry[c]*(1-stop_pt):
                v = pos[c]*r["close"]; cash += v*(1-FEE); trades += 1
                pnl = (r["close"]/entry[c]-1)*100
                log.append(["单笔止损", c, r["date"], r["close"], round(pos[c],3), round(pnl,2)])
                pos[c] = 0.0; entry[c] = None; entry_amt[c] = 0.0
            if c not in pool:
                prev_s[c] = small; continue
            if small <= -th and bottom and pos[c] < max_pos:
                amt = min(batch, max_pos - pos[c]); v = amt*r["close"]
                if cash >= v:
                    cash -= v*(1+FEE)
                    if pos[c] == 0:
                        entry[c] = r["close"]; entry_amt[c] = amt
                    else:
                        # 摊薄成本
                        entry[c] = (entry[c]*pos[c] + r["close"]*amt) / (pos[c]+amt)
                    pos[c] += amt
                    log.append(["买入", c, r["date"], r["close"], round(pos[c],3), round(small,1)])
            elif small >= th and top and pos[c] > 0:
                amt = pos[c]*batch; v = amt*r["close"]
                cash += v*(1-FEE); trades += 1
                pnl = (r["close"]/entry[c]-1)*100 if entry[c] else 0
                if r["close"] > entry[c]: wins += 1
                pos[c] -= amt
                log.append(["卖出", c, r["date"], r["close"], round(pos[c],3), round(pnl,2)])
                if pos[c] < 1e-9: pos[c] = 0.0; entry[c] = None; entry_amt[c] = 0.0
            prev_s[c] = small
    for c in codes:
        if pos[c] > 0:
            v = pos[c]*rows_all[c][n-1]["close"]; cash += v*(1-FEE); trades += 1
            pnl = (rows_all[c][n-1]["close"]/entry[c]-1)*100 if entry[c] else 0
            if rows_all[c][n-1]["close"] > entry[c]: wins += 1
            log.append(["期末平仓", c, rows_all[c][n-1]["date"], rows_all[c][n-1]["close"], round(pos[c],3), round(pnl,2)])
            pos[c] = 0.0
    return cash-1, trades, wins/trades if trades else 0, log

def main():
    codes = [f.name.split("_")[0] for f in sorted(DATA_DIR.glob("*.csv"))]
    data = {c: load(c) for c in codes}
    ret, trades, wr, log = bt_log(data, 10, 15.0, 0.03)
    print(f"全段: 收益 {ret*100:.2f}%  交易 {trades} 笔  胜率 {wr*100:.1f}%")
    print(f"\n=== 交易记录共 {len(log)} 条 ===")
    for row in log:
        print(f"  {row[0]:<4} {row[1]} {row[2]} 价{row[3]:<10} 仓{row[4]:<6} {'盈亏'+str(row[5])+'%' if row[0]!='买入' else '乖离'+str(row[5])+'°'}")
    # 存 CSV
    with open(DATA_DIR.parent / "交易记录.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["动作","代码","时间","价格","仓位","盈亏%"])
        for row in log:
            w.writerow(row)
    print(f"\n已存: {DATA_DIR.parent / '交易记录.csv'}")

if __name__ == "__main__":
    main()
