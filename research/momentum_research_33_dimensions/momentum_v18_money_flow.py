#!/usr/bin/env python3
"""
动量质量研究 v18: 大单资金流向
假设：大单净流入代表机构看好，动量质量更高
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
        prices = attribute_history(stock, 25, '1d', ['close', 'money'], skip_paused=True)
        if len(prices) < 20:
            return None
        
        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 资金流向因子：近期资金流入为正加分
        money_flow = prices['money'].values
        recent_flow = np.sum(money_flow[-5:])  # 近5日资金流向
        avg_flow = np.mean(money_flow[:-5]) * 5 if len(money_flow) > 5 else 1
        
        if avg_flow > 0:
            flow_ratio = recent_flow / avg_flow
            if flow_ratio > 1.2:
                flow_factor = 1.2  # 资金大幅流入
            elif flow_ratio > 0.8:
                flow_factor = 1.05  # 资金正常流入
            else:
                flow_factor = 0.85  # 资金流出
        else:
            flow_factor = 1.0
        
        return {
            'score': standard_score * flow_factor,
            'standard_score': standard_score,
            'flow_factor': flow_factor,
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
