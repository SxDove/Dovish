# ==========================================================
#  CANSLIM 选股策略 — PTrade 版  （极致性能优化版）
#  来源：威廉·欧奈尔 CANSLIM 系统
#  说明：八维度打分，综合筛选强势股
#  顺序：C → A → N → S → L → I → M → G
#
#  📖 八维度详解
#  ─────────────────────────────────────────────
#  C  盈利增速    最近单季扣非净利润同比增长 ≥ 25%
#                 （排除一次性收益干扰）
#  A  长期价值    净资产收益率 ROE ≥ 17%
#                 且 近5年平均净利润增速 ≥ 25%
#  N  形态突破    接近52周新高（当前价/250日最高价 ≥ 85%）
#  S  流通市值    流通市值 50~500 亿元
#                 （S灯亮范围，筛选用 50~3000 亿）
#  L  板块龙头    板块内RPS前50%过滤，前20%亮灯
#  I  机构关注    日换手率 2%~15%（机构关注度代理指标）
#  G  板块强度    所属行业在5/10/20日板块涨幅均排名前6
#                 （资金往这个行业流）
#  M  市场大势    4指数MA10法：沪深300/中证1000/创业板指/
#                 上证指数中 ≥ 2 个站上10日均线则大势正常
#  ─────────────────────────────────────────────
#  过滤管线
#  ST/退市/停牌/688/300 → 股价≥5 → 上市≥1年
#  → 成交额≥4亿 → 市值50亿~3000亿 → 板块前30 → 板块内去后50%
#  → 板块前30 → 财务门控(剔除负值)
# ==========================================================
# ╔══════════════════════════════════════════════════════════╗
# ║  性能优化说明                                           ║
# ║  ① stock_info_dict 替代 all_stock_info 列表线性搜索     ║
# ║     (S维度 O(n) → O(1))                                ║
# ║  ② 板块强度计算中批量 get_history (50只/批)             ║
# ║     含回退到逐股取数，保底零行为变化                     ║
# ║  ③ N维度预取缓存(批量)，canslim_score中命中即用         ║
# ║  ④ get_fundamentals 用 .to_dict() 替代 .loc 逐行取值   ║
# ║  ⑤ getattr 单次代替 hasattr + 属性访问双重查找          ║
# ║  ⑥ Python list.sort 代替 DataFrame 排序                ║
# ║  ⑦ 合并C/A财务数据循环，减少Batch开销                   ║
# ║  ⑧ _is_listed_one_year 提升为模块级, 避免每日重定义    ║
# ╚══════════════════════════════════════════════════════════╝
# ==========================================================
import numpy as np
import pandas as pd
import datetime as dt
from datetime import datetime, timedelta


# ==========================================================
#  上市日期检查（模块级，避免每日重定义）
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

    # --- 策略参数 ---
    g.top_n = 8                                   # 最终持仓数量
    g.candidate_num = 300                         # 初选池大小
    g.min_market_cap = 50e8                       # S亮灯: 最小流通市值 50亿
    g.max_market_cap = 500e8                      # S亮灯: 最大流通市值 500亿
    g.filter_min_market_cap = 50e8                # 筛选: 最小市值
    g.filter_max_market_cap = 3000e8              # 筛选: 最大市值
    g.rps_window = 250
    g.rps_threshold = 80                          # L亮灯: RPS ≥ 80
    g.near_high_threshold = 0.85                  # N: 距52周高点 ≤ 15%
    g.turnover_min = 0.02                         # I: 最小换手率 2%
    g.turnover_max = 0.15                         # I: 最大换手率 15%

    # --- 财务参数 ---
    g.eps_growth_min = 25.0                       # C: 扣非净利润同比 ≥ 25%
    g.roe_min = 17.0                              # A: ROE ≥ 17%
    g.avg_growth_5yr_min = 25.0                   # A: 近5年均增速 ≥ 25%

    # --- G: 板块强度参数 ---
    g.sector_top_n = 6                            # 亮灯取前6
    g.sector_filter_n = 30                        # 过滤取前30
    g.sector_lookback_days = [5, 10, 20]          # 5/10/20日涨幅

    # --- 调仓周期 ---
    g.rebalance_weekday = 5                       # 常规调仓日

    run_daily(context, rebalance, time='09:35')

    log.info('>>> CANSLIM 8维度策略初始化完成')
    log.info(f'>>> 参数: top_n={g.top_n}, rps_threshold={g.rps_threshold}, '
             f'每周{["一","二","三","四","五"][g.rebalance_weekday-1]}调仓 | '
             f'每日4指数MA10判断，走弱清仓，转好立即调仓')


