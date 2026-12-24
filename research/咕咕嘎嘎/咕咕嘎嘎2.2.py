# ====================================================================
# 咕咕嘎嘎 ETF 策略 v2.2.3 — 市场状态感知版 + 动量评分
# 聚宽(JoinQuant)平台 | g.holdings_num只持仓(等权) | 每日13:00轮动
#
# [核心升级] 市场状态感知
#   五福4指数法 → 双态识别（正常/走弱）→ 仅打印日志，不参与选股
#
# [v2.2.3 变更]
#   移除走弱期 V型反转逻辑（txt反转），市场状态检测仅保留日志记录
#   选股统一: 形态精选 + 五福式动量评分 + 自然换仓
#
# [评分体系 (v2.2.2)]
#   1. 涨幅加权 → 20日动量（五福式：对数价格指数加权回归 → 年化收益×R²）
#      权重: 半衰期 g.momentum_halflife 天指数衰减（改参数只动initialize），近期权重大
#   2. 形态加成: 均线排列/缩量回踩/主升浪回踩低吸 ×1.1，兜底不乘
#   3. R²阈值: 0.4 → 0.6（指数加权R²）
#   4. 过滤: 去掉单日暴涨/异常加速/3日涨幅 → 改为指数加权5日动量>100排除
#   5. 过滤: 近3日动量<0 → 排除（近3日走弱不买）
#   6. 过滤: 20日动量>100 → 排除（趋势过猛不追）
#   7. 开关: g.enable_pattern_filter 控制是否做形态过滤与乘分（False=全池动量排序不乘分）
#
# [市场状态检测（仅日志）]
#   正常 → 4指数 ≥3/4 站上MA10
#   走弱 → 4指数 ≥3/4 低于MA10
# ====================================================================

import numpy as np
import pandas as pd
from jqdata import *
import math


# ==================== 工具函数 ====================

def get_name(code):
    try:
        return get_current_data()[code].name
    except:
        return "未知"

def get_security_name(code):
    return f"{get_name(code)}({code})"


# ==================== 市场状态检测核心 ====================

# ---- 4 指数代码 ----
WEAK_INDEXES = {
    '大盘(510300)': '510300.XSHG',    # 沪深300
    '小盘(512100)': '512100.XSHG',    # 中证1000
    '创业板(159915)': '159915.XSHE',   # 创业板
    'A500(563360)': '563360.XSHG',    # A500
}

def check_4_index_weak(context):
    """
    五福4指数法：4个指数 vs MA10
    返回: True=走弱(≥3低于MA10), False=正常
    """
    above_count = 0
    below_count = 0
    ma_period = g.weak_ma_lookback

    for name, code in WEAK_INDEXES.items():
        try:
            df = attribute_history(code, ma_period + 1, '1d', ['close'])
            if df is None or df.empty or len(df) < ma_period:
                log.warning(f"【4指数】{name}({code}) 数据不足，跳过")
                continue
            current_price = df['close'].iloc[-1]
            ma_val = df['close'].iloc[-ma_period:].mean()
            if current_price > ma_val:
                above_count += 1
            elif current_price < ma_val:
                below_count += 1
            log.info(f"【4指数】{name} 收盘{current_price:.2f} / MA{ma_period} {ma_val:.2f} → {'站上✅' if current_price > ma_val else '低于🔻' if current_price < ma_val else '持平'}")
        except Exception as e:
            log.warning(f"【4指数】{name} 异常: {e}")

    is_weak = below_count >= 3
    log.info(f"【4指数】低于MA{ma_period}: {below_count}/4 | 站上: {above_count}/4 → {'🔴 走弱' if is_weak else '🟢 正常'}")
    return is_weak


