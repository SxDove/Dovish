# ====================================================================
# 咕咕嘎嘎 ETF 策略 v3.0 — 统一买点 × 池子分流
# 聚宽(JoinQuant) | 持仓3只(各1/3) | 每日 09:40 判市+动态池 / 10:30·14:00 清僵尸仓 / 14:51 尾盘排名+买入
#
# [基底] 咕咕嘎嘎2.2：五福式动量评分(年化×R²) + 硬过滤 + 自然换仓
# [外部方法]
#   1. 6指数法     —— 五福51 resolve_market_regime 原样移植
#      六指数(沪深300/深证综指/创业板/中证A500/中证1000/国证2000)
#      ≥4/6 破MA20 → 走弱期；未走弱且 ≥4/6 站上MA10 → 正常期；其余 → 震荡期
#      连续 regime_switch_confirm_days 个交易日指标一致才切换（防一日游）
#   2. 均线角度斜率 —— TDX: K=LN(MA/REF(MA,1)) → ANG=ATAN(K×100)×57.2958 → A=MA(ANG,2)
#      A5=段斜率(短)，A10/A20=趋势斜率
#      A10 判短期方向（>0 买入门槛），A5 判回调/企稳（买入与监控）
# [三态打法]（池子分流，选股条件三态统一）
#   🟢 正常期/🟡 震荡期: A股+港全池（静态87只基准 + 动态池行业冠军Top300，每日合并）
#   🔴 走弱期: 海外ETF池(不买A股)
#   [动态池] 移植五福 update_sector_pool：全市场ETF→名称分类/排除→流动性过滤→
#     名称清洗按行业取成交额冠军→冠军按成交额取前 g.dynamic_pool_size 只（默认300）
#   统一买入条件（回调企稳型趋势买入）:
#     ① A10 > 0（10日斜率向上）
#     ② 5日趋势向下：近5日(今日前) A5 整体净跌（起点>昨日；单日回撤不算回调）
#     ③ 5日斜率企稳：今日 A5 > 昨日 A5（回调结束回升）
#     ④ 收阳线：现价 > 今日开盘
#     ⑤ 动量 + 硬过滤（R²≥0.4）
#   买入=g.holdings_num只等权（1只=满仓，3只=各1/3）；统一 14:51 尾盘买入：
#     卖出后不立即买入（空位保留），固定补仓（保持3只等权）也是尾盘买入；不择时
# [卖出] 盘中监控：单日≥2×ATR卖 / A5>45°滞涨卖 / 刚买入A5持续衰减卖(3日内) / 累计止盈30% / 动态ATR+移动止损 / 固定止损(买入定住,三日最低+0.5×ATR)
#   卖出后不立即补位：空位统一由 14:51 尾盘买入按当日排名补足
#   停牌保护用 current_data.paused（_fetch_bars 内检查）—— 不要用 current_data.volume
#   （CurrentData 无 volume 字段，getattr 恒返 0 会让监控每分钟跳过、永不卖出）
# [防打脸] 当日买入冷却 / 当日卖出禁止买回 / 僵尸仓清除
# [开关] g.enable_xxx 用于 M1-M6 分步 A/B 验证
# ====================================================================

import numpy as np
import pandas as pd
import math
from jqdata import *

RAD = 57.2958


# ==================== 工具函数 ====================

def get_name(code):
    try:
        return get_current_data()[code].name
    except:
        return "未知"

def get_security_name(code):
    return f"{get_name(code)}({code})"


# ====================================================================
# 模块1：6指数法（移植五福51 resolve_market_regime）
# ====================================================================

SIX_INDEXES = {
    '沪深300': '000300.XSHG',
    '深证综指(399101)': '399101.XSHE',
    '创业板': '399006.XSHE',
    '中证A500': '000510.XSHG',
    '中证1000': '000852.XSHG',
    '国证2000(代中证2000)': '399303.XSHE',
}


def _regime_from_counts(below_ma20, above_ma10, n_ok, weak_min, normal_min):
    """五福51 判定口径：走弱优先 → 正常次之 → 其余震荡；数据不足默认震荡。"""
    n_index = len(SIX_INDEXES)
    if n_ok < n_index:
        return '震荡期'
    if below_ma20 >= weak_min:
        return '走弱期'
    if above_ma10 >= normal_min:
        return '正常期'
    return '震荡期'


def resolve_market_regime(context):
    """三态判定（六指数 vs MA10/MA20）+ 连续N日确认切换。09:40 执行，全日有效。"""
    bars_need = max(g.regime_ma20_lookback, g.normal_ma_lookback) + 1
    below_ma20, above_ma10, n_ok = 0, 0, 0
    for name, code in SIX_INDEXES.items():
        try:
            df = attribute_history(code, bars_need, '1d', ['close'], skip_paused=False)
        except Exception as e:
            log.warning(f"【6指数】{name}({code}) 取数异常: {e}")
            continue
        if df is None or len(df) < g.regime_ma20_lookback:
            continue
        cur = float(df['close'].iloc[-1])
        ma10 = float(df['close'].iloc[-g.normal_ma_lookback:].mean())
        ma20 = float(df['close'].iloc[-g.regime_ma20_lookback:].mean())
        if cur < ma20:
            below_ma20 += 1
        if cur > ma10:
            above_ma10 += 1
        n_ok += 1

    raw = _regime_from_counts(below_ma20, above_ma10, n_ok,
                              int(g.regime_weak_below_ma20_min), int(g.regime_normal_above_ma10_min))

    today = context.current_dt.date()
    effective = getattr(g, 'market_regime', '震荡期')
    last_change = getattr(g, 'regime_last_change_date', None)
    n_need = max(1, int(g.regime_switch_confirm_days))

    log.info(f"📊 【6指数】破MA20={below_ma20}/{n_ok}(走弱阈≥{g.regime_weak_below_ma20_min}) "
             f"站上MA10={above_ma10}/{n_ok}(正常阈≥{g.regime_normal_above_ma10_min}) → 指标【{raw}】")

    if last_change is None or raw == effective:
        g.market_regime = raw
        g.regime_last_change_date = today
        g.regime_switch_pending_raw = None
        g.regime_switch_pending_streak = 0
        if last_change is None:
            log.info(f"📌 【状态】首日生效【{g.market_regime}】")
    elif n_need <= 1:
        g.market_regime = raw
        g.regime_last_change_date = today
        g.regime_switch_pending_raw = None
        g.regime_switch_pending_streak = 0
        log.info(f"✅ 【状态】确认天数=1，立即切换 【{effective}】→【{raw}】")
    else:
        pending = getattr(g, 'regime_switch_pending_raw', None)
        streak = int(getattr(g, 'regime_switch_pending_streak', 0))
        if pending == raw:
            streak += 1
        else:
            streak = 1
            log.info(f"🔔 【状态·待确认】指标【{raw}】≠ 生效【{effective}】1/{n_need}")
        g.regime_switch_pending_raw = raw
        g.regime_switch_pending_streak = streak
        if streak >= n_need:
            g.market_regime = raw
            g.regime_last_change_date = today
            g.regime_switch_pending_raw = None
            g.regime_switch_pending_streak = 0
            log.info(f"✅ 【状态·已确认】连续{streak}日【{raw}】→ 切换")
        else:
            log.info(f"⏳ 【状态·待确认】生效仍为【{g.market_regime}】（进度 {streak}/{n_need}）")

    log.info(f"📊 【状态·生效】→ 【{g.market_regime}】")
    record(正常期标记=1 if g.market_regime == '正常期' else 0,
           震荡期标记=1 if g.market_regime == '震荡期' else 0,
           走弱期标记=1 if g.market_regime == '走弱期' else 0)

    # 动态池早盘更新：正常/震荡期每日一次（全市场行业冠军Top300合并进扫描池），
    # 走弱期不更新（仍走海外池）；更新失败自动回退静态池，不影响交易。
    # 排名与买入都在 14:51 尾盘，早盘更新保证全天扫描池是当天的。
    if g.market_regime != '走弱期' and getattr(g, 'dynamic_pool_enabled', False):
        if g.dynamic_pool_updated != context.current_dt.date():
            update_dynamic_pool(context)
    return g.market_regime


# ====================================================================
# 模块2：均线角度斜率（TDX移植）
#   MA5..MA30 → K=LN(MA/REF(MA,1)) → ANG=ATAN(K×100)×57.2958 → A=MA(ANG,2)
# ====================================================================

def angle_smooth2(close_list, n):
    """TDX A_n := MA(ANG_n,2)：用当日与昨日的 ANG 均值。"""
    if len(close_list) < n + 3:
        return None, None
    vals = []
    for end in (len(close_list), len(close_list) - 1):
        c = close_list[end - n:end]
        ma_now = float(np.mean(c))
        c2 = close_list[end - n - 1:end - 1]
        ma_prev = float(np.mean(c2))
        k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        vals.append(math.atan(k * 100) * RAD)
    return (vals[0] + vals[1]) / 2.0, vals[0]


# ====================================================================
# 模块3：动量评分（2.2沿用 — 五福式对数指数加权回归）
# ====================================================================

