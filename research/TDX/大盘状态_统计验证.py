# -*- coding: utf-8 -*-
"""
验证: 缠论 JDBL 状态机在【上证指数】上的段内涨跌幅分布
用途: 确定"段内涨跌幅不足->横盘"的合理阈值
TDX 函数移植: REF/LLV/HHV/BACKSET/BARSLAST/LOWRANGE/TOPRANGE/IF
"""
import numpy as np
import pandas as pd
import socket
from mootdx.quotes import Quotes

# ================= 1. 上证指数日线数据 =================
def tdx_client(market='std'):
    servers = [('119.97.185.59', 7709), ('124.70.133.119', 7709),
               ('116.205.183.150', 7709), ('123.60.73.44', 7709)]
    for ip, port in servers:
        try:
            with socket.create_connection((ip, port), timeout=2.0):
                return Quotes.factory(market=market, server=(ip, port))
        except Exception:
            continue
    return Quotes.factory(market=market)

client = tdx_client()
frames = []
for off in (0, 800, 1600, 2400):
    try:
        df = client.bars(symbol='999999', category=4, offset=off)
        if df is None or len(df) == 0:
            break
        frames.append(df)
    except Exception as e:
        print('[fetch err]', e)
        break
k = pd.concat(frames).drop_duplicates(subset=['datetime']).sort_values('datetime').reset_index(drop=True)
print(f"bars: {len(k)}   {k['datetime'].iloc[0]} -> {k['datetime'].iloc[-1]}")
H = k['high'].to_numpy(dtype=float)
L = k['low'].to_numpy(dtype=float)
C = k['close'].to_numpy(dtype=float)
n = len(k)

# ================= 2. TDX 函数移植 =================
def sh(x, n_):
    """REF(X,N): N>=0 时取前移; 越界/负偏移 -> nan"""
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    if n_ >= 0 and n_ < len(x):
        out[n_:] = x[:-n_]
    return out

def backset(x, n_):
    """BACKSET(X,N): X为真时, 当前及之后N-1根都置1 -> 等效 向后N根窗口出现过真"""
    s = pd.Series(x.astype(float)).rolling(n_, min_periods=1).max().fillna(0)
    return s.to_numpy()

def barslast(cond):
    out = np.full(len(cond), -1, dtype=int)
    last = -1
    for i, c in enumerate(cond):
        if c:
            last = i
        out[i] = i - last if last >= 0 else -1
    return out

def lowrange(x):
    out = np.zeros(len(x), dtype=int)
    for i in range(len(x)):
        j = i - 1
        while j >= 0 and x[j] >= x[i]:
            j -= 1
        out[i] = i - j
    return out

def toprange(x):
    out = np.zeros(len(x), dtype=int)
    for i in range(len(x)):
        j = i - 1
        while j >= 0 and x[j] <= x[i]:
            j -= 1
        out[i] = i - j
    return out

def ref_var(x, n_series):
    """REF(X, N[i]) 逐bar可变偏移"""
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    for i in range(len(x)):
        ni = n_series[i]
        if not np.isnan(ni) and ni >= 0 and i - ni >= 0:
            out[i] = x[i - int(ni)]
    return out

def llv_var(x, w_series):
    """LLV(X, W[i]) 逐bar可变窗口"""
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    for i in range(len(x)):
        wi = w_series[i]
        if not np.isnan(wi) and wi >= 1:
            out[i] = np.nanmin(x[max(0, i - int(wi) + 1): i + 1])
    return out

def hhv_var(x, w_series):
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    for i in range(len(x)):
        wi = w_series[i]
        if not np.isnan(wi) and wi >= 1:
            out[i] = np.nanmax(x[max(0, i - int(wi) + 1): i + 1])
    return out

def IF(cond, a, b):
    return np.where(cond, a, b)

# ================= 3. JDBL 状态机（逐行移植） =================
Ls, Hs, Cs = pd.Series(L), pd.Series(H), pd.Series(C)

