# ====================================================================
# 咕咕嘎嘎 ETF 策略 v1.0 — MA(5/10/20) + RSI 双核择时轮动
# 聚宽(JoinQuant)平台 | 单指持仓 | 每日13:00轮动
# ====================================================================
#
# [核心逻辑]
#   ETF池(30只) → 每日评分排序 → 取第1名买入/持有 → 评分下降则轮动
#
# [评分系统]  趋势分(0-40) + RSI分(0-30) + 强度分(0-30) = 总分(0-100)
#   - 趋势分: MA5/MA10/MA20 排列形态 + 价格相对MA位置
#   - RSI分: RSI(14)位置 + RSI(5)/RSI(14)方向
#   - 强度分: 5/10/20日涨幅加权归一化
#
# [交易规则]
#   - 买入: 评分第1名 + 总分≥50 + 价格>MA20
#   - 卖出: 总分<30 或 价格跌破MA20×0.95 或 轮动换仓
#   - 持仓: 仅持1只, 全仓
#   - 防御: 空仓(无合格标的时持现金)
#   - 无止损, 靠评分系统自然轮动
#
# ====================================================================

import numpy as np
import pandas as pd
from jqdata import *
from datetime import datetime, date, timedelta


# ==================== 工具函数 ====================

def get_name(code):
    """获取ETF中文名称"""
    try:
        return get_current_data()[code].name
    except:
        return "未知"


def get_security_name(code):
    """获取带代码的名称"""
    try:
        return f"{get_name(code)}({code})"
    except:
        return code


# ==================== 初始化 ====================

def initialize(context):
    """
    策略初始化:
    1. 交易设置(ETF费率/基准)
    2. ETF池定义(11大类30只)
    3. 核心参数
    4. 定时任务
    """
    # ---------- 交易设置 ----------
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
    log.info("【咕咕嘎嘎ETF策略 v1.0】初始化开始")
    log.info("=" * 50)

    # ========== ETF池 (11大类 30只) ==========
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
        # 日经纳指
        '513520.XSHG',  # 日经225ETF
        '513100.XSHG',  # 纳指ETF
        '159509.XSHE',  # 纳指科技ETF景顺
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
        #银行/证券
        '512800.XSHG',  # 银行ETF
        '512880.XSHG',  # 证券ETF
    ]

    # ========== MA均线参数 ==========
    g.ma_short = 5       # 短期
    g.ma_mid   = 10      # 中期
    g.ma_long  = 20      # 长期

    # ========== RSI参数 ==========
    g.rsi_period_fast = 5      # 短线RSI(方向判定)
    g.rsi_period_std  = 14     # 标准RSI(位置判定)
    g.rsi_overbought  = 80     # 超买阈值
    g.rsi_oversold    = 30     # 超卖阈值

    # ========== 评分参数 ==========
    g.buy_threshold  = 50      # 买入最低总分
    g.sell_threshold = 30      # 卖出触发总分

    # ========== 交易参数 ==========
    g.holdings_num = 1                     # 仅持1只
    g.min_trade_amount = 5000              # 最小交易金额

    # ========== 运行时变量 ==========
    g.last_trade_date = None

    # ========== 注册定时任务 ==========
    run_daily(check_positions, time='before_open')
    run_daily(afternoon_routine, time='13:00')
    run_daily(daily_summary, time='15:05')

    log.info(f"ETF池: {len(g.etf_pool)}只 (科技6+电力2+机器人1+新能源3+卫星1+医药2+港股互联2+日经纳指2+商品3+金融有色4)")
    log.info(f"MA参数: {g.ma_short}/{g.ma_mid}/{g.ma_long}  RSI: {g.rsi_period_std}/{g.rsi_period_fast}")
    log.info(f"买入阈值: {g.buy_threshold}  卖出阈值: {g.sell_threshold}")
    log.info("【咕咕嘎嘎ETF策略】初始化完成")


# ==================== RSI计算 ====================

def calc_rsi(close_prices, period=14):
    """
    RSI = 100 - 100 / (1 + RS), 防NaN
    """
    # 剔除NaN
    clean = close_prices[~np.isnan(close_prices)]
    if len(clean) < period + 1:
        return None

    deltas = np.diff(clean)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)

    avg_gain = np.mean(gains[-period:])
    avg_loss = np.mean(losses[-period:])

    if avg_loss == 0:
        return 100.0
    if avg_gain == 0:
        return 0.0

    rs = avg_gain / avg_loss
    rsi = 100 - 100 / (1 + rs)
    return rsi