def calculate_momentum_score(price_series, lookback_days):
    """momentum = 年化收益(斜率×250) × 加权R²；权重半衰期 g.momentum_halflife。"""
    if len(price_series) < lookback_days + 1:
        return None, None, None
    recent = price_series[-(lookback_days + 1):]
    y = np.log(recent.astype(float))
    x = np.arange(len(y))
    weights = np.exp(-np.arange(len(y))[::-1] / g.momentum_halflife)
    W = weights ** 2
    W_sum = np.sum(W)
    x_bar = np.sum(W * x) / W_sum
    y_bar = np.sum(W * y) / W_sum
    dx = x - x_bar
    dy = y - y_bar
    variance_x = np.sum(W * dx ** 2)
    if variance_x == 0:
        return 0, 0, 0
    slope = np.sum(W * dx * dy) / variance_x
    intercept = y_bar - slope * x_bar
    annualized = math.exp(slope * 250) - 1
    y_pred = slope * x + intercept
    ss_res = np.sum(weights * (y - y_pred) ** 2)
    ss_tot = np.sum(weights * (y - np.mean(y)) ** 2)
    r2 = 1 - ss_res / ss_tot if ss_tot else 0
    return annualized * r2, annualized, r2


# ====================================================================
# 模块4：候选评定（三态各一套过滤器 + 共用动量）
# ====================================================================

def _fetch_bars(context, code, current_data=None):
    """取 80 根日线 + 今日最新价，返回数据或 None。

    注意：attribute_history 盘中返回的数据已含今日 bar，
    必须去掉它再拼 last_price —— 保证 close_list 末尾是唯一"今日"，
    昨日对比（企稳/A20增长）取到的是真正的昨日收盘，而不是今日。
    current_data：调用方复用的一次快照（get_current_data 全市场快照较贵，
    池循环里逐个取会浪费几百次，get_ranked_etfs 里取一次传入）。
    """
    try:
        df = attribute_history(code, 80, '1d', ['close', 'high', 'low', 'volume'],
                               skip_paused=False)
        if df is None or len(df) < 35:
            return None
        df = df[df.index < pd.Timestamp(context.current_dt.date())]  # 去掉今日 bar（如有）
        if len(df) < 35:
            return None
        cd = (current_data or get_current_data())[code]
        price = float(cd.last_price)
        if price is None or price <= 0 or cd.paused:
            return None
        closes = df['close'].values.astype(float)
        highs = df['high'].values.astype(float)
        lows = df['low'].values.astype(float)
        vols = df['volume'].values.astype(float)
        close_list = closes.tolist() + [price]
        return {
            'price': price, 'closes': closes, 'highs': highs, 'lows': lows,
            'vols': vols, 'close_list': close_list,
            'code': code, 'name': get_name(code),
        }
    except Exception as e:
        log.debug(f"取数失败 {code}: {e}")
        return None


def _hard_filters(context, data, mom, annualized, r2):
    """
    共用硬过滤（2.2 延续，前4条可用 g.filter_xxx_enabled 开关，默认关闭）：
      近3日单日跌幅<4% / 5日动量≤100 / 3日动量≥0 / 20日动量≤100 / R²≥g.r2_min
    返回 (ok, fail_reason)
    """
    close_list = data['close_list']
    # 近3日单日跌幅 < 4%
    if g.filter_3d_drop_enabled and len(close_list) >= 4:
        for i in range(1, 4):
            p_prev = close_list[-(i + 1)]
            if p_prev > 0 and close_list[-i] / p_prev < 0.96:
                return False, '近3日单日跌幅>4%'
    mom5, _, _ = calculate_momentum_score(np.array(data['close_list']), g.momentum_filter_lookback)
    if g.filter_5d_momentum_enabled and mom5 is not None and mom5 > g.max_5d_momentum:
        return False, '5日动量过猛'
    mom3, _, _ = calculate_momentum_score(np.array(data['close_list']), g.momentum_3d_lookback)
    if g.filter_3d_momentum_enabled and mom3 is not None and mom3 < g.min_3d_momentum:
        return False, '近3日走弱'
    if g.filter_20d_momentum_enabled and mom > g.max_20d_momentum:
        return False, '20日动量过猛'
    if r2 <= g.r2_min:
        return False, f'R²≤{g.r2_min}'
    return True, ''


def _fetch_slope(data):
    """均线角度斜率（TDX A_n = MA(ANG,2)）：返回 {a5,a10,a20,a30} 角度字典，数据不足返回 None。"""
    angles = {}
    for n in (5, 10, 20, 30):
        a_now, _ = angle_smooth2(data['close_list'], n)
        if a_now is None:
            return None
        angles[f'a{n}'] = a_now
    return angles


def _angle_series(close_list, n, days):
    """近 days 天的 A_n 角度序列（末尾=今日）。数据不足段为 None。"""
    need = n + 3
    out = []
    for k in range(len(close_list) - days, len(close_list)):
        seg = close_list[:k + 1]
        if len(seg) < need:
            out.append(None)
            continue
        a_now, _ = angle_smooth2(seg, n)
        out.append(a_now)
    return out


def _fmt_angle_series(series):
    """角度序列格式化：递减处标 ▼（连续递减段一眼可见）。"""
    parts = []
    for i, v in enumerate(series):
        if v is None:
            parts.append('—')
            continue
        s = f"{v:+.1f}°"
        if i > 0 and series[i - 1] is not None and series[i - 1] > v:
            s += '▼'
        parts.append(s)
    return " ".join(parts)


def evaluate_buy(context, code, data=None, log_reject=False, current_data=None):
    """
    统一买入条件（不管啥状态，池子分流照旧）：
      ① A10 > 0（10日斜率向上）
      ② 5日趋势向下：近 pullback_lookback 日(今日前) A5 整体净跌（起点>昨日；回调=趋势向下，不是单日回撤）
      ③ 5日斜率企稳：今日 A5 > 昨日 A5（回调结束、斜率回升）
      ④ 收阳线：现价 > 今日开盘价
      ⑤ 动量 + 硬过滤（R²≥g.r2_min）

    日志纪律：
      - 符合条件的标的 → info 逐条打印各条件数值（全部打印不截断）
      - 被排除原因 → 仅"动量前10"观察组打 info（log_reject=True，由 get_ranked_etfs 传入），
        其余完全不打印（连 debug 也不打，避免刷屏）
    """
    if data is None:
        data = _fetch_bars(context, code, current_data)
    if data is None:
        return None
    angles = _fetch_slope(data)
    if angles is None:
        return None
    name = data['name']

    def _reject(reason):
        if not log_reject:
            return None  # 非观察组：排除原因不打印（只打印前10观察组 + 所有符合条件的）
        mom = data.get('_mom')
        log.info(f"  ✗ {name} {reason}"
                 + (f"（动量{mom:.0f}）" if mom is not None else ""))
        return None

    # ---- ① A10 > 0（短期趋势向上）----
    if not angles['a10'] > 0:
        return _reject(f"①A10={angles['a10']:+.1f}° 未>0")

    # ---- ①.5 中期趋势（A20）：(近3日增长 且 近5日增长) 或 A20>0，满足其一即可 ----
    a20_series = _angle_series(data['close_list'], 20, 5)  # [5日前, 4日前, 3日前, 2日前, 昨日, 今日]
    a20_now = angles['a20']
    a20_ok, a20_how = False, ''
    if a20_now > 0:
        a20_ok, a20_how = True, 'A20>0'
    elif a20_series[0] is not None and a20_series[2] is not None and a20_series[-1] is not None \
            and a20_series[0] < a20_series[-1] and a20_series[2] < a20_series[-1]:
        a20_ok, a20_how = True, f'近3日&5日增长 {a20_series[2]:+.1f}°→{a20_series[-1]:+.1f}°'
    if not a20_ok:
        return _reject(f"①.5中期A20: {_fmt_angle_series(a20_series)}（3日&5日未同时增长且≤0）")

    # ---- ②③ 5日斜率下跌后企稳 ----
    # ② 趋势向下 = 近 pullback_lookback 日内 A5 整体净跌（起点 > 昨日），
    #    不是"出现过一次递减"——避免 5 天只回调 1 天、其余 4 天上涨也冒充回调
    a5_series = _angle_series(data['close_list'], 5, g.pullback_lookback)
    hist = [x for x in a5_series[:-1] if x is not None]
    if len(hist) < 2 or hist[0] <= hist[-1]:
        return _reject(f"②近{g.pullback_lookback}日A5趋势未向下: {_fmt_angle_series(a5_series)}")
    prev5, now5 = a5_series[-2], a5_series[-1]
    if prev5 is None or now5 is None:
        return None
    if now5 <= prev5:
        return _reject(f"③未企稳 昨{prev5:+.1f}°→今{now5:+.1f}°")
    if g.pullback_turn_positive and now5 < 0:
        return None  # 要求已转正

    # ---- ④ 收阳线（14:51 用盘中现价 vs 今日开盘）----
    day_open = 0.0
    if g.require_yang_line:
        day_open = float((current_data or get_current_data())[code].day_open)
        if day_open <= 0 or data['price'] <= day_open:
            return _reject(f"④非阳线 {data['price']:.3f}≤开{day_open:.3f}")

    # ---- ⑤ 动量（含硬过滤，统一 R²）----
    price_series = np.array(data['close_list'])
    momentum, annualized, r2 = calculate_momentum_score(price_series, g.momentum_lookback)
    if momentum is None:
        return None
    ok, reason = _hard_filters(context, data, momentum, annualized, r2)
    if not ok:
        return _reject(f"⑤硬过滤: {reason}")

    score = momentum

    # ---- 通过：逐条件打印（近5日A5序列 ▼=递减处，一眼看清回调段）----
    yang = f"{data['price']:.3f}>{day_open:.3f}" if g.require_yang_line else "未要求"
    log.info(f"  📥 {name} 动量{score:7.1f} | 年化{annualized*100:+.0f}% R²={r2:.3f}")
    log.info(f"     ① A10={angles['a10']:+.1f}°>0 ✓")
    log.info(f"     ①.5 A20={a20_now:+.1f}°（{a20_how}）✓")
    log.info(f"     ② 近{g.pullback_lookback}日A5: {_fmt_angle_series(a5_series)}")
    log.info(f"        趋势向下: {hist[0]:+.1f}°→{hist[-1]:+.1f}° ✓ | ③ 企稳: 今{now5:+.1f}°>昨{prev5:+.1f}° ✓")
    log.info(f"     ④ 阳线: {yang} ✓  ⑤ R²={r2:.3f}≥{g.r2_min} ✓")
    return {
        'etf': code, 'etf_name': name, 'total_score': score,
        'momentum_score': momentum, 'annualized': annualized, 'r_squared': r2,
        'current_price': data['price'], 'pattern': '统一条件·斜率企稳收阳',
    }


