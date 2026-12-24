# -*- coding: utf-8 -*-
import socket, time
from mootdx.quotes import Quotes

def _probe(ip, port, timeout=2.0):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except Exception:
        return False

srv=[('119.97.185.59',7709),('124.70.133.119',7709)]
def tdx_client():
    for ip,p in srv:
        if not _probe(ip,p): continue
        t=time.time()
        try:
            c=Quotes.factory(market='std',server=(ip,p))
            print(f"factory {ip} ok {time.time()-t:.2f}s",flush=True)
            df=c.bars(symbol='000001',frequency=9,offset=1)
            print(f"validate bars daily ok empty={df is None or df.empty} {time.time()-t:.2f}s",flush=True)
            if df is not None and not df.empty:
                return c,ip
        except Exception as e:
            print(f"factory {ip} err {type(e).__name__} {str(e)[:80]}",flush=True)
    return None,None

c,used=tdx_client()
print("client:",used or "NONE",flush=True)
if c is None: raise SystemExit(0)

def tryk(desc, fn):
    t=time.time()
    try:
        df=fn()
        dt=time.time()-t
        if df is not None and not df.empty:
            print(f"[{dt:.1f}s] {desc} rows={len(df)} cols={list(df.columns)[:6]}",flush=True)
            print("   first:",df.iloc[0].to_dict(),flush=True)
            print("   last :",df.iloc[-1].to_dict(),flush=True)
        else:
            print(f"[{dt:.1f}s] {desc} EMPTY",flush=True)
    except Exception as e:
        dt=time.time()-t
        print(f"[{dt:.1f}s] {desc} ERR {type(e).__name__} {str(e)[:100]}",flush=True)

# 指数：mootdx 习惯用 index_bars(category, market, symbol, frequency, offset)
tryk("idx_m5_off1000", lambda: c.index_bars(frequency=0, market=1, symbol='000001', offset=1000))
tryk("idx_m5_off600",  lambda: c.index_bars(frequency=0, market=1, symbol='000001', offset=600))
tryk("idx_m1_off300",  lambda: c.index_bars(frequency=8, market=1, symbol='000001', offset=300))
tryk("idx_daily_off500", lambda: c.index_bars(frequency=9, market=1, symbol='000001', offset=500))
