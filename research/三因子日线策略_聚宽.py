# -*- coding: utf-8 -*-
"""
三因子(加盈利 RMW)日线交易策略 · 聚宽(JoinQuant)标准版
=====================================================
运行周期: 日线
策略流程:
  盘前: 从成分股池里过滤 ST/停牌/退市 -> 得到股票池
  盘中:
    1) 取 市值(market_cap)、账面市值比(BTM = 股东权益/总市值)、ROE 三个横截面因子
    2) 按市值/账面市值比/ROE 各分三组, 构建 SMB/HML/RMW 因子收益序列, 再加市场超额收益 RM
    3) 对每只股票做 [RM,SMB,HML] 的OLS回归, 取 alpha(截距) 作为得分
    4) 每 g.tc(15)个交易日换仓一次, 选得分最小的前 g.N 只等权重持有
说明:
  - 只使用聚宽官方 API(order_target_value / get_price / get_fundamentals /
    get_index_stocks / get_current_data / get_previous_trade_date / get_trade_days)
  - 不依赖 statsmodels, OLS 用 numpy.lstsq 手写, 避免聚宽回测环境缺包
  - 涨停停买、跌停停卖(用 get_current_data 的 high_limit/low_limit 判断)
  - 选池指数改用 g.index_code, 默认沪深300; 想要中小板改 '399101.XSHG'
"""
import numpy as np
import pandas as pd
from jqdata import *


def initialize(context):
    set_params()
    set_variables()
    set_option('use_real_price', True)
    set_option('avoid_future_data', True)
    set_benchmark('000300.XSHG')
    set_order_cost(OrderCost(open_tax=0, close_tax=0,
                             open_commission=0.0003, close_commission=0.0003,
                             min_commission=5), type='stock')
    log.set_level('order', 'error')
    log.set_level('system', 'error')
    log.set_level('strategy', 'info')


def set_params():
    g.tc = 15            # 调仓频率(每15个交易日)
    g.yb = 63            # 回归样本长度(交易日)
    g.N = 10             # 持仓数目
    g.NoF = 3            # 用的因子数(RM,SMB,HML)  可设4=RMW
    g.rf = 0.04          # 无风险利率(年化)
    g.index_code = '000300.XSHG'   # 选池指数, 中小板用 '399101.XSHG'


def set_variables():
    g.t = 0              # 连续交易日计数
    g.if_trade = False   # 当天是否换仓
    g.trade_flag = False
    g.stocks = []        # 当日股票池


def before_trading_start(context):
    g.current_date = context.current_dt.strftime('%Y%m%d')
    # 给 get_index_stocks 用的日期(聚宽要求 %Y-%m-%d)
    g.date_ymd = context.current_dt.strftime('%Y-%m-%d')
    # 2005-06-01 之前回测数据不足, 不交易
    if g.current_date < '20050601':
        g.trade_flag = False
    else:
        g.trade_flag = True

    # 每隔 g.tc 天换仓一次
    if g.t % g.tc == 0:
        g.if_trade = True
        g.stocks = get_index_stocks(g.index_code, g.date_ymd)
        # 用官方 get_extras 判 ST(历史日期可靠), 这里不判停牌(盘中判)
        g.stocks = filter_st(g.stocks, g.date_ymd)
    g.t += 1


