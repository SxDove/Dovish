# ====================================================================
# 咕咕嘎嘎 ETF 策略 v3.1 — 性格分池 × 各池专属打法
# 聚宽(JoinQuant) | 持仓4只(主线2+慢牛1+防守1) | 10:30·14:00 清僵尸仓 / 14:51 尾盘分池买入
#
# [v3.1 改动]（基于 v3.0，研究结论：斜率研究报告 5.2 融合策略 + 粘合度/交叉研究）
#   1. 关闭动态池子（dynamic_pool_enabled=False，update_dynamic_pool 不再调用；
#      6指数判市停用，市场状态固定'正常期'，resolve_market_regime 保留未用）
#   2. 静态大池(87只)按性格拆四池，各配专属打法（回测 gugu3_1_test.py，2:1:1加权超额+16%）：
#      主线池(成长波动44只)  宽松C1C2(A10>0 + A20>0或增长) × S0+S1暴涨+ATR+D2     +8.7%~+18.6%(持有-11.2%)
#      慢牛池(消费慢牛18只)  温和金叉(A5上穿A10且0°<A5<45°) × S0+死叉+ATR+D2       -1.5%(持有-11.3%，四变体最优)
#      防守池(防守稳健5只)   粘合V3(spread<10°) × S0+spread>40+死叉A5<0+ATR+D2      +28.2%(持有+12.2%)
#      周期池(周期脉冲20只)  默认禁用（研究结论：周期组无有效打法，剔除）
#   3. 关掉建议关掉的：C3 回调企稳、C4 收阳线（宽松C1C2 16.2% > 三件套5.6% > 全五件8.2%）
#      关掉建议关掉的卖出：S2 A5>45°滞涨（卖出越加越差 11.4% < 单加ATR 16.2%）、S4 止盈30%
#   4. 增加建议增加的：D2 加速止损（A5单日暴跌>20°离场，9套ATR参数下全正贡献）
# [基底] 咕咕嘎嘎2.2：五福式动量评分(年化×R²) + 硬过滤 + 自然换仓
# [均线角度斜率] TDX: K=LN(MA/REF(MA,1)) → ANG=ATAN(K×100)×57.2958 → A=MA(ANG,2)
#   A5=段斜率(短)，A10/A20=趋势斜率
# [卖出] 盘中监控(所有池统一)：
#   1) 单日≥2×ATR卖(S1) 2.5) 刚买入A5持续衰减卖(3日内,S3) 2.6) D2加速止损(A5单日跌>20°)
#   2.7) 池特有: 慢牛池A5死叉A10卖 / 防守池spread>40°或死叉且A5<0卖
#   4) 动态ATR+移动止损(买入时状态固定正常期k=2.0, trail 6%) 4.5) 固定止损(三日最低+0.5×ATR)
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

