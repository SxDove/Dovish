# -*- coding: utf-8 -*-
"""
全天候增强版 · 商品增强配置
==================================================================
灵感来源: 聚宽「全天候增强版 v3.4」(文竹, kyoking)
本版按用户指定配置重写仓位:

  仓位1 (30%, 进攻权益): 标普500 → 日经 → 港股 → 德国 → 沪深300 → 10年国债
  仓位2 (15%, 商品权益): 豆粕 → 有色 → 10年国债
  仓位3 (15%, 商品/防御): 黄金 → 有色 → 10年国债
  仓位4 (40%, 压舱石):   固定 10年国债

所有选择都看标的的 MACD 月线(>0 选, 否则看下一顺位)。
依赖 jqlib.technical_analysis 的 MACD, unit='1M' 月线。
===================================================================
"""
from collections import defaultdict
from jqdata import *
from jqlib.technical_analysis import *
import datetime


# ============================================================================
# 标的池
# ============================================================================
# 仓位1 进攻权益(全球宽基, 按 MACD 优先级顺位)
ETF_SP500   = '513500.XSHG'   # 博时标普500ETF(沪)
ETF_NIKKEI  = '513520.XSHG'   # 华夏野村日经225ETF(沪)
ETF_HK      = '159920.XSHE'   # 银华恒生ETF(深, 跟踪恒生指数)
ETF_GERMANY = '513030.XSHG'   # 华安德国30(DAX)ETF(沪)
ETF_HS300   = '510300.XSHG'   # 华泰柏瑞沪深300ETF(沪)

ETF_MEAL    = '159985.XSHE'   # 豆粕ETF(华夏饲料豆粕期货)
ETF_COLOR   = '159980.XSHE'   # 有色金属ETF
ETF_GOLD    = '518880.XSHG'   # 黄金ETF
ETF_BOND10  = '511260.XSHG'   # 10年国债ETF(沪市)


# ============================================================================
# 初始化
# ============================================================================
def initialize(context):
    set_option('avoid_future_data', True)
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    set_slippage(FixedSlippage(0.002))
    set_order_cost(OrderCost(open_tax=0, close_tax=0,
                             open_commission=0.00015, close_commission=0.00015,
                             close_today_commission=0, min_commission=5), type='fund')
    log.set_level('system', 'error')

    # 每月第一个交易日 9:35 调仓
    run_monthly(on_start, 1, '9:35')


# ============================================================================
# MACD 月线(单标的)
# ============================================================================
def get_macd_M(stock, check_date):
    try:
        macd_dif, macd_dea, macd_macd = MACD(stock, check_date=check_date,
                                              SHORT=12, LONG=26, MID=9,
                                              unit='1M', include_now=False)
        v = macd_macd[stock]
        if v is None or v != v:   # None 或 NaN(历史可能不足或数据缺失)
            log.info('[诊断] %s MACD为空/NaN(历史可能不足)' % stock)
            return None
        return v
    except Exception as e:
        log.info('[诊断] %s MACD计算失败: %s' % (stock, e))
        return None


# ============================================================================
# 年度首日判断(沿用模板: 每年第1个交易日清仓重来)
# ============================================================================
def year_start(context):
    year = context.current_dt.year
    month = context.current_dt.month
    day = context.current_dt.day
    trade_days = get_trade_days(start_date=str(year) + '-01-01',
                                end_date=str(year) + '-12-31')
    first = trade_days[0].day
    return 1 if month == 1 and day == first else 0


