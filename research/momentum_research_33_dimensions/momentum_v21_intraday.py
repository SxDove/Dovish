#!/usr/bin/env python3
"""
动量质量研究 v21: 日内动量结构
假设：早盘强势的ETF全天表现更好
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
        # 获取日线数据
        prices = attribute_history(stock, 25, '1d', ['close', 'open', 'high', 'low'], skip_paused=True)
        if len(prices) < 20:
            return None
        
        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 日内结构因子
        opens = prices['open'].values
        closes = prices['close'].values
        highs = prices['high'].values
        lows = prices['low'].values
        
        # 计算日内强度：收盘价相对于开盘价的强弱
        intraday_strength = (closes - opens) / (highs - lows + 0.001)
        recent_strength = np.mean(intraday_strength[-5:])
        
        # 日内强度因子
        if recent_strength > 0.6:  # 收盘接近高点
            intraday_factor = 1.2
        elif recent_strength > 0.4:  # 收盘在中上部
            intraday_factor = 1.1
        elif recent_strength > 0.2:  # 收盘在中下部
            intraday_factor = 0.9
        else:  # 收盘接近低点
            intraday_factor = 0.8
        
        return {
            'score': standard_score * intraday_factor,
            'standard_score': standard_score,
            'intraday_factor': intraday_factor,
            'recent_strength': recent_strength,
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
