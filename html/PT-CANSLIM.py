# ==========================================================
#  CANSLIM 选股策略 — PTrade 版
#  来源：威廉·欧奈尔 CANSLIM 框架
#  说明：七个字母七维度打分，综合筛选强势股
#  频率：每周调仓
#  过滤：剔除ST/退市/停牌/科创板(688)/创业板(300)
# ==========================================================
import numpy as np
import pandas as pd
import datetime as dt
from datetime import datetime, timedelta


# ==========================================================
#  ⚙️ 全局参数配置（你可以直接调）
# ==========================================================
def initialize(context):
    """策略初始化"""

    # --- PTrade 基础设置 ---
    set_benchmark('000300.SS')                     # 基准：沪深300指数
    set_commission(commission_ratio=0.0003,
                   min_commission=5.0,
                   type='STOCK')

    # --- 策略参数 ---
    g.top_n = 8                                   # 最终持仓数量
    g.candidate_num = 300                         # 初选池大小（市值筛后取前300）
    g.min_market_cap = 50e8                       # 最小流通市值 50亿
    g.max_market_cap = 500e8                      # 最大流通市值 500亿
    g.rps_window = 250                            # RPS计算窗口 250日
    g.rps_threshold = 80                          # RPS ≥ 80
    g.near_high_threshold = 0.85                  # N: 距52周高点 ≤ 15%
    g.turnover_min = 0.02                         # I: 最小换手率 2%
    g.turnover_max = 0.15                         # I: 最大换手率 15%

    # --- 财务参数（待你确认字段名后启用）---
    g.eps_growth_min = 0.25                       # C: 当季净利增速 ≥ 25%
    g.roe_min = 0.17                              # A: ROE ≥ 17%

    # --- 调仓周期 ---
    g.rebalance_weekday = 5                       # 每周五调仓

    # --- 回调说明 ---
    # before_trading_start / after_trading_end 由框架自动调用，勿用 run_daily 注册
    # 只注册自定义定时任务
    run_daily(context, rebalance, time='09:35')

    log.info('>>> CANSLIM 策略初始化完成')
    log.info(f'>>> 参数: top_n={g.top_n}, rps_window={g.rps_window}, '
             f'候选池={g.candidate_num}, 每周{["一","二","三","四","五"][g.rebalance_weekday-1]}调仓')


