#!/usr/bin/env python3
"""
动量质量研究 v20: 跳空动量
假设：跳空高开的动量更强（情绪高涨）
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

def get_momentum_metrics(stock, context):
    try:
        prices = attribute_history(stock, 25, '1d', ['close', 'open', 'high', 'low'], skip_paused=True)
        if len(prices) < 20:
            return None
        
        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 计算跳空因子
        opens = prices['open'].values
        closes = prices['close'].values
        prev_closes = np.roll(closes, 1)
        prev_closes[0] = opens[0]  # 第一天没有昨收
        
        # 跳空幅度
        gaps = (opens - prev_closes) / prev_closes
        recent_gaps = gaps[-5:]  # 近5日跳空
        avg_gap = np.mean(recent_gaps)
        
        # 跳空因子：适度跳空加分，过度跳空减分（可能回补）
        if 0.005 <= avg_gap <= 0.02:  # 0.5%-2%跳空
            gap_factor = 1.2
        elif 0.02 < avg_gap <= 0.05:  # 2%-5%跳空
            gap_factor = 1.1
        elif avg_gap > 0.05:  # >5%跳空（可能过度）
            gap_factor = 0.9
        elif avg_gap < -0.01:  # 负跳空
            gap_factor = 0.8
        else:
            gap_factor = 1.0
        
        return {
            'score': standard_score * gap_factor,
            'standard_score': standard_score,
            'gap_factor': gap_factor,
            'avg_gap': avg_gap,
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
