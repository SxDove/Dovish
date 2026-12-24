# 克隆自聚宽文章：https://www.joinquant.com/post/79089
# 标题：年化47.65%回撤13%牛市跟涨熊市抗跌的ETF做T策略
# 作者：rectsuly

# 三品种T+0 ETF 动量轮动 + 趋势档位 + zigzag做T v9（聚宽回测版）
"""
v9 = v8 单品种框架 × 三品种动量轮动，落实分析报告中的 A/B/D/E 四项优化：

1. 三品种轮动：159196（港股通信息技术）/ 513180（恒生科技）/ 513100（纳指）。
   每日按 20 日动量排名，动量第 1 名分得 70% 趋势资金、第 2 名 30%、第 3 名 0。
   目标仓位 = 排名权重 × 趋势档位系数，天然不超总资产。
2. 方向A 熊市空仓档：bearish 或 20 日动量为负时，档位系数 0.05（v8 为 0.30）。
   1-3 月那种全市场下跌段组合仓位自动降到 ~5%，只做小仓位反T。
3. 方向B 牛市满仓档：bullish 档位系数 0.95（v8 为 0.80），牛市集中吃最强品种。
4. 方向D 步长自适应：做T步长 = 0.4 × 该品种 20 日日均振幅，夹在 [0.4%, 1.5%]。
   高振幅品种少轮次高利润，低振幅品种多轮次小步快跑。
5. 方向E 份额自适应：日均振幅 > 2.5% 的品种每份做T = 总资产 30%，否则 20%。

不违背的原则（与 v5-v8 一致）：
- 不止损、不收盘强平、不熔断；被套就做T摊成本，仅盈利时才允许清仓
  （bearish+盈利止盈、动量跌出前2名+盈利离场，两者都只在浮盈时触发）
- 被套仓位的趋势对齐"只升不降"：不卖被套仓，降仓只靠做T高抛自然实现
- zigzag 串行摆动网格，开平永远等量（pending 对冲），现金自我循环
- 每品种独立 MACD(12,26,9)+EMA(20,60) 信号与独立 zigzag 状态机
- 每天都有交易：空仓/清仓后从先买模式低吸，底仓自然恢复

回测要求：分钟级、初始资金 ≥ 5 万。159196 于 2026-03-25 上市，之前该品种
自动无动量、不配趋势仓（只轮另外两只）；三品种齐全后（04-02 起）轮动完整。
风险提示：聚宽按 T+1 结算当日买入份额（当天买的当天不可卖）；动量轮动在
品种间快速切换的震荡行情里有摩擦损耗。历史回测不代表未来收益。

──────────────────────── 本版新增：做T总开关 ────────────────────────
见下方 ENABLE_T。关闭后策略退化为"纯趋势轮动 + 趋势档位仓位管理"：
动量排名与档位仓位照常执行，但不再做任何日内网格开平。
细节见 ENABLE_T 处的注释。
"""
from jqdata import *


# ══════════════════════════════════════════════════════════════════════
#  ★ 做T总开关 ★
# ══════════════════════════════════════════════════════════════════════
# True  = 打开做T：盘中 zigzag 串行摆动网格照常运行（v9 原始行为）
# False = 关掉做T：盘中不再开任何新仓、也不再平任何做T仓位，
#         策略退化为「纯动量轮动 + 趋势档位仓位」——
#           · 动量排名、趋势档位系数(bullish/bearish/neutral)、目标仓位对齐照常生效
#           · 动量跌出前 2 名且浮盈 → 仍在开盘例程里清仓（这是趋势逻辑，不属于做T）
#           · bearish + 浮盈 → 仍在开盘例程里止盈（同上，趋势逻辑）
#           · 被套仓位不再靠做T摊成本，也不止损，会一直持有到动量回升或转盈
#         注意：被套仓位的"只升不降"规则仍在，所以关掉做T后降仓只能靠浮盈离场，
#               熊市里可能出现"仓位降不下来"的情况，属预期行为。
# 开关支持回测中途切换：若在网格对冲未完成时关闭，未平掉的 pending 会保留到
# 下一次重新打开做T时继续等量平掉（不会漏单、不会变成单边裸仓）。
ENABLE_T = True


# ---------- 品种池（均为 T+0 的跨境 ETF，可增删）----------
SECURITIES = [
    '159196.XSHE',   # 港股通信息技术（高振幅 3-5%，做T利润主力）
    '513180.XSHG',   # 恒生科技
    '513100.XSHG',   # 纳指ETF（低相关慢牛）
]

