"""Pure chart indicators, shakeout detection and six-pattern trend analysis. No I/O."""
from __future__ import annotations

import numpy as np
from app.services.analytics.indicators import gugu_angle_series as _gugu_angles
from app.services.analytics.technical import atr as _atr, ema as _ema, rsi_series as _rsi_series


def chart_analysis(dates, op, hi, lo, cl, vo):
    n = len(cl)

    # MA
    def _ma(data, p):
        if n < p:
            return [None] * n
        result = np.convolve(data, np.ones(p) / p, mode="valid")
        pad = [None] * (n - len(result))
        return pad + [round(float(v), 2) for v in result]

    ma5 = _ma(cl, 5)
    ma10 = _ma(cl, 10)
    ma20 = _ma(cl, 20)
    ma1 = _ma(cl, 1)  # 1日线 = 当日收盘价
    ma60 = _ma(cl, 60)

    # 均量线
    vol_ma5 = _ma(vo, 5)
    vol_ma20 = _ma(vo, 20)

    # RSI
    rsi_raw = _rsi_series(cl)
    rsi = [None if np.isnan(v) else round(float(v), 2) for v in rsi_raw]

    # MACD
    macd_line = _ema(cl, 12) - _ema(cl, 26)
    signal = _ema(macd_line, 9)
    histogram = macd_line - signal

    # KDJ(9,3,3)
    def _rolling_max(data, window):
        m = np.full_like(data, np.nan)
        for i in range(window, len(data)):
            m[i] = np.max(data[i - window:i])
        return m

    def _sma(data, period):
        """平滑移动平均（KDJ用）"""
        result = np.full_like(data, np.nan)
        for i in range(len(data)):
            if i == 0:
                result[i] = data[i]
            elif np.isnan(result[i - 1]):
                result[i] = data[i]
            else:
                result[i] = (result[i - 1] * (period - 1) + data[i]) / period
        return result

    lowest_low = _rolling_min(lo, 9)
    highest_high = _rolling_max(hi, 9)
    rsv = (cl - lowest_low) / (highest_high - lowest_low + 1e-8) * 100
    kdj_k = _sma(rsv, 3)
    kdj_d = _sma(kdj_k, 3)
    kdj_j = 3 * kdj_k - 2 * kdj_d

    # 咕咕嘎嘎斜率角度 A5/A10/A20/A30 (度°, 两日平滑)
    slope = {f"a{p}": _gugu_angles(cl, p) for p in (5, 10, 20, 30)}

    return {
        "dates": dates,
        "open": [round(float(v), 2) for v in op],
        "high": [round(float(v), 2) for v in hi],
        "low": [round(float(v), 2) for v in lo],
        "close": [round(float(v), 2) for v in cl],
        "volume": [int(v) for v in vo],
        "ma5": ma5,
        "ma10": ma10,
        "ma20": ma20,
        "ma1": ma1,
        "ma60": ma60,
        "vol_ma5": vol_ma5,
        "vol_ma20": vol_ma20,
        "rsi": rsi,
        "macd": {
            "line": [round(float(v), 4) for v in macd_line.tolist()],
            "signal": [round(float(v), 4) for v in signal.tolist()],
            "histogram": [round(float(v), 4) for v in histogram.tolist()],
        },
        "kdj": {
            "k": [round(float(v), 2) if not np.isnan(v) else None for v in kdj_k.tolist()],
            "d": [round(float(v), 2) if not np.isnan(v) else None for v in kdj_d.tolist()],
            "j": [round(float(v), 2) if not np.isnan(v) else None for v in kdj_j.tolist()],
        },
        "slope": slope,
        "atr14": round(_atr(hi, lo, cl, 14), 4) if len(cl) > 14 else None,
    }


