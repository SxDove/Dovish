#!/usr/bin/env python3
"""
动量质量研究 v30: 均线排列 + 均值回归过滤
基于v13（均线排列119.97%）添加均值回归过滤，目标突破130%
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

def get_ma_arrangement_factor(prices):
    """
    v13核心逻辑：多均线多头排列
    5/10/20/60日均线多头排列时给予最高评分
    """
    closes = prices['close'].values
    
    # 计算多周期均线
    ma5 = np.mean(closes[-5:])
    ma10 = np.mean(closes[-10:])
    ma20 = np.mean(closes[-20:])
    
    # 需要60日数据
    if len(closes) >= 60:
        ma60 = np.mean(closes[-60:])
        
        # 多头排列：5>10>20>60
        if ma5 > ma10 > ma20 > ma60:
            return 1.5  # 完美多头排列
        elif ma5 > ma10 > ma20:
            return 1.3  # 短期多头排列
        elif ma5 > ma10:
            return 1.1  # 初步多头排列
        elif ma5 < ma10 < ma20 < ma60:
            return 0.5  # 空头排列
        else:
            return 0.8  # 震荡
    else:
        # 数据不足，简化判断
        if ma5 > ma10 > ma20:
            return 1.3
        elif ma5 > ma10:
            return 1.1
        else:
            return 0.8

def get_mean_reversion_filter(stock, context):
    """
    均值回归过滤：避免过度追涨
    使用RSI和布林带识别超买
    """
    try:
        # 获取更长历史数据
        prices = attribute_history(stock, 80, '1d', ['close', 'high', 'low'], skip_paused=True)
        if len(prices) < 60:
            return 1.0  # 数据不足，不过滤
        
        closes = prices['close'].values
        highs = prices['high'].values
        lows = prices['low'].values
        
        # 计算RSI(14)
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
        
        # 计算布林带(20,2)
        ma20 = np.mean(closes[-20:])
        std20 = np.std(closes[-20:])
        upper_band = ma20 + 2 * std20
        lower_band = ma20 - 2 * std20
        current_price = closes[-1]
        
        # 计算%b指标（价格在布林带中的位置）
        percent_b = (current_price - lower_band) / (upper_band - lower_band) if (upper_band - lower_band) != 0 else 0.5
        
        # 综合判断超买程度
        overbought_score = 0
        
        # RSI超买
        if rsi > 80:
            overbought_score += 2
        elif rsi > 70:
            overbought_score += 1
        
        # 布林带超买
        if percent_b > 0.95:
            overbought_score += 2
        elif percent_b > 0.85:
            overbought_score += 1
        
        # 价格偏离度（相对于20日均线）
        deviation = (current_price - ma20) / ma20
        if deviation > 0.15:
            overbought_score += 1
        
        # 返回过滤因子
        if overbought_score >= 4:
            return 0.6  # 严重超买，大幅降权
        elif overbought_score >= 2:
            return 0.8  # 中度超买，适度降权
        elif overbought_score >= 1:
            return 0.9  # 轻度超买，轻微降权
        else:
            return 1.0  # 正常，不降权
            
    except:
        return 1.0

def get_momentum_metrics(stock, context):
    try:
        prices = attribute_history(stock, 65, '1d', ['close'], skip_paused=True)
        if len(prices) < 20:
            return None
        
        # 基础动量计算（使用20日）
        log_prices = np.log(prices['close'].values[-20:])
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 均线排列因子（v13核心）
        ma_factor = get_ma_arrangement_factor(prices)
        
        # 均值回归过滤（v27核心）
        reversion_factor = get_mean_reversion_filter(stock, context)
        
        # 组合因子
        combined_factor = ma_factor * reversion_factor
        
        return {
            'score': standard_score * combined_factor,
            'standard_score': standard_score,
            'ma_factor': ma_factor,
            'reversion_factor': reversion_factor,
            'combined_factor': combined_factor,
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
