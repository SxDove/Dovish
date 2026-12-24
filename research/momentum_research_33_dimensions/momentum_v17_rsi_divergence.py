#!/usr/bin/env python3
"""
动量质量研究 v17: RSI背离检测
假设：无顶背离的动量更可靠（价格新高但RSI未新高为顶背离）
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

def calculate_rsi(prices, period=14):
    """计算RSI"""
    deltas = np.diff(prices)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    
    avg_gain = np.mean(gains[-period:])
    avg_loss = np.mean(losses[-period:])
    
    if avg_loss == 0:
        return 100
    
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi

def check_bearish_divergence(prices, rsi_values):
    """检测顶背离：价格新高但RSI未新高"""
    if len(prices) < 10 or len(rsi_values) < 10:
        return False
    
    # 最近5天价格新高
    recent_price_high = np.max(prices[-5:])
    previous_price_high = np.max(prices[-10:-5])
    
    # 对应RSI
    recent_rsi_high = np.max(rsi_values[-5:])
    previous_rsi_high = np.max(rsi_values[-10:-5])
    
    # 顶背离：价格新高但RSI未新高
    if recent_price_high > previous_price_high and recent_rsi_high < previous_rsi_high:
        return True
    
    return False

def get_momentum_metrics(stock, context):
    try:
        prices = attribute_history(stock, 30, '1d', ['close'], skip_paused=True)
        if len(prices) < 25:
            return None
        
        closes = prices['close'].values
        
        # 基础动量（用最近25天）
        log_prices = np.log(closes[-25:])
        x = np.arange(len(log_prices))
        slope, intercept, r_value, p_value, std_err = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 计算RSI序列
        rsi_values = []
        for i in range(14, len(closes)):
            rsi = calculate_rsi(closes[:i+1])
            rsi_values.append(rsi)
        
        # 检测顶背离
        has_divergence = check_bearish_divergence(closes, np.array(rsi_values))
        
        # 背离因子：无背离加分，有背离减分
        if has_divergence:
            divergence_factor = 0.7  # 有顶背离，减分
        else:
            divergence_factor = 1.15  # 无背离，加分
        
        divergence_score = standard_score * divergence_factor
        
        return {
            'score': divergence_score,
            'standard_score': standard_score,
            'divergence_factor': divergence_factor,
            'has_divergence': has_divergence,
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