# ==========================================================
#  📋 盘前准备：获取股票池 + 过滤
# ==========================================================
def before_trading_start(context, data):
    """盘前：获取并过滤全市场A股"""
    current_dt = context.blotter.current_dt
    today_weekday = current_dt.isoweekday()
    is_rebalance_day = (today_weekday == g.rebalance_weekday)

    # 便宜的步骤每天做：获取A股 + 过滤ST/退市/停牌
    all_stocks = get_Ashares()
    clean_stocks = filter_stock_by_status(
        all_stocks,
        ['ST', 'HALT', 'DELISTING']
    )
    log.info(f'>>> [盘前] A股{len(all_stocks)}只, 过滤ST/退市/停牌后{len(clean_stocks)}只, '
             f'{"🟢调仓日" if is_rebalance_day else "⚪非调仓日"}')

    # 过滤科创板(688) 和 创业板(300)
    rps_pool = []
    for code in clean_stocks:
        if code.startswith('688'):
            continue
        if code.startswith('300') and code.endswith('.SZ'):
            continue
        rps_pool.append(code)
    g.rps_pool_codes = rps_pool  # RPS全量池（每日更新，便宜）

    # 🟢 非调仓日 & 已有缓存 → 跳过估值取数（节省~35次API调用）
    if not is_rebalance_day and hasattr(g, 'all_stock_codes') and g.all_stock_codes:
        log.info(f'非调仓日, 使用缓存: {len(g.all_stock_codes)}只')
        return

    # 🔴 调仓日（或缓存为空）→ 拉估值数据
    log.info('调仓日/缓存空, 获取估值数据...')
    stock_info_list = []
    batch_size = 100

    if is_trade():
        for i in range(0, len(rps_pool), batch_size):
            batch = rps_pool[i:i+batch_size]
            snap_dict = get_snapshot(batch)
            for code in batch:
                info = snap_dict.get(code, {})
                if not info:
                    continue
                circ_amount = info.get('circulation_amount', 0)
                last_px = info.get('last_px', 0)
                market_cap = circ_amount * last_px
                turnover = float(info.get('turnover_ratio', 0))
                if g.min_market_cap <= market_cap <= g.max_market_cap:
                    stock_info_list.append({
                        'code': code,
                        'market_cap': market_cap,
                        'turnover_ratio': turnover,
                    })
    else:
        for i in range(0, len(rps_pool), batch_size):
            batch = rps_pool[i:i+batch_size]
            try:
                val_df = get_fundamentals(
                    batch, table='valuation',
                    fields=['float_value', 'turnover_rate'],
                    date=current_dt.strftime('%Y%m%d')
                )
                if val_df is not None and not val_df.empty:
                    for code in batch:
                        if code not in val_df.index:
                            continue
                        mcap = float(val_df.loc[code, 'float_value'])
                        tr = float(val_df.loc[code, 'turnover_rate']) / 100.0
                        if g.min_market_cap <= mcap <= g.max_market_cap:
                            stock_info_list.append({
                                'code': code,
                                'market_cap': mcap,
                                'turnover_ratio': tr,
                            })
            except Exception as e:
                log.warning(f'估值取数失败 {batch[0]}~{batch[-1]}: {e}')

    g.all_stock_info = stock_info_list
    g.all_stock_codes = [s['code'] for s in stock_info_list]
    log.info(f'市值筛选后池: {len(stock_info_list)}只')