# ── v3.1 性格分池（静态大池87只按性格拆分，动态池已关闭）──
# 主线池=成长波动(科技/机器人/新能源/卫星军工/港股科技/海外长牛/宽基)
# 慢牛池=消费慢牛(消费/医药/红利/港股消费)
# 防守池=防守稳健(电力/黄金白银/银行)
# 周期池=周期脉冲(周期/有色矿业/证券金融/地产，默认禁用——研究结论无有效打法)
POOLS = {
    'main': [
        # 科技 (半导体/AI/软件全链)
        '513310.XSHG', '159516.XSHE', '561980.XSHG', '562590.XSHG', '159995.XSHE',
        '588170.XSHG', '159732.XSHE', '515880.XSHG', '159819.XSHE', '159363.XSHE',
        '516510.XSHG', '515050.XSHG', '159852.XSHE', '159998.XSHE',
        # 机器人
        '562500.XSHG',
        # 新能源/储能
        '516160.XSHG', '515790.XSHG', '159755.XSHE', '159566.XSHE',
        # 卫星/军工/高端制造
        '159206.XSHE', '512660.XSHG', '159227.XSHE', '159667.XSHE', '159638.XSHE', '515030.XSHG',
        # 港股科技（恒指科技/恒生互联/中概互联/港股汽车）
        '513180.XSHG', '513330.XSHG', '159605.XSHE', '159323.XSHE',
        # 海外长牛（纳指/标普/日经/道指/德/沙特/标普生物/标普消费）
        '513520.XSHG', '513100.XSHG', '159509.XSHE', '513400.XSHG', '513500.XSHG',
        '513030.XSHG', '520830.XSHG', '159502.XSHE', '159529.XSHE',
        # 宽基（创业板/科创50/A500/中证2000，成长属性）
        '159915.XSHE', '588080.XSHG', '512050.XSHG', '563300.XSHG',
        # 游戏/传媒
        '159869.XSHE', '512980.XSHG',
    ],
    'slow': [
        # 港股慢牛（香港红利/恒生中国/创新药/恒生医药/恒生消费）
        '513630.XSHG', '510900.XSHG', '513120.XSHG', '159892.XSHE', '513970.XSHG',
        # 医药（创新药/医药/医疗/器械）
        '159992.XSHE', '512010.XSHG', '512170.XSHG', '159883.XSHE',
        # 红利低波/红利
        '512890.XSHG', '510880.XSHG',
        # 消费/农业/养殖/旅游/教育
        '159928.XSHE', '515170.XSHG', '512690.XSHG', '159766.XSHE',
        '159865.XSHE', '159825.XSHE', '513360.XSHG',
    ],
    'defense': [
        # 电力/电网
        '159611.XSHE', '159326.XSHE',
        # 黄金/白银
        '518880.XSHG', '161226.XSHE',
        # 银行
        '512800.XSHG',
    ],
    'period': [
        # 化工/原油/豆粕/煤炭/油气/钢铁
        '159870.XSHE', '501018.XSHG', '561360.XSHG', '159985.XSHE', '515220.XSHG',
        '159518.XSHE', '515210.XSHG',
        # 黄金股/有色/工业有色/稀有金属/稀土/矿业
        '517520.XSHG', '512400.XSHE', '560860.XSHG', '562800.XSHG', '516150.XSHG', '561330.XSHG',
        # 证券/金融科技/港股券商/港股非银/H股金融
        '512880.XSHG', '159851.XSHE', '513090.XSHG', '513750.XSHG', '513190.XSHG',
        # 地产 / 转债（无专属打法，一并禁入）
        '512200.XSHG', '511380.XSHG',
    ],
}
POOL_CN = {'main': '主线', 'slow': '慢牛', 'defense': '防守', 'period': '周期'}
POOL_STRATEGY = {
    'main': '宽松C1C2(①A10>0+①.5A20) × S0+S1暴涨+ATR+D2',
    'slow': '温和金叉(A5上穿A10且0°~45°) × S0+死叉+ATR+D2',
    'defense': '粘合V3(spread<10°) × S0+spread>40°+死叉A5<0+ATR+D2',
    'period': '默认禁用',
}


def get_name(code):
    try:
        return get_current_data()[code].name
    except:
        return "未知"

def get_security_name(code):
    return f"{get_name(code)}({code})"


# ====================================================================
# 模块1：6指数法（移植五福51 resolve_market_regime）
# v3.1 停用：不再注册 run_daily，市场状态固定'正常期'（g.market_regime）。
# 函数保留未删，若日后恢复动态池/判市分流，改回 run_daily 注册即可。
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


def _reject_for(data, reason, log_reject):
    """观察组打印排除原因（非观察组静默）。"""
    if not log_reject:
        return None
    mom = data.get('_mom')
    log.info(f"  ✗ {data['name']} {reason}"
             + (f"（动量{mom:.0f}）" if mom is not None else ""))
    return None


def _momentum_of(data):
    """动量分（排名用）：momentum = 年化×加权R²。"""
    price_series = np.array(data['close_list'])
    momentum, annualized, r2 = calculate_momentum_score(price_series, g.momentum_lookback)
    data['_mom'] = momentum
    data['_ann'] = annualized
    data['_r2'] = r2
    return momentum, annualized, r2