def detect_market_regime(context):
    """
    市场状态检测 — 五福4指数法

    返回: 'normal' | 'weak'

    正常 → 4指数 ≥3/4 站上MA10
    走弱 → 4指数 ≥3/4 低于MA10
    """
    today = context.current_dt.date()

    # 缓存：同一交易日只检测一次
    if hasattr(g, '_regime_cache_date') and g._regime_cache_date == today:
        return g._regime_cache

    # 4指数法
    is_weak = check_4_index_weak(context)

    if is_weak:
        g._regime_cache = 'weak'
        log.info(f"【市场状态】🔴 走弱期（仅日志，选股统一形态+动量）")
    else:
        g._regime_cache = 'normal'
        log.info(f"【市场状态】🟢 正常期 → 形态+动量评分")

    g._regime_cache_date = today
    return g._regime_cache


# ==================== 动量评分（五福式，指数加权） ====================

def calculate_momentum_score(price_series, lookback_days):
    """
    五福式动量评分 — 对数价格指数加权线性回归
    momentum_score = 年化收益(斜率×250) × 加权R²

    权重: 半衰期 g.momentum_halflife 天的指数衰减，近期权重大
      weights = exp(-age/g.momentum_halflife)，age=距离当天的天数（当天=0）
    来源: 五福7.1 calculate_momentum_score（linspace(1,2) → 指数加权）

    返回: (momentum_score, annualized_returns, r_squared)
    """
    if len(price_series) < lookback_days + 1:
        return None, None, None
    recent = price_series[-(lookback_days + 1):]
    y = np.log(recent.astype(float))
    x = np.arange(len(y))
    weights = np.exp(-np.arange(len(y))[::-1] / g.momentum_halflife)  # 近期权重大，半衰期见g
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
    annualized_returns = math.exp(slope * 250) - 1
    y_pred = slope * x + intercept
    ss_res = np.sum(weights * (y - y_pred) ** 2)
    ss_tot = np.sum(weights * (y - np.mean(y)) ** 2)
    r_squared = 1 - ss_res / ss_tot if ss_tot else 0
    momentum_score = annualized_returns * r_squared
    return momentum_score, annualized_returns, r_squared


def print_weight_distribution(lookback_days):
    """
    打印动量权重分布:
    1. 每天所占权重
    2. 每4天一段的权重和与占比
    """
    n = lookback_days + 1
    weights = np.exp(-np.arange(n)[::-1] / g.momentum_halflife)
    total = np.sum(weights)

    log.info(f"【动量权重】窗口{n}日({lookback_days}日+当日) 半衰期{g.momentum_halflife}天 指数加权(近期权重大):")
    log.info("  每日权重: " + " ".join(f"D{i+1}:{w:.4f}" for i, w in enumerate(weights)))
    for seg_start in range(0, n, 4):
        seg = weights[seg_start:seg_start + 4]
        seg_pct = np.sum(seg) / total * 100
        log.info(f"  第{seg_start+1}-{seg_start+len(seg)}天: 权重和{np.sum(seg):.4f} 占{seg_pct:.1f}%")
    log.info(f"  权重合计: {total:.4f}")


# ==================== 形态判定（来自2.1） ====================

def check_pattern_bull_arrange(latest):
    """均线排列 — MA5>MA10>MA20 + 价在MA5上 + MA20斜率正 + 量比>1.0"""
    try:
        if not (float(latest['ma5']) > float(latest['ma10']) > float(latest['ma20'])):
            return False, 'ma_not_bull'
        if float(latest['close']) <= float(latest['ma5']):
            return False, 'price_below_ma5'
        if float(latest['ma20_slope']) <= 0:
            return False, 'ma20_slope_flat'
        if float(latest['volume_ratio']) <= 1.0:
            return False, 'vol_insufficient'
        return True, '均线排列'
    except:
        return False, 'error'