# ==========================================================
#  📋 盘前准备（每日最先执行）
# ==========================================================
def before_trading_start(context, data):
    """
    盘前流程：
    1. 每日大盘判断（4指数MA10法）
       - 走弱/不明 → 清仓，跳过所有计算
       - 转好 → 标记触发调仓
    2. 获取股票池 + 缓存
    """
    current_dt = context.blotter.current_dt
    today_weekday = current_dt.isoweekday()
    is_rebalance_day = (today_weekday == g.rebalance_weekday)

    # ═══ Step 0: 每日大盘判断（最先做） ═══
    g.market_ok = check_market_trend(context)
    if not g.market_ok['ok']:
        # 暂时不卖（08:30没开盘），等 09:35 rebalance() 再执行卖出
        log.info(f'❌ 大势偏弱({g.market_ok["state"]}), 跳过计算')
        g.market_was_bad = True
        g.need_sell = True
        return  # ← 跳过估值/RPS/财务/打分全部

    # 市场转好（上次不好现在好了）→ 标记立即调仓
    if getattr(g, 'market_was_bad', False):
        g.market_was_bad = False
        g.trigger_rebalance = True
        log.info('🟢 市场转好，标记今日调仓')

    # ═══ Step 1: 股票池过滤 ═══
    all_stocks = get_Ashares()
    clean_stocks = filter_stock_by_status(
        all_stocks,
        ['ST', 'HALT', 'DELISTING']
    )
    log.info(f'>>> [盘前] A股{len(all_stocks)}只, 过滤后{len(clean_stocks)}只')

    # 过滤科创板(688) 和 创业板(300)
    rps_pool = [code for code in clean_stocks
                if not code.startswith('688')
                and not (code.startswith('300') and code.endswith('.SZ'))]
    g.rps_pool_codes = rps_pool

    # 非调仓日 & 无触发标记 & 已有缓存 → 跳过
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
                # ① 股价 ≥ 5元
                if last_px < 5:
                    continue
                # ② 成交额 ≥ 4亿
                biz_balance = info.get('business_balance', 0)
                if biz_balance < 4e8:
                    continue
                # ③ 上市 ≥ 1年
                if not _is_listed_one_year(code, current_dt):
                    continue
                circ_amount = info.get('circulation_amount', 0)
                market_cap = circ_amount * last_px
                turnover = float(info.get('turnover_ratio', 0))
                if g.filter_min_market_cap <= market_cap <= g.filter_max_market_cap:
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
            # 回测拿不到快照价格和成交额，只做上市过滤
            try:
                val_df = get_fundamentals(
                    batch, table='valuation',
                    fields=['float_value', 'turnover_rate'],
                    date=current_dt.strftime('%Y%m%d')
                )
                if val_df is None or val_df.empty:
                    continue
                # .to_dict() 避免重复 pandas 索引查找
                float_dict = val_df['float_value'].to_dict()
                turnover_dict = val_df['turnover_rate'].to_dict()
                for code in batch:
                    mcap_v = float_dict.get(code)
                    tr_v = turnover_dict.get(code)
                    if mcap_v is None or tr_v is None:
                        continue
                    if not _is_listed_one_year(code, current_dt):
                        continue
                    if np.isnan(mcap_v) or np.isnan(tr_v):
                        continue
                    mcap = float(mcap_v)
                    tr = float(tr_v) / 100.0
                    if g.filter_min_market_cap <= mcap <= g.filter_max_market_cap:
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
    # 性能优化: dict 用于 O(1) S维度查找
    g.stock_info_dict = {s['code']: s for s in stock_info_list}
    log.info(f'市值筛选后池: {len(stock_info_list)}只')