def _liquidity_filter(context, codes):
    """近3日日均成交额 > g.min_avg_money 的标的。"""
    if not codes:
        return []
    try:
        df = get_price(codes, end_date=context.previous_date, count=3,
                       frequency='daily', fields=['money'], panel=False)
        if df is None or df.empty:
            return codes
        avg = df.groupby('code')['money'].sum() / 3.0
        keep = [c for c in codes if c in avg.index and avg[c] > g.min_avg_money]
        return keep if keep else codes  # 全被过滤时退回原池（保底）
    except Exception as e:
        log.debug(f"流动性过滤异常: {e}")
        return codes


# ====================================================================
# 动态池（移植五福 update_sector_pool：全市场ETF → 行业冠军 → Top300）
#   每日正常/震荡期更新一次：全市场ETF按名称分类 → 流动性过滤 → 名称清洗
#   按行业取成交额冠军 → 冠军按成交额降序取前 g.dynamic_pool_size 只，
#   与静态基准池合并成当日扫描池。走弱期不更新（仍走海外池）。
# ====================================================================

def update_dynamic_pool(context):
    """每日更新动态池（正常/震荡期）：行业冠军 Top300，与静态池合并。

    抄自五福7.0 聚宽版 update_sector_pool（保持其名称分类/排除词/流动性口径原样），
    改动：容量 100 → g.dynamic_pool_size（默认300）、并入咕咕嘎嘎的合并钩子。
    流动性门槛复用 g.min_avg_money（2000万），与静态池 _liquidity_filter 一致。
    更新失败时保持现有池不变（回退静态池），不影响交易。
    """
    # ---------- 名称清洗常量（五福原样） ----------
    FUND_COMPANIES = sorted(list(set([
        '易方达', '广发', '华夏', '华安', '嘉实', '富国', '招商', '鹏华', '南方', '汇添富', '国泰', '平安',
        '银华', '天弘', '建信', '工银', '华泰柏瑞', '博时', '景顺长城', '景顺', '华宝', '申万菱信', '万家', '中欧',
        '兴证全球', '浙商', '诺安', '前海开源', '泰康', '泰达宏利', '农银汇理', '交银', '东方红', '财通', '华商',
        '国联', '永赢', '金鹰', '德邦', '创金合信', '西部利得', '圆信永丰', '泓德', '汇安', '诺德', '恒生前海',
        '华润元大', '大成', '海富通', '摩根', '华泰', '中信', '中银', '兴全', '国信', '长城', '中金', '浙商证券',
        '东海', '东吴', '浦银安盛', '信达澳亚', '中加', '中航', '中融', '中邮', '中庚', '中信保诚', '中信建投',
        '中银国际', '中银证券', '九泰', '交银施罗德', '光大保德信', '兴银', '农银', '国投瑞银', '国海富兰克林',
        '国联安', '国金', '太平', '方正富邦', '民生加银', '汇丰晋信', '银河', '长信', '长安', '长盛', '长江证券', '鹏扬'
    ])), key=len, reverse=True)

    NOISE_WORDS = sorted(list(set([
        '6666', '8888', '9999', 'A类', 'AH', 'B', 'BS', 'C', 'C类', 'CS', 'DB', 'E', 'E类',
        'ETF', 'ETF基金', 'ETF联接', 'FG', 'G60', 'GF', 'GT', 'HGS', 'LOF', 'LOF基金', 'LOF联接',
        'SG', 'SZ', 'TF', 'TK', 'WJ', 'YH', 'ZS', 'ZZ', '板块', '策略', '产业', '场内', '场外', '低波',
        '基本面', '基金', '精选', '联接', '联接基金', '量化', '龙头', '民企', '民营', '国企', '央企', '智能',
        '全指', '上市开放式', '指基', '指增', '指数', '指数A', '指数C', '指数ETF', '指数基金', '主题', '增强',
        '上海', '黄', '30', '50', '100', '300', '500', '1000', '2000', '大', '新', '四川', '浙江', '湖北',
    ])), key=len, reverse=True)

    SPECIAL_GROUPS = sorted([
        {'name': '香港组', 'keywords': sorted(['恒生', '恒指', '港股', '港股通', 'H股', '香港', '港', 'HKC', 'HK', 'HGS', 'H', '中概', 'HS科技'], key=len, reverse=True),
         'remove_words': sorted(['恒生', '恒指', '港股', '港股通', 'H股', '香港', '港', 'HKC', 'HK', 'HGS', 'H', '中概', 'HS'], key=len, reverse=True)},
        {'name': '科创组', 'keywords': sorted(['科创', '科创板', '科综', 'KC', 'K C', '双创', '科创创业', '创创'], key=len, reverse=True),
         'remove_words': sorted(['科创', '科创板', '科综', 'KC', 'K C', '双创', '科创创业', '创创', '债券', '债汇', '债指', '债沪', '债易', '债基', '债兴', '债摩', '债', 'AAA'], key=len, reverse=True)},
        {'name': '创业组', 'keywords': sorted(['创业板', '创业', '创板', '创成长'], key=len, reverse=True),
         'remove_words': sorted(['创业板', '创业', '创板', '创成长'], key=len, reverse=True)},
        {'name': '美指组', 'keywords': sorted(['标普', '纳指', '纳斯达克'], key=len, reverse=True),
         'remove_words': sorted(['标普', '纳指', '纳斯达克'], key=len, reverse=True)}
    ], key=lambda x: max(len(kw) for kw in x['keywords']), reverse=True)

    # 排除词（五福7.0 聚宽版原样）—— 注意：若聚宽 display_name 为全名，'中证/上证/沪深'
    # 这类前缀词会把全市场误杀；排除比例异常时见第二步的诊断日志（打印命中样本）
    exclude_keywords = sorted(list(set([
        '300', '500', '1000', '2000', '800', '30', '50', '100', '180', '200',
        '沪深', '中证', '上证', '深证', '深成', 'A50', 'A100', 'A500', '深100',
        '短融', '可转债', '转债', '双债', '利率债', '国债', '地债', '政金债', '国开债', '基准国债', '新综债',
        '信用债', '企业债', '公司债', '城投债', '城投', '美元债', '沪公司债', '科创债', '科债', '科创AAA',
        '自由现金流', '现金流', '现金流E', '现金流基', '现金流TF', '现金流全', '300现金流', '800现金流',
        '货币', '现金', '快线', '快钱', '中银现金', '500现金', '800现金', '现金800', '现金自由', '现金指数',
        '全指现金', '现金全指', 'ESG', 'MSCI', 'MS', '国开', '信用', '银华日利', '债'
    ])), key=len, reverse=True)

    # ---------- 第一步：获取全市场ETF（五福7.0 原样：['etf'] 不带 date） ----------
    try:
        df_etf = get_all_securities(['etf'])
    except Exception as e:
        log.warning(f"【动态池】获取全市场ETF列表失败: {e}，保持现有池")
        return
    if df_etf is None or df_etf.empty:
        log.warning("【动态池】全市场ETF列表为空，保持现有池")
        return
    etf_list = list(df_etf.index)
    names = df_etf['display_name'].to_dict()
    log.info(f"【动态池更新】全市场ETF总数: {len(etf_list)} 只")

    # ---------- 名称清洗（第四步行业分组用，提前定义） ----------
    def get_remove_words_for_etf(matched_group_name):
        for group in SPECIAL_GROUPS:
            if group['name'] == matched_group_name:
                return group['remove_words']
        return []

    def clean_name(original_name, is_special=False, matched_group_name=None):
        cleaned = original_name
        for company in FUND_COMPANIES:
            cleaned = cleaned.replace(company, '')
        if is_special and matched_group_name:
            for word in get_remove_words_for_etf(matched_group_name):
                cleaned = cleaned.replace(word, '')
        for noise in NOISE_WORDS:
            cleaned = cleaned.replace(noise, '')
        return cleaned.strip()

    # ---------- 第二步：分类筛选（特别组/普通组，排除宽基/债券/货币；五福7.0 原版口径） ----------
    normal_etfs, special_etfs = [], []
    special_group_map, group_counts = {}, {}
    excluded_count = 0
    for code in etf_list:
        try:
            name = names.get(code, '')
            if not name:
                continue
            is_special, matched_group = False, None
            for group in SPECIAL_GROUPS:
                for kw in group['keywords']:
                    if kw in name:
                        is_special, matched_group = True, group['name']
                        break
                if is_special:
                    break
            is_excluded = False
            for k in exclude_keywords:
                if k in name:
                    is_excluded = True
                    break
            if is_excluded:
                excluded_count += 1
            elif is_special:
                special_etfs.append(code)
                special_group_map[code] = matched_group
                group_counts[matched_group] = group_counts.get(matched_group, 0) + 1
            else:
                normal_etfs.append(code)
        except Exception:
            continue

    log.info(f"【动态池】特别组分布: {group_counts} | 特别组{len(special_etfs)}只 + 普通组{len(normal_etfs)}只 | "
             f"排除(宽基/债券/货币) {excluded_count}只")

    # 诊断：排除比例异常（>50%）时打印命中样本 —— 用于确认聚宽 display_name 格式。
    # 若 display_name 是全名（如'国泰中证全指证券公司ETF'），'中证/上证/沪深'会误杀全市场，
    # 样本日志一眼可见原因，再决定排除词怎么调（五福7.0 在聚宽跑通时应不触发）
    if etf_list and excluded_count > len(etf_list) * 0.5:
        samples = []
        for code in etf_list:
            if len(samples) >= 10:
                break
            name = names.get(code, '')
            hit = next((k for k in exclude_keywords if k in name), None)
            if hit:
                samples.append(f"{name}←'{hit}'")
        log.warning(f"【动态池】排除比例异常 {excluded_count}/{len(etf_list)}，命中样本: "
                    f"{' | '.join(samples)}")

    # ---------- 第三步：流动性筛选（近3日日均成交额 > g.min_avg_money） ----------
    TRADE_DAYS_COUNT = 3
    dynamic_threshold = g.min_avg_money

    def filter_by_liquidity(etf_codes, group_name):
        if not etf_codes:
            return [], 0, {}
        try:
            price_data = get_price(etf_codes, end_date=context.previous_date,
                                   count=TRADE_DAYS_COUNT, frequency='daily',
                                   fields=['money'], panel=False)
            if price_data is None or price_data.empty:
                log.warning(f"【{group_name}】无法获取成交额数据")
                return [], len(etf_codes), {}
            total_money = price_data.groupby('code')['money'].sum()
            avg_daily_money = total_money / TRADE_DAYS_COUNT
            qualified = avg_daily_money[avg_daily_money > dynamic_threshold]
            return (qualified.sort_values(ascending=False).index.tolist(),
                    len(etf_codes) - len(qualified), avg_daily_money.to_dict())
        except Exception as e:
            log.warning(f"【{group_name}】计算成交额异常: {e}")
            return [], len(etf_codes), {}

    normal_sorted, normal_filtered_out, normal_avg_money = filter_by_liquidity(normal_etfs, "普通组")
    special_sorted, special_filtered_out, special_avg_money = filter_by_liquidity(special_etfs, "特别组")

    log.info(f"【动态池】流动性门槛=日均{TRADE_DAYS_COUNT}日{g.min_avg_money/1e4:.0f}万 | "
             f"普通组过{len(normal_sorted)}只(滤{normal_filtered_out}) | 特别组过{len(special_sorted)}只(滤{special_filtered_out})")

    if not normal_sorted and not special_sorted:
        log.warning("【动态池】没有ETF满足流动性条件，保持现有池")
        return

    # ---------- 第四步：名称清理（clean_name 已在第二步定义）+ 行业分组 ----------
    normal_industry_groups, special_industry_groups = {}, {}
    cleaned_empty_count = 0
    for code in normal_sorted:
        try:
            original_name = names.get(code, '')
            cleaned = clean_name(original_name)
            if cleaned == '':
                cleaned_empty_count += 1
                continue
            industry_key = cleaned[:2] if len(cleaned) >= 2 else cleaned
            normal_industry_groups.setdefault(industry_key, []).append(
                {'code': code, 'original_name': original_name, 'cleaned_name': cleaned,
                 'money': normal_avg_money.get(code, 0), 'group_type': '普通'})
        except Exception:
            continue
    for code in special_sorted:
        try:
            original_name = names.get(code, '')
            matched_group = special_group_map.get(code, '未知')
            cleaned = clean_name(original_name, is_special=True, matched_group_name=matched_group)
            if cleaned == '':
                cleaned_empty_count += 1
                continue
            industry_key = cleaned[:2] if len(cleaned) >= 2 else cleaned
            group_key = f"{matched_group}_{industry_key}"
            special_industry_groups.setdefault(group_key, []).append(
                {'code': code, 'original_name': original_name, 'cleaned_name': cleaned,
                 'money': special_avg_money.get(code, 0), 'group_type': matched_group})
        except Exception:
            continue

    if cleaned_empty_count > 0:
        log.info(f"【动态池】清洗后为空剔除 {cleaned_empty_count}只 | "
                 f"行业类别: 普通{len(normal_industry_groups)} + 特别{len(special_industry_groups)}")

    # ---------- 第五步：每个行业取成交额冠军 ----------
    final_pool_info = []
    for items in normal_industry_groups.values():
        final_pool_info.append(sorted(items, key=lambda x: x['money'], reverse=True)[0])
    for items in special_industry_groups.values():
        final_pool_info.append(sorted(items, key=lambda x: x['money'], reverse=True)[0])

    # ---------- 第六步：冠军按成交额取前 g.dynamic_pool_size 只 ----------
    final_pool_info_sorted = sorted(final_pool_info, key=lambda x: x['money'], reverse=True)
    top_n = final_pool_info_sorted[:g.dynamic_pool_size]
    g.dynamic_etf_pool = [item['code'] for item in top_n]

    # 只打印数量分组，不打印具体标的（避免刷屏）
    pool_group_counts = {}
    for item in top_n:
        gname = item.get('group_type', '普通')
        pool_group_counts[gname] = pool_group_counts.get(gname, 0) + 1
    detail = " ".join(f"{k}组{v}只" for k, v in
                      sorted(pool_group_counts.items(), key=lambda x: -x[1]))
    log.info(f"【动态池更新完成】行业冠军{len(g.dynamic_etf_pool)}只(容量{g.dynamic_pool_size}): {detail}")

    # ---------- 第七步：与静态基准池合并成当日扫描池 ----------
    merged = list(dict.fromkeys(g.base_etf_pool + g.dynamic_etf_pool))
    g.etf_pool = merged
    g.dynamic_pool_updated = context.current_dt.date()
    log.info(f"【合并池】静态{len(g.base_etf_pool)} + 动态{len(g.dynamic_etf_pool)} = {len(merged)}只"
             f"（正常/震荡期扫描池，{g.dynamic_pool_updated}更新）")


