# ====================================================================
# 咕咕嘎嘎 ETF 策略 v2.1 — 形态精选+强度排名+自然换仓
# 聚宽(JoinQuant)平台 | 单指持仓 | 每日13:00轮动
#
# [核心逻辑]
#   ETF池(34只) → 形态判定(均线排列/缩量回踩/主升浪回踩低吸/兜底) →
#   过滤(近3日跌幅<4% + 20日R²>0.4 + 暴涨/涨幅过高) → 1.0强度评分排名 → 自然换仓
#
# [形态系统] (从2.0的Combo六维精简为4种)
#   1. 均线排列 — MA5>MA10>MA20+价在MA5上+MA20斜率正+量比>1.0
#   2. 缩量回踩 — 触碰MA10+价在MA20上+RSI 45-60+量比<0.7
#   3. 主升浪回踩低吸 — 多头排列+触碰MA10+MA20斜率正+缩量<0.8
#   4. 兜底(宽松多头) — MA5>MA10>MA20+量比>0.8+价在MA20上
#
# [交易规则]
#   - 买入: 形态判定通过 + 硬过滤通过 → 强度    排名第1名 → 买入
#   - 卖出: 仅自然换仓(无强制止盈/止损)
#   - 清仓: 无ETF通过形态判定时清仓持现金
# ====================================================================

import numpy as np
import pandas as pd
from jqdata import *
from datetime import datetime, date, timedelta
import math


# ==================== 工具函数 ====================

def get_name(code):
    try:
        return get_current_data()[code].name
    except:
        return "未知"


def get_security_name(code):
    return f"{get_name(code)}({code})"


# ==================== R²计算 ====================

def calc_r_squared(close_prices, period=20):
    """
    计算最近period日对数价格的加权R²
    权重线性递增(近重远轻)，衡量趋势线性强度
    """
    if close_prices is None or len(close_prices) < period:
        return 0
    y = np.log(close_prices[-period:].astype(float))
    x = np.arange(len(y))
    weights = np.linspace(1, 2, len(y))
    W = weights ** 2
    W_sum = np.sum(W)
    x_bar = np.sum(W * x) / W_sum
    y_bar = np.sum(W * y) / W_sum
    dx = x - x_bar
    dy = y - y_bar
    variance_x = np.sum(W * dx ** 2)
    if variance_x == 0:
        return 0
    slope = np.sum(W * dx * dy) / variance_x
    intercept = y_bar - slope * x_bar
    y_pred = slope * x + intercept
    ss_res = np.sum(W * (y - y_pred) ** 2)
    ss_tot = np.sum(W * (y - np.mean(y)) ** 2)
    if ss_tot == 0:
        return 0
    return 1 - ss_res / ss_tot


# ==================== 强度评分(来自1.0) ====================

def score_strength(price_series):
    """
    强度评分 (0-30)
    5/10/20日涨幅加权归一化 ×3
    来源: 咕咕嘎嘎1.0
    """
    if len(price_series) < 21:
        return 0

    close = price_series[-1]
    ret_5d  = close / price_series[-6] - 1
    ret_10d = close / price_series[-11] - 1
    ret_20d = close / price_series[-21] - 1

    def normalize(ret, max_ret=0.15, min_ret=-0.10):
        if ret >= max_ret:
            return 10.0
        elif ret <= min_ret:
            return 0.0
        return (ret - min_ret) / (max_ret - min_ret) * 10.0

    weighted = normalize(ret_5d) * 0.5 + normalize(ret_10d) * 0.3 + normalize(ret_20d) * 0.2
    return weighted * 3  # 0-30


# ==================== 暴涨/涨幅过高过滤 ====================

