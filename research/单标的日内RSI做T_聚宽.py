# -*- coding: utf-8 -*-
"""
策略名称：
单标的日内交易策略
运行周期:
分钟（回测/模拟在设置里选【分钟】周期, handle_data 每分钟回调）
策略流程：
盘中10点后每隔5分钟进行一次RSI短周期与长周期多空共振的判断，决定做正T还是反T；
盘中再按照盈利比例进行头寸恢复或者收盘前清算头寸恢复。
注意事项：
策略中调用的order_target接口的使用有场景限制，回测可以正常使用，交易谨慎使用。
回测场景下撮合是引擎计算的，因此成交之后持仓信息的更新是瞬时的，但交易场景下信息的更新依赖于柜台数据
的返回，无法做到瞬时同步，可能造成重复下单。详细原因请看帮助文档。

==============================================================================
【聚宽移植版】
  与原版的不同，仅限聚宽没有、必须替换的接口(逻辑/阈值/变量/判断顺序全保留)：
    1) 510500.SS  ->  510500.XSHG   (聚宽代码后缀)
    2) context.blotter.current_dt  ->  context.current_dt
    3) get_history(...)         ->  下方 get_history() 兼容函数(内部走 attribute_history)
    4) get_position(s).enable_amount -> 下方 get_position() 兼容函数
    5) get_current_kline_count() -> 下方兼容函数(返回 g.kcount)
    6) set_limit_mode('UNLIMITED') 聚宽无此接口, 已移除(注释保留)

  ★ 两处"为了让策略真正做T + 能对基准"的改动：
    ① 修正"一天只做一次T"的开关：
       原版在"买底仓后"直接 g.handle_data_flag=False, 配合顶部
       `if not g.handle_data_flag: return`, 会导致【首日买完底仓当天之后
       所有逻辑(做T/恢复/收盘清算)全部被拦, 策略等于不做事】。
       本版改为: 只在【真正做了一次T之后】才置 False(一天最多一次),
                 恢复头寸、收盘清算始终可执行。
    ② 新增基准: set_benchmark('510500.XSHG')。
       回测报告会自动给出「策略收益 vs 基准(纯持有510500)」的净值对比,
       超额收益部分就是做T产生的阿尔法; 若两条曲线几乎重合, 说明只是纯贝塔。
==============================================================================
"""

import numpy as np
from jqdata import *


# =============================================================================
# 聚宽兼容层: 让原文的接口写法能在聚宽直接运行
# =============================================================================
class _Position:
    """模拟 get_position(security) 返回的对象, 提供 enable_amount"""
    def __init__(self, amount):
        self.enable_amount = amount


def get_position(security):
    # 聚宽用 context.portfolio.positions 取持仓, 这里包一层模拟原文 get_position(s).enable_amount
    p = g._ctx.portfolio.positions.get(security)
    return _Position(p.total_amount if p else 0)


def get_current_kline_count():
    # 聚宽没有该函数, 用自增计数器 g.kcount 模拟(当天已走的分钟bar数)
    return g.kcount


def get_history(count, unit, field=None, security_list=None, fq='pre', include=True, is_dict=True):
    # 聚宽 attribute_history(df=False) 直接返回 {字段: ndarray},
    # 与原文 get_history 返回 {security: {字段: 数组}} 的形态一致。
    # 注意: attribute_history 的"分钟数据不含当前分钟", 因此 5m/15m 均不含当前bar,
    #       由 handle_data 里自行拼接当前价。
    if isinstance(security_list, str):
        security_list = [security_list]
    out = {}
    for s in security_list:
        try:
            d = attribute_history(s, count, unit, fields=field, df=False, fq='pre')
            out[s] = d
        except Exception as e:
            log.info('[取数失败] %s %s: %s' % (s, unit, e))
            out[s] = None
    return out


# =============================================================================
# 初始化
# =============================================================================
def initialize(context):
    # 设置我们要操作的股票池, 这里我们只操作一支股票
    g.ini_buy_flag = False   # 买底仓开关
    g.amount = 100           # 1份标准交易头寸(100份, 场内基金最小交易单位)
    g.rate = 1               # 做T涨跌幅, 1就是1%
    g.L = 50                 # 长周期RSI阈值
    g.S = 80                 # 短周期RSI阈值
    g.security = '510500.XSHG'   # 中证500ETF(沪) —— 原文 510500.SS
    # if not is_trade():
    #     set_limit_mode('UNLIMITED')   # 聚宽无此接口, 已移除

    # ── 基准对齐: 用 510500(纯持有) 做基准, 回测报告会给"策略 vs 基准"的超额对比 ──
    set_option('use_real_price', True)
    set_benchmark('510500.XSHG')
    log.set_level('system', 'error')


# =============================================================================
# 盘前处理
# =============================================================================
def before_trading_start(context):
    g.B_T_flag = False       # 做正T开关（先买后卖）
    g.S_T_flag = False       # 做反T开关（先卖后买）
    g.first_buy_flag = False
    g.second_buy_flag = False
    g.handle_data_flag = True      # True=今天还没做过T, False=今天已做过一次T
    g.kcount = 0             # 当天分钟bar计数(模拟 get_current_kline_count)
    current_date = context.current_dt.strftime('%Y-%m-%d')
    # 2013-04-01前510500.XSHG回测由于数据不足，不执行。可按照标的更改允许回测时间
    if current_date < '2013-04-01':
        g.trade_flag = False
    else:
        g.trade_flag = True