def micro_analysis(op, hi, lo, cl, vo):
    n = len(cl)
    if n < 20:
        return None

    # ── 计算全部微观指标 ──────────────────────
    returns_1d = np.full(n, 0.0)
    returns_1d[1:] = (cl[1:] - cl[:-1]) / (cl[:-1] + 1e-8)
    returns_5d = np.full(n, 0.0)
    if n > 5:
        returns_5d[5:] = (cl[5:] - cl[:-5]) / (cl[:-5] + 1e-8)

    # MA + 斜率
    ma5 = _ma_arr(cl, 5); ma10 = _ma_arr(cl, 10)
    ma20 = _ma_arr(cl, 20); ma60 = _ma_arr(cl, 60)
    ma5_slope = _slope_arr(ma5); ma10_slope = _slope_arr(ma10)
    ma20_slope = _slope_arr(ma20); ma60_slope = _slope_arr(ma60)

    # 收敛度（头部 <60 根处 MA 未成形会整行 NaN；nanmean/nanstd 遇 0~1 个有效值
    # 会抛"空切片/dof≤0"RuntimeWarning 刷屏）。先用 0 占位整行无效的行再求值，
    # 保证 ≥2 个有限值 → 绝不报警，无效行最后统一置 NaN（头部本就是垃圾行）
    ma_stack = np.column_stack([ma5, ma10, ma20, ma60])
    n_valid = np.isfinite(ma_stack).sum(axis=1)
    work = ma_stack.copy()
    work[n_valid < 2] = 0.0
    ma_mean = np.nanmean(work, axis=1)
    ma_std = np.nanstd(work, axis=1)
    ma_mean[n_valid < 2] = np.nan
    ma_std[n_valid < 2] = np.nan
    ma_convergence = ma_std / (np.abs(ma_mean) + 1e-8)

    # 间距比
    diff_5_10 = np.abs(ma5 - ma10)
    diff_10_20 = np.abs(ma10 - ma20)
    ma_spread_ratio = (diff_5_10 / (ma10 + 1e-4)) / (diff_10_20 / (ma20 + 1e-4) + 1e-8)

    # 价格角度
    deviation = (cl - ma20) / (np.abs(ma20) + 1e-8)
    price_ma_angle = np.arctan(deviation * 20) * 180 / np.pi

    # 成交量
    vol_ma5 = _ma_arr(vo, 5)
    vol_ma20 = _ma_arr(vo, 20)
    volume_ratio = vo / (vol_ma5 + 1e-8)
    volume_min_20 = _rolling_min(vo, 20)

    # 量堆叠
    vol_inc = np.zeros(n)
    if n > 2:
        vol_inc[2:] = ((vo[2:] > vo[1:-1]) & (vo[1:-1] > vo[:-2])).astype(float)
    volume_stack_days = _rolling_sum(vol_inc, 5)

    # 脉冲
    vol_ratio_shift = np.roll(volume_ratio, -1); vol_ratio_shift[-1] = 1.5
    volume_pulse = (volume_ratio > 3.0) & (vol_ratio_shift < 1.5)

    # K线实体
    body = np.abs(cl - op)
    hl = hi - lo + 1e-8
    body_ratio = body / hl
    upper_shadow = hi - np.maximum(cl, op)
    lower_shadow = np.minimum(cl, op) - lo
    upper_shadow_ratio = upper_shadow / hl
    lower_shadow_ratio = lower_shadow / hl

    hammer = (lower_shadow_ratio > 0.5) & (body_ratio < 0.3) & (upper_shadow_ratio < 0.1)
    engulfing = np.zeros(n, dtype=bool)
    if n > 1:
        engulfing[1:] = (cl[1:] > op[1:]) & (cl[:-1] < op[:-1]) & (cl[1:] > op[:-1]) & (op[1:] < cl[:-1])

    close_position = (cl - lo) / hl
    low_open_high_close = ((op - lo) / hl < 0.3) & (close_position > 0.6)

    # 底背离
    price_low = np.zeros(n, dtype=bool); vol_not_low = np.zeros(n, dtype=bool)
    for i in range(20, n):
        price_low[i] = cl[i] <= np.min(cl[i-19:i+1])
        vol_not_low[i] = vo[i] > np.min(vo[i-19:i+1]) * 1.2
    divergence_bottom = price_low & vol_not_low

    pv_healthy = np.zeros(n, dtype=bool)
    if n > 1:
        pv_healthy[1:] = (cl[1:] > cl[:-1]) & (vo[1:] > vo[:-1])

    rsi_14 = _rsi_series(cl)
    macd_line = _ema(cl, 12) - _ema(cl, 26)
    macd_signal = _ema(macd_line, 9)
    macd_hist = macd_line - macd_signal

    # 打包为 dict（取最新2行）
    def _lv(arr): return float(arr[-1]) if not np.isnan(arr[-1]) else 0.0
    def _pv(arr): return bool(arr[-1])
    def _iv(arr): return int(arr[-1]) if not np.isnan(arr[-1]) else 0

    L = {k: _lv(v) for k, v in {
        "close": cl, "open": op, "volume": vo,
        "ma5": ma5, "ma10": ma10, "ma20": ma20, "ma60": ma60,
        "ma5_slope": ma5_slope, "ma10_slope": ma10_slope,
        "ma20_slope": ma20_slope, "ma60_slope": ma60_slope,
        "ma_convergence": ma_convergence, "ma_spread_ratio": ma_spread_ratio,
        "price_ma_angle": price_ma_angle,
        "returns_1d": returns_1d, "returns_5d": returns_5d,
        "volume_ratio": volume_ratio, "volume_min_20": volume_min_20,
        "volume_stack_days": volume_stack_days,
        "vol_ma5": vol_ma5, "vol_ma20": vol_ma20,
        "body_ratio": body_ratio, "upper_shadow_ratio": upper_shadow_ratio,
        "lower_shadow_ratio": lower_shadow_ratio,
        "close_position": close_position,
        "rsi_14": rsi_14,
        "macd": macd_hist,
    }.items()}
    B = {k: _pv(v) for k, v in {
        "hammer": hammer, "engulfing": engulfing,
        "divergence_bottom": divergence_bottom,
        "price_volume_healthy": pv_healthy,
        "low_open_high_close": low_open_high_close,
        "volume_pulse": volume_pulse,
    }.items()}
    n_ = n - 1
    P = {
        k: (float(cl[n_-1]) if k == "close"
            else float(ma20_slope[n_-1]) if k == "ma20_slope"
            else float(ma5_slope[n_-1]))
        for k in ["close", "ma20_slope", "ma5_slope"]
    }

    latest = {**L, **B}
    prev = P

    # ── 震仓识别 ──
    shakeout = _detect_shakeout(cl, ma5, ma20, rsi_14, n)

    # ── 六维组合评估 ──
    combo_results = _evaluate_all_combos(latest, prev)

    # ── 咕咕嘎嘎斜率角度 A20（板块股池硬条件：近10日内曾 > 45°） ──
    a20_series = _gugu_angles(cl, 20)
    if a20_series:
        recent = [v for v in a20_series[-10:] if v is not None]
        a20_peak10 = max(recent) if recent else None   # 近10日峰值角度
    else:
        a20_peak10 = None

    return {
        "shakeout": shakeout,
        "combos": combo_results,
        "a20_peak10": a20_peak10,
    }