JBDDYXA = backset((Ls.rolling(5).min() < Ls.rolling(4).min().shift(1)).to_numpy(), 4)
JBDDYXB = backset(((JBDDYXA == 0) & (sh(JBDDYXA, 1) == 1)), 2)
JBDDYXC = IF((JBDDYXB == 1) & (sh(JBDDYXB, 1) == 0), -1, 0)
JBGDYXA = backset((Hs.rolling(5).max() > Hs.rolling(4).max().shift(1)).to_numpy(), 4)
JBGDYXB = backset(((JBGDYXA == 0) & (sh(JBGDYXA, 1) == 1)), 2)
JBGDYXC = IF((JBGDYXB == 1) & (sh(JBGDYXB, 1) == 0), 1, 0)

QKPD = IF(L > sh(H, 1), 1, IF(H < sh(L, 1), -1, 0))
JQTG = barslast(JBGDYXC == 1)
JQDD = barslast(JBDDYXC == -1)
XZZQ = np.asarray(lowrange(L), dtype=float)
DZZQ = np.asarray(toprange(H), dtype=float)

DBLAA = IF((JBDDYXC == -1) & (sh(JQTG, 1) > sh(JQDD, 1)) &
           (llv_var(L, JQTG + 1) < sh(llv_var(L, JQTG + 1), 1)), -1, 0)
DBLAB = IF((JBDDYXC == -1) & (sh(JQTG, 1) <= sh(JQDD, 1)) &
           ((JQTG >= 4) | (llv_var(QKPD, JQTG) == -1) |
            (llv_var(L, JQDD + 2) < sh(llv_var(L, JQDD + 1), 1))), -1, 0)
DBLS = IF((DBLAA == -1) | (DBLAB == -1) & (L < ref_var(H, JQTG + 1)), -1, 0)

YP = IF(((JQDD < 4) & (hhv_var(QKPD, JQDD) == 1)) | (ref_var(DBLS, JQDD) == 0), 1, 0)
PD = IF((JBGDYXC == 1) & (sh(JQDD, 1) <= sh(JQTG, 1)) & (YP == 1) &
        (DZZQ > ref_var(XZZQ, JQDD + 1)) & (DZZQ > ref_var(XZZQ, JQDD)) &
        (DZZQ > ref_var(DZZQ, JQTG)), 1, 0)
GBLA = IF((JBGDYXC == 1) & (sh(JQDD, 1) > sh(JQTG, 1)) &
          (hhv_var(H, JQDD + 1) > sh(hhv_var(H, JQDD + 1), 1)), 1, 0)
GBLB = IF((JBGDYXC == 1) & (sh(JQDD, 1) <= sh(JQTG, 1)) & (ref_var(DBLS, JQDD) == -1) &
          ((JQDD >= 4) | (hhv_var(QKPD, JQDD) == 1)), 1, 0)
GBL = IF((GBLA == 1) | (GBLB == 1) | (PD == 1) & (H > ref_var(L, JQDD + 1)), 1, 0)

YPA = IF(((JQTG < 4) & (hhv_var(QKPD, JQTG) != 1)) | (ref_var(GBL, JQTG) == 0), 1, 0)
PDA = IF((JBDDYXC == -1) & (sh(JQTG, 1) <= sh(JQDD, 1)) & (YPA == 1) &
         (XZZQ > ref_var(DZZQ, JQTG + 1)) & (XZZQ > ref_var(DZZQ, JQTG)) &
         (XZZQ > ref_var(XZZQ, JQDD)), -1, 0)
DBLA = IF((JBDDYXC == -1) & (sh(JQTG, 1) > sh(JQDD, 1)) &
          (llv_var(L, JQTG + 1) < sh(llv_var(L, JQTG + 1), 1)), -1, 0)
DBLB = IF((JBDDYXC == -1) & (sh(JQTG, 1) <= sh(JQDD, 1)) &
          ((JQTG >= 4) | (llv_var(QKPD, JQTG) == -1) | (PDA == -1)), -1, 0)
DBL = IF((DBLA == -1) | (DBLB == -1) & (L < ref_var(H, JQTG + 1)), -1, 0)