def check_pattern_pullback_shrink(latest):
    """缩量回踩 — 触碰MA10(-5%~-2%) + 在MA20上 + RSI 45-60 + 量比<0.7"""
    try:
        deviation_ma10 = (float(latest['close']) - float(latest['ma10'])) / float(latest['ma10'])
        if not (-0.05 < deviation_ma10 < -0.02):
            return False, 'not_touch_ma10'
        if float(latest['close']) <= float(latest['ma20']):
            return False, 'below_ma20'
        rsi = float(latest['rsi_14'])
        if not (45 < rsi < 60):
            return False, 'rsi_out'
        if float(latest['volume_ratio']) >= 0.7:
            return False, 'vol_not_shrink'
        return True, '缩量回踩'
    except:
        return False, 'error'


def check_pattern_main_up_pullback(latest):
    """主升浪回踩低吸 — 多头排列+触碰MA10(3%)+MA20斜率正+缩量<0.8"""
    try:
        if not (float(latest['close']) > float(latest['ma5']) >
                float(latest['ma10']) > float(latest['ma20'])):
            return False, 'not_bull_arrange'
        if abs((float(latest['close']) - float(latest['ma10'])) / float(latest['ma10'])) >= 0.03:
            return False, 'not_touch_ma10'
        if float(latest['ma20_slope']) <= 0:
            return False, 'ma20_slope_flat'
        if float(latest['volume_ratio']) >= 0.8:
            return False, 'vol_not_shrink'
        return True, '主升浪回踩低吸'
    except:
        return False, 'error'


def check_pattern_fallback(latest):
    """兜底(宽松多头) — MA5>MA10>MA20 + 量比>0.8 + 价在MA20上"""
    try:
        ma5 = float(latest['ma5'])
        ma10 = float(latest['ma10'])
        ma20 = float(latest['ma20'])
        if not (ma5 > ma10 > ma20):
            return False, 'ma_not_bull'
        if float(latest['close']) <= ma20:
            return False, 'below_ma20'
        if float(latest['volume_ratio']) <= 0.8:
            return False, 'vol_insufficient'
        return True, '兜底多头'
    except:
        return False, 'error'


# ==================== 综合评定 ====================

