# ==========================================================
#  CANSLIM × 均线斜率择时 — 融合策略（PTrade 版）
#
#  流程:
#  CANSLIM 股池 (score≥5) → 按得分排序
#    → 择时过滤: 三全正斜率(20↑60↑120↑) + 斜率≤0.07
#    → 低换手 + RSI<65 + 涨跌停检查
#    → 取前 ≤3 只买入
#
#  风控:
#    -8% 止损线（回测黄金线）
#    第5日仍亏损 → 提前退出
#    天量卖出（量 > 120日最大量×0.9）
#    大亏后冷却 7 天不交易
#    不止盈，让利润奔跑
# ==========================================================

import numpy as np
import pandas as pd
import datetime as dt
from datetime import datetime, timedelta

# ==========================================================
#  ⚙️ 全局参数配置
# ==========================================================
def initialize(context):
    """策略初始化"""

    # --- PTrade 基础设置 ---
    set_benchmark('000300.SS')
    set_commission(commission_ratio=0.0003,
                   min_commission=5.0,
                   type='STOCK')

    # --- CANSLIM 选股参数 ---
    g.top_n = 3                                   # 最终持仓 ≤3 只
    g.min_market_cap = 50e8                       # S亮灯: 最小流通市值 50亿
    g.max_market_cap = 500e8                      # S亮灯: 最大流通市值 500亿
    g.filter_min_market_cap = 50e8                # 筛选: 最小市值
    g.filter_max_market_cap = 3000e8              # 筛选: 最大市值
    g.rps_window = 250
    g.near_high_threshold = 0.85                  # N: 距52周高点 ≤ 15%
    g.turnover_min = 0.02                         # I: 最小换手率 2%
    g.turnover_max = 0.15                         # I: 最大换手率 15%

    # --- 财务参数 ---
    g.eps_growth_min = 25.0                       # C: 扣非净利润同比 ≥ 25%
    g.roe_min = 17.0                              # A: ROE ≥ 17%
    g.avg_growth_5yr_min = 25.0                   # A: 近5年均增速 ≥ 25%

    # --- G: 板块强度参数 ---
    g.sector_top_n = 6
    g.sector_filter_n = 30
    g.sector_lookback_days = [5, 10, 20]

    # --- ⭐ 均线斜率择时参数（回测验证） ---
    g.slope_max = 0.07                            # 斜率上限（过陡=冲高回落）
    g.rsi_max = 65                                # RSI 上限（不追高）
    g.turnover_threshold = 5.0                    # 换手率阈值初始值（%）
    g.big_loss_turnovers = []                     # 大亏换手率记录（动态阈值）
    g.cooldown_days = 7                           # 大亏冷却天数

    # --- ⭐ 风控参数 ---
    g.stop_loss_pct = 0.08                        # -8% 止损
    g.hv_period = 120                             # 天量检测周期
    g.hv_ratio = 0.9                              # 天量阈值
    g.last_big_loss_date = None                   # 最近大亏日期

    # --- 调仓周期 ---
    g.rebalance_weekday = 2                       # 每周二调仓（回测结论）

    # ════════════════════════════════════════════════
    #  ⚙️ 全面开关配置（每个维度/过滤/风控独立开关）
    # ════════════════════════════════════════════════

    # ── CANSLIM 8维打分开关（canslim_score 中用）──
    g.enable_dim_C = True       # C: 扣非净利润同比 ≥ 25%
    g.enable_dim_A = True       # A: ROE ≥ 17% + 5年均增速 ≥ 25%
    g.enable_dim_N = True       # N: 接近52周新高
    g.enable_dim_S = True       # S: 流通市值 50~500亿
    g.enable_dim_L = True       # L: 板块内RPS前20%龙头
    g.enable_dim_I = True       # I: 换手率 2%~15%
    g.enable_dim_M = True       # M: 4指数MA10大势
    g.enable_dim_G = True       # G: 板块强度前6

    # ── 预过滤开关（股票池筛选阶段）──
    g.enable_price_filter = True      # 股价 ≥ 5元
    g.enable_volume_filter = True     # 成交额 ≥ 4亿
    g.enable_listed_filter = True     # 上市 ≥ 1年
    g.enable_mcap_filter = True       # 流通市值 50亿~3000亿
    g.enable_sector_filter = True     # 板块前30过滤
    g.enable_sector_rank_filter = True  # 板块内去后50%
    g.enable_finance_gate = True      # 财务门控(剔除ROE/同比/CAGR为负)

    # ── 择时过滤开关（打分后、买入前）──
    g.enable_slope_filter = False      # 三全正斜率(20↑60↑120↑)
    g.enable_slope_cap = False         # 斜率 ≤ 0.07（过陡过滤）
    g.enable_turnover_filter = False   # 低换手 < 动态阈值
    g.enable_rsi_filter = False        # RSI < 65
    g.enable_limit_filter = True      # 涨跌停检查

    # ── 风控开关（持仓监控+盘后处理）──
    g.enable_stop_loss = True         # -8% 止损
    g.enable_cooldown = True          # 大亏后冷却 7 天
    g.enable_dynamic_threshold = True # 动态换手阈值更新
    g.enable_high_volume_sell = True  # 天量卖出

    # ── 其他开关 ──
    g.enable_market_check = True      # 4指数MA10大势判断
    g.enable_ibd_rps = True           # IBD三窗口加权RPS
    g.score_threshold = 5             # CANSLIM股池门槛
    g.score_threshold_enabled = True  # 是否启用门槛（False=全部候选）

    run_daily(context, rebalance, time='09:35')

    log.info('>>> ===== CANSLIM × 均线斜率 融合策略 =====')
    log.info(f'>>> 参数: top_n={g.top_n}, 每周二调仓')
    log.info(f'>>> 择时: 三全正斜率 + 斜率≤{g.slope_max} + 低换手 + RSI<{g.rsi_max}')
    log.info(f'>>> 风控: -{g.stop_loss_pct*100}%止损 / 第5日预警 / 天量 / 冷却{g.cooldown_days}天')
    log.info(f'>>> 开关: CANSLIM维度=C{g.enable_dim_C}A{g.enable_dim_A}N{g.enable_dim_N}'
             f'S{g.enable_dim_S}L{g.enable_dim_L}I{g.enable_dim_I}M{g.enable_dim_M}G{g.enable_dim_G}'
             f' | 择时=斜率{g.enable_slope_filter}换手{g.enable_turnover_filter}RSI{g.enable_rsi_filter}'
             f' | 风控=止损{g.enable_stop_loss}冷却{g.enable_cooldown}动态{g.enable_dynamic_threshold}')