# ---------- 信号参数 ----------
EMA_FAST = 20
EMA_SLOW = 60
MACD_SHORT = 12
MACD_LONG = 26
MACD_SIGNAL = 9
MOM_DAYS = 20                   # 动量窗口

# ---------- 仓位 = 排名资格 × 趋势档位 ----------
RANK_WEIGHT = {1: 0.70, 2: 0.30}   # 动量第1/2名的趋势资金权重，第3名 0
BULL_RATIO = 0.95               # bullish 档位系数（方向B：牛市满仓）
BASE_RATIO = 0.50               # 中性档位系数（半仓做T）
BEAR_RATIO = 0.05               # 空头/负动量档位系数（方向A：熊市空仓档）

# ---------- 做T：步长与份额按品种振幅自适应（方向D/E）----------
STEP_COEF = 0.4                 # step = 0.4 × 20日日均振幅
STEP_MIN = 0.004
STEP_MAX = 0.015
AMP_HIGH = 0.025                # 日均振幅超过 2.5% 视为高振幅品种
T_RATIO_HIGH = 0.30             # 高振幅品种每份做T = 总资产 30%
T_RATIO_LOW = 0.20              # 低振幅品种 20%


def t_enabled():
    """做T总开关的唯一判定入口。

    所有做T相关动作都必须经过这个函数，方便后续扩展成按品种、按时间段、
    或按市场状态(from g)动态开关，而不用来回改多处代码。
    """
    return ENABLE_T


def initialize(context):
    log.set_level('system', 'error')
    set_option('avoid_future_data', True)
    set_option('use_real_price', True)
    set_benchmark('513180.XSHG')
    set_order_cost(OrderCost(
        open_tax=0, close_tax=0,
        open_commission=0.0001, close_commission=0.0001,
        min_commission=0,
    ), type='fund')
    set_slippage(PriceRelatedSlippage(0.0002))
    set_universe(SECURITIES)

    g.state = {}
    for sec in SECURITIES:
        g.state[sec] = {
            'mode': 'wait_buy',    # wait_sell=等反弹高抛 / wait_buy=等回落低吸
            'ref': 0.0,            # wait_sell 时=日内低点；wait_buy 时=日内高点
            'open_price': 0.0,     # 本轮开仓笔成交价
            'pending': 0,          # 开仓笔成交股数（平仓笔按等量反向）
            'step': 0.005,
            't_ratio': T_RATIO_LOW,
            'target_ratio': 0.0,   # 当日该品种仓位上限
            'momentum': None,
            'rank': 0,
            'regime': 'neutral',
            'avg_cost': 0.0,
            't_count': 0,
            't_count_day': 0,
            't_profit': 0.0,
        }

    # 启动时打印开关状态，方便在回测日志里确认本次跑的是哪种模式
    log.info('★ 做T总开关 ENABLE_T = %s（%s）'
             % (ENABLE_T, '做T开启' if t_enabled() else '做T关闭：纯趋势轮动模式'))

    run_daily(open_routine, '09:30')
    run_daily(daily_summary, '14:58')


# ---------- 每日开盘：动量排名 → 止盈 → 仓位对齐 → 定做T方向 ----------
def open_routine(context):
    update_metrics()
    rank_securities()

    current_data = get_current_data()

    # 先止盈（释放现金），再按排名顺序对齐（第1名优先拿到现金）
    for sec in SECURITIES:
        st = g.state[sec]
        price = safe_price(current_data, sec)
        if price is None:
            continue
        position = context.portfolio.positions.get(sec)
        if (st['regime'] == 'bearish' and position
                and position.total_amount > 0 and price > position.avg_cost):
            # 止盈：仅在盈利时执行；被套时即使信号转空也不平仓
            # （这是趋势逻辑，不受 ENABLE_T 影响）
            if order_target_value(sec, 0) is not None:
                reset_zz(sec)

    ordered = sorted(
        SECURITIES,
        key=lambda s: (-g.state[s]['rank'],
                       -(g.state[s]['momentum'] if g.state[s]['momentum'] is not None else -9)))
    for sec in ordered:
        st = g.state[sec]
        price = safe_price(current_data, sec)
        if price is None:
            continue

        weight = RANK_WEIGHT.get(st['rank'], 0.0)
        ratio = {'bullish': BULL_RATIO, 'bearish': BEAR_RATIO}.get(
            st['regime'], BASE_RATIO)
        if st['momentum'] is not None and st['momentum'] < 0:
            ratio = min(ratio, BEAR_RATIO)     # 动量为负不配趋势仓
        st['target_ratio'] = weight * ratio
        align_position(context, sec, price)

        # 做T方向跟随趋势：牛市只先买（不高抛磨仓）、空头只先卖、中性看今开昨收
        closes = attribute_history(sec, 2, '1d', ['close'])['close']
        prev_close = closes.iloc[-1] if len(closes) else price
        day_open = current_data[sec].day_open
        if st['regime'] == 'bullish':
            st['mode'] = 'wait_buy'
        elif st['regime'] == 'bearish':
            st['mode'] = 'wait_sell'
        elif day_open and day_open >= prev_close:
            st['mode'] = 'wait_buy'
        else:
            st['mode'] = 'wait_sell'

        position = context.portfolio.positions.get(sec)
        st['avg_cost'] = position.avg_cost if position and position.total_amount > 0 else 0.0
        # ── 做T关闭时：不重置 pending，保住未完成的等量对冲，等下次打开继续收尾 ──
        if t_enabled():
            st['ref'] = 0.0
            st['pending'] = 0
        st['t_count_day'] = 0


