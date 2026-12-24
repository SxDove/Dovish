# =============================================================================
# T+0 ETF 日内套利策略（纯日内 · 不持股过夜）
# 聚宽平台版 — 基于末墨46《五周期趋势股做T策略》核心思想
# =============================================================================
# 核心逻辑：
#   1. 多信号融合：VWAP均值回归 + 分钟动量/RSI + 开盘区间突破 + VWAP回归出场
#   2. 只交易 T+0 ETF（跨境/商品），收盘前强制平仓，不持股过夜
#   3. 单笔止盈/止损 + 移动止损 + 日亏损上限
# =============================================================================
# 适配：聚宽（JoinQuant）研究环境 / 回测 / 实盘
# =============================================================================

from jqdata import *
from jqfactor import *
import numpy as np
import pandas as pd
import datetime
import talib

# ──────────────────────────────────────────────────────────────────────────────
# 全局参数
# ──────────────────────────────────────────────────────────────────────────────

def initialize(context):
    """策略初始化（聚宽标准入口）"""
    set_option('use_real_price', True)
    set_option('avoid_future_data', True)
    set_option("match_by_signal", True)
    log.set_level('system', 'error')

    # ── ETF交易成本（ETF免印花税） ──
    set_order_cost(OrderCost(
        open_tax=0, close_tax=0,
        open_commission=0.0005, close_commission=0.0005,
        close_today_commission=0, min_commission=5
    ), type='fund')

    set_slippage(FixedSlippage(0.002), type='fund')

    # ══════════════════════════════════════════════════════════════════════════
    # T+0 ETF 池（全部支持当日回转交易）
    # 代码已带 .XSHG/.XSHE 后缀，聚宽格式
    # ══════════════════════════════════════════════════════════════════════════
    g.etf_pool = [
        # ──────── 美股 ────────
        # 宽基指数
        "513100.XSHG",   # 纳指ETF          # 纳斯达克100
        "513500.XSHG",   # 标普500ETF       # 标普500
        "513400.XSHG",   # 道琼斯ETF        # 道琼斯工业
        "513850.XSHG",   # 美国50ETF        # MSCI美国50
        # 行业/主题
        "159502.XSHE",   # 标普生物科技ETF  # 标普生物科技
        "513290.XSHG",   # 纳指生物科技ETF  # 纳斯达克生物科技
        "159509.XSHE",   # 纳指科技ETF      # 纳斯达克科技

        # ──────── 港股 ────────
        # 宽基指数
        "159920.XSHE",   # 恒生ETF          # 恒生指数
        # 科技/互联网
        "513050.XSHG",   # 中概互联ETF      # 中概互联网
        "513130.XSHG",   # 恒生科技ETF      # 恒生科技
        "159792.XSHE",   # 港股通互联网ETF  # 港股通互联网
        # 行业主题
        "159567.XSHE",   # 港股创新药ETF    # 港股创新药
        "520720.XSHG",   # 港股汽车ETF      # 港股汽车
        "159366.XSHE",   # 港股医疗ETF      # 港股医疗
        "513690.XSHG",   # 港股红利ETF      # 港股高股息

        # ──────── 其他海外市场 ────────
        "513030.XSHG",   # 德国30ETF        # 德国DAX
        "513080.XSHG",   # 法国ETF          # 法国CAC40
        "513520.XSHG",   # 日经225ETF       # 日经225
        "513310.XSHG",   # 中韩半导体ETF    # 中韩半导体

        # ──────── 商品 ────────
        "518880.XSHG",   # 黄金ETF          # 黄金现货
        "161226.XSHE",   # 白银基金LOF      # 白银
        "159985.XSHE",   # 豆粕ETF          # 豆粕期货
        "159981.XSHE",   # 能源化工ETF      # 能源化工期货
        "501018.XSHG",   # 南方原油LOF      # 原油
    ]

    # ── 交易参数 ──
    g.max_positions = 3                     # 最大同时持仓数
    g.max_position_pct = 0.40              # 单品种最大资金占比
    g.min_trade_amount = 5000              # 最小交易金额
    g.max_daily_trades = 12                # 每日最大交易次数
    g.daily_loss_limit = -0.02             # 日亏损上限 -2%

    # ── 信号参数（参照末墨原版：1.5%网格阈值） ──
    # VWAP 均值回归
    g.vwap_dev_buy = -0.015               # VWAP下方1.5% → 买入
    g.vwap_dev_sell = 0.015               # VWAP上方1.5% → 卖出
    g.vwap_dev_exit = 0.005               # 回归至0.5%以内 → 出场

    # 分钟动量（末墨原版用14周期RSI）
    g.rsi_period = 14
    g.rsi_overbought = 70
    g.rsi_oversold = 30
    g.momentum_minutes = 5
    g.momentum_threshold = 0.002

    # 开盘区间突破（末墨原版10:00突破7%开仓）
    g.opening_range_min = 15
    g.breakout_threshold = 0.005

    # ── 趋势过滤 ──
    g.trend_direction = 'sideways'         # 当日趋势方向: up/down/sideways
    g.trend_change_threshold = 0.008       # 0.8%变动才算趋势
    g.trend_checked = False                # 趋势是否已检测

    # ── 波动率检测 ──
    g.volatility_threshold = 0.0015        # 1分钟收益std≥0.15%才交易

    # ── 时间控制 ──
    g.trading_start = datetime.time(9, 45)      # 开始交易
    g.trading_end = datetime.time(14, 40)       # 停止开新仓
    g.force_close_time = datetime.time(14, 50)  # 强制平仓
    g.trade_count = 0                           # 当日交易计数

    # ── 止损止盈（匹配1.5%网格尺度） ──
    g.take_profit = 0.015                  # 止盈 1.5%
    g.stop_loss = 0.012                    # 止损 -1.2%
    g.trailing_stop = 0.008                # 移动止损 0.8%

    # ── 运行时变量 ──
    g.daily_pnl = 0.0                     # 当日累计盈亏
    g.consecutive_losses = 0              # 连续亏损次数
    g.stopped = False                     # 是否停止交易
    g.has_bought_today = {}               # 当日已买入的ETF（避免重复开仓）

    # ── 调度 ──
    run_daily(pre_market, time='09:00')
    run_daily(close_positions_at_end, time='14:50')
    run_daily(force_close_all, time='14:55')
    run_daily(post_market_summary, time='15:05')

    log.info(f"🚀 T+0 ETF 日内套利策略初始化完成")
    log.info(f"📊 ETF池: {len(g.etf_pool)}只")
    log.info(f"💰 单票限仓: {g.max_position_pct*100:.0f}% | 日交易上限: {g.max_daily_trades}笔")
    log.info(f"⏰ 14:40停开新仓 → 14:50强制平仓 → 14:55最后扫尾")


