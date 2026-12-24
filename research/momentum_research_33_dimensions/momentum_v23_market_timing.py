#!/usr/bin/env python3
"""
动量质量研究 v23: 大盘择时+动量策略
假设：添加大盘择时可以避开熊市，提升整体收益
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

def get_market_signal(context):
    """大盘择时信号"""
    try:
        # 获取沪深300指数
        index_data = attribute_history('000300.XSHG', 60, '1d', ['close'], skip_paused=True)
        if len(index_data) < 60:
            return 1.0  # 默认满仓
        
        closes = index_data['close'].values
        
        # 计算大盘均线
        ma20 = np.mean(closes[-20:])
        ma60 = np.mean(closes[-60:])
        
        # 计算大盘动量
        momentum_20 = (closes[-1] - closes[-20]) / closes[-20]
        
        # 择时信号
        if ma20 > ma60 and momentum_20 > 0.02:
            return 1.0  # 牛市，满仓
        elif ma20 > ma60 and momentum_20 > -0.05:
            return 0.7  # 震荡，70%仓位
        elif ma20 < ma60 and momentum_20 < -0.05:
            return 0.0  # 熊市，空仓
        else:
            return 0.5  # 其他情况，50%仓位
    except:
        return 1.0

def get_momentum_metrics(stock, context):
    try:
        prices = attribute_history(stock, 25, '1d', ['close'], skip_paused=True)
        if len(prices) < 20:
            return None
        
        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        return {
            'score': standard_score,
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
    # 获取大盘择时信号
    position_ratio = get_market_signal(context)
    
    target_stocks = get_target_stocks(context)
    
    # 清仓不在目标列表的股票
    for stock in list(context.portfolio.positions.keys()):
        if stock not in target_stocks:
            order_target_value(stock, 0)
    
    # 根据择时信号调整仓位
    if position_ratio > 0 and target_stocks:
        total_value = context.portfolio.total_value * position_ratio
        cash_per_stock = (total_value - context.portfolio.positions_value) / len(target_stocks)
        for stock in target_stocks:
            if stock not in context.portfolio.positions:
                order_value(stock, cash_per_stock)
    else:
        # 空仓信号，卖出所有持仓
        for stock in list(context.portfolio.positions.keys()):
            order_target_value(stock, 0)