# ==========================================================
#  📈 全市场RPS计算（核心算法）
# ==========================================================
def calc_rps_for_all(context, stock_codes):
    """
    批量计算RPS
    使用 is_dict=True 加速（返回dict格式比DataFrame快）

    RPS = 过去250日涨幅在全市场的百分位排名 × 100
    """
    log.info(f'>>> 开始计算RPS，共{len(stock_codes)}只，窗口{g.rps_window}日')

    returns_250 = {}      # { code: 250日涨幅 }
    batch_size = 150      # 每批150只（比80减少近2/3的API调用）
    log_interval = max(1, len(stock_codes) // 10)  # 约每10%进度日志一次

    for i in range(0, len(stock_codes), batch_size):
        batch = stock_codes[i:i+batch_size]
        try:
            hist_dict = get_history(
                g.rps_window + 1,
                '1d', 'close',
                security_list=batch,
                is_dict=True
            )

            if hist_dict is None:
                continue

            for code in batch:
                arr = hist_dict.get(code, [])
                if len(arr) < g.rps_window + 1:
                    continue
                # is_dict=True → 结构化数组，按字段名'close'取收盘价
                close_vals = arr['close'].astype(float)
                ret = (close_vals[-1] - close_vals[-g.rps_window]) / close_vals[-g.rps_window]
                returns_250[code] = ret

        except Exception as e:
            log.warning(f'RPS取数失败 {batch[0]}~{batch[-1]}: {e}')

        if i > 0 and i % log_interval == 0:
            log.info(f'RPS进度: {i}/{len(stock_codes)}')

    if not returns_250:
        log.error('RPS计算失败：无有效数据')
        return {}

    # 涨幅百分位排名 → RPS
    values = np.array(list(returns_250.values()))
    codes = list(returns_250.keys())

    # argsort 两次 = 排名（0=最低）
    ranks = np.argsort(np.argsort(values))
    rps_dict = {}
    for idx, code in enumerate(codes):
        pct = ranks[idx] / max(len(values) - 1, 1) * 100
        rps_dict[code] = round(pct, 1)

    log.info(f'RPS计算完成，有效数据{len(rps_dict)}只, '
             f'RPS≥80: {sum(1 for v in rps_dict.values() if v >= 80)}只')
    # 打印RPS分布
    rps_vals = list(rps_dict.values())
    log.info(f'RPS分布: min={min(rps_vals):.1f}, max={max(rps_vals):.1f}, '
             f'中位数={np.median(rps_vals):.1f}')
    # 打印前5只RPS
    top5_rps = sorted(rps_dict.items(), key=lambda x: x[1], reverse=True)[:5]
    log.info(f'RPS Top5: {[(c, r) for c, r in top5_rps]}')
    return rps_dict


# ==========================================================
#  📊 M: 大势判断（沪深300 > 200日均线）
# ==========================================================
def check_market_trend(context):
    """
    判断市场大势：
    沪深300指数在200日均线上方 → 可操作
    否则 → 清仓观望
    """
    try:
        hist = get_history(200, '1d', 'close',
                           security_list='000300.SS')
        # 单股票+字符串 → DataFrame, index=datetime, col='close'
        if hist is None or hist.empty:
            log.warning('沪深300历史数据为空')
            return False

        close_arr = hist['close'].values
        if len(close_arr) < 200:
            log.warning('沪深300历史数据不足200天')
            return False

        current_price = close_arr[-1]
        ma200 = np.mean(close_arr[-200:])
        is_above = current_price > ma200

        log.info(f'沪深300 最新价={current_price:.1f}  200MA={ma200:.1f}  '
                 f'{"✅ 均线上方" if is_above else "❌ 均线下方"}')
        return is_above

    except Exception as e:
        log.error(f'检查市场趋势失败: {e}')
        return False


# ==========================================================
#  📊 核心打分函数 — 七维度
# ==========================================================
#  📈 K线形态识别
# ==========================================================
def _detect_cup_handle(close, high, low):
    """
    检测杯柄形态 (Cup with Handle)
    欧奈尔经典形态: 左杯身→杯底→右杯身→柄→突破

    参数:
        close, high, low: numpy数组, 250日行情

    返回:
        True/False
    """
    n = len(close)
    if n < 200:
        return False

    # --- 找左杯口（过去200天内最高点，出现在前半段）---
    left_search_end = int(n * 0.55)          # 左杯口在前55%的区域
    left_rim_idx = int(np.argmax(high[:left_search_end]))
    left_rim_price = high[left_rim_idx]

    # --- 杯底（左杯口之后的最低点）---
    cup_bottom_slice = low[left_rim_idx:]
    bottom_offset = int(np.argmin(cup_bottom_slice))
    bottom_idx = left_rim_idx + bottom_offset
    bottom_price = low[bottom_idx]

    # 杯身长度 ≥ 35个交易日
    cup_length = bottom_idx - left_rim_idx
    if cup_length < 35:
        return False

    # 杯身深度 15%~40%
    cup_depth = (left_rim_price - bottom_price) / left_rim_price
    if cup_depth < 0.15 or cup_depth > 0.40:
        return False

    # --- 右杯口（杯底之后的最高点）---
    right_search = high[bottom_idx:]
    right_offset = int(np.argmax(right_search))
    right_rim_idx = bottom_idx + right_offset
    right_rim_price = high[right_rim_idx]

    # 右杯口至少恢复到左杯口80%
    recovery = right_rim_price / left_rim_price
    if recovery < 0.80:
        return False

    # --- 柄（右杯口之后的小回调）---
    handle_slice = low[right_rim_idx:]
    handle_offset = int(np.argmin(handle_slice))
    handle_low_idx = right_rim_idx + handle_offset
    handle_low_price = low[handle_low_idx]

    # 柄的回调深度 8%~15%
    handle_depth = (right_rim_price - handle_low_price) / right_rim_price
    if handle_depth < 0.08 or handle_depth > 0.15:
        return False

    # 柄的长度 ≥ 5个交易日
    handle_length = handle_low_idx - right_rim_idx
    if handle_length < 5:
        return False

    # --- 当前价在突破点附近（右杯口价格的-2%~+5%）---
    current_price = close[-1]
    breakout_pct = (current_price / right_rim_price) - 1
    if breakout_pct < -0.02 or breakout_pct > 0.05:
        return False

    return True


def _detect_flat_base(close, high, low):
    """
    检测平台突破形态 (Flat Base)
    价格窄幅横盘整理后突破

    参数:
        close, high, low: numpy数组, 250日行情

    返回:
        True/False
    """
    n = len(close)
    if n < 60:
        return False

    # 取最近60个交易日
    recent_high = high[-60:]
    recent_low = low[-60:]
    recent_close = close[-60:]

    # 平台内最高最低
    base_high = np.max(recent_high)
    base_low = np.min(recent_low)
    base_mid = (base_high + base_low) / 2

    # 振幅 < 15%
    amplitude = (base_high - base_low) / base_mid
    if amplitude > 0.15:
        return False

    # 平台长度 ≥ 15个交易日
    # （已经取了60天，意味着横盘至少15天）

    # 当前价在平台顶部10%以内（接近突破）
    current_price = recent_close[-1]
    position_in_base = (current_price - base_low) / (base_high - base_low) if base_high > base_low else 0

    return position_in_base >= 0.90


# ==========================================================
def canslim_score(context, code):
    """对单只股票计算 CANSLIM 得分（0~7分）"""
    score = 0
    result = {
        'code': code,
        'score': 0,
        'C_eps_growth': None,
        'A_roe': None,
        'N_near_high': False,
        'S_market_cap_ok': False,
        'L_rps_ok': False,
        'I_turnover_ok': False,
        'M_market_ok': False,
        'details': {}
    }

    # ===== M: 市场大势 =====
    result['M_market_ok'] = g.market_ok

    # ===== S: 流通市值适中 =====
    if hasattr(g, 'all_stock_info'):
        for item in g.all_stock_info:
            if item['code'] == code:
                mcap = item['market_cap']
                result['S_market_cap_ok'] = (g.min_market_cap <= mcap <= g.max_market_cap)
                result['details']['market_cap'] = mcap
                if result['S_market_cap_ok']:
                    score += 1
                break

    # ===== N: 接近52周新高 / 杯柄形态 / 平台突破 =====
    try:
        hist = get_history(g.rps_window, '1d', ['close', 'high', 'low'],
                           security_list=code)
        if hist is not None and not hist.empty and 'close' in hist.columns:
            close_arr = hist['close'].values
            high_arr = hist['high'].values
            low_arr = hist['low'].values

            if len(close_arr) >= g.rps_window:
                # ✅ 简单条件：接近52周新高（已有的）
                high_52w = float(np.max(close_arr))
                current_price = float(close_arr[-1])
                near_high_ratio = current_price / high_52w if high_52w > 0 else 0
                is_near_high = (near_high_ratio >= g.near_high_threshold)

                # 🔥 复杂条件：杯柄形态 or 平台突破
                is_cup = _detect_cup_handle(close_arr, high_arr, low_arr)
                is_flat = _detect_flat_base(close_arr, high_arr, low_arr)

                n_pass = is_near_high or is_cup or is_flat
                result['N_near_high'] = n_pass
                result['details']['near_high_ratio'] = round(near_high_ratio, 4)
                result['details']['chart_pattern'] = (
                    'cup_handle' if is_cup else ('flat_base' if is_flat else
                                                  ('near_high' if is_near_high else 'none'))
                )
                if n_pass:
                    score += 1
    except Exception as e:
        log.warning(f'N维度失败 {code}: {e}')

    # ===== I: 换手率适中 =====
    if hasattr(g, 'turnover_cache') and code in g.turnover_cache:
        turnover = g.turnover_cache[code]
        result['I_turnover_ok'] = (g.turnover_min <= turnover <= g.turnover_max)
        result['details']['turnover'] = turnover
        if result['I_turnover_ok']:
            score += 1

    # ===== C: 当季扣非净利润同比 ≥ 25% =====
    # ✅ 字段已确认: growth_ability.np_parent_company_cut_yoy（%数值）
    if hasattr(g, 'funda_cache') and code in g.funda_cache:
        growth = g.funda_cache[code].get('np_parent_company_cut_yoy')
        if growth is not None:
            result['C_eps_growth'] = growth
            result['details']['eps_growth'] = growth
            if growth >= 25:           # 扣非净利润同比增长 ≥ 25% 直接比较25
                score += 1

    # ===== A: ROE ≥ 17% AND 近5年平均净利润增速 ≥ 25% =====
    if hasattr(g, 'funda_cache') and code in g.funda_cache:
        roe_val = g.funda_cache[code].get('roe')
        avg_growth = g.funda_cache[code].get('avg_np_growth_5yr')
        if roe_val is not None and avg_growth is not None:
            result['A_roe'] = roe_val
            result['details']['roe'] = roe_val
            result['details']['avg_growth_5yr'] = avg_growth
            if roe_val >= 17 and avg_growth >= 25:  # 两个都要满足
                score += 1

    # ===== L: RPS ≥ 80 =====
    if hasattr(g, 'rps_dict') and code in g.rps_dict:
        rps = g.rps_dict[code]
        result['L_rps_ok'] = (rps >= g.rps_threshold)
        result['details']['rps'] = rps
        if result['L_rps_ok']:
            score += 1

    result['score'] = score
    return result


# ==========================================================
#  🔄 定期调仓（每周五 09:35）
# ==========================================================
def rebalance(context):
    """定期调仓主函数"""
    current_dt = context.blotter.current_dt

    # 检查是否是指定调仓日（每周五）
    weekday = current_dt.isoweekday()
    if weekday != g.rebalance_weekday:
        return

    log.info(f'>>> [调仓] {current_dt.strftime("%Y-%m-%d")} 周{["一","二","三","四","五","六","日"][weekday-1]}')

    # --- Step 1: 判断市场大势 M ---
    g.market_ok = check_market_trend(context)
    if not g.market_ok:
        log.info('❌ 大势偏弱，清仓观望')
        sell_all(context)
        return

    # --- Step 2: 检查股票池 ---
    if not hasattr(g, 'all_stock_codes') or not g.all_stock_codes:
        log.warning('股票池为空，跳过调仓')
        return

    # --- Step 3: 用全量池计算RPS（~3500只，准确排名） ---
    if not hasattr(g, 'rps_pool_codes') or not g.rps_pool_codes:
        log.warning('RPS全量池为空')
        return

    g.rps_dict = calc_rps_for_all(context, g.rps_pool_codes)
    if not g.rps_dict:
        log.warning('RPS数据为空，跳过调仓')
        return

    # --- Step 4: 批量获取 C (扣非净利润同比) 和 A (ROE + 年均增速) ---
    all_codes = g.all_stock_codes
    # C: np_parent_company_cut_yoy — 归母扣非净利润同比（单季）
    # A: roe ≥ 17% AND avg_np_yoy_past_five_year ≥ 25%（近5年平均净利润增速）
    c_values = {}
    a_roe_values = {}
    a_avg_growth_values = {}
    batch_sz = 200

    for i in range(0, len(all_codes), batch_sz):
        batch = all_codes[i:i+batch_sz]
        date_str = context.blotter.current_dt.strftime('%Y%m%d')
        try:
            gdf = get_fundamentals(batch, 'growth_ability',
                                   fields=['np_parent_company_cut_yoy',
                                           'avg_np_yoy_past_five_year'],
                                   date=date_str)
            if gdf is not None and not gdf.empty:
                for code in batch:
                    if code in gdf.index:
                        v_c = gdf.loc[code, 'np_parent_company_cut_yoy']
                        if not np.isnan(v_c):
                            c_values[code] = float(v_c)
                        v_avg = gdf.loc[code, 'avg_np_yoy_past_five_year']
                        if not np.isnan(v_avg):
                            a_avg_growth_values[code] = float(v_avg)
        except:
            pass
        try:
            rdf = get_fundamentals(batch, 'profit_ability',
                                   fields='roe', date=date_str)
            if rdf is not None and not rdf.empty:
                for code in batch:
                    if code in rdf.index:
                        v = rdf.loc[code, 'roe']
                        if not np.isnan(v):
                            a_roe_values[code] = float(v)
        except:
            pass

    log.info(f'获取到C(扣非同比)={len(c_values)}只, A(ROE)={len(a_roe_values)}只, '
             f'A(近5年均增速)={len(a_avg_growth_values)}只')

    # --- Step 4: 筛选 ---
    # C: 当季扣非净利润同比 ≥ 25%
    # A: ROE ≥ 17% AND 近5年平均净利润增速 ≥ 25%  （两个都要）
    # 通过 C 或 A 之一即保留
    screened = []
    for code in all_codes:
        cv = c_values.get(code)                      # 扣非净利润同比
        av = a_roe_values.get(code)                  # ROE
        avg_gv = a_avg_growth_values.get(code)       # 近5年平均净利润增速
        c_pass = (cv is not None and cv >= 25)       # C: 扣非净利润同比 ≥ 25%
        a_pass = (av is not None and av >= 17 and    # A: ROE ≥ 17%
                  avg_gv is not None and avg_gv >= 25)  # AND 年均增速 ≥ 25%
        if c_pass or a_pass:
            screened.append({
                'code': code,
                'np_parent_company_cut_yoy': cv,     # 扣非净利润同比（C）
                'roe': av,                            # ROE（A）
                'avg_np_growth_5yr': avg_gv,          # 近5年均增速（A）
                'c_pass': c_pass,
                'a_pass': a_pass,
            })

    log.info(f'基本面筛选(C≥25%或A≥17%)通过: {len(screened)}只')
    if not screened:
        log.warning('无股票通过基本面筛选，跳过调仓')
        return

    # 按 ROE 降序排（好的在前面），全部保留
    screened.sort(key=lambda x: x['roe'] if x['roe'] is not None else -999, reverse=True)
    rps_targets = [s['code'] for s in screened]

    log.info(f'全部保留{len(screened)}只算RPS和打分')

    # 缓存基本面数据供 canslim_score 使用
    g.funda_cache = {s['code']: s for s in screened}

    # --- Step 5: 建立 turnover_cache ---
    g.turnover_cache = {}
    if hasattr(g, 'all_stock_info'):
        for item in g.all_stock_info:
            g.turnover_cache[item['code']] = item['turnover_ratio']

    # --- Step 6: 逐股打分（RPS已在Step3用全量池算好）---
    scored_list = []
    for idx, code in enumerate(rps_targets):
        if code not in g.rps_dict:
            continue
        result = canslim_score(context, code)
        scored_list.append(result)
        if idx < 5:
            log.info(f'  打分#{idx} {code}: {result["score"]}分 '
                     f'C扣非同比={result["C_eps_growth"]} '
                     f'A_ROE={result["A_roe"]} '
                     f'N={result["N_near_high"]} S={result["S_market_cap_ok"]} '
                     f'L={result["L_rps_ok"]} I={result["I_turnover_ok"]} '
                     f'M={result["M_market_ok"]}')

    if not scored_list:
        log.warning('无有效打分结果')
        return

    # 统计
    dim_stats = {'C_pass': 0, 'A_pass': 0, 'N_pass': 0, 'S_pass': 0,
                 'L_pass': 0, 'I_pass': 0, 'M_pass': 0}
    for r in scored_list:
        if r.get('C_eps_growth') is not None: dim_stats['C_pass'] += 1
        if r.get('A_roe') is not None: dim_stats['A_pass'] += 1
        if r.get('N_near_high'): dim_stats['N_pass'] += 1
        if r.get('S_market_cap_ok'): dim_stats['S_pass'] += 1
        if r.get('L_rps_ok'): dim_stats['L_pass'] += 1
        if r.get('I_turnover_ok'): dim_stats['I_pass'] += 1
        if r.get('M_market_ok'): dim_stats['M_pass'] += 1
    log.info(f'维度命中统计({len(scored_list)}只): {dim_stats}')

    scores = [s['score'] for s in scored_list]
    log.info(f'得分分布: 0分={scores.count(0)} 1分={scores.count(1)} '
             f'2分={scores.count(2)} 3分={scores.count(3)} 4+分={sum(1 for s in scores if s >= 4)}')

    # --- Step 8: 排序筛选 ---
    df = pd.DataFrame(scored_list)
    df = df.sort_values('score', ascending=False)
    df = df[df['score'] >= 3]
    if 'L_rps_ok' in df.columns:
        df = df.sort_values(['score', 'L_rps_ok'], ascending=[False, False])

    top_stocks = df.head(g.top_n)
    log.info(f'≥3分的{len(df)}只，最终选{len(top_stocks)}只')

    if not top_stocks.empty:
        log.info(f'Top5:\n{top_stocks[["code","score"]].head(5).to_string()}')

    if top_stocks.empty:
        log.info('无满足条件的标的')
        return

    target_codes = top_stocks['code'].tolist()
    rebalance_portfolio(context, target_codes)


# ==========================================================
#  💹 执行调仓（等权买入）
# ==========================================================
def rebalance_portfolio(context, target_codes):
    """将当前持仓调整到目标持仓列表"""
    if not target_codes:
        return

    # 获取当前持仓
    current_pos = {}
    positions = get_positions()
    if positions:
        for code, pos in positions.items():
            if hasattr(pos, 'amount') and pos.amount > 0:
                current_pos[code] = pos.amount

    # 卖出：持仓中不在目标列表里的
    codes_to_sell = [c for c in current_pos if c not in target_codes]
    for code in codes_to_sell:
        log.info(f'卖出 {code}')
        order_target(code, 0)

    # 等权买入目标股票
    total_capital = context.portfolio.portfolio_value
    target_per_stock = total_capital / len(target_codes)

    for code in target_codes:
        if code in current_pos:
            # 已有持仓 → 调整到目标市值
            order_target_value(code, target_per_stock)
        else:
            # 新买入 → 留1%余量防滑点
            order_value(code, target_per_stock * 0.99)

    log.info(f'调仓完成，目标持仓{len(target_codes)}只，每只约{target_per_stock/1e4:.1f}万')


# ==========================================================
#  💰 全部卖出（市场弱势时）
# ==========================================================
def sell_all(context):
    """清空所有持仓"""
    positions = get_positions()
    if not positions:
        return

    sold = 0
    for code, pos in positions.items():
        if hasattr(pos, 'amount') and pos.amount > 0:
            order_target(code, 0)
            sold += 1

    log.info(f'已清空 {sold} 只持仓')


# ==========================================================
#  📝 盘后记录
# ==========================================================
def after_trading_end(context, data):
    """盘后记录持仓和收益"""
    portfolio = context.portfolio
    ret_str = f'{portfolio.returns*100:.2f}%'

    # 持仓汇总
    positions = get_positions()
    pos_list = []
    if positions:
        for code, pos in positions.items():
            if hasattr(pos, 'amount') and pos.amount > 0:
                val = pos.amount * (pos.last_sale_price if hasattr(pos, 'last_sale_price') else 0)
                pos_list.append(f'{code}:{pos.amount}股({val/1e4:.1f}万)')

    log.info(f'>>> [盘后] 总资产={portfolio.portfolio_value:.2f}  '
             f'现金={portfolio.cash:.2f}  收益={ret_str}')
    if pos_list:
        log.info(f'持仓: {", ".join(pos_list)}')
    else:
        log.info('持仓: 空仓')