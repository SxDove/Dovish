#!/usr/bin/env python3
"""
动量质量研究 v25: 行业轮动增强
假设：在动量基础上叠加行业轮动信号能提升收益
"""
import numpy as np
from scipy import stats

# 按行业分类的ETF
SECTOR_ETF = {
    '消费': ['512690.XSHG', '159928.XSHE'],  # 酒、消费
    '科技': ['159995.XSHE', '515050.XSHG'],  # 芯片、5G
    '医药': ['159992.XSHE', '512010.XSHG'],  # 生物医药、医药
    '新能源': ['515030.XSHG', '159806.XSHE'],  # 新能源车、新能车
    '周期': ['512660.XSHG', '159930.XSHE'],  # 军工、能源
    '避险': ['518880.XSHG', '511010.XSHG'],  # 黄金、国债
}

def initialize(context):
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    g.sector_etf = SECTOR_ETF
    g.hold_num = 2
    run_daily(trade, time='9:40')

def get_sector_momentum(context):
    """计算各行业动量"""
    sector_scores = {}
    for sector, etfs in g.sector_etf.items():
        sector_scores[sector] = []
        for etf in etfs:
            try:
                prices = attribute_history(etf, 25, '1d', ['close'], skip_paused=True)
                if len(prices) >= 20:
                    log_prices = np.log(prices['close'].values)
                    x = np.arange(len(log_prices))
                    slope, _, r_value, _, _ = stats.linregress(x, log_prices)
                    annual_return = (np.exp(slope) ** 250) - 1
                    r_squared = r_value ** 2
                    score = annual_return * r_squared
                    sector_scores[sector].append((etf, score))
            except:
                continue
    
    # 计算各行业平均动量
    sector_avg = {}
    for sector, scores in sector_scores.items():
        if scores:
            sector_avg[sector] = np.mean([s[1] for s in scores])
        else:
            sector_avg[sector] = -999
    
    return sector_avg, sector_scores

def get_momentum_metrics(stock, context, sector_rank):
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
        
        # 行业轮动因子
        if sector_rank == 1:
            sector_factor = 1.3  # 最强行业
        elif sector_rank == 2:
            sector_factor = 1.15  # 次强行业
        elif sector_rank == 3:
            sector_factor = 1.0  # 中等
        elif sector_rank == 4:
            sector_factor = 0.85  # 较弱
        else:
            sector_factor = 0.7  # 最弱行业
        
        return {
            'score': standard_score * sector_factor,
            'standard_score': standard_score,
            'sector_factor': sector_factor,
            'sector_rank': sector_rank,
            'annual_return': annual_return,
            'r_squared': r_squared
        }
    except:
        return None

def get_target_stocks(context):
    # 获取行业动量排名
    sector_avg, sector_scores = get_sector_momentum(context)
    sorted_sectors = sorted(sector_avg.items(), key=lambda x: x[1], reverse=True)
    
    # 只选择排名前3的行业
    top_sectors = [s[0] for s in sorted_sectors[:3]]
    
    scores = []
    for sector in top_sectors:
        for etf, base_score in sector_scores.get(sector, []):
            # 找到该行业排名
            sector_rank = [s[0] for s in sorted_sectors].index(sector) + 1
            metrics = get_momentum_metrics(etf, context, sector_rank)
            if metrics and metrics['score'] > 0:
                scores.append((etf, metrics['score'], metrics))
    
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