def update_metrics():
    """每品种：20日动量 / MACD+EMA 趋势档位 / 振幅自适应的做T步长与份额。

    EMA/MACD 用当前可得的全部历史计算（不足 60 根时为近似值），
    保证 159196 这类新上市品种上市一个月后即可获得趋势信号。
    """
    for sec in SECURITIES:
        st = g.state[sec]
        bars = attribute_history(sec, EMA_SLOW + MOM_DAYS, '1d',
                                 ['close', 'high', 'low'])
        if bars is None or len(bars) < MOM_DAYS + 1:
            st['momentum'] = None
            st['rank'] = 0
            st['regime'] = 'neutral'
            continue
        closes = bars['close']
        st['momentum'] = closes.iloc[-1] / closes.iloc[-(MOM_DAYS + 1)] - 1

        ema_fast = closes.ewm(span=EMA_FAST, adjust=False).mean().iloc[-1]
        ema_slow = closes.ewm(span=EMA_SLOW, adjust=False).mean().iloc[-1]
        macd_line = (
            closes.ewm(span=MACD_SHORT, adjust=False).mean()
            - closes.ewm(span=MACD_LONG, adjust=False).mean()
        )
        dif = macd_line.iloc[-1]
        dea = macd_line.ewm(span=MACD_SIGNAL, adjust=False).mean().iloc[-1]
        if ema_fast > ema_slow and dif > dea and dif > 0:
            st['regime'] = 'bullish'
        elif ema_fast < ema_slow and dif < dea and dif < 0:
            st['regime'] = 'bearish'
        else:
            st['regime'] = 'neutral'

        prev_close = closes.shift(1)
        amp = ((bars['high'] - bars['low']) / prev_close).iloc[-(MOM_DAYS + 1):]
        amp = amp.replace([float('inf'), -float('inf')], float('nan')).dropna()
        avg_amp = amp.mean() if len(amp) else 0.0
        if not avg_amp or avg_amp <= 0:
            avg_amp = 0.01
        st['step'] = max(STEP_MIN, min(STEP_MAX, STEP_COEF * avg_amp))
        st['t_ratio'] = T_RATIO_HIGH if avg_amp > AMP_HIGH else T_RATIO_LOW


def rank_securities():
    ranked = sorted(
        [s for s in SECURITIES if g.state[s]['momentum'] is not None],
        key=lambda s: g.state[s]['momentum'], reverse=True)
    for sec in SECURITIES:
        g.state[sec]['rank'] = 0
    for i, sec in enumerate(ranked[:2]):
        g.state[sec]['rank'] = i + 1


def align_position(context, sec, price):
    """趋势对齐仓位。被套（现价<成本）时只升不降：不卖被套仓，
    降仓只靠做T高抛自然实现。动量出局且盈利的品种在此兑现清仓。"""
    st = g.state[sec]
    total = context.portfolio.total_value
    position = context.portfolio.positions.get(sec)
    cur_value = position.total_amount * price if position and position.total_amount > 0 else 0.0
    target_value = total * st['target_ratio']
    if abs(cur_value - target_value) < total * 0.005:
        return
    if (target_value < cur_value and position and position.total_amount > 0
            and price < position.avg_cost):
        return
    order_target_value(sec, target_value)


def reset_zz(sec):
    st = g.state[sec]
    st['mode'] = 'wait_buy'
    st['ref'] = 0.0
    st['open_price'] = 0.0
    st['pending'] = 0


def safe_price(current_data, sec):
    price = current_data[sec].last_price
    if price is None or price != price or price <= 0:
        return None
    return price


