
from jqdata import *
from jqfactor import *
from jqlib.technical_analysis import *
import datetime as dt
import pandas as pd
import numpy as np
import talib
import re

# ============================================================================
# 第一部分：工具函数
# ============================================================================

def transform_date(date, date_type):
    if type(date) == str:
        str_date = date
        dt_date = dt.datetime.strptime(date, '%Y-%m-%d')
        d_date = dt_date.date()
    elif type(date) == dt.datetime:
        str_date = date.strftime('%Y-%m-%d')
        dt_date = date
        d_date = dt_date.date()
    elif type(date) == dt.date:
        str_date = date.strftime('%Y-%m-%d')
        dt_date = dt.datetime.strptime(str_date, '%Y-%m-%d')
        d_date = date
    dct = {'str': str_date, 'dt': dt_date, 'd': d_date}
    return dct[date_type]

def get_shifted_date(date, days, days_type='T'):
    d_date = transform_date(date, 'd')
    yesterday = d_date + dt.timedelta(-1)
    if days_type == 'N':
        shifted_date = yesterday + dt.timedelta(days + 1)
    if days_type == 'T':
        all_trade_days = [i.strftime('%Y-%m-%d') for i in list(get_all_trade_days())]
        if str(yesterday) in all_trade_days:
            shifted_date = all_trade_days[all_trade_days.index(str(yesterday)) + days + 1]
        else:
            for i in range(100):
                last_trade_date = yesterday - dt.timedelta(i)
                if str(last_trade_date) in all_trade_days:
                    shifted_date = all_trade_days[all_trade_days.index(str(last_trade_date)) + days + 1]
                    break
    return str(shifted_date)

def filter_new_stock(initial_list, date, days=365):
    d_date = transform_date(date, 'd')
    initial_list = [str(s) for s in initial_list]
    return [stock for stock in initial_list
            if d_date - get_security_info(str(stock)).start_date > dt.timedelta(days=days)]

def filter_st_stock(initial_list, date):
    str_date = transform_date(date, 'str')
    if get_shifted_date(str_date, 0, 'N') != get_shifted_date(str_date, 0, 'T'):
        str_date = get_shifted_date(str_date, -1, 'T')
    initial_list = [str(s) for s in initial_list]
    df = get_extras('is_st', initial_list, start_date=str_date, end_date=str_date, df=True)
    df = df.T
    df.columns = ['is_st']	
    df = df[df['is_st'] == False]
    filter_list = list(df.index)
    return [str(s) for s in filter_list]

def filter_kcbj_stock(initial_list):
    initial_list = [str(s) for s in initial_list]
    return [stock for stock in initial_list
            if str(stock)[0] != '4' and str(stock)[0] != '8'
            and str(stock)[:2] != '68'
            and str(stock)[:3] != '300']

def filter_invalid_stocks(initial_list):
    """
    【新增】过滤无效/已退市股票代码（如005开头的深证基金）
    """
    initial_list = [str(s) for s in initial_list]
    filtered = []
    for stock in initial_list:
        # 过滤005开头的深证股票（多为基金或已退市）
        if '.XSHE' in stock and stock.startswith('005'):
            continue
        # 过滤其他明显无效的代码格式
        if len(stock.split('.')[0]) != 6:
            continue
        filtered.append(stock)
    return filtered

def filter_paused_stock(initial_list, date):
    initial_list = [str(s) for s in initial_list]
    df = get_price(initial_list, end_date=date, frequency='daily',
                   fields=['paused'], count=1, panel=False, fill_paused=True)
    df = df[df['paused'] == 0]
    paused_list = list(df.code)
    return [str(s) for s in paused_list]

def filter_name_stock(initial_list):
    initial_list = [str(s) for s in initial_list]
    current_data = get_current_data()
    filtered_list = []
    for s in initial_list:
        try:
            name = current_data[str(s)].name
            if 'ST' not in name and '※ST' not in name and '退' not in name:
                filtered_list.append(str(s))
        except:
            continue
    return filtered_list


def filter_min_amount(initial_list, date, keep_ratio=0.4):
    """成交额过滤：保留全市场流动性前 keep_ratio 的股票（40%默认）
    牛市熊市自动适应，不再用固定金额硬切"""
    initial_list = [str(s) for s in initial_list]
    if not initial_list:
        return []

    # 批量取20日成交额（1次API替代逐只）
    all_money = get_price(initial_list, end_date=date, frequency='daily',
                          fields=['money'], count=20, panel=False, skip_paused=True)
    if all_money is None or all_money.empty:
        log.warning("【过滤-成交额】取数失败，跳过")
        return initial_list

    avg_money = all_money.groupby('code')['money'].mean()
    threshold = avg_money.quantile(1 - keep_ratio)
    valid = avg_money[avg_money >= threshold].index.tolist()

    log.info(f"【过滤-成交额】{len(initial_list)}只 → {len(valid)}只 "
             f"(前{keep_ratio:.0%}，阈值{threshold/1e8:.2f}亿)")
    return [str(s) for s in valid]


def filter_min_price(initial_list, date):
    """过滤：昨日收盘价 < 5元"""
    initial_list = [str(s) for s in initial_list]
    df = get_price(initial_list, end_date=date, frequency='daily',
                   fields=['close'], count=1, panel=False, skip_paused=False)
    df = df.dropna()
    df = df[df['close'] >= 5.0]
    valid = list(df.code)
    log.info(f"【过滤-股价】{len(initial_list)}只 → {len(valid)}只 (收盘价≥5元)")
    return [str(s) for s in valid]


def filter_market_cap(initial_list, date):
    """过滤：流通市值 < 50亿 或 > 3000亿"""
    initial_list = [str(s) for s in initial_list]
    valid = []
    for stock in initial_list:
        try:
            valuation = get_valuation(stock, start_date=date, end_date=date,
                                      fields=['circulating_market_cap'])
            if valuation.empty:
                continue
            circ_cap = valuation['circulating_market_cap'].iloc[0]
            if 50 <= circ_cap <= 3000:
                valid.append(stock)
        except:
            continue
    log.info(f"【过滤-流通市值】{len(initial_list)}只 → {len(valid)}只 (50亿~3000亿)")
    return [str(s) for s in valid]


def filter_financial_gate(initial_list, date):
    """
    财务门控 + A/C维度过滤（聚宽 query API）
    - 门控：ROE<0 / 净利润同比<0 / 年增长率<0 → 剔除
    - A/C：至少一个通过，否则剔除
      C: 归母净利润同比增长率 ≥ 25%
      A: ROE ≥ 17% AND 归母净利润年增长率 ≥ 25%
    - 财务数据完全缺失 → 剔除并记录
    """
    initial_list = [str(s) for s in initial_list]
    date_str = transform_date(date, 'str')

    c_values, a_roe, a_growth = {}, {}, {}
    batch_sz = 200

    for i in range(0, len(initial_list), batch_sz):
        batch = initial_list[i:i + batch_sz]
        # C: 归母净利润同比增长率 + A: ROE + 年增长率
        try:
            q = query(
                indicator.code,
                indicator.inc_net_profit_to_shareholders_year_on_year,
                indicator.inc_net_profit_to_shareholders_annual,
                indicator.roe
            ).filter(
                indicator.code.in_(batch)
            )
            gdf = get_fundamentals(q, date=date_str)
            if gdf is not None and not gdf.empty:
                for _, row in gdf.iterrows():
                    code = str(row['code'])
                    v_c = row['inc_net_profit_to_shareholders_year_on_year']
                    if not np.isnan(v_c) and v_c is not None:
                        c_values[code] = float(v_c)
                    v_a = row['inc_net_profit_to_shareholders_annual']
                    if not np.isnan(v_a) and v_a is not None:
                        a_growth[code] = float(v_a)
                    r = row['roe']
                    if not np.isnan(r) and r is not None:
                        a_roe[code] = float(r)
        except Exception as e:
            log.warning(f"【财务门控-查询】批次异常: {str(e)[:80]}")

    valid = []
    missing_data = []
    for stock in initial_list:
        cv = c_values.get(stock)
        av = a_roe.get(stock)
        avg_gv = a_growth.get(stock)

        # 财务数据完全缺失 → 剔除并记录
        if cv is None and av is None and avg_gv is None:
            missing_data.append(stock)
            continue

        # 财务门控：剔除负值
        if (av is not None and av < 0) or (cv is not None and cv < 0) \
           or (avg_gv is not None and avg_gv < 0):
            continue

        # C维度通过？归母净利润同比增长率 ≥ 25%
        c_pass = (cv is not None and cv >= 25.0)
        # A维度通过？ROE ≥ 17% AND 归母净利润年增长率 ≥ 25%
        a_pass = (av is not None and av >= 17.0
                  and avg_gv is not None and avg_gv >= 25.0)

        if c_pass or a_pass:
            valid.append(stock)

    if missing_data:
        log.warning(f"【财务门控-数据缺失】{len(missing_data)}只无财务数据已剔除: "
                     f"{missing_data[:5]}{'...' if len(missing_data) > 5 else ''}")
    log.info(f"【财务门控】{len(initial_list)}只 → {len(valid)}只 "
             f"(C:净利同比≥25% 或 A:ROE≥17%+年增≥25%, "
             f"剔除负值{len(initial_list)-len(valid)-len(missing_data)}只, "
             f"缺失{len(missing_data)}只)")
    return [str(s) for s in valid]