# ============================================================================
# 主调仓
# ============================================================================
def on_start(context):
    # 年度清仓(模板行为)
    if year_start(context) == 1:
        for s in context.portfolio.positions:
            order_target(s, 0)

    print('.' * 120)

    # —— 获取各标的 MACD 月线 ——
    today = context.current_dt
    macd_sp500  = get_macd_M(ETF_SP500, today)      # 标普500
    macd_nikkei = get_macd_M(ETF_NIKKEI, today)     # 日经225
    macd_hk     = get_macd_M(ETF_HK, today)         # 港股恒生
    macd_german = get_macd_M(ETF_GERMANY, today)    # 德国30(DAX)
    macd_hs300  = get_macd_M(ETF_HS300, today)      # 沪深300
    macd_meal   = get_macd_M(ETF_MEAL, today)       # 豆粕
    macd_color  = get_macd_M(ETF_COLOR, today)      # 有色
    macd_gold   = get_macd_M(ETF_GOLD, today)       # 黄金

    # —— 仓位1 (30%, 进攻权益): 标普500 → 日经 → 港股 → 德国 → 沪深300 → 10年国债 ——
    if macd_sp500 is not None and macd_sp500 > 0:
        g.stock_fund_1 = ETF_SP500
    elif macd_nikkei is not None and macd_nikkei > 0:
        g.stock_fund_1 = ETF_NIKKEI
    elif macd_hk is not None and macd_hk > 0:
        g.stock_fund_1 = ETF_HK
    elif macd_german is not None and macd_german > 0:
        g.stock_fund_1 = ETF_GERMANY
    elif macd_hs300 is not None and macd_hs300 > 0:
        g.stock_fund_1 = ETF_HS300
    else:
        g.stock_fund_1 = ETF_BOND10

    # —— 仓位2 (15%, 商品权益): 豆粕 → 有色 → 10年国债 ——
    if macd_meal is not None and macd_meal > 0:
        g.stock_fund_2 = ETF_MEAL
    elif macd_color is not None and macd_color > 0:
        g.stock_fund_2 = ETF_COLOR
    else:
        g.stock_fund_2 = ETF_BOND10

    # —— 仓位3 (15%, 商品/防御): 黄金 → 有色 → 10年国债 ——
    if macd_gold is not None and macd_gold > 0:
        g.stock_fund_3 = ETF_GOLD
    elif macd_color is not None and macd_color > 0:
        g.stock_fund_3 = ETF_COLOR
    else:
        g.stock_fund_3 = ETF_BOND10

    # —— 仓位4 (40%, 压舱石): 固定 10年国债 ——
    g.stock_fund_4 = ETF_BOND10

    # —— 组装 ——
    stocks = [g.stock_fund_1, g.stock_fund_2, g.stock_fund_3, g.stock_fund_4]
    weights = [0.30, 0.15, 0.15, 0.40]

    # 合并同标的(同一标的多仓位命中时累加权重)
    target = defaultdict(float)
    for i in range(4):
        target[stocks[i]] += weights[i]

    # 打印目标(容错: get_security_info 可能返回 None)
    info = []
    for t, w in sorted(target.items(), key=lambda x: -x[1]):
        si = get_security_info(t)
        if si is None:
            log.info('[诊断] 无法获取证券信息(代码不存在?): %s' % t)
            name = t
        else:
            name = si.display_name
        info.append('%s(%s %.0f%%)' % (t, name, w * 100))
    log.info('目标: %s' % ', '.join(info))

    # —— 统一调仓: 先清仓(释放现金) → 再按剩余现金/剩余权重比例精确下单 ——
    # 关键: 聚宽对多笔下单会按可用现金预留; 若 4 笔买单总需求超支, 就会缩量,
    #       导致"留大额现金"或"资金有限/不足100份"。所以逐单用
    #       当前可用现金 × (该标的权重÷剩余权重和), 让现金按比例精确用满。
    for s in list(context.portfolio.positions.keys()):
        order_target(s, 0)                          # 清掉已有持仓, 释放现金

    remaining_w = 0.0                                          # 剩余权重和(初始=1.0), 显式累加, 防 sum() 被环境覆盖
    for _k in target:
        remaining_w += float(target[_k])

    for t, w in sorted(target.items(), key=lambda x: -float(x[1])):   # 大权重先买
        cash = context.portfolio.available_cash
        amt = float(cash) * float(w) / remaining_w
        log.info('[诊断] %s 权重=%.0f%% 剩余权重=%.0f%% 拟买=%.0f 现金=%.0f' %
                 (t, float(w) * 100, remaining_w * 100, amt, cash))
        order_target_value(t, amt)
        remaining_w -= float(w)

    g.stock_fund = stocks
