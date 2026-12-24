#!/usr/bin/env python3
"""
动量质量研究 v29: 终极综合版
结合v22多因子 + v26波动率调整 + v27均值回归过滤 + v28自适应周期
目标：突破120%收益
"""
import numpy as np
from scipy import stats

ETF_POOL = [
    '512690.XSHG', '159992.XSHE', '159995.XSHE',
    '515030.XSHG', '512660.XSHG', '518880.XSHG'
]

def initialize(context):
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    g.etf_pool = ETF_POOL
    g.hold_num = 2
    run_daily(trade, time='9:40')

def get_volatility_adjustment(context):
    """根据市场波动率调整仓位"""
    try:
        index_data = attribute_history('000300.XSHG', 60, '1d', ['close'], skip_paused=True)
        if len(index_data) < 20:
            return 1.0

        closes = index_data['close'].values
        returns = np.diff(closes) / closes[:-1]
        volatility = np.std(returns) * np.sqrt(252)

        if volatility < 0.15:
            return 1.2
        elif volatility < 0.20:
            return 1.0
        elif volatility < 0.25:
            return 0.8
        else:
            return 0.6
    except:
        return 1.0

def get_adaptive_period(context):
    """根据市场趋势强度自适应调整动量周期"""
    try:
        index_data = attribute_history('000300.XSHG', 120, '1d', ['close'], skip_paused=True)
        if len(index_data) < 60:
            return 20

        closes = index_data['close'].values
        returns_5 = (closes[-1] - closes[-5]) / closes[-5]
        returns_10 = (closes[-1] - closes[-10]) / closes[-10]
        returns_20 = (closes[-1] - closes[-20]) / closes[-20]
        returns_60 = (closes[-1] - closes[-60]) / closes[-60]

        trend_consistency = 0
        if returns_5 > 0 and returns_10 > 0:
            trend_consistency += 1
        if returns_10 > 0 and returns_20 > 0:
            trend_consistency += 1
        if returns_20 > 0 and returns_60 > 0:
            trend_consistency += 1

        if trend_consistency >= 2:
            return 30
        elif trend_consistency == 1:
            return 20
        else:
            return 10
    except:
        return 20

def get_overbought_signal(stock, context):
    """识别超买信号"""
    try:
        prices = attribute_history(stock, 60, '1d', ['close'], skip_paused=True)
        if len(prices) < 60:
            return False

        closes = prices['close'].values
        deltas = np.diff(closes)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        avg_gain = np.mean(gains[-14:])
        avg_loss = np.mean(losses[-14:])
        if avg_loss == 0:
            rsi = 100
        else:
            rs = avg_gain / avg_loss
            rsi = 100 - (100 / (1 + rs))

        ma20 = np.mean(closes[-20:])
        std20 = np.std(closes[-20:])
        upper_band = ma20 + 2 * std20
        current_price = closes[-1]

        if rsi > 70 or current_price > upper_band:
            return True
        return False
    except:
        return False

def get_momentum_metrics(stock, context):
    try:
        momentum_period = get_adaptive_period(context)
        lookback = momentum_period + 5

        prices = attribute_history(stock, lookback, '1d', ['close', 'open', 'high', 'low'], skip_paused=True)
        if len(prices) < momentum_period:
            return None

        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared

        # 均值回归过滤
        is_overbought = get_overbought_signal(stock, context)
        overbought_factor = 0.7 if is_overbought else 1.0

        # 因子1: 均线排列
        closes = prices['close'].values
        ma5 = np.mean(closes[-5:])
        ma10 = np.mean(closes[-10:])
        ma20 = np.mean(closes[-20:])
        ma_factor = 1.0
        if ma5 > ma10 > ma20:
            ma_factor = 1.3
        elif ma5 > ma10:
            ma_factor = 1.1
        elif ma5 < ma10 < ma20:
            ma_factor = 0.7

        # 因子2: 日内结构
        opens = prices['open'].values
        highs = prices['high'].values
        lows = prices['low'].values
        intraday_strength = (closes - opens) / (highs - lows + 0.001)
        recent_strength = np.mean(intraday_strength[-5:])
        if recent_strength > 0.6:
            intraday_factor = 1.25
        elif recent_strength > 0.4:
            intraday_factor = 1.1
        elif recent_strength > 0.2:
            intraday_factor = 0.9
        else:
            intraday_factor = 0.75

        # 因子3: 跳空动量
        prev_closes = np.roll(closes, 1)
        prev_closes[0] = opens[0]
        gaps = (opens - prev_closes) / prev_closes
        avg_gap = np.mean(gaps[-5:])
        if 0.005 <= avg_gap <= 0.02:
            gap_factor = 1.2
        elif 0.02 < avg_gap <= 0.05:
            gap_factor = 1.1
        elif avg_gap > 0.05:
            gap_factor = 0.9
        elif avg_gap < -0.01:
            gap_factor = 0.8
        else:
            gap_factor = 1.0

        combined_factor = ma_factor * intraday_factor * gap_factor * overbought_factor

        return {
            'score': standard_score * combined_factor,
            'standard_score': standard_score,
            'combined_factor': combined_factor,
            'momentum_period': momentum_period,
            'is_overbought': is_overbought,
            'annual_return': annual_return,
            'r_squared': r_squared
        }
    except:
        return None

def get_target_stocks(context):
    scores = []
    for stock in g.etf_pool:
        metrics = get_momentum_metrics(stock, context)
        if metrics and metrics['score'] > 0:
            scores.append((stock, metrics['score'], metrics))

    scores.sort(key=lambda x: x[1], reverse=True)
    return [s[0] for s in scores[:g.hold_num]]

def trade(context):
    target_stocks = get_target_stocks(context)
    vol_adjustment = get_volatility_adjustment(context)

    for stock in list(context.portfolio.positions.keys()):
        if stock not in target_stocks:
            order_target_value(stock, 0)

    if target_stocks:
        target_value = context.portfolio.total_value * vol_adjustment / len(target_stocks)
        for stock in target_stocks:
            if stock not in context.portfolio.positions:
                order_target_value(stock, target_value)