def evaluate_normal(etf_code, context):
    """
    正常期：形态判定 + 五福式动量评分排名
    """
    etf_name = get_name(etf_code)
    try:
        df = attribute_history(etf_code, 80, '1d', ['close', 'volume'], skip_paused=False)
        if df is None or len(df) < 25:
            return None

        current_data = get_current_data()[etf_code]
        current_price = current_data.last_price
        if current_price is None or current_price <= 0:
            return None
        if current_data.paused:
            return None

        close_vals = df['close'].values.astype(float)
        vol_vals = df['volume'].values.astype(float)
        close_list = close_vals.tolist() + [float(current_price)]
        if len(close_list) < 20:
            return None

        MA5  = float(sum(close_list[-5:]) / 5)
        MA10 = float(sum(close_list[-10:]) / 10)
        MA20 = float(sum(close_list[-20:]) / 20)

        # MA20斜率
        if len(close_list) >= 25:
            ma20_5ago = float(np.mean(close_list[-25:-20]))
            ma20_slope = (MA20 - ma20_5ago) / (ma20_5ago + 0.0001)
        else:
            ma20_slope = 0

        # RSI(14)
        price_series = np.array(close_list)
        delta = np.diff(price_series)
        gain = np.where(delta > 0, delta, 0)
        loss = np.where(delta < 0, -delta, 0)
        avg_gain = np.mean(gain[-14:]) if len(gain) >= 14 else 0
        avg_loss = np.mean(loss[-14:]) if len(loss) >= 14 else 0
        if avg_loss == 0:
            rsi_14 = 100.0
        elif avg_gain == 0:
            rsi_14 = 0.0
        else:
            rs = avg_gain / avg_loss
            rsi_14 = 100 - 100 / (1 + rs)

        # 量比
        if len(vol_vals) >= 5:
            vol_ma5 = np.mean(vol_vals[-5:])
        else:
            vol_ma5 = np.mean(vol_vals)
        now = context.current_dt
        elapsed = (now.hour - 9) * 60 + now.minute - 30
        if now.hour >= 13:
            elapsed -= 90
        elapsed = max(1, min(elapsed, 240))
        try:
            today_vol_df = get_price(etf_code, start_date=context.current_dt.date(),
                end_date=context.current_dt, frequency='1m', fields=['volume'],
                panel=False, fill_paused=False)
            if today_vol_df is not None and not today_vol_df.empty:
                today_vol = today_vol_df['volume'].sum()
                projected_vol = today_vol * (240.0 / elapsed)
            else:
                projected_vol = vol_vals[-1]
        except:
            projected_vol = vol_vals[-1]
        volume_ratio = projected_vol / (vol_ma5 + 0.0001)

        latest = {
            'close': float(current_price),
            'ma5': MA5, 'ma10': MA10, 'ma20': MA20,
            'ma20_slope': ma20_slope,
            'rsi_14': rsi_14, 'volume_ratio': volume_ratio,
        }

        # ===== 形态判定（开关: g.enable_pattern_filter，False=跳过形态直接动量排序） =====
        matched_pattern = None
        if g.enable_pattern_filter:
            patterns = [
                check_pattern_bull_arrange,
                check_pattern_pullback_shrink,
                check_pattern_main_up_pullback,
                check_pattern_fallback,
            ]
            for check_fn in patterns:
                ok, name = check_fn(latest)
                if ok:
                    matched_pattern = name
                    break

            if matched_pattern is None:
                return None
        else:
            matched_pattern = '跳过形态'

        # ===== 硬过滤 =====

        # 过滤1: 近3日单日跌幅<4%
        if len(close_list) >= 4:
            bad_drop = False
            for i in range(1, 4):
                p_prev = close_list[-(i+1)]
                if p_prev <= 0:
                    continue
                if close_list[-i] / p_prev < 0.96:
                    bad_drop = True
                    break
            if bad_drop:
                return None

        # ===== 动量评分（五福式，20日指数加权） =====
        momentum, annualized, r2 = calculate_momentum_score(price_series, g.momentum_lookback)
        if momentum is None:
            return None

        # 过滤2: 指数加权R² > 阈值
        if r2 <= g.r2_min_normal:
            return None

        # ===== 过滤3: 指数加权5日动量过滤（替代原单日暴涨/异常加速/3日涨幅） =====
        mom5, _, _ = calculate_momentum_score(price_series, g.momentum_filter_lookback)
        if mom5 is not None and mom5 > g.max_5d_momentum:
            log.info(f"  🚫 {etf_name} 5日动量过滤: "
                     f"5日动量分{mom5:.0f} > {g.max_5d_momentum}，短期涨太猛，排除")
            return None

        # ===== 过滤4: 近3日动量为负 → 排除（近3日走弱） =====
        mom3, _, _ = calculate_momentum_score(price_series, g.momentum_3d_lookback)
        if mom3 is not None and mom3 < g.min_3d_momentum:
            log.info(f"  🚫 {etf_name} 3日动量过滤: "
                     f"3日动量分{mom3:.1f} < {g.min_3d_momentum}，近3日走弱，排除")
            return None

        # ===== 过滤5: 20日动量过高 → 排除（趋势过猛不追） =====
        if momentum > g.max_20d_momentum:
            log.info(f"  🚫 {etf_name} 20日动量过滤: "
                     f"20日动量分{momentum:.0f} > {g.max_20d_momentum}，趋势过猛，排除")
            return None

        # ===== 形态加成: 均线排列/缩量回踩/主升浪回踩低吸 ×1.1，兜底不乘（开关关闭时不乘） =====
        boosted = g.enable_pattern_filter and matched_pattern != '兜底多头'
        strength = momentum * (g.pattern_boost if boosted else 1.0)

        log.info(f"  🟢 {etf_name} "
                 f"动量分{strength:7.1f}{'×1.1' if boosted else ''} | {matched_pattern} | "
                 f"年化{annualized*100:+.0f}% | 5日动量{mom5:5.1f} | 3日动量{mom3:5.1f} | "
                 f"R²={r2:.3f} | 量比{volume_ratio:.2f} | "
                 f"MA5/10/20 {MA5:.3f}/{MA10:.3f}/{MA20:.3f} | RSI{rsi_14:.1f}")

        return {
            'etf': etf_code, 'etf_name': etf_name,
            'total_score': strength, 'momentum_score': momentum,
            'annualized': annualized,
            'pattern': matched_pattern,
            'r_squared': r2,
            'current_price': current_price,
            'MA5': MA5, 'MA10': MA10, 'MA20': MA20,
            'rsi_14': rsi_14, 'volume_ratio': volume_ratio,
        }

    except Exception as e:
        log.debug(f"评定失败 {etf_code}: {e}")
        return None


