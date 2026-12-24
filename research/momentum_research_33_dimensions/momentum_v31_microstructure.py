#!/usr/bin/env python3
"""
动量质量研究 v31: 市场微观结构择时
使用成交量分布、流动性等指标进行择时，而非简单波动率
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

def get_microstructure_signal(context):
    """
    市场微观结构择时信号
    基于ETF的成交量分布、流动性变化等
    """
    try:
        # 使用沪深300作为市场代理
        index_data = attribute_history('000300.XSHG', 20, '1d', ['close', 'volume', 'high', 'low'], skip_paused=True)
        if len(index_data) < 20:
            return 1.0

        closes = index_data['close'].values
        volumes = index_data['volume'].values
        highs = index_data['high'].values
        lows = index_data['low'].values

        # 1. 成交量趋势（放量上涨还是缩量上涨）
        price_change = (closes[-1] - closes[-5]) / closes[-5]
        volume_change = np.mean(volumes[-5:]) / np.mean(volumes[-10:-5]) - 1

        # 放量上涨 = 健康，缩量上涨 = 可能回调
        volume_score = 0
        if price_change > 0 and volume_change > 0.1:
            volume_score = 1  # 放量上涨，健康
        elif price_change > 0 and volume_change < -0.1:
            volume_score = -1  # 缩量上涨，警惕

        # 2. 价格波动率（日内振幅）
        daily_ranges = (highs - lows) / closes
        avg_range = np.mean(daily_ranges[-5:])
        range_change = avg_range / np.mean(daily_ranges[-10:-5]) - 1

        # 波动率扩大但价格不涨 = 变盘信号
        range_score = 0
        if range_change > 0.2 and price_change < 0.02:
            range_score = -1  # 波动扩大但价格 stagnant，可能下跌
        elif range_change < -0.1 and price_change > 0:
            range_score = 1  # 波动收缩且价格上涨，趋势稳定

        # 3. 价格位置（相对于近期高低点）
        recent_high = np.max(highs[-20:])
        recent_low = np.min(lows[-20:])
        price_position = (closes[-1] - recent_low) / (recent_high - recent_low) if (recent_high - recent_low) > 0 else 0.5

        position_score = 0
        if price_position > 0.9:
            position_score = -1  # 接近高点，谨慎
        elif price_position < 0.1:
            position_score = 1  # 接近低点，机会

        # 综合信号
        total_score = volume_score + range_score + position_score

        if total_score >= 2:
            return 1.2  # 强烈看多，加仓
        elif total_score >= 0:
            return 1.0  # 中性，标准仓位
        elif total_score >= -2:
            return 0.7  # 谨慎，减仓
        else:
            return 0.4  # 看空，大幅减仓

    except:
        return 1.0

def get_ma_arrangement_factor(prices):
    """均线排列因子（v13核心）"""
    closes = prices['close'].values
    ma5 = np.mean(closes[-5:])
    ma10 = np.mean(closes[-10:])
    ma20 = np.mean(closes[-20:])

    if len(closes) >= 60:
        ma60 = np.mean(closes[-60:])
        if ma5 > ma10 > ma20 > ma60:
            return 1.5
        elif ma5 > ma10 > ma20:
            return 1.3
        elif ma5 > ma10:
            return 1.1
        else:
            return 0.8
    else:
        if ma5 > ma10 > ma20:
            return 1.3
        elif ma5 > ma10:
            return 1.1
        else:
            return 0.8

def get_momentum_metrics(stock, context):
    try:
        prices = attribute_history(stock, 65, '1d', ['close'], skip_paused=True)
        if len(prices) < 20:
            return None

        log_prices = np.log(prices['close'].values[-20:])
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared

        ma_factor = get_ma_arrangement_factor(prices)

        return {
            'score': standard_score * ma_factor,
            'standard_score': standard_score,
            'ma_factor': ma_factor,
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
    position_ratio = get_microstructure_signal(context)

    for stock in list(context.portfolio.positions.keys()):
        if stock not in target_stocks:
            order_target_value(stock, 0)

    if target_stocks:
        target_value = context.portfolio.total_value * position_ratio / len(target_stocks)
        for stock in target_stocks:
            if stock not in context.portfolio.positions:
                order_target_value(stock, target_value)
