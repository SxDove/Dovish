# -*- coding: utf-8 -*-
"""
均值回归做T v18 · 每日只操作一次 · 聚宽(JoinQuant)
==================================================
设计: 每日固定 10:00 操作一次
      选池 = a80(20日线斜率) ∈ (0,30°] 最强前10
      买入 = 小乖离(a5-a60) ≤ -10° 且见底 → 开仓/加仓25% (不止损)
      卖出 = 小乖离 ≥ +15° 且见顶 → 卖25%
      换仓 = a80 < 10° 连续3个交易日 → 清仓换下一只 (每日14:55, 例外操作)
      单持仓, 单票≤80%
record: t_net=做T净值 vs hold_net=正常持仓净值(池内最强不做T)
⚠️ 多数ETF为T+1, 当日买当日卖仅对T+0品种(518880/513100等)可行
"""
import numpy as np
import pandas as pd

RAD = 57.2958

POOL_CODES = [
    '159611.XSHE','159647.XSHE','159667.XSHE','159697.XSHE','159730.XSHE',
    '159755.XSHE','159786.XSHE','159819.XSHE','159825.XSHE','159852.XSHE',
    '159883.XSHE','159980.XSHE','159985.XSHE','159992.XSHE','159997.XSHE',
    '161226.XSHE','501018.XSHG','512010.XSHG','512070.XSHG','512200.XSHG',
    '512400.XSHG','512580.XSHG','512660.XSHG','512690.XSHG','512800.XSHG',
    '512880.XSHG','512890.XSHG','512980.XSHG','513000.XSHG','513100.XSHG',
    '513180.XSHG','513500.XSHG','515050.XSHG','515080.XSHG','515210.XSHG',
    '515220.XSHG','515790.XSHG','516010.XSHG','516160.XSHG','516780.XSHG',
    '516920.XSHG','518880.XSHG','562500.XSHG',
]

def initialize(context):
    # ---------- 参数 ----------
    g.buy_th = 10.0      # 买入: 小乖离 ≤ -10°
    g.sell_th = 15.0     # 卖出: 小乖离 ≥ +15°
    g.rotate_a80 = 10.0  # 20日线斜率(a80) < 10° 记弱仓
    g.rotate_days = 3    # 连续3日弱仓才换仓
    g.max_pos = 0.8      # 单票仓位上限 80%
    g.batch = 0.25       # 每批仓位 25%
    g.pool_size = 10     # 池子大小
    g.pool = []          # 当日池 (按a80降序)
    g.weak_days = {}     # 每标的: 连续弱仓日计数
    g.hold_sec = None    # 正常持仓基准标的
    g.hold_qty = 0.0     # 正常持仓基准份额
    g.day_key = ''

    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    set_order_cost(OrderCost(open_tax=0, close_tax=0,
                             open_commission=0.0003, close_commission=0.0003,
                             min_commission=5), type='fund')
    run_daily(select_pool, time='09:35')      # 每日选池
    run_daily(operate_once, time='10:00')     # 每日唯一一次T操作
    run_daily(check_rotate_3d, time='14:55')  # 3日确认换仓
    run_daily(record_curves, time='15:00')    # 记录净值曲线

# ---------- 咕咕嘎嘎斜率 ----------
def gugu_angle(closes, n, end):
    if end < n + 2:
        return None
    vals = []
    for e in (end, end - 1):
        ma_now = float(np.mean(closes[e - n:e]))
        ma_prev = float(np.mean(closes[e - n - 1:e - 1]))
        k = np.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        vals.append(np.arctan(k * 100) * RAD)
    return (vals[0] + vals[1]) / 2.0

def get_signal(sec):
    """取最近100根已收盘30分钟K线, 返回 (a5,a60,a80, 小乖离now, 小乖离prev)"""
    bars = get_bars(sec, count=100, unit='30m', fields=['close'], include_now=False)
    if bars is None or len(bars) < 85:
        return None, None, None, None, None
    closes = bars['close'].astype(float).tolist()
    last = len(closes) - 1
    a5 = gugu_angle(closes, 5, last)
    a60 = gugu_angle(closes, 60, last)
    a80 = gugu_angle(closes, 80, last)
    # 小乖离: 最新一根 和 前一根 (判断见底/见顶)
    def small_at(e):
        if e < 60 + 2:
            return None
        a5_e = gugu_angle(closes, 5, e)
        a60_e = gugu_angle(closes, 60, e)
        return (a5_e - a60_e) if (a5_e is not None and a60_e is not None) else None
    small_now = small_at(last)
    small_prev = small_at(last - 1)
    return a5, a60, a80, small_now, small_prev