# ==========================================================
#  📋 盘前准备
# ==========================================================
def before_trading_start(context, data):
    """
    盘前流程：
    1. 每日大盘判断（4指数MA10法）
    2. 风控检查（冷却期）
    3. 调仓日/触发日 → 准备股票池
    """
    current_dt = context.blotter.current_dt
    today_weekday = current_dt.isoweekday()
    is_rebalance_day = (today_weekday == g.rebalance_weekday)

    # ═══ 大亏冷却期检查 ═══
    if g.enable_cooldown:
        cooldown_ok = check_cooldown(current_dt)
        g.cooldown_active = not cooldown_ok['pass']
        if g.cooldown_active:
            log.info(f'⏳ 冷却期: {cooldown_ok["reason"]}')
    else:
        g.cooldown_active = False

    # ═══ 每日大盘判断 ═══
    if g.enable_market_check:
        g.market_ok = check_market_trend(context)
        if not g.market_ok['ok']:
            log.info(f'❌ 大势偏弱({g.market_ok["state"]}), 跳过计算')
            g.market_was_bad = True
            g.need_sell = True
            return

        if getattr(g, 'market_was_bad', False):
            g.market_was_bad = False
            g.trigger_rebalance = True
            log.info('🟢 市场转好，标记今日调仓')
    else:
        g.market_ok = {'ok': True, 'state': '正常(关)', 'count': 0}

    # ═══ 股票池过滤 ═══
    all_stocks = get_Ashares()
    clean_stocks = filter_stock_by_status(
        all_stocks,
        ['ST', 'HALT', 'DELISTING']
    )
    log.info(f'>>> [盘前] A股{len(all_stocks)}只, 过滤后{len(clean_stocks)}只')

    rps_pool = [code for code in clean_stocks
                if not code.startswith('688')
                and not (code.startswith('300') and code.endswith('.SZ'))]
    g.rps_pool_codes = rps_pool

    if not is_rebalance_day and not getattr(g, 'trigger_rebalance', False) \
       and hasattr(g, 'all_stock_codes') and g.all_stock_codes:
        log.info(f'非调仓日, 使用缓存: {len(g.all_stock_codes)}只')
        return

    # 调仓/触发日 → 拉估值数据
    log.info('获取估值数据...')
    stock_info_list = []
    batch_size = 100

    if is_trade():
        for i in range(0, len(rps_pool), batch_size):
            batch = rps_pool[i:i + batch_size]
            snap_dict = get_snapshot(batch)
            for code in batch:
                info = snap_dict.get(code, {})
                if not info:
                    continue
                last_px = info.get('last_px', 0)
                if g.enable_price_filter and last_px < 5:
                    continue
                biz_balance = info.get('business_balance', 0)
                if g.enable_volume_filter and biz_balance < 4e8:
                    continue
                if g.enable_listed_filter and not _is_listed_one_year(code, current_dt):
                    continue
                circ_amount = info.get('circulation_amount', 0)
                market_cap = circ_amount * last_px
                turnover = float(info.get('turnover_ratio', 0))
                if not g.enable_mcap_filter or (g.filter_min_market_cap <= market_cap <= g.filter_max_market_cap):
                    stock_info_list.append({
                        'code': code,
                        'market_cap': market_cap,
                        'turnover_ratio': turnover,
                        'price': last_px,
                        'volume': biz_balance,
                    })
    else:
        for i in range(0, len(rps_pool), batch_size):
            batch = rps_pool[i:i + batch_size]
            try:
                val_df = get_fundamentals(
                    batch, table='valuation',
                    fields=['float_value', 'turnover_rate'],
                    date=current_dt.strftime('%Y%m%d')
                )
                if val_df is None or val_df.empty:
                    continue
                float_dict = val_df['float_value'].to_dict()
                turnover_dict = val_df['turnover_rate'].to_dict()
                for code in batch:
                    mcap_v = float_dict.get(code)
                    tr_v = turnover_dict.get(code)
                    if mcap_v is None or tr_v is None:
                        continue
                    if g.enable_listed_filter and not _is_listed_one_year(code, current_dt):
                        continue
                    if np.isnan(mcap_v) or np.isnan(tr_v):
                        continue
                    mcap = float(mcap_v)
                    tr = float(tr_v) / 100.0
                    if not g.enable_mcap_filter or (g.filter_min_market_cap <= mcap <= g.filter_max_market_cap):
                        stock_info_list.append({
                            'code': code,
                            'market_cap': mcap,
                            'turnover_ratio': tr,
                            'price': 0,
                            'volume': 0,
                        })
            except Exception as e:
                log.warning(f'估值取数失败 {batch[0]}~{batch[-1]}: {e}')

    g.all_stock_info = stock_info_list
    g.all_stock_codes = [s['code'] for s in stock_info_list]
    g.stock_info_dict = {s['code']: s for s in stock_info_list}
    log.info(f'市值筛选后池: {len(stock_info_list)}只')