def filter_stock_list(stock_list, date, basic_only=False):
    """
    过滤链
    basic_only=True: 只跑①-⑥（截止到名称检查），用于概念池构建
    basic_only=False: 跑满①-⑩，用于最终选股
    """
    if not stock_list:
        return []
    stock_list = [str(s) for s in stock_list]
    stock_list = filter_kcbj_stock(stock_list)
    stock_list = filter_invalid_stocks(stock_list)
    stock_list = filter_new_stock(stock_list, date)
    stock_list = filter_st_stock(stock_list, date)
    stock_list = filter_paused_stock(stock_list, date)
    stock_list = filter_name_stock(stock_list)
    if basic_only:
        return [str(s) for s in stock_list]
    stock_list = filter_min_amount(stock_list, date)
    stock_list = filter_min_price(stock_list, date)
    stock_list = filter_market_cap(stock_list, date)
    stock_list = filter_financial_gate(stock_list, date)
    return [str(s) for s in stock_list]

def prepare_stock_list(date, mode='full'):
    """
    按月缓存双池：
      basic ← ①-⑥（用于概念池，覆盖广）
      full  ← ①-⑩（用于选股，严格筛选）
    每月首次冷启动时一次算出俩，当月内缓存命中。
    每天从缓存取出来后，重新剔除当日ST/停牌/更名（月内可变因素）。
    """
    date_str = transform_date(date, 'str')
    month_key = date_str[:7]

    cache = getattr(g, '_stock_cache', {})
    cache_hit = cache.get('month') == month_key

    # 缓存命中 → 取出 + 每日清理
    if cache_hit:
        if mode == 'basic' and 'basic' in cache:
            lst = _daily_cleanup(cache['basic'], date)
            return lst
        elif mode == 'full' and 'full' in cache:
            lst = _daily_cleanup(cache['full'], date)
            return lst

    # 冷启动：全量计算
    initial_list = get_all_securities('stock', date).index.tolist()
    initial_list = [str(s) for s in initial_list]

    # ①-⑥ 基础过滤
    basic = filter_stock_list(initial_list, date, basic_only=True)
    basic = [str(s) for s in basic]

    # 从basic继续往下算①-⑩（不重复①-⑥）
    full = filter_min_amount(basic, date)
    full = filter_min_price(full, date)
    full = filter_market_cap(full, date)
    full = filter_financial_gate(full, date)
    full = [str(s) for s in full]

    # 写入缓存
    g._stock_cache = {'month': month_key, 'basic': basic, 'full': full}
    log.info(f"【基础池缓存】{month_key} 月: basic {len(basic)}只 → full {len(full)}只")

    if mode == 'basic':
        return basic
    return full


def _daily_cleanup(stock_list, date):
    """缓存读取后，剔除当天已ST/停牌/更名的股票（月内可变因素）"""
    if not stock_list:
        return []
    stock_list = filter_st_stock(stock_list, date)
    stock_list = filter_paused_stock(stock_list, date)
    stock_list = filter_name_stock(stock_list)
    return [str(s) for s in stock_list]

def get_hl_stock(initial_list, date):
    initial_list = [str(s) for s in initial_list]
    df = get_price(initial_list, end_date=date, frequency='daily',
                   fields=['close', 'high_limit'], count=1,
                   panel=False, fill_paused=False, skip_paused=False)
    df = df.dropna()
    df = df[df['close'] == df['high_limit']]
    hl_list = list(df.code)
    return [str(s) for s in hl_list]
    concept_count = {}
    for key in dct:
        lb_count = 1
        if key in ccd.index:
            lb_count = ccd.loc[key, 'count']
        for i in dct[key]['jq_concept']:
            concept_name = i['name']
            if concept_name in concept_count:
                concept_count[concept_name] += lb_count
            else:
                if concept_name not in ['转融券标的', '融资融券', '深股通', '沪股通', '国企改革']:
                    concept_count[concept_name] = 1
    df = pd.DataFrame(list(concept_count.items()), columns=['concept_name', 'concept_count'])
    df = df.set_index('concept_name')
    df = df.sort_values(by='concept_count', ascending=False)
    concept = list(df.index)[0:5]
    log.info('*******************************')
    log.info(concept)
    return concept

def get_stocks_by_concept_name(concept_name):
    df_concepts = get_concepts()
    concept_code = df_concepts[df_concepts['name'] == concept_name].index
    if len(concept_code) == 0:
        log.info(f"警告：概念 '{concept_name}' 不存在，已跳过")
        return []
    try:
        stocks = get_concept_stocks(str(concept_code[0]))
        return [str(s) for s in stocks]
    except Exception as e:
        error_type = type(e).__name__
        log.info(f"[错误] 获取概念股票失败 | 概念: {concept_name} | 错误类型: {error_type} | 详情: {str(e)}")
        return []

def get_concept_stats_weighted(stock_list, date, context, top_n=5,
                               is_today=False, auction_data=None):
    if not stock_list:
        return []
    stock_list = [str(s) for s in stock_list]
    concept_stats = {}
    current_data = get_current_data()
    for stock in stock_list:
        try:
            stock = str(stock)
            stock_info = get_security_info(stock, date)
            concept_names = [c['name'] for c in stock_info.concepts if c['name'] not in
                            ['转融券标的', '融资融券', '深股通', '沪股通', '国企改革']]
            volume_money = 0
            if is_today and auction_data and stock in auction_data:
                volume_money = auction_data[stock] * current_data[stock].high_limit
            for name in concept_names:
                if name not in concept_stats:
                    concept_stats[name] = {'count': 0, 'volume': 0}
                concept_stats[name]['count'] += 1
                concept_stats[name]['volume'] += volume_money
        except:
            continue
    if not concept_stats:
        return []
    df = pd.DataFrame.from_dict(concept_stats, orient='index')
    df = df.reset_index()
    df.columns = ['concept', 'count', 'volume']
    score_map = {0: 1.0, 1: 0.8, 2: 0.7, 3: 0.6, 4: 0.5}
    df_count = df.sort_values('count', ascending=False).reset_index(drop=True).copy()
    df_count.loc[:, 'count_score'] = df_count.index.map(lambda x: score_map.get(x, 0.4))
    df_volume = df.sort_values('volume', ascending=False).reset_index(drop=True).copy()
    df_volume.loc[:, 'volume_score'] = df_volume.index.map(lambda x: score_map.get(x, 0.4))
    df = df_count.merge(df_volume[['concept', 'volume_score']], on='concept').copy()
    if df['volume'].sum() == 0:
        df.loc[:, 'total_score'] = df['count_score']
    else:
        df.loc[:, 'total_score'] = df['count_score'] * 0.5 + df['volume_score'] * 0.5
    df = df.sort_values('total_score', ascending=False)
    return list(df['concept'].head(top_n))
    dct = {}
    for stock in stock_list:
        try:
            stock_str = str(stock)
            dct[stock_str] = {}
            dct[stock_str]['jq_concept'] = get_security_info(stock_str, date).concepts
        except:
            continue
    return dct

def normalize_stock_code(stock):
    """
    【新增】标准化股票代码格式
    将各种输入格式转换为聚宽标准格式（000001.XSHE/600000.XSHG）
    """
    try:
        if isinstance(stock, int):
            # 纯数字，需要补零并添加后缀（默认深交所）
            code_str = f"{stock:06d}"
            if code_str.startswith('6') or code_str.startswith('9'):
                return f"{code_str}.XSHG"  # 上交所
            else:
                return f"{code_str}.XSHE"  # 深交所
        elif isinstance(stock, str):
            # 检查是否已有后缀
            if '.' in stock:
                return stock
            else:
                # 纯数字字符串，添加后缀
                if len(stock) == 6:
                    if stock.startswith('6') or stock.startswith('9'):
                        return f"{stock}.XSHG"
                    else:
                        return f"{stock}.XSHE"
                else:
                    # 尝试补零
                    code_num = int(stock)
                    code_str = f"{code_num:06d}"
                    if code_str.startswith('6') or code_str.startswith('9'):
                        return f"{code_str}.XSHG"
                    else:
                        return f"{code_str}.XSHE"
        else:
            return str(stock)
    except:
        return str(stock)

def filter_by_concept(stock_list, concept_pool):
    """
    【核心修复】根据概念池过滤股票，修复NoneType错误
    """
    if not stock_list or not concept_pool:
        return stock_list
    
    concept_pool_set = set(concept_pool)
    filtered = []
    error_stocks = []  # 批量记录错误，减少日志输出
    
    for stock in stock_list:
        try:
            # 【修复1】标准化股票代码格式
            stock = normalize_stock_code(stock)
            stock_str = str(stock)
            
            # 【修复2】检查get_security_info返回值，防止NoneType
            stock_info = get_security_info(stock_str)
            if stock_info is None:
                error_stocks.append(stock_str)
                continue

            # 【修复3】调一次concepts（数据库查询较慢），不复用
            concepts = stock_info.concepts
            if concepts is None:
                error_stocks.append(stock_str)
                continue

            stock_concept_names = set(c['name'] for c in concepts if c.get('name'))
            
            if stock_concept_names & concept_pool_set:
                filtered.append(stock_str)
                
        except Exception as e:
            error_msg = str(e)
            # 类型错误直接跳过
            if "参数必须是个字符串" in error_msg or "must be a string" in error_msg:
                log.warning(f"【概念过滤】{stock} 类型错误，已跳过: {error_msg}")
            # NoneType错误或其他错误也跳过（不再默认保留）
            elif "'NoneType' object has no attribute" in error_msg:
                error_stocks.append(stock)
            else:
                # 其他错误（如网络），默认跳过以确保数据质量
                log.info(f"【概念过滤】{stock} 获取概念失败，已跳过: {error_msg}")
    
    # 批量输出错误日志，减少刷屏
    if error_stocks:
        log.warning(f"【概念过滤】{len(error_stocks)}只股票获取信息失败(已退市/数据缺失): {error_stocks[:5]}...")
    
    return filtered