def get_ranked_etfs(context, regime):
    """按状态分流：走弱→海外池；正常/震荡→当日扫描池（静态87 + 动态Top300合并）。返回 (ranked, pool_size)。

    日志纪律：
      - 第一轮取数算动量粗排：取"动量前10"为观察组，被排除的逐个打 info 原因（含动量分）
      - 其余被排除的完全不打印（连 debug 也不打，避免刷屏）
      - 所有符合条件的标的逐条 info 打印（不截断）
    """
    if regime == '走弱期':
        pool = list(g.overseas_etf_pool)
    else:
        pool = list(g.etf_pool)

    pool = _liquidity_filter(context, pool)

    # 第一轮：取数 + 动量粗排（数据在 evaluate_buy 复用，_fetch_bars 只跑一次）。
    # current_data 一次快照复用：池循环里逐个 get_current_data() 会触发几百次全市场快照
    current_data = get_current_data()
    scored = []
    for code in pool:
        data = _fetch_bars(context, code, current_data)
        if data is None:
            continue
        mom, _, _ = calculate_momentum_score(np.array(data['close_list']), g.momentum_lookback)
        data['_mom'] = mom
        scored.append((code, data))
    scored.sort(key=lambda x: x[1]['_mom'] if x[1]['_mom'] is not None else float('-inf'),
                reverse=True)
    watch = {c for c, _ in scored[:10]}
    if scored:
        log.info(f"【{regime}观察组】动量前{min(10, len(scored))}只: "
                 + " ".join(f"#{i+1}{current_data[c].name}" for i, (c, _) in enumerate(scored[:10])))

    # 第二轮：全量评估（观察组被排除打 info 原因，其余 debug）
    results = []
    for code, data in scored:
        r = evaluate_buy(context, code, data=data, log_reject=(code in watch),
                         current_data=current_data)
        if r:
            results.append(r)
    results.sort(key=lambda x: x['total_score'], reverse=True)
    log.info(f"【{regime}排名】池{len(pool)}只 → 通过{len(results)}只" +
             (f"，前{min(10, len(results))}只: " +
              " ".join(f"#{i+1}{r['etf_name']}({r['total_score']:.0f})"
                       for i, r in enumerate(results[:10])) if results else ""))
    return results, len(pool)


# ====================================================================
# 模块5：交易（09:40 动态池 / 10:30·14:00 清僵尸仓 / 14:51 尾盘排名+买入，不择时）
# ====================================================================

def _holdings_target():
    """目标持仓数：三态统一 g.holdings_num。"""
    return int(getattr(g, 'holdings_num', 3))