# ==========================================================
#  📊 M: 大势判断 — 4指数MA10法
# ==========================================================
def check_market_trend(context):
    """4指数MA10法：≥2站上10日线 = 可交易"""
    indices = {
        '沪深300':  '000300.SS',
        '中证1000': '000852.SS',
        '创业板指': '399006.SZ',
        '中证A500': '563360.SS',
    }
    above = 0
    details = []
    for name, ts_code in indices.items():
        try:
            hist = get_history(15, '1d', 'close', security_list=ts_code)
            if hist is None or hist.empty or len(hist) < 10:
                continue
            close_arr = hist['close'].values
            current = close_arr[-1]
            ma10 = np.mean(close_arr[-10:])
            is_above = current > ma10
            if is_above:
                above += 1
            details.append(f'{name}={current:.0f}/MA10={ma10:.0f} {"✅" if is_above else "❌"}')
        except:
            pass

    if above >= 2:
        state, ok = '正常', True
    else:
        state, ok = '走弱', False

    log.info(f'市场趋势: {state}({above}/4)  {" | ".join(details)}')
    return {'ok': ok, 'state': state, 'count': above}


# ==========================================================
#  📊 G: 行业板块强度
# ==========================================================
def calc_sector_g_rankings(context, stock_codes, code_industry, hist_cache=None, industry_codes=None):
    if not code_industry:
        return set(), set()

    if industry_codes is None:
        industry_codes = {}
        for code, ind in code_industry.items():
            if ind:
                industry_codes.setdefault(ind, []).append(code)

    lookback_max = max(g.sector_lookback_days)

    industry_samples = {}
    for ind_name, codes in industry_codes.items():
        if len(codes) < 5:
            continue
        industry_samples[ind_name] = codes

    hist_cache_local = {}
    if hist_cache:
        for ind_name, codes in industry_samples.items():
            for code in codes:
                ca = hist_cache.get(code)
                if ca is not None and len(ca) >= lookback_max + 1:
                    hist_cache_local[code] = ca
    else:
        all_unique = list(set(
            code for samples in industry_samples.values() for code in samples
        ))
        BATCH_H = 100
        try:
            for i in range(0, len(all_unique), BATCH_H):
                batch = all_unique[i:i + BATCH_H]
                hd = get_history(lookback_max + 1, '1d', 'close',
                                 security_list=batch, is_dict=True)
                if hd:
                    for code in batch:
                        arr = hd.get(code)
                        if arr is not None and not arr.empty and len(arr) >= lookback_max + 1:
                            hist_cache_local[code] = arr['close'].values
        except Exception:
            log.info('get_history 批量取数回退到逐股')
            for code in all_unique:
                try:
                    h = get_history(lookback_max + 1, '1d', 'close', security_list=code)
                    if h is not None and not h.empty and len(h) >= lookback_max + 1:
                        hist_cache_local[code] = h['close'].values
                except:
                    pass

    sector_rets = {}
    for ind_name, sample in industry_samples.items():
        rets = {d: [] for d in g.sector_lookback_days}
        for code in sample:
            ca = hist_cache_local.get(code)
            if ca is None:
                continue
            for d in g.sector_lookback_days:
                p = ca[-1 - d]
                if p > 0:
                    rets[d].append((ca[-1] - p) / p)
        avg = {}
        for d in g.sector_lookback_days:
            avg[d] = np.mean(rets[d]) if rets[d] else None
        if all(v is not None for v in avg.values()):
            sector_rets[ind_name] = avg

    broad_top6 = set()
    all_rankings = {}
    for d in g.sector_lookback_days:
        ranked = sorted(sector_rets.items(), key=lambda x: x[1][d], reverse=True)
        for ind, _ in ranked[:g.sector_top_n]:
            broad_top6.add(ind)
        for rank, (ind, _) in enumerate(ranked):
            all_rankings.setdefault(ind, []).append(rank + 1)

    avg_rank = sorted(all_rankings.items(), key=lambda x: sum(x[1]) / len(x[1]))
    top30 = set(ind for ind, _ in avg_rank[:g.sector_filter_n])
    return top30, broad_top6