# ==================== 评分排序 ====================

def get_ranked_etfs(context):
    """形态+动量评分排名（市场状态不参与选股，仅日志）"""
    results = []

    for etf in g.etf_pool:
        data = evaluate_normal(etf, context)
        if data:
            results.append(data)
    results.sort(key=lambda x: x['total_score'], reverse=True)

    if results:
        log.info(f"🟢 【正常排名】共{len(results)}只ETF通过（前{min(8,len(results))}只）:")
        for i, r in enumerate(results[:8]):
            log.info(f"  #{i+1} 动量{r['total_score']:7.1f} | "
                     f"{r['etf_name']:>8s} | {r['pattern']} | "
                     f"年化{r.get('annualized',0)*100:+.0f}% | "
                     f"R²={r['r_squared']:.3f}")

    return results


# ==================== 初始化 ====================

def initialize(context):
    """
    策略初始化 v2.2
    """
    set_option('avoid_future_data', True)
    set_option('use_real_price', True)
    set_slippage(PriceRelatedSlippage(0.0001), type='fund')
    set_order_cost(OrderCost(
        open_tax=0, close_tax=0,
        open_commission=0.0005, close_commission=0.0005,
        close_today_commission=0, min_commission=5
    ), type='fund')
    set_benchmark('000300.XSHG')
    log.set_level('order', 'error')
    log.set_level('system', 'error')

    log.info("=" * 60)
    log.info("【咕咕嘎嘎ETF策略 v2.2 — 市场状态感知版】初始化")
    log.info("=" * 60)

    # ========== ETF池 (87只，14大类) ==========
    g.etf_pool = [
        # 科技 (半导体/AI/软件全链)
        '513310.XSHG',  # 中韩半导体ETF
        '159516.XSHE',  # 半导体设备ETF
        '561980.XSHG',  # 芯片设备ETF
        '562590.XSHG',  # 半导材料ETF
        '159995.XSHE',  # 芯片ETF华夏
        '588170.XSHG',  # 科创半导
        '159732.XSHE',  # 消费电子ETF华夏
        '515880.XSHG',  # 通信ETF(含CPO光通信)
        '159819.XSHE',  # 人工智能ETF易方达
        '159363.XSHE',  # 创业板AI ETF华宝
        '516510.XSHG',  # 云计算ETF
        '515050.XSHG',  # 5GETF
        '159852.XSHE',  # 软件ETF嘉实
        '159998.XSHE',  # 计算机ETF天弘
        # 电力/电网
        '159611.XSHE',  # 电力ETF
        '159326.XSHE',  # 电网设备ETF
        # 机器人
        '562500.XSHG',  # 机器人ETF
        # 新能源/储能
        '516160.XSHG',  # 新能源ETF
        '515790.XSHG',  # 光伏ETF
        '159755.XSHE',  # 电池ETF广发
        '159566.XSHE',  # 储能电池ETF易方达
        # 卫星/军工/高端制造
        '159206.XSHE',  # 卫星ETF
        '512660.XSHG',  # 军工ETF
        '159227.XSHE',  # 航空航天ETF华夏
        '159667.XSHE',  # 工业母机ETF国泰
        '159638.XSHE',  # 高端装备ETF嘉实
        '515030.XSHG',  # 新汽车ETF
        # 港股
        '513090.XSHG',  # 香港证券ETF
        '513750.XSHG',  # 港股非银ETF
        '513190.XSHG',  # H股金融ETF
        '513630.XSHG',  # 香港红利ETF
        '510900.XSHG',  # 恒生中国ETF
        '513180.XSHG',  # 恒生科技ETF
        '513330.XSHG',  # 恒生互联ETF
        '159605.XSHE',  # 中概互联ETF广发
        '513120.XSHG',  # 港股创新药ETF
        '159892.XSHE',  # 恒生医药ETF
        '513970.XSHG',  # 恒生消费ETF
        '159323.XSHE',  # 港股通汽车ETF华夏
        # 医药
        '159992.XSHE',  # 创新药ETF银华
        '512010.XSHG',  # 医药ETF
        '512170.XSHG',  # 医疗ETF
        '159883.XSHE',  # 医疗器械ETF永赢
        # 日经纳指/海外
        '513520.XSHG',  # 日经225ETF
        '513100.XSHG',  # 纳指ETF
        '159509.XSHE',  # 纳指科技ETF景顺
        '513400.XSHG',  # 道琼斯ETF
        '513500.XSHG',  # 标普500ETF
        '513030.XSHG',  # 德国ETF
        '520830.XSHG',  # 沙特ETF
        '159502.XSHE',  # 标普生物科技ETF嘉实
        '159529.XSHE',  # 标普消费ETF景顺
        # 宽基/红利/转债
        '159915.XSHE',  # 创业板ETF
        '588080.XSHG',  # 科创50ETF
        '512050.XSHG',  # A500ETF
        '563300.XSHG',  # 中证2000ETF
        '512890.XSHG',  # 红利低波ETF
        '510880.XSHG',  # 红利ETF
        '511380.XSHG',  # 转债ETF
        # 化工/原油/豆粕/煤炭/油气/周期
        '159870.XSHE',  # 化工ETF
        '501018.XSHG',  # 南方原油
        '561360.XSHG',  # 石油ETF
        '159985.XSHE',  # 豆粕ETF
        '515220.XSHG',  # 煤炭ETF
        '159518.XSHE',  # 标普油气ETF嘉实
        '515210.XSHG',  # 钢铁ETF
        # 黄金/白银/有色
        '518880.XSHG',  # 黄金ETF
        '517520.XSHG',  # 黄金股ETF
        '161226.XSHE',  # 国投白银LOF
        '512400.XSHG',  # 有色ETF
        '560860.XSHG',  # 工业有色ETF
        '562800.XSHG',  # 稀有金属ETF
        '516150.XSHG',  # 稀土ETF基金
        '561330.XSHG',  # 矿业ETF
        # 银行/证券/金融科技
        '512800.XSHG',  # 银行ETF
        '512880.XSHG',  # 证券ETF
        '159851.XSHE',  # 金融科技ETF华宝
        # 消费/农业/传媒/其它
        '159928.XSHE',  # 消费ETF汇添富
        '515170.XSHG',  # 食品饮料ETF
        '512690.XSHG',  # 酒ETF
        '159766.XSHE',  # 旅游ETF富国
        '159865.XSHE',  # 养殖ETF国泰
        '159825.XSHE',  # 农业ETF富国
        '159869.XSHE',  # 游戏ETF华夏
        '512980.XSHG',  # 传媒ETF
        '512200.XSHG',  # 地产ETF
        '513360.XSHG',  # 教育ETF
    ]

    # ========== 可调参数（★改参数只动这里，函数内统一读 g.xxx） ==========

    # ========== 市场状态检测参数 ==========
    g.weak_ma_lookback = 10                  # 4指数法均线周期（MA10）

    # ========== 正常期参数（动量版） ==========
    g.holdings_num = 1                       # 同时持仓数（等权分配）
    g.min_trade_amount = 5000
    g.momentum_lookback = 20                  # 动量窗口（20日+当日=21个点）
    g.momentum_halflife = 10                  # 指数权重半衰期（天）★唯一改点
    g.r2_min_normal = 0.6                     # 指数加权R²下限（原0.4）
    g.pattern_boost = 1.1                     # 非兜底形态评分加成（兜底不乘）
    g.momentum_filter_lookback = 5            # 5日动量过滤窗口（5日+当日=6个点）
    g.max_5d_momentum = 100                   # 5日动量分上限（>此值→短期涨太猛，排除）
    g.max_20d_momentum = 100                  # 20日动量分上限（>此值→趋势过猛，排除）
    g.momentum_3d_lookback = 3                # 3日动量过滤窗口（3日+当日=4个点）
    g.min_3d_momentum = 0                     # 3日动量分下限（<0 → 近3日走弱，排除）
    g.enable_pattern_filter = True            # 形态过滤+乘分开关（False=全池动量排序，不乘分）

    # ========== 运行时变量 ==========
    g.last_trade_date = None
    g._regime_cache = 'normal'
    g._regime_cache_date = None
    g.regime_history = []                # 双态记录 [{date, regime, normal, weak}]

    # ========== 定时任务 ==========
    run_daily(check_positions, time='before_open')
    run_daily(market_regime_check, time='11:30')  # 午盘收盘时检测市场状态
    run_daily(afternoon_routine, time='13:00')     # 午后交易
    run_daily(record_regime_daily, time='15:05')   # 记录当日三态
    run_daily(daily_summary, time='15:06')

    log.info(f"ETF池: {len(g.etf_pool)}只")
    log.info(f"持仓: {g.holdings_num}只等权（每只目标市值=总资产/{g.holdings_num}）")
    log.info(f"市场检测: 4指数MA{g.weak_ma_lookback}（仅日志，不参与选股）")
    log.info(f"评分: {g.momentum_lookback}日动量(五福式: 年化×R², 半衰期{g.momentum_halflife}天指数加权) "
             f"形态过滤{'✅开' if g.enable_pattern_filter else '⛔关'} "
             f"非兜底形态×{g.pattern_boost if g.enable_pattern_filter else 1.0}")
    log.info(f"过滤: 近3日跌幅<4% + 指数加权R²≥{g.r2_min_normal} + 20日动量≤{g.max_20d_momentum} + 5日动量≤{g.max_5d_momentum} + 3日动量≥{g.min_3d_momentum}")
    print_weight_distribution(g.momentum_lookback)
    log.info("【咕咕嘎嘎 v2.2.3】初始化完成")


