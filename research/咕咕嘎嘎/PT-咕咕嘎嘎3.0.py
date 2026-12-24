# ============================================================
# 策略名称：咕咕嘎嘎 ETF 策略 v3.0 — Ptrade版
# 基底：PT-双翼凌霄5.0（适配层 / 4指数判市 / 动态池 原样复用）
# 核心：咕咕嘎嘎3.0（聚宽版）统一买点 × 池子分流 转化
#
# [与双翼的差异] 删：七星 / 分道扬镳 / 拉普拉斯 / 动态动量天花板 /
#   盈利保护 / 溢价率 / 双模式预算。改：6指数三态 → 4指数两态
#   （双翼 check_a_share_weak_period 原样：大盘/小盘/创业板/A500 vs MA10，
#   ≥3低于→走弱期；正常期→A股池，走弱期→海外池）。
#   池子用五福的：正常期=五福中国池 china_etf_pool（港股+指数+行业），
#   走弱期=五福全球池 global_etf_pool（商品+海外）；每日动态池(行业冠军
#   Top300)合并进中国池作为当日扫描池。
#   邮件：咕咕嘎嘎收盘综合 + 监控卖出即时通知（凭据用户配置，双翼同款）。
#
# [咕咕嘎嘎核心]（聚宽→PTrade 转化）
#   统一买入条件（回调企稳型趋势买入）:
#     ① A10 > 0（10日斜率向上）且 A20 在增长（今日 A20 > 昨日 A20）
#     ② 5日趋势向下：近 pullback_lookback 日(今日前) A5 整体净跌（起点>昨日）
#     ③ 5日斜率企稳：今日 A5 > 昨日 A5
#     ④ 收阳线：现价 > 今日开盘
#     ⑤ 动量 + 硬过滤（R²≥g.r2_min）
#   买入=3只等权（每次买入=总资金1/3）；空位买入：满仓不动，有空位从排名补足；
#   卖出=盘中监控（run_interval 60s）：暴涨卖 / A5>45°滞涨卖(仅盈利) /
#     累计止盈30% / 动态ATR+移动止损 / 卖出后立即补位（无合适等13:10）
#   防打脸：当日买入冷却 / 当日卖出禁止买回 / 僵尸仓清除
#   [开关] g.trend_buy_enabled=False 关闭趋势买入（直接买入不择时不挂起）
#
# [持久化]（PTrade官方机制，见 research/reference/PTrade-API摘录.txt「关于持久化」）
#   框架自动持久化 g：before_trading_start/handle_data/after_trading_end
#   事件后自动 pickle 保存；重启后先执行 initialize 再用持久化值覆盖 g
#   同名变量 —— position_monitor / sold_today / market_regime / 归因统计
#   自动恢复，无需手动读写文件。
#   注意：勿用 '__' 开头变量（不保存）、勿放 IO/类实例等不可序列化对象。
#   handle_data 空函数保证盘中交易状态实时落盘（每根bar触发保存）；
#   _rebuild_position_monitor 兜底"有持仓但无档案"（首次部署/持久化丢失）。
#
# [映射] attribute_history→get_history | get_current_data()→get_current_data_ptrade
#   | order_target_value→smart_order_target_value | run_daily(无every_bar)→run_interval
#   | XSHG/XSHE→SS/SZ | 停牌→get_stock_status(code,'HALT')
# ============================================================

import numpy as np
import math
from datetime import datetime

# ============================================================
# 一、Ptrade 适配层（双翼5.0原样复用）
# ============================================================

def get_switch_code(code):
    if "XSHG" in code:
        return code.replace("XSHG", "SS")
    elif "XSHE" in code:
        return code.replace("XSHE", "SZ")
    elif "SS" in code or "SZ" in code:
        return code
    else:
        return code


def get_security_name(security):
    try:
        name = get_stock_name(security)
        return name[security]
    except:
        return "未知"


def get_current_data_ptrade(stock):
    """行情快照：实盘 get_snapshot / 回测 get_history。返回 None=无数据。"""
    current_data = {}
    if is_trade():
        ret = get_snapshot(stock)
        current_data['high_limit'] = ret[stock]['up_px']
        current_data['low_limit'] = ret[stock]['down_px']
        current_data['day_open'] = ret[stock]['open_px']
        current_data['last_price'] = ret[stock]['last_px']
        current_data['pre_close'] = ret[stock]['preclose_px']
    else:
        his = get_history(1, frequency='1d', field=['high_limit', 'low_limit', 'open', 'preclose'], security_list=stock, fq='pre', include=True)
        his2 = get_history(1, frequency='1m', field=['price'], security_list=stock, fq='pre', include=True)
        if his.empty:
            return None
        current_data['high_limit'] = his['high_limit'][-1]
        current_data['low_limit'] = his['low_limit'][-1]
        current_data['day_open'] = his['open'][-1]
        current_data['last_price'] = his2['price'][-1]
        current_data['pre_close'] = his['preclose'][-1]
    return current_data


def get_current_data_ptrade_batch(stock_list):
    """批量行情快照（替代循环内逐只调 get_current_data_ptrade）"""
    result = {}
    if not stock_list:
        return result
    if is_trade():
        ret = get_snapshot(stock_list)
        for stock in stock_list:
            if stock in ret:
                result[stock] = {
                    'high_limit': ret[stock]['up_px'],
                    'low_limit': ret[stock]['down_px'],
                    'day_open': ret[stock]['open_px'],
                    'last_price': ret[stock]['last_px'],
                    'pre_close': ret[stock]['preclose_px'],
                }
    else:
        his = get_history(1, frequency='1d', field=['high_limit', 'low_limit', 'open', 'preclose'], security_list=stock_list, fq='pre', include=True)
        his2 = get_history(1, frequency='1m', field=['price'], security_list=stock_list, fq='pre', include=True)
        if his.empty:
            return result
        his = his.reset_index()
        his2 = his2.reset_index() if not his2.empty else None
        for stock in stock_list:
            try:
                row = his[his['code'] == stock].iloc[-1]
                last_px = row['open']
                if his2 is not None:
                    row2 = his2[his2['code'] == stock]
                    if not row2.empty:
                        last_px = row2['price'].iloc[-1]
                result[stock] = {
                    'high_limit': row['high_limit'],
                    'low_limit': row['low_limit'],
                    'day_open': row['open'],
                    'last_price': last_px,
                    'pre_close': row['preclose'],
                }
            except:
                pass
    return result


def get_all_securities_ptrade():
    """全市场ETF列表：实盘 get_etf_list / 回测 get_trend_data 过滤。"""
    etf_list = []
    if is_trade():
        etf_list = get_etf_list()
    else:
        code_list = get_trend_data().keys()
        for code in code_list:
            clean = get_switch_code(code)
            if clean.endswith('.SZ') and clean[:3] == '159':
                etf_list.append(clean)
            elif clean.endswith('.SS') and clean[:2] in ('51', '56', '58'):
                etf_list.append(clean)
    return etf_list


def filter_TSTT_stock(context, stock_list):
    """过滤停牌/ST/退市标的（批量 get_stock_status）。"""
    result_halt = get_stock_status(stock_list, query_type='HALT')
    stock_list = [stock for stock in stock_list if not result_halt.get(get_switch_code(stock), False)]
    result_st = get_stock_status(stock_list, query_type='ST')
    stock_list = [stock for stock in stock_list if not result_st.get(get_switch_code(stock), False)]
    result_delisting = get_stock_status(stock_list, query_type='DELISTING')
    stock_list = [stock for stock in stock_list if not result_delisting.get(get_switch_code(stock), False)]
    return stock_list