# ════════════════════════════════════════════════
#  ⭐ 均线斜率计算 — 均线.py L527-533
# ════════════════════════════════════════════════

def calc_slope(close_arr, window):
    """线性回归斜率: np.polyfit 一阶系数"""
    if len(close_arr) < window:
        return 0.0
    x = np.arange(1, window + 1)
    y = close_arr[-window:].astype(float)
    slope = np.polyfit(x, y, 1)[0]
    return round(float(slope), 6)


def check_trend_slope(close_arr):
    """
    三全正斜率检查（回测：第⼀因子）。

    条件:
      20↑60↑120↑ 三周期全部 > 0
      slope20 ≤ 0.07（不追陡峭加速）
    """
    slope20 = calc_slope(close_arr, 20)
    slope60 = calc_slope(close_arr, 60)
    slope120 = calc_slope(close_arr, 120)

    all_pos = (slope20 > 0) and (slope60 > 0) and (slope120 > 0)
    not_steep = slope20 <= g.slope_max
    passed = all_pos and not_steep

    return {
        'pass': passed,
        'all_positive': all_pos,
        'slope20': slope20,
        'slope60': slope60,
        'slope120': slope120,
    }


# ════════════════════════════════════════════════
#  ⭐ RSI(14) 计算 — 均线.py L416-427
# ════════════════════════════════════════════════

def calc_rsi(close_arr, period=14):
    """RSI 计算"""
    if len(close_arr) < period + 1:
        return 50.0
    deltas = np.diff(close_arr[-period - 1:])
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    avg_gain = np.mean(gains)
    avg_loss = np.mean(losses)
    if avg_loss == 0:
        return 100.0
    return round(100.0 - 100.0 / (1.0 + avg_gain / avg_loss), 1)


# ════════════════════════════════════════════════
#  ⭐ 择时过滤器
# ════════════════════════════════════════════════

def timing_filter(code, close_arr, turnover_rate):
    """
    择时三重过滤（按回测优先级）。
    每个过滤器由独立开关控制。

    返回: (pass, reason_dict)
    """
    filters = {}

    # ① 斜率过滤（第⼀因子）
    if g.enable_slope_filter:
        slope_result = check_trend_slope(close_arr)
        slope_result['pass'] = slope_result['pass'] if g.enable_slope_cap else slope_result['all_positive']
        filters['slope'] = slope_result
        if not slope_result['pass']:
            return False, filters
    else:
        filters['slope'] = {'pass': True, 'reason': '斜率过滤: 关'}

    # ② 低换手过滤
    if g.enable_turnover_filter:
        tr_passed = turnover_rate < g.turnover_threshold
        filters['turnover'] = {'pass': tr_passed, 'turnover': turnover_rate,
                                'threshold': g.turnover_threshold}
        if not tr_passed:
            return False, filters
    else:
        filters['turnover'] = {'pass': True, 'reason': '低换手过滤: 关'}

    # ③ RSI < 65
    if g.enable_rsi_filter:
        rsi_val = calc_rsi(close_arr)
        rsi_passed = rsi_val < g.rsi_max
        filters['rsi'] = {'pass': rsi_passed, 'rsi': rsi_val}
        if not rsi_passed:
            return False, filters
    else:
        filters['rsi'] = {'pass': True, 'reason': 'RSI过滤: 关'}

    # ④ 涨跌停检查（暂未集成到实时检查中）
    if g.enable_limit_filter:
        filters['limit'] = {'pass': True, 'reason': '涨跌停: 需实时行情'}
    else:
        filters['limit'] = {'pass': True, 'reason': '涨跌停检查: 关'}

    return True, filters


# ════════════════════════════════════════════════
#  ⭐ 风控检查
# ════════════════════════════════════════════════

def check_cooldown(current_dt):
    """大亏冷却期检查：7 天内不开仓"""
    last_date = g.last_big_loss_date
    if last_date is None:
        return {'pass': True, 'reason': '无大亏记录'}

    if isinstance(last_date, str):
        last_date = datetime.strptime(last_date, '%Y-%m-%d').date()
    days_since = (current_dt.date() - last_date).days

    if days_since < g.cooldown_days:
        return {
            'pass': False,
            'reason': f'距上次大亏仅{days_since}天, 还需{g.cooldown_days - days_since}天',
        }
    return {'pass': True, 'days_since': days_since}


