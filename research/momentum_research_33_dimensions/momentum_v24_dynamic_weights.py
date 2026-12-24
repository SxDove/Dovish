#!/usr/bin/env python3
"""
动量质量研究 v24: 动态权重调整
假设：根据市场环境动态调整因子权重能获得更高收益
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

def get_market_regime(context):
    """判断市场环境"""
    try:
        index_data = attribute_history('000300.XSHG', 60, '1d', ['close', 'high', 'low'], skip_paused=True)
        if len(index_data) < 60:
            return 'neutral'
        
        closes = index_data['close'].values
        highs = index_data['high'].values
        lows = index_data['low'].values
        
        # 计算波动率
        returns = np.diff(closes) / closes[:-1]
        volatility = np.std(returns) * np.sqrt(252)
        
        # 计算趋势
        ma20 = np.mean(closes[-20:])
        ma60 = np.mean(closes[-60:])
        
        if ma20 > ma60 and volatility < 0.2:
            return 'trending'  # 趋势市
        elif volatility > 0.25:
            return 'volatile'  # 高波动市
        else:
            return 'neutral'  # 震荡市
    except:
        return 'neutral'

def get_momentum_metrics(stock, context, market_regime):
    try:
        prices = attribute_history(stock, 25, '1d', ['close', 'open', 'high', 'low'], skip_paused=True)
        if len(prices) < 20:
            return None
        
        log_prices = np.log(prices['close'].values)
        x = np.arange(len(log_prices))
        slope, _, r_value, _, _ = stats.linregress(x, log_prices)
        annual_return = (np.exp(slope) ** 250) - 1
        r_squared = r_value ** 2
        standard_score = annual_return * r_squared
        
        # 根据市场环境动态调整权重
        if market_regime == 'trending':
            # 趋势市：重视均线排列和动量
            ma_weight, intraday_weight, gap_weight = 0.5, 0.25, 0.25
        elif market_regime == 'volatile':
            # 高波动市：重视日内结构和跳空
            ma_weight, intraday_weight, gap_weight = 0.2, 0.4, 0.4
        else:
            # 震荡市：均衡权重
            ma_weight, intraday_weight, gap_weight = 0.33, 0.33, 0.34
        
        # 因子1: 均线排列
        closes = prices['close'].values
        ma5 = np.mean(closes[-5:])
        ma10 = np.mean(closes[-10:])
        ma20 = np.mean(closes[-20:])
        if ma5 > ma10 > ma20:
            ma_factor = 1.3
        elif ma5 > ma10:
            ma_factor = 1.1
        elif ma5 < ma10 < ma20:
            ma_factor = 0.7
        else:
            ma_factor = 1.0
        
        # 因子2: 日内结构
        opens = prices['open'].values
        highs = prices['high'].values
        lows = prices['low'].values
        intraday_strength = (closes - opens) / (highs - lows + 0.001)
        recent_strength = np.mean(intraday_strength[-5:])
        if recent_strength > 0.6:
            intraday_factor = 1.25
        elif recent_strength > 0.4:
            intraday_factor = 1.1
        elif recent_strength > 0.2:
            intraday_factor = 0.9
        else:
            intraday_factor = 0.75
        
        # 因子3: 跳空动量
        prev_closes = np.roll(closes, 1)
        prev_closes[0] = opens[0]
        gaps = (opens - prev_closes) / prev_closes
        avg_gap = np.mean(gaps[-5:])
        if 0.005 <= avg_gap <= 0.02:
            gap_factor = 1.2
        elif 0.02 < avg_gap <= 0.05:
            gap_factor = 1.1
        elif avg_gap > 0.05:
            gap_factor = 0.9
        elif avg_gap < -0.01:
            gap_factor = 0.8
        else:
            gap_factor = 1.0
        
        # 加权组合
        combined_factor = (ma_factor * ma_weight + 
                          intraday_factor * intraday_weight + 
                          gap_factor * gap_weight)
        
        return {
            'score': standard_score * combined_factor,
            'standard_score': standard_score,
            'combined_factor': combined_factor,
            'market_regime': market_regime,
            'annual_return': annual_return,
            'r_squared': r_squared
        }
    except:
        return None

def get_target_stocks(context):
    market_regime = get_market_regime(context)
    scores = []
    for stock in g.etf_pool:
        metrics = get_momentum_metrics(stock, context, market_regime)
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