# ==========================================================
#  📊 M: 大势判断 — 4指数MA10法
# ==========================================================
def check_market_trend(context):
    """
    4指数MA10法：沪深300/中证1000/创业板指/中证A500
    ≥2个站上10日线 → 正常交易
    <2个 → 走弱，清仓观望
    """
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
    """
    全市场计算5/10/20日各行业涨幅排名（G维度用）。
    hist_cache: 来自 IBD Step3 的 close 缓存，非 None 时跳过内部 get_history，直接复用。
    industry_codes: 外部预构建的行业映射，省去内部重建。
    返回 (top30_sectors_set, top6_union_set)
    """
    if not code_industry:
        return set(), set()

    # 构建 行业→股票列表 映射（外部有则复用）
    if industry_codes is None:
        industry_codes = {}
        for code, ind in code_industry.items():
            if ind:
                industry_codes.setdefault(ind, []).append(code)

    lookback_max = max(g.sector_lookback_days)

    # 收集全量股票（不采样，板块内所有个股都参与计算涨幅）
    industry_samples = {}
    for ind_name, codes in industry_codes.items():
        if len(codes) < 5:
            continue
        industry_samples[ind_name] = codes

    # ---- 批量预取行情（hist_cache 非 None 时直接复用 IBD 数据，跳过 get_history）----
    hist_cache_local = {}
    if hist_cache:
        # 复用 IBD 的 close 缓存（已有 251d 数据，够 G 的 5/10/20 日用）
        for ind_name, codes in industry_samples.items():
            for code in codes:
                ca = hist_cache.get(code)
                if ca is not None and len(ca) >= lookback_max + 1:
                    hist_cache_local[code] = ca
    else:
        # 兜底：自己调 get_history（与原始逻辑一致）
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

    # ---- 计算各行业涨幅（使用 hist_cache_local） ----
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

    # ---- 排名 ----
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