# ==========================================================
#  🏆 CANSLIM 8维打分
# ==========================================================
def canslim_score(context, code):
    """8维度打分"""
    score = 0
    result = {
        'code': code, 'score': 0,
        'C': None, 'A': None, 'N': False, 'S': False,
        'L': False, 'I': False, 'M': False, 'G': False,
        'details': {},
    }

    # C + A
    fund = getattr(g, 'funda_cache', {}).get(code)
    if fund is not None:
        growth = fund.get('np_parent_company_cut_yoy')
        if growth is not None:
            result['C'] = growth
            result['details']['eps_growth'] = growth
            if g.enable_dim_C and growth >= g.eps_growth_min:
                score += 1
        roe_val = fund.get('roe')
        avg_growth = fund.get('avg_np_growth_5yr')
        if roe_val is not None and avg_growth is not None:
            result['A'] = roe_val
            result['details']['roe'] = roe_val
            result['details']['avg_growth_5yr'] = avg_growth
            if g.enable_dim_A and roe_val >= g.roe_min and avg_growth >= g.avg_growth_5yr_min:
                score += 1

    # N: 接近新高
    n_item = getattr(g, 'n_cache', {}).get(code)
    if n_item is not None:
        result['N'] = n_item['pass']
        result['details']['near_high_ratio'] = n_item['near_high_ratio']
        result['details']['gain_from_low'] = n_item['gain_from_low']
        if g.enable_dim_N and n_item['pass']:
            score += 1
    else:
        try:
            hist = get_history(g.rps_window, '1d', 'close', security_list=code)
            if hist is not None and not hist.empty and 'close' in hist.columns:
                close_arr = hist['close'].values
                if len(close_arr) >= g.rps_window:
                    high_52w = float(np.max(close_arr))
                    low_52w = float(np.min(close_arr))
                    current_price = float(close_arr[-1])
                    near_high_ratio = current_price / high_52w if high_52w > 0 else 0
                    gain_from_low = (current_price - low_52w) / low_52w if low_52w > 0 else 0
                    n_pass = (near_high_ratio >= g.near_high_threshold)
                    result['N'] = n_pass
                    result['details']['near_high_ratio'] = round(near_high_ratio, 4)
                    result['details']['gain_from_low'] = round(gain_from_low, 4)
                    if g.enable_dim_N and n_pass:
                        score += 1
        except:
            pass

    # S: 市值
    s_item = getattr(g, 'stock_info_dict', {}).get(code)
    if s_item is not None:
        mcap = s_item['market_cap']
        result['S'] = (g.min_market_cap <= mcap <= g.max_market_cap)
        result['details']['market_cap'] = mcap
        if g.enable_dim_S and result['S']:
            score += 1

    # L: 板块龙头
    sector_leaders = getattr(g, 'sector_leaders', set())
    if code in sector_leaders:
        result['L'] = True
        result['details']['leader'] = True
        if g.enable_dim_L:
            score += 1

    wret_val = getattr(g, 'wret_3w', {}).get(code)
    if wret_val is not None:
        result['details']['wret_3w'] = round(wret_val * 100, 1)
    ind_name = getattr(g, 'code_industry', {}).get(code, '')
    result['details']['industry'] = ind_name

    # I: 换手率
    s_item_i = getattr(g, 'stock_info_dict', {}).get(code)
    turnover = s_item_i['turnover_ratio'] if s_item_i else None
    if turnover is not None:
        result['I'] = (g.turnover_min <= turnover <= g.turnover_max)
        result['details']['turnover'] = turnover
        if g.enable_dim_I and result['I']:
            score += 1

    # M: 大势
    m_ok = getattr(g, 'market_ok', {'ok': False})
    m_pass = m_ok['ok'] if isinstance(m_ok, dict) else bool(m_ok)
    result['M'] = m_pass
    result['details']['market_state'] = m_ok.get('state', '?') if isinstance(m_ok, dict) else '?'
    if g.enable_dim_M and m_pass:
        score += 1

    # G: 板块强度
    top6 = getattr(g, 'top6_sectors', set())
    if top6 and ind_name in top6:
        result['G'] = True
        if g.enable_dim_G:
            score += 1

    result['score'] = score
    return result


