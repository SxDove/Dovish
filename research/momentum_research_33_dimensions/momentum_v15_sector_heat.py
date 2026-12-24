#!/usr/bin/env python3
"""
动量质量研究 v15: 板块热度
假设：处于热门板块轮动风口的动量更强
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

# ETF行业分类
SECTOR_MAP = {
    # 消费
    '512690.XSHG': '消费',  # 酒ETF
    '159992.XSHE': '医药',  # 创新药
    '159647.XSHE': '医药',  # 中药
    # 科技
    '515030.XSHG': '新能源',  # 新能源车
    '159889.XSHE': '科技',  # 智能汽车
    '159863.XSHE': '新能源',  # 光伏
    '515880.XSHG': '科技',  # 通信
    '159819.XSHE': '科技',  # AI
    '512720.XSHG': '科技',  # 计算机
    '159995.XSHE': '科技',  # 芯片
    '515050.XSHG': '科技',  # 5G
    # 周期
    '512660.XSHG': '军工',  # 军工
    '512400.XSHG': '周期',  # 有色
    # 海外
    '513130.XSHG': '海外',  # 恒生科技
    '513100.XSHG': '海外',  # 纳指
    '513500.XSHG': '海外',  # 标普
    # 商品
    '159985.XSHE': '商品',  # 豆粕
    '513360.XSHG': '商品',  # 油气
    '518880.XSHG': '商品',  # 黄金
    # 宽基
    '510300.XSHG': '宽基',  # 沪深300
    '159915.XSHE': '宽基',  # 创业板
    '510500.XSHG': '宽基',  # 中证500
    # 债券
    '511260.XSHG': '债券',  # 国债
}

def initialize(context):
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    set_option('avoid_future_data', True)
    log.set_level('order', 'error')
    
    g.etf_pool = ETF_POOL
    g.m_days = 25
    g.hold_num = 2
    g.sector_map = SECTOR_MAP
    
    run_daily(trade, time='9:40')

def get_sector_momentum(context):
    """计算各板块平均动量"""
    sector_momentum = {}
    sector_count = {}
    
    for stock in g.etf_pool:
        try:
            prices = attribute_history(stock, g.m_days, '1d', ['close'], skip_paused=True)
            if len(prices) < g.m_days * 0.8:
                continue
            
            sector = g.sector_map.get(stock, '其他')
            returns = (prices['close'][-1] / prices['close'][0]) - 1
            
            if sector not in sector_momentum:
                sector_momentum[sector] = 0
                sector_count[sector] = 0
            
            sector_momentum[sector] += returns
            sector_count[sector] += 1
        except:
            continue
    
    # 计算平均动量并排序
    for sector in sector_momentum:
        if sector_count[sector] > 0:
            sector_momentum[sector] /= sector_count[sector]
    
    return sector_momentum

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
        
        # 板块热度因子
        sector_momentum = get_sector_momentum(context)
        sector = g.sector_map.get(stock, '其他')
        sector_score = sector_momentum.get(sector, 0)
        
        # 板块排名（前3名加分）
        sorted_sectors = sorted(sector_momentum.items(), key=lambda x: x[1], reverse=True)
        sector_rank = next((i for i, (s, _) in enumerate(sorted_sectors) if s == sector), 10)
        
        if sector_rank < 3:
            sector_factor = 1.2  # 热门板块
        elif sector_rank < 6:
            sector_factor = 1.05  # 中等板块
        else:
            sector_factor = 0.9  # 冷门板块
        
        sector_score_final = standard_score * sector_factor
        
        return {
            'score': sector_score_final,
            'standard_score': standard_score,
            'sector_factor': sector_factor,
            'sector_rank': sector_rank,
            'sector': sector,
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
