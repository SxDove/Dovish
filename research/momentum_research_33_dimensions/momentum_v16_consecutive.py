#!/usr/bin/env python3
"""
动量质量研究 v16: 动量持续性（连续上涨天数）
假设：连续上涨天数越长的动量越可靠
"""
import numpy as np
from scipy import stats

ETF_POOL = [
    '512690.XSHG', '159992.XSHE', '159647.XSHE', '515030.XSHG', '159889.XSHE',
    '159863.XSHE', '515880.XSHG', '159819.XSHE', '512720.XSHG', '513130.XSHG',
    '512660.XSHG', '512400.XSHG', '159995.XSHE', '515050.XSHG', '159985.XSHE',
    '513360.XSHG', '518880.XSHG', '513100.XSHG', '513500.XSHG', '510300.XSHG',
    '159915.XSHE', '510500.XSHG', '511260.XSHG',
]

def initialize(context):
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    set_option('avoid_future_data', True)
    log.set_level('order', 'error')
    
    g.etf_pool = ETF_POOL
    g.m_days = 25
    g.hold_num = 2
    
    run_daily(trade, time='9:40')

def get_consecutive_days(prices):
    """计算连续上涨天数"""
    returns = np.diff(prices) / prices[:-1]
    consecutive = 0
    for r in reversed(returns):
        if r > 0:
            consecutive += 1
        else:
            break
    return consecutive

def get_momentum_metrics(stock, context):
    try:
        prices = attribute_history(stock, g.m_days, '1d', ['close'], skip_paused=True)
        if len(prices) < g.m_days * 0.8:
            return None
        
        closes = prices['close'].values
        
        # 基础动量
        log_prices = np.log(closes)
        x = np.arange(len(log_prices))
        slope, intercept, r_value, p_value, std_err = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 连续上涨天数
        consecutive_up = get_consecutive_days(closes)
        
        # 持续性因子：连续上涨天数越多越可靠
        if consecutive_up >= 5:
            persistence_factor = 1.25
        elif consecutive_up >= 3:
            persistence_factor = 1.15
        elif consecutive_up >= 1:
            persistence_factor = 1.05
        else:
            persistence_factor = 0.9  # 最近下跌
        
        persistence_score = standard_score * persistence_factor
        
        return {
            'score': persistence_score,
            'standard_score': standard_score,
            'persistence_factor': persistence_factor,
            'consecutive_up': consecutive_up,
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