def is_one_word_limit(stock, context):
    """兼容普通权限：优先使用tick，失败则使用开盘数据判断"""
    stock = str(stock)
    current_data = get_current_data()
    if current_data[stock].day_open < current_data[stock].high_limit * 0.995:
        return False
    try:
        tick = get_current_tick(stock)
        if tick:
            if tick['b1_v'] > 10000 and tick['a1_v'] == 0:
                return True
            if current_data[stock].last_price >= current_data[stock].high_limit * 0.998 and \
               current_data[stock].day_open >= current_data[stock].high_limit * 0.995:
                return True
    except:
        if current_data[stock].day_open >= current_data[stock].high_limit * 0.995:
            return True
    return False

def record_buy_attempt(stock, mode, reason=''):
    stock = str(stock)
    log.info(f"【买入失败-趋势股】{stock} | 原因: {reason}")
    g.failed_buy_list.append(stock)

# ============================================================================
# 第二部分：午间情绪与日内波动监控（风控辅助）
# ============================================================================

def midday_sentiment_update(context):
    try:
        log.info("========== 午间情绪更新 ==========")
        index_code = '000001.XSHG'
        morning_data = get_price(index_code,
                                 start_date=context.current_dt.strftime('%Y-%m-%d 09:30:00'),
                                 end_date=context.current_dt, # <--- 精确到当前时刻
                                 frequency='1m', fields=['close', 'volume'])
        if morning_data.empty:
            log.warning("【午间更新】无法获取上午数据")
            return
        
        morning_close = morning_data['close'].iloc[-1]
        morning_high = morning_data['close'].max()
        morning_low = morning_data['close'].min()
        prev_close = attribute_history(index_code, 1, '1d', ['close'],
                                       skip_paused=True)['close'][0]
        
        morning_change = (morning_close - prev_close) / prev_close * 100
        morning_volatility = (morning_high - morning_low) / prev_close * 100
        
        log.info(f"【午间数据】上午收盘{morning_close:.2f}，"
                 f"涨跌幅{morning_change:.2f}%，振幅{morning_volatility:.2f}%")
        
        if morning_change < -1.5:
            g.temp_position_ratio = 0.5
            log.warning("【午间风控】上午跌幅过大，下午仓位限制50%")
            
    except Exception as e:
        log.error(f"【午间更新错误】{str(e)}")

def check_intraday_volatility(context):
    try:
        current_minute = context.current_dt.hour * 60 + context.current_dt.minute
        index_code = '000001.XSHG'
        current_data = get_current_data()
        current_price = current_data[index_code].last_price
        
        if current_minute % 5 != 0:
            return
        
        g.index_1m_cache.append({'minute': current_minute, 'price': current_price})
        if len(g.index_1m_cache) > 30:
            g.index_1m_cache.pop(0)
        
        target_minute = current_minute - 10
        past_records = [r for r in g.index_1m_cache if r['minute'] <= target_minute]
        if not past_records:
            return
        
        past_price = past_records[-1]['price']
        drop_pct = (current_price - past_price) / past_price * 100
        
        if drop_pct < -1.5 and not g.emergency_cut:
            log.warning(f"【波动率突变】指数10分钟跌幅{drop_pct:.2f}%，触发紧急降仓！")
            g.emergency_cut = True
            g.temp_position_ratio = 0.3
        elif drop_pct > -0.5 and g.emergency_cut:
            log.info(f"【波动率恢复】跌幅收窄至{drop_pct:.2f}%，解除紧急降仓")
            g.emergency_cut = False
            
    except Exception as e:
        log.error(f"【波动率监控错误】{str(e)}")

# ============================================================================
# 第三部分：微观结构风控（仓位管理）
# ============================================================================

def trend_strength_score(context):
    try:
        index_code = '000001.XSHG'
        close = attribute_history(index_code, 80, '1d', ['close'],
                                  skip_paused=True)['close']
        if len(close) < 60:
            return 20
        
        ma3 = close[-3:].mean()
        ma10 = close[-10:].mean()
        ma20 = close[-20:].mean()
        ma60 = close[-60:].mean()
        current = close[-1]
        
        bull_score = 0
        if ma3 > ma10 > ma20 > ma60:
            bull_score = 30
        elif ma3 > ma10 > ma20:
            bull_score = 20
        elif ma10 > ma20:
            bull_score = 10
        
        ma20_prev = close[-25:-5].mean()
        ma20_slope = (ma20 - ma20_prev) / ma20_prev * 100 if ma20_prev > 0 else 0
        slope_score = max(0, min(20, (ma20_slope + 2) * 5))
        
        bias_20 = (current - ma20) / ma20 * 100
        if bias_20 > 5:
            bias_score = max(0, 15 - (bias_20 - 5) * 3)
        elif bias_20 < -5:
            bias_score = min(20, abs(bias_20) * 2)
        else:
            bias_score = 15
        
        return bull_score + slope_score + bias_score
    except:
        return 20

def momentum_fatigue_score(context):
    try:
        index_code = '000001.XSHG'
        hist = attribute_history(index_code, 30, '1d',
                                 ['close', 'volume', 'high', 'low'],
                                 skip_paused=True)
        if len(hist) < 20:
            return 15
        
        price_new_high = hist['close'][-1] >= hist['close'][-10:].max() * 0.998
        vol_recent = hist['volume'][-5:].mean()
        vol_prev = hist['volume'][-10:-5].mean()
        volume_decline = vol_recent < vol_prev * 0.85
        
        divergence_penalty = 0
        if price_new_high and volume_decline:
            divergence_penalty = 20
        
        rsi = talib.RSI(hist['close'].values, timeperiod=14)
        if len(rsi) >= 5:
            rsi_divergence = (hist['close'][-1] > hist['close'][-5] and
                              rsi[-1] < rsi[-5] * 0.98)
            if rsi_divergence:
                divergence_penalty += 15
        
        macd, signal, hist_macd = talib.MACD(hist['close'].values,
                                             fastperiod=12, slowperiod=26,
                                             signalperiod=9)
        if len(hist_macd) >= 4 and hist_macd[-1] > 0:
            macd_fade = (hist_macd[-1] < hist_macd[-2] and
                         hist_macd[-2] < hist_macd[-3])
            if macd_fade:
                divergence_penalty += 10
        
        return max(0, 30 - divergence_penalty)
    except:
        return 15

def volatility_adjustment(context):
    try:
        index_code = '000001.XSHG'
        hist = attribute_history(index_code, 120, '1d',
                                 ['close', 'high', 'low'], skip_paused=True)
        if len(hist) < 60:
            return 10, 1.0
        
        atr14 = talib.ATR(hist['high'].values, hist['low'].values,
                          hist['close'].values, timeperiod=14)[-1]
        atr60 = talib.ATR(hist['high'].values, hist['low'].values,
                          hist['close'].values, timeperiod=60)[-1]
        atr_ratio = atr14 / atr60 if atr60 > 0 else 1.0
        
        if atr_ratio < 0.8:
            return 20, 1.0
        elif atr_ratio > 1.5:
            return 5, 0.5
        elif atr_ratio > 1.2:
            return 10, 0.75
        else:
            return 15, 1.0
    except:
        return 10, 1.0

def market_micro_structure(context):
    try:
        index_code = '000001.XSHG'
        vol_hist = attribute_history(index_code, 20, '1d',
                                     ['volume'], skip_paused=True)['volume']
        if len(vol_hist) < 5:
            return 5
        
        current_vol = vol_hist[-1]
        ma5_vol = vol_hist[-5:].mean()
        limit_up_count = getattr(g, 'limit_up_count', 0)
        
        if current_vol > ma5_vol * 1.5:
            if limit_up_count < 30:
                return 2
            else:
                return 5
        elif current_vol > ma5_vol * 1.2:
            return 10
        elif current_vol < ma5_vol * 0.7:
            return 3
        else:
            return 8
    except:
        return 5

def is_capital_flight(context):
    try:
        index_code = '000001.XSHG'
        hist = attribute_history(index_code, 5, '1d',
                                 ['close', 'volume'], skip_paused=True)
        if len(hist) < 4:
            return False
        
        down_days = 0
        for i in range(-3, 0):
            if i >= -len(hist):
                price_down = hist['close'][i] < hist['close'][i - 1]
                vol_up = hist['volume'][i] > hist['volume'][i - 1] * 1.1
                if price_down and vol_up:
                    down_days += 1
        return down_days >= 2
    except:
        return False

def calculate_position_ratio(context):
    trend_score = trend_strength_score(context)
    momentum_score = momentum_fatigue_score(context)
    vol_score, vol_coeff = volatility_adjustment(context)
    micro_score = market_micro_structure(context)
    
    total_score = trend_score + momentum_score + vol_score + micro_score
    base_ratio = total_score / 100.0
    adjusted_ratio = base_ratio * vol_coeff
    
    if is_capital_flight(context):
        adjusted_ratio = min(adjusted_ratio, 0.3)
        log.warning("【极端风控】检测到资金连续出逃，强制限制仓位≤30%")
    
    if g.emergency_cut:
        adjusted_ratio = min(adjusted_ratio, g.temp_position_ratio)
        log.warning(f"【临时降仓生效】当前仓位限制为{g.temp_position_ratio:.0%}")
    
    final_ratio = max(0.0, min(1.0, adjusted_ratio))
    
    log.info(f"【微观结构仓位诊断】趋势{trend_score}/40 动量{momentum_score}/30 "
             f"波动{vol_score}/20 微观{micro_score}/10 | "
             f"综合{total_score} | 系数{final_ratio:.2%}")
    
    return final_ratio