def handle_data(context, data):
    if not g.trade_flag or not g.if_trade:
        return

    # ---- 1. 计算每只股票的因子得分 ----
    # 注意: 不在这里过滤停牌(get_current_data().paused 不可靠会掏空池子);
    #       停牌股下单时 order_target_value 会自然跳过, 不影响结果。
    df_scores = get_scores(g.stocks, context)
    g.if_trade = False

    if df_scores is None or df_scores.empty:
        log.info('因子评分失败, 本次不调仓')
        return

    # 取得分最小(alpha最低)的前N只作为目标持仓
    stock_sort = df_scores.sort_values('score')['code'].tolist()

    # ---- 2. 剔除当前涨停(买不进)的票 ----
    up_limit = get_limit_list(stock_sort, limit_type='up')
    stock_sort = [s for s in stock_sort if s not in up_limit]

    # ---- 3. 持仓里剔除跌停(卖不出)的票 ----
    hold_pos = get_position_list(context)
    down_limit = get_limit_list(hold_pos, limit_type='down')
    log.info('持仓跌停(暂不卖): %s' % down_limit)

    # ---- 4. 卖出: 不在目标持仓且非跌停 ----
    target = set(stock_sort[:g.N])
    sell_stocks = [s for s in set(hold_pos) - target if s not in down_limit]
    for stock in sell_stocks:
        order_target_value(stock, 0)

    # ---- 5. 买入/再平衡: 当前持仓中非跌停 + 新增目标票 -> 等权 ----
    hold_pos = get_position_list(context)
    buy_stocks = [s for s in stock_sort if s not in hold_pos][:(g.N - len(hold_pos))]
    balance = sorted(set(buy_stocks + hold_pos) - set(down_limit))
    every_stock = context.portfolio.total_value / g.N
    for stock in balance:
        order_target_value(stock, every_stock)

    log.info('换仓完成: 目标%d只, 等权%.0f元' % (len(balance), every_stock))


# ---------- 横截面因子 + 时间序列回归 ----------
def get_scores(stocks, context):
    """构建 SMB/HML/RMW 因子收益, 对每只股票回归取 alpha 作为得分。"""
    try:
        length = len(stocks)
        if length < 3:
            log.info('[调试] 返回空: 股票数<3 (%d)' % length)
            return pd.DataFrame()

        # 取最近 g.yb 个交易日, 但终点必须是"上一个交易日"(不含今天):
        # 因开了 avoid_future_data, 盘中取当日 close 会报错。
        # count 多取1天, 再把 >= 今天的日期过滤掉。
        today = context.current_dt.date()
        td = get_trade_days(end_date=context.current_dt, count=g.yb + 1)
        td = [d for d in td if d < today]
        if len(td) < 2:
            log.info('[调试] 返回空: 交易日窗口<2 (td=%d)' % len(td))
            return pd.DataFrame()
        begin, end = td[0], td[-1]
        begin = begin.strftime('%Y-%m-%d')
        end = end.strftime('%Y-%m-%d')
        log.info('[调试] get_scores 开始: 股票数=%d begin=%s end=%s' % (length, begin, end))

        # ---- 横截面因子(取 begin 日的截面, 与原文一致) ----
        # mv: 总市值+市净率; btm 用 pb_ratio 反推(=1/市净率), 避开 balance 表字段坑
        mv = get_fundamentals(
            query(valuation.code, valuation.market_cap, valuation.pb_ratio)
            .filter(valuation.code.in_(stocks)), date=begin)
        roe = get_fundamentals(
            query(indicator.code, indicator.roe)
            .filter(indicator.code.in_(stocks)), date=begin)

        for name, df in (('mv', mv), ('roe', roe)):
            if df is None or df.empty:
                log.info('[调试] 返回空: %s 取数为None/empty' % name)
                return pd.DataFrame()
            df.dropna(inplace=True)
            log.info('[调试] %s dropna后行数=%d' % (name, len(df)))

        # 用 code 列合并, 不依赖 index 顺序
        df_all = pd.merge(mv, roe, on='code', how='inner')
        df_all.dropna(inplace=True)
        if df_all.empty:
            log.info('[调试] 返回空: 两表merge后全为空')
            return pd.DataFrame()
        # BTM = 账面市值比 = 1 / 市净率(pb_ratio)
        df_all['BTM'] = 1.0 / df_all['pb_ratio']

        # 分组: 市值 S/B, 账面市值比 L/H, ROE W/R (用 code 列, 不依赖 index)
        order_mv = df_all.sort_values('market_cap')['code'].tolist()
        order_btm = df_all.sort_values('BTM')['code'].tolist()
        order_roe = df_all.sort_values('roe')['code'].tolist()
        third = int(len(order_mv) / 3)
        S = order_mv[:third]
        B = order_mv[length - third:]
        L = order_btm[:third]
        H = order_btm[length - third:]
        W = order_roe[:third]
        R = order_roe[length - third:]

        # ---- 日度收益率(共同日期对齐) ----
        # 用 history 取"过去 g.yb 个交易日(不含今天)"的 close:
        #   history 多标的返回 行=日期 列=股票代码(结构确定, 规避 get_price 多标的返回 Panel 的坑)
        #   history 天数据不含当天, 天然符合 avoid_future_data
        close = history(g.yb, unit='1d', field='close', security_list=stocks)
        rets = np.log(close / close.shift(1)).dropna(how='any')

        # 市场指数收益
        dp = history(g.yb, unit='1d', field='close', security_list=[g.index_code])
        rm_series = dp[g.index_code]
        rm = np.log(rm_series / rm_series.shift(1)).dropna()

        # ---- 因子收益序列(按日期对齐) ----
        def group_ret(group):
            return rets[group].mean(axis=1) if group else pd.Series(0.0, index=rets.index)

        SMB = group_ret(S) - group_ret(B)
        HML = group_ret(H) - group_ret(L)
        RMW = group_ret(R) - group_ret(W)

        # 对齐到 rets 的日期索引
        common = rets.index
        factor_names = ['RM', 'SMB', 'HML', 'RMW'][:g.NoF]
        X = pd.DataFrame(index=common)
        X['RM'] = rm.reindex(common).fillna(0.0) - g.rf / 252.0
        X['SMB'] = SMB.reindex(common).fillna(0.0)
        X['HML'] = HML.reindex(common).fillna(0.0)
        X['RMW'] = RMW.reindex(common).fillna(0.0)
        X = X[factor_names]

        # ---- 每只股票回归取 alpha ----
        scores = []
        for st in stocks:
            if st not in rets.columns:
                continue
            y = rets[st] - g.rf / 252.0
            y = y.reindex(common).fillna(0.0)
            coeff = ols_alpha(X.values, y.values)
            if coeff is not None:
                scores.append((st, coeff[0]))   # coeff[0] = alpha(截距)

        if not scores:
            log.info('[调试] 返回空: scores为空(没有股票回归成功)')
            return pd.DataFrame()
        log.info('[调试] 成功: scores=%d只' % len(scores))
        return pd.DataFrame(scores, columns=['code', 'score']).sort_values('score')
    except Exception as e:
        log.info('因子评分异常: %s' % e)
        return pd.DataFrame()


