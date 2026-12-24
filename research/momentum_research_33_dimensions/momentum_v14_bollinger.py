#!/usr/bin/env python3
"""
动量质量研究 v14: 布林带位置
假设：突破布林带上轨的动量更强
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
        
        # 布林带计算
        ma20 = np.mean(closes)
        std20 = np.std(closes)
        upper_band = ma20 + 2 * std20
        lower_band = ma20 - 2 * std20
        
        current_price = closes[-1]
        
        # 布林带位置因子
        if current_price > upper_band:
            bb_factor = 1.25  # 突破上轨
        elif current_price > ma20:
            bb_factor = 1.1  # 上轨和中轨之间
        elif current_price > lower_band:
            bb_factor = 0.9  # 中轨和下轨之间
        else:
            bb_factor = 0.6  # 跌破下轨
        
        bb_score = standard_score * bb_factor
        
        return {
            'score': bb_score,
            'standard_score': standard_score,
            'bb_factor': bb_factor,
            'current_price': current_price,
            'upper_band': upper_band,
            'lower_band': lower_band,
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