def check_surge_and_excessive_filter(close_series, current_price, etf_name, context):
    """
    单日暴涨过滤：
    今日涨太多且占3日比例过高 → 一日游脉冲，排除
    """
    if len(close_series) < 4:
        return True

    prev_close = close_series[-2]
    close_3d_ago = close_series[-4]

    if prev_close <= 0 or close_3d_ago <= 0:
        return True

    ret_1d = (current_price - prev_close) / prev_close
    ret_3d = (current_price - close_3d_ago) / close_3d_ago

    # Filter A: 单日暴涨
    if ret_1d > g.surge_filter_daily_pct:
        if ret_3d > 0 and ret_3d / ret_1d < g.surge_filter_3d_ratio:
            log.info(f"  🚫 {etf_name} 单日暴涨过滤: "
                     f"今日{ret_1d*100:.1f}% 占3日{ret_3d*100:.1f}%比例过高，排除")
            return False

    return True


# ==================== 形态判定(源自2.0 Combo核心条件) ====================

def check_pattern_bull_arrange(latest):
    """
    均线排列 — 标准多头排列
    源自2.0 combo_6 core: MA5>MA10>MA20 + 价在MA5上 + MA20斜率正 + 量比>1.0
    """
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
    """
    缩量回踩 — 洗盘期缩量回调
    源自2.0 combo_2 core: 触碰MA10(-5%~-2%) + 在MA20上 + RSI 45-60 + 量比<0.7
    """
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
    """
    主升浪回踩低吸
    源自2.0 combo_4 core: 多头排列+触碰MA10(3%)+MA20斜率正+缩量<0.8
    """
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
    """
    兜底(宽松多头) — 2.0的兜底逻辑
    MA5>MA10>MA20 + 量比>0.8 + 价在MA20上
    """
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