def _ma_arr(data, p):
    """滞后窗口移动平均（金融标准：MA[i]=mean of data[i-p+1:i+1]）"""
    if len(data) < p:
        return np.full_like(data, np.nan)
    valid = np.convolve(data, np.ones(p) / p, mode="valid")
    return np.concatenate([np.full(p - 1, np.nan), valid])


def _slope_arr(data, window=5):
    s = np.full_like(data, np.nan)
    if len(data) > window:
        s[window:] = (data[window:] - data[:-window]) / (np.abs(data[:-window]) + 1e-8)
    return s


def _rolling_min(data, window):
    m = np.full_like(data, np.nan)
    for i in range(window, len(data)):
        m[i] = np.min(data[i-window:i])
    return m


def _rolling_sum(data, window):
    """滞后窗口滚动求和"""
    if len(data) < window:
        return np.zeros_like(data)
    valid = np.convolve(data, np.ones(window, dtype=int), mode="valid")
    return np.concatenate([np.zeros(window - 1), valid])


# ── 震仓识别 ─────────────────────────────────

def _detect_shakeout(cl, ma5, ma20, rsi_14, n):
    if n < 10:
        return {"detected": False, "detail": "数据不足(＜10天)"}

    recent_ma5 = ma5[-6:]
    recent_ma20 = ma20[-6:]
    cross = int(np.sum(np.abs(np.diff((recent_ma5 > recent_ma20).astype(int)))))

    rsi_last = rsi_14[-1]
    rsi_recent = rsi_14[-5:]
    rsi_chaotic = bool(40 < rsi_last < 60) and bool(np.nanstd(rsi_recent) < 5)

    cmin = np.min(cl[-10:])
    cmax = np.max(cl[-10:])
    price_range = float((cmax - cmin) / (cl[-1] + 1e-8) * 100)
    price_sideways = price_range < 4

    detected = bool(cross >= 2 and rsi_chaotic and price_sideways)
    return {
        "detected": detected,
        "cross_count": cross,
        "rsi_chaotic": rsi_chaotic,
        "rsi_latest": round(float(rsi_last), 1) if not np.isnan(rsi_last) else None,
        "price_range_pct": round(price_range, 2),
        "detail": f"均线交叉{cross}次, RSI混沌{rsi_chaotic}, 振幅{price_range:.2f}%",
    }