def evaluate_buy_main(context, code, data=None, log_reject=False, current_data=None):
    """
    主线池（成长波动）买入：宽松 C1C2（v3.1 保留组件，关掉 C3 回调企稳 / C4 收阳线）
      ① A10 > 0（10日斜率向上）
      ①.5 A20 > 0 或 近3日&5日增长（中期趋势不逆）
      ⑤ 动量 + 硬过滤（R²≥g.r2_min=0.3 软门槛，防乱买）
    回测：宽松×S0+ATR+D2+S1 主线组 平均 +18.6%（买入持有 -11.2%）
    """
    if data is None:
        data = _fetch_bars(context, code, current_data)
    if data is None:
        return None
    angles = _fetch_slope(data)
    if angles is None:
        return None
    name = data['name']

    # ---- ① A10 > 0（短期趋势向上）----
    if not angles['a10'] > 0:
        return _reject_for(data, f"①A10={angles['a10']:+.1f}° 未>0", log_reject)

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
        return _reject_for(data, f"①.5中期A20: {_fmt_angle_series(a20_series)}（3日&5日未同时增长且≤0）",
                           log_reject)

    # ---- ⑤ 动量 + 硬过滤（统一 R²）----
    momentum, annualized, r2 = _momentum_of(data)
    if momentum is None:
        return None
    ok, reason = _hard_filters(context, data, momentum, annualized, r2)
    if not ok:
        return _reject_for(data, f"⑤硬过滤: {reason}", log_reject)
    score = momentum

    # ---- 通过：逐条件打印 ----
    log.info(f"  📥 [主线] {name} 动量{score:7.1f} | 年化{annualized*100:+.0f}% R²={r2:.3f}")
    log.info(f"     ① A10={angles['a10']:+.1f}°>0 ✓  ①.5 A20={a20_now:+.1f}°（{a20_how}）✓")
    log.info(f"     ⑤ R²={r2:.3f}≥{g.r2_min} ✓（宽松C1C2，无回调企稳/阳线要求）")
    return {
        'etf': code, 'etf_name': name, 'total_score': score,
        'momentum_score': momentum, 'annualized': annualized, 'r_squared': r2,
        'current_price': data['price'], 'pattern': '主线·宽松C1C2',
    }


def evaluate_buy_slow(context, code, data=None, log_reject=False, current_data=None):
    """
    慢牛池（消费慢牛）买入：温和金叉（v3.1 新增，交叉度数研究定档）
      今日 A5 上穿 A10（昨日 A5≤A10 且 今日 A5>A10）且 0°<A5<45°
    度数过滤：金叉 0~45° fwd10 +0.73% vs >45° -0.43%（过热金叉反而不买）
    回测：慢牛D 温和金叉×S0+死叉+ATR+D2 平均 -1.5%（买入持有 -11.3%，四变体最优）
    """
    if data is None:
        data = _fetch_bars(context, code, current_data)
    if data is None:
        return None
    name = data['name']
    s5 = _angle_series(data['close_list'], 5, 2)    # [昨日, 今日]
    s10 = _angle_series(data['close_list'], 10, 2)  # [昨日, 今日]
    if None in (s5[0], s5[1], s10[0], s10[1]):
        return None
    gold = s5[0] <= s10[0] and s5[1] > s10[1]       # 昨日未金叉、今日金叉
    if not gold:
        return _reject_for(data, f"慢牛金叉: 昨A5{s5[0]:+.1f}°(A10{s10[0]:+.1f}°) 今A5{s5[1]:+.1f}°(A10{s10[1]:+.1f}°) 未上穿",
                           log_reject)
    if not (0 < s5[1] < 45):
        return _reject_for(data, f"慢牛金叉度数 A5={s5[1]:+.1f}° 不在(0,45)温和区间", log_reject)

    momentum, annualized, r2 = _momentum_of(data)
    if momentum is None:
        return None
    score = momentum

    log.info(f"  📥 [慢牛] {name} 动量{score:7.1f} | 年化{annualized*100:+.0f}% R²={r2:.3f}")
    log.info(f"     温和金叉: 昨A5{s5[0]:+.1f}°≤A10{s10[0]:+.1f}° 今A5{s5[1]:+.1f}°>A10{s10[1]:+.1f}°"
             f" 度数{s5[1]:+.1f}°∈(0,45) ✓")
    return {
        'etf': code, 'etf_name': name, 'total_score': score,
        'momentum_score': momentum, 'annualized': annualized, 'r_squared': r2,
        'current_price': data['price'], 'pattern': '慢牛·温和金叉(0°~45°)',
    }