# ==================== 开盘检查 ====================

def check_positions(context):
    log.info(f"【开盘】{context.current_dt.strftime('%Y-%m-%d')}")


# ==================== 市场状态检测（11:30执行） ====================

def market_regime_check(context):
    """午盘收盘时检测市场状态（仅日志，不参与选股）"""
    regime = detect_market_regime(context)
    log.info(f"【午盘状态】{'🟢 正常' if regime == 'normal' else '🔴 走弱'}（仅记录，选股统一形态+动量）")


# ==================== 核心交易(13:00) — 三态自适应 ====================

def afternoon_routine(context):
    """
    午后交易主流程 — 形态+动量评分（市场状态仅日志）
    """
    log.info(f"\n{'='*60}")
    log.info(f"【午后交易v2.2】{context.current_dt.strftime('%Y-%m-%d')}")

    # 检测市场状态（仅打印日志，不参与选股逻辑）
    regime = detect_market_regime(context)
    log.info(f"【市场状态】{'🟢 正常' if regime == 'normal' else '🔴 走弱'}（仅日志，选股统一形态+动量）")

    # 获取评分排名（市场状态不参与选股）
    ranked = get_ranked_etfs(context)

    # 当前持仓列表
    current_holdings = [sec for sec, pos in context.portfolio.positions.items() if pos.total_amount > 0]

    # 无合格标的 → 清仓
    if not ranked:
        for sec in current_holdings:
            cost_price = context.portfolio.positions[sec].avg_cost
            curr_price = get_current_data()[sec].last_price
            profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
            order_target_value(sec, 0)
            log.info(f"【清仓】{get_security_name(sec)} 盈亏{profit_pct:+.2f}% → 无ETF通过筛选")
        if not current_holdings:
            log.info("【空仓】无ETF通过筛选")
        return

    def log_etf_info(r):
        return (f"动量{r['total_score']:.1f} {r['pattern']} "
                f"R²={r['r_squared']:.3f} "
                f"MA20:{r['MA20']:.3f} 现价{r['current_price']:.3f}")

    # ===== 目标持仓: 排名前 g.holdings_num 名，等权分配 =====
    target = ranked[:g.holdings_num]
    target_codes = [t['etf'] for t in target]
    per_position = context.portfolio.total_value / len(target)

    # 1) 卖出不在目标中的持仓（排名掉出前N）
    for sec in current_holdings:
        if sec not in target_codes:
            cost_price = context.portfolio.positions[sec].avg_cost
            curr_price = get_current_data()[sec].last_price
            profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
            order_target_value(sec, 0)
            log.info(f"【卖出】{get_security_name(sec)} 盈亏{profit_pct:+.2f}% → 掉出前{g.holdings_num}名")

    # 2) 买入/调仓目标持仓（等权）
    for t in target:
        if t['etf'] in current_holdings:
            log.info(f"【调仓】{get_security_name(t['etf'])} 目标{per_position:.0f}元 | {log_etf_info(t)}")
        else:
            log.info(f"【买入】{get_security_name(t['etf'])} 目标{per_position:.0f}元 | {log_etf_info(t)}")
        order_target_value(t['etf'], per_position)