JQTGA = barslast(GBL == 1)
JQDDA = barslast(DBL == -1)
YPX = IF(((JQDDA < 4) & (hhv_var(QKPD, JQDDA) == 1)) | (ref_var(DBL, JQDDA) == 0), 1, 0)
PDX = IF((JBGDYXC == 1) & (sh(JQDDA, 1) <= sh(JQTGA, 1)) & (YPX == 1) &
         (DZZQ > ref_var(XZZQ, JQDDA + 1)) & (DZZQ > ref_var(XZZQ, JQDDA)) &
         (DZZQ > ref_var(DZZQ, JQTGA)), 1, 0)
GBLXA = IF((JBGDYXC == 1) & (sh(JQDDA, 1) > sh(JQTGA, 1)) &
           (hhv_var(H, JQDDA + 1) > sh(hhv_var(H, JQDDA + 1), 1)), 1, 0)
GBLXB = IF((JBGDYXC == 1) & (sh(JQDDA, 1) <= sh(JQTGA, 1)) & (ref_var(DBL, JQDDA) == -1) &
           ((JQDDA >= 4) | (hhv_var(QKPD, JQDDA) == 1)), 1, 0)
GBLX = IF((GBLXA == 1) | (GBLXB == 1) | (PDX == 1) & (H > ref_var(L, JQDDA + 1)), 1, 0)

YPXA = IF(((JQTGA < 4) & (hhv_var(QKPD, JQTGA) != 1)) | (ref_var(GBLXA, JQTGA) == 0), 1, 0)
PDXA = IF((JBDDYXC == -1) & (sh(JQTGA, 1) <= sh(JQDDA, 1)) & (YPXA == 1) &
          (XZZQ > ref_var(DZZQ, JQTGA + 1)) & (XZZQ > ref_var(DZZQ, JQTGA)) &
          (XZZQ > ref_var(XZZQ, JQDDA)), -1, 0)
DBLXA = IF((JBDDYXC == -1) & (sh(JQTGA, 1) > sh(JQDDA, 1)) &
           (llv_var(L, JQTGA + 1) < sh(llv_var(L, JQTGA + 1), 1)), -1, 0)
DBLXB = IF((JBDDYXC == -1) & (sh(JQTGA, 1) <= sh(JQDDA, 1)) &
           ((JQTGA >= 4) | (llv_var(QKPD, JQTGA) == -1) | (PDXA == -1)), -1, 0)
DBLX = IF((DBLXA == -1) | (DBLXB == -1) & (L < ref_var(H, JQTGA + 1)), -1, 0)

JQTGYA = barslast(GBLX == 1)
JQDDYA = barslast(DBLX == -1)
YPYX = IF(((JQDDYA < 4) & (hhv_var(QKPD, JQDDYA) == 1)) | (ref_var(DBLX, JQDDYA) == 0), 1, 0)
PDYX = IF((JBGDYXC == 1) & (sh(JQDDYA, 1) <= sh(JQTGYA, 1)) & (YPYX == 1) &
          (DZZQ > ref_var(XZZQ, JQDDYA + 1)) & (DZZQ > ref_var(XZZQ, JQDDYA)) &
          (DZZQ > ref_var(DZZQ, JQTGYA)), 1, 0)
GBLYXA = IF((JBGDYXC == 1) & (sh(JQDDYA, 1) > sh(JQTGYA, 1)) &
            (hhv_var(H, JQDDYA + 1) > sh(hhv_var(H, JQDDYA + 1), 1)), 1, 0)
GBLYXB = IF((JBGDYXC == 1) & (sh(JQDDYA, 1) <= sh(JQTGYA, 1)) & (ref_var(DBLX, JQDDYA) == -1) &
            ((JQDDYA >= 4) | (hhv_var(QKPD, JQDDYA) == 1)), 1, 0)
GBLYX = IF((GBLYXA == 1) | (GBLYXB == 1) | (PDYX == 1) & (H > ref_var(L, JQDDYA + 1)), 1, 0)