def evaluate_buy_defense(context, code, data=None, log_reject=False, current_data=None):
    """
    防守池（防守稳健）买入：粘合 V3（v3.1 新增，粘合度研究定档）
      四线粘合 spread = max(A5,A10,A20,A30) - min(...) < 10°
    防守组粘合日 fwd5 +1.4% fwd10 +2.9%（粘合=防守性格的买点）；
    回测：V3+ATR+D2 平均 +28.2%（买入持有 +12.2%，裸V3 +22.6% → 风控版更优）
    """
    if data is None:
        data = _fetch_bars(context, code, current_data)
    if data is None:
        return None
    name = data['name']
    angles = _fetch_slope(data)
    if angles is None:
        return None
    vals = [angles['a5'], angles['a10'], angles['a20'], angles['a30']]
    spread = max(vals) - min(vals)
    if spread >= g.defense_gather_spread:
        return _reject_for(data, f"防守粘合 spread={spread:.1f}°≥{g.defense_gather_spread}°", log_reject)

    momentum, annualized, r2 = _momentum_of(data)
    if momentum is None:
        return None
    score = momentum

    log.info(f"  📥 [防守] {name} 动量{score:7.1f} | 年化{annualized*100:+.0f}% R²={r2:.3f}")
    log.info(f"     粘合V3: spread={spread:.1f}°<{g.defense_gather_spread}°"
             f"（A5={angles['a5']:+.1f}° A10={angles['a10']:+.1f}° "
             f"A20={angles['a20']:+.1f}° A30={angles['a30']:+.1f}°）✓")
    return {
        'etf': code, 'etf_name': name, 'total_score': score,
        'momentum_score': momentum, 'annualized': annualized, 'r_squared': r2,
        'current_price': data['price'], 'pattern': '防守·粘合V3',
    }