# ==================== 趋势评分 0-40 ====================

def score_trend_from_ma(MA5, MA10, MA20, current_price):
    """
    趋势评分核心逻辑 (直接传MA值)
    - MA排列形态 (0-20)
    - 价格相对位置 (0-20)
    """
    # ---- MA排列形态分 (0-20) ----
    if MA5 > MA10 > MA20:
        gap_short = (MA5 - MA10) / MA10
        gap_long  = (MA10 - MA20) / MA20
        if gap_short > 0.005 and gap_long > 0.01:
            ma_shape = 20        # 强势多头
        elif gap_short > 0 and gap_long > 0:
            ma_shape = 15        # 多头间距收窄
        else:
            ma_shape = 12        # 多头但靠近
    elif abs(MA5 / MA10 - 1) < 0.003 and MA10 > MA20:
        ma_shape = 10            # 多头收敛
    elif (MA5 > MA10 and MA20 > MA10) or (MA10 > MA5 and MA20 > MA5):
        ma_shape = 5             # 交叉震荡
    elif MA5 < MA10 < MA20:
        ma_shape = 2 if MA5 / MA10 >= 0.995 else 0  # 空头
    else:
        ma_shape = 3

    # ---- 价格相对位置分 (0-20) ----
    if current_price > MA20 and current_price > MA10:
        if current_price > MA20 * 1.05:
            price_pos = 20
        elif current_price > MA10 * 1.02:
            price_pos = 18
        else:
            price_pos = 15
    elif current_price > MA20 and current_price <= MA10:
        price_pos = 10
    elif current_price <= MA20 and current_price > MA5:
        price_pos = 5
    elif current_price <= MA5 and current_price > MA20 * 0.95:
        price_pos = 3
    else:
        price_pos = 0

    return ma_shape + price_pos


# ==================== RSI评分 0-30 ====================

def score_rsi(close_prices, current_price, MA20):
    """
    RSI动量层评分 (0-30分)
    - RSI(14)位置分 (0-15)
    - RSI趋势方向分 (0-15)
    """
    if len(close_prices) < g.rsi_period_std + 5:
        return 0

    rsi14 = calc_rsi(close_prices, g.rsi_period_std)
    rsi5  = calc_rsi(close_prices, g.rsi_period_fast)

    if rsi14 is None or rsi5 is None:
        return 0

    # RSI方向: 前一日 vs 当日
    rsi5_now  = calc_rsi(close_prices[-(g.rsi_period_fast + 2):], g.rsi_period_fast)
    rsi5_prev = calc_rsi(close_prices[-(g.rsi_period_fast + 3):-1], g.rsi_period_fast)
    rsi14_now  = calc_rsi(close_prices[-(g.rsi_period_std + 2):], g.rsi_period_std)
    rsi14_prev = calc_rsi(close_prices[-(g.rsi_period_std + 3):-1], g.rsi_period_std)

    # ---- RSI(14)位置分 (0-15) ----
    is_up_trend = current_price > MA20

    if is_up_trend:
        if 30 <= rsi14 <= 50:
            rsi_pos = 12 + (rsi14 - 30) / 20 * 3          # 12-15, 黄金买点区
        elif 50 < rsi14 <= 65:
            rsi_pos = 10 - (rsi14 - 50) / 15 * 4          # 6-10, 中性偏强
        elif 65 < rsi14 <= 80:
            rsi_pos = 5 - (rsi14 - 65) / 15 * 2           # 3-5, 强势但防超买
        elif rsi14 < 30:
            rsi_pos = 8 + (30 - rsi14) / 30 * 4           # 8-12, 超卖反弹机会
        else:  # > 80
            rsi_pos = 3 - (rsi14 - 80) / 20 * 3           # 0-3, 极端超买
    else:
        if rsi14 < 30:
            rsi_pos = 5
        elif 30 <= rsi14 <= 50:
            rsi_pos = 3 - (50 - rsi14) / 20 * 3           # 0-3
        elif 50 < rsi14 <= 65:
            rsi_pos = 2
        else:
            rsi_pos = (rsi14 - 65) / 35 * 2               # 0-2

    rsi_pos = max(0, min(15, rsi_pos))

    # ---- RSI趋势方向分 (0-15) ----
    dir5  = (rsi5_now - rsi5_prev) if (rsi5_now is not None and rsi5_prev is not None) else 0
    dir14 = (rsi14_now - rsi14_prev) if (rsi14_now is not None and rsi14_prev is not None) else 0

    if dir5 > 0 and dir14 > 0:
        rsi_dir = 12 + min(abs(dir5) * 50, 3)             # 12-15, 双向上
    elif dir5 > 0 and dir14 <= 0:
        rsi_dir = 7 + min(abs(dir5) * 30, 2)              # 7-9, 短期反弹
    elif dir5 <= 0 and dir14 > 0:
        rsi_dir = 3 + min(abs(dir14) * 20, 1)             # 3-4, 中期滞后
    else:
        rsi_dir = max(0, 2 - abs(dir5) * 30)              # 0-2, 双向下

    rsi_dir = max(0, min(15, rsi_dir))

    return rsi_pos + rsi_dir