YPYXA = IF(((JQTGYA < 4) & (hhv_var(QKPD, JQTGYA) == 1)) | (ref_var(GBLYXA, JQTGYA) == 0), 1, 0)
PDYXA = IF((JBDDYXC == -1) & (sh(JQTGYA, 1) <= sh(JQDDYA, 1)) & (YPYXA == 1) &
           (XZZQ > ref_var(DZZQ, JQTGYA + 1)) & (XZZQ > ref_var(DZZQ, JQTGYA)) &
           (XZZQ > ref_var(XZZQ, JQDDYA)), -1, 0)
DBLYXA = IF((JBDDYXC == -1) & (sh(JQTGYA, 1) > sh(JQDDYA, 1)) &
            (llv_var(L, JQTGYA + 1) < sh(llv_var(L, JQTGYA + 1), 1)), -1, 0)
DBLYXB = IF((JBDDYXC == -1) & (sh(JQTGYA, 1) <= sh(JQDDYA, 1)) &
            ((JQTGYA >= 4) | (llv_var(QKPD, JQTGYA) == -1) | (PDYXA == -1)), -1, 0)
DBLYX = IF((DBLYXA == -1) | (DBLYXB == -1) & (L < ref_var(H, JQTGYA + 1)), -1, 0)

AAAD = IF((GBLYX == 1) & (DBLYX == -1) & (H > ref_var(H, ref_var(JQTGYA, 1) + 2)), 1,
      IF((GBLYX == 1) & (DBLYX == -1) & (L < ref_var(L, ref_var(JQDDYA, 1) + 2)), -1, 0))
JDBL = IF(AAAD == 0, GBLYX + DBLYX, AAAD)

# ================= 4. 段状态与统计 =================
买点 = JDBL == -1
卖点 = JDBL == 1
N买 = barslast(买点)
N卖 = barslast(卖点)
段 = IF((N买 == -1) & (N卖 == -1), 1, IF(N买 == -1, 0, IF(N卖 == -1, 1, IF(N买 < N卖, 1, 0))))
涨跌率 = IF(段 == 1, (C - ref_var(L, N买)) / ref_var(L, N买),
        IF(段 == 0, (C - ref_var(H, N卖)) / ref_var(H, N卖), 0))

warm = slice(120, n)   # 跳过前120根K线(早期无效区)
W = 涨跌率[warm]
W_valid = W[~np.isnan(W)]

print(f"\n买点数: {(买点[warm]).sum()}, 卖点数: {(卖点[warm]).sum()}")
print(f"买点平均间隔: {W_valid.size / max((买点[warm]).sum(),1):.0f} 根K线")

print("\n===== 段内涨跌幅分布 (上证指数, 近%.0f年) =====" % (n / 250))
pcts = np.percentile(W_valid, [5, 10, 25, 50, 75, 90, 95])
for p, v in zip([5, 10, 25, 50, 75, 90, 95], pcts):
    print(f"  P{p:>2}: {v*100:+.2f}%")
A = np.abs(W_valid)
print("\n===== |段内涨跌幅| 分位数 =====")
for p, v in zip([10, 25, 50, 75, 90], np.percentile(A, [10, 25, 50, 75, 90])):
    print(f"  P{p:>2}: {v*100:.2f}%")

print("\n===== 不同阈值下三态占比 (统计窗口内) =====")
print(f"{'阈值':>6} {'上涨%':>8} {'下跌%':>8} {'横盘%':>8}")
for t in [0.005, 0.01, 0.015, 0.02, 0.03, 0.05]:
    st = IF((段 == 1) & (涨跌率 >= t), 1, IF((段 == 0) & (涨跌率 <= -t), -1, 0))[warm]
    up = (st == 1).sum() / st.size * 100
    dn = (st == -1).sum() / st.size * 100
    sd = (st == 0).sum() / st.size * 100
    print(f"{t*100:>5.1f}% {up:>7.1f}% {dn:>7.1f}% {sd:>7.1f}%")

print("\n===== 最近10个买/卖点 (用于人工核对) =====")
dt = k['datetime'].astype(str)
for lbl, mask in [('买点', 买点), ('卖点', 卖点)]:
    idx = np.where(mask)[0]
    print(f"\n[{lbl}] 共 {len(idx)} 个")
    for i in idx[-10:]:
        print(f"  {dt.iloc[i]}  收盘 {C[i]:.0f}")