def evaluate_etf(etf_code, context):
    """
    单只ETF综合评定：
    1. 特征工程(计算MA/RSI/量比等)
    2. 形态判定(4种形态依次检查)
    3. 硬过滤(近3日跌幅<4% + 20日R²>0.4 + 暴涨/涨幅过高过滤)
    4. 强度评分(来自1.0)
    返回 dict 或 None
    """
    etf_name = get_name(etf_code)
    try:
        # ---- 获取数据 ----
        df = attribute_history(etf_code, 80, '1d',
                               ['close', 'volume'],
                               skip_paused=False)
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

        # ---- 计算MA ----
        close_list = close_vals.tolist() + [float(current_price)]
        if len(close_list) < 20:
            return None
        MA5  = float(sum(close_list[-5:]) / 5)
        MA10 = float(sum(close_list[-10:]) / 10)
        MA20 = float(sum(close_list[-20:]) / 20)

        # ---- MA斜率 ----
        # 近5日MA20的变化率
        if len(close_list) >= 25:
            ma20_5ago = float(np.mean(close_list[-25:-20]))
            ma20_slope = (MA20 - ma20_5ago) / (ma20_5ago + 0.0001)
        else:
            ma20_slope = 0

        # ---- RSI(14) ----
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

        # ---- 异常加速检测(突然的加速上涨) ----
        # 近3日涨幅 vs 按20日趋势预期的3日涨幅，比值>2.5视为异常加速
        if len(price_series) >= 21:
            ret_3d = price_series[-1] / price_series[-4] - 1
            ret_20d = price_series[-1] / price_series[-21] - 1
            expected_3d = (1 + max(ret_20d, 0)) ** (3/20) - 1
            accel_ratio = ret_3d / (expected_3d + 0.0001) if expected_3d > 0.002 else 1.0
        else:
            accel_ratio = 1.0

        # ---- 量比(当日预估/5日均量) ----
        if len(vol_vals) >= 5:
            vol_ma5 = np.mean(vol_vals[-5:])
        else:
            vol_ma5 = np.mean(vol_vals)
        # 当日量使用已经发生的分钟数据估算全天
        now = context.current_dt
        elapsed = (now.hour - 9) * 60 + now.minute - 30
        if now.hour >= 13:
            elapsed -= 90
        elapsed = max(1, min(elapsed, 240))
        try:
            today_vol_df = get_price(etf_code,
                start_date=context.current_dt.date(),
                end_date=context.current_dt,
                frequency='1m', fields=['volume'],
                panel=False, fill_paused=False)
            if today_vol_df is not None and not today_vol_df.empty:
                today_vol = today_vol_df['volume'].sum()
                projected_vol = today_vol * (240.0 / elapsed)
            else:
                projected_vol = vol_vals[-1]
        except:
            projected_vol = vol_vals[-1]
        volume_ratio = projected_vol / (vol_ma5 + 0.0001)

        # ---- 构建latest dict给形态判定 ----
        latest = {
            'close': float(current_price),
            'ma5': MA5,
            'ma10': MA10,
            'ma20': MA20,
            'ma20_slope': ma20_slope,
            'rsi_14': rsi_14,
            'volume_ratio': volume_ratio,
        }

        # ==================== 形态判定 ====================
        patterns = [
            check_pattern_bull_arrange,
            check_pattern_pullback_shrink,
            check_pattern_main_up_pullback,
            check_pattern_fallback,
        ]
        matched_pattern = None
        matched_name = None
        for check_fn in patterns:
            ok, name = check_fn(latest)
            if ok:
                matched_pattern = name
                matched_name = name
                break

        if matched_pattern is None:
            return None

        # ==================== 硬过滤 ====================

        # 过滤1: 近3日单日跌幅<4%
        if len(close_list) >= 4:
            bad_drop = False
            for i in range(1, 4):
                p_prev = close_list[-(i+1)]
                if p_prev <= 0:
                    continue
                if close_list[-i] / p_prev < 0.96:  # 跌超4%
                    bad_drop = True
                    break
            if bad_drop:
                log.debug(f"  ✗ {etf_name} 近3日单日跌幅>4%")
                return None

        # 过滤2: 20日R² > 0.4
        r2 = calc_r_squared(close_vals, 20)
        if r2 <= 0.4:
            log.debug(f"  ✗ {etf_name} R²={r2:.3f}≤0.4")
            return None

        # ===== 过滤3: 单日暴涨过滤 =====
        if not check_surge_and_excessive_filter(close_vals, current_price, etf_name, context):
            return None

        # ===== 过滤4: 异常加速过滤 =====
        if accel_ratio > g.max_accel_ratio:
            log.info(f"  🚫 {etf_name} 异常加速过滤: "
                     f"加速比{accel_ratio:.1f}x > {g.max_accel_ratio:.0f}x，排除")
            return None

        # ===== 过滤5: 3日涨幅过高过滤 =====
        if len(close_list) >= 4:
            ret_3d = current_price / close_list[-4] - 1
            if ret_3d > g.max_3d_return:
                log.info(f"  🚫 {etf_name} 3日涨幅过高过滤: "
                         f"3日涨{ret_3d*100:.1f}% > {g.max_3d_return*100:.0f}%，排除")
                return None

        # ==================== 强度评分(1.0) ====================
        strength = score_strength(price_series)

        log.info(f"  ✓ {etf_name} "
                 f"强度{strength:5.1f} | {matched_name} | "
                 f"R²={r2:.3f} | "
                 f"量比{volume_ratio:.2f} | "
                 f"MA5/10/20 {MA5:.3f}/{MA10:.3f}/{MA20:.3f} | "
                 f"RSI{rsi_14:.1f}")

        return {
            'etf': etf_code,
            'etf_name': etf_name,
            'total_score': strength,
            'strength_score': strength,
            'pattern': matched_name,
            'r_squared': r2,
            'accel_ratio': accel_ratio,
            'current_price': current_price,
            'MA5': MA5,
            'MA10': MA10,
            'MA20': MA20,
            'rsi_14': rsi_14,
            'volume_ratio': volume_ratio,
        }

    except Exception as e:
        log.debug(f"评定失败 {etf_code}: {e}")
        return None


# ==================== 评分排序 ====================

def get_ranked_etfs(context):
    """
    全池评定 → 按强度分降序排列
    """
    results = []
    for etf in g.etf_pool:
        data = evaluate_etf(etf, context)
        if data:
            results.append(data)

    results.sort(key=lambda x: x['total_score'], reverse=True)

    if results:
        log.info(f"【强度排名】共{len(results)}只ETF通过形态+过滤（前{min(8,len(results))}只）:")
        for i, r in enumerate(results[:8]):
            log.info(f"  #{i+1} 强度{r['total_score']:5.1f} | "
                     f"{r['etf_name']:>8s} | {r['pattern']} | "
                     f"R²={r['r_squared']:.3f} | "
                     f"MA20:{r['MA20']:.3f} 现价:{r['current_price']:.3f}")
        if len(results) > 8:
            log.info(f"  ... 还有{len(results)-8}只")
    else:
        log.info("【强度排名】无ETF通过形态+过滤")

    return results