EVALUATE_BY_POOL = {
    'main': evaluate_buy_main,
    'slow': evaluate_buy_slow,
    'defense': evaluate_buy_defense,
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
#   v3.1 停用：dynamic_pool_enabled=False，不再调用。函数保留未删
#   （含 g.etf_pool/g.base_etf_pool 引用，若恢复需重建静态池变量）。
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


def get_ranked_by_pool(context, pool_name):
    """按性格池取排名：池 = 各池静态列表（3.1 关闭动态池，无状态分流）。
    返回 (ranked, pool_size)。

    日志纪律：
      - 第一轮取数算动量粗排：取"动量前10"为观察组，被排除的逐个打 info 原因（含动量分）
      - 其余被排除的完全不打印（连 debug 也不打，避免刷屏）
      - 所有符合条件的标的逐条 info 打印（不截断）
    """
    pool = list(POOLS[pool_name])
    pool = _liquidity_filter(context, pool)

    # 第一轮：取数 + 动量粗排（数据在 evaluate 复用，_fetch_bars 只跑一次）。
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
        log.info(f"【{POOL_CN[pool_name]}观察组】动量前{min(10, len(scored))}只: "
                 + " ".join(f"#{i+1}{current_data[c].name}" for i, (c, _) in enumerate(scored[:10])))

    # 第二轮：全量评估（观察组被排除打 info 原因，其余 debug）
    ev = EVALUATE_BY_POOL[pool_name]
    results = []
    for code, data in scored:
        r = ev(context, code, data=data, log_reject=(code in watch),
               current_data=current_data)
        if r:
            results.append(r)
    results.sort(key=lambda x: x['total_score'], reverse=True)
    log.info(f"【{POOL_CN[pool_name]}排名】池{len(pool)}只 → 通过{len(results)}只" +
             (f"，前{min(10, len(results))}只: " +
              " ".join(f"#{i+1}{r['etf_name']}({r['total_score']:.0f})"
                       for i, r in enumerate(results[:10])) if results else ""))
    return results, len(pool)


# ====================================================================
# 模块5：交易（10:30·14:00 清僵尸仓 / 14:51 尾盘分池买入，不择时）
# ====================================================================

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
    """买入建档（14:51 尾盘买入用）。entry = {etf, pattern, pool}。
    停牌/无价不建档返回 False；建档后 buy_date=今日 → 当日买入冷却自动生效。"""
    code = entry['etf']
    if g.position_monitor.get(code, {}).get('pending_exit'):
        return False
    cur = get_current_data()[code]
    if cur.paused or cur.last_price is None or cur.last_price <= 0:
        log.info(f"⏸ 【买入跳过】{get_security_name(code)} 停牌/无价")
        return False
    price = float(cur.last_price)
    regime = '正常期'  # v3.1：关闭6指数判市，市场状态固定正常期（池子=静态性格池）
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
        'pattern': entry.get('pattern', '主线·宽松C1C2'),
        'pool': entry.get('pool', 'main'),   # 所属性格池：main/slow/defense（卖出监控按池分流）
        'fixed_stop': fixed_stop,     # 固定止损线（买入时定住，永不移动；None=未启用/数据不足）
    }
    g.position_monitor[code] = info
    log.info(f"📋 【建档】{get_security_name(code)} 买入状态【{regime}】 "
             f"成本≈{price:.3f} 止损k="
             f"{g.atr_stop_k_normal if regime=='正常期' else g.atr_stop_k_oscillation if regime=='震荡期' else g.atr_stop_k_weak}"
             + (f" 固定止损={fixed_stop:.3f}" if fixed_stop else " 固定止损=无(数据不足)"))
    return True