# ==================== 强度评分 0-30 ====================

def score_strength(close_prices):
    """
    强度评分 (0-30分)
    5/10/20日涨幅加权归一化 x3
    """
    if len(close_prices) < 21:
        return 0

    ret_5d  = close_prices[-1] / close_prices[-6] - 1
    ret_10d = close_prices[-1] / close_prices[-11] - 1
    ret_20d = close_prices[-1] / close_prices[-21] - 1

    def normalize(ret, max_ret=0.15, min_ret=-0.10):
        if ret >= max_ret:
            return 10.0
        elif ret <= min_ret:
            return 0.0
        return (ret - min_ret) / (max_ret - min_ret) * 10.0

    weighted = normalize(ret_5d) * 0.5 + normalize(ret_10d) * 0.3 + normalize(ret_20d) * 0.2
    return weighted * 3  # 0-30


# ==================== 神奇九转 (TD Sequential) ====================

def calc_magic9(close_prices):
    """
    神奇九转 (基于TD Sequential)
    上涨9转: 连续9日收盘价>前4日 → 上涨耗尽信号(卖)
    下跌9转: 连续9日收盘价<前4日 → 下跌耗尽信号(买)

    返回: (buy_count, sell_count, buy_complete, sell_complete)
      - buy_count: 当前下跌九转计数(0-9), 值越大越接近反转买点
      - sell_count: 当前上涨九转计数(0-9), 值越大越接近回调卖点
      - buy_complete: True 表示刚完成9转(强烈买入信号)
      - sell_complete: True 表示刚完成9转(强烈卖出信号)
    """
    if len(close_prices) < 14:
        return 0, 0, False, False

    buy_count = 0
    sell_count = 0
    buy_complete = False
    sell_complete = False

    # 从最新数据往前遍历, 最多看13根K线
    for i in range(len(close_prices) - 1, 3, -1):
        if close_prices[i] < close_prices[i - 4]:
            buy_count += 1
            sell_count = 0
            if buy_count == 9:
                buy_complete = True
                break
        elif close_prices[i] > close_prices[i - 4]:
            sell_count += 1
            buy_count = 0
            if sell_count == 9:
                sell_complete = True
                break
        else:
            buy_count = 0
            sell_count = 0

    return buy_count, sell_count, buy_complete, sell_complete


# ==================== 综合评分 ====================