# ==================== 初始化 ====================

def initialize(context):
    """
    策略初始化:
    1. 交易设置
    2. ETF池(11大类30只)
    3. 参数
    4. 定时任务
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

    log.info("=" * 50)
    log.info("【咕咕嘎嘎ETF策略 v2.1 — 形态精选+强度排名+自然换仓】")
    log.info("=" * 50)

    # ========== ETF池 (11大类 34只) ==========
    g.etf_pool = [
        # 科技
        '513310.XSHG',  # 中韩半导体ETF
        '159516.XSHE',  # 半导体设备ETF
        '159732.XSHE',  # 消费电子ETF华夏
        '588170.XSHG',  # 科创半导
        '159995.XSHE',  # 芯片ETF华夏
        '515880.XSHG',  # 通信ETF(含CPO光通信)
        # 电力/电网
        '159611.XSHE',  # 电力ETF
        '159326.XSHE',  # 电网设备ETF
        # 机器人
        '562500.XSHG',  # 机器人ETF
        # 新能源
        '516160.XSHG',  # 新能源ETF
        '515790.XSHG',  # 光伏ETF
        '159755.XSHE',  # 电池ETF广发
        # 卫星
        '159206.XSHE',  # 卫星ETF
        # 港股创新药/港股互联网
        '513120.XSHG',  # 港股创新药ETF
        '159892.XSHE',  # 恒生医药ETF
        '513180.XSHG',  # 恒生科技ETF
        '513330.XSHG',  # 恒生互联ETF
        # 日经纳指/海外
        '513520.XSHG',  # 日经225ETF
        '513100.XSHG',  # 纳指ETF
        '159509.XSHE',  # 纳指科技ETF景顺
        '513400.XSHG',  # 道琼斯ETF
        '513500.XSHG',  # 标普500ETF
        #宽基
        '159915.XSHE',  # 创业板ETF
        '588080.XSHG',  # 科创50ETF
        # 化工/原油/豆粕/煤炭/油气
        '159870.XSHE',  # 化工ETF
        '501018.XSHG',  # 南方原油
        '159985.XSHE',  # 豆粕ETF
        '515220.XSHG',  # 煤炭ETF
        '159518.XSHE',  # 标普油气ETF嘉实
        # 黄金/白银/有色
        '518880.XSHG',  # 黄金ETF
        '161226.XSHE',  # 国投白银LOF
        '512400.XSHG',  # 有色ETF

        # 银行/证券
        '512800.XSHG',  # 银行ETF
        '512880.XSHG',  # 证券ETF
    ]

    # ========== 参数 ==========
    g.holdings_num = 1
    g.min_trade_amount = 5000
    g.surge_filter_daily_pct = 0.04           # 单日涨幅超过此值触发暴涨过滤
    g.surge_filter_3d_ratio = 1.3             # 3日/单日涨幅比 < 此值则今日贡献过大（单日暴涨）
    g.max_accel_ratio = 2.5                   # 异常加速阈值（accel_ratio > 此值→剔除）
    g.max_3d_return = 0.15                    # 3日涨幅上限（>此值→剔除）

    # ========== 运行时变量 ==========
    g.last_trade_date = None

    # ========== 定时任务 ==========
    run_daily(check_positions, time='before_open')
    run_daily(afternoon_routine, time='13:00')
    run_daily(daily_summary, time='15:05')

    log.info(f"ETF池: {len(g.etf_pool)}只 (科技6+电力2+机器人1+新能源3+卫星1+医药2+港股互联2+海外5+商品3+有色2+宽基2+金融2)")
    log.info(f"形态: 均线排列 / 缩量回踩 / 主升浪回踩低吸 / 兜底多头")
    log.info(f"过滤: 近3日跌幅<4% + 20日R²>0.4 + 单日暴涨 + 异常加速 + 3日涨幅<15%")
    log.info(f"排名: 1.0强度评分(5/10/20日涨幅加权)")
    log.info("卖出: 仅自然换仓")
    log.info("【咕咕嘎嘎 v2.1】初始化完成")


# ==================== 开盘检查 ====================

def check_positions(context):
    log.info(f"【开盘】{context.current_dt.strftime('%Y-%m-%d')}")


# ==================== 核心交易(13:00) — 自然换仓 ====================

def afternoon_routine(context):
    """
    午后交易主流程:
    1. 遍历ETF池进行形态判定+过滤+强度排名
    2. 如持仓不是第1名且第1名评分更高 → 换仓
    """
    log.info(f"\n{'='*50}")
    log.info(f"【午后交易】{context.current_dt.strftime('%Y-%m-%d')}")

    # 获取强度排名
    ranked = get_ranked_etfs(context)

    # 当前持仓
    current_holding = None
    for sec in context.portfolio.positions:
        pos = context.portfolio.positions[sec]
        if pos.total_amount > 0:
            current_holding = sec
            break

    # 无合格标的 → 清仓
    if not ranked:
        if current_holding:
            cost_price = context.portfolio.positions[current_holding].avg_cost
            curr_price = get_current_data()[current_holding].last_price
            profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
            order_target_value(current_holding, 0)
            log.info(f"【清仓】{get_security_name(current_holding)} 盈亏{profit_pct:+.2f}% → 无ETF通过形态判定")
        else:
            log.info("【空仓】无ETF通过形态判定")
        return

    best = ranked[0]
    best_code = best['etf']

    def log_etf_info(r):
        return (f"强度{r['total_score']:.1f} {r['pattern']} "
                f"加速{r.get('accel_ratio',1):.1f}x "
                f"R²{r['r_squared']:.3f} "
                f"MA20{r['MA20']:.3f} 现价{r['current_price']:.3f}")

    # 无持仓 → 直接买入第1名
    if current_holding is None:
        available = context.portfolio.total_value
        if available > g.min_trade_amount:
            order_target_value(best_code, available)
            log.info(f"【买入开仓】{get_security_name(best_code)} 全仓{available:.0f}元 | {log_etf_info(best)}")
        return

    # 已有持仓 → 检查换仓
    current_in_rank = None
    for s in ranked:
        if s['etf'] == current_holding:
            current_in_rank = s
            break

    if current_in_rank is None:
        # 持仓不在排名中 → 换入第1名
        cost_price = context.portfolio.positions[current_holding].avg_cost
        curr_price = get_current_data()[current_holding].last_price
        profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【形态失配→换仓】{get_security_name(current_holding)} 盈亏{profit_pct:+.2f}% → 形态不达标")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【换入#{1}】{get_security_name(best_code)} | {log_etf_info(best)}")
        return

    # 自然换仓
    if best_code != current_holding and best['total_score'] > current_in_rank['total_score']:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        curr_price = get_current_data()[current_holding].last_price
        profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【自然换仓】{get_security_name(current_holding)} "
                 f"强度{current_in_rank['total_score']:.1f}→{best['total_score']:.1f} | "
                 f"盈亏{profit_pct:+.2f}%")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【换入#{1}】{get_security_name(best_code)} | {log_etf_info(best)}")
        return

    # 持有不动
    log.info(f"【持有】{get_security_name(current_holding)} | {log_etf_info(current_in_rank)} | "
             f"RSI{current_in_rank['rsi_14']:.1f} 量比{current_in_rank['volume_ratio']:.2f}")


# ==================== 盘后总结 ====================

def daily_summary(context):
    total_value = context.portfolio.total_value
    total_returns = (total_value / context.portfolio.starting_cash - 1) * 100
    cash = context.portfolio.available_cash

    log.info(f"\n{'='*60}")
    log.info(f"【盘后总结】{context.current_dt.strftime('%Y-%m-%d')}")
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