# ==================== 三态记录 + 画图 ====================

def record_regime_daily(context):
    """
    每日记录双态到 g.regime_history + 聚宽 record() 自动画图
    record() 是聚宽内置API，回测结果页自动生成曲线

    画两条线：
      🟢 normal  = 1 / 0  （正常期）
      🔴 weak    = 1 / 0  （走弱期）
    """
    regime = detect_market_regime(context)
    today = context.current_dt.date().strftime('%Y-%m-%d')

    normal  = 1 if regime == 'normal' else 0
    weak    = 1 if regime == 'weak' else 0

    # 聚宽 record() 自动画图
    record(normal=normal, weak=weak)

    # 同时记录到历史（供研究分析用）
    g.regime_history.append({
        'date': today, 'regime': regime,
        'normal': normal, 'weak': weak,
    })
    log.info(f"【双态记录】{today} → {regime}  normal={normal} weak={weak}")


# ==================== 盘后总结 ====================

def daily_summary(context):
    total_value = context.portfolio.total_value
    total_returns = (total_value / context.portfolio.starting_cash - 1) * 100
    cash = context.portfolio.available_cash
    regime = getattr(g, '_regime_cache', 'unknown')

    log.info(f"\n{'='*60}")
    log.info(f"【盘后总结v2.2】{context.current_dt.strftime('%Y-%m-%d')}")
    log.info(f"市场状态: {'🟢 正常' if regime == 'normal' else '🔴 走弱'}")
    log.info(f"总资产: {total_value:.2f} | 累计收益: {total_returns:.2f}% | "
             f"现金: {cash:.2f}")

    has_pos = False
    for sec, pos in context.portfolio.positions.items():
        if pos.total_amount > 0:
            has_pos = True
            profit = (pos.price / pos.avg_cost - 1) * 100 if pos.avg_cost > 0 else 0
            try:
                name = get_security_name(sec)
            except:
                name = sec
            log.info(f"  持仓: {name} | {pos.total_amount}份 | "
                     f"成本{pos.avg_cost:.3f} 现价{pos.price:.3f} | "
                     f"收益{profit:+.2f}% {'📈' if profit > 0 else '📉'}")
    if not has_pos:
        log.info("  持仓: 空仓 💤")

    log.info(f"{'='*60}\n")