def calc_total_score(etf_code, context):
    """
    计算单只ETF综合评分 (0-100)
    返回 dict(含明细) 或 None(被过滤)
    """
    etf_name = get_name(etf_code)
    try:
        # 获取近30日收盘价 (仿五福: skip_paused=False + 手动过滤)
        df = attribute_history(etf_code, 30, '1d', ['close'], skip_paused=False)
        if df is None or len(df) < 25:
            log.debug(f"  ✗ {etf_name}({etf_code}) 数据不足({len(df) if df is not None else 0}条<25)")
            return None

        close_prices = df['close'].values.astype(float)
        current_data = get_current_data()[etf_code]
        current_price = current_data.last_price

        if current_price is None or current_price <= 0:
            log.debug(f"  ✗ {etf_name}({etf_code}) 价格无效({current_price})")
            return None

        # 停牌过滤
        if current_data.paused:
            log.debug(f"  ✗ {etf_name}({etf_code}) 停牌")
            return None

        # 过滤无效价格 (仿五福: closes[closes > 0])
        valid_close = close_prices[np.isfinite(close_prices) & (close_prices > 0)]
        if len(valid_close) < 20:
            log.debug(f"  ✗ {etf_name}({etf_code}) 有效数据({len(valid_close)}条<20)")
            return None

        # 构建价格序列: 有效历史数据 + 当前价 (转list防np类型问题)
        price_list = valid_close.tolist() + [float(current_price)]
        price_series = np.array(price_list)  # numpy版给calc_rsi等用

        # 手动计算MA
        MA5  = float(sum(price_list[-5:]) / 5)
        MA10 = float(sum(price_list[-10:]) / 10)
        MA20 = float(sum(price_list[-20:]) / 20)

        # 近3日单日跌幅>5% 过滤
        if len(price_list) >= 4:
            bad_drop = False
            for i in range(1, 4):
                p_prev = price_list[-(i+1)]
                if p_prev <= 0:
                    continue
                if price_list[-i] / p_prev < 0.95:
                    bad_drop = True
                    break
            if bad_drop:
                log.debug(f"  ✗ {etf_name}({etf_code}) 近3日单日跌幅>5%")
                return None

        # 趋势评分 (直接传MA, 跳过calc_sma)
        trend_result = score_trend_from_ma(MA5, MA10, MA20, current_price)

        # RSI评分
        rsi_score_val = score_rsi(price_series, current_price, MA20)

        # 强度评分
        strength_score_val = score_strength(price_series)

        # 总分
        total = trend_result + rsi_score_val + strength_score_val

        # ---- 调整 ----
        rsi14 = calc_rsi(price_series, g.rsi_period_std) or 50
        adj_notes = []
        if current_price > MA20 and rsi14 > 50:
            total = min(total * 1.1, 100)          # 动量确认奖分
            adj_notes.append("动量奖")
        if MA5 is not None and MA10 is not None and MA5 < MA10 < MA20 and rsi14 < 30:
            total = total * 0.5                    # 弱势减半
            adj_notes.append("弱势减")

        # ---- 神奇九转调整 ----
        m9_buy, m9_sell, m9_buy_done, m9_sell_done = calc_magic9(price_series)
        if m9_buy >= 7:
            bonus = min(m9_buy * 1.5, 10)
            total = min(total + bonus, 100)
            adj_notes.append(f"九转买{m9_buy}+{bonus:.0f}")
        if m9_buy_done:
            total = min(total + 10, 100)
            adj_notes.append("九转买9完成+10")
        if m9_sell >= 7:
            penalty = min(m9_sell * 1.5, 10)
            total = max(total - penalty, 0)
            adj_notes.append(f"九转卖{m9_sell}-{penalty:.0f}")

        # 价格 > MA20 趋势过滤(不通过也返回None, 但记录)
        if not (current_price > MA20):
            log.debug(f"  ✗ {etf_name}({etf_code}) 价格{current_price:.3f}<MA20{MA20:.3f}, 总分{total:.1f}(趋势{trend_result:.0f}+RSI{rsi_score_val:.0f}+强度{strength_score_val:.0f})")
            return None

        # 买入阈值过滤
        if total < g.buy_threshold:
            log.debug(f"  ✗ {etf_name}({etf_code}) 总分{total:.1f}<买入阈值{g.buy_threshold}")
            return None

        adj_str = " | ".join(adj_notes) if adj_notes else "-"
        log.info(f"  ✓ {etf_name}({etf_code}) "
                 f"总分{total:5.1f} = 趋势{trend_result:4.0f}+RSI{rsi_score_val:4.0f}+强度{strength_score_val:4.0f} | "
                 f"MA5:{MA5:.3f} MA10:{MA10:.3f} MA20:{MA20:.3f} | "
                 f"RSI14:{rsi14:.1f} | 九转买{m9_buy}卖{m9_sell} | "
                 f"调整:[{adj_str}]")

        return {
            'etf': etf_code,
            'etf_name': get_name(etf_code),
            'total_score': total,
            'trend_score': trend_result,
            'rsi_score': rsi_score_val,
            'strength_score': strength_score_val,
            'current_price': current_price,
            'MA5': MA5,
            'MA10': MA10,
            'MA20': MA20,
            'rsi_14': rsi14,
            'm9_buy': m9_buy,
            'm9_sell': m9_sell,
            'm9_buy_done': m9_buy_done,
            'adj_notes': adj_notes,
        }

    except Exception as e:
        log.debug(f"评分失败 {etf_code}: {e}")
        return None


# ==================== 评分排序 ====================

