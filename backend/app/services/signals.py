"""
信号分析服务 — 基于已有 daily 数据，零额外 API 调用

包含五大工具：
  1. 概率趋势引擎  — MACD/RSI/Stoch/Volume/ADX/Delta/Confluence
  2. 动态趋势结构  — 自适应趋势线 + 支撑/阻力
  3. EWO 动量震荡器 — 零轴柱状图
  4. 市场环境识别  — 趋势/震荡/转换
  5. PER — Phase Exhaustion Reversal (效率比率 + 相位差距)
"""

import numpy as np
from app.services.decision_tree import run_decision_tree
import pandas as pd
from typing import Dict, Any


# ═══════════════════════════════════════════════
#  工具函数
# ═══════════════════════════════════════════════

def _ema(series: np.ndarray, period: int) -> np.ndarray:
    """指数移动平均"""
    result = np.zeros_like(series)
    result[:period] = np.mean(series[:period])
    multiplier = 2.0 / (period + 1)
    for i in range(period, len(series)):
        result[i] = (series[i] - result[i - 1]) * multiplier + result[i - 1]
    return result


def _sma(series: np.ndarray, period: int) -> np.ndarray:
    """简单移动平均"""
    result = np.zeros_like(series)
    for i in range(len(series)):
        if i < period - 1:
            result[i] = np.nan
        else:
            result[i] = np.mean(series[i - period + 1:i + 1])
    return result


