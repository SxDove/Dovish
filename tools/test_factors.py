# -*- coding: utf-8 -*-
"""验证双因子：五福动量(20日) + A20−A5 角度斜率差"""
import os, sys, math
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", ".env"))

import numpy as np
from app.db.session import SessionLocal
from app.services.analytics.indicators import calculate_wufu_momentum as wufu_momentum
from app.services.analytics.indicators import gugu_angle, percentile_rank_scores as _pct_rank_scores
from app.services.screening.smallcap import SmallcapScreeningService

RAD = 57.2958

def ref_gugu_angles(closes, n):
    """咕咕嘎嘎斜率公式.md 第五节的参考实现（逐行照抄）"""
    if len(closes) < n + 3:
        return None, None
    vals = []
    for end in (len(closes), len(closes) - 1):
        ma_now = float(np.mean(closes[end - n:end]))
        ma_prev = float(np.mean(closes[end - n - 1:end - 1]))
        k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        vals.append(math.atan(k * 100) * RAD)
    return (vals[0] + vals[1]) / 2.0, vals[0]

print("=== 1) 角度斜率：与项目参考实现逐值对比 ===")
# 用一条确定的上升序列
closes = [10 + i * 0.1 for i in range(30)]
for n in (5, 10, 20):
    ref = ref_gugu_angles(closes, n)[0]
    mine = gugu_angle(closes, n)
    ok = abs(ref - mine) < 1e-9
    print(f"  n={n:2d}  参考={ref:.6f}  本实现={mine:.6f}  {'✓' if ok else '✗'}")
    assert ok

print("\n=== 2) 刻度校验：45° ≈ 均线日涨 1% ===")
# 指数增长序列，日增 1% → 均线日涨 1% → 应接近 45°
c1 = [100 * (1.01 ** i) for i in range(30)]
a = gugu_angle(c1, 20)
print(f"  日涨 1% 的序列 → A20 = {a:.4f}°（预期接近 45）")
c2 = [100 * (0.99 ** i) for i in range(30)]
b = gugu_angle(c2, 20)
print(f"  日跌 1% 的序列 → A20 = {b:.4f}°（预期接近 -45）")
assert abs(a - 45) < 1.5, f"刻度不符: {a}"
assert abs(b + 45) < 1.5, f"刻度不符: {b}"
print("  ✓ 刻度正确（45° ≈ 1%/日）")

print("\n=== 3) 数据不足返回 None ===")
print("  n=20, 只给 22 根:", gugu_angle([1.0] * 22, 20), "(需 ≥23)")
print("  n=20, 给 23 根 :", "OK" if gugu_angle([1.0] * 23, 20) is not None else "None")

print("\n=== 4) 五福动量：pandas 版对照 ===")
rng = np.random.default_rng(42)
px = list(100 * np.cumprod(1 + rng.normal(0.002, 0.02, 30)))
w = wufu_momentum(px, 20)
# 手工复算
y = np.log(np.array(px[-21:], dtype=float)); x = np.arange(len(y), dtype=float)
weights = np.linspace(1, 2, len(y)); W = weights ** 2
xb = (W*x).sum()/W.sum(); yb = (W*y).sum()/W.sum()
dx = x-xb; dy = y-yb
slope = (W*dx*dy).sum()/(W*dx**2).sum()
ann = math.exp(slope*250)-1
yp = slope*x + (yb - slope*xb)
r2 = 1 - (weights*(y-yp)**2).sum()/(weights*(y-y.mean())**2).sum()
print(f"  本实现: 年化={w['annualized']*100:.4f}% R²={w['r2']:.6f} 动量={w['momentum']:.6f}")
print(f"  手工算: 年化={ann*100:.4f}% R²={r2:.6f} 动量={ann*r2:.6f}")
assert abs(w["annualized"]-ann) < 1e-9 and abs(w["r2"]-r2) < 1e-9
print("  ✓ 与手工加权最小二乘一致")

print("\n=== 5) 百分位评分 ===")
print("  _pct_rank_scores([1,2,3,4,5]) =", _pct_rank_scores([1,2,3,4,5]))
print("  _pct_rank_scores([5,4,3,2,1]) =", _pct_rank_scores([5,4,3,2,1]))
print("  _pct_rank_scores([1,None,3])  =", _pct_rank_scores([1,None,3]))
print("  _pct_rank_scores([2,2,3])     =", _pct_rank_scores([2,2,3]), "(并列取平均名次)")

print("\n=== 6) 端到端 ===")
with SessionLocal() as session:
    res = SmallcapScreeningService(session).screen(max_fetch=200)
m, rows = res["meta"], res["stocks"]
print(f"命中 {m['matched']} | 算出评分 {m.get('score_calc')} | 因K线不足留空 {m.get('gain_dropped')}")

scored = [r for r in rows if r.get("score") is not None]
print(f"\n综合评分 TOP 10（按 score 降序）：")
print(f"  {'代码':7s} {'名称':10s} {'评分':>6s} {'因子1':>6s} {'因子2':>6s} "
      f"{'年化%':>9s} {'R²':>7s} {'A5':>7s} {'A20':>7s} {'A20-A5':>7s}")
for r in sorted(scored, key=lambda x: -x["score"])[:10]:
    print(f"  {r['code']:7s} {r['name'][:8]:10s} {r['score']:6.1f} {r['score1']:6.1f} {r['score2']:6.1f} "
          f"{r['f1_annualized']:9.2f} {r['f1_r2']:7.4f} {r['a5']:7.2f} {r['a20']:7.2f} {r['f2_slope_diff']:7.2f}")

print(f"\n校验：")
print(f"  评分 = 因子1×0.5 + 因子2×0.5 :", end=" ")
bad = [r["code"] for r in scored if abs(r["score"] - (r["score1"]*0.5 + r["score2"]*0.5)) > 0.15]
print("全部一致 ✓" if not bad else f"✗ {bad[:3]}")
print(f"  score1/score2 均在 0~100 :", end=" ")
rng_ok = all(0 <= r["score1"] <= 100 and 0 <= r["score2"] <= 100 for r in scored)
print("✓" if rng_ok else "✗")
print(f"  停牌股 score 为 None :", end=" ")
susp = [r for r in rows if r.get("bars", 0) < 23]
print("✓" if all(r.get("score") is None for r in susp) else "✗", f"(共 {len(susp)} 只)")