# ---------- 盘中：串行摆动网格（开平永远等量，一开一平为一轮）----------
def handle_data(context, data):
    # ★ 做T总开关：关闭时盘中不做任何开平，直接返回
    #   （趋势档位仓位已在 09:30 的 open_routine 里对齐完毕）
    if not t_enabled():
        return

    for sec in SECURITIES:
        st = g.state[sec]
        price = data[sec].close
        if price is None or price != price or price <= 0:
            continue
        position = context.portfolio.positions.get(sec)
        has_position = position and position.total_amount > 0

        if st['mode'] == 'wait_sell':
            # 没有持仓就无法高抛，转回先买
            if not has_position:
                st['mode'] = 'wait_buy'
                continue
            # 跟踪日内低点，反弹 step 高抛
            if st['ref'] <= 0 or price < st['ref']:
                st['ref'] = price
                continue
            if price >= st['ref'] * (1 + st['step']):
                if st['pending'] > 0:
                    amount = st['pending']          # 等量平仓
                else:
                    amount = open_amount(context, sec, price)
                closable = position.closeable_amount if position else 0
                amount = int(min(amount, closable) / 100) * 100
                if amount >= 100:
                    filled = trade(sec, -amount)
                    if filled > 0:
                        if st['pending'] > 0:
                            # 平掉先前低吸的一份，一轮完成
                            st['t_profit'] += (price - st['open_price']) * filled
                            st['t_count'] += 1
                            st['t_count_day'] += 1
                            st['pending'] = 0
                        else:
                            # 先高抛：开仓笔
                            st['open_price'] = price
                            st['pending'] = filled
                        st['mode'] = 'wait_buy'
        else:
            # 跟踪日内高点，回落 step 低吸
            if st['ref'] <= 0 or price > st['ref']:
                st['ref'] = price
                continue
            if price <= st['ref'] * (1 - st['step']):
                if st['pending'] > 0:
                    want = st['pending']            # 等量平仓（不受上限限制）
                else:
                    if position_over_cap(context, sec, price):
                        continue                    # 仓位已到上限，不再低吸加仓
                    want = open_amount(context, sec, price)
                cash = context.portfolio.available_cash
                amount = int(min(want, cash / price * 0.98) / 100) * 100
                if amount >= 100:
                    filled = trade(sec, amount)
                    if filled > 0:
                        if st['pending'] > 0:
                            # 平掉先前高抛的一份，一轮完成
                            st['t_profit'] += (st['open_price'] - price) * filled
                            st['t_count'] += 1
                            st['t_count_day'] += 1
                            st['pending'] = 0
                        else:
                            # 先低吸：开仓笔
                            st['open_price'] = price
                            st['pending'] = filled
                        st['mode'] = 'wait_sell'


def open_amount(context, sec, price):
    """开仓笔数量：总资产的 t_ratio（买入受现金限制、卖出由调用方裁剪）。"""
    total = context.portfolio.total_value
    return int(total * g.state[sec]['t_ratio'] / price / 100) * 100


def position_over_cap(context, sec, price):
    """当前仓位市值是否已到达该品种今日目标仓位。"""
    st = g.state[sec]
    position = context.portfolio.positions.get(sec)
    if not position or position.total_amount <= 0:
        return False
    return position.total_amount * price >= \
        context.portfolio.total_value * st['target_ratio']


def trade(sec, amount):
    order_obj = order(sec, amount)
    if order_obj is None:
        return 0
    return abs(order_obj.filled)


def daily_summary(context):
    current_data = get_current_data()
    for sec in SECURITIES:
        st = g.state[sec]
        price = safe_price(current_data, sec)
        if price is None:
            log.info('%s | 无行情数据' % sec)
            continue
        position = context.portfolio.positions.get(sec)
        amount = position.total_amount if position else 0
        cost = position.avg_cost if position and position.total_amount > 0 else 0.0
        pnl_pct = (price / cost - 1) * 100 if cost > 0 else 0
        mom_str = ('%.1f%%' % (st['momentum'] * 100)
                   if st['momentum'] is not None else 'N/A')
        log.info('%s | 动量：%s 排名：%d %s | 持仓：%d 股 | 成本：%.3f | '
                 '现价：%.3f | 盈亏：%+.2f%% | 仓位上限：%.0f%% | '
                 '步长：%.2f%% | T模式：%s | 当日轮次：%d | 累计轮次：%d | '
                 '做T利润：%.2f'
                 % (sec, mom_str, st['rank'], st['regime'], amount, cost,
                    price, pnl_pct, st['target_ratio'] * 100,
                    st['step'] * 100, st['mode'], st['t_count_day'],
                    st['t_count'], st['t_profit']))
