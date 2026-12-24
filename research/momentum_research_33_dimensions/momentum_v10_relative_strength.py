#!/usr/bin/env python3
"""
动量质量研究 v10: 相对强度
假设：跑赢市场的动量更强，收益更高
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

def get_market_return(context):
    """获取基准指数收益"""
    try:
        benchmark_prices = attribute_history('000300.XSHG', g.m_days, '1d', ['close'])
        if len(benchmark_prices) < g.m_days * 0.8:
            return 0
        market_return = (benchmark_prices['close'][-1] / benchmark_prices['close'][0]) - 1
        return market_return
    except:
        return 0

def get_momentum_metrics(stock, context):
    try:
        prices = attribute_history(stock, g.m_days, '1d', ['close'], skip_paused=True)
        if len(prices) < g.m_days * 0.8:
            return None
        
        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        
        slope, intercept, r_value, p_value, std_err = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 相对强度：ETF收益 - 市场收益
        market_return = get_market_return(context)
        stock_return = (prices['close'][-1] / prices['close'][0]) - 1
        relative_strength = stock_return - market_return
        
        # 相对强度因子：跑赢市场加分，跑输减分
        rs_factor = 1 + relative_strength * 2  # 放大相对强度影响
        rs_factor = max(rs_factor, 0.5)  # 最低0.5
        
        rs_score = standard_score * rs_factor
        
        return {
            'score': rs_score,
            'standard_score': standard_score,
            'rs_factor': rs_factor,
            'relative_strength': relative_strength,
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