# ---------- 每日选池: a80∈(0,30°] 最强前10 ----------
def select_pool(context):
    rows = []
    for sec in POOL_CODES:
        try:
            a5, a60, a80, s_now, s_prev = get_signal(sec)
            if a80 is not None and 0 < a80 <= 30:
                rows.append((a80, sec))
        except Exception:
            continue
    rows.sort(reverse=True)
    g.pool = [sec for _, sec in rows[:g.pool_size]]
    g.day_key = str(context.current_dt.date())
    log.info('池子(%d): %s', len(g.pool), g.pool)

    # 正常持仓基准: 持有池内最强票, 随池轮动, 不做T
    if g.pool:
        target = g.pool[0]
        if target != g.hold_sec:
            price = get_current_data()[target].last_price
            if price is not None and price > 0:
                g.hold_qty = context.portfolio.starting_cash / price
                g.hold_sec = target
    else:
        g.hold_qty = 0.0
        g.hold_sec = None

# ---------- 每日唯一一次T操作 (10:00) ----------
def operate_once(context):
    holdings = sum(1 for s in context.portfolio.positions.values() if s.total_amount > 0)

    # 有持仓 → 只对当前持仓做一次决策: 卖 或 加
    if holdings > 0:
        sec = [s for s in context.portfolio.positions.keys()
               if context.portfolio.positions[s].total_amount > 0][0]
        pos = context.portfolio.positions[sec]
        cur_val = pos.total_amount
        pos_pct = cur_val / context.portfolio.total_value if context.portfolio.total_value > 0 else 0
        a5, a60, a80, small, s_prev = get_signal(sec)
        if small is None or s_prev is None:
            return
        bottom = small >= s_prev      # 见底(不再下降)
        top = small <= s_prev         # 见顶(不再上升)
        if small >= g.sell_th and top:
            order_value(sec, -cur_val * g.batch)
            log.info('卖出 %s 小乖离%.1f°', sec, small)
        elif small <= -g.buy_th and bottom and pos_pct < g.max_pos:
            order_value(sec, context.portfolio.total_value * g.batch)
            log.info('加仓 %s 小乖离%.1f°', sec, small)
        return

    # 无持仓 → 按池顺序(a80降序)找第一只见底开仓
    for sec in g.pool:
        a5, a60, a80, small, s_prev = get_signal(sec)
        if small is None or s_prev is None:
            continue
        bottom = small >= s_prev
        if small <= -g.buy_th and bottom:
            order_value(sec, context.portfolio.total_value * g.batch)
            log.info('开仓 %s 小乖离%.1f°', sec, small)
            break

# ---------- 3日确认换仓 (14:55, 例外操作) ----------
def check_rotate_3d(context):
    for sec in list(context.portfolio.positions.keys()):
        pos = context.portfolio.positions[sec]
        if pos.total_amount <= 0:
            continue
        a5, a60, a80, s_now, s_prev = get_signal(sec)
        if a80 is None:
            continue
        if a80 < g.rotate_a80:
            g.weak_days[sec] = g.weak_days.get(sec, 0) + 1
            log.info('%s a80=%.1f° 弱仓第%d日 (需%d日)', sec, a80, g.weak_days[sec], g.rotate_days)
            if g.weak_days[sec] >= g.rotate_days:
                order_target_value(sec, 0)
                log.info('%d日确认换仓: 清仓 %s', g.rotate_days, sec)
                g.weak_days[sec] = 0
        else:
            g.weak_days[sec] = 0

# ---------- 每日记录净值: 做T vs 正常持仓 ----------
def record_curves(context):
    start = context.portfolio.starting_cash
    t_net = context.portfolio.total_value / start if start > 0 else 1.0
    if g.hold_sec and g.hold_qty > 0:
        price = get_current_data()[g.hold_sec].last_price
        hold_net = g.hold_qty * price / start if price and price > 0 else 1.0
    else:
        hold_net = 1.0
    record(t_net=t_net, hold_net=hold_net)