def ols_alpha(X, y):
    """最小二乘, 返回 [alpha, *beta]; 不足两个样本返回 None。"""
    if len(y) <= 1:
        return None
    Xc = np.column_stack([np.ones(len(y)), X])
    try:
        coeff, _, _, _ = np.linalg.lstsq(Xc, y, rcond=None)
        return coeff
    except Exception:
        return None


# ---------- 股票池 / 持仓 / 涨跌停 工具 ----------
def filter_st(ctx_pool, date_ymd=None):
    """剔除 ST 股。用 get_extras('is_st') 判 ST。
    官方签名: get_extras(info, security_list, start_date, end_date, count, df)
    - count 与 start_date 二选一, 不可同时用
    - df=False 返回 dict: {code: array([...])}, 取当天最后一个值"""
    if not ctx_pool:
        return []
    try:
        st = get_extras('is_st', ctx_pool, start_date=date_ymd,
                        end_date=date_ymd, df=False)
        keep = []
        for s in ctx_pool:
            arr = st.get(s)
            is_st = bool(arr[-1]) if (arr is not None and len(arr)) else False
            if not is_st:
                keep.append(s)
    except Exception as e:
        log.info('[调试] get_extras is_st 异常, 不过滤: %s' % e)
        keep = list(ctx_pool)
    return keep


def get_position_list(context):
    return [p.security for p in context.portfolio.positions.values()
            if p.total_amount != 0]


def get_limit_list(stock_list, limit_type='up'):
    """返回当前处于涨停(up)或跌停(down)的股票列表。"""
    out = []
    cd = get_current_data()
    for s in stock_list:
        if s not in cd:
            continue
        d = cd[s]
        try:
            price = d.last_price
            if price is None:
                continue
            if limit_type == 'up' and price >= d.high_limit:
                out.append(s)
            elif limit_type == 'down' and price <= d.low_limit:
                out.append(s)
        except Exception:
            continue
    return out