# ==========================================================
#  🏆 核心打分函数 — 8维度
# ==========================================================
def canslim_score(context, code):
    """对单只股票计算 CANSLIM 得分（0~8分）
    性能: 所有 hasattr + 属性访问合并为单次 getattr，
          N 维度命中预取缓存则跳过 get_history。
    """
    score = 0
    result = {
        'code': code,
        'score': 0,
        'C': None,
        'A': None,
        'N': False,
        'S': False,
        'L': False,
        'I': False,
        'M': False,
        'G': False,
        'details': {},
    }

    # ===== ① C: 扣非净利润同比 ≥ 25% =====
    # ===== ② A: ROE ≥ 17% AND 近5年均增速 ≥ 25% =====
    fund = getattr(g, 'funda_cache', {}).get(code)
    if fund is not None:
        growth = fund.get('np_parent_company_cut_yoy')
        if growth is not None:
            result['C'] = growth
            result['details']['eps_growth'] = growth
            if growth >= g.eps_growth_min:
                score += 1

        roe_val = fund.get('roe')
        avg_growth = fund.get('avg_np_growth_5yr')
        if roe_val is not None and avg_growth is not None:
            result['A'] = roe_val
            result['details']['roe'] = roe_val
            result['details']['avg_growth_5yr'] = avg_growth
            if roe_val >= g.roe_min and avg_growth >= g.avg_growth_5yr_min:
                score += 1

    # ===== ③ N: 接近52周新高（优先用预取缓存） =====
    n_item = getattr(g, 'n_cache', {}).get(code)
    if n_item is not None:
        result['N'] = n_item['pass']
        result['details']['near_high_ratio'] = n_item['near_high_ratio']
        result['details']['gain_from_low'] = n_item['gain_from_low']
        if n_item['pass']:
            score += 1
    else:
        # fallback: 缓存未命中时逐股取数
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
                    if n_pass:
                        score += 1
        except Exception as e:
            log.warning(f'N维度失败 {code}: {e}')

    # ===== ④ S: 流通市值 50~500亿（亮灯范围） =====
    s_item = getattr(g, 'stock_info_dict', {}).get(code)
    if s_item is not None:
        mcap = s_item['market_cap']
        result['S'] = (g.min_market_cap <= mcap <= g.max_market_cap)
        result['details']['market_cap'] = mcap
        if result['S']:
            score += 1
    elif hasattr(g, 'all_stock_info'):
        for item in g.all_stock_info:
            if item['code'] == code:
                mcap = item['market_cap']
                result['S'] = (g.min_market_cap <= mcap <= g.max_market_cap)
                result['details']['market_cap'] = mcap
                if result['S']:
                    score += 1
                break

    # ===== ⑤ L: 板块内RPS前20%龙头 =====
    sector_leaders = getattr(g, 'sector_leaders', set())
    if code in sector_leaders:
        result['L'] = True
        result['details']['leader'] = True
        score += 1
    else:
        result['L'] = False

    wret_val = getattr(g, 'wret_3w', {}).get(code)
    if wret_val is not None:
        result['details']['wret_3w'] = round(wret_val * 100, 1)

    ind_name = getattr(g, 'code_industry', {}).get(code, '')
    result['details']['industry'] = ind_name

    # ===== ⑥ I: 换手率 2%~15%（从 stock_info_dict 读，省去 turnover_cache 构建） =====
    s_item_i = getattr(g, 'stock_info_dict', {}).get(code)
    turnover = s_item_i['turnover_ratio'] if s_item_i else None
    if turnover is not None:
        result['I'] = (g.turnover_min <= turnover <= g.turnover_max)
        result['details']['turnover'] = turnover
        if result['I']:
            score += 1

    # ===== ⑦ M: 大势判断（全局共享） =====
    m_ok = getattr(g, 'market_ok', {'ok': False})
    m_pass = m_ok['ok'] if isinstance(m_ok, dict) else bool(m_ok)
    result['M'] = m_pass
    result['details']['market_state'] = m_ok.get('state', '?') if isinstance(m_ok, dict) else '?'
    if m_pass:
        score += 1

    # ===== ⑧ G: 板块强度（5/10/20日涨幅前6去重） =====
    top6 = getattr(g, 'top6_sectors', set())
    if top6 and ind_name in top6:
        result['G'] = True
        score += 1

    result['score'] = score
    return result