def get_ranked_etfs(context):
    """
    计算全池评分 > 买入阈值的结果, 按总分降序排列
    输出详细评分排行日志
    """
    results = []
    detail_lines = []
    for etf in g.etf_pool:
        score_data = calc_total_score(etf, context)
        if score_data and score_data['total_score'] >= g.buy_threshold:
            if score_data['current_price'] > score_data['MA20']:
                # 调整标记
                adj_mark = ""
                rsi14 = score_data.get('rsi_14', 50)
                if score_data['current_price'] > score_data['MA20'] and rsi14 > 50:
                    adj_mark = " ✚动量奖"
                if (score_data.get('MA5') and score_data.get('MA10') and
                    score_data['MA5'] < score_data['MA10'] < score_data['MA20'] and rsi14 < 30):
                    adj_mark = " ✘弱势减"
                results.append(score_data)
                detail_lines.append(
                    f"  {score_data['total_score']:5.1f}分 | "
                    f"{score_data['etf_name']:>8s} | "
                    f"趋势{score_data['trend_score']:4.1f} "
                    f"RSI{score_data['rsi_score']:4.1f} "
                    f"强度{score_data['strength_score']:4.1f} | "
                    f"MA5{score_data['MA5']:7.3f} MA10{score_data['MA10']:7.3f} MA20{score_data['MA20']:7.3f} | "
                    f"RSI14{score_data['rsi_14']:5.1f}{adj_mark}"
                )

    results.sort(key=lambda x: x['total_score'], reverse=True)

    # 输出详细排行
    if results:
        log.info(f"【评分排行】共{len(results)}只ETF通过过滤器:")
        for i, line in enumerate(detail_lines[:10]):
            log.info(f"  #{i+1} {line}")
        if len(detail_lines) > 10:
            log.info(f"  ... 还有{len(detail_lines)-10}只")
    else:
        log.info("【评分排行】无ETF通过过滤器")

    return results


# ==================== 开盘检查 ====================

def check_positions(context):
    """开盘前重置状态"""
    log.info(f"【开盘】{context.current_dt.strftime('%Y-%m-%d')}")
    g.cache_date = None


# ==================== 核心交易(13:00) ====================