def smart_order_target_value(security, target_value, context):
    """五福7.1 统一下单入口（原样移植，五福七星/五福7.1 smart_order_target_value）。

    下单前最后一道拦截（柜台拒单前先自查，防"-0股"刷单）：
      停牌(paused) / 涨停 / 跌停 / 零价 → 跳过
      手数换算(100股一手) / 交易金额 < g.min_money → 跳过
      卖出时 closeable_amount==0（T+1当天买入不可卖）→ 跳过
    _fetch_bars/_do_buy 的停牌检查是"买入决策时"，这里是"真正下单时"，
    两者间标的可能刚停牌/封板，以这里为准。"""
    current_data = get_current_data()
    security_name = get_security_name(security)

    if current_data[security].paused:
        log.info(f"{security} {security_name}: 今日停牌，跳过交易")
        return False
    if current_data[security].last_price >= current_data[security].high_limit:
        log.info(f"{security} {security_name}: 当前涨停，跳过交易")
        return False
    if current_data[security].last_price <= current_data[security].low_limit:
        log.info(f"{security} {security_name}: 当前跌停，跳过交易")
        return False

    current_price = current_data[security].last_price
    if current_price == 0:
        log.info(f"{security} {security_name}: 当前价格为0，跳过交易")
        return False

    target_amount = int(target_value / current_price)
    target_amount = (target_amount // 100) * 100
    if target_amount <= 0 and target_value > 0:
        target_amount = 100

    current_position = context.portfolio.positions.get(security, None)
    current_amount = current_position.total_amount if current_position else 0
    amount_diff = target_amount - current_amount
    trade_value = abs(amount_diff) * current_price

    if 0 < trade_value < g.min_money:
        log.info(f"{security} {security_name}: 交易金额{trade_value:.2f}小于最小交易额{g.min_money}，跳过")
        return False

    if amount_diff < 0:
        closeable_amount = current_position.closeable_amount if current_position else 0
        if closeable_amount == 0:
            log.info(f"{security} {security_name}: 当天买入不可卖出(T+1)")
            return False
        amount_diff = -min(abs(amount_diff), closeable_amount)

    if amount_diff != 0:
        order_result = order(security, amount_diff)
        if order_result:
            if amount_diff > 0:
                log.info(f"📦 买入{security} {security_name}，数量: {amount_diff}，价格: {current_price:.3f}")
            else:
                log.info(f"📤 卖出{security} {security_name}，数量: {abs(amount_diff)}，价格: {current_price:.3f}")
            return True
        else:
            log.warning(f"下单失败: {security} {security_name}，数量: {amount_diff}")
            return False
    return False


def _do_buy(context, entry):
    """买入建档（14:51 尾盘买入用）。entry = {etf, pattern, regime}。
    停牌/无价不建档返回 False；建档后 buy_date=今日 → 当日买入冷却自动生效。"""
    code = entry['etf']
    if g.position_monitor.get(code, {}).get('pending_exit'):
        return False
    cur = get_current_data()[code]
    if cur.paused or cur.last_price is None or cur.last_price <= 0:
        log.info(f"⏸ 【买入跳过】{get_security_name(code)} 停牌/无价")
        return False
    price = float(cur.last_price)
    regime = entry.get('regime') or getattr(g, 'market_regime', '震荡期')
    # 固定止损线：买入时取 今日(day_low)/昨日/前日 三日最低价的最低点 + 0.5×ATR，
    # 买入后定住永不移动（不像ATR/移动止损随最高价上移），是最底层的防线。
    # "刚买入短线走坏"的快速认错：三日最低是最近的价格地板，+0.5×ATR 把防线抬到
    # 地板上方半个波动 —— 价格跌回地板区域（走坏）就卖，不等 k×ATR 慢慢磨
    fixed_stop = None
    if g.fixed_stop_enabled:
        try:
            hf = attribute_history(code, 30, '1d', ['close', 'high', 'low'], skip_paused=False)
            if hf is not None and len(hf) >= g.atr_period + 2:
                dfh = hf[hf.index < pd.Timestamp(context.current_dt.date())]  # 去掉今日bar（如有）
                lows = [float(x) for x in dfh['low'].values[-2:]]  # 昨日、前日最低
                day_low = float(getattr(cur, 'day_low', 0) or 0)
                if day_low > 0:
                    lows.append(day_low)  # 今日最低（盘中实时）
                if len(lows) >= 2:
                    atr = _compute_atr({'closes': dfh['close'].values.astype(float),
                                        'highs': dfh['high'].values.astype(float),
                                        'lows': dfh['low'].values.astype(float),
                                        'price': price})
                    if atr is not None:
                        fixed_stop = min(lows) + g.fixed_stop_atr_multiple * atr
        except Exception as e:
            log.debug(f"固定止损计算失败 {code}: {e}")
    info = {
        'buy_date': context.current_dt.date(),
        'buy_price': price,
        'regime_at_buy': regime,
        'highest': price,
        'pattern': entry.get('pattern', '统一条件·斜率企稳收阳'),
        'fixed_stop': fixed_stop,     # 固定止损线（买入时定住，永不移动；None=未启用/数据不足）
    }
    g.position_monitor[code] = info
    log.info(f"📋 【建档】{get_security_name(code)} 买入状态【{regime}】 "
             f"成本≈{price:.3f} 止损k="
             f"{g.atr_stop_k_normal if regime=='正常期' else g.atr_stop_k_oscillation if regime=='震荡期' else g.atr_stop_k_weak}"
             + (f" 固定止损={fixed_stop:.3f}" if fixed_stop else " 固定止损=无(数据不足)"))
    return True


def tail_buy_routine(context):
    """14:51 尾盘统一买入：排名 + 买入都在此执行（不择时）。

    排名用 14:51 接近收盘的实时数据（动态池在 09:40 早盘更新、僵尸仓 10:30/14:00 已清）——
    尾盘现取排名最贴近次日开盘实际；如果 13:10 就排名，到 14:51 已过 1.5 小时，
    盘中变化会让排名失真。

    买入纪律：
      - 空位 = g.holdings_num - 有效持仓（有档案且非待清仓）
      - 每只 = 总资金 1/holdings_num
      - 当日已卖出（监控卖出）的标的不再买回，防"卖了又买"打脸循环
      - 不择时：无趋势确认，直接按排名买入
    """
    regime = getattr(g, 'market_regime', '震荡期')
    log.info(f"\n{'='*60}")
    log.info(f"【14:51 尾盘排名+买入】{context.current_dt.strftime('%Y-%m-%d')} 市场状态【{regime}】")
    ranked, _ = get_ranked_etfs(context, regime)  # 现取实时排名（接近收盘数据）
    today = context.current_dt.date()

    # 当日已卖出的标的不再买回（防打脸）
    blocked = g.sold_today.get(today, set())
    if blocked:
        ranked = [r for r in ranked if r['etf'] not in blocked]

    # 有效持仓 = 有档案且非待清仓（pending_exit 占用的空位要释放出来）
    current_holdings = [sec for sec, pos in context.portfolio.positions.items()
                        if pos.total_amount > 0
                        and not g.position_monitor.get(sec, {}).get('pending_exit')]

    # 无合格标的 → 开关控制（g.no_rank_clear_enabled）：
    #   开 = 清仓（txt旧版防守底线：全池无强势标的可持有，全卖）
    #   关 = 保持持仓不动（卖出只交盘中监控）
    if not ranked:
        if g.no_rank_clear_enabled:
            for sec in current_holdings:
                cost = context.portfolio.positions[sec].avg_cost
                cur = get_current_data()[sec].last_price
                pct = (cur / cost - 1) * 100 if cost > 0 else 0
                smart_order_target_value(sec, 0, context)
                g.position_monitor.pop(sec, None)
                log.info(f"【清仓】{get_security_name(sec)} 盈亏{pct:+.2f}% → 无标的通过筛选")
            if not current_holdings:
                log.info("【空仓】无标的通过筛选")
        else:
            if current_holdings:
                log.info(f"【无标的通过筛选】保持持仓{len(current_holdings)}只不动，等盘中监控卖出")
            else:
                log.info("【空仓】无标的通过筛选")
        return

    n_hold = _holdings_target()
    slots = n_hold - len(current_holdings)
    if slots <= 0:
        log.info(f"【尾盘买入】持仓已满{n_hold}只，无空位")
        return
    per_position = context.portfolio.total_value / n_hold  # 每只 = 总资金 1/holdings_num

    bought = 0
    for t in ranked:
        if bought >= slots:
            break
        if t['etf'] in current_holdings or t['etf'] in blocked:
            continue
        if g.position_monitor.get(t['etf'], {}).get('pending_exit'):
            continue  # 待清仓的标的（还有残留仓位），不买入
        entry = {'etf': t['etf'], 'pattern': t['pattern'], 'regime': regime}
        log.info(f"【尾盘买入】{get_security_name(t['etf'])} 目标{per_position:.0f}元 | {t['pattern']}")
        if _do_buy(context, entry):
            smart_order_target_value(t['etf'], per_position, context)
            bought += 1
    if bought == 0:
        log.info("【尾盘买入】排名中无未持仓的合格标的，保持空位")

    # 尾盘持仓总结：只打印持仓盈亏/成本，不啰嗦
    holders = [sec for sec, pos in context.portfolio.positions.items() if pos.total_amount > 0]
    if holders:
        log.info("【尾盘持仓】")
        for sec in holders:
            pos = context.portfolio.positions[sec]
            cur = get_current_data()[sec].last_price
            cost = pos.avg_cost
            pct = (cur / cost - 1) * 100 if cost > 0 else 0
            log.info(f"  {get_security_name(sec)} 成本{cost:.3f} 现价{cur:.3f} 盈亏{pct:+.2f}%")
    else:
        log.info("【尾盘持仓】空仓")


def zombie_clear_routine(context):
    """僵尸仓清除（10:30 / 14:00 各跑一次）：不排名不买入。

    清理对象：有持仓但无档案（孤儿仓）或上次没卖完（pending_exit）→ 强制卖出。
    10:30 早盘先清一遍（开盘没卖掉的残留仓位别拖过午盘）；
    14:00 再清一遍，赶在 14:51 尾盘买入前释放空位（pending_exit 占用的空位要放出来）。
    动态池更新在 09:40 判市时做，排名与买入统一在 14:51 尾盘（tail_buy_routine）。
    """
    today = context.current_dt.date()
    cleared = 0
    for sec, pos in list(context.portfolio.positions.items()):
        if pos.total_amount <= 0:
            continue
        info = g.position_monitor.get(sec)
        if info is None:
            smart_order_target_value(sec, 0, context)
            g.sold_today.setdefault(today, set()).add(sec)
            log.info(f"🧟 【僵尸仓清除】{get_security_name(sec)} 无档案残留仓位"
                     f"({pos.total_amount}份)，强制卖出")
            cleared += 1
            continue
        if info.get('pending_exit'):
            smart_order_target_value(sec, 0, context)
            g.sold_today.setdefault(today, set()).add(sec)
            log.info(f"🧟 【僵尸仓清除】{get_security_name(sec)} 上次未卖完"
                     f"({pos.total_amount}份)，继续卖出")
            cleared += 1

    # 有效持仓 = 有档案且非待清仓（pending_exit 占用的空位要释放出来）
    current_holdings = [sec for sec, pos in context.portfolio.positions.items()
                        if pos.total_amount > 0
                        and not g.position_monitor.get(sec, {}).get('pending_exit')]
    n_hold = int(getattr(g, 'holdings_num', 3))
    slots = n_hold - len(current_holdings)
    log.info(f"【{context.current_dt.strftime('%H:%M')} 僵尸仓】清除{cleared}个，"
             f"持仓{len(current_holdings)}/{n_hold} 空位{slots}个"
             f"（14:51 尾盘现取排名补足，每只=总资金1/{n_hold}）")


# ====================================================================
# 模块6：持仓监控（动态ATR止损 / 移动止损 / 单日≥2×ATR卖 / 滞涨卖）
#   每笔持仓买入即建档（记录买入时市场状态），盘中 every_bar 监控：
#   止损线 = max(买入价 - k×ATR, 最高价×(1-trail_pct))
#   k 按【买入时状态】区分：正常期2.0 / 震荡期1.5 / 走弱期2.0
# ====================================================================

def _compute_atr(data, period=None):
    """日线ATR：TR=MAX(H-L,|H-PC|,|L-PC|)，MA(TR, period)。
    今日 H/L 盘中未知，用 last_price 近似（最后一根TR略低估，可接受）。"""
    period = period or g.atr_period
    closes = list(data['closes'])
    highs = list(data['highs'])
    lows = list(data['lows'])
    price = data['price']
    closes.append(price)
    highs.append(max(price, highs[-1]))
    lows.append(min(price, lows[-1]))
    n = len(closes)
    if n < period + 1:
        return None
    trs = []
    prev_c = closes[0]
    for i in range(1, n):
        h, l = highs[i], lows[i]
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
        prev_c = closes[i]
    return float(np.mean(trs[-period:]))


def _stop_line_for(info, atr):
    """动态止损线 = max(最高价 − k×ATR, 最高价×(1−trail_pct))。按买入时状态取 k。

    ATR 止损以【每日最高价】为基准动态变化：价格创新高 → 止损线跟着上移，
    浮盈越滚越大，止损位也越抬越高（保浮盈，不回到买入价）。
    刚买入时 highest=买入价，即初始止损 = 买入价 − k×ATR。
    """
    k = {'正常期': g.atr_stop_k_normal,
         '震荡期': g.atr_stop_k_oscillation,
         '走弱期': g.atr_stop_k_weak}.get(info['regime_at_buy'], 3.0)
    highest = info['highest']
    # 移动止损无条件生效（已去掉"盈利≥5%才激活"前置）：从最高价回撤 trail_pct（与 k×ATR 取更紧）
    stop = max(highest - k * atr, highest * (1 - g.trail_pct))
    return stop


def _exit_position(context, code, reason, info):
    """卖出 + 清理档案（不立即补位）。

    当日卖出标的全天禁止买回（sold_today），防"卖了又买"打脸循环。
    卖出腾出的空位统一由 14:51 尾盘买入（tail_buy_routine）按当日排名补足。
    若下单后没卖完（停牌/跌停/流动性）→ 保留档案标记 pending_exit，后续继续清。
    """
    cur = get_current_data()[code].last_price
    buy = info['buy_price']
    gain = (cur / buy - 1) * 100 if buy > 0 else 0.0
    smart_order_target_value(code, 0, context)
    log.info(f"🛑 【监控卖出】{get_security_name(code)} 原因={reason}")
    log.info(f"    数据: 现价{cur:.3f} 成本≈{buy:.3f} 盈亏{gain:+.2f}% "
             f"持仓最高{info.get('highest', cur):.3f} 买入状态={info['regime_at_buy']}")

    # 没卖完（停牌/跌停/流动性差）→ 标记 pending_exit 继续清，不补位
    pos = context.portfolio.positions.get(code)
    if pos is not None and pos.total_amount > 0:
        info['pending_exit'] = True
        g.position_monitor[code] = info
        log.info(f"⚠️ 【未卖完】{get_security_name(code)} 剩{pos.total_amount}份，"
                 f"标记待清仓，稍后/次日继续卖出")
        return

    g.position_monitor.pop(code, None)
    today = context.current_dt.date()
    g.sold_today.setdefault(today, set()).add(code)
    log.info("⏳ 【监控卖出】不立即补位，空位由 14:51 尾盘买入按当日排名补足")


def check_stops(context):
    """盘中持仓监控（every_bar 每分钟触发）。"""
    now = context.current_dt.strftime('%H:%M')
    if not ('09:30' <= now <= '14:57'):
        return
    if not g.position_monitor:
        return
    current_data = get_current_data()  # 一次快照，循环内复用
    for code in list(g.position_monitor.keys()):
        pos = context.portfolio.positions.get(code)
        if pos is None or pos.total_amount <= 0:
            # 仓位已空（含 pending_exit 卖完）：今日不再买回
            g.sold_today.setdefault(context.current_dt.date(), set()).add(code)
            g.position_monitor.pop(code, None)
            continue
        info = g.position_monitor[code]
        # 僵尸仓清除：上次没卖完的，每分钟继续尝试卖出直到清光。
        # 停牌检查（与PT版同步）：停牌期间柜台拒单（日志"-0股"刷单），直接跳过等复牌。
        if info.get('pending_exit'):
            cur = current_data[code]
            if cur.paused:
                log.info(f"🧟 【清仓重试】{get_security_name(code)} 停牌中，跳过（复牌后继续）")
                continue
            smart_order_target_value(code, 0, context)
            log.info(f"🧟 【清仓重试】{get_security_name(code)} 继续卖出 "
                     f"(剩{pos.total_amount}份)")
            continue
        data = _fetch_bars(context, code, current_data)
        if data is None:
            continue
        info['highest'] = max(info['highest'], data['price'])
        prev_close = float(data['closes'][-1])
        today = context.current_dt.date()

        # 当日买入冷却：14:51 尾盘刚买入的票当天不再监控卖出（次日才开始）
        # 防"买完5分钟就被滞涨/止损卖出"的反复打脸
        if info['buy_date'] == today:
            continue
        # 持仓天数计数（按日去重，check_stops 每分钟跑同一天只 +1；买入当天冷却不计，次日=1）
        if info.get('last_count_date') != today:
            info['days_held'] = info.get('days_held', 0) + 1
            info['last_count_date'] = today
        buy_gain = data['price'] / info['buy_price'] - 1 if info['buy_price'] > 0 else 0.0

        # ATR（供 1)单日≥2×ATR 与 4)止损线 共用；取不到则跳过今日监控）
        atr = _compute_atr(data)
        if atr is None:
            continue

        # 1) 单日涨幅 ≥ 2×ATR 卖出（替代原固定7%暴涨卖）：波动大时阈值自动变宽
        if g.atr_surge_exit_enabled and prev_close > 0:
            day_pct = data['price'] / prev_close - 1
            threshold = g.atr_surge_multiple * atr / prev_close
            if day_pct >= threshold:
                _exit_position(context, code,
                               f'单日涨幅{day_pct*100:.1f}%≥{g.atr_surge_multiple}×ATR', info)
                continue
        # 2) 5日斜率过陡 + 滞涨：A5>45° 且 当日涨幅 < -0.3% → 顶部滞涨出货
        #    滞涨=真跌超0.3%（微涨/平盘不再算滞涨，避免把正常盘整误杀）
        #    无盈利限制：亏损持仓同样触发（斜率陡+真跌=趋势终结，一律出货）
        if g.slope_surge_exit_enabled:
            angles = _fetch_slope(data)
            if angles is not None:
                day_pct2 = data['price'] / prev_close - 1 if prev_close > 0 else 0.0
                if angles['a5'] > g.slope_surge_angle and day_pct2 < g.slope_surge_stagnant_pct:
                    _exit_position(context, code,
                                   f'A5={angles["a5"]:.1f}°过陡+滞涨{day_pct2*100:.2f}%', info)
                    continue
        # 2.5) 刚买入短线走坏：买入后 g.slope_decay_window_days 个交易日内 A5 持续衰减 → 卖出
        #      A5 持续衰减 = 从买入日逐日递减（买入日>次日>…>今日）：买入时 A5 是企稳回升的，
        #      买完又开始连续衰减 = 企稳失败、走坏，不等价格跌到固定止损线提前认错。
        #      窗口从买入日起算（取 days_held+2 天，切掉买入日前一天）—— 修复前误把买入日前
        #      一天算进窗口，而买入日 A5 回升（今日>昨日），首项恒不成立，条件永不触发
        if g.slope_decay_exit_enabled and info.get('days_held', 0) <= g.slope_decay_window_days:
            s5 = _angle_series(data['close_list'], 5, info['days_held'] + 2)
            seg = s5[1:]  # 从买入日开始（s5[0] 是买入日前一天，仅用于对齐）
            if (all(x is not None for x in seg)
                    and all(seg[i] > seg[i + 1] for i in range(len(seg) - 1))):
                _exit_position(context, code,
                               f'刚买入A5持续衰减 {"→".join(f"{x:+.1f}°" for x in seg)}',
                               info)
                continue
        # 3) 累计止盈：自买入涨幅 ≥ profit_take_pct
        if g.profit_take_enabled and buy_gain >= g.profit_take_pct:
                _exit_position(context, code, f'累计盈利{buy_gain*100:.0f}%止盈', info)
                continue
        # 4) 动态ATR止损 / 移动止损
        stop = _stop_line_for(info, atr)
        if data['price'] <= stop:
            _exit_position(context, code,
                           f'跌破止损线{stop:.3f}(ATR={atr:.3f} '
                           f'状态k={g.atr_stop_k_normal if info["regime_at_buy"]=="正常期" else g.atr_stop_k_oscillation if info["regime_at_buy"]=="震荡期" else g.atr_stop_k_weak})',
                           info)
            continue
        # 4.5) 固定止损：买入时定住的三日最低价+0.5×ATR，永不移动（低于它无条件走人）
        fixed_stop = info.get('fixed_stop')
        if g.fixed_stop_enabled and fixed_stop and data['price'] <= fixed_stop:
            _exit_position(context, code, f'跌破固定止损{fixed_stop:.3f}(三日最低+0.5×ATR)', info)
            continue


# ====================================================================
# 模块7：状态归因统计（收盘后）
# ====================================================================

def after_close_stats(context):
    """各状态日收益/胜率统计（移植五福51 简版）。"""
    regime = getattr(g, 'market_regime', '震荡期')
    g.regime_day_counts[regime] += 1
    g.prev_eod = getattr(g, 'prev_eod', None)
    tv = float(context.portfolio.total_value)
    if g.prev_eod and g.prev_eod > 0:
        ret = tv / g.prev_eod - 1
        if ret > 1e-9:
            g.regime_win_counts[regime] += 1
        elif ret < -1e-9:
            g.regime_loss_counts[regime] += 1
        else:
            g.regime_flat_counts[regime] += 1
        if ret >= 0:
            g.regime_sum_pos_daily_ret[regime] += ret
        else:
            g.regime_sum_neg_daily_ret[regime] += ret
        g.regime_return_factors[regime] *= (1 + ret)
    g.prev_eod = tv


def log_regime_dashboard(context):
    if context.current_dt.date() != context.run_params.end_date:
        return
    log.info("\n【三态归因·全样本汇总】")
    for r in ('正常期', '震荡期', '走弱期'):
        n = g.regime_day_counts[r]
        if n == 0:
            log.info(f"  {r}: 无样本")
            continue
        w, l, f_ = g.regime_win_counts[r], g.regime_loss_counts[r], g.regime_flat_counts[r]
        cum = g.regime_return_factors[r]
        total = w + l + f_
        win_rate = w / total * 100 if total else 0
        log.info(f"  {r}: {n}日 | 胜率{win_rate:.1f}% ({w}胜/{l}负/{f_}平) | "
                 f"累计复利{cum*100:+.1f}% | 日胜均{ g.regime_sum_pos_daily_ret[r]/max(w,1)*100:.3f}% "
                 f"日败均{g.regime_sum_neg_daily_ret[r]/max(l,1)*100:.3f}%")


# ====================================================================
# 模块8：初始化
# ====================================================================

def initialize(context):
    set_option('avoid_future_data', True)
    set_option('use_real_price', True)
    set_slippage(PriceRelatedSlippage(0.0001), type='fund')
    set_order_cost(OrderCost(open_tax=0, close_tax=0,
                             open_commission=0.0005, close_commission=0.0005,
                             close_today_commission=0, min_commission=5), type='fund')
    set_benchmark('000300.XSHG')
    log.set_level('order', 'error')
    log.set_level('system', 'error')

    log.info("=" * 60)
    log.info("【咕咕嘎嘎ETF策略 v3.0 — 统一买点 × 池子分流】初始化")
    log.info("=" * 60)

    # ========== 池 ==========
    # A股+港全池（正常/震荡期）静态基准87只（含港股/行业/宽基，海外少量混入由评分竞争）
    # 每日09:40(判市后) update_dynamic_pool 将动态池(行业冠军Top300)合并进 g.etf_pool 作为当日扫描池
    g.etf_pool = [
        # 科技 (半导体/AI/软件全链)
        '513310.XSHG', '159516.XSHE', '561980.XSHG', '562590.XSHG', '159995.XSHE',
        '588170.XSHG', '159732.XSHE', '515880.XSHG', '159819.XSHE', '159363.XSHE',
        '516510.XSHG', '515050.XSHG', '159852.XSHE', '159998.XSHE',
        # 电力/电网
        '159611.XSHE', '159326.XSHE',
        # 机器人
        '562500.XSHG',
        # 新能源/储能
        '516160.XSHG', '515790.XSHG', '159755.XSHE', '159566.XSHE',
        # 卫星/军工/高端制造
        '159206.XSHE', '512660.XSHG', '159227.XSHE', '159667.XSHE', '159638.XSHE', '515030.XSHG',
        # 港股
        '513090.XSHG', '513750.XSHG', '513190.XSHG', '513630.XSHG', '510900.XSHG',
        '513180.XSHG', '513330.XSHG', '159605.XSHE', '513120.XSHG', '159892.XSHE',
        '513970.XSHG', '159323.XSHE',
        # 医药
        '159992.XSHE', '512010.XSHG', '512170.XSHG', '159883.XSHE',
        # 日经纳指/海外（混入全池，走弱期另走海外池）
        '513520.XSHG', '513100.XSHG', '159509.XSHE', '513400.XSHG', '513500.XSHG',
        '513030.XSHG', '520830.XSHG', '159502.XSHE', '159529.XSHE',
        # 宽基/红利/转债
        '159915.XSHE', '588080.XSHG', '512050.XSHG', '563300.XSHG',
        '512890.XSHG', '510880.XSHG', '511380.XSHG',
        # 化工/原油/豆粕/煤炭/油气/周期
        '159870.XSHE', '501018.XSHG', '561360.XSHG', '159985.XSHE', '515220.XSHG',
        '159518.XSHE', '515210.XSHG',
        # 黄金/白银/有色
        '518880.XSHG', '517520.XSHG', '161226.XSHE', '512400.XSHG',
        '560860.XSHG', '562800.XSHG', '516150.XSHG', '561330.XSHG',
        # 银行/证券/金融科技
        '512800.XSHG', '512880.XSHG', '159851.XSHE',
        # 消费/农业/传媒/其它
        '159928.XSHE', '515170.XSHG', '512690.XSHG', '159766.XSHE', '159865.XSHE',
        '159825.XSHE', '159869.XSHE', '512980.XSHG', '512200.XSHG', '513360.XSHG',
    ]
    g.base_etf_pool = g.etf_pool[:]      # 静态基准池（动态池每日合并的基准，自身不变）

    # 动态池（移植五福 update_sector_pool）：每日全市场行业冠军，正常/震荡期与静态池合并
    g.dynamic_pool_enabled = True        # 动态池开关
    g.dynamic_pool_size = 300            # 动态池容量（每行业成交额冠军，取前300）
    g.dynamic_etf_pool = []              # 当日动态池（行业冠军，按成交额降序）
    g.dynamic_pool_updated = None        # 最近一次动态池更新日期

    # 海外池（走弱期专用，不买A股）：五福51 global_etf_pool 剔除纯债券类
    g.overseas_etf_pool = [
        # 大宗商品
        '518880.XSHG',  # 黄金ETF
        '501018.XSHG',  # 南方原油
        '161226.XSHE',  # 国投白银LOF
        '159985.XSHE',  # 豆粕ETF
        '159980.XSHE',  # 有色ETF大成
        # 海外市场
        '513310.XSHG',  # 中韩芯片
        '159518.XSHE',  # 标普油气ETF嘉实
        '159509.XSHE',  # 纳指科技ETF景顺
        '513100.XSHG',  # 纳指ETF
        '513520.XSHG',  # 日经ETF
        '513500.XSHG',  # 标普500
        '159502.XSHE',  # 标普生物科技ETF嘉实
        '513400.XSHG',  # 道琼斯
        '513030.XSHG',  # 德国ETF
        '513290.XSHG',  # 纳指生物
        '520830.XSHG',  # 沙特ETF
        '159529.XSHE',  # 标普消费ETF景顺
        '164824.XSHE',  # 印度基金LOF
        '513850.XSHG',  # 美国50ETF
        '513080.XSHG',  # 法国ETF
        '513730.XSHG',  # 东南亚ETF
        # 债券类（默认剔除，开 g.overseas_include_bond 启用）
        # '511380.XSHG',  # 可转债ETF
        # '511010.XSHG',  # 国债ETF
        # '511220.XSHG',  # 城投债ETF
    ]
    if getattr(g, 'overseas_include_bond', False):
        g.overseas_etf_pool += ['511380.XSHG', '511010.XSHG', '511220.XSHG']


    # ========== 模块1：6指数法参数（移植五福51） ==========
    g.market_regime = '震荡期'
    g.regime_switch_confirm_days = 2
    g.regime_switch_pending_raw = None
    g.regime_switch_pending_streak = 0
    g.regime_last_change_date = None
    g.normal_ma_lookback = 10
    g.regime_ma20_lookback = 20
    g.regime_weak_below_ma20_min = 4
    g.regime_normal_above_ma10_min = 4

    # ========== 模块2：均线角度斜率（统一买入条件） ==========
    g.pullback_lookback = 5            # 回调确认窗口（近N日 A5 整体趋势向下：起点>昨日）
    g.pullback_turn_positive = False   # 是否要求 A5 已转正才算企稳（默认：回升即可）
    g.require_yang_line = True         # 收阳线才买（现价 > 今日开盘）

    # ========== 模块3/4：动量与过滤（沿用2.2，前4条默认关闭） ==========
    g.momentum_lookback = 20
    g.momentum_halflife = 20
    g.r2_min = 0.4                     # 统一 R² 门槛（企稳低吸类标的线性度放宽）
    g.filter_3d_drop_enabled = False   # 过滤#1 近3日单日跌幅<4%（默认关）
    g.momentum_filter_lookback = 5
    g.max_5d_momentum = 100
    g.filter_5d_momentum_enabled = False  # 过滤#2 5日动量≤100（默认关）
    g.max_20d_momentum = 100
    g.filter_20d_momentum_enabled = False  # 过滤#3 20日动量≤100（默认关）
    g.momentum_3d_lookback = 3
    g.min_3d_momentum = 0
    g.filter_3d_momentum_enabled = False   # 过滤#4 3日动量≥0（默认关）

    # ========== 模块6：交易 ==========
    g.holdings_num = 3                 # 持仓3只（每只=总资金1/3；改1则单只满仓）
    g.min_avg_money = 2e7              # 近3日日均成交额门槛（2000万）
    g.min_money = 10                   # 单笔最小交易金额（smart_order_target_value 用，五福口径）
    g.overseas_include_bond = False    # 走弱期海外池是否含债券类

    # ========== 模块6：持仓监控（买入即建档，盘中监控） ==========
    g.position_monitor = {}            # code -> {buy_date, buy_price, regime_at_buy, highest}
    g.sold_today = {}                  # date -> set(code) 当日已卖出（尾盘买入禁止买回同一只）
    g.atr_period = 14                  # ATR周期
    g.atr_stop_k_normal = 2.0          # 正常期 ATR倍数：趋势给空间
    g.atr_stop_k_oscillation = 1.5     # 震荡期 ATR倍数：低吸严格
    g.atr_stop_k_weak = 2.0            # 走弱期(海外) ATR倍数：海外波动大给宽
    g.trail_pct = 0.06                 # 从最高价回撤6%止损（无条件生效，不再等盈利≥5%）
    g.fixed_stop_enabled = True        # 固定止损开关：买入时定住的三日最低+0.5×ATR，永不移动
    g.fixed_stop_atr_multiple = 0.5    # 固定止损ATR偏移：三日最低价再上移0.5×ATR（走坏就卖，不等k×ATR磨）
    g.atr_surge_exit_enabled = True    # 单日≥2×ATR卖出开关（替代原固定7%暴涨卖）
    g.atr_surge_multiple = 2.0         # ATR倍数：单日盘中涨幅≥2×ATR/昨收 卖出
    g.slope_surge_exit_enabled = True  # 5日斜率过陡+滞涨卖出开关
    g.slope_surge_angle = 45.0         # A5 角度阈值（45°≈1%/日，警戒线）
    g.slope_surge_stagnant_pct = -0.003 # 滞涨判定：当日涨幅 < -0.3%（真跌才算滞涨，微涨/平盘不再误判）
    g.slope_decay_exit_enabled = True  # 刚买入短线走坏：买入后N日内A5持续衰减卖出开关
    g.slope_decay_window_days = 3      # 持续衰减窗口：买入后N个交易日内生效（买入当天冷却不计）
    g.profit_take_enabled = True       # 累计止盈开关
    g.profit_take_pct = 0.30           # 自买入累计涨幅≥30%卖出
    g.no_rank_clear_enabled = False    # 无标的通过筛选时清仓（True=txt旧版防守底线全卖；False=保持持仓不动，卖出只交盘中监控）

    # ========== 模块7：状态归因 ==========
    g.regime_day_counts = {'正常期': 0, '震荡期': 0, '走弱期': 0}
    g.regime_return_factors = {'正常期': 1.0, '震荡期': 1.0, '走弱期': 1.0}
    g.regime_win_counts = {'正常期': 0, '震荡期': 0, '走弱期': 0}
    g.regime_loss_counts = {'正常期': 0, '震荡期': 0, '走弱期': 0}
    g.regime_flat_counts = {'正常期': 0, '震荡期': 0, '走弱期': 0}
    g.regime_sum_pos_daily_ret = {'正常期': 0.0, '震荡期': 0.0, '走弱期': 0.0}
    g.regime_sum_neg_daily_ret = {'正常期': 0.0, '震荡期': 0.0, '走弱期': 0.0}
    g.prev_eod = None

    # ========== 定时任务 ==========
    run_daily(check_positions, time='before_open')
    run_daily(resolve_market_regime, time='09:40')   # 判市（全日有效）+ 动态池早盘更新
    run_daily(zombie_clear_routine, time='10:30')    # 僵尸仓清除①（开盘残留仓位别拖过午盘）
    run_daily(zombie_clear_routine, time='14:00')    # 僵尸仓清除②（尾盘买入前释放空位）
    run_daily(tail_buy_routine, time='14:51')        # 14:51 尾盘现取排名 + 统一买入（不择时）
    run_daily(check_stops, time='every_bar')         # 盘中持仓监控（每分钟）
    run_daily(after_close_stats, time='after_close') # 状态归因
    run_daily(log_regime_dashboard, time='after_close')  # 回测末日汇总

    log.info(f"池: A股+港静态{len(g.base_etf_pool)}只 + 动态{g.dynamic_pool_size}只(行业冠军,每日更新,"
             f"{'开' if g.dynamic_pool_enabled else '关'}) | 海外{len(g.overseas_etf_pool)}只 | "
             f"持仓{g.holdings_num}只×{100/g.holdings_num:.0f}%仓")
    log.info(f"6指数法: 走弱≥{g.regime_weak_below_ma20_min}/6破MA20 | 正常≥{g.regime_normal_above_ma10_min}/6站上MA10 "
             f"| 确认{g.regime_switch_confirm_days}日（仅分流池子）")
    log.info(f"统一买入: A10>0 + A20中期趋势 + 5日斜率下跌后企稳(近{g.pullback_lookback}日趋势向下,今日回升"
             f"{'且转正' if g.pullback_turn_positive else ''}) + 收阳线{'(强制)' if g.require_yang_line else ''} + R²≥{g.r2_min}"
             f" | 跌幅/动量上限过滤: {'开' if any([g.filter_3d_drop_enabled, g.filter_5d_momentum_enabled, g.filter_20d_momentum_enabled, g.filter_3d_momentum_enabled]) else '关(仅R²+成交额)'}")
    log.info(f"监控卖出: 单日≥{g.atr_surge_multiple}×ATR / A5>{g.slope_surge_angle:.0f}°真跌滞涨(<{g.slope_surge_stagnant_pct*100:.1f}%)"
             f" / 刚买入{g.slope_decay_window_days}日内A5持续衰减"
             f" / 累计止盈{g.profit_take_pct*100:.0f}% / ATR止损(k={g.atr_stop_k_normal}/{g.atr_stop_k_oscillation}/{g.atr_stop_k_weak})"
             f" / 移动回撤{g.trail_pct*100:.0f}% / 固定止损(三日最低+{g.fixed_stop_atr_multiple}×ATR)")
    log.info("【咕咕嘎嘎 v3.0】初始化完成")


# ====================================================================
# 开盘检查
# ====================================================================

def check_positions(context):
    log.info(f"【开盘】{context.current_dt.strftime('%Y-%m-%d')}")