def check_market_risk_microstructure(context):
    try:
        new_ratio = calculate_position_ratio(context)
        g.position_ratio = new_ratio
        actual_max_pos = max(1, int(g.max_positions * new_ratio))
        log.info(f"【微观结构风控】仓位系数: {new_ratio:.2%} | 最大持仓: {actual_max_pos}只")
    except Exception as e:
        log.error(f"【微观结构风控错误】{str(e)}，回退到默认仓位")
        g.position_ratio = 1.0

# ============================================================================
# 第四部分：（已删除）
# ============================================================================

# ============================================================================
# 第五部分：六维微观结构评估系统（趋势股专用）
# ============================================================================

def calculate_micro_structure(df):
    if df is None or len(df) < 20:
        return None
    df = df.copy()
    df['returns_1d'] = df['close'].pct_change()
    df['returns_5d'] = df['close'].pct_change(5)
    
    for period in [5, 10, 20, 60]:
        df[f'ma{period}'] = df['close'].rolling(window=period).mean()
        df[f'ma{period}_slope'] = (df[f'ma{period}'] - df[f'ma{period}'].shift(5)) / df[f'ma{period}'].shift(5)

    df['ma_spread_ratio'] = (abs(df['ma5'] - df['ma10']) / (df['ma10'] + 0.0001)) / \
                            (abs(df['ma10'] - df['ma20']) / (df['ma20'] + 0.0001) + 0.0001)

    ma_values = df[['ma5', 'ma10', 'ma20', 'ma60']]
    df['ma_convergence'] = ma_values.std(axis=1) / (ma_values.mean(axis=1) + 0.0001)

    deviation = (df['close'] - df['ma20']) / (df['ma20'] + 0.0001)
    df['price_ma_angle'] = np.arctan(deviation * 20) * 180 / np.pi

    df['volume_ma5'] = df['volume'].rolling(window=5).mean()
    df['volume_ma20'] = df['volume'].rolling(window=20).mean()
    df['volume_ratio'] = df['volume'] / (df['volume_ma5'] + 0.0001)
    df['volume_min_20'] = df['volume'].rolling(20).min()

    vol_inc = ((df['volume'] > df['volume'].shift(1)) &
               (df['volume'].shift(1) > df['volume'].shift(2))).astype(int)
    df['volume_stack_days'] = vol_inc.rolling(5).sum()
    df['volume_pulse'] = (df['volume_ratio'] > 3.0) & (df['volume_ratio'].shift(-1) < 1.5)

    body = abs(df['close'] - df['open'])
    range_hl = df['high'] - df['low']
    df['body_ratio'] = body / (range_hl + 0.0001)

    upper_shadow = df['high'] - np.maximum(df['close'], df['open'])
    lower_shadow = np.minimum(df['close'], df['open']) - df['low']
    df['upper_shadow_ratio'] = upper_shadow / (range_hl + 0.0001)
    df['lower_shadow_ratio'] = lower_shadow / (range_hl + 0.0001)

    df['hammer'] = (df['lower_shadow_ratio'] > 0.5) & (df['body_ratio'] < 0.3) & \
                   (df['upper_shadow_ratio'] < 0.1)
    df['engulfing'] = (df['close'] > df['open']) & \
                      (df['close'].shift(1) < df['open'].shift(1)) & \
                      (df['close'] > df['open'].shift(1)) & \
                      (df['open'] < df['close'].shift(1))
    df['close_position'] = (df['close'] - df['low']) / (range_hl + 0.0001)
    df['low_open_high_close'] = ((df['open'] - df['low']) / (range_hl + 0.0001) < 0.3) & \
                                (df['close_position'] > 0.6)

    price_low = df['close'] == df['close'].rolling(20).min()
    volume_not_low = df['volume'] > df['volume'].rolling(20).min() * 1.2
    df['divergence_bottom'] = price_low & volume_not_low
    df['price_volume_healthy'] = (df['close'] > df['close'].shift(1)) & \
                                  (df['volume'] > df['volume'].shift(1))

    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / (loss + 0.0001)
    df['rsi_14'] = 100 - (100 / (1 + rs))

    exp1 = df['close'].ewm(span=12, adjust=False).mean()
    exp2 = df['close'].ewm(span=26, adjust=False).mean()
    dif = exp1 - exp2
    dea = dif.ewm(span=9, adjust=False).mean()
    df['macd'] = 2 * (dif - dea)
    
    return df

def identify_shakeout(df):
    if len(df) < 10:
        return False
    
    latest = df.iloc[-1]
    recent = df.iloc[-6:].copy()
    recent['ma5_above_ma20'] = (recent['ma5'] > recent['ma20']).astype(int)
    cross_count = abs(recent['ma5_above_ma20'].diff()).sum()
    frequent_cross = cross_count >= 2
    
    rsi_recent = df['rsi_14'].iloc[-5:]
    rsi_chaotic = (40 < latest['rsi_14'] < 60) and (rsi_recent.std() < 5)
    
    recent_close = df['close'].iloc[-10:]
    price_range = (recent_close.max() - recent_close.min()) / (latest['close'] + 0.0001) * 100
    price_sideways = price_range < 4
    
    is_shakeout = frequent_cross and rsi_chaotic and price_sideways
    if is_shakeout:
        log.info(f"【震仓识别】均线交叉{cross_count}次, RSI混沌{rsi_chaotic}, 振幅{price_range:.2f}%")
    
    return is_shakeout