# ══════════════════════════════════════════════════════════════════════════════
# 盘中每分钟执行（核心循环）
# ══════════════════════════════════════════════════════════════════════════════

def handle_data(context, data):
    """每分钟执行一次 — 信号评估 + 开平仓"""
    current_time = context.current_dt.time()

    # ── 时间/风控检查 ──
    if not is_trading_time(current_time):
        return
    if g.stopped:
        return
    if current_time >= g.force_close_time:
        return  # 14:50后由专门调度函数处理

    can_open = current_time < g.trading_end

    # ── 趋势检测（9:45 用开盘15分钟方向判定全天趋势） ──
    if not g.trend_checked and current_time >= datetime.time(9, 45):
        try:
            df_trend = get_min_data(g.etf_pool[0], context)
            if df_trend is not None and len(df_trend) >= 15:
                open_price = df_trend['close'].iloc[0]
                close_15 = df_trend['close'].iloc[14]
                change = (close_15 - open_price) / open_price
                if change > g.trend_change_threshold:
                    g.trend_direction = 'up'
                elif change < -g.trend_change_threshold:
                    g.trend_direction = 'down'
                else:
                    g.trend_direction = 'sideways'
                g.trend_checked = True
                log.info(f"📐 [趋势检测] 开盘15分钟涨跌{change*100:+.2f}% → {g.trend_direction}")
        except:
            g.trend_checked = True

    # ── 遍历ETF池 ──
    for stock in g.etf_pool:
        # 仓位已满且非持仓股，跳过
        if len(get_positions(context)) >= g.max_positions and stock not in get_positions(context):
            continue

        try:
            # ── 获取数据 ──
            df_1m = get_min_data(stock, context)
            if df_1m is None or len(df_1m) < 10:
                continue

            current_price = data[stock].close
            if current_price <= 0:
                continue

            # ── 持仓处理：更新 + 检查出场 ──
            if stock in get_positions(context):
                pos = context.portfolio.positions[stock]
                g.daily_high[stock] = max(g.daily_high.get(stock, 0), current_price)
                check_exit(stock, current_price, context)

            # ── 开新仓 ──
            if can_open and stock not in get_positions(context):
                if len(get_positions(context)) >= g.max_positions:
                    continue
                if g.has_bought_today.get(stock, False):
                    continue
                if g.trade_count >= g.max_daily_trades:
                    continue
                if g.stopped:       # ★ 连续亏损后不再开新仓
                    break

                signals = evaluate_signals(stock, df_1m, current_price, context)
                if signals:
                    # 只处理买入信号（A股ETF不能做空）
                    buy_signals = [s for s in signals if s['direction'] == 'buy']
                    if buy_signals and buy_signals[0]['strength'] >= 0.35:
                        execute_buy(stock, current_price, buy_signals[0], context)

        except Exception as e:
            log.debug(f"{stock} 处理异常: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# 信号引擎（多信号融合）
# ══════════════════════════════════════════════════════════════════════════════

def evaluate_signals(stock, df_1m, price, context):
    """
    多信号融合评估
    返回信号列表: [{'direction': 'buy'/'sell', 'strength': 0~1, 'reason': str}]
    """
    signals = []

    # ── 清洗数据 ──
    df_1m = df_1m.dropna(subset=['close', 'volume']).reset_index(drop=True)
    if len(df_1m) < 5:
        return signals

    # ── 波动率检测：波动太小不做（没利润空间） ──
    returns = df_1m['close'].pct_change().dropna()
    vol = returns.std()
    if vol < g.volatility_threshold:
        return signals  # 波动不足，跳过

    # ── 趋势过滤：单边下跌日不做逆势买入 ──
    if g.trend_direction == 'down':
        return signals  # 全天不买入

    # ── 计算 VWAP ──
    total_amount = df_1m['money'].sum() if 'money' in df_1m.columns else (df_1m['close'] * df_1m['volume']).sum()
    total_volume = df_1m['volume'].sum()
    vwap = total_amount / total_volume if total_volume > 0 else price
    dev = (price - vwap) / vwap if vwap > 0 else 0

    # ── RSI（清洗NaN后计算） ──
    closes = pd.Series(df_1m['close'].values).dropna().values
    if len(closes) >= g.rsi_period + 1 and not np.isnan(closes).all():
        rsi = talib.RSI(closes, timeperiod=g.rsi_period)[-1]
        if np.isnan(rsi):
            rsi = 50
    else:
        rsi = 50

    # ── 动量 ──
    if len(closes) >= g.momentum_minutes + 1:
        momentum = closes[-1] / closes[-(g.momentum_minutes + 1)] - 1
    else:
        momentum = 0

    # ── 开盘区间突破 ──
    today = context.current_dt.date()
    today_data = df_1m[df_1m['time'].dt.date == today] if 'time' in df_1m.columns else None
    upper_break = False
    lower_break = False

    if today_data is not None and len(today_data) >= g.opening_range_min:
        range_high = today_data['high'].iloc[:g.opening_range_min].max()
        range_low = today_data['low'].iloc[:g.opening_range_min].min()
        recent_close = today_data['close'].iloc[-3:].mean() if len(today_data) >= 3 else price
        upper_break = recent_close > range_high * (1 + g.breakout_threshold)
        lower_break = recent_close < range_low * (1 - g.breakout_threshold)

    # ── 成交量确认 ──
    vol_surge = False
    if len(df_1m) >= 6:
        vols = df_1m['volume'].values
        vol_surge = vols[-1] > vols[-6:-1].mean() * 1.3

    # ── 信号1: VWAP 均值回归（核心信号） ──
    if dev < g.vwap_dev_buy:
        strength = min(abs(dev) / abs(g.vwap_dev_buy), 1.0)
        if vol_surge or abs(dev) > abs(g.vwap_dev_buy) * 1.5:
            signals.append({
                'direction': 'buy',
                'strength': strength * 0.40 * (1.2 if vol_surge else 1.0),
                'reason': f"VWAP负偏离{dev*100:.2f}%"
            })

    elif dev > g.vwap_dev_sell:
        strength = min(dev / g.vwap_dev_sell, 1.0)
        signals.append({
            'direction': 'sell',
            'strength': strength * 0.40,
            'reason': f"VWAP正偏离{dev*100:.2f}% (减仓)"
        })

    # ── 信号2: RSI 超买超卖 ──
    if rsi < g.rsi_oversold:
        strength = (g.rsi_oversold - rsi) / g.rsi_oversold
        signals.append({
            'direction': 'buy',
            'strength': strength * 0.25,
            'reason': f"RSI超卖({rsi:.0f})"
        })
    elif rsi > g.rsi_overbought and dev > 0:
        strength = (rsi - g.rsi_overbought) / (100 - g.rsi_overbought)
        signals.append({
            'direction': 'sell',
            'strength': strength * 0.25,
            'reason': f"RSI超买({rsi:.0f})"
        })

    # ── 信号3: 开盘区间突破 ──
    if upper_break:
        signals.append({
            'direction': 'buy',
            'strength': 0.20 * 0.7,
            'reason': "开盘区间上突破"
        })
    elif lower_break:
        signals.append({
            'direction': 'sell',
            'strength': 0.20 * 0.7,
            'reason': "开盘区间下突破"
        })

    # ── 合并信号（相同方向取最高强度） ──
    buys = [s for s in signals if s['direction'] == 'buy']
    sells = [s for s in signals if s['direction'] == 'sell']

    result = []
    if buys:
        best = max(buys, key=lambda s: s['strength'])
        best['reason'] = ' | '.join([s['reason'] for s in buys])
        result.append(best)
    if sells:
        best = max(sells, key=lambda s: s['strength'])
        best['reason'] = ' | '.join([s['reason'] for s in sells])
        result.append(best)

    return result


# ══════════════════════════════════════════════════════════════════════════════
# 交易执行
# ══════════════════════════════════════════════════════════════════════════════

def execute_buy(stock, price, signal, context):
    """执行买入"""
    total_cash = context.portfolio.total_value
    used = sum(context.portfolio.positions[s].value for s in context.portfolio.positions)
    available = total_cash - used

    if available < g.min_trade_amount:
        return

    position_value = min(available * 0.8, total_cash * g.max_position_pct)
    position_value = max(position_value, g.min_trade_amount)

    shares = int(position_value / price / 100) * 100
    if shares <= 0:
        shares = 100

    order_id = order(stock, shares)
    if order_id:
        g.trade_count += 1
        g.has_bought_today[stock] = True
        if stock not in g.highest_prices:
            g.highest_prices[stock] = price

        log.info(f"🟢 [买入] {stock} {get_name(stock)} "
                 f"价格={price:.3f} 数量={shares} 金额={shares*price:.0f} "
                 f"信号=[{signal['reason']}]")


def check_exit(stock, price, context):
    """检查持仓出场条件"""
    pos = context.portfolio.positions.get(stock, None)
    if pos is None or pos.total_amount == 0:
        return

    cost = pos.avg_cost
    pnl_pct = (price - cost) / cost if cost > 0 else 0
    pos_value = pos.total_amount * price

    # 更新最高价
    g.highest_prices[stock] = max(g.highest_prices.get(stock, 0), price)

    # ── 止盈 ──
    if pnl_pct >= g.take_profit:
        order_target(stock, 0)
        log.info(f"🔴 [止盈] {stock} {get_name(stock)} 收益{pnl_pct*100:+.2f}%")
        _update_daily_pnl(pnl_pct * pos_value, context)
        return

    # ── 止损 ──
    if pnl_pct <= -g.stop_loss:
        order_target(stock, 0)
        log.info(f"🔴 [止损] {stock} {get_name(stock)} 收益{pnl_pct*100:+.2f}%")
        _update_daily_pnl(pnl_pct * pos_value, context)
        return

    # ── 移动止损 ──
    high = g.highest_prices.get(stock, price)
    if high > cost:
        drawdown = (high - price) / high
        if drawdown >= g.trailing_stop:
            order_target(stock, 0)
            log.info(f"🔴 [移动止损] {stock} {get_name(stock)} 从高点回落{drawdown*100:.2f}%")
            _update_daily_pnl(pnl_pct * pos_value, context)
            return

    # ── VWAP 回归出场（价格回到VWAP附近，且利润>佣金成本） ──
    try:
        df_1m = get_min_data(stock, context)
        if df_1m is not None and len(df_1m) >= 5:
            total_amount = df_1m['money'].sum() if 'money' in df_1m.columns else (df_1m['close'] * df_1m['volume']).sum()
            total_volume = df_1m['volume'].sum()
            vwap = total_amount / total_volume if total_volume > 0 else price

            dev = (price - vwap) / vwap if vwap > 0 else 0
            # 如果之前偏离买入，现在回归了 → 止盈（但至少赚够手续费）
            min_profit = 0.005  # 最低0.5%才出（匹配1.5%网格）
            if cost < vwap and abs(dev) < g.vwap_dev_exit and pnl_pct > min_profit:
                order_target(stock, 0)
                log.info(f"🔴 [VWAP回归] {stock} {get_name(stock)} 回归VWAP，止盈{pnl_pct*100:+.2f}%")
                _update_daily_pnl(pnl_pct * pos_value, context)
                return
    except:
        pass


def _update_daily_pnl(pnl, context):
    """更新当日盈亏及风控"""
    g.daily_pnl += pnl

    # 日亏损上限检查
    if context.portfolio.total_value > 0 and g.daily_pnl / context.portfolio.total_value < g.daily_loss_limit:
        log.warning(f"🚨 [风控] 日亏损{g.daily_pnl/context.portfolio.total_value*100:.2f}% 触发上限")
        g.stopped = True

    # 连续亏损
    if pnl < 0:
        g.consecutive_losses += 1
        if g.consecutive_losses >= 3:
            log.warning(f"⚠️ [风控] 连续{g.consecutive_losses}笔亏损，暂停交易")
            g.stopped = True
    else:
        g.consecutive_losses = 0


# ══════════════════════════════════════════════════════════════════════════════
# 辅助函数
# ══════════════════════════════════════════════════════════════════════════════

def get_min_data(stock, ctx=None):
    """获取当日1分钟K线数据"""
    try:
        if ctx is not None:
            today = ctx.current_dt.date()
            df = get_price(stock, start_date=today, end_date=today,
                           frequency='1m', fields=['close', 'high', 'low', 'volume', 'money'],
                           skip_paused=True, fq='pre')
        else:
            df = attribute_history(stock, 60, '1m',
                                   ['close', 'high', 'low', 'volume', 'money'],
                                   skip_paused=True)
        if df is None or df.empty:
            df = attribute_history(stock, 60, '1m',
                                   ['close', 'high', 'low', 'volume', 'money'],
                                   skip_paused=True)
        if df is not None and not df.empty:
            df = df.reset_index()
            if 'index' in df.columns:
                df.rename(columns={'index': 'time'}, inplace=True)
            elif 'time' not in df.columns:
                unnamed = [c for c in df.columns if 'Unnamed' in str(c) or c not in ['close','high','low','volume','money','time']]
                if unnamed:
                    df.rename(columns={unnamed[0]: 'time'}, inplace=True)
            # 清洗NaN
            df.dropna(subset=['close', 'volume'], inplace=True)
        return df
    except Exception as e:
        log.debug(f"get_min_data({stock}) 异常: {e}")
        return None


def get_positions(ctx):
    """获取当前持仓代码列表"""
    pos = ctx.portfolio.positions
    return {s for s in pos if pos[s].total_amount > 0}


def get_name(stock):
    """获取股票名称"""
    try:
        return get_current_data()[stock].name
    except:
        return stock.split('.')[0]


def is_trading_time(t):
    """检查交易时间"""
    if t < datetime.time(9, 30) or t >= datetime.time(14, 57):
        return False
    if datetime.time(11, 30) <= t < datetime.time(13, 0):
        return False
    if t < g.trading_start:
        return False
    return True


# ══════════════════════════════════════════════════════════════════════════════
# 调度函数
# ══════════════════════════════════════════════════════════════════════════════

def pre_market(context):
    """盘前初始化"""
    g.daily_pnl = 0.0
    g.consecutive_losses = 0
    g.stopped = False
    g.trade_count = 0
    g.has_bought_today = {}
    g.highest_prices = {}
    g.daily_high = {}
    g.etf_names = {}
    g.trend_direction = 'sideways'
    g.trend_checked = False

    log.info(f"\n{'='*50}")
    log.info(f"📅 {context.current_dt.strftime('%Y-%m-%d')} T+0 ETF日内策略启动")
    log.info(f"💰 总资产: {context.portfolio.total_value:,.0f}")
    log.info(f"{'='*50}")


def close_positions_at_end(context):
    """14:50 停止开新仓，开始平仓"""
    for stock in list(get_positions(context)):
        pos = context.portfolio.positions[stock]
        if pos.total_amount > 0:
            price = get_current_data()[stock].last_price
            pnl_pct = (price - pos.avg_cost) / pos.avg_cost if pos.avg_cost > 0 else 0
            order_target(stock, 0)
            log.info(f"⏰ [平仓] {stock} {get_name(stock)} 收益{pnl_pct*100:+.2f}%")


def force_close_all(context):
    """14:55 强制平仓所有持仓"""
    remaining = [s for s in get_positions(context) if context.portfolio.positions[s].total_amount > 0]
    if not remaining:
        return

    log.warning(f"⚠️ [强制平仓] 仍有{len(remaining)}只持仓，全部平仓")
    for stock in remaining:
        order_target(stock, 0)
        log.info(f"🔴 [强制平仓] {stock}")


def post_market_summary(context):
    """15:05 盘后总结"""
    log.info(f"\n{'='*50}")
    log.info("📋 [盘后总结]")

    positions = context.portfolio.positions
    pos_count = len([s for s in positions if positions[s].total_amount > 0])

    returns = (context.portfolio.total_value - context.portfolio.starting_cash) / context.portfolio.starting_cash * 100

    log.info(f"📊 总资产: {context.portfolio.total_value:,.2f}")
    log.info(f"📊 当日交易: {g.trade_count}笔")
    log.info(f"📊 当日盈亏: {g.daily_pnl:+.2f}")
    log.info(f"📊 累计收益: {returns:+.2f}%")
    log.info(f"📊 收盘持仓: {pos_count}只")

    if pos_count > 0:
        log.warning("⚠️ 仍有隔夜持仓！")
        for stock in get_positions(context):
            pos = context.portfolio.positions[stock]
            log.warning(f"  {stock} {get_name(stock)} 数量{pos.total_amount}")

    log.info(f"{'='*50}\n")