def tail_buy_routine(context):
    """14:51 尾盘分池买入（v3.1）：每个性格池独立排名、独立补位。

    排名用 14:51 接近收盘的实时数据（僵尸仓 10:30/14:00 已清）——
    尾盘现取排名最贴近次日开盘实际；如果 13:10 就排名，到 14:51 已过 1.5 小时，
    盘中变化会让排名失真。

    买入纪律：
      - 配额: 主线2 + 慢牛1 + 防守1 = 4只，每只 = 总资金/4（分池空位互不占用）
      - 当日已卖出（监控卖出）的标的不再买回，防"卖了又买"打脸循环
      - 不择时：无趋势确认，直接按排名买入
    """
    today = context.current_dt.date()
    blocked = g.sold_today.get(today, set())

    # 有效持仓 = 有档案且非待清仓（pending_exit 占用的空位要释放出来），按池归类
    current_holdings = [sec for sec, pos in context.portfolio.positions.items()
                        if pos.total_amount > 0
                        and not g.position_monitor.get(sec, {}).get('pending_exit')]
    by_pool = {}
    for sec in current_holdings:
        p = g.position_monitor.get(sec, {}).get('pool', 'main')
        by_pool.setdefault(p, []).append(sec)

    total_slots = sum(g.pool_slots.values())
    per_position = context.portfolio.total_value / total_slots  # 每只 = 总资金/总配额

    log.info(f"\n{'='*60}")
    log.info(f"【14:51 尾盘分池买入】{today} 持仓{len(current_holdings)}/{total_slots} 只"
             f" 每只={per_position:.0f}元")
    for pool_name in ('main', 'slow', 'defense'):
        if not g.pool_enabled.get(pool_name, True):
            continue
        held = len(by_pool.get(pool_name, []))
        slots = g.pool_slots[pool_name] - held
        if slots <= 0:
            log.info(f"【{POOL_CN[pool_name]}】配额{held}/{g.pool_slots[pool_name]} 无空位")
            continue
        ranked, _ = get_ranked_by_pool(context, pool_name)  # 现取实时排名（接近收盘数据）
        ranked = [r for r in ranked if r['etf'] not in blocked]
        bought = 0
        for t in ranked:
            if bought >= slots:
                break
            if t['etf'] in current_holdings or t['etf'] in blocked:
                continue
            if g.position_monitor.get(t['etf'], {}).get('pending_exit'):
                continue  # 待清仓的标的（还有残留仓位），不买入
            entry = {'etf': t['etf'], 'pattern': t['pattern'], 'pool': pool_name}
            log.info(f"【尾盘买入·{POOL_CN[pool_name]}】{get_security_name(t['etf'])} "
                     f"目标{per_position:.0f}元 | {t['pattern']}")
            if _do_buy(context, entry):
                smart_order_target_value(t['etf'], per_position, context)
                bought += 1
        if bought == 0:
            log.info(f"【{POOL_CN[pool_name]}】空位{slots}个，排名中无未持仓的合格标的，保持空位")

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
    total_slots = sum(g.pool_slots.values())
    log.info(f"【{context.current_dt.strftime('%H:%M')} 僵尸仓】清除{cleared}个，"
             f"持仓{len(current_holdings)}/{total_slots} 空位{total_slots - len(current_holdings)}个"
             f"（14:51 尾盘分池补足，每只=总资金1/{total_slots}）")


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
        # 2.6) D2 加速止损（v3.1 新增）：A5 单日暴跌 > slope_crash_drop° → 斜率坍塌离场。
        #      回测：D2 在 9 套 ATR 参数下全正贡献；宽松×S0+ATR+D2 平均 +18.2%
        if g.slope_crash_exit_enabled:
            s5 = _angle_series(data['close_list'], 5, 2)  # [昨日, 今日]
            if s5[0] is not None and s5[1] is not None \
                    and s5[1] < s5[0] - g.slope_crash_drop:
                _exit_position(context, code,
                               f'D2加速止损 A5 {s5[0]:+.1f}°→{s5[1]:+.1f}°'
                               f'(单日跌>{g.slope_crash_drop:.0f}°)', info)
                continue
        # 2.7) 池特有卖出（v3.1）：慢牛池死叉即走 / 防守池粘合散开或向下突破走
        pool = info.get('pool', 'main')
        if pool == 'slow':
            s5 = _angle_series(data['close_list'], 5, 2)
            s10 = _angle_series(data['close_list'], 10, 2)
            if None not in (s5[0], s5[1], s10[0], s10[1]) \
                    and s5[0] >= s10[0] and s5[1] < s10[1]:
                _exit_position(context, code,
                               f'慢牛死叉 A5{s5[1]:+.1f}°<A10{s10[1]:+.1f}°'
                               f'(昨{s5[0]:+.1f}°≥{s10[0]:+.1f}°)', info)
                continue
        elif pool == 'defense':
            ang = _fetch_slope(data)
            if ang is not None:
                spread = max(ang.values()) - min(ang.values())
                s5 = _angle_series(data['close_list'], 5, 2)
                s10 = _angle_series(data['close_list'], 10, 2)
                dead_below = (s5[0] is not None and s5[1] is not None
                              and s10[0] is not None and s10[1] is not None
                              and s5[0] >= s10[0] and s5[1] < s10[1] and s5[1] < 0)
                if spread > g.defense_spread_exit:
                    _exit_position(context, code,
                                   f'防守粘合散开 spread={spread:.1f}°>{g.defense_spread_exit}°',
                                   info)
                    continue
                if dead_below:
                    _exit_position(context, code,
                                   f'防守向下突破 死叉A5{s5[1]:+.1f}°<0', info)
                    continue
        # 3) 累计止盈：自买入涨幅 ≥ profit_take_pct（v3.1 默认关闭——卖出越加越差）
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
    log.info("【咕咕嘎嘎ETF策略 v3.1 — 性格分池 × 各池专属打法】初始化")
    log.info("=" * 60)

    # ========== 池（v3.1 关闭动态池，静态大池按性格拆四池） ==========
    # 池子常量在文件头 POOLS（主线44/慢牛18/防守5/周期20 = 原87只全量拆分）
    # 周期池默认禁用：研究结论周期组无有效打法，剔除不参与扫描
    g.pool_slots = {'main': 2, 'slow': 1, 'defense': 1}   # 总持仓4只（主线2+慢牛1+防守1，各=总资金1/4）
    g.pool_enabled = {'main': True, 'slow': True, 'defense': True, 'period': False}

    # 动态池关闭（v3.1：update_dynamic_pool 不再调用，6指数判市同步停用）
    g.dynamic_pool_enabled = False       # 动态池开关（关闭）
    g.dynamic_pool_size = 300            # 保留：若日后恢复动态池的容量
    g.dynamic_etf_pool = []
    g.dynamic_pool_updated = None

    # 海外池保留定义但不再使用（原走弱期专用，判市已停用）
    g.overseas_etf_pool = []
    g.overseas_include_bond = False


    # ========== 模块1：6指数法参数（v3.1 停用：resolve_market_regime 不再注册，
    # 市场状态固定'正常期'，池子=静态性格池，不再按状态分流） ==========
    g.market_regime = '正常期'
    g.regime_switch_confirm_days = 2
    g.regime_switch_pending_raw = None
    g.regime_switch_pending_streak = 0
    g.regime_last_change_date = None
    g.normal_ma_lookback = 10
    g.regime_ma20_lookback = 20
    g.regime_weak_below_ma20_min = 4
    g.regime_normal_above_ma10_min = 4

    # ========== 模块2：均线角度斜率（分池买入条件，v3.0 参数保留可恢复） ==========
    # g.pullback_lookback = 5          # v3.1 关闭 C3 回调企稳（宽松C1C2更优）
    # g.pullback_turn_positive = False
    g.require_yang_line = False        # v3.1 关闭 C4 收阳线（默认 False）

    # ========== 模块3/4：动量与过滤（沿用2.2，前4条默认关闭） ==========
    g.momentum_lookback = 20
    g.momentum_halflife = 20
    g.r2_min = 0.3                     # v3.1 放宽为软门槛（宽松C1C2只防乱买）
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
    # 持仓配额 = g.pool_slots（主线2+慢牛1+防守1=4只，每只=总资金1/4；分池空位互不占用）
    g.min_avg_money = 2e7              # 近3日日均成交额门槛（2000万）
    g.min_money = 10                   # 单笔最小交易金额（smart_order_target_value 用，五福口径）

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
    g.slope_surge_exit_enabled = False # v3.1 关闭 S2 A5>45°滞涨卖出（卖出规则越加越差 11.4%<单加ATR 16.2%）
    g.slope_surge_angle = 45.0         # A5 角度阈值（45°≈1%/日，警戒线）
    g.slope_surge_stagnant_pct = -0.003 # 滞涨判定：当日涨幅 < -0.3%（真跌才算滞涨，微涨/平盘不再误判）
    g.slope_decay_exit_enabled = True  # 刚买入短线走坏：买入后N日内A5持续衰减卖出开关（S3保留）
    g.slope_decay_window_days = 3      # 持续衰减窗口：买入后N个交易日内生效（买入当天冷却不计）
    g.slope_crash_exit_enabled = True  # v3.1 新增 D2 加速止损开关：A5单日暴跌离场（9套ATR参数下全正贡献）
    g.slope_crash_drop = 20.0          # D2 阈值：A5 单日跌幅 > 20° 即斜率坍塌
    g.profit_take_enabled = False      # v3.1 关闭 S4 累计止盈30%（回测 11.4%<16.2%，止盈限制利润）
    g.profit_take_pct = 0.30           # 自买入累计涨幅≥30%卖出
    # 防守池参数（v3.1：粘合V3 买卖）
    g.defense_gather_spread = 10.0     # 买入：四线粘合 spread<10°（防守组粘合日 fwd10 +2.9%）
    g.defense_spread_exit = 40.0       # 卖出：spread>40° 粘合散开即走

    # ========== 模块7：状态归因 ==========
    g.regime_day_counts = {'正常期': 0, '震荡期': 0, '走弱期': 0}
    g.regime_return_factors = {'正常期': 1.0, '震荡期': 1.0, '走弱期': 1.0}
    g.regime_win_counts = {'正常期': 0, '震荡期': 0, '走弱期': 0}
    g.regime_loss_counts = {'正常期': 0, '震荡期': 0, '走弱期': 0}
    g.regime_flat_counts = {'正常期': 0, '震荡期': 0, '走弱期': 0}
    g.regime_sum_pos_daily_ret = {'正常期': 0.0, '震荡期': 0.0, '走弱期': 0.0}
    g.regime_sum_neg_daily_ret = {'正常期': 0.0, '震荡期': 0.0, '走弱期': 0.0}
    g.prev_eod = None

    # ========== 定时任务（v3.1：无09:40判市/动态池更新） ==========
    run_daily(check_positions, time='before_open')
    run_daily(zombie_clear_routine, time='10:30')    # 僵尸仓清除①（开盘残留仓位别拖过午盘）
    run_daily(zombie_clear_routine, time='14:00')    # 僵尸仓清除②（尾盘买入前释放空位）
    run_daily(tail_buy_routine, time='14:51')        # 14:51 尾盘分池排名 + 买入（不择时）
    run_daily(check_stops, time='every_bar')         # 盘中持仓监控（每分钟）
    run_daily(after_close_stats, time='after_close') # 状态归因
    run_daily(log_regime_dashboard, time='after_close')  # 回测末日汇总

    total_slots = sum(g.pool_slots.values())
    pool_line = " | ".join(
        f"{POOL_CN[p]}{len(POOLS[p])}只×{g.pool_slots.get(p, 0)}位"
        + ("" if g.pool_enabled.get(p, False) else "(禁用)")
        for p in ('main', 'slow', 'defense', 'period'))
    log.info(f"性格分池(静态{sum(len(v) for v in POOLS.values())}只, 动态池关闭): {pool_line}")
    log.info(f"分池打法: {POOL_STRATEGY['main']} | {POOL_STRATEGY['slow']} | {POOL_STRATEGY['defense']}"
             f" | 周期: {POOL_STRATEGY['period']}")
    log.info(f"持仓配额: 主线{g.pool_slots['main']}+慢牛{g.pool_slots['slow']}+防守{g.pool_slots['defense']}"
             f"={total_slots}只, 每只=总资金1/{total_slots}")
    log.info(f"监控卖出: 单日≥{g.atr_surge_multiple}×ATR / 刚买入{g.slope_decay_window_days}日内A5持续衰减"
             f" / D2加速止损(单日跌>{g.slope_crash_drop:.0f}°) / 慢牛死叉 / 防守spread>{g.defense_spread_exit:.0f}°"
             f" / ATR止损(k={g.atr_stop_k_normal}, trail={g.trail_pct*100:.0f}%)"
             f" / 固定止损(三日最低+{g.fixed_stop_atr_multiple}×ATR)"
             f" | 已关闭: S2滞涨 / S4止盈{g.profit_take_pct*100:.0f}%")
    log.info("【咕咕嘎嘎 v3.1】初始化完成")



# ====================================================================
# 开盘检查
# ====================================================================

def check_positions(context):
    log.info(f"【开盘】{context.current_dt.strftime('%Y-%m-%d')}")