class ComboEvaluator:
    COMBO_CONFIG = {
        'combo_1': {'name': '吸筹期地量地价', 'priority': 4, 'target_adjust': -1},
        'combo_2': {'name': '洗盘期缩量回调', 'priority': 3, 'target_adjust': 0},
        'combo_3': {'name': '突破型放量启动', 'priority': 1, 'target_adjust': 2},
        'combo_4': {'name': '主升浪回踩低吸', 'priority': 2, 'target_adjust': 1},
        'combo_5': {'name': '极端超跌反弹', 'priority': 5, 'target_adjust': 1},
        'combo_6': {'name': '标准多头排列', 'priority': 6, 'target_adjust': 0}
    }
    
    @staticmethod
    def _safe_bool(val):
        try:
            if pd.isna(val):
                return False
            if hasattr(val, '__iter__') and not isinstance(val, (str, bytes)):
                if len(val) == 0:
                    return False
                val = val.iloc[0] if hasattr(val, 'iloc') else val[0]
            return bool(val)
        except:
            return False
    
    @staticmethod
    def _calculate_score(core_dict, edge_dict):
        try:
            core_bool_list = [bool(ComboEvaluator._safe_bool(v)) for v in core_dict.values()]
            edge_bool_list = [bool(ComboEvaluator._safe_bool(v)) for v in edge_dict.values()]
            
            core_met = sum(core_bool_list)
            edge_met = sum(edge_bool_list)
            
            core_count = len(core_bool_list)
            edge_count = len(edge_bool_list)
            if core_count == 0:
                return False, 0.0, 0, 0
            
            core_pass = (core_met == core_count)
            edge_ratio = edge_met / edge_count if edge_count > 0 else 0.0
            
            weighted_score = (core_met / core_count * 3 + edge_ratio * 1) / 4 * 100
            return core_pass, float(weighted_score), int(core_met), int(edge_met)
        except Exception as e:
            log.error(f"【六维评估】评分计算错误: {str(e)}")
            return False, 0.0, 0, 0
    
    @staticmethod
    def evaluate_combo_1(latest, prev):
        try:
            core = {
                'ma20_shake': abs(float(latest['close']) - float(latest['ma20'])) / float(latest['ma20']) < 0.03,
                'rsi_low': float(latest['rsi_14']) < 40,
                'volume_dry': (float(latest['volume']) < float(latest['volume_ma20']) * 0.6) or \
                               (abs(float(latest['volume']) - float(latest['volume_min_20'])) < 0.01)
            }
            edge = {
                'slope_up': float(latest['ma20_slope']) > float(prev['ma20_slope']) if not pd.isna(prev['ma20_slope']) else False,
                'convergence': float(latest['ma_convergence']) < 0.03,
                'hammer': bool(latest['hammer']),
                'divergence': bool(latest['divergence_bottom']),
                'close_pos': float(latest['close_position']) > 0.6,
                'pv_healthy': bool(latest['price_volume_healthy'])
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            log.error(f"【六维评估】combo_1错误: {str(e)}")
            return False, 0.0, 0, 0
    
    @staticmethod
    def evaluate_combo_2(latest, prev):
        try:
            deviation_ma10 = (float(latest['close']) - float(latest['ma10'])) / float(latest['ma10'])
            core = {
                'touch_ma10': (-0.05 < deviation_ma10 < -0.02),
                'above_ma20': float(latest['close']) > float(latest['ma20']),
                'rsi_neutral': 45 < float(latest['rsi_14']) < 60
            }
            edge = {
                'ma_bull': (float(latest['ma5']) > float(latest['ma20'])) and \
                           (float(latest['ma10']) > float(latest['ma20'])),
                'volume_shrink': float(latest['volume_ratio']) < 0.7,
                'long_shadow': float(latest['lower_shadow_ratio']) > float(latest['body_ratio']) * 1.5,
                'no_pulse': not bool(latest['volume_pulse']),
                'close_pos': float(latest['close_position']) > 0.5,
                'slope_diff': float(latest['ma5_slope']) > float(latest['ma10_slope'])
                if not pd.isna(latest['ma5_slope']) and not pd.isna(latest['ma10_slope']) else False
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            log.error(f"【六维评估】combo_2错误: {str(e)}")
            return False, 0.0, 0, 0
    
    @staticmethod
    def evaluate_combo_3(latest, prev):
        try:
            core = {
                'breakout': float(latest['returns_1d']) > 0.04,
                'volume_surge': float(latest['volume_ratio']) > 1.3,
                'ma_converge': float(latest['ma_convergence']) < 0.025,
                'price_angle': float(latest['price_ma_angle']) > 25
            }
            edge = {
                'ma_spread': float(latest['ma_spread_ratio']) > 1.8,
                'body_strong': float(latest['body_ratio']) > 0.5,
                'engulfing': bool(latest['engulfing']),
                'close_high': float(latest['close_position']) > 0.8,
                'vol_stack': int(latest['volume_stack_days']) >= 2,
                'no_pump': not bool(latest['volume_pulse'])
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            log.error(f"【六维评估】combo_3错误: {str(e)}")
            return False, 0.0, 0, 0
    
    @staticmethod
    def evaluate_combo_4(latest, prev):
        try:
            core = {
                'bull_arrange': (float(latest['close']) > float(latest['ma5']) >
                                 float(latest['ma10']) > float(latest['ma20'])),
                'touch_ma10': abs((float(latest['close']) - float(latest['ma10'])) /
                                  float(latest['ma10'])) < 0.03,
                'ma20_up': float(latest['ma20_slope']) > 0,
                'vol_shrink': float(latest['volume_ratio']) < 0.8
            }
            edge = {
                'lower_shadow': float(latest['lower_shadow_ratio']) > 0.35,
                'close_pos': float(latest['close_position']) > 0.55,
                'ma_spread': float(latest['ma_spread_ratio']) > 1.3,
                'above_ma20_safe': float(latest['close']) > float(latest['ma20']) * 1.02,
                'vol_healthy': float(latest['volume']) > float(latest['volume_ma20']) * 0.4,
                'slope_accelerate': float(latest['ma5_slope']) > -0.02
                if not pd.isna(latest['ma5_slope']) else False
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            log.error(f"【六维评估】combo_4错误: {str(e)}")
            return False, 0.0, 0, 0
    
    @staticmethod
    def evaluate_combo_5(latest, prev):
        try:
            core = {
                'deep_fall': (float(latest['returns_5d']) < -0.06) or \
                             (float(latest['rsi_14']) < 28),
                'volume_freeze': (abs(float(latest['volume']) - float(latest['volume_min_20'])) < 0.01) or \
                                 (float(latest['volume']) < float(latest['volume_ma20']) * 0.5),
                'far_ma60': (float(latest['close']) - float(latest['ma60'])) / float(latest['ma60']) < -0.06
            }
            edge = {
                'ma_converge': float(latest['ma_convergence']) < 0.04,
                'rebound': float(latest['returns_1d']) > 0,
                'hammer_engulf': bool(latest['hammer']) or \
                                 (bool(latest['engulfing']) and float(latest['returns_1d']) > 0.03),
                'divergence': bool(latest['divergence_bottom']),
                'low_open_high': bool(latest['low_open_high_close']),
                'ma_slope_recover': float(latest['ma20_slope']) > float(prev['ma20_slope'])
                if not pd.isna(prev['ma20_slope']) else False
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            log.error(f"【六维评估】combo_5错误: {str(e)}")
            return False, 0.0, 0, 0
    
    @staticmethod
    def evaluate_combo_6(latest, prev):
        """
        【新增】标准多头排列评估（备用方案）
        """
        try:
            core = {
                'ma_bull': (float(latest['ma5']) > float(latest['ma10']) > 
                           float(latest['ma20'])),
                'price_above_ma5': float(latest['close']) > float(latest['ma5']),
                'ma20_up': float(latest['ma20_slope']) > 0,
                'volume_healthy': float(latest['volume_ratio']) > 1.0
            }
            edge = {
                'close_pos': float(latest['close_position']) > 0.5,
                'body_strong': float(latest['body_ratio']) > 0.4,
                'no_long_shadow': float(latest['upper_shadow_ratio']) < 0.3,
                'macd_positive': float(latest['macd']) > 0,
                'volume_ma_up': float(latest['volume_ma5']) > float(latest['volume_ma20']),
                'rsi_healthy': 40 < float(latest['rsi_14']) < 70
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            log.error(f"【六维评估】combo_6错误: {str(e)}")
            return False, 0.0, 0, 0

# ============================================================================
# 第六部分：趋势股管理（独立模块，使用六维评估）
# ============================================================================
def calculate_atr_for_qs(stock, context):
    """
    【新增】计算趋势股ATR（14日周期）
    """
    try:
        stock = str(stock)
        # 获取15日数据（14日ATR需要15日数据计算）
        hist = attribute_history(stock, g.qs_atr_period + 1, '1d', 
                                 ['high', 'low', 'close'], skip_paused=True)
        if len(hist) < g.qs_atr_period + 1:
            return None
        
        # 使用talib计算ATR
        atr = talib.ATR(hist['high'].values, 
                       hist['low'].values, 
                       hist['close'].values, 
                       timeperiod=g.qs_atr_period)[-1]
        return atr
    except:
        return None
def get_qs_stock_list(context, date_str):
    try:
        log.info("========== 趋势股六维评估选股（基于昨日数据） ==========")
        
        initial_list = prepare_stock_list(date_str)
        candidates = [str(s) for s in initial_list]

        if g.concept_pool:
            before_concept = len(candidates)
            candidates = filter_by_concept(candidates, g.concept_pool)
            candidates = [str(s) for s in candidates]
            log.info(f"【趋势股-概念过滤】{before_concept}只 → {len(candidates)}只 | 概念池: {g.concept_pool}")

        if not candidates:
            log.warning("【趋势股选股】概念过滤后无候选股票")
            return []

        log.info(f"【趋势股-基础池】概念过滤后: {len(candidates)}只")
        
        if not hasattr(g, '_micro_data_cache'):
            g._micro_data_cache = {}
            g._cache_date = date_str
        if g._cache_date != date_str:
            g._micro_data_cache = {}
            g._cache_date = date_str
        
        selected_stocks = []
        evaluator = ComboEvaluator()

        current_data = get_current_data()

        # 批量预取全部候选股的80日K线（1次API替代逐只调用）
        log.info(f"【趋势股-批量取数】{len(candidates)}只…")
        all_price = get_price(candidates, end_date=date_str, frequency='daily',
                             fields=['open', 'high', 'low', 'close', 'volume', 'money'],
                             count=80, panel=False, skip_paused=True)

        # 先过开盘涨幅预过滤：用最新收盘价结合current_data.day_open算出开盘涨幅
        # 不开到1%以上的不可能命中任何combo，跳过重算微结构
        pre_filtered = set()
        if all_price is not None and not all_price.empty:
            last_close = all_price.groupby('code')['close'].last()
            for code in candidates:
                code = str(code)
                day_open = current_data[code].day_open
                pre_close = last_close.get(code)
                if pre_close is None or pre_close <= 0:
                    continue
                open_chg_pct = (day_open / pre_close - 1) * 100
                if open_chg_pct > 1:
                    pre_filtered.add(code)

        if all_price is not None and not all_price.empty:
            for code, grp in all_price.groupby('code'):
                code = str(code)
                if code not in pre_filtered:
                    continue
                grp = grp.sort_index()
                if len(grp) < 65:
                    continue
                df = calculate_micro_structure(grp)
                if df is not None:
                    g._micro_data_cache[code] = df

        log.info(f"【趋势股-开盘预过滤】{len(candidates)}只 → {len(pre_filtered)}只")

        for i, stock in enumerate(candidates):
            if i % 100 == 0 and i > 0:
                log.info(f"【趋势股-评估进度】已检查 {i}/{len(candidates)} 只…")

            try:
                stock = str(stock)

                df = g._micro_data_cache.get(stock)
                if df is None:
                    continue

                latest = df.iloc[-1]
                prev = df.iloc[-2] if len(df) > 1 else latest

                if identify_shakeout(df):
                    continue

                day_open = current_data[stock].day_open
                pre_close = latest['close']
                open_chg_pct = (day_open / pre_close - 1) * 100 if pre_close > 0 else 0
                
                combo_checks = [
                    ('combo_3', evaluator.evaluate_combo_3),
                    ('combo_4', evaluator.evaluate_combo_4),
                    ('combo_2', evaluator.evaluate_combo_2),
                    ('combo_1', evaluator.evaluate_combo_1),
                    ('combo_5', evaluator.evaluate_combo_5)
                ]
                
                matched = False
                for combo_type, eval_func in combo_checks:
                    try:
                        passed, score, core_met, edge_met = eval_func(latest, prev)
                        if passed:
                            cfg = evaluator.COMBO_CONFIG[combo_type]
                            
                            if combo_type == 'combo_3':
                                if not (3 <= open_chg_pct <= 7):
                                    log.debug(f"【趋势股-Combo3开盘不符】{stock} 开盘{open_chg_pct:.2f}%")
                                    continue
                            else:
                                if open_chg_pct <= 1:
                                    log.debug(f"【趋势股-开盘不符】{stock} 开盘{open_chg_pct:.2f}%")
                                    continue
                            
                            selected_stocks.append({
                                'stock': stock,
                                'combo_type': combo_type,
                                'combo_name': cfg['name'],
                                'score': float(score),
                                'core_met': int(core_met),
                                'edge_met': int(edge_met),
                                'priority': cfg['priority'],
                                'target_adjust': cfg['target_adjust'],
                                'open_chg': open_chg_pct
                            })
                            matched = True
                            break
                    except:
                        continue
                
                if not matched:
                    try:
                        ma5 = float(latest['ma5'])
                        ma10 = float(latest['ma10'])
                        ma20 = float(latest['ma20'])
                        vol_ratio = float(latest['volume_ratio'])
                        
                        if open_chg_pct <= 1:
                            continue
                        
                        core_pass = (ma5 > ma10 > ma20) and (vol_ratio > 1.2) and (open_chg_pct > 1.5)
                        if core_pass:
                            edge_checks = [
                                open_chg_pct < 5.0,
                                float(latest['volume_ma5']) > float(latest['volume_ma20']),
                                float(latest['close']) > ma5,
                                float(latest['upper_shadow_ratio']) < 0.3,
                                float(latest['macd']) > 0
                            ]
                            edge_met = sum(1 for check in edge_checks if check)
                            if edge_met >= 4:
                                cfg = evaluator.COMBO_CONFIG['combo_6']
                                selected_stocks.append({
                                    'stock': stock,
                                    'combo_type': 'combo_6',
                                    'combo_name': cfg['name'],
                                    'score': 90.0 + float(edge_met) * 2,
                                    'core_met': 3,
                                    'edge_met': int(edge_met),
                                    'priority': cfg['priority'],
                                    'target_adjust': cfg['target_adjust'],
                                    'open_chg': open_chg_pct
                                })
                    except:
                        pass
                        
            except:
                continue

        log.info(f"【趋势股-评估完成】扫描{len(candidates)}只, 微结构{len(g._micro_data_cache)}只, "
                 f"命中{len(selected_stocks)}只")

        selected_stocks.sort(key=lambda x: (x['priority'], -x['score']))
        final_list = [s['stock'] for s in selected_stocks[:g.qs_max_count]]
        g.qs_combo_info = {s['stock']: s for s in selected_stocks[:g.qs_max_count]}
        
        log.info(f"【趋势股-六维评估结果】选中 {len(final_list)}/{g.qs_max_count} 只:")
        for s in selected_stocks[:min(5, len(selected_stocks))]:
            log.info(f"  {s['stock']}({get_security_info(str(s['stock'])).display_name}): "
                     f"{s['combo_name']} | 得分:{s['score']:.0f} | 开盘:{s['open_chg']:.2f}%")
        
        combo_stats = {}
        for s in selected_stocks:
            combo_stats[s['combo_name']] = combo_stats.get(s['combo_name'], 0) + 1
        log.info(f"【趋势股-组合分布】{combo_stats}")
        
        return [str(s) for s in final_list]
    except Exception as e:
        log.error(f"【趋势股选股重大错误】{str(e)}")
        return []

def get_qs_hold_days_and_target(stock, context):
    stock = str(stock)
    buy_record = None
    for log_entry in reversed(g.qs_trade_log):
        if log_entry['stock'] == stock and log_entry['type'] == 'buy':
            buy_record = log_entry
            break
    
    if not buy_record:
        return 1, 6, -5
    
    buy_date = buy_record['date']
    current_date = context.current_dt.date()
    
    all_trade_days = [i.strftime('%Y-%m-%d') for i in list(get_all_trade_days())]
    if str(buy_date) in all_trade_days and str(current_date) in all_trade_days:
        buy_idx = all_trade_days.index(str(buy_date))
        current_idx = all_trade_days.index(str(current_date))
        hold_days = current_idx - buy_idx + 1
    else:
        hold_days = 1
    
    base_targets = {1: 6, 2: 12, 3: 18, 4: 22, 5: 35, 6: 35, 7: 35, 8: 35, 9: 35, 10: 35}
    base_target = base_targets.get(hold_days, 35)
    
    combo_info = getattr(g, 'qs_combo_info', {}).get(stock, {})
    adjust = combo_info.get('target_adjust', 0)
    adjusted_target = base_target + adjust
    
    return hold_days, adjusted_target, -5

def record_qs_buy(context, stock, price, amount, value):
    stock = str(stock)
    commission = max(value * 0.0003, 5)
    total_cost = value + commission
    record = {
        'type': 'buy', 'date': context.current_dt.date(), 'stock': stock,
        'name': get_security_info(stock).display_name,
        'price': round(price, 2), 'amount': amount, 'value': round(value, 2),
        'commission': round(commission, 2), 'total_cost': round(total_cost, 2), 'mode': 'qs'
    }
    g.qs_trade_log.append(record)
    log.info(f"【趋势股-买入记录】{stock}({record['name']}) | "
             f"价格:{record['price']} 数量:{record['amount']} | "
             f"市值:{record['value']}元")
        # 【新增】初始化ATR止损
    try:
        atr = calculate_atr_for_qs(stock, context)
        if atr:
            initial_stop = record['price'] - (atr * g.qs_atr_multiplier)
            g.qs_atr_stops[stock] = initial_stop
            g.qs_position_highs[stock] = record['price']
            log.info(f"【趋势股-ATR止损初始化】{stock} | ATR14:{atr:.3f} | "
                     f"止损价:{initial_stop:.2f} | "
                     f"下行空间:{(record['price']-initial_stop)/record['price']*100:.2f}%")
    except Exception as e:
        log.warning(f"【趋势股-ATR初始化失败】{stock}: {str(e)}")         

def record_qs_sell(context, stock, reason, sell_price):
    stock = str(stock)
    position = context.portfolio.positions.get(stock)
    if not position or position.total_amount == 0:
        return
    
    buy_record = None
    for log_entry in reversed(g.qs_trade_log):
        if log_entry['stock'] == stock and log_entry['type'] == 'buy':
            buy_record = log_entry
            break
    
    if not buy_record:
        return
    
    sell_value = sell_price * position.total_amount
    commission = max(sell_value * 0.0003, 5)
    tax = sell_value * 0.001
    total_fee = commission + tax
    net_proceeds = sell_value - total_fee
    cost_value = buy_record['total_cost']
    net_profit = net_proceeds - cost_value
    profit_pct = (net_profit / cost_value) * 100 if cost_value else 0
    hold_days, _, _ = get_qs_hold_days_and_target(stock, context)
    
    record = {
        'type': 'sell', 'date': context.current_dt.date(), 'stock': stock,
        'name': get_security_info(stock).display_name,
        'sell_price': round(sell_price, 2), 'amount': position.total_amount,
        'sell_value': round(sell_value, 2), 'commission': round(commission, 2),
        'tax': round(tax, 2), 'net_profit': round(net_profit, 2),
        'profit_pct': round(profit_pct, 2), 'hold_days': hold_days,
        'reason': reason, 'mode': 'qs'
    }
    g.qs_trade_log.append(record)
    log.info(f"【趋势股-卖出记录】{stock}({record['name']}) | 原因:{reason} | "
             f"持仓:{hold_days}天 | 净盈亏:{record['net_profit']}元({record['profit_pct']}%)")
    
    order_target(stock, 0)
    g.position_modes.pop(stock, None)
    g.sell_conditions.pop(stock, None)
        # 【新增】清理ATR止损相关存储
    g.qs_atr_stops.pop(stock, None)
    g.qs_position_highs.pop(stock, None)

def print_qs_trade_summary(context):
    if not g.qs_trade_log:
        return
    log.info("========== 趋势股交易汇总 ==========")
    sell_records = [x for x in g.qs_trade_log if x['type'] == 'sell']
    if sell_records:
        profit_count = sum(1 for x in sell_records if x['net_profit'] > 0)
        win_rate = (profit_count / len(sell_records)) * 100
        total_net_profit = sum(x['net_profit'] for x in sell_records)
        log.info(f"胜率:{profit_count}/{len(sell_records)}={win_rate:.1f}% | "
                 f"总盈亏:{total_net_profit:.2f}元")
    log.info("=====================================")

def log_qs_daily_status(context):
    current_data = get_current_data()
    for stock in list(context.portfolio.positions.keys()):
        if g.position_modes.get(str(stock)) != 'qs':
            continue
        position = context.portfolio.positions.get(str(stock))
        if position.total_amount == 0:
            continue
        stock = str(stock)
        current_price = current_data[stock].last_price
        cost_price = position.avg_cost
        profit_pct = (current_price - cost_price) / cost_price * 100 if cost_price else 0
        hold_days, target, stop = get_qs_hold_days_and_target(stock, context)
        combo_name = g.qs_combo_info.get(stock, {}).get('combo_name', '未知')
        log.info(f"【趋势股-每日持仓】{stock} 持仓第{hold_days}天 | "
                 f"类型:{combo_name} | 成本:{cost_price:.2f} 现价:{current_price:.2f} | "
                 f"盈亏:{profit_pct:.2f}% | 止盈:{target}% 止损:{stop}%")

# ============================================================================
# 第七部分：概念与选股（四模式统一入口）
# ============================================================================

# ============================================================================
# 第五部分：概念与选股
# ============================================================================

def get_concept_filter_pool(context):
    date = context.previous_date
    date_str = transform_date(date, 'str')
    # 概念池用basic缓存（①-⑥，成交额之前），保证热点覆盖面广
    initial_list = prepare_stock_list(date_str, mode='basic')
    hl_yesterday = get_hl_stock(initial_list, date_str)
    concept_yesterday = get_concept_stats_weighted(hl_yesterday, date_str, context,
                                                   top_n=4, is_today=False)
    date_now = context.current_dt.strftime("%Y-%m-%d")
    auction_start = date_now + ' 09:15:00'
    auction_end = date_now + ' 09:25:00'
    concept_today = []

    try:
        auction_data = get_call_auction(initial_list, start_date=auction_start,
                                        end_date=auction_end,
                                        fields=['time', 'current', 'volume'])
        hl_auction = []
        current_data = get_current_data()
        auction_vol_data = {}

        for stock in initial_list:
            stock = str(stock)
            stock_data = auction_data[auction_data['code'] == stock]
            if not stock_data.empty:
                current_price = stock_data['current'].iloc[-1]
                high_limit = current_data[stock].high_limit
                if current_price >= high_limit * 0.998:
                    hl_auction.append(stock)
                    auction_vol_data[stock] = stock_data['volume'].iloc[-1]

        concept_today = get_concept_stats_weighted(hl_auction, date_str, context,
                                                   top_n=4, is_today=True,
                                                   auction_data=auction_vol_data)
    except Exception as e:
        log.info(f"【概念过滤】获取竞价数据失败，仅使用昨日数据: {str(e)}")

    g.concept_pool = list(set(concept_yesterday) | set(concept_today))
    log.info(f"【概念池构建】昨日涨停概念前4: {concept_yesterday}")
    log.info(f"【概念池构建】今日竞价概念前4: {concept_today}")
    log.info(f"【概念池构建】合并概念池: {g.concept_pool}")
    return g.concept_pool

def get_stock_list(context):
    """
    主选股函数：趋势股独立选股（六维评估系统）
    """
    date = context.previous_date
    date = transform_date(date, 'str')

    initial_list = prepare_stock_list(date)
    if not initial_list:
        log.error("【选股错误】初始股票池为空")
        g.qs_stock_list = []
        return

    concept_pool = get_concept_filter_pool(context)

    # ===== 趋势股选股 =====
    log.info("========== 趋势股选股流程（六维评估-昨日数据） ==========")
    qs_stock_list = get_qs_stock_list(context, date)
    g.qs_stock_list = [str(s) for s in qs_stock_list]
    g.concept_pool = concept_pool

    log.info(f"趋势股: {len(qs_stock_list)}只")


# ============================================================================
# 第六部分：买入相关（趋势股专用）
# ============================================================================

def check_and_buy_stock(context, stock, mode, target_value):
    """通用买入检查与执行"""
    stock = str(stock)
    current_data = get_current_data()
    current_time = context.current_dt.strftime('%H:%M:%S')

    if current_data[stock].last_price >= current_data[stock].high_limit * 0.998:
        record_buy_attempt(stock, mode, '已涨停')
        return False

    if current_data[stock].paused:
        record_buy_attempt(stock, mode, '停牌')
        return False

    if 'ST' in current_data[stock].name or '退' in current_data[stock].name:
        record_buy_attempt(stock, mode, 'ST/退市')
        return False

    if context.portfolio.available_cash < current_data[stock].last_price * 100:
        record_buy_attempt(stock, mode, '资金不足')
        return False

    current_price = current_data[stock].last_price
    amount = int(target_value / current_price / 100) * 100
    if amount == 0:
        record_buy_attempt(stock, mode, '不足100股')
        return False

    actual_value = amount * current_price
    hist_stock = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
    pre_close = hist_stock['close'][0] if len(hist_stock) > 0 else current_price
    buy_pct = (current_price - pre_close) / pre_close * 100 if pre_close else 0

    g.today_bought[stock] = current_price
    log.info(f"【买入成功-趋势股】{current_time} | {stock}({current_data[stock].name}) | "
             f"价格:{current_price:.2f} | 数量:{amount}股 | 涨幅:{buy_pct:.2f}%")

    record_qs_buy(context, stock, current_price, amount, actual_value)
    order_target_value(stock, target_value)
    g.position_modes[stock] = mode
    return True

def buy_qs_mode(context):
    """趋势股买入处理"""
    current_data = get_current_data()
    current_time = context.current_dt.strftime('%H:%M:%S')
    hold_list = [str(s) for s in context.portfolio.positions.keys()]

    qs_available = []
    for s in g.qs_stock_list:
        s = str(s)
        if s in hold_list or s in [str(x) for x in g.failed_buy_list]:
            continue
        qs_available.append(s)

    log.info(f"【买入-趋势股】{current_time} 候选:{len(qs_available)}只")

    actual_max_pos = max(1, int(g.max_positions * g.position_ratio))
    total_slots = actual_max_pos - len(context.portfolio.positions)
    if total_slots <= 0:
        return

    qs_slots = min(total_slots, len(qs_available))

    base_value = (context.portfolio.total_value * g.position_ratio) / actual_max_pos

    if qs_slots > 0 and qs_available:
        for s in qs_available[:qs_slots]:
            check_and_buy_stock(context, s, 'qs', base_value)

def buy(context):
    """主买入函数：趋势股"""
    log.info("========== 趋势股买入 ==========")
    buy_qs_mode(context)

# ============================================================================
# 第七部分：卖出相关（趋势股专用）
# ============================================================================

def initialize_sell_conditions(stock, open_price, pre_close, context):
    stock = str(stock)
    mode = g.position_modes.get(stock, 'unknown')
    g.opening_prices[stock] = open_price

    if mode == 'qs':
        position = context.portfolio.positions.get(stock)
        initial_profit = (open_price - position.avg_cost) / position.avg_cost * 100 \
            if position and position.avg_cost > 0 else 0
        hold_days, take_profit, stop = get_qs_hold_days_and_target(stock, context)
        condition = {
            'type': 'trend_stock_dynamic', 'stop_loss': stop,
            'highest_profit_pct': initial_profit, 'description': '趋势股动态止盈'
        }
        g.sell_conditions[stock] = condition
        combo_name = g.qs_combo_info.get(stock, {}).get('combo_name', '标准')
        log.info(f"【卖出策略-趋势股】{stock}[{combo_name}]: 第{hold_days}天 止盈{take_profit}%")
        return condition

    return None

def sell_check_open(context):
    current_data = get_current_data()
    for stock in list(context.portfolio.positions):
        stock = str(stock)
        if context.portfolio.positions[stock].closeable_amount == 0:
            continue
        
        open_price = current_data[stock].day_open
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=False)
        if len(hist) == 0:
            continue
        pre_close = hist['close'][0]
        open_pct = (open_price - pre_close) / pre_close * 100
        mode = g.position_modes.get(stock, 'unknown')
        
        if mode == 'qs' and open_pct <= -5:
            if open_price > current_data[stock].low_limit:
                log.info(f"【趋势股-开盘止损】{stock} 低开{open_pct:.2f}%")
                record_qs_sell(context, stock, '开盘止损-5%', open_price)
                continue

        condition = initialize_sell_conditions(stock, open_price, pre_close, context)

        if open_price >= current_data[stock].high_limit * 0.995:
            log.info(f"【竞价涨停】{stock} 开盘涨停，继续持有")
            if stock not in g.sell_conditions:
                g.sell_conditions[stock] = {}
            g.sell_conditions[stock]['is_limit_up'] = True

def sell_realtime_monitor(context):
    current_data = get_current_data()
    for stock in list(context.portfolio.positions):
        stock = str(stock)
        if g.sell_conditions.get(stock, {}).get('is_limit_up'):
            continue
        
        condition = g.sell_conditions.get(stock, {})
        if not condition:
            continue
        
        curr_price = current_data[stock].last_price
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
        if len(hist) == 0:
            continue
        pre_close = hist['close'][0]
        curr_pct = (curr_price - pre_close) / pre_close * 100 if pre_close else 0
        
        position = context.portfolio.positions.get(stock)
        cost = position.avg_cost if position else pre_close
        profit_pct = (curr_price - cost) / cost * 100 if cost else 0
        mode = g.position_modes.get(stock, 'unknown')
        
        if mode == 'qs':
            # 【ATR14跟踪止损逻辑 - 替换原有阶梯止盈】
            
            # 1. 检查是否需要初始化（防止盘中买入未初始化）
            if stock not in g.qs_atr_stops:
                try:
                    atr = calculate_atr_for_qs(stock, context)
                    if atr:
                        initial_stop = cost - (atr * g.qs_atr_multiplier)
                        g.qs_atr_stops[stock] = initial_stop
                        g.qs_position_highs[stock] = cost
                except:
                    pass
            
            # 2. 更新持仓最高价（用于跟踪止损）
            if stock not in g.qs_position_highs:
                g.qs_position_highs[stock] = curr_price
            else:
                g.qs_position_highs[stock] = max(g.qs_position_highs[stock], curr_price)
            
            # 3. 计算新的跟踪止损价（只能上移，不能下移）
            try:
                atr = calculate_atr_for_qs(stock, context)
                if atr:
                    new_stop = g.qs_position_highs[stock] - (atr * g.qs_atr_multiplier)
                    if new_stop > g.qs_atr_stops.get(stock, 0):
                        old_stop = g.qs_atr_stops[stock]
                        g.qs_atr_stops[stock] = new_stop
                        log.info(f"【趋势股-ATR止损上移】{stock} | {old_stop:.2f} -> {new_stop:.2f} | "
                                 f"最高价:{g.qs_position_highs[stock]:.2f} | ATR:{atr:.3f}")
            except:
                pass
            
            # 4. 检查是否触发止损
            current_stop = g.qs_atr_stops.get(stock, 0)
            if current_stop > 0 and curr_price <= current_stop:
                loss_pct = (curr_price - cost) / cost * 100
                log.warn(f"【趋势股-ATR止损触发】{stock} | 当前:{curr_price:.2f} | "
                         f"止损价:{current_stop:.2f} | 亏损:{loss_pct:.2f}% | "
                         f"最高:{g.qs_position_highs.get(stock, cost):.2f}")
                record_qs_sell(context, stock, 
                               f'ATR14止损(最高{g.qs_position_highs.get(stock, cost):.2f})', 
                               curr_price)
                continue
            
            # 5. 保留强制时间止损（第10天强制卖出）
            hold_days, _, _ = get_qs_hold_days_and_target(stock, context)
            if hold_days >= g.qs_max_hold_days:
                record_qs_sell(context, stock, 
                               f'持有满{g.qs_max_hold_days}天强制卖出', 
                               curr_price)
                continue        
        
                
        if curr_price >= current_data[stock].high_limit * 0.998:
            log.info(f"【趋势股-封板】{stock} 涨停，持有")
            if stock not in g.sell_conditions:
                g.sell_conditions[stock] = {}
            g.sell_conditions[stock]['is_limit_up'] = True
            continue

def sell_30min_check(context):
    """
    30分钟检查改为空函数，逻辑移至尾盘检查
    """
    pass

def sell_check_afternoon(context):
    """
    尾盘检查：趋势股强制卖出
    """
    current_data = get_current_data()
    current_time = context.current_dt
    hour = current_time.hour
    minute = current_time.minute

    if not (hour == 14 and minute >= 30):
        return

    for stock in list(context.portfolio.positions):
        stock = str(stock)
        mode = g.position_modes.get(stock, 'unknown')

        if mode != 'qs':
            continue

        hold_days, _, _ = get_qs_hold_days_and_target(stock, context)
        if hold_days >= g.qs_max_hold_days:
            record_qs_sell(context, stock,
                             f'持有满{g.qs_max_hold_days}天强制卖出',
                             current_data[stock].last_price)
        elif current_data[stock].last_price <= current_data[stock].low_limit * 1.005:
            record_qs_sell(context, stock, '尾盘跌停', current_data[stock].last_price)

def check_concept_implosion(context):
    try:
        current_data = get_current_data()
        holdings = [str(s) for s in context.portfolio.positions.keys()]
        if not holdings:
            return
        
        holding_concepts = {}
        for stock in holdings:
            try:
                stock = str(stock)
                stock_info = get_security_info(stock)
                if stock_info is None:
                    continue
                concepts = stock_info.concepts  # 调一次，不复用（数据库查询较重）
                if concepts is None:
                    continue
                holding_concepts[stock] = [c['name'] for c in concepts if c['name'] not in
                                           ['转融券标的', '融资融券', '深股通', '沪股通', '国企改革']]
            except:
                continue
        
        if not holding_concepts:
            return
        
        concept_implosion = {}
        date_str = context.current_dt.strftime('%Y-%m-%d')
        
        for stock in holdings:
            if stock not in holding_concepts:
                continue
            
            high_limit = current_data[stock].high_limit
            if high_limit == 0:
                continue
            
            try:
                today_data = get_price(stock, start_date=date_str, end_date=context.current_dt,
                                       frequency='1m', fields=['high', 'close'],
                                       skip_paused=True)
                if today_data.empty:
                    continue
                
                if (today_data['high'].max() >= high_limit * 0.998 and
                        current_data[stock].last_price < high_limit * 0.995):
                    for concept in holding_concepts[stock]:
                        concept_implosion[concept] = concept_implosion.get(concept, 0) + 1
            except:
                continue
        
        for concept, count in concept_implosion.items():
            if count >= 3:
                log.warning(f"【概念炸板风控】{concept} 炸板{count}只，触发批量卖出！")
                for stock in holdings:
                    if stock in holding_concepts and concept in holding_concepts[stock]:
                        if stock in context.portfolio.positions:
                            mode = g.position_modes.get(stock, 'unknown')
                            log.info(f"【炸板卖出】{stock} ({concept}) [{mode}]")
                            if mode == 'qs':
                                record_qs_sell(context, stock, f'概念炸板({concept})',
                                               current_data[stock].last_price)
                            else:
                                order_target(stock, 0)
                            g.position_modes.pop(stock, None)
                            g.sell_conditions.pop(stock, None)
    except Exception as e:
        log.error(f"【炸板监控错误】{str(e)}")

# ============================================================================
# 第七部分：持仓管理与日志
# ============================================================================

def print_position_info(context):
    all_value = context.portfolio.total_value
    current_data = get_current_data()
    log.info("========== 持仓信息（趋势股）==========")

    for position in list(context.portfolio.positions.values()):
        securities = str(position.security)
        cost = position.avg_cost
        price = position.price
        ret = 100 * (price / cost - 1)
        value = position.value
        amount = position.total_amount
        mode = g.position_modes.get(securities, 'unknown')

        today_profit_str = ""
        if securities in g.today_bought:
            buy_price = g.today_bought[securities]
            today_profit = (price - buy_price) / buy_price * 100
            today_profit_str = f" | 当日盈亏:{today_profit:.2f}%"

        if mode == 'qs':
            hold_days, target, stop = get_qs_hold_days_and_target(securities, context)
            remaining = g.qs_max_hold_days - hold_days
            combo_name = g.qs_combo_info.get(securities, {}).get('combo_name', '未知')
            log.info(f"  {securities}({get_security_info(securities).display_name}) "
                    f"趋势股[{combo_name}] 第{hold_days}天"
                    f"(目标{target}%/止损{stop}%/余{remaining}天){today_profit_str}")

        log.info(f"    成本:{cost:.2f} 现价:{price:.2f} 收益:{ret:.2f}% "
                f"持仓:{amount}股 市值:{value:.2f}元")

    log.info(f"总资产: {all_value:.2f}")

def daily_reset(context):
    current_positions = set([str(s) for s in context.portfolio.positions.keys()])

    if g.failed_buy_list:
        log.info(f"【当日统计】买入失败:{len(g.failed_buy_list)}只")

    print_qs_trade_summary(context)

    g.position_modes = {str(k): v for k, v in g.position_modes.items() if str(k) in current_positions}
    g.sell_conditions = {str(k): v for k, v in g.sell_conditions.items() if str(k) in current_positions}

    g.failed_buy_list = []
    g.opening_prices = {}
    g.last_check_minute = -1
    g.last_concept_check = -1
    g.emergency_cut = False
    g.temp_position_ratio = 1.0
    g.today_bought = {}

    log.info(f"【每日重置】完成，当前持仓: {len(current_positions)}只")

# ============================================================================
# 第十一部分：初始化
# ============================================================================

def initialize(context):
    set_option('use_real_price', True)
    set_option('avoid_future_data', True)
    set_option("match_by_signal", True)
    log.set_level('system', 'error')
    set_order_cost(OrderCost(
        open_tax=0, close_tax=0.001,
        open_commission=0.0003, close_commission=0.0003,
        close_today_commission=0, min_commission=5), type='stock')
    set_slippage(FixedSlippage(0.005))

    # ---- 通用参数 ----
    g.max_positions = 5
    g.position_ratio = 1.0

    # ---- 趋势股参数 ----
    g.qs_max_count = 5
    g.qs_max_hold_days = 10
    g.qs_stock_list = []
    g.qs_trade_log = []
    g.qs_daily_log = []
    g.qs_combo_info = {}
    g.qs_atr_period = 14
    g.qs_atr_multiplier = 1.5
    g.qs_atr_stops = {}
    g.qs_position_highs = {}
    g._micro_data_cache = {}
    g._cache_date = None

    # ---- 风控参数 ----
    g.concept_pool = []
    g.index_1m_cache = []
    g.emergency_cut = False
    g.temp_position_ratio = 1.0

    # ---- 持仓与状态 ----
    g.position_modes = {}
    g.sell_conditions = {}
    g.failed_buy_list = []
    g.opening_prices = {}
    g.today_bought = {}

    # ---- 监控参数 ----
    g.last_check_minute = -1
    # ---- 定时任务 ----
    run_daily(check_market_risk_microstructure, '09:24:00')
    run_daily(get_stock_list, '09:25:45')
    run_daily(sell_check_open, '09:27:00')
    run_daily(buy, '09:28:00')
    run_daily(sell_check_afternoon, '14:30:00')
    run_daily(log_qs_daily_status, '15:01:00')
    run_daily(print_position_info, '15:02:00')
    run_daily(daily_reset, '15:05:00')
    run_daily(midday_sentiment_update, '11:30:00')

    log.info("========== 趋势股量化策略初始化完成 ==========")
    log.info("核心：六维微观结构评估 + ATR14跟踪止损")
    log.info(f"趋势股参数：最多{g.max_positions}只 | 持仓上限{g.qs_max_hold_days}天 | "
             f"ATR倍数{g.qs_atr_multiplier}")
    log.info("股票池：全市场选股 + 概念过滤 + 六维组合评分")
    log.info("卖出策略：ATR14动态跟踪止损 + 持有满10天强制卖出")

def handle_data(context, data):
    current_minute = context.current_dt.hour * 60 + context.current_dt.minute
    if current_minute == g.last_check_minute:
        return
    g.last_check_minute = current_minute
    
    hour = context.current_dt.hour
    minute = context.current_dt.minute
    
    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)
    is_trade_time = is_morning or is_afternoon
    
    if is_trade_time:
        sell_realtime_monitor(context)

    if is_trade_time and minute % 5 == 0:
        check_concept_implosion(context)

    if is_trade_time and minute % 5 == 0:
        check_intraday_volatility(context)