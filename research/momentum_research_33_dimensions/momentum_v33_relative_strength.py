#!/usr/bin/env python3
"""
动量质量研究 v33: 相对强弱改善策略
不选绝对最强的ETF，而是选相对强弱正在改善的ETF
假设：相对强弱改善的ETF后续表现更好（动量延续）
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

def get_relative_strength_improvement(stock, context):
    """
    计算相对强弱改善度
    比较当前相对强弱 vs 过去相对强弱
    """
    try:
        # 获取ETF和基准的数据
        stock_data = attribute_history(stock, 40, '1d', ['close'], skip_paused=True)
        benchmark_data = attribute_history('000300.XSHG', 40, '1d', ['close'], skip_paused=True)
        
        if len(stock_data) < 30 or len(benchmark_data) < 30:
            return 0
        
        stock_closes = stock_data['close'].values
        benchmark_closes = benchmark_data['close'].values
        
        # 计算当前相对强弱（近10日）
        stock_ret_10 = (stock_closes[-1] - stock_closes[-10]) / stock_closes[-10]
        bench_ret_10 = (benchmark_closes[-1] - benchmark_closes[-10]) / benchmark_closes[-10]
        current_rs = stock_ret_10 - bench_ret_10
        
        # 计算过去相对强弱（10-20日）
        stock_ret_prev = (stock_closes[-10] - stock_closes[-20]) / stock_closes[-20]
        bench_ret_prev = (benchmark_closes[-10] - benchmark_closes[-20]) / benchmark_closes[-20]
        prev_rs = stock_ret_prev - bench_ret_prev
        
        # 相对强弱改善度
        rs_improvement = current_rs - prev_rs
        
        return rs_improvement
    except:
        return 0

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
        
        # 相对强弱改善度
        rs_improvement = get_relative_strength_improvement(stock, context)
        
        # 相对强弱改善因子
        if rs_improvement > 0.05:
            rs_factor = 1.25  # 显著改善
        elif rs_improvement > 0.02:
            rs_factor = 1.15  # 中度改善
        elif rs_improvement > 0:
            rs_factor = 1.05  # 轻微改善
        elif rs_improvement > -0.02:
            rs_factor = 0.95  # 轻微恶化
        else:
            rs_factor = 0.85  # 显著恶化
        
        return {
            'score': standard_score * rs_factor,
            'standard_score': standard_score,
            'rs_factor': rs_factor,
            'rs_improvement': rs_improvement,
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