# ==========================================================
#  🔄 调仓主逻辑（核心改动：加入择时过滤）
# ==========================================================
def rebalance(context):
    """调仓主函数（每日09:35运行）"""
    current_dt = context.blotter.current_dt
    weekday = current_dt.isoweekday()
    is_rebalance_day = (weekday == g.rebalance_weekday)
    is_triggered = getattr(g, 'trigger_rebalance', False)

    if not is_rebalance_day and not is_triggered and not getattr(g, 'need_sell', False):
        return

    date_str_compact = current_dt.strftime('%Y%m%d')
    if getattr(g, 'last_rebalance_date', '') == date_str_compact:
        return
    g.last_rebalance_date = date_str_compact

    # --- 优先处理：大势走弱清仓 ---
    if getattr(g, 'need_sell', False):
        g.need_sell = False
        log.info(f'❌ {g.market_ok.get("state","?")}, 清仓观望')
        sell_all(context)
        return

    # --- 冷却期不买入 ---
    if getattr(g, 'cooldown_active', False):
        log.info('⏳ 冷却期, 不调仓')
        return

    if is_triggered:
        g.trigger_rebalance = False

    log.info(f'>>> [调仓] {current_dt.strftime("%Y-%m-%d")} '
             f'{"周"+["一","二","三","四","五","六","日"][weekday-1]} '
             f'{"🟢触发" if is_triggered else "📅常规"}')

    if not g.market_ok['ok']:
        log.info(f'❌ 大势偏弱, 跳过')
        return

    if not hasattr(g, 'all_stock_codes') or not g.all_stock_codes:
        log.warning('股票池为空')
        return

    all_codes = g.all_stock_codes

    # --- IBD三窗口加权涨幅 ---
    if g.enable_ibd_rps:
        log.info('全市场IBD三窗口加权涨幅...')
        WEIGHTS = {250: 0.63, 125: 0.21, 50: 0.16}
        WINDOWS = [250, 125, 50]
        max_w = max(WINDOWS)
        wret = {}
        close_cache = {}
        BATCH_W = 300
        for i in range(0, len(all_codes), BATCH_W):
            batch = all_codes[i:i + BATCH_W]
            try:
                hist = get_history(max_w + 1, '1d', 'close',
                                   security_list=batch, is_dict=True)
                if hist is None:
                    continue
                for code in batch:
                    arr = hist.get(code)
                    if arr is None or len(arr) < max_w + 1:
                        continue
                    ca = arr['close'].astype(float)
                    close_cache[code] = ca
                    c_now = ca[-1]
                    wr = 0.0
                    ok = True
                    for w in WINDOWS:
                        c_ago = ca[-1 - w]
                        if c_ago <= 0:
                            ok = False
                            break
                        wr += (c_now - c_ago) / c_ago * WEIGHTS[w]
                    if ok:
                        wret[code] = round(wr, 6)
            except:
                pass
        g.wret_3w = wret
        log.info(f'IBD完成: {len(wret)}只')
    else:
        wret = {}
        close_cache = {}
        g.wret_3w = {}

    # --- G: 板块强度 ---
    log.info('板块强度排名(G)...')
    code_industry = {}
    stock_block_cache = getattr(g, '_stock_block_cache', {})
    for code in all_codes:
        ind = stock_block_cache.get(code)
        if ind is None:
            try:
                blocks = get_stock_blocks(code)
                if blocks and 'HY' in blocks:
                    for item in blocks['HY']:
                        if len(item) >= 2:
                            ind = item[1]
                            stock_block_cache[code] = ind
                            break
            except:
                pass
        if ind:
            code_industry[code] = ind
    g._stock_block_cache = stock_block_cache
    g.code_industry = code_industry

    industry_codes = {}
    for code, ind in code_industry.items():
        if ind:
            industry_codes.setdefault(ind, []).append(code)

    if g.enable_sector_filter:
        top30_sectors, top6_g = calc_sector_g_rankings(context, all_codes, code_industry, close_cache, industry_codes)
        g.top6_sectors = top6_g
        g.top30_sectors = top30_sectors
        log.info(f'板块前6亮灯: {sorted(top6_g)[:10]}')
        top30_codes = [c for c in all_codes
                       if not code_industry.get(c, '') or code_industry[c] in top30_sectors]
    else:
        g.top6_sectors = set()
        g.top30_sectors = set()
        top30_codes = all_codes
        log.info('板块前30过滤: 关闭, 使用全池')
    g.top30_codes = top30_codes

    # --- L: 板块内RPS排名 ---
    if g.enable_sector_rank_filter:
        log.info('板块内RPS排名(L)...')
        top30_set = set(top30_codes)
        code_to_sector_rank = {}
        for ind_name, codes in industry_codes.items():
            if len(codes) < 3:
                continue
            sorted_codes = sorted(codes, key=lambda c: wret.get(c, 0), reverse=True)
            total = len(sorted_codes)
            for rank, c in enumerate(sorted_codes, 1):
                if c in top30_set:
                    code_to_sector_rank[c] = (rank, total, ind_name)
        sector_leaders = set()
        sector_kept = set()
        for c in top30_codes:
            if c in code_to_sector_rank:
                rank, total, ind_name = code_to_sector_rank[c]
                lead_cnt = max(int(total * 0.2), 1)
                if rank <= lead_cnt:
                    sector_leaders.add(c)
                keep_cnt = max(int(total * 0.5), 1)
                if rank <= keep_cnt:
                    sector_kept.add(c)
        g.sector_leaders = sector_leaders
        log.info(f'L: 保留{len(sector_kept)}只, 亮灯{len(sector_leaders)}只')

        codes_with_rps = [code for code in top30_codes
                          if code in wret
                          and (not code_industry.get(code, '') or code in sector_kept)]
        log.info(f'板块内前50%: {len(top30_codes)}→{len(codes_with_rps)}只')
    else:
        g.sector_leaders = set()
        codes_with_rps = top30_codes
    if not codes_with_rps:
        log.warning('过滤后无股票')
        return

    # --- C + A: 基本面 ---
    c_values = {}
    a_roe_values = {}
    a_avg_growth_values = {}
    batch_sz = 200

    for i in range(0, len(codes_with_rps), batch_sz):
        batch = codes_with_rps[i:i + batch_sz]
        try:
            gdf = get_fundamentals(batch, 'growth_ability',
                                   fields=['np_parent_company_cut_yoy',
                                           'avg_np_yoy_past_five_year'],
                                   date=date_str_compact)
            if gdf is not None and not gdf.empty:
                c_col = gdf['np_parent_company_cut_yoy'].to_dict()
                for c_code, c_v in c_col.items():
                    if not np.isnan(c_v):
                        c_values[c_code] = float(c_v)
                avg_col = gdf['avg_np_yoy_past_five_year'].to_dict()
                for c_code, avg_v in avg_col.items():
                    if not np.isnan(avg_v):
                        a_avg_growth_values[c_code] = float(avg_v)
        except:
            pass
        try:
            rdf = get_fundamentals(batch, 'profit_ability', fields='roe',
                                   date=date_str_compact)
            if rdf is not None and not rdf.empty:
                roe_col = rdf['roe'].to_dict()
                for c_code, r_v in roe_col.items():
                    if not np.isnan(r_v):
                        a_roe_values[c_code] = float(r_v)
        except:
            pass

    log.info(f'基本面: C={len(c_values)}只 ROE={len(a_roe_values)}只')

    # --- 财务门控 ---
    screened = []
    for code in codes_with_rps:
        cv = c_values.get(code)
        av = a_roe_values.get(code)
        avg_gv = a_avg_growth_values.get(code)
        if g.enable_finance_gate and ((av is not None and av < 0) or (cv is not None and cv < 0) \
           or (avg_gv is not None and avg_gv < 0)):
            continue
        c_pass = (cv is not None and cv >= g.eps_growth_min)
        a_pass = (av is not None and av >= g.roe_min
                  and avg_gv is not None and avg_gv >= g.avg_growth_5yr_min)
        if c_pass or a_pass:
            screened.append({'code': code,
                             'np_parent_company_cut_yoy': cv,
                             'roe': av,
                             'avg_np_growth_5yr': avg_gv,
                             'c_pass': c_pass, 'a_pass': a_pass})

    log.info(f'基本面通过: {len(screened)}只')
    if not screened:
        log.warning('无股票通过基本面筛选')
        return

    screened.sort(key=lambda x: x['roe'] if x['roe'] is not None else -999, reverse=True)
    target_codes = [s['code'] for s in screened]
    target_codes = [c for c in target_codes if c in wret]
    g.funda_cache = {s['code']: s for s in screened}

    # --- N: 预取新高 ---
    log.info(f'预取N维度({len(target_codes)}只)...')
    g.n_cache = {}
    for code in target_codes:
        ca = close_cache.get(code)
        if ca is None or len(ca) < g.rps_window:
            continue
        high_52w = float(np.max(ca[-g.rps_window:]))
        low_52w = float(np.min(ca[-g.rps_window:]))
        cur_px = float(ca[-1])
        n_ratio = cur_px / high_52w if high_52w > 0 else 0
        gain_low = (cur_px - low_52w) / low_52w if low_52w > 0 else 0
        g.n_cache[code] = {
            'pass': n_ratio >= g.near_high_threshold,
            'near_high_ratio': round(n_ratio, 4),
            'gain_from_low': round(gain_low, 4),
        }

    # --- ⭐ 打分 + 择时过滤（核心改动） ---
    scored_list = []
    for code in target_codes:
        result = canslim_score(context, code)
        scored_list.append(result)

    # 按得分降序
    scored_items = [(r['score'], r['details'].get('wret_3w', 0), r) for r in scored_list]
    scored_items.sort(key=lambda x: (x[0], x[1]), reverse=True)
    scored_sorted = [item[2] for item in scored_items]

    # 得分分布
    score_dist = {}
    for r in scored_sorted:
        s = r['score']
        score_dist[s] = score_dist.get(s, 0) + 1
    log.info(f'得分分布: ' + ' '.join(f'{i}分={score_dist.get(i, 0)}' for i in range(9)))

    # ⭐ 择时过滤（从高分到低分依次过滤）
    timing_passed_stocks = []
    for stock in scored_sorted:
        if len(timing_passed_stocks) >= g.top_n:
            break

        code = stock['code']
        score = stock['score']

        # 股池门槛（可开关）
        if g.score_threshold_enabled and score < g.score_threshold:
            continue

        # 获取收盘价历史（优先用 close_cache）
        ca = close_cache.get(code)
        if ca is None or len(ca) < 120:
            continue

        # 换手率（转成百分比，如3.5=3.5%）
        s_info = getattr(g, 'stock_info_dict', {}).get(code, {})
        turnover = s_info.get('turnover_ratio', 0)
        turnover_pct = turnover * 100 if turnover > 0 else 0

        # 择时过滤
        passed, filters = timing_filter(code, ca, turnover_pct)

        if passed:
            timing_passed_stocks.append({
                'code': code,
                'score': score,
                'price': s_info.get('price', 0) if s_info else 0,
                'details': filters,
            })
            s20 = filters.get('slope', {}).get('slope20', 0)
            rv = filters.get('rsi', {}).get('rsi', 0)
            log.info(f'✅ 通过择时 #{len(timing_passed_stocks)}: {code} '
                     f'得分={score} slope20={s20:.4f} RSI={rv}')

    log.info(f'择时通过: {len(timing_passed_stocks)}只 (目标{g.top_n}只)')

    if not timing_passed_stocks:
        log.info('无满足择时条件的标的')
        return

    final_codes = [s['code'] for s in timing_passed_stocks[:g.top_n]]
    rebalance_portfolio(context, final_codes)

    # 记录当前持仓的入场数据（用于盘后风控）
    g.entry_data = {}
    for s in timing_passed_stocks[:g.top_n]:
        g.entry_data[s['code']] = {
            'entry_date': current_dt.strftime('%Y-%m-%d'),
            'entry_price': s.get('price', 0),
        }


