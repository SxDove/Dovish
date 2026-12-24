#!/usr/bin/env python3
"""
动量质量研究 v11: 夏普动量（风险调整后动量）
假设：风险调整后的动量更可靠，收益更高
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
        
        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        
        slope, intercept, r_value, p_value, std_err = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        
        # 计算波动率
        daily_returns = np.diff(prices['close'].values) / prices['close'].values[:-1]
        volatility = np.std(daily_returns) * np.sqrt(252)  # 年化波动率
        
        # 夏普动量：收益/波动率 × R²
        if volatility > 0:
            sharpe_momentum = (annual_return / volatility) * r_squared
        else:
            sharpe_momentum = 0
        
        return {
            'score': sharpe_momentum,
            'standard_score': annual_return * r_squared,
            'sharpe_momentum': sharpe_momentum,
            'annual_return': annual_return,
            'volatility': volatility,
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