def _tr(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    """True Range"""
    tr = np.zeros_like(close)
    tr[0] = high[0] - low[0]
    for i in range(1, len(close)):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    return tr


# ═══════════════════════════════════════════════
#  1) MACD
# ═══════════════════════════════════════════════

def detect_macd(close: np.ndarray) -> Dict[str, Any]:
    """
    MACD(12,26,9): 判断动量方向
    返回: {macd_line, signal, histogram, direction, histogram_expanding}
    """
    ema12 = _ema(close, 12)
    ema26 = _ema(close, 26)
    macd_line = ema12 - ema26
    signal = _ema(macd_line, 9)
    histogram = macd_line - signal

    latest = histogram[-1]
    prev = histogram[-2] if len(histogram) > 1 else 0
    return {
        "macd_line": round(float(macd_line[-1]), 4),
        "signal": round(float(signal[-1]), 4),
        "histogram": round(float(latest), 4),
        "histogram_prev": round(float(prev), 4),
        "direction": "偏多" if latest > 0 else "偏空",
        "histogram_expanding": abs(latest) > abs(prev),
        "raw_macd": macd_line.tolist(),
        "raw_histogram": histogram.tolist(),
    }


# ═══════════════════════════════════════════════
#  2) RSI
# ═══════════════════════════════════════════════

def detect_rsi(close: np.ndarray, window: int = 14) -> Dict[str, Any]:
    """RSI(14): 判断超买超卖"""
    diff = np.diff(close)
    gains = np.where(diff > 0, diff, 0)
    losses = np.where(diff < 0, -diff, 0)

    avg_gain = np.zeros_like(close)
    avg_loss = np.zeros_like(close)
    avg_gain[window] = np.mean(gains[:window])
    avg_loss[window] = np.mean(losses[:window])

    for i in range(window + 1, len(close)):
        avg_gain[i] = (avg_gain[i - 1] * (window - 1) + gains[i - 1]) / window
        avg_loss[i] = (avg_loss[i - 1] * (window - 1) + losses[i - 1]) / window

    rsi = np.zeros_like(close)
    for i in range(window, len(close)):
        if avg_loss[i] == 0:
            rsi[i] = 100
        else:
            rsi[i] = 100 - (100 / (1 + avg_gain[i] / avg_loss[i]))

    val = float(rsi[-1])
    if val >= 70:
        status = "超买"
        direction = "偏空"
    elif val <= 30:
        status = "超卖"
        direction = "偏多"
    elif val >= 55:
        status = "偏强"
        direction = "偏多"
    elif val <= 45:
        status = "偏弱"
        direction = "偏空"
    else:
        status = "中性"
        direction = "中性"
    return {"value": round(val, 1), "status": status, "direction": direction, "raw": rsi.tolist()}


# ═══════════════════════════════════════════════
#  3) Stochastic
# ═══════════════════════════════════════════════

def detect_stochastic(high: np.ndarray, low: np.ndarray, close: np.ndarray, k_window: int = 14) -> Dict[str, Any]:
    """Stochastic(14,3,3): 入场时机辅助"""
    low_min = np.array([np.min(low[max(0, i - k_window + 1):i + 1]) for i in range(len(close))])
    high_max = np.array([np.max(high[max(0, i - k_window + 1):i + 1]) for i in range(len(close))])
    range_ = high_max - low_min
    range_ = np.where(range_ == 0, 1, range_)
    k_line = (close - low_min) / range_ * 100
    d_line = _sma(k_line, 3)
    slow_d = _sma(d_line, 3)

    k_val = float(k_line[-1])
    d_val = float(d_line[-1])
    if k_val > 80:
        direction = "偏空"
    elif k_val < 20:
        direction = "偏多"
    elif k_val > d_val:
        direction = "偏多"
    else:
        direction = "偏空"
    return {"k": round(k_val, 1), "d": round(d_val, 1), "direction": direction, "raw_k": k_line.tolist(), "raw_d": d_line.tolist()}


# ═══════════════════════════════════════════════
#  4) ADX
# ═══════════════════════════════════════════════

def detect_adx(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> Dict[str, Any]:
    """ADX(14): 趋势强度"""
    tr = _tr(high, low, close)
    atr = _ema(tr, period)

    up_move = np.diff(high, prepend=high[0])
    down_move = np.diff(low, prepend=low[0])
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)

    plus_di = _ema(plus_dm, period) / np.where(atr == 0, 1, atr) * 100
    minus_di = _ema(minus_dm, period) / np.where(atr == 0, 1, atr) * 100
    dx = np.abs(plus_di - minus_di) / np.where(plus_di + minus_di == 0, 1, plus_di + minus_di) * 100
    adx = _ema(dx, period)

    val = float(adx[-1])
    if val >= 25:
        strength = "趋势强"
        if plus_di[-1] > minus_di[-1]:
            direction = "偏多"
        else:
            direction = "偏空"
    else:
        strength = "震荡/弱"
        direction = "中性"
    return {"value": round(val, 1), "strength": strength, "direction": direction, "raw": adx.tolist(),
            "plus_di": round(float(plus_di[-1]), 1), "minus_di": round(float(minus_di[-1]), 1)}


# ═══════════════════════════════════════════════
#  5) Volume 趋势
# ═══════════════════════════════════════════════

def detect_volume_trend(volume: np.ndarray, window: int = 20) -> Dict[str, Any]:
    """量能趋势: 当前量 vs 均量"""
    avg_vol = np.mean(volume[-window:])
    latest = float(volume[-1])
    ratio = latest / avg_vol if avg_vol > 0 else 0
    # 投票方向（用于共振度）：>1.0 算偏多
    if ratio > 1.0:
        direction = "偏多"
    elif ratio < 0.8:
        direction = "偏空"
    else:
        direction = "中性"

    # 展示文案（用于前端卡片）
    if ratio > 1.5:
        status = "放量↑"
    elif ratio > 1.2:
        status = "温和放量↑"
    elif ratio < 0.5:
        status = "缩量↓"
    elif ratio < 0.8:
        status = "缩量—"
    else:
        status = "量能正常"

    return {"ratio": round(ratio, 2), "direction": direction, "status": status,
            "avg": round(float(avg_vol), 0), "latest": round(float(latest), 0)}


# ═══════════════════════════════════════════════
#  6) Delta (主动买卖方向估算)
# ═══════════════════════════════════════════════

def detect_delta(close: np.ndarray, volume: np.ndarray) -> Dict[str, Any]:
    """
    用价格变动方向 × 成交量 估算主动买卖方向。
    Delta > 0 = 主动买入居多, Delta < 0 = 主动卖出居多
    """
    diff = np.diff(close, prepend=close[0])
    delta_series = diff * volume
    delta_sum = float(np.sum(delta_series[-5:]))
    if delta_sum > 0:
        side = "主动买入"
        direction = "偏多"
    elif delta_sum < 0:
        side = "主动卖出"
        direction = "偏空"
    else:
        side = "中性"
        direction = "中性"
    return {"delta": round(delta_sum, 0), "side": side, "direction": direction}


# ═══════════════════════════════════════════════
#  7) Confluence (共振度)
# ═══════════════════════════════════════════════

def calc_confluence(results: Dict[str, Any]) -> Dict[str, Any]:
    """方向投票: MACD/RSI/Stoch/Volume/ADX/Delta 六维等权投票"""
    vote_keys = ["macd", "rsi", "stoch", "volume", "adx", "delta"]
    directions = []
    for key in vote_keys:
        d = results.get(key, {}).get("direction", "中性")
        directions.append(d)

    long_count = sum(1 for d in directions if "偏多" in d or "买入" in d)
    short_count = sum(1 for d in directions if "偏空" in d or "卖出" in d)
    total = len(vote_keys)

    if long_count > short_count:
        bias = "偏多"
        votes = long_count
    elif short_count > long_count:
        bias = "偏空"
        votes = short_count
    else:
        bias = "中性"
        votes = long_count

    confidence = int(votes / total * 100)

    return {
        "bias": bias,
        "confidence": confidence,
        "confluence": f"{votes}/{total}",
        "details": {k: v for k, v in zip(vote_keys, directions)},
    }


# ═══════════════════════════════════════════════
#  8) 考夫曼效率比率 + 相位差距
# ═══════════════════════════════════════════════

def _efficiency_ratio(close: np.ndarray, window: int) -> np.ndarray:
    """效率比率: 净位移 / 总路径长度"""
    n = len(close)
    er = np.zeros(n)
    for i in range(window, n):
        net = abs(close[i] - close[i - window])
        path = np.abs(np.diff(close[i - window:i + 1]))
        total = np.sum(path)
        er[i] = net / total if total > 0 else 0
    return np.clip(er, -1, 1)


def calculate_efficiency_ratio(close: np.ndarray, window: int) -> Dict[str, Any]:
    er = _efficiency_ratio(close, window)
    return {"value": round(float(er[-1]), 4), "raw": er.tolist()}


def calculate_phase_gap(close: np.ndarray, short: int = 7, medium: int = 24) -> Dict[str, Any]:
    """相位差距 = 短期效率 - 中期效率"""
    short_er = _efficiency_ratio(close, short)
    medium_er = _efficiency_ratio(close, medium)
    gap = short_er - medium_er
    # Z-score 标准化
    gap_mean = np.mean(gap)
    gap_std = np.std(gap) if np.std(gap) > 0 else 1
    gap_z = (gap - gap_mean) / gap_std
    return {
        "short_er": round(float(short_er[-1]), 4),
        "medium_er": round(float(medium_er[-1]), 4),
        "gap": round(float(gap[-1]), 4),
        "gap_z": round(float(gap_z[-1]), 4),
        "signal": "耗尽信号" if abs(gap_z[-1]) > 2 else "正常",
        "raw_gap": gap.tolist(),
        "raw_gap_z": gap_z.tolist(),
    }


# ═══════════════════════════════════════════════
#  9) EWO (Elder's Warm Up Oscillator)
# ═══════════════════════════════════════════════

def calculate_ewo(close: np.ndarray, short: int = 5, long: int = 34) -> Dict[str, Any]:
    """
    EWO = SMA(short) - SMA(long) 的柱状图
    > 0 = 短期动能向上, < 0 = 短期动能向下
    """
    sma_short = _sma(close, short)
    sma_long = _sma(close, long)
    ewo = sma_short - sma_long

    latest = float(ewo[-1])
    prev = float(ewo[-2]) if len(ewo) > 1 else 0
    expanding = abs(latest) > abs(prev) if not np.isnan(latest) else False

    if np.isnan(latest):
        direction = "中性"
        value = 0
    else:
        direction = "偏多" if latest > 0 else "偏空"
        value = round(latest, 4)

    return {
        "value": value,
        "prev": round(prev, 4) if not np.isnan(prev) else 0,
        "direction": direction,
        "expanding": expanding,
        "raw": ewo.tolist() if len(ewo) > 0 else [],
    }


# ═══════════════════════════════════════════════
#  10) 动态趋势结构 (自适应)
# ═══════════════════════════════════════════════

def detect_adaptive_trend(close: np.ndarray) -> Dict[str, Any]:
    """
    基于效率比率的自适应趋势线。
    效率高 → EMA 快跟随, 效率低 → EMA 慢平滑
    """
    er = _efficiency_ratio(close, 10)
    # 自适应 alpha = ER × (fast_alpha - slow_alpha) + slow_alpha
    fast_alpha = 2.0 / (3 + 1)
    slow_alpha = 2.0 / (30 + 1)
    alpha = np.abs(er) * (fast_alpha - slow_alpha) + slow_alpha

    ama = np.zeros_like(close)
    ama[0] = close[0]
    for i in range(1, len(close)):
        ama[i] = ama[i - 1] + alpha[i] * (close[i] - ama[i - 1])

    # 支撑/阻力: 最近 20 日高低点
    support = float(np.min(close[-20:]))
    resistance = float(np.max(close[-20:]))
    current = float(close[-1])

    if current > ama[-1] * 1.01:
        position = "趋势线上方"
        filter_dir = "偏多"
    elif current < ama[-1] * 0.99:
        position = "趋势线下方"
        filter_dir = "偏空"
    else:
        position = "趋势线附近"
        filter_dir = "中性"

    return {
        "ama": round(float(ama[-1]), 2),
        "support": round(support, 2),
        "resistance": round(resistance, 2),
        "position": position,
        "filter_direction": filter_dir,
        "raw_ama": ama.tolist(),
    }


# ═══════════════════════════════════════════════
#  11) 市场环境识别
# ═══════════════════════════════════════════════

def detect_market_regime(adx_result: Dict, macd_result: Dict, trend_result: Dict) -> Dict[str, Any]:
    """识别市场状态: 趋势明确 / 区间震荡 / 趋势转换期"""
    adx_val = adx_result.get("value", 0)
    histogram = macd_result.get("histogram", 0)
    histogram_prev = macd_result.get("histogram_prev", 0)

    if adx_val >= 25:
        regime = "趋势明确"
        risk = "低"
        advice = "顺势而为"
    elif adx_val >= 20:
        # ADX 在 20-25 之间，判断是否有转换迹象
        if histogram > 0 > histogram_prev or histogram < 0 < histogram_prev:
            regime = "趋势转换期"
            risk = "高"
            advice = "耐心等待，保持观望"
        else:
            regime = "区间震荡"
            risk = "中"
            advice = "资金保护，减少动作"
    else:
        regime = "区间震荡"
        risk = "中"
        advice = "资金保护，减少动作"

    return {"regime": regime, "risk": risk, "advice": advice}


# ═══════════════════════════════════════════════
#  12) Phase Exhaustion Reversal (状态机)
# ═══════════════════════════════════════════════

def phase_exhaustion_reversal(close: np.ndarray) -> Dict[str, Any]:
    """
    PER 信号: 效率比率偏离 → 耗尽 → 回归交易
    状态机: idle → pending → entry → cooldown
    """
    short_er = _efficiency_ratio(close, 7)
    medium_er = _efficiency_ratio(close, 24)
    phase_gap = short_er - medium_er

    # Z-score
    gap_mean = np.mean(phase_gap)
    gap_std = np.std(phase_gap) if np.std(phase_gap) > 0 else 1
    gap_z = (phase_gap - gap_mean) / gap_std

    # 信号检测（简化版：纯后视计算，不维护跨 K 线状态机）
    signals = []
    for i in range(1, len(gap_z)):
        # 短期效率过高后回落 → 耗尽卖出信号
        if gap_z[i - 1] > 2 and gap_z[i] < gap_z[i - 1]:
            signals.append({"index": i, "type": "exhaustion_sell", "strength": "high" if gap_z[i - 1] > 3 else "mid"})
        # 短期效率过低后回升 → 耗尽买入信号
        if gap_z[i - 1] < -2 and gap_z[i] > gap_z[i - 1]:
            signals.append({"index": i, "type": "exhaustion_buy", "strength": "high" if gap_z[i - 1] < -3 else "mid"})

    latest_gap = float(gap_z[-1])
    if latest_gap > 2:
        current_state = "pending_sell"
        state_desc = "短期过热，等待耗尽信号"
    elif latest_gap < -2:
        current_state = "pending_buy"
        state_desc = "短期过冷，等待耗尽信号"
    else:
        current_state = "idle"
        state_desc = "正常状态"

    return {
        "state": current_state,
        "state_desc": state_desc,
        "latest_gap_z": round(latest_gap, 2),
        "signals": signals[-5:],  # 最近 5 个信号
        "raw_gap_z": gap_z.tolist(),
    }


# ═══════════════════════════════════════════════
#  主函数：整合所有信号
# ═══════════════════════════════════════════════

def compute_ampe(close: np.ndarray, high: np.ndarray, low: np.ndarray, volume: np.ndarray) -> Dict[str, Any]:
    """AMPE: 自适应市场压力引擎"""
    n = len(close)
    tr = _tr(high, low, close)
    atr14 = _ema(tr, 14)

    # 1) 趋势压力: EMA(8) - EMA(20) 经 ATR 归一化
    ema8 = _ema(close, 8)
    ema20 = _ema(close, 20)
    ema_slope = ema8 - np.roll(ema8, 1)
    ema_slope[0] = 0
    trend_raw = np.abs(ema8 - ema20) / np.where(atr14 == 0, 1, atr14) * 0.5 + np.clip(ema_slope / np.where(atr14 == 0, 1, atr14), -0.5, 0.5) * 0.5
    trend_norm = np.clip((trend_raw - np.min(trend_raw)) / (np.max(trend_raw) - np.min(trend_raw) + 1e-10), 0, 1)

    # 2) 动量压力: ROC(5) + RSI 偏离
    # ROC(5): 手动计算确保形状一致
    roc5 = np.divide(close - np.roll(close, 5), np.where(close == 0, 1, close))
    roc5[:5] = 0
    rsi14 = detect_rsi(close)["raw"]
    rsi_center = np.array(rsi14) / 100.0
    mom_raw = np.abs(roc5) * 0.5 + np.abs(rsi_center - 0.5) * 0.5
    mom_norm = np.clip((mom_raw - np.min(mom_raw)) / (np.max(mom_raw) - np.min(mom_raw) + 1e-10), 0, 1)

    # 3) 流动性压力: 只算最近 20 根 K 线
    lookback = 20
    start = max(n - lookback, 0)
    long_sweeps, short_sweeps = 0, 0
    for i in range(start, n):
        if low[i] < np.min(low[max(0, i - lookback):i]) and close[i] > np.min(low[max(0, i - lookback):i]):
            short_sweeps += 1
        if high[i] > np.max(high[max(0, i - lookback):i]) and close[i] < np.max(high[max(0, i - lookback):i]):
            long_sweeps += 1
    total_sweeps = long_sweeps + short_sweeps
    liq_norm = total_sweeps / lookback if lookback > 0 else 0
    if long_sweeps > short_sweeps:
        liq_side = "多头吸收"
    elif short_sweeps > long_sweeps:
        liq_side = "空头吸收"
    else:
        liq_side = "平衡"

    # 4) 压缩压力: 近20天波幅 / 前20天波幅（<1 = 压缩）
    tr_now = np.mean(tr[-20:])
    tr_before = np.mean(tr[-40:-20]) if len(tr) >= 40 else tr_now
    ratio = tr_now / tr_before if tr_before > 0 else 1
    if ratio < 1:
        comp_norm = np.clip(1 - ratio, 0, 1) * 2
    else:
        comp_norm = 0.0

    # 状态检测: 趋势 vs 震荡
    trend_strength = np.mean(np.abs(roc5[-min(14, n):]))
    trend_median = np.median(np.abs(roc5))
    is_trend = trend_strength > trend_median * 1.2 if trend_median > 0 else False
    state = "趋势行情" if is_trend else "震荡行情"

    # 自适应权重
    if is_trend:
        w_t, w_m, w_l, w_c = 0.45, 0.30, 0.15, 0.10
    else:
        w_t, w_m, w_l, w_c = 0.20, 0.20, 0.35, 0.25

    ampe_value = trend_norm[-1] * w_t + mom_norm[-1] * w_m + liq_norm * w_l + comp_norm * w_c

    # 耗竭检测
    exhaustion = "无信号"
    rsi_val = rsi14[-1]
    close_val = close[-1]
    if rsi_val < 30 and ampe_value < 0.3:
        exhaustion = "多头耗竭（超卖+低压）"
    elif rsi_val > 70 and ampe_value > 0.7:
        exhaustion = "空头耗竭（超买+高压）"

    return {
        "value": round(float(ampe_value), 3),
        "state": state,
        "state_detail": {"roc_recent": round(float(trend_strength), 4), "roc_median": round(float(trend_median), 4), "threshold": round(float(trend_median * 1.2), 4)},
        "components": {
            "trend": round(float(trend_norm[-1]), 3),
            "momentum": round(float(mom_norm[-1]), 3),
            "liquidity": round(float(liq_norm), 3),
            "compression": round(float(comp_norm), 3),
        },
        "weights": {"trend": w_t, "momentum": w_m, "liquidity": w_l, "compression": w_c},
        "liquidity_side": liq_side,
        "exhaustion": exhaustion,
    }


def compute_gpz(close: np.ndarray, high: np.ndarray, low: np.ndarray) -> Dict[str, Any]:
    """GPZ 动态关键区间: 基于枢轴点的支撑/阻力区"""
    if len(close) < 2:
        return {"error": "数据不足"}
    # 用前一根K线算（昨天）
    prev_h = float(high[-2])
    prev_l = float(low[-2])
    prev_c = float(close[-2])
    pp = (prev_h + prev_l + prev_c) / 3
    r3 = prev_h + 2 * (pp - prev_l)
    r2 = pp + (prev_h - prev_l)
    r1 = 2 * pp - prev_l
    s1 = 2 * pp - prev_h
    s2 = pp - (prev_h - prev_l)
    s3 = prev_l - 2 * (prev_h - pp)
    current = float(close[-1])
    # 当前价格在哪个区间
    zone = "中枢" if abs(current - pp) < (prev_h - prev_l) * 0.1 else            "R3上方" if current > r3 else "R2-R3" if current > r2 else "R1-R2" if current > r1 else            "PP-R1" if current > pp else "S1-PP" if current > s1 else            "S2-S1" if current > s2 else "S3-S2" if current > s3 else "S3下方"
    return {
        "pp": round(pp, 2), "r3": round(r3, 2), "r2": round(r2, 2), "r1": round(r1, 2),
        "s1": round(s1, 2), "s2": round(s2, 2), "s3": round(s3, 2),
        "current": round(current, 2), "zone": zone,
        "levels": [{"name": "R3", "value": round(r3, 2), "color": "red"},
                    {"name": "R2", "value": round(r2, 2), "color": "orange"},
                    {"name": "R1", "value": round(r1, 2), "color": "orange"},
                    {"name": "PP", "value": round(pp, 2), "color": "gray"},
                    {"name": "S1", "value": round(s1, 2), "color": "green"},
                    {"name": "S2", "value": round(s2, 2), "color": "green"},
                    {"name": "S3", "value": round(s3, 2), "color": "darkgreen"}],
    }


def compute_market_overview() -> Dict[str, Any]:
    from datetime import datetime, timedelta
    """大盘总览：多指数综合判断"""
    from app.tushare_client import get_client as _ts
    ts = _ts()
    indices = {
        "000300.SH": "沪深300",
        "000905.SH": "中证500",
        "932000.CSI": "中证2000",
        "399006.SZ": "创业板指",
        "000688.SH": "科创50",
    }
    end = datetime.now()
    start = end - timedelta(days=400)
    results = []
    bulls = 0
    for code, name in indices.items():
        try:
            df = ts.index_daily(ts_code=code, start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
            if df is None or len(df) < 60:
                continue
            close = df["close"].values.astype(float)[::-1]
            high = df["high"].values.astype(float)[::-1] if "high" in df.columns else close
            low = df["low"].values.astype(float)[::-1] if "low" in df.columns else close
            ma50 = np.mean(close[-50:]) if len(close) >= 50 else np.mean(close)
            current = float(close[-1])
            above_ma50 = current > ma50
            rsi_val = detect_rsi(close)["value"]
            adx_val = detect_adx(high, low, close)["value"]
            status = "偏多" if above_ma50 and rsi_val > 50 else "偏空" if not above_ma50 and rsi_val < 50 else "中性"
            if status == "偏多":
                bulls += 1
            results.append({"index": name, "code": code, "price": round(current, 2), "ma50": round(float(ma50), 2), "above_ma50": above_ma50, "rsi": round(rsi_val, 1), "adx": round(adx_val, 1), "status": status})
        except Exception:
            continue
    total = len(results)
    if total == 0:
        return {"error": "无数据"}
    overview = "偏多" if bulls >= total / 2 else "偏空" if bulls <= total / 3 else "震荡"
    return _convert_numpy({"indices": results, "overview": overview, "bullish_count": bulls, "total": total})


def compute_signal_panel(code: str, df: pd.DataFrame) -> Dict[str, Any]:
    """
    对单只股票计算全部信号面板。
    df 需包含列: close, high, low, vol  (正序, 旧→新)
    """
    if df is None or len(df) < 60:
        return {"code": code, "error": "数据不足", "signals": {}}

    close = df['close'].values.astype(float)
    high = df['high'].values.astype(float)
    low = df['low'].values.astype(float)
    volume = df['vol'].values.astype(float) if 'vol' in df.columns else np.ones_like(close) * 1e6

    # 反向：tushare 返回降序（新→旧）
    close = close[::-1]
    high = high[::-1]
    low = low[::-1]
    volume = volume[::-1]

    results = {}

    # 工具一: 概率趋势引擎
    results["macd"] = detect_macd(close)
    results["rsi"] = detect_rsi(close)
    results["stoch"] = detect_stochastic(high, low, close)
    results["volume"] = detect_volume_trend(volume)
    results["adx"] = detect_adx(high, low, close)
    results["delta"] = detect_delta(close, volume)
    results["confluence"] = calc_confluence(results)

    # 工具二: 动态趋势结构
    results["trend"] = detect_adaptive_trend(close)
    # 传 close 给前端画图
    results["trend"]["raw_close"] = [round(float(c), 2) for c in close[-60:]]

    # 工具三: EWO
    results["ewo"] = calculate_ewo(close)

    # 工具四: 市场环境
    results["regime"] = detect_market_regime(results["adx"], results["macd"], results["trend"])

    # 工具五: PER
    results["per"] = phase_exhaustion_reversal(close)
    # 昨日信号（基于第二根K线数据重新计算）
    def _prev_val(arr, default=0):
        return arr[-2] if arr is not None and len(arr) > 1 else default
    def _prev_dir(arr_hist, arr_val=None):
        h = _prev_val(arr_hist)
        return "偏多" if h > 0 else "偏空"

    prev_results = {}
    prev_results["confluence"] = {"bias": "中性", "confluence": "0/6"}

    # 昨日判别：用第二根K线数据算各维度
    ph = _prev_val(results["macd"].get("raw_histogram", []), 0)
    pr = _prev_val(results["rsi"].get("raw", []), 50)
    pk = _prev_val(results["stoch"].get("raw_k", []), 50)
    padx = _prev_val(results["adx"].get("raw", []), 20)
    p_macd = "偏多" if ph > 0 else "偏空"
    p_rsi = "偏多" if pr > 55 else ("偏空" if pr < 45 else "中性")
    p_stoch = "偏多" if pk < 20 else ("偏空" if pk > 80 else ("偏多" if pk > _prev_val(results["stoch"].get("raw_d", []), 50) else "偏空"))
    p_adx = "偏多" if padx >= 25 else "中性"

    # 计算昨日Delta方向近似
    prev_diff = close[-2] - close[-3] if len(close) > 2 else 0
    prev_vol = volume[-2] if len(volume) > 2 else 0
    p_delta = "偏多" if prev_diff * prev_vol > 0 else ("偏空" if prev_diff * prev_vol < 0 else "中性")

    # 昨天5维度投票
    prev_dirs = [p_macd, p_rsi, p_stoch, p_adx, p_delta]
    prev_long = sum(1 for d in prev_dirs if "偏多" in d)
    prev_short = sum(1 for d in prev_dirs if "偏空" in d)
    prev_bias = "偏多" if prev_long > prev_short else ("偏空" if prev_short > prev_long else "中性")
    prev_ok = prev_long >= 3 or prev_short >= 3

    # 昨日状态
    if prev_bias == "偏多" and prev_ok:
        prev_state = "做多"
    elif prev_bias == "偏空" and prev_ok:
        prev_state = "做空"
    else:
        prev_state = "观望"

    results["prev"] = {
        "bias": prev_bias,
        "blocked": not prev_ok,
        "action": prev_state,
    }

    results["verdict"] = run_decision_tree(results)


        # AMPE 自适应市场压力引擎
    results["gpz"] = compute_gpz(close, high, low)
    results["ampe"] = compute_ampe(close, high, low, volume)

    # 日期标签（用于前端图表）
    if "trade_date" in df.columns:
        dates = df["trade_date"].values[::-1].tolist()
        results["dates"] = [str(d) for d in dates]

    # 最新日期和价格
    results["latest_price"] = round(float(close[-1]), 2)
    results["latest_date"] = str(df.iloc[0]["trade_date"]) if "trade_date" in df.columns else ""

    return _convert_numpy({"code": code, "signals": results})


def _convert_numpy(obj):
    if isinstance(obj, dict):
        return {k: _convert_numpy(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_convert_numpy(v) for v in obj]
    if isinstance(obj, np.integer):
        return int(obj)
    v = float(obj) if isinstance(obj, (np.floating, float)) else None
    if v is not None:
        return 0 if v != v else v
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return obj
