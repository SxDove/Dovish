#!/usr/bin/env python3
"""
动量质量研究 v19: 换手率质量
假设：换手率稳定（非异常放量）的动量更可靠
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
        prices = attribute_history(stock, 25, '1d', ['close', 'volume'], skip_paused=True)
        if len(prices) < 20:
            return None
        
        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 换手率稳定性因子
        volume = prices['volume'].values
        turnover_stability = np.std(volume) / np.mean(volume) if np.mean(volume) > 0 else 1
        
        # 变异系数越低（换手率越稳定），因子越高
        if turnover_stability < 0.3:
            turnover_factor = 1.2  # 非常稳定
        elif turnover_stability < 0.5:
            turnover_factor = 1.1  # 稳定
        elif turnover_stability < 0.8:
            turnover_factor = 1.0  # 正常
        else:
            turnover_factor = 0.8  # 不稳定
        
        return {
            'score': standard_score * turnover_factor,
            'standard_score': standard_score,
            'turnover_factor': turnover_factor,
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