def smart_order_target_value(security, target_value, context):
    """智能下单：目标金额 → 股数（取整100股）。加价买入/减价卖出、
    涨停跳过买入/跌停跳过卖出、T+1 可卖数量限制、现金不足降仓适配。
    返回 True=委托成功。"""
    current_data = get_current_data_ptrade(security)
    if current_data is None:
        return False
    security_name = get_security_name(security)

    halt_status = get_stock_status(security, 'HALT')
    if halt_status.get(get_switch_code(security), False):
        log.info(f"{security} {security_name}: 今日停牌，跳过交易")
        return False
    # 盘中临时停牌检测：最近4分钟成交量全为0 → 视为盘中停牌
    try:
        min_data = get_history(4, '1m', ['volume'], security, fq='pre', include=True)
        if min_data is not None and not min_data.empty and (min_data['volume'] == 0).all():
            log.info(f"{security} {security_name}: 盘中临时停牌（近4分钟无成交），跳过交易")
            return False
    except:
        pass
    if current_data['last_price'] >= current_data['high_limit']:
        log.info(f"{security} {security_name}: 当前涨停，跳过买入")
        return False
    if current_data['last_price'] <= current_data['low_limit']:
        log.info(f"{security} {security_name}: 当前跌停，跳过卖出")
        return False

    current_price = current_data['last_price']
    if current_price == 0:
        return False

    own_code = get_switch_code(security)
    current_position = context.portfolio.positions.get(own_code)
    current_amount = current_position.amount if current_position else 0

    is_buy = target_value > current_amount * current_price

    if is_buy:
        order_price = current_price + 0.001
        if order_price > current_data['high_limit']:
            order_price = current_data['high_limit']
    else:
        order_price = current_price - 0.001
        if order_price < current_data['low_limit']:
            order_price = current_data['low_limit']

    target_amount = int(target_value / current_price)
    target_amount = (target_amount // 100) * 100
    if target_amount <= 0 and target_value > 0:
        target_amount = 100

    amount_diff = target_amount - current_amount
    trade_value = abs(amount_diff) * current_price

    min_money = getattr(g, 'min_money', 10)
    if 0 < trade_value < min_money:
        log.info(f"{security} {security_name}: 交易金额{trade_value:.2f}小于最小交易额{min_money}，跳过")
        return False

    if amount_diff < 0:
        enable_amount = current_position.enable_amount if current_position else 0
        if enable_amount == 0:
            log.info(f"{security} {security_name}: 当天买入不可卖出(T+1)")
            return False
        amount_diff = -min(abs(amount_diff), enable_amount)

    if amount_diff != 0:
        if amount_diff > 0:
            estimated_cost = amount_diff * order_price
            if context.portfolio.cash < estimated_cost:
                log.info(f"{security} {security_name}: 可用现金{context.portfolio.cash:.2f}不足，需{estimated_cost:.2f}，降仓适配")
                max_shares = int(context.portfolio.cash * 0.999 / order_price / 100) * 100
                if max_shares <= current_amount:
                    return False
                target_amount = max_shares
                amount_diff = target_amount - current_amount

        order_result = order(security, amount_diff, limit_price=order_price)
        if order_result:
            if amount_diff > 0:
                log.info(f"📥 委托买入 {security} {security_name}，数量: {amount_diff}，限价: {order_price:.3f}")
            else:
                log.info(f"📤 委托卖出 {security} {security_name}，数量: {abs(amount_diff)}，限价: {order_price:.3f}")
            return True
        else:
            log.warning(f"下单失败: {security} {security_name}，数量: {amount_diff}")
            return False
    return False


def send_trade_email(subject, content):
    """发送邮件通知（凭据用户配置，双翼同款）。回测环境不触发。"""
    try:
        if is_trade():
            import time as time_mod
            if not hasattr(g, 'last_email_minute'):
                g.last_email_minute = None
            current_minute = datetime.now().minute
            if g.last_email_minute == current_minute:
                log.warning("检测到同一分钟内重复发送邮件，等待60秒...")
                time_mod.sleep(60)
            send_email(
                send_email_info='your_email@example.com',
                get_email_info=['your_email@example.com'],
                smtp_code='YOUR_EMAIL_AUTH_CODE',
                info=content,
                subject=subject
            )
            log.info(f"已触发实盘邮件发送: {subject}")
            g.last_email_minute = datetime.now().minute
    except NameError:
        pass
    except Exception as e:
        log.error(f"发送邮件出现异常: {e}")


# ============================================================
# 二、4指数判市（双翼5.0 原样：大盘/小盘/创业板/A500 vs MA10，≥3低于→走弱）
# ============================================================

WEAK_INDEXES = {
    '大盘': '510300.SS',
    '小盘': '512100.SS',
    '创业板': '159915.SZ',
    '中证A500': '563360.SS'
}


def check_a_share_weak_period(context):
    """走弱期判断：4指数 vs MA10，≥3低于MA10 → 走弱期（标准模式，无冷却无打断）。
    盘前(before_trading_start)执行，全日有效（取昨日收盘判市）。"""
    above_count = 0
    below_count = 0
    for name, code in WEAK_INDEXES.items():
        df = get_history(g.weak_period_ma_lookback + 1, '1d', ['close'], code, fq='pre')
        if df is None or df.empty or len(df) < g.weak_period_ma_lookback:
            log.warning(f"【走弱期判断】{name}({code})数据不足，跳过该指数")
            continue
        current_price = df['close'].iloc[-1]
        ma_val = df['close'].iloc[-g.weak_period_ma_lookback:].mean()
        is_above = current_price > ma_val
        is_below = current_price < ma_val
        if is_above:
            above_count += 1
        if is_below:
            below_count += 1
        status_emoji = "站上" if is_above else ("低于" if is_below else "持平")
        log.info(f"【走弱期判断】{name}({code}): 收盘{current_price:.2f} / MA{g.weak_period_ma_lookback} {ma_val:.2f} → {status_emoji}")

    weak_condition_met = (below_count >= 3)
    exit_condition_met = (above_count >= 3)
    log.info(f"【走弱期判断】低于MA{g.weak_period_ma_lookback}: {below_count}/4, 站上MA{g.weak_period_ma_lookback}: {above_count}/4")

    # 计算持续天数
    today = context.blotter.current_dt.date()
    if g.is_a_share_weak and g.weak_start_date is not None:
        trade_days = get_trade_days(start_date=g.weak_start_date, end_date=today)
        g.weak_days_count = len(trade_days) - 1 if (trade_days is not None and len(trade_days) > 0) else 0
    else:
        g.weak_days_count = 0
    max_days_exceeded = (g.weak_days_count >= g.max_weak_days)

    if g.is_a_share_weak:
        if max_days_exceeded:
            log.info(f"【走弱期退出】已达最大{g.max_weak_days}天，强制退出")
            g.is_a_share_weak = False; g.weak_start_date = None; g.weak_days_count = 0
        elif exit_condition_met:
            log.info(f"【走弱期退出】满足退出条件（≥3/4站上MA{g.weak_period_ma_lookback}）")
            g.is_a_share_weak = False; g.weak_start_date = None; g.weak_days_count = 0
        elif weak_condition_met:
            g.weak_start_date = today; g.weak_days_count = 0
            log.info(f"【走弱期延续】再次触发，重置计数器")
        else:
            log.info(f"【走弱期中】已持续{g.weak_days_count}/{g.max_weak_days}天")
    else:
        if weak_condition_met:
            log.info(f"【走弱期进入】触发条件（≥3/4低于MA{g.weak_period_ma_lookback}），进入大A走弱期")
            g.is_a_share_weak = True; g.weak_start_date = today; g.weak_days_count = 0
        else:
            log.info(f"【正常期中】未满足进入条件")

    status_emoji = "🔴" if g.is_a_share_weak else "🟢"
    status_str = f"{status_emoji} 最终状态: 走弱期={g.is_a_share_weak}"
    if g.is_a_share_weak:
        status_str += f" (已持续{g.weak_days_count}/{g.max_weak_days}个交易日)"
    log.info(f"【走弱期判断】{status_str}")
    g.market_regime = '走弱期' if g.is_a_share_weak else '正常期'
    return g.is_a_share_weak


# ============================================================
# 三、咕咕嘎嘎核心 — 均线角度斜率（TDX移植）
#   MA5..MA30 → K=LN(MA/REF(MA,1)) → ANG=ATAN(K×100)×57.2958 → A=MA(ANG,2)
# ============================================================

RAD = 57.2958


def calc_ma_angles(close_list):
    """输入含今日价格的收盘列表（len>=32），返回各均线、角度与日斜率。"""
    out = {}
    for n in (5, 10, 20, 30):
        if len(close_list) < n + 2:
            return None
        ma_vals = np.convolve(close_list, np.ones(n) / n, mode='valid')  # 末尾=当日MA
        ma_now = float(ma_vals[-1])
        ma_prev = float(ma_vals[-2])
        k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        ang = math.atan(k * 100) * RAD
        out[f'ma{n}'] = ma_now
        out[f'k{n}'] = k
        out[f'ang{n}'] = ang
    return out


def angle_smooth2(close_list, n):
    """TDX A_n := MA(ANG_n,2)：用当日与昨日的 ANG 均值。返回 (A_now, ANG_today)。"""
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


def _fetch_slope(data):
    """均线角度斜率：返回 (angles_dict, mas_dict) 或 None。"""
    close_list = data['close_list']
    angles = {}
    mas = {}
    for n in (5, 10, 20, 30):
        r = angle_smooth2(close_list, n)
        if r[0] is None:
            return None
        angles[f'a{n}'] = r[0]
        mas[f'ma{n}'] = float(np.mean(close_list[-n:]))
    return angles, mas


# ============================================================
# 四、咕咕嘎嘎核心 — 动量评分（五福式对数指数加权回归）
# ============================================================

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


# ============================================================
# 五、咕咕嘎嘎核心 — 候选评定（统一买入条件）
# ============================================================

def _fetch_bars(context, code):
    """取 80 根日线（不含今日）+ 今日最新价，返回数据或 None。
    Ptrade 版：get_history 默认不含今日 bar，直接拼 last_price；
    停牌保护 = get_stock_status HALT。"""
    try:
        df = get_history(80, '1d', ['close', 'high', 'low', 'volume'], code, fq='pre')
        if df is None or df.empty or len(df) < 35:
            return None
        cur = get_current_data_ptrade(code)
        if cur is None:
            return None
        price = float(cur['last_price'])
        if price is None or price <= 0:
            return None
        halt = get_stock_status([code], 'HALT')
        if halt.get(get_switch_code(code), False):
            return None
        closes = df['close'].values.astype(float)
        highs = df['high'].values.astype(float)
        lows = df['low'].values.astype(float)
        vols = df['volume'].values.astype(float)
        close_list = closes.tolist() + [price]
        return {
            'price': price, 'closes': closes, 'highs': highs, 'lows': lows,
            'vols': vols, 'close_list': close_list,
            'code': code, 'name': get_security_name(code),
        }
    except Exception as e:
        log.debug(f"取数失败 {code}: {e}")
        return None


def _hard_filters(context, data, mom, annualized, r2):
    """
    共用硬过滤（前4条可用 g.filter_xxx_enabled 开关，默认关闭）：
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


def evaluate_buy(context, code):
    """
    统一买入条件（不管啥状态，池子分流照旧）：
      ① A10 > 0（10日斜率向上）且 A20 在增长（20日斜率值在变大）
      ② 5日趋势向下：近 pullback_lookback 日(今日前) A5 整体净跌（起点>昨日）
      ③ 5日斜率企稳：今日 A5 > 昨日 A5（回调结束、斜率回升）
      ④ 收阳线：现价 > 今日开盘价
      ⑤ 动量 + 硬过滤（R²≥g.r2_min）

    日志：通过标的逐条打印各条件数值 + 近5日 A5 序列（递减处 ▼ 标注）；
    被淘汰标的打 debug 级原因（开启 debug 可看到全池淘汰原因）。
    """
    data = _fetch_bars(context, code)
    if data is None:
        return None
    sr = _fetch_slope(data)
    if sr is None:
        return None
    angles, mas = sr
    name = data['name']

    # ---- ① A10 > 0（短期趋势向上）+ A20 在增长（慢慢增长）----
    if not angles['a10'] > 0:
        log.debug(f"  ✗ {name} ①A10={angles['a10']:+.1f}° 未>0")
        return None
    a20_series = _angle_series(data['close_list'], 20, 2)  # [昨日A20, 今日A20]
    if a20_series[0] is None or a20_series[1] is None:
        return None  # 数据不足
    if not a20_series[1] > a20_series[0]:
        log.debug(f"  ✗ {name} ①A20未增长 昨{a20_series[0]:+.1f}°→今{a20_series[1]:+.1f}°")
        return None  # A20 未在增长

    # ---- ②③ 5日斜率下跌后企稳 ----
    # ② 趋势向下 = 近 pullback_lookback 日内 A5 整体净跌（起点 > 昨日），
    #    不是"出现过一次递减"——避免 5 天只回调 1 天、其余 4 天上涨也冒充回调
    a5_series = _angle_series(data['close_list'], 5, g.pullback_lookback)
    hist = [x for x in a5_series[:-1] if x is not None]
    if len(hist) < 2 or hist[0] <= hist[-1]:
        log.debug(f"  ✗ {name} ②近{g.pullback_lookback}日A5趋势未向下: {_fmt_angle_series(a5_series)}")
        return None  # 5日整体没跌 = 没有回调（单日回撤不算），不追高
    prev5, now5 = a5_series[-2], a5_series[-1]
    if prev5 is None or now5 is None:
        return None
    if now5 <= prev5:
        log.debug(f"  ✗ {name} ③未企稳 昨{prev5:+.1f}°→今{now5:+.1f}°")
        return None  # 斜率未回升，还没企稳
    if g.pullback_turn_positive and now5 < 0:
        return None  # 要求已转正

    # ---- ④ 收阳线（用盘中现价 vs 今日开盘）----
    day_open = 0.0
    if g.require_yang_line:
        cur = get_current_data_ptrade(code)
        if cur is not None:
            day_open = float(cur['day_open'])
        if day_open <= 0 or data['price'] <= day_open:
            log.debug(f"  ✗ {name} ④非阳线 {data['price']:.3f}≤开{day_open:.3f}")
            return None

    # ---- ⑤ 动量（含硬过滤，统一 R²）----
    price_series = np.array(data['close_list'])
    momentum, annualized, r2 = calculate_momentum_score(price_series, g.momentum_lookback)
    if momentum is None:
        return None
    ok, reason = _hard_filters(context, data, momentum, annualized, r2)
    if not ok:
        log.debug(f"  ✗ {name} ⑤硬过滤: {reason}")
        return None

    score = momentum

    # ---- 通过：逐条件打印（近5日A5序列 ▼=递减处，一眼看清回调段）----
    yang = f"{data['price']:.3f}>{day_open:.3f}" if g.require_yang_line else "未要求"
    log.info(f"  📥 {name} 动量{score:7.1f} | 年化{annualized*100:+.0f}% R²={r2:.3f} "
             f"A20={angles['a20']:+.1f}° A30={angles['a30']:+.1f}°")
    log.info(f"     ① A10={angles['a10']:+.1f}°>0 ✓ | A20增长 {a20_series[0]:+.1f}°→{a20_series[1]:+.1f}° ✓")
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
        h = get_history(3, '1d', ['money'], codes, fq='pre')
        if h is None or h.empty:
            return codes
        h_reset = h.reset_index()
        total_money = h_reset.groupby('code')['money'].sum()
        avg = total_money / 3.0
        keep = [c for c in codes if c in avg.index and avg[c] > g.min_avg_money]
        return keep if keep else codes  # 全被过滤时退回原池（保底）
    except Exception as e:
        log.debug(f"流动性过滤异常: {e}")
        return codes


# ============================================================
# 六、动态池（双翼5.0 原样：全市场ETF → 行业冠军 → Top g.dynamic_pool_size）
#   每日正常期更新一次，与静态基准池合并成当日扫描池；走弱期不更新（走海外池）。
# ============================================================

def update_sector_pool(context):
    """每日更新动态池（正常期）：行业冠军 Top300，与静态池合并。
    抄自双翼5.0（五福7.0 聚宽版 update_sector_pool 的 Ptrade 适配），
    改动：Top100 → g.dynamic_pool_size（默认300）、流动性门槛用 g.min_avg_money。
    更新失败时保持现有池不变（回退静态池），不影响交易。"""
    # ---------- 名称清洗常量（双翼原样） ----------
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

    exclude_keywords = sorted(list(set([
        '300', '500', '1000', '2000', '800', '30', '50', '100', '180', '200',
        '沪深', '中证', '上证', '深证', '深成', 'A50', 'A100', 'A500', '深100',
        '短融', '可转债', '转债', '双债', '利率债', '国债', '地债', '政金债', '国开债', '基准国债', '新综债',
        '信用债', '企业债', '公司债', '城投债', '城投', '美元债', '沪公司债', '科创债', '科债', '科创AAA',
        '自由现金流', '现金流', '现金流E', '现金流基', '现金流TF', '现金流全', '300现金流', '800现金流',
        '货币', '现金', '快线', '快钱', '中银现金', '500现金', '800现金', '现金800', '现金自由', '现金指数',
        '全指现金', '现金全指', 'ESG', 'MSCI', 'MS', '国开', '信用', '银华日利', '债'
    ])), key=len, reverse=True)

    # ---------- 第一步：获取所有ETF ----------
    try:
        all_funds = get_all_securities_ptrade()
    except Exception as e:
        log.warning(f"获取全市场基金列表失败: {e}")
        return
    etf_list = all_funds
    log.info(f"【动态池更新】全市场ETF总数: {len(etf_list)} 只")

    # ---------- 第二步：分类筛选 ----------
    normal_etfs = []
    special_etfs = []
    special_group_map = {}
    excluded_count = 0

    for code in etf_list:
        try:
            name = get_security_name(code)
            if not name:
                continue

            is_special = False
            matched_group = None
            for group in SPECIAL_GROUPS:
                for kw in group['keywords']:
                    if kw in name:
                        is_special = True
                        matched_group = group['name']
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
            else:
                if is_special:
                    special_etfs.append(code)
                    special_group_map[code] = matched_group
                else:
                    normal_etfs.append(code)
        except Exception:
            continue

    group_counts = {}
    for code in special_etfs:
        group_name = special_group_map.get(code, '未知')
        group_counts[group_name] = group_counts.get(group_name, 0) + 1

    log.info(f"【动态池更新】特别组分布: {group_counts} | 特别组{len(special_etfs)}只 + "
             f"普通组{len(normal_etfs)}只 | 排除(宽基/债券/货币) {excluded_count}只")

    # 诊断：排除比例异常（>50%）时打印命中样本
    if etf_list and excluded_count > len(etf_list) * 0.5:
        samples = []
        for code in etf_list:
            if len(samples) >= 10:
                break
            name = get_security_name(code)
            hit = next((k for k in exclude_keywords if k in name), None)
            if hit:
                samples.append(f"{name}←'{hit}'")
        log.warning(f"【动态池】排除比例异常 {excluded_count}/{len(etf_list)}，命中样本: "
                    f"{' | '.join(samples)}")

    # ---------- 第三步：流动性筛选（近3日日均成交额 > g.min_avg_money）----------
    TRADE_DAYS_COUNT = 3
    dynamic_threshold = g.min_avg_money

    def filter_by_liquidity(etf_codes, group_name):
        if not etf_codes:
            return [], 0, {}
        try:
            price_data = get_history(TRADE_DAYS_COUNT, '1d', ['money'], etf_codes, fq='pre')
            if price_data is None or price_data.empty:
                log.warning(f"【{group_name}】无法获取成交额数据")
                return [], len(etf_codes), {}
            price_data_reset = price_data.reset_index()
            total_money = price_data_reset.groupby('code')['money'].sum()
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
             f"普通组过{len(normal_sorted)}只(滤{normal_filtered_out}) | "
             f"特别组过{len(special_sorted)}只(滤{special_filtered_out})")

    if not normal_sorted and not special_sorted:
        log.warning("【动态池】没有ETF满足流动性条件，保持现有池")
        return

    # ---------- 第四步：名称清理 + 行业分组 ----------
    def get_remove_words_for_etf(_, is_special, matched_group_name):
        if not is_special:
            return []
        for group in SPECIAL_GROUPS:
            if group['name'] == matched_group_name:
                return group['remove_words']
        return []

    def clean_name(original_name, is_special=False, matched_group_name=None):
        cleaned = original_name
        for company in FUND_COMPANIES:
            cleaned = cleaned.replace(company, '')
        if is_special and matched_group_name:
            for word in get_remove_words_for_etf(original_name, is_special, matched_group_name):
                cleaned = cleaned.replace(word, '')
        for noise in NOISE_WORDS:
            cleaned = cleaned.replace(noise, '')
        return cleaned.strip()

    normal_industry_groups = {}
    normal_cleaned_empty_count = 0
    for code in normal_sorted:
        try:
            original_name = get_security_name(code)
            money = normal_avg_money.get(code, 0)
            cleaned = clean_name(original_name, is_special=False)
            if cleaned == '':
                normal_cleaned_empty_count += 1
                continue
            industry_key = cleaned[:2] if len(cleaned) >= 2 else cleaned
            if industry_key not in normal_industry_groups:
                normal_industry_groups[industry_key] = []
            normal_industry_groups[industry_key].append({
                'code': code, 'original_name': original_name, 'cleaned_name': cleaned,
                'money': money, 'group_type': '普通'
            })
        except Exception:
            continue

    special_industry_groups = {}
    special_cleaned_empty_count = 0
    for code in special_sorted:
        try:
            original_name = get_security_name(code)
            matched_group = special_group_map.get(code, '未知')
            money = special_avg_money.get(code, 0)
            cleaned = clean_name(original_name, is_special=True, matched_group_name=matched_group)
            if cleaned == '':
                special_cleaned_empty_count += 1
                continue
            industry_key = cleaned[:2] if len(cleaned) >= 2 else cleaned
            group_key = f"{matched_group}_{industry_key}"
            if group_key not in special_industry_groups:
                special_industry_groups[group_key] = []
            special_industry_groups[group_key].append({
                'code': code, 'original_name': original_name, 'cleaned_name': cleaned,
                'money': money, 'group_type': matched_group, 'display_group': matched_group
            })
        except Exception:
            continue

    if normal_cleaned_empty_count > 0 or special_cleaned_empty_count > 0:
        log.info(f"【动态池】清洗后为空剔除: 普通{normal_cleaned_empty_count}只, 特别{special_cleaned_empty_count}只")
    log.info(f"【动态池】行业类别: 普通{len(normal_industry_groups)} + 特别{len(special_industry_groups)}")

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

    etf_display_list = []
    for item in top_n:
        group_flag = f"【{item.get('display_group', '普通')}】" if item.get('group_type') != '普通' else ""
        etf_display_list.append(f"{group_flag}{item['original_name']}({item['code']})日均{item['money']/1e8:.2f}亿")
    shown = etf_display_list[:30]
    suffix = f" ... 等{len(etf_display_list) - 30}只" if len(etf_display_list) > 30 else ""
    log.info(f"【动态池更新完成】行业冠军{len(g.dynamic_etf_pool)}只(容量{g.dynamic_pool_size}): "
             f"{' '.join(shown)}{suffix}")


def update_daily_pool(context):
    """每日池更新（盘前before_trading_start）：走弱期不更新（走海外池）；正常期更新动态池并与静态池合并。"""
    if g.is_a_share_weak:
        log.info("🔴 【走弱期】不更新动态池，交易池=海外池")
        return
    if getattr(g, 'dynamic_pool_updated', None) == context.blotter.current_dt.date():
        return
    update_sector_pool(context)
    merged = list(dict.fromkeys(g.base_etf_pool + g.dynamic_etf_pool))
    g.etf_pool = merged
    g.dynamic_pool_updated = context.blotter.current_dt.date()
    log.info(f"【合并池】静态{len(g.base_etf_pool)} + 动态{len(g.dynamic_etf_pool)} = {len(merged)}只"
             f"（正常期扫描池，{g.dynamic_pool_updated}更新）")


def get_ranked_etfs(context, regime):
    """按状态分流：走弱→海外池；正常→当日扫描池（静态87 + 动态Top300合并）。返回 (ranked, pool_size)。"""
    if regime == '走弱期':
        pool = list(g.overseas_etf_pool)
    else:
        pool = list(g.etf_pool)

    pool = _liquidity_filter(context, pool)

    # 选股条件两态统一：A10>0 + A20增长 + 5日A5下跌后企稳收阳 + 动量
    results = []
    for code in pool:
        r = evaluate_buy(context, code)
        if r:
            results.append(r)
    results.sort(key=lambda x: x['total_score'], reverse=True)
    log.info(f"【{regime}排名】池{len(pool)}只 → 通过{len(results)}只" +
             (f"，前{min(5, len(results))}只: " +
              " ".join(f"#{i+1}{r['etf_name']}({r['total_score']:.0f})"
                       for i, r in enumerate(results[:5])) if results else ""))
    return results, len(pool)


# ============================================================
# 七、交易（13:10 空位买入 + 趋势买入开关）
# ============================================================

def _holdings_target():
    """目标持仓数：两态统一 g.holdings_num。"""
    return int(getattr(g, 'holdings_num', 3))


def _intraday_trend_ok(context, code):
    """五福式日内趋势确认：最近 trend_lookback_minutes 根1分钟线加权回归，
    斜率%/min > g.trend_slope_threshold 且 R² > g.trend_r2_threshold → 上涨确认。
    无分钟数据默认 True（五福口径：宁可错买不空仓，14:55强买兜底）。
    总开关 g.trend_buy_enabled=False 时恒返回 True（不择时直接买入）。"""
    if not getattr(g, 'trend_buy_enabled', True):
        return True
    try:
        md = get_history(g.trend_lookback_minutes, '1m', ['close'], code, fq='pre')
        if md is None or md.empty:
            return True
        closes = md['close'].values
        closes = closes[closes > 0]
        if len(closes) < 5:
            return False
        n = len(closes)
        x = np.arange(n)
        weights = np.linspace(0.5, 2.0, n)  # 越近权重越大（五福原样）
        w = weights / weights.sum()
        x_bar = np.sum(w * x)
        y_bar = np.sum(w * closes)
        dx = x - x_bar
        dy = closes - y_bar
        variance_x = np.sum(w * dx ** 2)
        slope = np.sum(w * dx * dy) / variance_x if variance_x != 0 else 0.0
        mean_price = y_bar if y_bar > 0 else float(closes.mean())
        slope_pct = slope / mean_price * 100 if mean_price > 0 else 0.0
        y_pred = slope * x + (y_bar - slope * x_bar)
        ss_res = np.sum(w * (closes - y_pred) ** 2)
        ss_tot = np.sum(w * (closes - y_bar) ** 2)
        r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
        ok = slope_pct > g.trend_slope_threshold and r2 > g.trend_r2_threshold
        log.info(f"📈 【日内趋势】{get_security_name(code)} 最近{n}分钟 "
                 f"斜率{slope_pct:.6f}%/min(阈{g.trend_slope_threshold})"
                 f"{'✓' if slope_pct > g.trend_slope_threshold else '✗'} "
                 f"R²={r2:.3f}(阈{g.trend_r2_threshold})"
                 f"{'✓' if r2 > g.trend_r2_threshold else '✗'} "
                 f"→ {'上涨确认' if ok else '未确认'}")
        return ok
    except Exception as e:
        log.debug(f"日内趋势异常 {code}: {e}")
        return True


def _do_buy(context, entry, price=None):
    """买入建档（13:10 / 复检 / 强买 / 补位共用）。entry = {etf, pattern, regime}。
    停牌/无价不建档返回 False；建档后 buy_date=今日 → 当日买入冷却自动生效。"""
    code = entry['etf']
    if g.position_monitor.get(code, {}).get('pending_exit'):
        return False
    cur = get_current_data_ptrade(code)
    if cur is None:
        return False
    if cur['last_price'] is None or float(cur['last_price']) <= 0:
        log.info(f"⏸ 【买入跳过】{get_security_name(code)} 无价")
        return False
    halt = get_stock_status([code], 'HALT')
    if halt.get(get_switch_code(code), False):
        log.info(f"⏸ 【买入跳过】{get_security_name(code)} 停牌")
        return False
    price = price if price and price > 0 else float(cur['last_price'])
    regime = entry.get('regime') or getattr(g, 'market_regime', '正常期')
    info = {
        'buy_date': context.blotter.current_dt.date(),
        'buy_price': price,
        'regime_at_buy': regime,
        'highest': price,
        'pattern': entry.get('pattern', '统一条件·斜率企稳收阳'),
        'hold_days': 0,               # 持有交易日计数（时间止损用，买入次日起每交易日+1）
        'hold_day_date': context.blotter.current_dt.date(),  # 最近一次计数日期
    }
    g.position_monitor[code] = info
    log.info(f"📋 【建档】{get_security_name(code)} 买入状态【{regime}】 "
             f"成本≈{price:.3f} 止损k="
             f"{g.atr_stop_k_normal if regime=='正常期' else g.atr_stop_k_weak}")
    return True


def _pending_buy(context, entry):
    """进待买列表（去重）：趋势未确认的候选等复检。"""
    if any(p['etf'] == entry['etf'] for p in g.pending_buy_etfs):
        return
    g.pending_buy_etfs.append(entry)
    log.info(f"⏳ 【趋势未确认·挂起】{get_security_name(entry['etf'])} 进待买列表"
             f"（13:40/14:10/14:40复检，14:55强制买入）")


def _recheck_pending_buys(context, force=False):
    """待买列表复检：趋势确认的买入；force=True（14:55）无条件买入全部。"""
    if not g.pending_buy_etfs:
        return
    today = context.blotter.current_dt.date()
    blocked = g.sold_today.get(today, set())
    holdings = set(context.portfolio.positions.keys())
    n_hold = _holdings_target()
    mode = "强制买入" if force else "趋势复检"
    log.info(f"★ 【{mode}】待买{len(g.pending_buy_etfs)}只")
    remaining = []
    for entry in g.pending_buy_etfs:
        code = entry['etf']
        if code in holdings:
            continue  # 已被买入
        if code in blocked:
            log.info(f"【{mode}】{get_security_name(code)} 今日已卖出，不买回")
            continue
        if g.position_monitor.get(code, {}).get('pending_exit'):
            continue
        if not force and not _intraday_trend_ok(context, code):
            remaining.append(entry)
            continue
        per = context.portfolio.total_value / n_hold
        if _do_buy(context, entry):
            smart_order_target_value(code, per, context)
            log.info(f"✅ 【{mode}买入】{get_security_name(code)} 目标{per:.0f}元 "
                     f"| {entry['pattern']}")
        else:
            remaining.append(entry)
    g.pending_buy_etfs = remaining
    if remaining:
        log.info(f"⏳ 【{mode}】仍未确认: {len(remaining)}只")


def _force_buy_pending(context):
    """14:55 尾盘强制买入兜底（防择时过严整日空仓）。run_daily 不接受 partial，
    用无参包装函数。"""
    _recheck_pending_buys(context, force=True)


def afternoon_routine(context):
    """13:10 主流程：判市(盘前已判) → 状态分流选股 → 空位买入。

    买入纪律：
      - 持仓已满 g.holdings_num 只 → 不买不卖（不轮动换仓），卖出全交给盘中监控
      - 有空位 → 从排名取未持仓的补足（最多 g.holdings_num 只），每只 = 总资金 1/holdings_num
      - 买入前做五福式日内趋势确认（开关 g.trend_buy_enabled，默认关=直接买入）
      - 当日已卖出（监控卖出）的标的不再买回，防"卖了又买"打脸循环
    """
    regime = '走弱期' if g.is_a_share_weak else '正常期'
    g.market_regime = regime
    log.info(f"\n{'='*60}")
    log.info(f"【13:10 交易】{context.blotter.current_dt.strftime('%Y-%m-%d')} 市场状态【{regime}】")

    # 当日待买列表重建：早上补位挂起的候选由13:10排名重新评估（不满足形态自然淘汰）
    g.pending_buy_etfs = []

    ranked, pool_size = get_ranked_etfs(context, regime)

    # 当日已卖出的标的不再买回（防打脸）
    blocked = g.sold_today.get(context.blotter.current_dt.date(), set())
    if blocked:
        ranked = [r for r in ranked if r['etf'] not in blocked]
        if not ranked:
            log.info(f"【防打脸】今日卖出的标的全在排名前列，保持现有持仓不动，等明日")
            return
    g.last_ranked = ranked  # 供盘中止损后补位（已过滤当日卖出）
    g.last_ranked_date = context.blotter.current_dt.date()  # 排名缓存日期（早上卖出补位判断用）

    # 僵尸仓清除：有持仓但无档案（孤儿仓）或上次没卖完（pending_exit）→ 强制卖出
    today = context.blotter.current_dt.date()
    for sec, pos in list(context.portfolio.positions.items()):
        if pos.amount <= 0:
            continue
        info = g.position_monitor.get(sec)
        if info is None:
            smart_order_target_value(sec, 0, context)
            g.sold_today.setdefault(today, set()).add(sec)
            log.info(f"🧟 【僵尸仓清除】{get_security_name(sec)} 无档案残留仓位"
                     f"({pos.amount}份)，强制卖出")
            continue
        if info.get('pending_exit'):
            smart_order_target_value(sec, 0, context)
            g.sold_today.setdefault(today, set()).add(sec)
            log.info(f"🧟 【僵尸仓清除】{get_security_name(sec)} 上次未卖完"
                     f"({pos.amount}份)，继续卖出")

    # 有效持仓 = 有档案且非待清仓（pending_exit 占用的空位要释放出来）
    current_holdings = [sec for sec, pos in context.portfolio.positions.items()
                        if pos.amount > 0
                        and not g.position_monitor.get(sec, {}).get('pending_exit')]

    # 无合格标的 → 不卖不买（卖出只交盘中监控：无标的通过筛选时保持持仓不动）
    if not ranked:
        if current_holdings:
            log.info(f"【无标的通过筛选】保持持仓{len(current_holdings)}只不动，等盘中监控卖出")
        else:
            log.info("【空仓】无标的通过筛选")
        return

    # 空位买入：满仓不买，有空位才补足（每只 = 总资金 1/holdings_num）
    n_hold = int(getattr(g, 'holdings_num', 3))
    slots = n_hold - len(current_holdings)
    if slots <= 0:
        log.info(f"【持仓已满{n_hold}只】今日不买入不轮动，等盘中监控卖出腾出空位")
        return
    per_position = context.portfolio.total_value / n_hold  # 每次买入 = 总资金 1/holdings_num

    bought = 0
    for t in ranked:
        if bought >= slots:
            break
        if t['etf'] in current_holdings:
            continue
        if g.position_monitor.get(t['etf'], {}).get('pending_exit'):
            continue  # 待清仓的标的（还有残留仓位），不买入
        entry = {'etf': t['etf'], 'pattern': t['pattern'], 'regime': regime}
        if _intraday_trend_ok(context, t['etf']):
            log.info(f"【空位买入】{get_security_name(t['etf'])} 目标{per_position:.0f}元 | {t['pattern']}")
            if _do_buy(context, entry):
                smart_order_target_value(t['etf'], per_position, context)
                bought += 1
        else:
            _pending_buy(context, entry)
    if bought == 0 and g.pending_buy_etfs:
        log.info(f"【空位买入】候选趋势未确认，挂起{len(g.pending_buy_etfs)}只等复检"
                 f"（13:40/14:10/14:40，14:55强制买入）")
    elif bought == 0:
        log.info("【空位买入】排名中无未持仓的合格标的，保持空位")


# ============================================================
# 八、持仓监控（动态ATR止损 / 移动止损 / 暴涨卖出 / 补位）
#   每笔持仓买入即建档（记录买入时市场状态），盘中 run_interval 60s 监控：
#   止损线 = max(买入价 - k×ATR, 最高价×(1-trail_pct))
#   k 按【买入时状态】区分：正常期2.0 / 走弱期2.0
# ============================================================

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
         '走弱期': g.atr_stop_k_weak}.get(info['regime_at_buy'], 3.0)
    highest = info['highest']
    # 移动止损无条件生效（已去掉"盈利≥5%才激活"前置）：从最高价回撤 trail_pct（与 k×ATR 取更紧）
    stop = max(highest - k * atr, highest * (1 - g.trail_pct))
    return stop


def _current_ranked(context):
    """当日排名：缓存是今天的直接用，否则现取（早上卖出补位时不能用昨天的缓存）。

    现取后写入 g.last_ranked / g.last_ranked_date，当日后续卖出复用。
    """
    today = context.blotter.current_dt.date()
    if getattr(g, 'last_ranked_date', None) == today and g.last_ranked:
        return g.last_ranked
    regime = '走弱期' if g.is_a_share_weak else '正常期'
    ranked, _ = get_ranked_etfs(context, regime)
    g.last_ranked = ranked
    g.last_ranked_date = today
    log.info(f"【补位·现取排名】缓存过期（{getattr(g, 'last_ranked_date', None)}≠{today}），"
             f"现取实时排名 {len(ranked)}只")
    return ranked


def _exit_position(context, code, reason, info):
    """卖出 + 清理档案 + 从当日排名补位（保持 g.holdings_num 只等权）。

    当日卖出标的全天禁止买回（sold_today），防"卖了又买"打脸循环。
    若下单后没卖完（停牌/跌停/流动性）→ 保留档案标记 pending_exit，后续继续清。
    补位排名：13:10 之后用当日缓存，13:10 之前（早上卖出）现取实时排名。
    """
    cur_data = get_current_data_ptrade(code)
    cur = cur_data['last_price'] if cur_data else 0
    buy = info['buy_price']
    gain = (cur / buy - 1) * 100 if buy > 0 else 0.0
    smart_order_target_value(code, 0, context)
    log.info(f"🛑 【监控卖出】{get_security_name(code)} 原因={reason} "
             f"买入状态={info['regime_at_buy']} 盈亏{gain:+.2f}% 成本≈{buy:.3f}")
    # 卖出即时邮件（实盘生效）
    try:
        send_trade_email(subject=f"⚠️ 咕咕嘎嘎监控卖出: {get_security_name(code)}",
                         content=f"卖出标的: {get_security_name(code)} ({code})\n"
                                 f"卖出原因: {reason}\n"
                                 f"买入状态: {info['regime_at_buy']} | 盈亏: {gain:+.2f}%\n"
                                 f"成本: {buy:.3f} 现价: {cur:.3f}")
    except Exception as e:
        log.warning(f"卖出邮件异常: {e}")

    # 没卖完（停牌/跌停/流动性差）→ 标记 pending_exit 继续清，不补位
    pos = context.portfolio.positions.get(code)
    if pos is not None and pos.amount > 0:
        info['pending_exit'] = True
        g.position_monitor[code] = info
        log.info(f"⚠️ 【未卖完】{get_security_name(code)} 剩{pos.amount}份，"
                 f"标记待清仓，稍后/次日继续卖出")
        return

    g.position_monitor.pop(code, None)
    today = context.blotter.current_dt.date()
    g.sold_today.setdefault(today, set()).add(code)

    if not g.stop_exit_rebuy:
        return
    ranked_now = _current_ranked(context)  # 缓存过期（早上）则现取实时排名
    if not ranked_now:
        log.info("【补位】今日排名为空，保持空仓等待13:10轮动")
        return
    holdings = set(context.portfolio.positions.keys())
    n_hold = _holdings_target()
    blocked = g.sold_today.get(today, set())
    for r in ranked_now:
        if r['etf'] in holdings or r['etf'] in blocked:
            continue
        per = context.portfolio.total_value / n_hold
        entry = {'etf': r['etf'], 'pattern': r['pattern'],
                 'regime': getattr(g, 'market_regime', '正常期')}
        if _intraday_trend_ok(context, r['etf']):
            log.info(f"🔁 【补位】{get_security_name(r['etf'])} 目标{per:.0f}元 "
                     f"| {r['pattern']}")
            if _do_buy(context, entry):
                smart_order_target_value(r['etf'], per, context)
        else:
            _pending_buy(context, entry)
        return
    log.info("【补位】排名中无未持仓标的，保持空位等待13:10轮动")


def check_stops(context):
    """盘中持仓监控（run_interval 60秒触发，替代聚宽 every_bar）。"""
    now = context.blotter.current_dt.strftime('%H:%M')
    if not ('09:30' <= now <= '14:57'):
        return
    if not g.position_monitor:
        return
    for code in list(g.position_monitor.keys()):
        pos = context.portfolio.positions.get(code)
        if pos is None or pos.amount <= 0:
            # 仓位已空（含 pending_exit 卖完）：今日不再买回
            g.sold_today.setdefault(context.blotter.current_dt.date(), set()).add(code)
            g.position_monitor.pop(code, None)
            continue
        info = g.position_monitor[code]
        # 僵尸仓清除：上次没卖完的，重试卖出直到清光。
        # ① 停牌检查：停牌期间柜台拒单（日志"-0股"刷单），直接跳过等复牌；
        # ② 间隔节流：第一笔委托未成交时重复下单，引擎不计算在途委托，
        #    在途单冻结可卖数量 → 后续委托被拒（官方文档订单注意事项）。
        if info.get('pending_exit'):
            # 停牌中：不刷单，等复牌后下轮再试
            halt = get_stock_status([code], 'HALT')
            if halt.get(get_switch_code(code), False):
                log.info(f"🧟 【清仓重试】{get_security_name(code)} 停牌中，跳过（复牌后继续）")
                continue
            last_retry = info.get('last_retry', '')
            if last_retry:
                try:
                    lh, lm = map(int, last_retry.split(':'))
                    ch, cm = map(int, now.split(':'))
                    elapsed = (ch * 60 + cm) - (lh * 60 + lm)
                except Exception:
                    elapsed = 999
                if 0 < elapsed < g.pending_exit_retry_interval:
                    continue  # 距上次重试不足间隔，不刷单
            smart_order_target_value(code, 0, context)
            info['last_retry'] = now
            log.info(f"🧟 【清仓重试】{get_security_name(code)} 继续卖出 "
                     f"(剩{pos.amount}份)")
            continue
        data = _fetch_bars(context, code)
        if data is None:
            continue
        info['highest'] = max(info['highest'], data['price'])
        prev_close = float(data['closes'][-1])
        today = context.blotter.current_dt.date()

        # 持有交易日计数（时间止损用）：买入次日起每交易日 +1。
        # 停牌日取数失败提前 continue，不计入持有天数（停牌无法卖出，也不算占用）
        if info.get('hold_day_date') != today:
            info['hold_days'] = info.get('hold_days', 0) + 1
            info['hold_day_date'] = today

        # 当日买入冷却：13:10 刚买入的票当天不再监控卖出（次日才开始）
        # 防"买完5分钟就被滞涨/止损卖出"的反复打脸
        if info.get('buy_date') is not None and info['buy_date'] == today:
            continue
        buy_gain = data['price'] / info['buy_price'] - 1 if info['buy_price'] > 0 else 0.0

        # 1) 暴涨卖出：单日盘中涨幅 ≥ surge_exit_pct
        if g.surge_exit_enabled and prev_close > 0:
            day_pct = data['price'] / prev_close - 1
            if day_pct >= g.surge_exit_pct:
                _exit_position(context, code, f'单日暴涨{day_pct*100:.1f}%', info)
                continue
        # 2) 5日斜率过陡 + 滞涨：A5>45° 且 当日涨幅 ≤0.3% → 顶部滞涨出货
        #    无盈利限制：亏损持仓同样触发（斜率陡+滞涨=趋势终结，一律出货）
        #    时间窗口 ≥10:00：开盘瞬间涨幅天然≈0%（平开/低开），
        #    9:30-10:00 一律不算滞涨，防早盘误卖（原版无此防御）
        if g.slope_surge_exit_enabled and now >= '10:00':
            sr = _fetch_slope(data)
            if sr is not None:
                angles, _ = sr
                day_pct2 = data['price'] / prev_close - 1 if prev_close > 0 else 0.0
                if angles['a5'] > g.slope_surge_angle and day_pct2 <= g.slope_surge_stagnant_pct:
                    _exit_position(context, code,
                                   f'A5={angles["a5"]:.1f}°过陡+滞涨{day_pct2*100:.2f}%', info)
                    continue
        # 3) 累计止盈：自买入涨幅 ≥ profit_take_pct
        if g.profit_take_enabled and buy_gain >= g.profit_take_pct:
            _exit_position(context, code, f'累计盈利{buy_gain*100:.0f}%止盈', info)
            continue
        # 4) 动态ATR止损 / 移动止损
        atr = _compute_atr(data)
        if atr is None:
            continue
        stop = _stop_line_for(info, atr)
        if data['price'] <= stop:
            _exit_position(context, code,
                           f'跌破止损线{stop:.3f}(ATR={atr:.3f} '
                           f'状态k={g.atr_stop_k_normal if info["regime_at_buy"]=="正常期" else g.atr_stop_k_weak})',
                           info)
            continue
        # 5) 时间止损：持有满 g.stale_days 个交易日仍无涨幅（累计盈亏≤0）→ 卖出
        #    防"横盘不涨占资金"：5天没赚钱就卖，资金回笼去补位更强势的标的
        if g.stale_exit_enabled and info.get('hold_days', 0) >= g.stale_days and buy_gain <= 0:
            _exit_position(context, code,
                           f'持有{info.get("hold_days", 0)}个交易日无涨幅(盈亏{buy_gain*100:.2f}%)',
                           info)
            continue


# ============================================================
# 九、状态归因统计（尾盘14:58，PT无盘后run_daily）+ 重启档案兜底
#   [持久化] PTrade 框架自动保存 g（见 research/reference/PTrade-API摘录.txt「关于持久化」）：
#   before_trading_start / handle_data / after_trading_end 事件后自动
#   pickle 落盘，重启后 initialize 先执行、持久化值再覆盖同名 g 变量。
#   因此 position_monitor / sold_today / market_regime / 归因统计 自动
#   恢复，无需手动读写文件。handle_data 空函数保证盘中交易状态实时落盘。
#   _rebuild_position_monitor 只兜底"有持仓但无档案"（首次部署/持久化丢失）。
# ============================================================

def _rebuild_position_monitor(context):
    """重启兜底：实际持仓但无档案的，用成本价重建档案（防僵尸仓误杀 + 监控续上）。
    框架持久化已恢复档案时跳过（档案存在则不动）。
    buy_date=未知 → 当日买入冷却失效（重启当天可能被监控卖出，可接受）。"""
    today = context.blotter.current_dt.date()
    for sec, pos in list(context.portfolio.positions.items()):
        if pos.amount <= 0:
            continue
        code = get_switch_code(sec)
        if code in g.position_monitor:
            continue
        cur = get_current_data_ptrade(code)
        price = float(cur['last_price']) if cur and cur['last_price'] else 0.0
        cost = float(pos.cost_basis) if pos.cost_basis and pos.cost_basis > 0 else (price or 1.0)
        info = {
            'buy_date': None,  # 重启后未知
            'buy_price': cost,
            'regime_at_buy': getattr(g, 'market_regime', '正常期'),
            'highest': max(cost, price or 0.0),
            'pattern': '重启重建',
        }
        g.position_monitor[code] = info
        log.info(f"♻️ 【重启重建】{code} {get_security_name(code)} 成本{cost:.3f} "
                 f"建档（无历史档案，buy_date未知）")


def after_close_stats(context):
    """各状态日收益/胜率统计 + 收盘综合邮件。
    状态持久化由 PTrade 框架自动完成（after_trading_end 事件后落盘）。"""
    regime = '走弱期' if g.is_a_share_weak else '正常期'
    g.regime_day_counts[regime] += 1
    tv = float(context.portfolio.total_value)
    ret = 0.0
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
    log.info(f"📊 【收盘统计】状态【{regime}】累计复利"
             f"{g.regime_return_factors[regime]*100:+.1f}%")

    # 收盘综合邮件（实盘生效）：状态 + 总资产 + 持仓明细
    try:
        date_str = context.blotter.current_dt.strftime('%Y-%m-%d')
        lines = [f"咕咕嘎嘎ETF v3.0 | {date_str} | 市场状态【{regime}】",
                 f"总资产: {tv:,.0f} | 当日收益: {ret*100:+.2f}%"]
        for sec, pos in list(context.portfolio.positions.items()):
            if pos.amount <= 0:
                continue
            code = get_switch_code(sec)
            info = g.position_monitor.get(code)
            tag = info['pattern'] if info else '无档案'
            cur = get_current_data_ptrade(code)
            price = float(cur['last_price']) if cur and cur['last_price'] else 0.0
            gain = (price / pos.cost_basis - 1) * 100 if pos.cost_basis and pos.cost_basis > 0 and price > 0 else 0.0
            lines.append(f"  {code} {get_security_name(code)} {pos.amount}份 "
                         f"成本{pos.cost_basis:.3f} 盈亏{gain:+.1f}% [{tag}]")
        send_trade_email(
            subject=f"📊 咕咕嘎嘎ETF {date_str} {'🔴走弱' if g.is_a_share_weak else '🟢正常'}",
            content="\n".join(lines))
    except Exception as e:
        log.warning(f"收盘邮件异常: {e}")


# ============================================================
# 十、初始化
# ============================================================

def initialize(context):
    set_benchmark('510300.SS')
    set_limit_mode('UNLIMITED')
    set_fixed_slippage(fixedslippage=0.001)
    set_commission(commission_ratio=0.0002, min_commission=5.0, type="ETF")

    # 交易异常终止提醒邮件（仅交易模块生效，set_email_info 只支持QQ邮箱）
    if is_trade():
        set_email_info("your_email@example.com", "YOUR_EMAIL_AUTH_CODE",
                       "【PTrade量化-咕咕嘎嘎ETF策略异常终止提醒】")

    log.info("=" * 60)
    log.info("【咕咕嘎嘎ETF策略 v3.0 Ptrade版 — 统一买点 × 池子分流】初始化")
    log.info("=" * 60)

    # ========== 池（五福的池子，双翼5.0 原样） ==========
    # 正常期交易池 = 五福中国池 china_etf_pool（港股/指数/行业） + 动态池Top300 每日合并；
    # 走弱期交易池 = 五福全球池 global_etf_pool（商品/海外）。
    g.china_etf_pool = [
        # 港股ETF
        '513090.SS',  # (香港证券)-日均成交额：54.24亿元
        '513120.SS',  # (HK创新药)-日均成交额：52.34亿元
        '513180.SS',  # (恒指科技)-日均成交额：36.66亿元
        '513330.SS',  # (恒生互联)-日均成交额：20.45亿元
        '513750.SS',  # (港股非银)-日均成交额：9.55亿元
        '159892.SZ',  # (恒生医药ETF华夏)-日均成交额：7.90亿元
        '513190.SS',  # (H股金融)-日均成交额：3.74亿元
        '159605.SZ',  # (中概互联ETF广发)-日均成交额：3.19亿元
        '513630.SS',  # (香港红利)-日均成交额：2.84亿元
        '159323.SZ',  # (港股通汽车ETF华夏)-日均成交额：1.98亿元
        '510900.SS',  # (恒生中国)-日均成交额：1.46亿元
        '513920.SS',  # (央企40)-日均成交额：1.38亿元
        '513970.SS',  # (恒生消费)-日均成交额：0.82亿元
        '159196.SZ',  # (港股通信息技术ETF易方达)-2026-03-25上市（重仓联想/中芯/小米）
        # 指数ETF
        '511380.SS',  # (转债ETF)-日均成交额：115.92亿元
        '512050.SS',  # (A500E)-日均成交额：48.05亿元
        '510500.SS',  # (500ETF)-日均成交额：45.45亿元
        '159915.SZ',  # (创业板ETF易方达)-日均成交额：43.55亿元
        '510300.SS',  # (300ETF)-日均成交额：34.60亿元
        '512100.SS',  # (1000ETF)-日均成交额：25.26亿元
        '159949.SZ',  # (创业板50ETF华安)-日均成交额：16.52亿元
        '588080.SS',  # (科创板50)-日均成交额：13.32亿元
        '159967.SZ',  # (创业板成长ETF华夏)-日均成交额：5.29亿元
        '588220.SS',  # (科创100F)-日均成交额：5.01亿元
        '589800.SS',  # (科创综合ETF)-2025-02-17上市
        '563300.SS',  # (中证2000)-日均成交额：4.13亿元
        '510760.SS',  # (上证ETF)-日均成交额：1.45亿元
        # 行业ETF（按日均成交额从高到低）
        '588200.SS',  # (科创芯片)-日均成交额：28.07亿元
        '515880.SS',  # (通信ETF)-日均成交额：22.39亿元
        '159981.SZ',  # (能源化工ETF建信)-日均成交额：21.63亿元
        '512880.SS',  # (证券ETF)-日均成交额：16.21亿元
        '513350.SS',  # (油气ETF)-日均成交额：15.66亿元
        '159326.SZ',  # (电网设备ETF华夏)-日均成交额：14.86亿元
        '159516.SZ',  # (半导体设备ETF国泰)-日均成交额：14.23亿元
        '159206.SZ',  # (卫星ETF永赢)-日均成交额：13.87亿元
        '512480.SS',  # (半导体)-日均成交额：13.07亿元
        '159363.SZ',  # (创业板人工智能ETF华宝)-日均成交额：10.50亿元
        '159870.SZ',  # (化工ETF鹏华)-日均成交额：10.03亿元
        '512400.SS',  # (有色ETF)-日均成交额：9.97亿元
        '159755.SZ',  # (电池ETF广发)-日均成交额：8.58亿元
        '588170.SS',  # (科创半导)-日均成交额：7.74亿元
        '159992.SZ',  # (创新药ETF银华)-日均成交额：7.59亿元
        '159995.SZ',  # (芯片ETF华夏)-日均成交额：7.51亿元
        '512890.SS',  # (红利低波)-日均成交额：6.79亿元
        '515220.SS',  # (煤炭ETF)-日均成交额：6.44亿元
        '159566.SZ',  # (储能电池ETF易方达)-日均成交额：6.31亿元
        '159819.SZ',  # (人工智能ETF易方达)-日均成交额：6.26亿元
        '512800.SS',  # (银行ETF)-日均成交额：6.13亿元
        '512690.SS',  # (酒ETF)-日均成交额：5.99亿元
        '515050.SS',  # (5GETF)-日均成交额：5.93亿元
        '562500.SS',  # (机器人)-日均成交额：5.83亿元
        '512170.SS',  # (医疗ETF)-日均成交额：5.63亿元
        '517520.SS',  # (黄金股)-日均成交额：5.01亿元
        '159869.SZ',  # (游戏ETF华夏)-日均成交额：4.77亿元
        '512070.SS',  # (证券保险)-日均成交额：4.61亿元
        '159611.SZ',  # (电力ETF广发)-日均成交额：4.42亿元
        '562800.SS',  # (稀有金属)-日均成交额：4.39亿元
        '515120.SS',  # (创新药)-日均成交额：4.34亿元
        '512010.SS',  # (医药ETF)-日均成交额：4.27亿元
        '510880.SS',  # (红利ETF)-日均成交额：3.97亿元
        '515790.SS',  # (光伏ETF)-日均成交额：3.87亿元
        '515980.SS',  # (人工智能)-日均成交额：3.78亿元
        '512660.SS',  # (军工ETF)-日均成交额：3.75亿元
        '159928.SZ',  # (消费ETF汇添富)-日均成交额：3.66亿元
        '512710.SS',  # (军工龙头)-日均成交额：3.60亿元
        '560860.SS',  # (工业有色)-日均成交额：3.57亿元
        '515030.SS',  # (新汽车)-日均成交额：3.33亿元
        '159766.SZ',  # (旅游ETF富国)-日均成交额：3.30亿元
        '159218.SZ',  # (卫星ETF招商)-日均成交额：3.21亿元
        '159852.SZ',  # (软件ETF嘉实)-日均成交额：3.19亿元
        '516160.SS',  # (新能源)-日均成交额：3.07亿元
        '516150.SS',  # (稀土基金)-日均成交额：3.03亿元
        '159227.SZ',  # (航空航天ETF华夏)-日均成交额：2.98亿元
        '159583.SZ',  # (通信ETF富国)-日均成交额：2.93亿元
        '588790.SS',  # (科创智能)-日均成交额：2.62亿元
        '159865.SZ',  # (养殖ETF国泰)-日均成交额：2.44亿元
        '512980.SS',  # (传媒ETF)-日均成交额：2.43亿元
        '159851.SZ',  # (金融科技ETF华宝)-日均成交额：2.27亿元
        '561360.SS',  # (石油ETF)-日均成交额：2.04亿元
        '561980.SS',  # (芯片设备)-日均成交额：2.01亿元
        '562590.SS',  # (半导材料)-日均成交额：1.76亿元
        '512200.SS',  # (地产ETF)-日均成交额：1.71亿元
        '159732.SZ',  # (消费电子ETF华夏)-日均成交额：1.62亿元
        '159667.SZ',  # (工业母机ETF国泰)-日均成交额：1.58亿元
        '516510.SS',  # (云计算)-日均成交额：1.49亿元
        '159840.SZ',  # (锂电池ETF工银)-日均成交额：1.42亿元
        '159998.SZ',  # (计算机ETF天弘)-日均成交额：1.30亿元
        '159825.SZ',  # (农业ETF富国)-日均成交额：1.15亿元
        '512670.SS',  # (国防ETF)-日均成交额：1.12亿元
        '159883.SZ',  # (医疗器械ETF永赢)-日均成交额：1.05亿元
        '515210.SS',  # (钢铁ETF)-日均成交额：1.01亿元
        '515400.SS',  # (大数据)-日均成交额：0.94亿元
        '159256.SZ',  # (创业板软件ETF华夏)-日均成交额：0.83亿元
        '561330.SS',  # (矿业ETF)-日均成交额：0.83亿元
        '515170.SS',  # (食品饮料)-日均成交额：0.67亿元
        '159638.SZ',  # (高端装备ETF嘉实)-日均成交额：0.56亿元
        '516520.SS',  # (智能驾驶)-日均成交额：0.47亿元
        '513360.SS',  # (教育ETF)-日均成交额：0.43亿元
        '516190.SS',  # (文娱ETF)-日均成交额：0.18亿元
    ]
    g.base_etf_pool = g.china_etf_pool[:]  # 静态基准池（动态池每日合并的基准，自身不变）
    g.etf_pool = g.base_etf_pool[:]        # 当日扫描池（盘前动态池合并后替换）

    # 动态池（双翼 update_sector_pool）：每日全市场行业冠军，正常期与静态池合并
    g.dynamic_pool_enabled = True        # 动态池开关
    g.dynamic_pool_size = 300            # 动态池容量（每行业成交额冠军，取前300）
    g.dynamic_etf_pool = []              # 当日动态池（行业冠军，按成交额降序）
    g.dynamic_pool_updated = None        # 最近一次动态池更新日期

    # 海外池（走弱期专用，不买A股）：五福全球池 global_etf_pool（双翼5.0 原样）
    g.global_etf_pool = [
        # 大宗商品ETF
        '518880.SS',  # (黄金ETF)-日均成交额：51.35亿元
        '501018.SS',  # (南方原油)-日均成交额：24.38亿元
        '161226.SZ',  # (国投白银LOF)-日均成交额：5.44亿元
        '159985.SZ',  # (豆粕ETF华夏)-日均成交额：4.63亿元
        '159980.SZ',  # (有色ETF大成)-日均成交额：3.84亿元
        # 海外ETF
        '513310.SS',  # (中韩芯片)-日均成交额：59.37亿元
        '159518.SZ',  # (标普油气ETF嘉实)-日均成交额：27.93亿元
        '159509.SZ',  # (纳指科技ETF景顺)-日均成交额：7.24亿元
        '513100.SS',  # (纳指ETF)-日均成交额：5.02亿元
        '513520.SS',  # (日经ETF)-日均成交额：3.72亿元
        '513500.SS',  # (标普500)-日均成交额：2.89亿元
        '159502.SZ',  # (标普生物科技ETF嘉实)-日均成交额：1.80亿元
        '513400.SS',  # (道琼斯)-日均成交额：1.70亿元
        '513030.SS',  # (德国ETF)-日均成交额：0.95亿元
        '513290.SS',  # (纳指生物)-日均成交额：0.78亿元
        '520830.SS',  # (沙特ETF)-日均成交额：0.62亿元
        '520870.SS',  # (巴西ETF)-2024-11-29上市
        '159529.SZ',  # (标普消费ETF景顺)-日均成交额：0.50亿元
        '513080.SS',  # (法国ETF)-日均成交额：0.50亿元
        '513730.SS',  # (东南亚ETF)-日均成交额：6.57亿元
        '513850.SS',  # (美国50ETF)-2023-11-17上市
    ]
    g.overseas_etf_pool = g.global_etf_pool[:]

    # ========== 4指数判市参数（双翼原样） ==========
    g.market_regime = '正常期'
    g.is_a_share_weak = False
    g.weak_period_ma_lookback = 10       # 走弱期判断均线周期（MA10）
    g.weak_start_date = None             # 本轮走弱期开始日期
    g.weak_days_count = 0                # 走弱期已持续天数
    g.max_weak_days = 20                 # 走弱期最大持续天数（超期强制退出）

    # ========== 均线角度斜率（统一买入条件） ==========
    g.pullback_lookback = 5            # 回调确认窗口（近N日 A5 整体趋势向下：起点>昨日）
    g.pullback_turn_positive = False   # 是否要求 A5 已转正才算企稳（默认：回升即可）
    g.require_yang_line = True         # 收阳线才买（现价 > 今日开盘）

    # ========== 动量与过滤（前4条默认关闭） ==========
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

    # ========== 交易 ==========
    g.holdings_num = 3                 # 持仓3只（每只=总资金1/3；改1则单只满仓）
    g.min_avg_money = 2e7              # 近3日日均成交额门槛（2000万）
    g.min_money = 10                   # 最小交易金额（智能下单用）

    # ========== 趋势买入（五福式日内择时，默认关） ==========
    g.trend_buy_enabled = False        # 趋势买入总开关（False=关闭：买入不择时不挂起，复检/强买调度停用）
    g.pending_buy_etfs = []            # 待趋势确认买入的候选 [{etf, pattern, regime}]（当日有效，13:10重建）
    g.trend_lookback_minutes = 30      # 日内趋势回看分钟数（1分钟线，加权回归）
    g.trend_slope_threshold = 0.001    # 日内趋势斜率阈值（%/min），超过视为上涨动能
    g.trend_r2_threshold = 0.3         # 日内趋势 R² 阈值（线性度，低于视为震荡杂乱）

    # ========== 持仓监控（买入即建档，盘中监控） ==========
    g.position_monitor = {}            # code -> {buy_date, buy_price, regime_at_buy, highest}
    g.sold_today = {}                  # date -> set(code) 当日已卖出（补位/轮动禁止买回同一只）
    g.last_ranked = []                 # 最近一次13:10排名缓存（止损后补位用）
    g.last_ranked_date = None          # 排名缓存日期（早上卖出补位时判断是否过期）
    g.atr_period = 14                  # ATR周期
    g.atr_stop_k_normal = 2.0          # 正常期 ATR倍数：趋势给空间
    g.atr_stop_k_weak = 2.0            # 走弱期(海外) ATR倍数：海外波动大给宽
    g.trail_pct = 0.06                 # 从最高价回撤6%止损（无条件生效，不再等盈利≥5%）
    g.surge_exit_enabled = True        # 暴涨卖出开关
    g.surge_exit_pct = 0.07            # 单日盘中涨幅≥7%卖出
    g.slope_surge_exit_enabled = True  # 5日斜率过陡+滞涨卖出开关
    g.slope_surge_angle = 45.0         # A5 角度阈值（45°≈1%/日，警戒线）
    g.slope_surge_stagnant_pct = 0.003 # 滞涨判定：当日涨幅 ≤0.3%
    g.profit_take_enabled = True       # 累计止盈开关
    g.profit_take_pct = 0.30           # 自买入累计涨幅≥30%卖出
    g.stop_exit_rebuy = True           # 止损/止盈后从当日排名补位
    g.stale_exit_enabled = True        # 时间止损开关：持有满 stale_days 个交易日仍无涨幅→卖出
    g.stale_days = 5                   # 时间止损天数：持仓超过5个交易日没涨就走（资金回笼补位）
    # 清仓重试节流（防刷单）：第一笔委托未成交时重复下单，引擎不计算在途委托，
    # 在途单冻结可卖数量导致后续委托被拒（日志每分钟 -0股），
    # 柜台不体现当日变化时甚至必然重复下单（官方文档订单注意事项）。
    # 故间隔 pending_exit_retry_interval 分钟重试一次；停牌由 check_stops 单独检查跳过。
    g.pending_exit_retry_interval = 5  # 清仓重试最小间隔（分钟）

    # ========== 状态归因 ==========
    g.regime_day_counts = {'正常期': 0, '走弱期': 0}
    g.regime_return_factors = {'正常期': 1.0, '走弱期': 1.0}
    g.regime_win_counts = {'正常期': 0, '走弱期': 0}
    g.regime_loss_counts = {'正常期': 0, '走弱期': 0}
    g.regime_flat_counts = {'正常期': 0, '走弱期': 0}
    g.regime_sum_pos_daily_ret = {'正常期': 0.0, '走弱期': 0.0}
    g.regime_sum_neg_daily_ret = {'正常期': 0.0, '走弱期': 0.0}
    g.prev_eod = None

    # ========== 持久化（框架自动机制，无需手动读写） ==========
    # PTrade 框架自动持久化 g 变量：before_trading_start / handle_data / after_trading_end 事件后
    # 自动 pickle 保存；券商重启后先执行 initialize 再用持久化值覆盖（故此处无需 load）；
    # 注意：'__' 开头变量与 IO/类实例等不可序列化对象不保存（见官方文档「关于持久化」）。
    # 策略文件保留 handle_data 空函数以触发盘中保存。
    _rebuild_position_monitor(context)

    # ========== 定时任务 ==========
    # 判市(check_a_share_weak_period)与池更新(update_daily_pool)改到 before_trading_start
    # 盘前执行：开盘前定好当日方向与池子（全日有效），不再盘中 run_daily。
    run_daily(context, check_positions, '09:25')               # 盘前持仓检查
    run_daily(context, afternoon_routine, '13:10')             # 13:10 空位买入
    if g.trend_buy_enabled:  # 趋势买入关闭时，挂起/复检/强买调度全部停用
        run_daily(context, _recheck_pending_buys, '13:40')     # 待买复检（趋势确认）
        run_daily(context, _recheck_pending_buys, '14:10')     # 待买复检（趋势确认）
        run_daily(context, _recheck_pending_buys, '14:40')     # 待买复检（趋势确认）
        run_daily(context, _force_buy_pending, '14:55')        # 尾盘强制买入兜底（防空仓）
    if is_trade():
        run_interval(context, check_stops, seconds=60)         # 实盘：盘中持仓监控（每60秒）
    # 回测：run_interval 仅交易模块可用（官方文档），盘中监控改由 handle_data 每bar触发
    run_daily(context, after_close_stats, '14:58')             # 尾盘归因（PT无盘后run_daily，只能尾盘）

    log.info(f"池: A股+港静态{len(g.base_etf_pool)}只 + 动态{g.dynamic_pool_size}只(行业冠军,每日更新,"
             f"{'开' if g.dynamic_pool_enabled else '关'}) | 海外{len(g.overseas_etf_pool)}只 | "
             f"持仓{g.holdings_num}只×{100/g.holdings_num:.0f}%仓")
    log.info(f"4指数法: 大盘/小盘/创业板/A500 vs MA{g.weak_period_ma_lookback}, ≥3/4低于→走弱"
             f"（走弱期=海外池, 正常期=A股池）")
    log.info(f"统一买入: A10>0 + A20在增长(今日>昨日) + 5日斜率下跌后企稳(近{g.pullback_lookback}日趋势向下,今日回升"
             f"{'且转正' if g.pullback_turn_positive else ''}) + 收阳线{'(强制)' if g.require_yang_line else ''} + R²≥{g.r2_min}"
             f" | 跌幅/动量上限过滤: {'开' if any([g.filter_3d_drop_enabled, g.filter_5d_momentum_enabled, g.filter_20d_momentum_enabled, g.filter_3d_momentum_enabled]) else '关(仅R²+成交额)'}")
    log.info(f"监控卖出: 暴涨≥{g.surge_exit_pct*100:.0f}% / A5>{g.slope_surge_angle:.0f}°滞涨(≤{g.slope_surge_stagnant_pct*100:.1f}%)"
             f" / 累计止盈{g.profit_take_pct*100:.0f}% / ATR止损(k={g.atr_stop_k_normal}/{g.atr_stop_k_weak})"
             f" / 移动回撤{g.trail_pct*100:.0f}% / 时间止损{g.stale_days}日无涨幅")
    log.info(f"趋势买入: {'开（日内趋势确认+挂起复检）' if g.trend_buy_enabled else '关（直接买入不择时）'} | "
             f"持久化: 框架自动（g变量在事件后自动落盘，重启自动恢复覆盖默认值）")
    log.info("【咕咕嘎嘎 v3.0 Ptrade版】初始化完成")


# ============================================================
# 盘前：判市 + 池更新（开盘前定方向与当日池子，全日有效）
# ============================================================

def before_trading_start(context, data):
    """盘前执行（约09:00-09:15）：4指数判市决定今日状态/池子，动态池合并进扫描池。
    判市取昨日收盘数据（当日bar未开盘），开盘即锁定方向；
    before_trading_start 事件后框架自动持久化 g。"""
    check_a_share_weak_period(context)
    update_daily_pool(context)


# ============================================================
# 开盘检查
# ============================================================

def check_positions(context):
    log.info(f"【开盘】{context.blotter.current_dt.strftime('%Y-%m-%d')}")
    for sec, pos in list(context.portfolio.positions.items()):
        if pos.amount > 0:
            code = get_switch_code(sec)
            info = g.position_monitor.get(code)
            tag = info['pattern'] if info else '无档案'
            log.info(f"📊 持仓: {code} {get_security_name(code)} 量{pos.amount} "
                     f"成本{pos.cost_basis:.3f} 档案[{tag}]")


# ============================================================
# 盘中钩子（框架自动持久化触发器）
# ============================================================

def handle_data(context, data):
    # 回测：run_interval 仅交易模块可用 → 盘中监控由 handle_data 每bar触发；
    # 实盘：监控由 run_interval 负责，handle_data 仅作框架持久化触发器（每bar落盘）。
    if not is_trade():
        check_stops(context)
