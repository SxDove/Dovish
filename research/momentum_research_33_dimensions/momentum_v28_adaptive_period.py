#!/usr/bin/env python3
"""
动量质量研究 v28: 自适应动量周期
假设：根据市场状态动态调整动量计算周期，能更好捕捉趋势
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

def get_adaptive_period(context):
    """根据市场趋势强度自适应调整动量周期"""
    try:
        index_data = attribute_history('000300.XSHG', 120, '1d', ['close'], skip_paused=True)
        if len(index_data) < 60:
            return 20  # 默认周期

        closes = index_data['close'].values

        # 计算不同周期的趋势一致性
        returns_5 = (closes[-1] - closes[-5]) / closes[-5]
        returns_10 = (closes[-1] - closes[-10]) / closes[-10]
        returns_20 = (closes[-1] - closes[-20]) / closes[-20]
        returns_60 = (closes[-1] - closes[-60]) / closes[-60]

        # 趋势一致性：短期和中期趋势同向
        trend_consistency = 0
        if returns_5 > 0 and returns_10 > 0:
            trend_consistency += 1
        if returns_10 > 0 and returns_20 > 0:
            trend_consistency += 1
        if returns_20 > 0 and returns_60 > 0:
            trend_consistency += 1

        # 根据趋势一致性选择周期
        if trend_consistency >= 2:
            # 强趋势，使用较长周期
            return 30
        elif trend_consistency == 1:
            # 中等趋势，使用标准周期
            return 20
        else:
            # 弱趋势/震荡，使用较短周期
            return 10
    except:
        return 20

def get_momentum_metrics(stock, context):
    try:
        # 获取自适应周期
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

        combined_factor = ma_factor * intraday_factor * gap_factor

        return {
            'score': standard_score * combined_factor,
            'standard_score': standard_score,
            'combined_factor': combined_factor,
            'momentum_period': momentum_period,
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

    for stock in list(context.portfolio.positions.keys()):
        if stock not in target_stocks:
            order_target_value(stock, 0)

    if target_stocks:
        cash_per_stock = context.portfolio.available_cash / len(target_stocks)
        for stock in target_stocks:
            if stock not in context.portfolio.positions:
                order_value(stock, cash_per_stock)