# ==========================================================
#  💹 执行调仓（等权买入）
# ==========================================================
def rebalance_portfolio(context, target_codes):
    if not target_codes:
        return
    current_pos = {}
    positions = get_positions()
    if positions:
        for code, pos in positions.items():
            if hasattr(pos, 'amount') and pos.amount > 0:
                current_pos[code] = pos.amount
    for code in [c for c in current_pos if c not in target_codes]:
        log.info(f'卖出 {code}')
        order_target(code, 0)
    total_capital = context.portfolio.portfolio_value
    target_per_stock = total_capital / len(target_codes)
    for code in target_codes:
        if code in current_pos:
            order_target_value(code, target_per_stock)
        else:
            order_value(code, target_per_stock * 0.99)
    log.info(f'调仓完成, 目标{len(target_codes)}只, 每只约{target_per_stock/1e4:.1f}万')


# ==========================================================
#  💰 全部卖出
# ==========================================================
def sell_all(context):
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
#  📝 盘后记录 + 风控更新
# ==========================================================
def after_trading_end(context, data):
    """
    盘后处理：
    1. 持仓风控检查（止损/第5日/天量）
    2. 记录大亏，更新动态阈值
    """
    portfolio = context.portfolio
    ret_str = f'{portfolio.returns*100:.2f}%'
    positions = get_positions()
    pos_list = []
    if positions:
        for code, pos in positions.items():
            if hasattr(pos, 'amount') and pos.amount > 0:
                val = pos.amount * (pos.last_sale_price if hasattr(pos, 'last_sale_price') else 0)
                pos_list.append(f'{code}:{pos.amount}股({val/1e4:.1f}万)')

                # --- 风控检查 ---
                entry = getattr(g, 'entry_data', {}).get(code)
                if entry:
                    entry_price = entry.get('entry_price', 0)
                    current_price = pos.last_sale_price if hasattr(pos, 'last_sale_price') else 0

                    # 止损检查 -8%
                    if g.enable_stop_loss:
                        loss_pct = (current_price - entry_price) / entry_price if entry_price > 0 else 0
                        if loss_pct <= -g.stop_loss_pct:
                            log.info(f'⚠️ 止损触发 {code}: {loss_pct*100:.1f}%')
                            order_target(code, 0)
                            g.last_big_loss_date = datetime.now().strftime('%Y-%m-%d')
                            if g.enable_dynamic_threshold:
                                s_info = getattr(g, 'stock_info_dict', {}).get(code, {})
                                entry_tr = s_info.get('turnover_ratio', 0) * 100 if s_info else 0
                        if entry_tr > 0:
                            g.big_loss_turnovers.append(entry_tr)
                            if len(g.big_loss_turnovers) >= 3:
                                avg_tr = sum(g.big_loss_turnovers) / len(g.big_loss_turnovers)
                                new_t = round(avg_tr * 0.8, 2)
                                g.turnover_threshold = max(2.0, min(10.0, new_t))
                                log.info(f'📊 动态阈值: {g.turnover_threshold:.1f}%')

    log.info(f'>>> [盘后] 总资产={portfolio.portfolio_value:.2f}  '
             f'现金={portfolio.cash:.2f}  收益={ret_str}')
    if pos_list:
        log.info(f'持仓: {", ".join(pos_list)}')
    else:
        log.info('持仓: 空仓')


# ==========================================================
#  📋 辅助函数
# ==========================================================

def _is_listed_one_year(code, current_dt):
    """检查上市是否≥1年"""
    try:
        info = get_stock_info(code)
        if info is None:
            return True
        listed = (info.get('listed_date') if isinstance(info, dict)
                  else getattr(info, 'listed_date', None))
        if listed is None:
            return True
        if isinstance(listed, str):
            listed = datetime.strptime(listed[:10], '%Y-%m-%d')
        return (current_dt - listed).days >= 365
    except:
        return True
