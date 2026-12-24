#!/usr/bin/env python3
"""
动量质量研究 v32: 跨市场动量传导
利用A股-港股-美股的联动效应，当外围市场强势时，A股相关ETF更可能跟随上涨
"""
import numpy as np
from scipy import stats

ETF_POOL = [
    '512690.XSHG', '159992.XSHE', '159995.XSHE',
    '515030.XSHG', '512660.XSHG', '518880.XSHG'
]

# 跨境ETF作为外围市场代理
CROSS_MARKET_ETF = {
    '513100.XSHG': '纳斯达克100',  # 美股科技
    '513300.XSHG': '纳斯达克指数',  # 美股
    '510900.XSHG': '恒生H股',  # 港股
    '159920.XSHE': '恒生ETF',  # 港股
}

def initialize(context):
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    g.etf_pool = ETF_POOL
    g.cross_market_etf = CROSS_MARKET_ETF
    g.hold_num = 2
    run_daily(trade, time='9:40')

def get_cross_market_momentum(context):
    """
    计算跨境ETF的动量，作为外围市场情绪指标
    """
    total_score = 0
    valid_count = 0
    
    for etf_code in g.cross_market_etf.keys():
        try:
            prices = attribute_history(etf_code, 20, '1d', ['close'], skip_paused=True)
            if len(prices) < 15:
                continue
            
            closes = prices['close'].values
            # 计算5日和10日收益率
            ret_5 = (closes[-1] - closes[-5]) / closes[-5]
            ret_10 = (closes[-1] - closes[-10]) / closes[-10]
            
            # 综合得分
            score = ret_5 * 0.6 + ret_10 * 0.4
            total_score += score
            valid_count += 1
        except:
            continue
    
    if valid_count == 0:
        return 0
    
    avg_score = total_score / valid_count
    return avg_score

def get_momentum_metrics(stock, context, cross_market_score):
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
        
        # 跨境动量因子
        if cross_market_score > 0.05:
            cross_factor = 1.2  # 外围强势，加分
        elif cross_market_score > 0:
            cross_factor = 1.1
        elif cross_market_score > -0.05:
            cross_factor = 0.9
        else:
            cross_factor = 0.8  # 外围弱势，降权
        
        return {
            'score': standard_score * cross_factor,
            'standard_score': standard_score,
            'cross_factor': cross_factor,
            'cross_market_score': cross_market_score,
            'annual_return': annual_return,
            'r_squared': r_squared
        }
    except:
        return None

def get_target_stocks(context):
    cross_market_score = get_cross_market_momentum(context)
    
    scores = []
    for stock in g.etf_pool:
        metrics = get_momentum_metrics(stock, context, cross_market_score)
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