# ==========================================================
#  🔄 定期调仓
# ==========================================================
def rebalance(context):
    """调仓主函数（每日09:35运行，但只在周五或市场转好触发的日子执行）"""
    current_dt = context.blotter.current_dt
    weekday = current_dt.isoweekday()
    is_friday = (weekday == g.rebalance_weekday)
    is_triggered = getattr(g, 'trigger_rebalance', False)

    # 非周五 + 无触发标记 + 无卖出标记 → 跳过
    if not is_friday and not is_triggered and not getattr(g, 'need_sell', False):
        return

    # 防止同一天重复调仓
    date_str_compact = current_dt.strftime('%Y%m%d')
    if getattr(g, 'last_rebalance_date', '') == date_str_compact:
        return
    g.last_rebalance_date = date_str_compact

    # --- 优先处理卖出 ---
    if getattr(g, 'need_sell', False):
        g.need_sell = False
        log.info(f'❌ 大势偏弱({g.market_ok.get("state","?")}), 清仓观望')
        sell_all(context)
        return

    # 消费掉触发标记
    if is_triggered:
        g.trigger_rebalance = False

    log.info(f'>>> [调仓] {current_dt.strftime("%Y-%m-%d")} '
             f'{"周"+["一","二","三","四","五","六","日"][weekday-1]} '
             f'{"🟢市场转好触发" if is_triggered else "📅常规调仓"}')

    # --- Step 1: 大势判断（盘前已算，这里复用） ---
    if not g.market_ok['ok']:
        log.info(f'❌ 大势偏弱({g.market_ok["state"]}), 跳过调仓')
        return

    # --- Step 2: 检查股票池 ---
    if not hasattr(g, 'all_stock_codes') or not g.all_stock_codes:
        log.warning('股票池为空')
        return

    all_codes = g.all_stock_codes

    # --- Step 3: IBD三窗口加权涨幅（全市场，零过滤） ---
    log.info('全市场IBD三窗口加权涨幅...')
    WEIGHTS = {250: 0.63, 125: 0.21, 50: 0.16}
    WINDOWS = [250, 125, 50]
    max_w = max(WINDOWS)
    wret = {}
    close_cache = {}  # 缓存 close 数组，供 G(Step4) 和 N(Step7) 复用，省 2 次全量 get_history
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
                close_cache[code] = ca  # ← 存起来给 G 和 N 复用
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
    log.info(f'全市场IBD三窗口加权涨幅完成: {len(wret)}只')

    # --- Step 4(G): 全市场取行业 → 板块强度5/10/20日排名 ---
    log.info('全市场行业映射及板块强度排名(G)...')
    code_industry = {}
    stock_block_cache = getattr(g, '_stock_block_cache', {})  # 缓存，跨天复用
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
    g._stock_block_cache = stock_block_cache  # 持久化
    g.code_industry = code_industry

    # 行业→股票映射 一次构建，G 和 L 共享
    industry_codes = {}
    for code, ind in code_industry.items():
        if ind:
            industry_codes.setdefault(ind, []).append(code)

    # 传入 close_cache + industry_codes，G 函数跳过内部 get_history 和行业映射重建
    top30_sectors, top6_g = calc_sector_g_rankings(context, all_codes, code_industry, close_cache, industry_codes)
    g.top6_sectors = top6_g
    g.top30_sectors = top30_sectors
    log.info(f'板块强度(G): 前30板块, 前6亮灯: {sorted(top6_g)[:10]}')
    top30_codes = [c for c in all_codes
                   if not code_industry.get(c, '') or code_industry[c] in top30_sectors]
    g.top30_codes = top30_codes

    # --- Step 5(L): 全市场板块内RPS排名（复用 industry_codes，只存 top30_codes） ---
    log.info('全市场板块内RPS排名(L)...')
    top30_set = set(top30_codes)
    code_to_sector_rank = {}
    for ind_name, codes in industry_codes.items():
        if len(codes) < 3:
            continue
        sorted_codes = sorted(codes, key=lambda c: wret.get(c, 0), reverse=True)
        total = len(sorted_codes)
        for rank, c in enumerate(sorted_codes, 1):
            if c in top30_set:  # 只存会用到的，省内存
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
    log.info(f'L: 全市场板块排名保留{len(sector_kept)}只(去后50%), 亮灯{len(sector_leaders)}只(前20)')

    # 板块内前50%过滤
    codes_with_rps = [code for code in top30_codes
                      if code in wret
                      and (not code_industry.get(code, '') or code in sector_kept)]
    log.info(f'板块内前50%过滤: {len(top30_codes)}→{len(codes_with_rps)}只')
    if not codes_with_rps:
        log.warning('过滤后无股票')
        return

    # --- Step 6: 批量获取基本面数据（C + A） ---
    c_values = {}
    a_roe_values = {}
    a_avg_growth_values = {}
    batch_sz = 200

    for i in range(0, len(codes_with_rps), batch_sz):
        batch = codes_with_rps[i:i + batch_sz]
        # C + A: growth_ability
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
        # A: ROE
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

    log.info(f'获取到C={len(c_values)}只, A_ROE={len(a_roe_values)}只, '
             f'A_5年均增速={len(a_avg_growth_values)}只')

    # --- Step 5: C/A 筛选 + 财务门控（剔除负值） ---
    screened = []
    for code in codes_with_rps:
        cv = c_values.get(code)
        av = a_roe_values.get(code)
        avg_gv = a_avg_growth_values.get(code)
        # 财务门控：ROE<0 或 扣非同比<0 或 CAGR<0 → 剔除
        if (av is not None and av < 0) or (cv is not None and cv < 0) \
           or (avg_gv is not None and avg_gv < 0):
            continue
        c_pass = (cv is not None and cv >= g.eps_growth_min)
        a_pass = (av is not None and av >= g.roe_min
                  and avg_gv is not None and avg_gv >= g.avg_growth_5yr_min)
        if c_pass or a_pass:
            screened.append({
                'code': code,
                'np_parent_company_cut_yoy': cv,
                'roe': av,
                'avg_np_growth_5yr': avg_gv,
                'c_pass': c_pass,
                'a_pass': a_pass,
            })

    log.info(f'基本面筛选(C≥{g.eps_growth_min:.0f}%或A≥{g.roe_min:.0f}%)通过: {len(screened)}只')
    if not screened:
        log.warning('无股票通过基本面筛选')
        return

    screened.sort(key=lambda x: x['roe'] if x['roe'] is not None else -999, reverse=True)
    target_codes = [s['code'] for s in screened]
    # 预过滤: 只保留在 wret_3w 中的（后续打分必需）
    wret_3w = g.wret_3w
    target_codes = [c for c in target_codes if c in wret_3w]
    g.funda_cache = {s['code']: s for s in screened}

    # --- Step 7: 预计算 N 维度缓存（从 close_cache 读，不上 get_history） ---
    log.info(f'预取N维度52周新高数据({len(target_codes)}只)...')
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

    # --- Step 8: 逐股打分 ---
    scored_list = []
    for idx, code in enumerate(target_codes):
        result = canslim_score(context, code)
        scored_list.append(result)
        if idx < 5:
            log.info(f'  打分#{idx} {code}: {result["score"]}/8分 '
                     f'C={result["C"]} A={result["A"]} N={result["N"]} '
                     f'S={result["S"]} L={result["L"]} I={result["I"]} '
                     f'M={result["M"]} G={result["G"]}')

    if not scored_list:
        log.warning('无有效打分结果')
        return

    # 维度命中统计
    dim_stats = {k: sum(1 for r in scored_list if r.get(k))
                 for k in ['C', 'A', 'N', 'S', 'L', 'I', 'M', 'G']}
    log.info(f'维度命中({len(scored_list)}只): {dim_stats}')

    # --- Step 9: 排序（按得分降序，同分按三窗口加权涨幅）---
    # 性能: list.sort 替代 DataFrame，省去 pandas 构建/排序开销
    scored_items = [
        (r['score'], r['details'].get('wret_3w', 0), r)
        for r in scored_list
    ]
    scored_items.sort(key=lambda x: (x[0], x[1]), reverse=True)
    filtered = [item[2] for item in scored_items if item[0] >= 3]

    # 得分分布统计
    score_dist = {}
    for r in scored_list:
        s = r['score']
        score_dist[s] = score_dist.get(s, 0) + 1
    log.info(f'得分分布: ' + ' '.join(f'{i}分={score_dist.get(i, 0)}' for i in range(9)))

    top_stocks = filtered[:g.top_n]
    log.info(f'≥3分的{len(filtered)}只，最终选{len(top_stocks)}只')

    if top_stocks:
        log.info('Top5: ' + ' | '.join(
            f'{s["code"]} {s["score"]}分 wret={s["details"].get("wret_3w", 0):.1f}'
            for s in top_stocks[:5]
        ))

    if not top_stocks:
        log.info('无满足条件标的')
        return

    final_codes = [s['code'] for s in top_stocks]
    rebalance_portfolio(context, final_codes)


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
    # 卖出不在目标列表的
    for code in [c for c in current_pos if c not in target_codes]:
        log.info(f'卖出 {code}')
        order_target(code, 0)
    # 等权买入
    total_capital = context.portfolio.portfolio_value
    target_per_stock = total_capital / len(target_codes)
    for code in target_codes:
        if code in current_pos:
            order_target_value(code, target_per_stock)
        else:
            order_value(code, target_per_stock * 0.99)
    log.info(f'调仓完成，目标{len(target_codes)}只，每只约{target_per_stock/1e4:.1f}万')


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
#  📝 盘后记录
# ==========================================================
def after_trading_end(context, data):
    portfolio = context.portfolio
    ret_str = f'{portfolio.returns*100:.2f}%'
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