# ── 六维组合评估 ─────────────────────────────

COMBO_CONFIG = [
    ("combo_3", "突破型放量启动", 1),
    ("combo_4", "主升浪回踩低吸", 2),
    ("combo_2", "洗盘期缩量回调", 3),
    ("combo_1", "吸筹期地量地价", 4),
    ("combo_5", "极端超跌反弹", 5),
    ("combo_6", "标准多头排列", 6),
]


def _score_combo(core_list, edge_list):
    core_met = sum(1 for c in core_list if c["pass"])
    edge_met = sum(1 for e in edge_list if e["pass"])
    core_total = len(core_list)
    edge_total = len(edge_list)
    if core_total == 0:
        return False, 0.0, core_met, edge_met, core_total, edge_total
    core_pass = core_met == core_total
    edge_ratio = edge_met / edge_total if edge_total > 0 else 0.0
    score = (core_met / core_total * 3 + edge_ratio * 1) / 4 * 100
    passed = core_pass and score >= 90
    return passed, round(score, 1), core_met, edge_met, core_total, edge_total


def _evaluate_all_combos(L, P):
    """L=最新日指标, P=前一日部分指标"""
    results = []

    # ── combo_3: 突破放量 ──
    c3_core = [
        {"key": "breakout", "name": "涨幅>4%", "pass": L["returns_1d"] > 0.04, "value": f"{L['returns_1d']*100:.2f}%"},
        {"key": "volume_surge", "name": "量比>1.3", "pass": L["volume_ratio"] > 1.3, "value": f"{L['volume_ratio']:.2f}"},
        {"key": "ma_converge", "name": "均线收敛<0.025", "pass": L["ma_convergence"] < 0.025, "value": f"{L['ma_convergence']:.4f}"},
        {"key": "price_angle", "name": "价格角度>25°", "pass": L["price_ma_angle"] > 25, "value": f"{L['price_ma_angle']:.1f}°"},
    ]
    c3_edge = [
        {"key": "ma_spread", "name": "均线间距比>1.8", "pass": L["ma_spread_ratio"] > 1.8, "value": f"{L['ma_spread_ratio']:.2f}"},
        {"key": "body_strong", "name": "实体占比>50%", "pass": L["body_ratio"] > 0.5, "value": f"{L['body_ratio']:.2f}"},
        {"key": "engulfing", "name": "吞没形态", "pass": L["engulfing"], "value": "是" if L["engulfing"] else "否"},
        {"key": "close_high", "name": "收盘位于上80%", "pass": L["close_position"] > 0.8, "value": f"{L['close_position']:.2f}"},
        {"key": "vol_stack", "name": "量能堆叠≥2天", "pass": L["volume_stack_days"] >= 2, "value": f"{int(L['volume_stack_days'])}天"},
        {"key": "no_pump", "name": "无放量脉冲", "pass": not L["volume_pulse"], "value": "有" if L["volume_pulse"] else "无"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c3_core, c3_edge)
    results.append({"type": "combo_3", "name": "突破型放量启动", "priority": 1,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c3_core, "edge": c3_edge})

    # ── combo_4: 回踩低吸 ──
    dev_ma10 = (L["close"] - L["ma10"]) / L["ma10"] if L["ma10"] != 0 else 0
    c4_core = [
        {"key": "bull_arrange", "name": "多头排列 close>MA5>MA10>MA20", "pass": L["close"] > L["ma5"] > L["ma10"] > L["ma20"], "value": "是" if L["close"] > L["ma5"] > L["ma10"] > L["ma20"] else "否"},
        {"key": "touch_ma10", "name": "回踩MA10±3%", "pass": abs(dev_ma10) < 0.03, "value": f"{dev_ma10*100:.2f}%"},
        {"key": "ma20_up", "name": "MA20向上", "pass": L["ma20_slope"] > 0, "value": f"{L['ma20_slope']*100:.4f}%"},
        {"key": "vol_shrink", "name": "缩量 量比<0.8", "pass": L["volume_ratio"] < 0.8, "value": f"{L['volume_ratio']:.2f}"},
    ]
    c4_edge = [
        {"key": "lower_shadow", "name": "下影线>35%", "pass": L["lower_shadow_ratio"] > 0.35, "value": f"{L['lower_shadow_ratio']:.2f}"},
        {"key": "close_pos", "name": "收盘中上>0.55", "pass": L["close_position"] > 0.55, "value": f"{L['close_position']:.2f}"},
        {"key": "ma_spread", "name": "均线间距比>1.3", "pass": L["ma_spread_ratio"] > 1.3, "value": f"{L['ma_spread_ratio']:.2f}"},
        {"key": "above_ma20", "name": "高于MA2%以上", "pass": (L["close"] / L["ma20"] - 1) > 0.02, "value": f"{(L['close']/L['ma20']-1)*100:.2f}%"},
        {"key": "vol_healthy", "name": "量>MA20均量40%", "pass": L["volume"] > L["vol_ma20"] * 0.4, "value": "是" if L["volume"] > L["vol_ma20"] * 0.4 else "否"},
        {"key": "slope_accel", "name": "MA5斜率>-0.02不加速跌", "pass": L["ma5_slope"] > -0.02, "value": f"{L['ma5_slope']*100:.4f}%"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c4_core, c4_edge)
    results.append({"type": "combo_4", "name": "主升浪回踩低吸", "priority": 2,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c4_core, "edge": c4_edge})

    # ── combo_2: 洗盘回调 ──
    dev_ma10_2 = (L["close"] - L["ma10"]) / L["ma10"] if L["ma10"] != 0 else 0
    c2_core = [
        {"key": "touch_ma10_2", "name": "回踩MA10下方2-5%", "pass": -0.05 < dev_ma10_2 < -0.02, "value": f"{dev_ma10_2*100:.2f}%"},
        {"key": "above_ma20", "name": "仍在MA20之上", "pass": L["close"] > L["ma20"], "value": f"{L['close']:.2f} > {L['ma20']:.2f}"},
        {"key": "rsi_neutral", "name": "RSI 45-60中性区", "pass": 45 < L["rsi_14"] < 60, "value": f"{L['rsi_14']:.1f}"},
    ]
    c2_edge = [
        {"key": "ma_bull", "name": "MA5/10>MA20多头", "pass": L["ma5"] > L["ma20"] and L["ma10"] > L["ma20"], "value": "是" if L["ma5"] > L["ma20"] and L["ma10"] > L["ma20"] else "否"},
        {"key": "volume_shrink", "name": "缩量 量比<0.7", "pass": L["volume_ratio"] < 0.7, "value": f"{L['volume_ratio']:.2f}"},
        {"key": "long_shadow", "name": "长下影线", "pass": L["lower_shadow_ratio"] > L["body_ratio"] * 1.5, "value": f"下{L['lower_shadow_ratio']:.2f} 体{L['body_ratio']:.2f}"},
        {"key": "no_pulse", "name": "无放量脉冲", "pass": not L["volume_pulse"], "value": "有" if L["volume_pulse"] else "无"},
        {"key": "close_pos", "name": "收盘中位>0.5", "pass": L["close_position"] > 0.5, "value": f"{L['close_position']:.2f}"},
        {"key": "slope_diff", "name": "MA5斜率>MA10斜率", "pass": L["ma5_slope"] > L["ma10_slope"], "value": f"MA5:{L['ma5_slope']*100:.3f}% MA10:{L['ma10_slope']*100:.3f}%"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c2_core, c2_edge)
    results.append({"type": "combo_2", "name": "洗盘期缩量回调", "priority": 3,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c2_core, "edge": c2_edge})

    # ── combo_1: 吸筹地量 ──
    c1_core = [
        {"key": "ma20_shake", "name": "价格距MA20±3%", "pass": abs(L["close"] - L["ma20"]) / L["ma20"] < 0.03, "value": f"{abs(L['close']-L['ma20'])/L['ma20']*100:.2f}%"},
        {"key": "rsi_low", "name": "RSI<40", "pass": L["rsi_14"] < 40, "value": f"{L['rsi_14']:.1f}"},
        {"key": "volume_dry", "name": "地量", "pass": (L["volume"] < L["vol_ma20"] * 0.6) or (abs(L["volume"] - L["volume_min_20"]) < 0.01), "value": f"量{L['volume']/1e4:.0f}万 MA20均{L['vol_ma20']/1e4:.0f}万"},
    ]
    c1_edge = [
        {"key": "slope_up", "name": "MA20斜率回升", "pass": L["ma20_slope"] > P["ma20_slope"], "value": f"{L['ma20_slope']*100:.4f}% > {P['ma20_slope']*100:.4f}%"},
        {"key": "convergence", "name": "均线收敛<0.03", "pass": L["ma_convergence"] < 0.03, "value": f"{L['ma_convergence']:.4f}"},
        {"key": "hammer", "name": "锤子线", "pass": L["hammer"], "value": "是" if L["hammer"] else "否"},
        {"key": "divergence", "name": "底部背离", "pass": L["divergence_bottom"], "value": "是" if L["divergence_bottom"] else "否"},
        {"key": "close_pos", "name": "收盘偏上>0.6", "pass": L["close_position"] > 0.6, "value": f"{L['close_position']:.2f}"},
        {"key": "pv_healthy", "name": "价量健康", "pass": L["price_volume_healthy"], "value": "是" if L["price_volume_healthy"] else "否"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c1_core, c1_edge)
    results.append({"type": "combo_1", "name": "吸筹期地量地价", "priority": 4,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c1_core, "edge": c1_edge})

    # ── combo_5: 超跌反弹 ──
    c5_core = [
        {"key": "deep_fall", "name": "5日跌>6%或RSI<28", "pass": (L["returns_5d"] < -0.06) or (L["rsi_14"] < 28), "value": f"5日{L['returns_5d']*100:.2f}% RSI{L['rsi_14']:.1f}"},
        {"key": "volume_freeze", "name": "缩量冻结", "pass": (abs(L["volume"] - L["volume_min_20"]) < 0.01) or (L["volume"] < L["vol_ma20"] * 0.5), "value": f"量{L['volume']/1e4:.0f}万 MA20均{L['vol_ma20']/1e4:.0f}万"},
        {"key": "far_ma60", "name": "低于MA60>6%", "pass": (L["close"] - L["ma60"]) / L["ma60"] < -0.06, "value": f"{(L['close']-L['ma60'])/L['ma60']*100:.2f}%"},
    ]
    c5_edge = [
        {"key": "ma_converge", "name": "均线收敛<0.04", "pass": L["ma_convergence"] < 0.04, "value": f"{L['ma_convergence']:.4f}"},
        {"key": "rebound", "name": "首次反弹翻红", "pass": L["returns_1d"] > 0, "value": f"{L['returns_1d']*100:.2f}%"},
        {"key": "hammer_engulf", "name": "锤子线/吞没反转", "pass": L["hammer"] or (L["engulfing"] and L["returns_1d"] > 0.03), "value": "是" if L["hammer"] or (L["engulfing"] and L["returns_1d"] > 0.03) else "否"},
        {"key": "divergence", "name": "底部背离", "pass": L["divergence_bottom"], "value": "是" if L["divergence_bottom"] else "否"},
        {"key": "low_open_high", "name": "低开高走", "pass": L["low_open_high_close"], "value": "是" if L["low_open_high_close"] else "否"},
        {"key": "slope_recover", "name": "MA20斜率回升", "pass": L["ma20_slope"] > P["ma20_slope"], "value": f"{L['ma20_slope']*100:.4f}% > {P['ma20_slope']*100:.4f}%"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c5_core, c5_edge)
    results.append({"type": "combo_5", "name": "极端超跌反弹", "priority": 5,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c5_core, "edge": c5_edge})

    # ── combo_6: 标准多头排列 ──
    c6_core = [
        {"key": "ma_bull", "name": "MA5>MA10>MA20多头", "pass": L["ma5"] > L["ma10"] > L["ma20"], "value": "是" if L["ma5"] > L["ma10"] > L["ma20"] else "否"},
        {"key": "price_above_ma5", "name": "close>MA5", "pass": L["close"] > L["ma5"], "value": f"{L['close']:.2f} > {L['ma5']:.2f}"},
        {"key": "ma20_up", "name": "MA20向上", "pass": L["ma20_slope"] > 0, "value": f"{L['ma20_slope']*100:.4f}%"},
        {"key": "volume_healthy", "name": "量比>1.0", "pass": L["volume_ratio"] > 1.0, "value": f"{L['volume_ratio']:.2f}"},
    ]
    c6_edge = [
        {"key": "close_pos", "name": "收盘偏上>0.5", "pass": L["close_position"] > 0.5, "value": f"{L['close_position']:.2f}"},
        {"key": "body_strong", "name": "实体占比>40%", "pass": L["body_ratio"] > 0.4, "value": f"{L['body_ratio']:.2f}"},
        {"key": "no_long_shadow", "name": "上影线<30%", "pass": L["upper_shadow_ratio"] < 0.3, "value": f"{L['upper_shadow_ratio']:.2f}"},
        {"key": "macd_positive", "name": "MACD>0", "pass": L["macd"] > 0, "value": f"{L['macd']:.4f}"},
        {"key": "vol_ma_up", "name": "均量线多头", "pass": L["vol_ma5"] > L["vol_ma20"], "value": f"MA5:{L['vol_ma5']/1e4:.0f} MA20:{L['vol_ma20']/1e4:.0f}"},
        {"key": "rsi_healthy", "name": "RSI 40-70健康区", "pass": 40 < L["rsi_14"] < 70, "value": f"{L['rsi_14']:.1f}"},
    ]
    passed, score, cm, em, ct, et = _score_combo(c6_core, c6_edge)
    results.append({"type": "combo_6", "name": "标准多头排列", "priority": 6,
                    "passed": passed, "score": score,
                    "core_met": cm, "core_total": ct, "edge_met": em, "edge_total": et,
                    "core": c6_core, "edge": c6_edge})

    # 按优先级排序，最佳组合（最高优先级且通过）
    results.sort(key=lambda x: x["priority"])
    best = None
    for r in results:
        if r["passed"]:
            best = {"type": r["type"], "name": r["name"], "score": r["score"]}
            break

    return {"results": results, "best": best}