def afternoon_routine(context):
    """
    午后交易主流程:
    1. 遍历ETF池计算评分
    2. 排序取第1名
    3. 检查是否需要换仓
    4. 执行买卖
    """
    log.info(f"\n{'='*50}")
    log.info(f"【午后交易】{context.current_dt.strftime('%Y-%m-%d')}")

    # 获取评分排名
    ranked = get_ranked_etfs(context)

    # 当前持仓
    current_holding = None
    for sec in context.portfolio.positions:
        pos = context.portfolio.positions[sec]
        if pos.total_amount > 0:
            current_holding = sec
            break

    # 无合格标的 -> 卖出持仓, 空仓
    if not ranked:
        if current_holding:
            cost_price = context.portfolio.positions[current_holding].avg_cost
            current_price = get_current_data()[current_holding].last_price
            profit_pct = (current_price / cost_price - 1) * 100 if cost_price > 0 else 0
            order_target_value(current_holding, 0)
            log.info(f"【空仓】卖出{get_security_name(current_holding)} 盈亏{profit_pct:+.2f}%, 无合格ETF")
        else:
            log.info("【空仓】无ETF满足买入条件")
        return

    best = ranked[0]
    best_code = best['etf']

    # 无持仓 -> 直接买入最佳ETF
    if current_holding is None:
        available = context.portfolio.total_value
        if available > g.min_trade_amount:
            order_target_value(best_code, available)
            log.info(f"【买入开仓】{get_security_name(best_code)} 全仓{available:.0f}元 | "
                     f"评分{best['total_score']:.1f}(趋势{best['trend_score']:.0f}+RSI{best['rsi_score']:.0f}+强度{best['strength_score']:.0f}) | "
                     f"MA5:{best['MA5']:.3f} MA10:{best['MA10']:.3f} MA20:{best['MA20']:.3f} | "
                     f"RSI14:{best.get('rsi_14',0):.1f} 现价:{best['current_price']:.3f}")
        return

    # 已有持仓 -> 判断是否需要换仓
    current_score = None
    for s in ranked:
        if s['etf'] == current_holding:
            current_score = s
            break

    # 持仓不在排名中(评分跌到买入阈值以下) -> 直接换入第1名
    if current_score is None:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        curr_price = get_current_data()[current_holding].last_price
        profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【降分出局】{get_security_name(current_holding)} 评分<{g.buy_threshold}退出排名 | "
                 f"持有盈亏{profit_pct:+.2f}% | 现价{curr_price:.3f}")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【换入#{1}】{get_security_name(best_code)} 评分{best['total_score']:.1f} "
                 f"(趋势{best['trend_score']:.0f}+RSI{best['rsi_score']:.0f}+强度{best['strength_score']:.0f}) | "
                 f"MA20:{best['MA20']:.3f} 现价:{best['current_price']:.3f}")
        return

    # 持仓仍在排名中
    # 条件1: 持仓评分<卖出阈值
    if current_score['total_score'] < g.sell_threshold:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        curr_price = get_current_data()[current_holding].last_price
        profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【评分卖出】{get_security_name(current_holding)} "
                 f"评分{current_score['total_score']:.1f}<{g.sell_threshold} | "
                 f"持有盈亏{profit_pct:+.2f}% | MA20:{current_score['MA20']:.3f} 现价:{curr_price:.3f}")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【换入#{1}】{get_security_name(best_code)} 评分{best['total_score']:.1f} "
                 f"(趋势{best['trend_score']:.0f}+RSI{best['rsi_score']:.0f}+强度{best['strength_score']:.0f}) | "
                 f"MA20:{best['MA20']:.3f} 现价:{best['current_price']:.3f}")
        return

    # 条件2: 价格跌破MA20*0.95
    force_sell = False
    try:
        current_price = get_current_data()[current_holding].last_price
        if current_price < current_score['MA20'] * 0.95:
            force_sell = True
    except:
        pass
    if force_sell:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        profit_pct = (current_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【破位卖出】{get_security_name(current_holding)} "
                 f"现价{current_price:.3f}<MA20*0.95({current_score['MA20']*0.95:.3f}) | "
                 f"持有盈亏{profit_pct:+.2f}%")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【换入#{1}】{get_security_name(best_code)} 评分{best['total_score']:.1f} "
                 f"(趋势{best['trend_score']:.0f}+RSI{best['rsi_score']:.0f}+强度{best['strength_score']:.0f}) | "
                 f"MA20:{best['MA20']:.3f} 现价:{best['current_price']:.3f}")
        return

    # 条件3: 轮动换仓 (持仓不是第1名, 且第1名评分更高)
    if best_code != current_holding and best['total_score'] > current_score['total_score']:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        curr_price = get_current_data()[current_holding].last_price
        profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【轮动卖出】{get_security_name(current_holding)} "
                 f"评分{current_score['total_score']:.1f} → #{1} {get_security_name(best_code)} "
                 f"评分{best['total_score']:.1f} | 持有盈亏{profit_pct:+.2f}%")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【轮动买入#{1}】{get_security_name(best_code)} 评分{best['total_score']:.1f} "
                 f"(趋势{best['trend_score']:.0f}+RSI{best['rsi_score']:.0f}+强度{best['strength_score']:.0f}) | "
                 f"MA20:{best['MA20']:.3f} 现价:{best['current_price']:.3f}")
        return

    # 持仓就是第1名, 持有不动
    log.info(f"【持有】{get_security_name(current_holding)} 评分 {current_score['total_score']:.1f} "
             f"(趋势{current_score['trend_score']:.0f}+RSI{current_score['rsi_score']:.0f}+强度{current_score['strength_score']:.0f}) | "
             f"MA5:{current_score['MA5']:.3f} MA10:{current_score['MA10']:.3f} MA20:{current_score['MA20']:.3f} | "
             f"RSI14:{current_score.get('rsi_14',0):.1f}")


# ==================== 盘后总结 ====================

def daily_summary(context):
    """盘后总结"""
    total_value = context.portfolio.total_value
    total_returns = (total_value / context.portfolio.starting_cash - 1) * 100
    cash = context.portfolio.available_cash

    log.info(f"\n{'='*60}")
    log.info(f"【盘后总结】{context.current_dt.strftime('%Y-%m-%d')}")
    log.info(f"总资产: {total_value:.2f} | 累计收益: {total_returns:.2f}% | "
             f"现金: {cash:.2f}")

    for sec, pos in context.portfolio.positions.items():
        if pos.total_amount > 0:
            profit = (pos.price / pos.avg_cost - 1) * 100 if pos.avg_cost > 0 else 0
            log.info(f"  持仓: {get_security_name(sec)} | {pos.total_amount}份 | "
                     f"成本{pos.avg_cost:.3f} 现价{pos.price:.3f} | 收益{profit:+.2f}%")

    # 空仓提示
    if not any(pos.total_amount > 0 for sec, pos in context.portfolio.positions.items()):
        log.info("  持仓: 空仓")

    log.info(f"{'='*60}\n")