# =============================================================================
# 盘中处理
# =============================================================================
def handle_data(context, data):
    g._ctx = context
    g.kcount += 1                       # 模拟 get_current_kline_count 计数

    if not g.trade_flag:
        return

    k_num = get_current_kline_count()

    # ---- 首日买底仓(只买一次, 不再关闭今日开关) ----
    if not g.ini_buy_flag:
        order(g.security, g.amount)
        g.ini_buy_flag = True
        log.info('首日买入底仓 %d 份' % g.amount)

    # ---- 收盘前把持仓恢复到底仓量(始终可执行) ----
    if k_num >= 238:
        log.info('收盘前多次尝试将持仓恢复到开盘持有量')
        order_id = order_target(g.security, g.amount)
        if order_id is not None:
            log.info('收盘清算')
        return

    # ---- 恢复头寸(始终可执行) ----
    if g.B_T_flag:
        if data[g.security].price >= g.B_T_cost * (1 + g.rate / 100):
            order_id = order(g.security, -g.amount)
            if order_id is not None:
                log.info('做正T后恢复头寸')
                g.B_T_flag = False
    if g.S_T_flag:
        if data[g.security].price <= g.S_T_cost * (1 - g.rate / 100):
            order_id = order(g.security, g.amount)
            if order_id is not None:
                log.info('做反T后恢复头寸')
                g.S_T_flag = False

    # ---- 做T判断: 10点后 + 每5分钟 + 今天还没做过T ----
    if k_num <= 30 or (k_num % 5 != 0) or not g.handle_data_flag:
        return

    # 只有持仓刚好=1份底仓(100份)才做T
    if get_position(g.security).enable_amount != g.amount:
        return

    current_price = data[g.security].close

    # 获取5分钟K线数据(聚宽 attribute_history 不含当前bar, 自行拼上当前价)
    h = get_history(100, '5m', field=['close', 'volume'],
                    security_list=g.security, fq='dypre',
                    include=True, is_dict=True)
    if h[g.security] is None:
        return
    close_array_5m = h[g.security]['close']
    close_array_5m = np.concatenate((close_array_5m, np.array(list([current_price]))), axis=0)

    # 合成15分钟K线数据(同样不含当前bar, 拼上当前价)
    h = get_history(100, '15m', field=['close', 'volume'],
                    security_list=g.security, fq='dypre',
                    include=False, is_dict=True)
    if h[g.security] is None:
        return
    close_array_15m = h[g.security]['close']
    close_array_15m = np.concatenate((close_array_15m, np.array(list([current_price]))), axis=0)

    if close_array_5m.ndim != 0 and close_array_15m.ndim != 0:
        # 获取5分钟、15分钟RSI
        rsi_5m = get_rsi(close_array_5m, 11)[-1]
        rsi_15m = get_rsi(close_array_15m, 11)[-1]

        # 做T条件判断
        if rsi_15m > g.L and rsi_5m > g.S:
            if get_position(g.security).enable_amount == g.amount and not g.B_T_flag:
                order_id = order(g.security, g.amount)
                if order_id is not None:
                    log.info('日内看多做正T')
                    g.B_T_flag = True
                    g.B_T_cost = data[g.security].price
                    g.handle_data_flag = False   # 今天已做T, 不再触发
        if rsi_15m < 100 - g.L and rsi_5m < 100 - g.S:
            if get_position(g.security).enable_amount == g.amount and not g.S_T_flag:
                order_id = order(g.security, -g.amount)
                if order_id is not None:
                    log.info('日内看空做反T')
                    g.S_T_flag = True
                    g.S_T_cost = data[g.security].price
                    g.handle_data_flag = False   # 今天已做T, 不再触发


# =============================================================================
# 获取RSI数据(与原版算法一致, 仅加"除零防护"避免纯涨/纯跌破零而崩溃)
# =============================================================================
def get_rsi(array_list, periods=14):
    length = len(array_list)
    rsi_values = [np.nan] * length
    if length <= periods:
        return rsi_values
    up_avg = 0
    down_avg = 0

    first_t = array_list[:periods + 1]
    for i in range(1, len(first_t)):
        if first_t[i] >= first_t[i - 1]:
            up_avg += first_t[i] - first_t[i - 1]
        else:
            down_avg += first_t[i - 1] - first_t[i]
    up_avg = up_avg / periods
    down_avg = down_avg / periods
    rs = up_avg / down_avg if down_avg else 0     # 防除零
    rsi_values[periods] = 100 - 100 / (1 + rs)

    for j in range(periods + 1, length):
        if array_list[j] >= array_list[j - 1]:
            up = array_list[j] - array_list[j - 1]
            down = 0
        else:
            up = 0
            down = array_list[j - 1] - array_list[j]
        up_avg = (up_avg * (periods - 1) + up) / periods
        down_avg = (down_avg * (periods - 1) + down) / periods
        rs = up_avg / down_avg if down_avg else 0  # 防除零
        rsi_values[j] = 100 - 100 / (1 + rs)
    return rsi_values
