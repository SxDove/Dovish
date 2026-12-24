# 克隆自聚宽文章：https://www.joinquant.com/post/72545
# 标题：这是算送给一些人的一场造化跟财富至于那些无知的人就算了，千万别来
# 作者：末墨46

# ============================================================================
# 四模式量化交易策略 v2（首板 + 一进二 + 弱转强 + 主动弱转强）
# 记忆#53整合版：寒菱因子+上涨无量风控+全涨幅基于pre_close
# ============================================================================

from jqdata import *
from jqfactor import *
from jqlib.technical_analysis import *
import datetime as dt
import pandas as pd
import numpy as np
import talib

# ============================================================================
# 第一部分：工具函数（四模式通用）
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

def filter_new_stock(initial_list, date, days=50):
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
            if str(stock)[0] != '4' and str(stock)[0] != '8' and str(stock)[:2] != '68']


def is_growth_board(stock):
    """判断是否为创业板(300/301)或科创板(688)"""
    stock_str = str(stock)
    code = stock_str.split('.')[0]
    return code.startswith('300') or code.startswith('301') or code.startswith('688')


def filter_invalid_stocks(initial_list):
    initial_list = [str(s) for s in initial_list]
    filtered = []
    for stock in initial_list:
        if '.XSHE' in stock and stock.startswith('005'):
            continue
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

def filter_stock_list(stock_list, date):
    if not stock_list:
        return []
    stock_list = [str(s) for s in stock_list]
    stock_list = filter_kcbj_stock(stock_list)
    stock_list = filter_invalid_stocks(stock_list)
    stock_list = filter_new_stock(stock_list, date)
    stock_list = filter_st_stock(stock_list, date)
    stock_list = filter_paused_stock(stock_list, date)
    stock_list = filter_name_stock(stock_list)
    return [str(s) for s in stock_list]

def prepare_stock_list(date):
    initial_list = get_all_securities('stock', date).index.tolist()
    initial_list = [str(s) for s in initial_list]
    initial_list = filter_stock_list(initial_list, date)
    return [str(s) for s in initial_list]

def get_ever_hl_stock2(initial_list, date):
    initial_list = [str(s) for s in initial_list]
    df = get_price(initial_list, end_date=date, frequency='daily',
                   fields=['close', 'high', 'high_limit'], count=1,
                   panel=False, fill_paused=False, skip_paused=False)
    df = df.dropna()
    cd1 = df['high'] == df['high_limit']
    cd2 = df['close'] != df['high_limit']
    df = df[cd1 & cd2]
    hl_list = list(df.code)
    return [str(s) for s in hl_list]

def get_hl_stock(initial_list, date):
    initial_list = [str(s) for s in initial_list]
    df = get_price(initial_list, end_date=date, frequency='daily',
                   fields=['close', 'high_limit'], count=1,
                   panel=False, fill_paused=False, skip_paused=False)
    df = df.dropna()
    df = df[df['close'] == df['high_limit']]
    hl_list = list(df.code)
    return [str(s) for s in hl_list]

def get_concept_stats_weighted(stock_list, date, context, top_n=5, is_today=False, auction_data=None):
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

def normalize_stock_code(stock):
    try:
        if isinstance(stock, int):
            code_str = f"{stock:06d}"
            if code_str.startswith('6') or code_str.startswith('9'):
                return f"{code_str}.XSHG"
            else:
                return f"{code_str}.XSHE"
        elif isinstance(stock, str):
            if '.' in stock:
                return stock
            else:
                if len(stock) == 6:
                    if stock.startswith('6') or stock.startswith('9'):
                        return f"{stock}.XSHG"
                    else:
                        return f"{stock}.XSHE"
                else:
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
    if not stock_list or not concept_pool:
        return stock_list
    concept_pool_set = set(concept_pool)
    filtered = []
    error_stocks = []
    for stock in stock_list:
        try:
            stock = normalize_stock_code(stock)
            stock_str = str(stock)
            stock_info = get_security_info(stock_str)
            if stock_info is None:
                error_stocks.append(stock_str)
                continue
            if not hasattr(stock_info, 'concepts') or stock_info.concepts is None:
                error_stocks.append(stock_str)
                continue
            concepts = stock_info.concepts
            stock_concept_names = set(c['name'] for c in concepts if c.get('name'))
            if stock_concept_names & concept_pool_set:
                filtered.append(stock_str)
        except Exception as e:
            continue
    if error_stocks:
        log.warning(f"【概念过滤】{len(error_stocks)}只股票获取信息失败")
    return filtered

def is_one_word_limit(stock, context):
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
    mode_name = "一进二" if mode == 'yje' else ("弱转强" if mode == 'rzq' else "首板")
    log.info(f"【买入失败-{mode_name}】{stock} | 原因: {reason}")
    g.failed_buy_list.append(stock)

# ============================================================================
# 【v2新增】寒菱因子与风控因子（记忆#53）
# ============================================================================

def calculate_jd_factor_v2(stock, context):
    """
    寒菱竞价情绪因子v2（辅助加分项，+15分）
    基于竞价金额占比、量占比、价格稳定性三维情绪分析
    """
    try:
        stock = str(stock)
        date_str = context.current_dt.strftime('%Y-%m-%d')
        start_dt = f"{date_str} 09:15:00"
        end_dt = f"{date_str} 09:25:00"
        auction_data = get_call_auction(stock, start_date=start_dt, end_date=end_dt,
                                       fields=['time', 'volume', 'current'])
        if auction_data is None or auction_data.empty:
            return 0, {'error': '无竞价数据'}
        
        yesterday_data = attribute_history(stock, 1, '1d', ['close', 'volume', 'money'],
                                          skip_paused=True)
        if yesterday_data.empty:
            return 0, {'error': '无昨日数据'}
        
        yesterday_close = yesterday_data['close'][0]
        yesterday_vol = yesterday_data['volume'][0]
        yesterday_money = yesterday_data['money'][0]
        
        final_price = auction_data['current'].iloc[-1]
        final_vol = auction_data['volume'].iloc[-1]
        
        # 计算竞价金额（用均价估算）
        avg_price = auction_data['current'].mean()
        auction_money = final_vol * avg_price
        
        # 1. 竞价金额占比 (0~5分)
        money_ratio = auction_money / yesterday_money if yesterday_money > 0 else 0
        if money_ratio > 0.15:
            money_score = 5
        elif money_ratio > 0.10:
            money_score = 3
        elif money_ratio > 0.05:
            money_score = 1
        else:
            money_score = 0
        
        # 2. 竞价量占比 (0~5分)
        vol_ratio = final_vol / yesterday_vol if yesterday_vol > 0 else 0
        if vol_ratio > 0.20:
            vol_score = 5
        elif vol_ratio > 0.10:
            vol_score = 3
        elif vol_ratio > 0.05:
            vol_score = 1
        else:
            vol_score = 0
        
        # 3. 竞价价格稳定性 (0~5分)
        price_std = auction_data['current'].std()
        price_mean = auction_data['current'].mean()
        stability = 1 - (price_std / price_mean) if price_mean > 0 else 0
        if stability > 0.995:
            stability_score = 5
        elif stability > 0.99:
            stability_score = 3
        elif stability > 0.98:
            stability_score = 1
        else:
            stability_score = 0
        
        total_score = money_score + vol_score + stability_score
        
        details = {
            'money_ratio': money_ratio,
            'money_score': money_score,
            'vol_ratio': vol_ratio,
            'vol_score': vol_score,
            'stability': stability,
            'stability_score': stability_score,
            'total_score': total_score
        }
        
        return total_score, details
    except Exception as e:
        return 0, {'error': str(e)}

def calculate_rise_low_volume_v2(stock, context):
    """
    上涨无量检查因子v2（增强因子减分项，0~-15分）
    价格上涨但成交量萎缩 = 诱多信号
    """
    try:
        stock = str(stock)
        current_dt = context.current_dt
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        
        # 基于昨日收盘价计算涨幅
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
        pre_close = hist['close'][0] if len(hist) > 0 else current_price
        rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
        
        # 获取今日成交量和5日均量
        today_vol = get_today_volume(stock, current_dt)
        avg_vol_5d = get_avg_volume(stock, 5, current_dt)
        vol_ratio = today_vol / avg_vol_5d if avg_vol_5d > 0 else 0
        
        # 获取当前分钟成交量和30分钟均量
        current_minute_vol = get_current_minute_volume(stock, current_dt)
        avg_vol_30min = get_avg_minute_volume(stock, 30, current_dt)
        minute_ratio = current_minute_vol / avg_vol_30min if avg_vol_30min > 0 else 0
        
        # 上涨无量判定与扣分
        penalty = 0
        level = '正常'
        
        if rise_pct > 3.0:
            if vol_ratio < 0.5 and minute_ratio < 0.3:
                penalty = -15
                level = '严重无量上涨(量比<0.5,分钟比<0.3)'
            elif vol_ratio < 0.8 and minute_ratio < 0.5:
                penalty = -10
                level = '明显无量上涨(量比<0.8,分钟比<0.5)'
            elif vol_ratio < 1.0 and minute_ratio < 0.8:
                penalty = -5
                level = '轻度无量上涨(量比<1.0,分钟比<0.8)'
            elif vol_ratio < 1.2:
                penalty = -2
                level = '微缩量上涨(量比<1.2)'
        
        details = {
            'rise_pct': rise_pct,
            'vol_ratio': vol_ratio,
            'minute_ratio': minute_ratio,
            'penalty': penalty,
            'level': level
        }
        
        return penalty, details
    except Exception as e:
        return 0, {'error': str(e)}

def calculate_rise_risk(stock, context):
    """
    诱多风险因子（极速/早市通道拦截用）
    rise_risk >= 15时拦截买入，防止被诱多
    """
    try:
        stock = str(stock)
        current_dt = context.current_dt
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        
        # 基于昨日收盘价计算涨幅
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
        pre_close = hist['close'][0] if len(hist) > 0 else current_price
        rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
        
        # 获取分钟线数据
        min_data = get_price(stock, end_date=current_dt, frequency='1m',
                            fields=['close', 'volume', 'money'], count=10, panel=False)
        if len(min_data) < 3:
            return 0, {'error': '分钟数据不足'}
        
        # 1. 涨速过快风险 (0~10分)
        recent = min_data.iloc[-5:]
        if len(recent) >= 2:
            start_price = recent['close'].iloc[0]
            end_price = recent['close'].iloc[-1]
            speed = (end_price - start_price) / start_price * 100 if start_price > 0 else 0
        else:
            speed = 0
        
        if speed > 5.0:
            speed_risk = 10
        elif speed > 3.0:
            speed_risk = 6
        elif speed > 2.0:
            speed_risk = 3
        else:
            speed_risk = 0
        
        # 2. 量价背离风险 (0~10分)
        if len(min_data) >= 6:
            recent_vol = min_data['volume'].iloc[-3:].mean()
            prev_vol = min_data['volume'].iloc[-6:-3].mean()
        else:
            recent_vol = min_data['volume'].iloc[-3:].mean() if len(min_data) >= 3 else min_data['volume'].mean()
            prev_vol = min_data['volume'].iloc[:-3].mean() if len(min_data) >= 4 else recent_vol
        
        vol_change = recent_vol / prev_vol if prev_vol > 0 else 1
        
        if rise_pct > 3.0 and vol_change < 0.8:
            divergence_risk = 10
        elif rise_pct > 2.0 and vol_change < 1.0:
            divergence_risk = 5
        else:
            divergence_risk = 0
        
        # 3. 委托失衡风险 (0~10分)
        weibi_value, _ = get_weibi_value(stock, context)
        if weibi_value is not None and weibi_value < 20 and rise_pct > 3.0:
            weibi_risk = 10
        elif weibi_value is not None and weibi_value < 40 and rise_pct > 3.0:
            weibi_risk = 5
        else:
            weibi_risk = 0
        
        total_risk = speed_risk + divergence_risk + weibi_risk
        
        details = {
            'speed_risk': speed_risk,
            'divergence_risk': divergence_risk,
            'weibi_risk': weibi_risk,
            'total_risk': total_risk,
            'rise_pct': rise_pct,
            'speed': speed,
            'vol_change': vol_change,
            'weibi': weibi_value
        }
        
        return total_risk, details
    except Exception as e:
        return 0, {'error': str(e)}

def calculate_fall_low_volume(stock, context):
    """
    下跌无量因子（卖出端止损保护）
    当profit_pct<=-7%且fall_low_volume>=10时，暂停硬止损防被洗出
    """
    try:
        stock = str(stock)
        current_dt = context.current_dt
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        
        # 基于昨日收盘价计算跌幅
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
        pre_close = hist['close'][0] if len(hist) > 0 else current_price
        fall_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
        
        # 获取今日成交量和5日均量
        today_vol = get_today_volume(stock, current_dt)
        avg_vol_5d = get_avg_volume(stock, 5, current_dt)
        vol_ratio = today_vol / avg_vol_5d if avg_vol_5d > 0 else 0
        
        # 获取当前分钟成交量和30分钟均量
        current_minute_vol = get_current_minute_volume(stock, current_dt)
        avg_vol_30min = get_avg_minute_volume(stock, 30, current_dt)
        minute_ratio = current_minute_vol / avg_vol_30min if avg_vol_30min > 0 else 0
        
        # 下跌无量判定
        score = 0
        level = '正常'
        
        if fall_pct < -3.0:
            if vol_ratio < 0.3 and minute_ratio < 0.3:
                score = 15
                level = '极度无量下跌(量比<0.3,分钟比<0.3)'
            elif vol_ratio < 0.5 and minute_ratio < 0.5:
                score = 10
                level = '严重无量下跌(量比<0.5,分钟比<0.5)'
            elif vol_ratio < 0.8:
                score = 5
                level = '轻度无量下跌(量比<0.8)'
        
        details = {
            'fall_pct': fall_pct,
            'vol_ratio': vol_ratio,
            'minute_ratio': minute_ratio,
            'score': score,
            'level': level
        }
        
        return score, details
    except Exception as e:
        return 0, {'error': str(e)}

# ============================================================================
# 【P2新增】统一委比获取函数：Tick > 分钟线weibi > 价格位置模拟
# ============================================================================
def get_weibi_value(stock, context):
    """统一委比获取：L2 Tick真实委比 > 分钟线weibi字段 > 价格位置模拟"""
    try:
        stock = str(stock)
        # 1. 尝试L2 Tick真实委比
        tick = get_current_tick(stock)
        if tick and tick.get('b1_v') is not None and tick.get('a1_v') is not None:
            buy_vol = sum([tick.get(f'b{i}_v', 0) for i in range(1, 6)])
            sell_vol = sum([tick.get(f'a{i}_v', 0) for i in range(1, 6)])
            if buy_vol + sell_vol > 0:
                return (buy_vol - sell_vol) / (buy_vol + sell_vol) * 100, 'tick'
    except:
        pass
    
    # 2. 尝试分钟线weibi字段
    try:
        today_str = context.current_dt.strftime('%Y-%m-%d')
        current_time_str = context.current_dt.strftime('%H:%M:%S')
        min_data = get_price(stock, start_date=today_str, end_date=current_time_str,
                             frequency='1m', fields=['weibi', 'close', 'volume', 'high', 'low'],
                             skip_paused=True)
        if not min_data.empty:
            if 'weibi' in min_data.columns:
                return min_data['weibi'].iloc[-1], 'minute_weibi'
            # 3. 价格位置模拟委比：(current-low)/(high-low)*120-60，范围[-60,60]
            last_close = min_data['close'].iloc[-1]
            day_high = min_data['high'].max() if 'high' in min_data.columns else last_close
            day_low = min_data['low'].min() if 'low' in min_data.columns else last_close
            if day_high > day_low:
                simulated = (last_close - day_low) / (day_high - day_low) * 120 - 60
                return simulated, 'simulated'
    except:
        pass
    
    return None, 'failed'

# ============================================================================
# 第二部分：一进二模块（YJE）
# ============================================================================

def calculate_bottom_rebound_score(stock, date_str):
    try:
        stock = str(stock)
        hist = get_price(stock, end_date=date_str, frequency='daily',
                        fields=['close'], count=21, skip_paused=True)
        if len(hist) < 21:
            return 0, 0
        price_20d_ago = hist['close'].iloc[0]
        price_now = hist['close'].iloc[-1]
        decline_pct = (price_now - price_20d_ago) / price_20d_ago * 100
        if decline_pct < -10:
            score = 15
        elif decline_pct < -5:
            score = 8
        elif decline_pct < 0:
            score = 3
        else:
            score = 0
        return score, decline_pct
    except Exception as e:
        return 0, 0

def calculate_volume_ratio_score(stock, date_str):
    try:
        stock = str(stock)
        hist = get_price(stock, end_date=date_str, frequency='daily',
                        fields=['volume'], count=10, skip_paused=True)
        if len(hist) < 2:
            return 0, 999
        vol_t_1 = hist['volume'].iloc[-2]
        vol_t = hist['volume'].iloc[-1]
        volume_ratio = vol_t_1 / vol_t if vol_t > 0 else 999
        if volume_ratio < 0.3:
            score = 20
        elif volume_ratio < 0.5:
            score = 15
        elif volume_ratio < 1.0:
            score = 5
        else:
            score = 0
        return score, volume_ratio
    except Exception as e:
        return 0, 999

def calculate_board_quality_metrics(stock, date_str, context):
    metrics = {}
    quality_score = 0
    try:
        stock = str(stock)
        min_data = get_price(stock, start_date=date_str, end_date=date_str,
                           frequency='1m', fields=['close', 'high', 'low', 'volume', 'high_limit'],
                           skip_paused=True)
        if min_data.empty or len(min_data) < 240:
            return metrics, 0
        hist_day = attribute_history(stock, 1, '1d',
                                    ['close', 'volume', 'high_limit', 'money'],
                                    skip_paused=True)
        if hist_day.empty:
            return metrics, 0
        total_volume = hist_day['volume'][0]
        total_money = hist_day['money'][0]
        high_limit = hist_day['high_limit'][0]
        limit_mask = min_data['close'] >= high_limit * 0.998
        limit_minutes = min_data[limit_mask]
        if not limit_minutes.empty:
            seal_volume = limit_minutes['volume'].sum()
            seal_volume_ratio = seal_volume / total_volume if total_volume > 0 else 1.0
        else:
            seal_volume_ratio = 1.0
        metrics['封板成交占比'] = seal_volume_ratio
        if seal_volume_ratio < 0.1:
            quality_score += 25
            metrics['封板成交占比评分'] = 25
        elif seal_volume_ratio < 0.3:
            quality_score += 15
            metrics['封板成交占比评分'] = 15
        elif seal_volume_ratio < 0.5:
            quality_score += 5
            metrics['封板成交占比评分'] = 5
        else:
            metrics['封板成交占比评分'] = 0
        if not limit_minutes.empty:
            first_limit_idx = min_data.index.get_loc(limit_minutes.index[0])
            seal_duration = max(0, len(min_data) - first_limit_idx)
        else:
            seal_duration = 0
        metrics['封板时长'] = seal_duration
        if seal_duration >= 180:
            quality_score += 10
            metrics['封板时长评分'] = 10
        elif seal_duration >= 120:
            quality_score += 6
            metrics['封板时长评分'] = 6
        elif seal_duration >= 60:
            quality_score += 3
            metrics['封板时长评分'] = 3
        else:
            metrics['封板时长评分'] = 0
        try:
            tick = get_current_tick(stock)
            if tick and tick['b1_v'] is not None:
                seal_amount = tick['b1_v'] * tick['b1_p']
                valuation = get_valuation(stock, start_date=date_str, end_date=date_str,
                                         fields=['circulating_market_cap'])
                circ_cap = valuation['circulating_market_cap'].iloc[0] * 1e8
                fengliubi = seal_amount / circ_cap if circ_cap > 0 else 0
                metrics['封流比'] = fengliubi
                if fengliubi > 0.05:
                    quality_score += 10
                    metrics['封流比评分'] = 10
                elif fengliubi > 0.02:
                    quality_score += 6
                    metrics['封流比评分'] = 6
                elif fengliubi > 0.01:
                    quality_score += 3
                    metrics['封流比评分'] = 3
                else:
                    metrics['封流比评分'] = 0
            else:
                metrics['封流比'] = None
                metrics['封流比评分'] = 0
        except:
            metrics['封流比'] = None
            metrics['封流比评分'] = 0
        try:
            if tick and tick['b1_v'] is not None:
                fengchengbi = tick['b1_v'] / total_volume if total_volume > 0 else 0
                metrics['封成比'] = fengchengbi
                if fengchengbi > 10:
                    quality_score += 5
                    metrics['封成比评分'] = 5
                elif fengchengbi > 3:
                    quality_score += 3
                    metrics['封成比评分'] = 3
                elif fengchengbi > 1:
                    quality_score += 1
                    metrics['封成比评分'] = 1
                else:
                    metrics['封成比评分'] = 0
            else:
                metrics['封成比'] = None
                metrics['封成比评分'] = 0
        except:
            metrics['封成比'] = None
            metrics['封成比评分'] = 0
        first_min_close = min_data['close'].iloc[0]
        is_one_word = (first_min_close >= high_limit * 0.998)
        metrics['一字板'] = is_one_word
        if is_one_word:
            quality_score += 5
            metrics['一字板评分'] = 5
        else:
            metrics['一字板评分'] = 0
        high_price = min_data['high'].max()
        low_price = min_data['low'].min()
        if high_limit > 0:
            price_range = (high_price - low_price) / high_limit
        else:
            price_range = 0
        metrics['价格振幅'] = price_range
        if price_range < 0.02:
            quality_score += 5
            metrics['价格稳定性评分'] = 5
        elif price_range < 0.05:
            quality_score += 3
            metrics['价格稳定性评分'] = 3
        elif price_range < 0.08:
            quality_score += 1
            metrics['价格稳定性评分'] = 1
        else:
            metrics['价格稳定性评分'] = 0
        metrics['封板质量总分'] = quality_score
        return metrics, quality_score
    except Exception as e:
        return metrics, 0

def calculate_concept_score(stock, concept_pool):
    if not concept_pool:
        return 0
    try:
        stock = str(stock)
        stock_info = get_security_info(stock)
        if stock_info and stock_info.concepts and len(stock_info.concepts) > 0:
            return 2
        else:
            return 0
    except:
        return 2

def calculate_yje_score(stock, date_str, concept_pool, context):
    total_score = 0
    details = {}
    try:
        stock = str(stock)
        board_metrics, board_score = calculate_board_quality_metrics(stock, date_str, context)
        total_score += board_score
        details.update(board_metrics)
        vol_score, volume_ratio = calculate_volume_ratio_score(stock, date_str)
        total_score += vol_score
        details['T-1日量比'] = volume_ratio
        details['T-1日量比评分'] = vol_score
        bottom_score, decline_pct = calculate_bottom_rebound_score(stock, date_str)
        total_score += bottom_score
        details['20日跌幅'] = decline_pct
        details['底部首板评分'] = bottom_score
        concept_score = calculate_concept_score(stock, concept_pool)
        total_score += concept_score
        details['题材热度评分'] = concept_score
        details['综合评分'] = total_score
        return total_score, details
    except Exception as e:
        return 0, {}

def check_strategy_effectiveness(context):
    if not g.yje_trade_stats:
        return 1.0, True
    current_date = context.current_dt.date()
    recent_trades = []
    for trade in g.yje_trade_stats:
        trade_date = trade['date'] if isinstance(trade['date'], dt.date) else \
            dt.datetime.strptime(trade['date'], '%Y-%m-%d').date()
        days_diff = (current_date - trade_date).days
        if 0 <= days_diff <= 3:
            recent_trades.append(trade)
    if len(recent_trades) < 3:
        return 1.0, True
    success_count = sum(1 for t in recent_trades if t.get('success', False))
    success_rate = success_count / len(recent_trades)
    log.info(f"【策略有效性】近3日一进二统计：成功{success_count}/{len(recent_trades)}，胜率{success_rate:.1%}")
    return success_rate, success_rate >= 0.3

def record_yje_trade_result(context, stock, profit_pct):
    stock = str(stock)
    record = {
        'date': context.current_dt.date(),
        'stock': stock,
        'profit_pct': profit_pct,
        'success': profit_pct > 0
    }
    g.yje_trade_stats.append(record)
    if len(g.yje_trade_stats) > 20:
        g.yje_trade_stats.pop(0)

# ============================================================================
# 第三部分：首板模块（SB）- 五维220分制 + 增强100分 = 320分制
# ============================================================================

def get_auction_signal(stock, context):
    """竞价评分（满分90分=75基础+15 jd_factor_v2）- 量比20分+委比15分+换手25分+涨幅15分+jd15分"""
    try:
        stock = str(stock)
        date_str = context.current_dt.strftime('%Y-%m-%d')
        time_now = context.current_dt.strftime('%H:%M')
        if time_now > '09:30':
            return 0, {'error': '竞价时间已结束', 'time': time_now, 'score': 0}
        start_dt = f"{date_str} 09:15:00"
        end_dt = f"{date_str} 09:25:00"
        auction_data = get_call_auction(stock, start_date=start_dt, end_date=end_dt,
                                       fields=['time', 'volume', 'current'])
        if auction_data is None or auction_data.empty:
            return 0, {'error': '数据为空', 'stock': stock}
        required_cols = ['volume', 'current']
        missing_cols = [col for col in required_cols if col not in auction_data.columns]
        if missing_cols:
            return 0, {'error': f'缺少字段:{missing_cols}', 'columns': list(auction_data.columns)}
        final_vol = auction_data['volume'].iloc[-1]
        final_price = auction_data['current'].iloc[-1]
        yesterday_data = attribute_history(stock, 1, '1d', ['close', 'volume', 'high_limit'],
                                          skip_paused=True)
        if yesterday_data.empty:
            return 0, {'error': '无昨日数据'}
        yesterday_close = yesterday_data['close'][0]
        yesterday_vol = yesterday_data['volume'][0]
        high_limit = yesterday_data['high_limit'][0]
        auction_turnover = final_vol / yesterday_vol if yesterday_vol > 0 else 0
        auction_chg_pct = (final_price - yesterday_close) / yesterday_close * 100 if yesterday_close > 0 else 0
        hist_vol = attribute_history(stock, 5, '1d', ['volume'], skip_paused=True)
        avg_5d_vol = hist_vol['volume'].mean() if not hist_vol.empty else yesterday_vol
        auction_vol_ratio = final_vol / (avg_5d_vol / 240) if avg_5d_vol > 0 else 0
        if high_limit > yesterday_close:
            buy_ratio = (final_price - yesterday_close) / (high_limit - yesterday_close)
            auction_weibi = (buy_ratio - 0.5) * 100
        else:
            auction_weibi = 0
        score = 0
        details = {
            'auction_turnover': auction_turnover,
            'auction_chg_pct': auction_chg_pct,
            'auction_vol_ratio': auction_vol_ratio,
            'auction_weibi': auction_weibi,
            'final_price': final_price,
            'yesterday_close': yesterday_close,
            'high_limit': high_limit
        }
        
        # 1. 换手率评分 (25分)
        if 0.015 <= auction_turnover <= 0.05:
            score += 25
            details['turnover_score'] = 25
            details['turnover_level'] = '优秀(1.5%-5%)'
        elif 0.05 < auction_turnover <= 0.10:
            score += 15
            details['turnover_score'] = 15
            details['turnover_level'] = '良好(5%-10%)'
        elif auction_turnover > 0.10:
            score -= 10
            details['turnover_score'] = -10
            details['turnover_level'] = '过高(>10%)'
        else:
            score += 5
            details['turnover_score'] = 5
            details['turnover_level'] = '偏低(<1.5%)'
            
        # 2. 量比评分 (20分)
        if auction_vol_ratio > 10:
            score += 20
            details['vol_ratio_score'] = 20
            details['vol_ratio_level'] = '优秀(>10倍)'
        elif auction_vol_ratio > 5:
            score += 15
            details['vol_ratio_score'] = 15
            details['vol_ratio_level'] = '良好(5-10倍)'
        elif auction_vol_ratio > 2:
            score += 8
            details['vol_ratio_score'] = 8
            details['vol_ratio_level'] = '一般(2-5倍)'
        else:
            details['vol_ratio_score'] = 0
            details['vol_ratio_level'] = '不足(<2倍)'
            
        # 3. 涨幅评分 (15分)
        if 2 <= auction_chg_pct <= 5:
            score += 15
            details['chg_score'] = 15
            details['chg_level'] = '理想(2%-5%)'
        elif 1 <= auction_chg_pct < 2:
            score += 10
            details['chg_score'] = 10
            details['chg_level'] = '偏低(1%-2%)'
        elif 5 < auction_chg_pct <= 7:
            score += 8
            details['chg_score'] = 8
            details['chg_level'] = '略高(5%-7%)'
        elif auction_chg_pct > 7:
            score -= 5
            details['chg_score'] = -5
            details['chg_level'] = '过高(>7%)'
        else:
            score += 3
            details['chg_score'] = 3
            details['chg_level'] = '过低(<1%)'
            
        # 4. 委比评分 (15分)
        if auction_weibi > 30:
            score += 15
            details['weibi_score'] = 15
            details['weibi_level'] = '强势(>30%)'
        elif auction_weibi > 15:
            score += 10
            details['weibi_score'] = 10
            details['weibi_level'] = '良好(15-30%)'
        elif auction_weibi > 0:
            score += 5
            details['weibi_score'] = 5
            details['weibi_level'] = '中性(0-15%)'
        else:
            details['weibi_score'] = 0
            details['weibi_level'] = '弱势(<0%)'
        
        # 【v2新增】寒菱竞价情绪因子jd_factor_v2（+15分辅助加分）
        jd_score, jd_details = calculate_jd_factor_v2(stock, context)
        score += jd_score
        details['jd_factor_v2'] = jd_score
        details['jd_details'] = jd_details
            
        details['total_score'] = score
        details['max_possible'] = 90
        
        return score, details
    except KeyError as e:
        return 0, {'error': f'KeyError: {str(e)}', 'stock': stock}
    except Exception as e:
        return 0, {'error': str(e), 'stock': stock}

# ================== 涨停捕捉算法因子计算辅助函数 ==================

def get_today_volume(stock, current_dt):
    try:
        df = get_price(stock, end_date=current_dt, frequency='1d', 
                       fields=['volume'], count=1, fq='pre')
        if not df.empty:
            return df['volume'].iloc[-1]
    except:
        pass
    return 0

def get_avg_volume(stock, days, current_dt):
    try:
        df = get_price(stock, end_date=current_dt, frequency='1d', 
                       fields=['volume'], count=days+1, fq='pre')
        if len(df) > 1:
            return df['volume'].iloc[:-1].mean()
    except:
        pass
    return 0

def get_current_minute_volume(stock, current_dt):
    try:
        df = get_price(stock, end_date=current_dt, frequency='1m', 
                       fields=['volume'], count=1, fq='pre')
        if not df.empty:
            return df['volume'].iloc[-1]
    except:
        pass
    return 0

def get_avg_minute_volume(stock, minutes, current_dt):
    try:
        df = get_price(stock, end_date=current_dt, frequency='1m', 
                       fields=['volume'], count=minutes+1, fq='pre')
        if len(df) > 1:
            return df['volume'].iloc[:-1].mean()
    except:
        pass
    return 0

def calculate_avg_line_support(stock, current_price, current_dt):
    try:
        df = get_price(stock, end_date=current_dt, frequency='1m', 
                       fields=['close', 'volume'], count=240, fq='pre')
        if len(df) > 0:
            total_amount = (df['close'] * df['volume']).sum()
            total_volume = df['volume'].sum()
            if total_volume > 0:
                avg_price = total_amount / total_volume
                return (current_price - avg_price) / avg_price
    except:
        pass
    return 0

def calculate_active_buy_ratio(stock, current_dt):
    try:
        df = get_price(stock, end_date=current_dt, frequency='1m', 
                       fields=['money'], count=1, fq='pre')
        if not df.empty:
            today_vol = get_today_volume(stock, current_dt)
            avg_vol_5d = get_avg_volume(stock, 5, current_dt)
            if avg_vol_5d > 0:
                return min(today_vol / avg_vol_5d / 3, 1)
    except:
        pass
    return 0

def get_limit_price(stock):
    try:
        hist = attribute_history(stock, 1, '1d', ['close'], fq='pre')
        if len(hist) > 0:
            prev_close = hist['close'].iloc[-1]
            return prev_close * 1.1
    except:
        pass
    return 0

def calculate_sector_strength(stock, current_dt):
    try:
        industries = get_industry(stock, date=current_dt)
        if industries and len(industries) > 0:
            industry_code = list(industries.keys())[0]
            stocks_in_industry = get_industry_stocks(industry_code, date=current_dt)
            if len(stocks_in_industry) > 0:
                total_pct = 0
                count = 0
                for s in stocks_in_industry[:20]:
                    try:
                        price = get_price(s, end_date=current_dt, frequency='1d', 
                                         fields=['close'], count=2, fq='pre')
                        if len(price) >= 2:
                            prev_close = price['close'].iloc[-2]
                            curr_close = price['close'].iloc[-1]
                            if prev_close > 0:
                                total_pct += (curr_close - prev_close) / prev_close
                                count += 1
                    except:
                        continue
                if count > 0:
                    return total_pct / count
    except:
        pass
    return 0

def calculate_factors_enhanced(context, stock, current_price):
    factors = {
        'rise_speed': 0,
        'volume_ratio': 0,
        'volume_amplify': 0,
        'avg_line_support': 0,
        'big_order_ratio': 0,
        'gap_to_limit': 0,
        'sector_strength': 0,
        'details': {}
    }
    
    try:
        stock = str(stock)
        current_dt = context.current_dt
        
        # 1. 计算涨速因子 (25分)
        hist = attribute_history(stock, 2, '1m', ['close'], fq='pre')
        if len(hist) >= 2:
            prev_price = hist['close'].iloc[-2]
            if prev_price > 0:
                factors['rise_speed'] = (current_price - prev_price) / prev_price
        factors['details']['rise_speed'] = {
            'value': factors['rise_speed'],
            'pct': factors['rise_speed'] * 100,
            'max_score': 25,
            'threshold': '优秀>1.5%, 良好>1%'
        }
        
        # 2. 计算量比因子 (25分)
        today_vol = get_today_volume(stock, current_dt)
        avg_vol_5d = get_avg_volume(stock, 5, current_dt)
        if avg_vol_5d > 0:
            factors['volume_ratio'] = today_vol / avg_vol_5d if today_vol > 0 else 1
        factors['details']['volume_ratio'] = {
            'value': factors['volume_ratio'],
            'today_vol': today_vol,
            'avg_vol_5d': avg_vol_5d,
            'max_score': 25,
            'threshold': '优秀>3倍, 良好>2倍'
        }
        
        # 3. 计算成交量放大倍数 (20分)
        current_minute_vol = get_current_minute_volume(stock, current_dt)
        avg_vol_30min = get_avg_minute_volume(stock, 30, current_dt)
        if avg_vol_30min > 0:
            factors['volume_amplify'] = current_minute_vol / avg_vol_30min if current_minute_vol > 0 else 1
        factors['details']['volume_amplify'] = {
            'value': factors['volume_amplify'],
            'current_minute_vol': current_minute_vol,
            'avg_vol_30min': avg_vol_30min,
            'max_score': 20,
            'threshold': '优秀>5倍, 良好>3倍, 一般>2倍'
        }
        
        # 4. 计算分时均价线支撑 (10分)
        factors['avg_line_support'] = calculate_avg_line_support(stock, current_price, current_dt)
        factors['details']['avg_line_support'] = {
            'value': factors['avg_line_support'],
            'pct': factors['avg_line_support'] * 100,
            'max_score': 10,
            'threshold': '优秀>1%, 良好>0%',
            'interpretation': '价格高于均价的比例'
        }
        
        # 5. 计算大单比例 (10分)
        factors['big_order_ratio'] = calculate_active_buy_ratio(stock, current_dt)
        factors['details']['big_order_ratio'] = {
            'value': factors['big_order_ratio'],
            'pct': factors['big_order_ratio'] * 100,
            'max_score': 10,
            'threshold': '优秀>60%, 良好>50%'
        }
        
        # 6. 计算涨停距离 (0分)
        limit_price = get_limit_price(stock)
        if limit_price > 0:
            factors['gap_to_limit'] = (limit_price - current_price) / current_price
        factors['details']['gap_to_limit'] = {
            'value': factors['gap_to_limit'],
            'pct': factors['gap_to_limit'] * 100,
            'limit_price': limit_price,
            'max_score': 0,
            'threshold': '仅作参考',
            'interpretation': '距离涨停价的幅度'
        }
        
        # 7. 计算板块强度 (10分)
        factors['sector_strength'] = calculate_sector_strength(stock, current_dt)
        factors['details']['sector_strength'] = {
            'value': factors['sector_strength'],
            'pct': factors['sector_strength'] * 100,
            'max_score': 10,
            'threshold': '优秀>1%, 良好>0%',
            'interpretation': '板块平均涨跌幅'
        }
        
    except Exception as e:
        log.error(f"【增强因子计算出错】{stock}: {e}")
    
    return factors

def evaluate_stock_enhanced(factors):
    score = 0
    breakdown = {}
    
    # 1. 涨速因子评分 (25分)
    if factors['rise_speed'] > 0.015:
        score += 25
        breakdown['rise_speed'] = {'raw_score': 25, 'level': '优秀(>1.5%)'}
    elif factors['rise_speed'] > 0.01:
        score += 18
        breakdown['rise_speed'] = {'raw_score': 18, 'level': '良好(1%-1.5%)'}
    elif factors['rise_speed'] > 0.005:
        score += 10
        breakdown['rise_speed'] = {'raw_score': 10, 'level': '一般(0.5%-1%)'}
    else:
        breakdown['rise_speed'] = {'raw_score': 0, 'level': '不足(<0.5%)'}
    
    # 2. 量比因子评分 (25分)
    if factors['volume_ratio'] > 3:
        score += 25
        breakdown['volume_ratio'] = {'raw_score': 25, 'level': '优秀(>3倍)'}
    elif factors['volume_ratio'] > 2:
        score += 20
        breakdown['volume_ratio'] = {'raw_score': 20, 'level': '良好(2-3倍)'}
    elif factors['volume_ratio'] > 1.5:
        score += 10
        breakdown['volume_ratio'] = {'raw_score': 10, 'level': '一般(1.5-2倍)'}
    else:
        breakdown['volume_ratio'] = {'raw_score': 0, 'level': '不足(<1.5倍)'}
    
    # 3. 成交量放大倍数评分 (20分)
    if factors['volume_amplify'] > 5:
        score += 20
        breakdown['volume_amplify'] = {'raw_score': 20, 'level': '优秀(>5倍)'}
    elif factors['volume_amplify'] > 3:
        score += 15
        breakdown['volume_amplify'] = {'raw_score': 15, 'level': '良好(3-5倍)'}
    elif factors['volume_amplify'] > 2:
        score += 8
        breakdown['volume_amplify'] = {'raw_score': 8, 'level': '一般(2-3倍)'}
    else:
        breakdown['volume_amplify'] = {'raw_score': 0, 'level': '不足(<2倍)'}
    
    # 4. 分时均价线支撑评分 (10分)
    if factors['avg_line_support'] > 0.01:
        score += 10
        breakdown['avg_line_support'] = {'raw_score': 10, 'level': '优秀(>1%)'}
    elif factors['avg_line_support'] > 0:
        score += 5
        breakdown['avg_line_support'] = {'raw_score': 5, 'level': '良好(0-1%)'}
    else:
        breakdown['avg_line_support'] = {'raw_score': 0, 'level': '弱势(<0%)'}
    
    # 5. 大单比例评分 (10分)
    if factors['big_order_ratio'] > 0.6:
        score += 10
        breakdown['big_order_ratio'] = {'raw_score': 10, 'level': '优秀(>60%)'}
    elif factors['big_order_ratio'] > 0.5:
        score += 6
        breakdown['big_order_ratio'] = {'raw_score': 6, 'level': '良好(50-60%)'}
    elif factors['big_order_ratio'] > 0.3:
        score += 3
        breakdown['big_order_ratio'] = {'raw_score': 3, 'level': '一般(30-50%)'}
    else:
        breakdown['big_order_ratio'] = {'raw_score': 0, 'level': '不足(<30%)'}
    
    # 6. 涨停距离评分 (0分)
    breakdown['gap_to_limit'] = {'raw_score': 0, 'level': '仅参考(不参与评分)'}
    
    # 7. 板块强度评分 (10分)
    if factors['sector_strength'] > 0.01:
        score += 10
        breakdown['sector_strength'] = {'raw_score': 10, 'level': '优秀(>1%)'}
    elif factors['sector_strength'] > 0:
        score += 5
        breakdown['sector_strength'] = {'raw_score': 5, 'level': '良好(0-1%)'}
    else:
        breakdown['sector_strength'] = {'raw_score': 0, 'level': '一般(<0%)'}
    
    return score, breakdown

# ================== 原有首板函数（保持不变） ==================

def analyze_attack_quality(stock, context, use_yesterday=False):
    """
    【P0修复版】计算今日盘中或昨日攻击质量（满分65分）- 斜率30+回撤10+大单20+尾盘5
    【关键修复】use_yesterday=True时真正获取昨日09:30-15:00分钟线，修复SB选股时昨日攻击质量恒为0的bug
    """
    try:
        stock = str(stock)
        if use_yesterday:
            # 【P0修复】真正获取昨日分钟线
            yesterday_str = str(context.previous_date)
            min_data = get_price(stock, start_date=yesterday_str + ' 09:30:00',
                                end_date=yesterday_str + ' 15:00:00',
                                frequency='1m', fields=['close', 'volume', 'money', 'high', 'low'],
                                skip_paused=True)
            hist_day = attribute_history(stock, 1, '1d',
                                        ['close', 'volume', 'high_limit', 'money'],
                                        skip_paused=True)
            if min_data is None or len(min_data) < 3 or hist_day.empty:
                return 0, {'error': '昨日分钟数据不足', 'score': 0}
            total_volume = hist_day['volume'][0]
            total_money = hist_day['money'][0]
            high_limit = hist_day['high_limit'][0]
            # 昨日数据：尾盘量能用最后5分钟，封单用涨停时段最后30分钟模拟
            is_yesterday = True
        else:
            date_str = context.current_dt.strftime('%Y-%m-%d')
            current_time = context.current_dt.strftime('%H:%M:%S')
            min_data = get_price(stock, start_date=date_str + ' 09:30:00',
                                end_date=date_str + ' ' + current_time,
                                frequency='1m', fields=['close', 'volume', 'money', 'high', 'low'],
                                skip_paused=True)
            hist_day = attribute_history(stock, 1, '1d',
                                        ['close', 'volume', 'high_limit', 'money'],
                                        skip_paused=True)
            if hist_day.empty:
                return 0, {'error': '无昨日数据'}
            total_volume = hist_day['volume'][0]
            total_money = hist_day['money'][0]
            high_limit = hist_day['high_limit'][0]
            is_yesterday = False
        
        if min_data is None or len(min_data) < 3:
            return 0, {'error': '分钟数据不足', 'score': 0}
        
        yesterday_data = attribute_history(stock, 1, '1d', ['volume'], skip_paused=True)
        yesterday_vol = yesterday_data['volume'][0] if not yesterday_data.empty else 0
        
        # 【修改】使用最多10根，最少全部可用数据
        recent_n = min_data.iloc[-min(len(min_data), 10):]
        start_price = recent_n['close'].iloc[0]
        end_price = recent_n['close'].iloc[-1]
        minutes = len(recent_n)
        slope = (end_price - start_price) / start_price / minutes if start_price > 0 and minutes > 0 else 0
        slope_pct = slope * 100 * minutes  # 转换为总涨幅
        
        rolling_high = recent_n['close'].cummax()
        drawdowns = (recent_n['close'] - rolling_high) / rolling_high
        max_drawdown = drawdowns.min()
        
        big_order_mask = min_data['money'] > 1e6
        big_order_vol = min_data.loc[big_order_mask, 'volume'].sum()
        total_vol = min_data['volume'].sum()
        big_order_ratio = big_order_vol / total_vol if total_vol > 0 else 0
        
        if len(min_data) >= 5:
            last_5_vol = min_data['volume'].iloc[-5:].sum()
            total_vol_full = min_data['volume'].sum()
            final_5min_ratio = last_5_vol / total_vol_full if total_vol_full > 0 else 0
        elif len(min_data) > 0:
            last_5_vol = min_data['volume'].sum()
            total_vol_full = min_data['volume'].sum()
            final_5min_ratio = 1.0 if total_vol_full > 0 else 0
        else:
            final_5min_ratio = 0
        
        score = 0
        details = {
            'slope_per_min': slope,
            'slope_total_pct': slope_pct,
            'max_drawdown': max_drawdown,
            'max_drawdown_pct': max_drawdown * 100,
            'big_order_ratio': big_order_ratio,
            'big_order_pct': big_order_ratio * 100,
            'final_5min_ratio': final_5min_ratio,
            'final_5min_pct': final_5min_ratio * 100,
            'start_price': start_price,
            'end_price': end_price,
            'yesterday_vol': yesterday_vol,
            'is_yesterday': is_yesterday
        }
        
        # 1. 斜率评分 (30分)
        if 0.008 <= slope <= 0.015:
            score += 30
            details['slope_score'] = 30
            details['slope_level'] = '理想(0.8%-1.5%/分钟)'
        elif 0.005 <= slope < 0.008:
            score += 20
            details['slope_score'] = 20
            details['slope_level'] = '偏慢(0.5%-0.8%)'
        elif 0.015 < slope <= 0.025:
            score += 15
            details['slope_score'] = 15
            details['slope_level'] = '过快(1.5%-2.5%)'
        elif slope > 0.025:
            score += 8
            details['slope_score'] = 8
            details['slope_level'] = '急速(>2.5%)'
        else:
            details['slope_score'] = 0
            details['slope_level'] = '不足(<0.5%)'
            
        # 2. 回撤评分 (10分)
        if max_drawdown > -0.015:
            score += 10
            details['drawdown_score'] = 10
            details['drawdown_level'] = '优秀(<1.5%)'
        elif max_drawdown > -0.025:
            score += 6
            details['drawdown_score'] = 6
            details['drawdown_level'] = '良好(1.5%-2.5%)'
        elif max_drawdown > -0.04:
            score += 3
            details['drawdown_score'] = 3
            details['drawdown_level'] = '一般(2.5%-4%)'
        else:
            details['drawdown_score'] = 0
            details['drawdown_level'] = '较差(>4%)'
            
        # 3. 大单占比评分 (20分)
        if big_order_ratio > 0.5:
            score += 20
            details['big_order_score'] = 20
            details['big_order_level'] = '优秀(>50%)'
        elif big_order_ratio > 0.4:
            score += 15
            details['big_order_score'] = 15
            details['big_order_level'] = '良好(40%-50%)'
        elif big_order_ratio > 0.3:
            score += 10
            details['big_order_score'] = 10
            details['big_order_level'] = '一般(30%-40%)'
        elif big_order_ratio > 0.2:
            score += 5
            details['big_order_score'] = 5
            details['big_order_level'] = '偏弱(20%-30%)'
        else:
            details['big_order_score'] = 0
            details['big_order_level'] = '不足(<20%)'
            
        # 4. 尾盘量能评分 (5分)
        if final_5min_ratio > 0.20:
            score += 5
            details['final_vol_score'] = 5
            details['final_vol_level'] = '优秀(>20%)'
        elif final_5min_ratio > 0.15:
            score += 3
            details['final_vol_score'] = 3
            details['final_vol_level'] = '良好(15%-20%)'
        elif final_5min_ratio > 0.10:
            score += 2
            details['final_vol_score'] = 2
            details['final_vol_level'] = '一般(10%-15%)'
        else:
            details['final_vol_score'] = 0
            details['final_vol_level'] = '不足(<10%)'
        
        # 【P0修复】use_yesterday时，用分钟线涨停时段模拟封流比/封成比加分
        if is_yesterday:
            limit_mask = min_data['close'] >= high_limit * 0.998
            limit_minutes = min_data[limit_mask]
            if not limit_minutes.empty:
                # 模拟封流比：涨停时段最后30分钟成交额 / 流通市值（粗略）
                try:
                    last_30_limit = limit_minutes.iloc[-30:]
                    simulated_seal_money = (last_30_limit['close'] * last_30_limit['volume']).sum()
                    valuation = get_valuation(stock, start_date=yesterday_str, end_date=yesterday_str,
                                             fields=['circulating_market_cap'])
                    if not valuation.empty:
                        circ_cap = valuation['circulating_market_cap'].iloc[0] * 1e8
                        sim_fengliubi = simulated_seal_money / circ_cap if circ_cap > 0 else 0
                        details['simulated_fengliubi'] = sim_fengliubi
                        if sim_fengliubi > 0.01:
                            score += 3  # 昨日涨停有封单，额外加3分
                            details['yesterday_seal_score'] = 3
                        else:
                            details['yesterday_seal_score'] = 0
                except:
                    details['yesterday_seal_score'] = 0
        
        details['total_score'] = score
        details['max_possible'] = 65
        
        return score, details
    except Exception as e:
        return 0, {'error': str(e), 'score': 0}

def analyze_attack_wave(stock, context, window_minutes=5):
    """计算攻击波得分（0-20分）- 详细拆解版"""
    try:
        stock = str(stock)
        min_data = get_price(stock, end_date=context.current_dt, frequency='1m',
                            fields=['close', 'volume', 'money'], count=window_minutes+3, panel=False)
        if len(min_data) < 3:  # 【修改】从5放宽到3
            return 0, 0, {'error': '数据不足'}
        
        min_data['pct'] = min_data['close'].pct_change()
        min_data['vol_ma3'] = min_data['volume'].rolling(window=3, min_periods=1).mean()
        min_data['vol_ratio'] = min_data['volume'] / min_data['vol_ma3'].replace(0, np.nan)
        
        attack_score = 0
        consecutive = 0
        wave_count = 0
        wave_details = []
        
        for i in range(1, len(min_data)):
            curr_pct = min_data['pct'].iloc[i]
            curr_vol_ratio = min_data['vol_ratio'].iloc[i]
            if (curr_pct > 0.0015 and curr_vol_ratio > 1.3):
                consecutive += 1
                points = min(consecutive, 3)
                attack_score += points
                wave_details.append({
                    'idx': i,
                    'pct': curr_pct * 100,
                    'vol_ratio': curr_vol_ratio,
                    'points': points,
                    'consecutive': consecutive
                })
            elif curr_pct < -0.001:
                if consecutive > 0:
                    wave_count += 1
                consecutive = max(0, consecutive - 1)
                wave_details.append({
                    'idx': i,
                    'pct': curr_pct * 100,
                    'vol_ratio': curr_vol_ratio,
                    'points': 0,
                    'consecutive': consecutive,
                    'action': 'reset'
                })
        
        recent = min_data.iloc[-3:]
        avg_price = recent['money'].sum() / (recent['volume'].sum() + 1)
        day_open = get_current_data()[stock].day_open
        price_dev = (avg_price - day_open) / day_open if day_open > 0 else 0
        large_ratio = min(max(price_dev * 8, 0), 1.0)
        
        final_score = min(attack_score, 20)
        details = {
            'wave_count': wave_count,
            'consecutive_max': max([w['consecutive'] for w in wave_details]) if wave_details else 0,
            'price_deviation': price_dev,
            'large_ratio': large_ratio,
            'wave_details': wave_details[-3:] if len(wave_details) > 3 else wave_details,
            'raw_score': attack_score,
            'final_score': final_score
        }
        
        return final_score, large_ratio, details
    except Exception as e:
        return 0, 0, {'error': str(e)}

def calculate_intraday_strength(stock, context):
    """计算日内强度（满分35分）- 详细拆解版"""
    try:
        stock = str(stock)
        today_str = context.current_dt.strftime('%Y-%m-%d')
        min_data = get_price(stock, start_date=today_str, end_date=context.current_dt,
                            frequency='1m', fields=['high', 'low', 'close'], panel=False)
        if len(min_data) < 3:
            # 【P0修复】数据不足时基于已有数据计算真实强度，而非固定中值17.5
            if len(min_data) > 0:
                day_high = min_data['high'].max() if 'high' in min_data.columns else min_data['close'].max()
                day_low = min_data['low'].min() if 'low' in min_data.columns else min_data['close'].min()
                current = get_current_data()[stock].last_price
                if day_high > day_low:
                    strength = (current - day_low) / (day_high - day_low) * 35
                else:
                    strength = 17.5
                strength = max(0, min(35, strength))
                details = {
                    'day_high': day_high,
                    'day_low': day_low,
                    'current': current,
                    'range': day_high - day_low,
                    'position_in_range': (current - day_low) / (day_high - day_low) * 100 if day_high > day_low else 50,
                    'score': strength,
                    'interpretation': '数据不足(<3根)但基于已有数据计算真实强度',
                    'note': 'P0修复：不再返回固定17.5'
                }
                return strength, 0, details
            return 17.5, 0, {'error': '数据不足(完全无数据)'}
        
        day_high = min_data['high'].max()
        day_low = min_data['low'].min()
        current = get_current_data()[stock].last_price
        
        if day_high > day_low:
            strength = (current - day_low) / (day_high - day_low) * 35
        else:
            strength = 17.5
        
        strength = max(0, min(35, strength))
        
        details = {
            'day_high': day_high,
            'day_low': day_low,
            'current': current,
            'range': day_high - day_low,
            'position_in_range': (current - day_low) / (day_high - day_low) * 100 if day_high > day_low else 50,
            'score': strength,
            'interpretation': '价格位于当日高低点区间的位置（0=最低点，35=最高点）'
        }
        
        return strength, 0, details
    except Exception as e:
        return 17.5, 0, {'error': str(e)}

def check_break_avg_line(stock, context, lookback_minutes=8):
    """检查是否突破均线，返回(是否突破, 得分)"""
    try:
        stock = str(stock)
        min_data = get_price(stock, end_date=context.current_dt, frequency='1m',
                            fields=['close', 'volume', 'avg'], count=lookback_minutes, panel=False)
        if len(min_data) < 5:
            return False, 0
        for i in range(1, len(min_data)):
            curr_close = min_data['close'].iloc[i]
            curr_avg = min_data['avg'].iloc[i]
            prev_close = min_data['close'].iloc[i-1]
            prev_avg = min_data['avg'].iloc[i-1]
            if (curr_close > curr_avg) and (prev_close <= prev_avg):
                prev_vol = min_data['volume'].iloc[max(0, i-5):i].mean()
                if prev_vol > 0:
                    ratio = min_data['volume'].iloc[i] / prev_vol
                    if ratio > 1.5 and (curr_close / min_data['close'].iloc[0] - 1) < 0.06:
                        return True, 35
        latest = min_data.iloc[-1]
        if latest['close'] > latest['avg']:
            avg_vol = min_data['volume'].iloc[:-1].mean()
            if avg_vol > 0:
                ratio = latest['volume'] / avg_vol
                if ratio > 1.2:
                    return True, 35
        return False, 0
    except:
        return False, 0

def check_3d_buy_signal(stock, context):
    """
    【v2修改】7维评分+增强因子买入信号检查（满分320分）+ 详细拆解日志
    满分构成：竞价90 + 攻击质量65 + 攻击波20 + 日内强度35 + 大单10 = 220分
    增强因子100分 + rise_low_volume_v2(0~-15分) = 综合320分
    触发条件：7维>=130分且涨幅>=5%，或总分>=170分且涨幅>=5%
    【v2修改】09:30-09:35早盘极速通道（竞价>=70+涨幅>=5%，免分钟线，rise_risk<15）
    【v2修改】所有涨幅基于pre_close计算
    """
    signals = {}
    detailed_log = []
    
    try:
        stock = str(stock)
        minute = context.current_dt.minute
        hour = context.current_dt.hour

        current_data = get_current_data()
        current_price = current_data[stock].last_price
        day_open = current_data[stock].day_open
        
        # 【v2修改】涨幅基于昨日收盘价pre_close计算
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
        pre_close = hist['close'][0] if len(hist) > 0 else day_open
        current_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
        
        detailed_log.append(f"=== 首板评分详细拆解 [{stock}] {context.current_dt.strftime('%H:%M:%S')} ===")
        detailed_log.append(f"当前价格: {current_price:.2f}, 昨收: {pre_close:.2f}, 涨幅(基于昨收): {current_pct:.2f}%")
        
        # 维度1: 竞价评分 (90分制，含jd_factor_v2)
        if hasattr(g, 'sb_auction_scores') and stock in g.sb_auction_scores:
            auction_score, auction_details = g.sb_auction_scores[stock]
        else:
            auction_score, auction_details = 0, {'error': '无竞价缓存'}
        signals['auction_score'] = auction_score
        signals['auction_details'] = auction_details
        
        detailed_log.append(f"\n【维度1: 竞价评分】总分: {auction_score}/90")
        if 'error' not in auction_details:
            detailed_log.append(f"  ├─ 换手率评分: {auction_details.get('turnover_score', 0)}分 ({auction_details.get('turnover_level', 'N/A')})")
            detailed_log.append(f"  │   原始值: {auction_details.get('auction_turnover', 0):.2%}, 昨收: {auction_details.get('yesterday_close', 0):.2f}")
            detailed_log.append(f"  ├─ 量比评分: {auction_details.get('vol_ratio_score', 0)}分 ({auction_details.get('vol_ratio_level', 'N/A')})")
            detailed_log.append(f"  │   原始值: {auction_details.get('auction_vol_ratio', 0):.2f}倍")
            detailed_log.append(f"  ├─ 涨幅评分: {auction_details.get('chg_score', 0)}分 ({auction_details.get('chg_level', 'N/A')})")
            detailed_log.append(f"  │   原始值: {auction_details.get('auction_chg_pct', 0):.2f}%")
            detailed_log.append(f"  ├─ 委比评分: {auction_details.get('weibi_score', 0)}分 ({auction_details.get('weibi_level', 'N/A')})")
            detailed_log.append(f"  │   原始值: {auction_details.get('auction_weibi', 0):.1f}%")
            detailed_log.append(f"  ├─ 寒菱jd_factor_v2: {auction_details.get('jd_factor_v2', 0)}分")
            detailed_log.append(f"  │   明细: {auction_details.get('jd_details', {})}")
        else:
            detailed_log.append(f"  ├─ 错误: {auction_details.get('error', '未知')}")
        
        # 【v2修改】09:30-09:35早盘极速通道：竞价>=70 + 涨幅>=5% + rise_risk<15，完全跳过分钟线依赖
        is_super_early = (hour == 9 and minute >= 30 and minute <= 35)
        if is_super_early and auction_score >= 70 and current_pct >= 5.0:
            rise_risk, rise_risk_details = calculate_rise_risk(stock, context)
            if rise_risk < 15:
                should_buy = True
                trigger_reason = '早盘极速通道(竞价>=70,涨幅>=5%,rise_risk<15,免分钟线)'
                detailed_log.append(f"\n✓ 触发买入: {trigger_reason} | 竞价:{auction_score}, 涨幅:{current_pct:.1f}%, rise_risk:{rise_risk}")
                signals['trigger'] = trigger_reason
                for line in detailed_log:
                    log.info(line)
                return should_buy, auction_score + 100, signals  # 总分用竞价+100增强因子估算
            else:
                detailed_log.append(f"\n✗【极速拦截】rise_risk={rise_risk}>=15，防诱多拦截 | 竞价:{auction_score}, 涨幅:{current_pct:.1f}%")
        
        # 维度2: 今日攻击质量 (65分制)
        today_attack_quality, attack_details = analyze_attack_quality(stock, context)
        signals['today_attack_quality'] = today_attack_quality
        signals['attack_details'] = attack_details
        
        detailed_log.append(f"\n【维度2: 攻击质量】总分: {today_attack_quality}/65")
        if 'error' not in attack_details:
            detailed_log.append(f"  ├─ 斜率评分: {attack_details.get('slope_score', 0)}分 ({attack_details.get('slope_level', 'N/A')})")
            detailed_log.append(f"  │   原始值: {attack_details.get('slope_per_min', 0):.4f}/分钟, 总涨幅: {attack_details.get('slope_total_pct', 0):.2f}%")
            detailed_log.append(f"  ├─ 回撤评分: {attack_details.get('drawdown_score', 0)}分 ({attack_details.get('drawdown_level', 'N/A')})")
            detailed_log.append(f"  │   最大回撤: {attack_details.get('max_drawdown_pct', 0):.2f}%")
            detailed_log.append(f"  ├─ 大单评分: {attack_details.get('big_order_score', 0)}分 ({attack_details.get('big_order_level', 'N/A')})")
            detailed_log.append(f"  │   大单占比: {attack_details.get('big_order_pct', 0):.1f}%")
            detailed_log.append(f"  ├─ 尾盘量能评分: {attack_details.get('final_vol_score', 0)}分 ({attack_details.get('final_vol_level', 'N/A')})")
            detailed_log.append(f"  │   近5分钟占比: {attack_details.get('final_5min_pct', 0):.1f}%")
        else:
            detailed_log.append(f"  ├─ 错误: {attack_details.get('error', '未知')}")
        
        # 维度3: 攻击波 (20分制)
        attack_score, large_ratio, attack_wave_details = analyze_attack_wave(stock, context, window_minutes=5)
        signals['attack_wave'] = attack_score
        signals['attack_wave_details'] = attack_wave_details
        signals['large_order_ratio'] = large_ratio
        
        detailed_log.append(f"\n【维度3: 攻击波】得分: {attack_score}/20")
        if 'error' not in attack_wave_details:
            detailed_log.append(f"  ├─ 攻击波次数: {attack_wave_details.get('wave_count', 0)}")
            detailed_log.append(f"  ├─ 最大连续: {attack_wave_details.get('consecutive_max', 0)}")
            detailed_log.append(f"  └─ 价格偏离: {attack_wave_details.get('price_deviation', 0):.2%}")
        else:
            detailed_log.append(f"  └─ 错误: {attack_wave_details.get('error', '未知')}")
        
        # 维度4: 突破均线 (已删除)
        signals['break_avg'] = False
        signals['break_score'] = 0
        detailed_log.append(f"\n【维度4: 突破均线】已删除（原35分）→ 当前0分")
        
        # 维度5: 日内强度 (35分制)
        self_strength, _, strength_details = calculate_intraday_strength(stock, context)
        signals['intraday_strength'] = self_strength
        signals['intraday_details'] = strength_details
        
        detailed_log.append(f"\n【维度5: 日内强度】得分: {self_strength:.1f}/35")
        if 'error' not in strength_details:
            detailed_log.append(f"  ├─ 当日最高: {strength_details.get('day_high', 0):.2f}")
            detailed_log.append(f"  ├─ 当日最低: {strength_details.get('day_low', 0):.2f}")
            detailed_log.append(f"  ├─ 当前位置: {strength_details.get('position_in_range', 0):.1f}% (0=最低, 100=最高)")
            detailed_log.append(f"  └─ 解读: {strength_details.get('interpretation', 'N/A')}")
        else:
            detailed_log.append(f"  └─ 错误: {strength_details.get('error', '未知')}")
        
        # 维度6: 大单占比 (10分制)
        large_order_score = int(large_ratio * 10)
        signals['large_order_ratio'] = large_ratio
        signals['large_order_score'] = large_order_score
        
        detailed_log.append(f"\n【维度6: 大单占比】得分: {large_order_score}/10")
        detailed_log.append(f"  └─ 大单比例: {large_ratio*100:.1f}%")

        # 计算增强因子（满分100分）
        enhanced_factors = calculate_factors_enhanced(context, stock, current_price)
        enhanced_score, enhanced_breakdown = evaluate_stock_enhanced(enhanced_factors)
        signals['enhanced_score'] = enhanced_score
        signals['enhanced_factors'] = enhanced_factors
        signals['enhanced_breakdown'] = enhanced_breakdown
        
        detailed_log.append(f"\n【维度7: 增强因子】原始分: {enhanced_score:.1f}/100分")
        detailed_log.append(f"  ├─ 涨速: {enhanced_breakdown.get('rise_speed', {}).get('raw_score', 0)}分 (满分25) - {enhanced_breakdown.get('rise_speed', {}).get('level', 'N/A')}")
        detailed_log.append(f"  │   原始值: {enhanced_factors.get('details', {}).get('rise_speed', {}).get('pct', 0):.2f}%")
        detailed_log.append(f"  ├─ 量比: {enhanced_breakdown.get('volume_ratio', {}).get('raw_score', 0)}分 (满分25) - {enhanced_breakdown.get('volume_ratio', {}).get('level', 'N/A')}")
        detailed_log.append(f"  │   原始值: {enhanced_factors.get('details', {}).get('volume_ratio', {}).get('value', 0):.2f}倍")
        detailed_log.append(f"  ├─ 量放大: {enhanced_breakdown.get('volume_amplify', {}).get('raw_score', 0)}分 (满分20) - {enhanced_breakdown.get('volume_amplify', {}).get('level', 'N/A')}")
        detailed_log.append(f"  │   原始值: {enhanced_factors.get('details', {}).get('volume_amplify', {}).get('value', 0):.2f}倍")
        detailed_log.append(f"  ├─ 均价支撑: {enhanced_breakdown.get('avg_line_support', {}).get('raw_score', 0)}分 (满分10) - {enhanced_breakdown.get('avg_line_support', {}).get('level', 'N/A')}")
        detailed_log.append(f"  │   原始值: {enhanced_factors.get('details', {}).get('avg_line_support', {}).get('pct', 0):.2f}%")
        detailed_log.append(f"  ├─ 大单比例: {enhanced_breakdown.get('big_order_ratio', {}).get('raw_score', 0)}分 (满分10) - {enhanced_breakdown.get('big_order_ratio', {}).get('level', 'N/A')}")
        detailed_log.append(f"  │   原始值: {enhanced_factors.get('details', {}).get('big_order_ratio', {}).get('pct', 0):.1f}%")
        detailed_log.append(f"  ├─ 涨停距离: {enhanced_breakdown.get('gap_to_limit', {}).get('raw_score', 0)}分 (满分0,仅参考) - {enhanced_breakdown.get('gap_to_limit', {}).get('level', 'N/A')}")
        detailed_log.append(f"  │   原始值: {enhanced_factors.get('details', {}).get('gap_to_limit', {}).get('pct', 0):.2f}%")
        detailed_log.append(f"  └─ 板块强度: {enhanced_breakdown.get('sector_strength', {}).get('raw_score', 0)}分 (满分10) - {enhanced_breakdown.get('sector_strength', {}).get('level', 'N/A')}")
        detailed_log.append(f"      原始值: {enhanced_factors.get('details', {}).get('sector_strength', {}).get('pct', 0):.2f}%")
        
        # 【v2新增】上涨无量减分项 rise_low_volume_v2 (0~-15分)
        rise_lv_penalty, rise_lv_details = calculate_rise_low_volume_v2(stock, context)
        signals['rise_low_volume_v2'] = rise_lv_penalty
        signals['rise_low_volume_details'] = rise_lv_details
        
        detailed_log.append(f"\n【维度8: 上涨无量减分】rise_low_volume_v2: {rise_lv_penalty}分 (0~-15)")
        detailed_log.append(f"  └─ 级别: {rise_lv_details.get('level', 'N/A')} | 涨幅:{rise_lv_details.get('rise_pct', 0):.2f}% | 量比:{rise_lv_details.get('vol_ratio', 0):.2f}")
        
        # 计算总分（五维240分 + 增强100分 + 无量减分）【攻击波满分20，换手率满分20】
        five_dimension_sum = (auction_score + today_attack_quality + min(attack_score, 20) + 
                           self_strength + large_order_score)
        total_score = five_dimension_sum + enhanced_score + rise_lv_penalty
        
        signals['five_dimension_score'] = five_dimension_sum
        signals['current_pct'] = current_pct
        
        detailed_log.append(f"\n【总分汇总】")
        detailed_log.append(f"  ├─ 五维总分: {five_dimension_sum}/220 (竞价{auction_score}+攻击质量{today_attack_quality}+攻击波{min(attack_score, 20)}+日内强度{self_strength:.0f}+大单{large_order_score})")
        detailed_log.append(f"  ├─ 增强因子: {enhanced_score:.1f}/100")
        detailed_log.append(f"  ├─ 无量减分: {rise_lv_penalty}/-15")
        detailed_log.append(f"  └─ 综合总分: {total_score:.1f}/320")
        
        # 9:30-10:00早市低门槛通道
        is_early_morning = (hour == 9 and minute >= 30) or (hour == 10 and minute == 0)

        # 【v2修改】触发条件判断 - 新阈值：五维>=130，总分>=170，涨幅基于pre_close>=5%
        should_buy = False
        trigger_reason = ""

        # 早市低门槛通道（9:30-10:00）：五维>=90且涨幅>=7%且委比>=60%且rise_risk<15
        if is_early_morning:
            weibi_value, weibi_source = get_weibi_value(stock, context)
            rise_risk, _ = calculate_rise_risk(stock, context)
            if (current_pct >= 7.0) and (five_dimension_sum >= 90) and (weibi_value is not None and weibi_value >= 60) and (rise_risk < 15):
                should_buy = True
                trigger_reason = '早市低门槛通道(五维>=90,涨幅>=7%,委比>=60%,rise_risk<15)'
                detailed_log.append(f"\n✓ 触发买入: {trigger_reason} | 五维:{five_dimension_sum}, 涨幅:{current_pct:.1f}%, 委比:{weibi_value:.1f}%({weibi_source}), rise_risk:{rise_risk}")
            elif rise_risk >= 15:
                detailed_log.append(f"\n✗【早市拦截】rise_risk={rise_risk}>=15，防诱多拦截")

        # 条件1：五维>=130分
        if not should_buy and (current_pct >= 5.0) and (five_dimension_sum >= 130):
            should_buy = True
            trigger_reason = '五维高分直接触发(五维>=130且涨幅>=5%)'
            detailed_log.append(f"\n✓ 触发买入: {trigger_reason}")
        # 条件2：综合评分极高兜底（>=170分）
        elif not should_buy and (current_pct >= 5.0) and (total_score >= 170):
            should_buy = True
            trigger_reason = '综合评分兜底(总分>=170)'
            detailed_log.append(f"\n✓ 触发买入: {trigger_reason}")
        else:
            reasons = []
            if current_pct < 5.0:
                reasons.append(f"涨幅不足({current_pct:.1f}%<5%)")
            if five_dimension_sum < 130:
                reasons.append(f"五维分低({five_dimension_sum}<130)")
            if total_score < 170:
                reasons.append(f"总分偏低({total_score:.1f}<170)")
            detailed_log.append(f"\n✗ 未触发: {'; '.join(reasons)}")
        
        signals['trigger'] = trigger_reason if should_buy else '未触发'
        
        # 【修改】只在触发时输出详细拆解日志，避免未触发时日志淹没
        if should_buy:
            for line in detailed_log:
                log.info(line)
        
        return should_buy, total_score, signals
        
    except Exception as e:
        log.error("【3D买入信号错误】%s: %s" % (stock, str(e)))
        return False, 0, {'error': str(e)}

def check_yje_5d_buy_signal(stock, context):
    """
    【v2修改】【一进二】五维评分+增强因子买入信号检查（满分320分）
    满分构成：竞价90 + 攻击质量65 + 攻击波20 + 日内强度35 + 大单10 = 220分
    增强因子100分 + rise_low_volume_v2(0~-15分) = 综合320分
    触发条件：五维>=130分且涨幅>=5%，或总分>=170分且涨幅>=5%
    【v2修改】09:30-09:35早盘极速通道（竞价>=70+涨幅>=5%，免分钟线，rise_risk<15）
    【v2修改】所有涨幅基于pre_close计算
    """
    signals = {}
    detailed_log = []  # 【修复】补充定义，避免NameError

    try:
        stock = str(stock)
        hour = context.current_dt.hour
        minute = context.current_dt.minute
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        day_open = current_data[stock].day_open
        
        # 【v2修改】涨幅基于昨日收盘价pre_close计算
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
        pre_close = hist['close'][0] if len(hist) > 0 else day_open
        current_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0

        # 维度1: 竞价评分
        if hasattr(g, 'yje_auction_scores') and stock in g.yje_auction_scores:
            auction_score, _ = g.yje_auction_scores[stock]
        else:
            auction_score = 0
        signals['auction_score'] = auction_score

        # 【v2修改】09:30-09:35早盘极速通道：竞价>=70 + 涨幅>=5% + rise_risk<15，完全免分钟线
        is_super_early = (hour == 9 and minute >= 30 and minute <= 35)
        if is_super_early and auction_score >= 70 and current_pct >= 5.0:
            rise_risk, _ = calculate_rise_risk(stock, context)
            if rise_risk < 15:
                signals['trigger'] = '早盘极速通道(竞价>=70,涨幅>=5%,rise_risk<15,免分钟线)'
                signals['five_dimension_score'] = auction_score + 50  # 估算
                signals['total_score'] = auction_score + 150
                signals['current_pct'] = current_pct
                return True, signals['total_score'], signals
            else:
                signals['trigger'] = f'极速拦截(rise_risk={rise_risk}>=15)'
                return False, 0, signals

        # 维度2: 今日攻击质量
        today_attack_quality, attack_details = analyze_attack_quality(stock, context)
        signals['attack_details'] = attack_details
        signals['today_attack_quality'] = today_attack_quality

        # 维度3: 攻击波【满分20分】
        attack_score, large_ratio, attack_wave_details = analyze_attack_wave(stock, context, window_minutes=5)
        signals['attack_wave_details'] = attack_wave_details
        signals['attack_wave'] = attack_score

        # 维度4: 日内强度
        self_strength, _, strength_details = calculate_intraday_strength(stock, context)
        signals['intraday_details'] = strength_details
        signals['intraday_strength'] = self_strength

        # 维度5: 大单占比
        large_order_score = int(large_ratio * 10)
        signals['large_order_score'] = large_order_score

        # 增强因子
        enhanced_factors = calculate_factors_enhanced(context, stock, current_price)
        enhanced_score, enhanced_breakdown = evaluate_stock_enhanced(enhanced_factors)
        signals['enhanced_breakdown'] = enhanced_breakdown
        signals['enhanced_factors'] = enhanced_factors
        signals['enhanced_score'] = enhanced_score

        # 【v2新增】上涨无量减分项
        rise_lv_penalty, _ = calculate_rise_low_volume_v2(stock, context)
        signals['rise_low_volume_v2'] = rise_lv_penalty
        # 【修正】一进二不纳入换手率评分，五维满分恢复为220分
        # 计算总分（五维220分 + 增强100分 + 无量减分）【攻击波满分20】
        five_dimension_sum = (auction_score + today_attack_quality + min(attack_score, 20) + 
                           self_strength + large_order_score)
        total_score = five_dimension_sum + enhanced_score + rise_lv_penalty
        
        signals['five_dimension_score'] = five_dimension_sum
        signals['current_pct'] = current_pct
        
        # 9:30-10:00早市低门槛通道
        is_early_morning = (hour == 9 and minute >= 30) or (hour == 10 and minute == 0)

        # ========== 【修正】触发条件判断（含rise_risk强势豁免） ==========
        should_buy = False
        trigger_reason = ""

        # 【新增】强势股rise_risk豁免判定：真强势不因诱多拦截一票否决
        rise_risk_exempt = (five_dimension_sum >= 150) or (total_score >= 220) or (auction_score >= 80)

        # 早市低门槛通道（9:30-10:00）：五维>=90且涨幅>=7%且委比>=60%
        if is_early_morning:
            weibi_value, weibi_source = get_weibi_value(stock, context)
            rise_risk, _ = calculate_rise_risk(stock, context)
            
            meets_early_threshold = (current_pct >= 7.0) and (five_dimension_sum >= 90) and (weibi_value is not None and weibi_value >= 60)
            
            if meets_early_threshold:
                if rise_risk < 15 or rise_risk_exempt:
                    should_buy = True
                    if rise_risk >= 15 and rise_risk_exempt:
                        trigger_reason = f'早市低门槛通道-强势豁免(五维{five_dimension_sum},rise_risk{rise_risk})'
                        detailed_log.append(f"\n✓ 触发买入: {trigger_reason} | 五维:{five_dimension_sum}, 涨幅:{current_pct:.1f}%, 委比:{weibi_value:.1f}%, rise_risk:{rise_risk}(豁免)")
                    else:
                        trigger_reason = '早市低门槛通道(五维>=90,涨幅>=7%,委比>=60%,rise_risk<15)'
                        detailed_log.append(f"\n✓ 触发买入: {trigger_reason} | 五维:{five_dimension_sum}, 涨幅:{current_pct:.1f}%, 委比:{weibi_value:.1f}%({weibi_source}), rise_risk:{rise_risk}")
                else:
                    detailed_log.append(f"\n✗【早市拦截】rise_risk={rise_risk}>=15且不满足强势豁免(五维{five_dimension_sum}<150,总分{total_score:.1f}<220,竞价{auction_score}<80)，防诱多拦截")
            else:
                detailed_log.append(f"\n⚠【早市提示】rise_risk={rise_risk}，但低门槛条件未满足(涨幅{current_pct:.1f}%<7或五维{five_dimension_sum}<90或委比{weibi_value}<60)，继续走主条件")

        # 条件1：五维>=130分 且 涨幅>=5%（主逻辑）
        if not should_buy and (current_pct >= 5.0) and (five_dimension_sum >= 130):
            should_buy = True
            trigger_reason = '五维高分直接触发(五维>=130且涨幅>=5%)'
            detailed_log.append(f"\n✓ 触发买入: {trigger_reason}")

        # 条件2：综合评分极高兜底（>=170分）且 涨幅>=5%
        elif not should_buy and (current_pct >= 5.0) and (total_score >= 170):
            should_buy = True
            trigger_reason = '综合评分兜底(总分>=170)'
            detailed_log.append(f"\n✓ 触发买入: {trigger_reason}")
        else:
            reasons = []
            if current_pct < 5.0:
                reasons.append(f"涨幅不足({current_pct:.1f}%<5%)")
            if five_dimension_sum < 130:
                reasons.append(f"五维分低({five_dimension_sum}<130)")
            if total_score < 170:
                reasons.append(f"总分偏低({total_score:.1f}<170)")
            detailed_log.append(f"\n✗ 未触发: {'; '.join(reasons)}")
        
        signals['trigger'] = trigger_reason if should_buy else '未触发'

        # 【新增】触发时输出详细拆解日志
        if should_buy and detailed_log:
            for line in detailed_log:
                log.info(line)
        # ================================================================
        return should_buy, total_score, signals

    except Exception as e:
        log.error("【一进二5D买入信号错误】%s: %s" % (stock, str(e)))
        return False, 0, {'error': str(e)}

# ============================================================================
# 【新增】主动弱转强模块（ZRZQ）辅助函数
# ============================================================================

def find_first_limit_for_zrzq(stock, date_str):
    """查找股票最近一次非一字涨停的日期和价格"""
    try:
        stock = str(stock)
        hist = get_price(stock, end_date=date_str, frequency='daily',
                         fields=['close', 'high_limit', 'open', 'volume', 'money'], count=15, skip_paused=True, panel=False)
        if len(hist) < 10:
            return None, None, None, None
        last_idx = len(hist) - 1
        for i in range(last_idx - 1, 0, -1):
            close_price = hist['close'].iloc[i]
            high_limit = hist['high_limit'].iloc[i]
            open_price = hist['open'].iloc[i]
            prev_close = hist['close'].iloc[i-1]
            prev_limit = hist['high_limit'].iloc[i-1]
            if not (close_price >= high_limit * 0.998):
                continue
            if open_price >= high_limit * 0.995:
                continue
            if prev_close >= prev_limit * 0.998:
                continue
            consolidation_days = last_idx - i - 1
            if not (2 <= consolidation_days <= 8):
                continue
            yesterday_close = hist['close'].iloc[last_idx]
            yesterday_limit = hist['high_limit'].iloc[last_idx]
            if yesterday_close >= yesterday_limit * 0.998:
                continue
            first_limit_date = hist.index[i].strftime('%Y-%m-%d') if hasattr(hist.index[i], 'strftime') else str(hist.index[i])[:10]
            return first_limit_date, close_price, hist['volume'].iloc[i], hist['money'].iloc[i]
        return None, None, None, None
    except Exception as e:
        return None, None, None, None

def calculate_turnover_on_date(stock, date_str):
    try:
        stock = str(stock)
        df = get_price(stock, end_date=date_str, frequency='daily',
                       fields=['volume', 'close'], count=1, skip_paused=True, panel=False)
        if df.empty:
            return 0
        volume = df['volume'].iloc[-1]
        close_price = df['close'].iloc[-1]
        valuation = get_valuation(stock, start_date=date_str, end_date=date_str,
                                  fields=['circulating_market_cap'])
        if valuation.empty:
            return 0
        circ_cap = valuation['circulating_market_cap'].iloc[0] * 1e8
        if circ_cap > 0:
            return volume * close_price / circ_cap
        return 0
    except:
        return 0

def get_money_on_date(stock, date_str):
    try:
        stock = str(stock)
        df = get_price(stock, end_date=date_str, frequency='daily',
                       fields=['money'], count=1, skip_paused=True, panel=False)
        if not df.empty:
            return df['money'].iloc[-1]
        return 0
    except:
        return 0

def calculate_ma5_deviation(stock, date_str):
    try:
        stock = str(stock)
        hist = get_price(stock, end_date=date_str, frequency='daily',
                         fields=['close'], count=6, skip_paused=True, panel=False)
        if len(hist) < 6:
            return 999
        ma5 = hist['close'].iloc[-5:].mean()
        last_close = hist['close'].iloc[-1]
        if ma5 > 0:
            return abs(last_close - ma5) / ma5
        return 999
    except:
        return 999

def calculate_volume_shrinkage(stock, first_limit_date, current_date):
    try:
        stock = str(stock)
        first_data = get_price(stock, end_date=first_limit_date, frequency='daily',
                               fields=['volume'], count=1, skip_paused=True, panel=False)
        if first_data.empty:
            return 1.0
        first_volume = first_data['volume'].iloc[-1]
        current_data = get_price(stock, end_date=current_date, frequency='daily',
                                 fields=['volume'], count=1, skip_paused=True, panel=False)
        if current_data.empty:
            return 1.0
        current_volume = current_data['volume'].iloc[-1]
        if first_volume > 0:
            return current_volume / first_volume
        return 1.0
    except:
        return 1.0

def is_platform_consolidation(stock, first_limit_date, current_date, first_limit_price):
    try:
        stock = str(stock)
        hist = get_price(stock, start_date=first_limit_date, end_date=current_date,
                         frequency='daily', fields=['close', 'high', 'low'], skip_paused=True, panel=False)
        if len(hist) < 3:
            return False, 0
        consolidation_data = hist.iloc[1:]
        if len(consolidation_data) < 2:
            return False, 0
        max_high = consolidation_data['high'].max()
        min_low = consolidation_data['low'].min()
        if min_low < first_limit_price * 0.85:
            return False, 0
        if max_high > first_limit_price * 1.10:
            return False, 0
        amplitude = (max_high - min_low) / first_limit_price if first_limit_price > 0 else 1
        if amplitude > 0.15:
            return False, 0
        return True, len(consolidation_data)
    except:
        return False, 0

def calculate_10day_increase(stock, date_str):
    try:
        stock = str(stock)
        hist = get_price(stock, end_date=date_str, frequency='daily',
                         fields=['close'], count=11, skip_paused=True, panel=False)
        if len(hist) < 11:
            return 0
        first_close = hist['close'].iloc[0]
        last_close = hist['close'].iloc[-1]
        if first_close > 0:
            return (last_close - first_close) / first_close
        return 0
    except:
        return 0

def cleanup_zrzq_expired_stocks(context):
    try:
        current_date = context.current_dt.date()
        expired_stocks = []
        for stock, info in list(getattr(g, 'zrzq_first_limit_stocks', {}).items()):
            first_date_str = info.get('first_limit_date', '')
            if isinstance(first_date_str, str):
                try:
                    first_date = dt.datetime.strptime(first_date_str, '%Y-%m-%d').date()
                except:
                    continue
            else:
                first_date = first_date_str
            days_passed = (current_date - first_date).days if isinstance(current_date, dt.date) else 999
            if days_passed > 11:
                expired_stocks.append(stock)
        for stock in expired_stocks:
            g.zrzq_first_limit_stocks.pop(stock, None)
            g.zrzq_monitor_stocks.pop(stock, None)
        if expired_stocks:
            log.info(f"【ZRZQ-清理】清除{len(expired_stocks)}只过期监控股票")
    except Exception as e:
        log.error(f"【ZRZQ-清理错误】{str(e)}")

def check_rzq_5d_buy_signal(stock, context):
    """
    【v2修改】【弱转强】五维评分+增强因子买入信号检查
    触发条件：五维>=100分且涨幅>=3%，或总分>=130分且涨幅>=3%
    【v2修改】09:30-09:35早盘极速通道（竞价>=70+涨幅>=3%，免分钟线，rise_risk<15）
    【v2修改】所有涨幅基于pre_close计算
    """
    signals = {}

    try:
        stock = str(stock)
        hour = context.current_dt.hour
        minute = context.current_dt.minute
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        day_open = current_data[stock].day_open
        
        # 【v2修改】涨幅基于昨日收盘价pre_close计算
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
        pre_close = hist['close'][0] if len(hist) > 0 else day_open
        current_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0

        # 维度1: 竞价评分
        if hasattr(g, 'rzq_auction_scores') and stock in g.rzq_auction_scores:
            auction_score, _ = g.rzq_auction_scores[stock]
        else:
            auction_score = 0
        signals['auction_score'] = auction_score

        # 【v2修改】09:30-09:35早盘极速通道：竞价>=70 + 涨幅>=3% + rise_risk<15
        is_super_early = (hour == 9 and minute >= 30 and minute <= 35)
        if is_super_early and auction_score >= 70 and current_pct >= 3.0:
            rise_risk, _ = calculate_rise_risk(stock, context)
            if rise_risk < 15:
                signals['trigger'] = '早盘极速通道(竞价>=70,涨幅>=3%,rise_risk<15,免分钟线)'
                signals['five_dimension_score'] = auction_score + 40
                signals['total_score'] = auction_score + 100
                signals['current_pct'] = current_pct
                return True, signals['total_score'], signals
            else:
                signals['trigger'] = f'极速拦截(rise_risk={rise_risk}>=15)'
                return False, 0, signals

        # 维度2: 今日攻击质量
        today_attack_quality, attack_details = analyze_attack_quality(stock, context)
        signals['attack_details'] = attack_details
        signals['today_attack_quality'] = today_attack_quality

        # 维度3: 攻击波【满分20分】
        attack_score, large_ratio, attack_wave_details = analyze_attack_wave(stock, context, window_minutes=5)
        signals['attack_wave_details'] = attack_wave_details
        signals['attack_wave'] = attack_score

        # 维度4: 日内强度
        self_strength, _, strength_details = calculate_intraday_strength(stock, context)
        signals['intraday_details'] = strength_details
        signals['intraday_strength'] = self_strength

        # 维度5: 大单占比
        large_order_score = int(large_ratio * 10)
        signals['large_order_score'] = large_order_score


        # 增强因子
        enhanced_factors = calculate_factors_enhanced(context, stock, current_price)
        enhanced_score, enhanced_breakdown = evaluate_stock_enhanced(enhanced_factors)
        signals['enhanced_breakdown'] = enhanced_breakdown
        signals['enhanced_factors'] = enhanced_factors
        signals['enhanced_score'] = enhanced_score

        # 【v2新增】上涨无量减分项
        rise_lv_penalty, _ = calculate_rise_low_volume_v2(stock, context)
        signals['rise_low_volume_v2'] = rise_lv_penalty

        # 【修正】计算总分（五维220分 + 增强100分 + 无量减分）【攻击波满分20】
        five_dimension_sum = (auction_score + today_attack_quality + min(attack_score, 20) + 
                           self_strength + large_order_score)
        total_score = five_dimension_sum + enhanced_score + rise_lv_penalty

        signals['five_dimension_score'] = five_dimension_sum
        signals['total_score'] = total_score
        signals['current_pct'] = current_pct

        # 9:30-10:00早市低门槛通道
        is_early_morning = (hour == 9 and minute >= 30) or (hour == 10 and minute == 0)

        # 【v2修改】弱转强触发条件：五维>=100 或 总分>=130，涨幅>=3%
        should_buy = False
        trigger_reason = ""

        # 早市低门槛通道（9:30-10:00）：五维>=90且涨幅>=7%且委比>=60%且rise_risk<15
        if is_early_morning:
            weibi_value, weibi_source = get_weibi_value(stock, context)
            rise_risk, _ = calculate_rise_risk(stock, context)
            if (current_pct >= 7.0) and (five_dimension_sum >= 90) and (weibi_value is not None and weibi_value >= 60) and (rise_risk < 15):
                should_buy = True
                trigger_reason = '早市低门槛通道(五维>=90,涨幅>=7%,委比>=60%,rise_risk<15)'

        if not should_buy and (current_pct >= 3.0) and (five_dimension_sum >= 100):
            should_buy = True
            trigger_reason = '弱转强五维触发(五维>=100且涨幅>=3%)'
        elif not should_buy and (current_pct >= 3.0) and (total_score >= 130):
            should_buy = True
            trigger_reason = '弱转强综合评分兜底(总分>=130且涨幅>=3%)'

        signals['trigger'] = trigger_reason if should_buy else '未触发'

        return should_buy, total_score, signals

    except Exception as e:
        log.error("【弱转强5D买入信号错误】%s: %s" % (stock, str(e)))
        return False, 0, {'error': str(e)}

def check_sb_history_condition(stock, date_str):
    try:
        stock = str(stock)
        hist = get_price(stock, end_date=date_str, frequency='daily',
                         fields=['close', 'high_limit'], count=10, skip_paused=True)
        if hist is None or hist.empty:
            return False
        hl_count = (hist['close'] >= hist['high_limit'] * 0.998).sum()
        if hl_count > 0:
            return False
        return True
    except Exception as e:
        return False

def get_sb_candidate_pool(context, initial_list, date_str):
    log.info("========== 首板候选池构建 ==========")
    
    initial_list = [s for s in initial_list if not str(s).startswith(('300', '301'))]
    log.info(f"【首板-过滤创业板】剩余{len(initial_list)}只股票")
    
    candidates = []
    rejected = {'history_hl': 0, 'market_cap': 0, 'market_cap_total': 0, 'pe_invalid': 0,
                'avg_money_60d_low': 0, 'data_insufficient_60d': 0, 'price_change': 0,
                'amplitude': 0, 'volume_ratio': 0, 'ma_fail': 0, 'data_error': 0,
                'volume_ratio_5d': 0, 'ma20_slope': 0, 'vol_ma5_10': 0, 'net_buy': 0,
                'ma5_slope': 0, 'vol_ma5_slope': 0, 'yesterday_score_low': 0}
    
    for stock in initial_list:
        try:
            stock = str(stock)
            if not check_sb_history_condition(stock, date_str):
                rejected['history_hl'] += 1
                continue
            hist = get_price(stock, end_date=date_str, frequency='daily',
                             fields=['close', 'open', 'high', 'low', 'volume', 'money', 'high_limit'],
                             count=10, skip_paused=True)
            if hist is None or len(hist) < 5:
                rejected['data_error'] += 1
                continue
            last_close = hist['close'].iloc[-1]
            prev_close = hist['close'].iloc[-2] if len(hist) >= 2 else last_close
            yesterday_chg = (last_close - prev_close) / prev_close * 100 if prev_close > 0 else 0
            if yesterday_chg < 2.0 or yesterday_chg > 9.0:
                rejected['price_change'] += 1
                continue
            yesterday_high = hist['high'].iloc[-1]
            yesterday_low = hist['low'].iloc[-1]
            amplitude = (yesterday_high - yesterday_low) / prev_close * 100 if prev_close > 0 else 0
            if amplitude <= 2.0:
                rejected['amplitude'] += 1
                continue
            vol_yesterday = hist['volume'].iloc[-1]
            vol_ma5 = hist['volume'].iloc[-6:-1].mean() if len(hist) >= 6 else hist['volume'].mean()
            vol_ratio = vol_yesterday / vol_ma5 if vol_ma5 > 0 else 0
            if vol_ratio <= 1.5:
                rejected['volume_ratio'] += 1
                continue
            if len(hist) >= 5:
                ma5 = hist['close'].iloc[-5:].mean()
                if last_close < ma5 * 0.98:
                    rejected['ma_fail'] += 1
                    continue
            if len(hist) >= 4:
                recent_4d = hist.iloc[-4:]
                vol_ma5_recent = hist['volume'].rolling(5).mean()
                count_high_ratio = 0
                for i in range(-4, 0):
                    if abs(i) <= len(hist):
                        day_vol = hist['volume'].iloc[i]
                        day_ma5 = vol_ma5_recent.iloc[i-1] if i-1 >= -len(hist) else vol_ma5
                        if day_ma5 > 0 and day_vol / day_ma5 > 1.3:
                            count_high_ratio += 1
                if count_high_ratio < 2:
                    rejected['volume_ratio_5d'] += 1
                    continue
            if len(hist) >= 20:
                ma20_today = hist['close'].iloc[-20:].mean()
                ma20_yesterday = hist['close'].iloc[-21:-1].mean() if len(hist) >= 21 else ma20_today
                ma20_slope = (ma20_today - ma20_yesterday) / ma20_yesterday if ma20_yesterday > 0 else 0
                if ma20_slope < 0:
                    rejected['ma20_slope'] += 1
                    continue
            if len(hist) >= 10:
                vol_ma5_line = hist['volume'].iloc[-5:].mean()
                vol_ma10_line = hist['volume'].iloc[-10:].mean()
                if vol_ma5_line <= vol_ma10_line:
                    rejected['vol_ma5_10'] += 1
                    continue
            try:
                valuation = get_valuation(stock, start_date=context.previous_date,
                                         end_date=context.previous_date,
                                         fields=['market_cap', 'circulating_market_cap', 'pe_ratio'])
                if valuation.empty:
                    rejected['data_error'] += 1
                    continue
                market_cap = valuation['market_cap'].iloc[0]
                if market_cap < 50:
                    rejected['market_cap_total'] += 1
                    continue
                pe_ratio = valuation['pe_ratio'].iloc[0]
                if pe_ratio <= 0:
                    rejected['pe_invalid'] += 1
                    continue
                hist_60d = get_price(stock, end_date=date_str, frequency='daily',
                                    fields=['money'], count=60, skip_paused=True)
                if len(hist_60d) < 60:
                    rejected['data_insufficient_60d'] += 1
                    continue
                avg_money_60d = hist_60d['money'].mean()
                if avg_money_60d < 1e8:
                    rejected['avg_money_60d_low'] += 1
                    continue
                circ_cap = valuation['circulating_market_cap'].iloc[0]
                if circ_cap < 50 or circ_cap > 1500:
                    rejected['market_cap'] += 1
                    continue
            except Exception as e:
                rejected['data_error'] += 1
                continue
            
            # 【P0修复】使用真正的analyze_attack_quality计算昨日攻击质量（满分65分）
            try:
                yesterday_attack_quality, _ = analyze_attack_quality(stock, context, use_yesterday=True)
            except:
                yesterday_attack_quality = 0
            
            if 2 <= yesterday_chg <= 7:
                score_chg = 12 - abs(yesterday_chg - 4.5) * 1.5
            else:
                score_chg = max(0, 6 - abs(yesterday_chg - 4.5) * 1)
            if 1.5 <= vol_ratio <= 3.0:
                score_vol = 10 - abs(vol_ratio - 2.25) * 2
            else:
                score_vol = max(0, 5 - abs(vol_ratio - 2.25) * 1.5)
            if last_close > yesterday_low:
                body_ratio = (last_close - yesterday_low) / (yesterday_high - yesterday_low) if yesterday_high > yesterday_low else 0.5
                score_body = body_ratio * 8
            else:
                score_body = 4
            ma5_line = hist['close'].iloc[-5:].mean()
            ma5_prev = hist['close'].iloc[-6:-1].mean() if len(hist) >= 6 else ma5_line
            ma5_slope = (ma5_line - ma5_prev) / ma5_prev if ma5_prev > 0 else 0
            dist_ma5 = abs(last_close / ma5_line - 1) * 100
            score_ma = max(0, 5 - dist_ma5 * 0.5) + max(0, min(2, ma5_slope * 20))
            
            yesterday_total_score = score_chg + score_vol + score_body + score_ma + yesterday_attack_quality
            
            if yesterday_total_score <= 20:
                rejected['yesterday_score_low'] += 1
                continue
                
            candidates.append(stock)
        except Exception as e:
            rejected['data_error'] += 1
            continue
    log.info(f"【首板-候选池结果】共 {len(candidates)} 只股票进入候选池")
    log.info(f"【首板-过滤统计】昨日分数<=20: {rejected['yesterday_score_low']}只")
    return [str(s) for s in candidates]

def get_sb_stock_list_v2(context, initial_list, date_str, concept_pool):
    """
    [v2重构] 首板选股（概念过滤宽松化 + 候选池保底机制）
    修改点：
    1. 概念过滤失败时自动降级（扩展概念 -> 核心概念 -> 不过滤保底）
    2. 候选池保底：即使概念过滤后为空，也保留部分高分候选
    3. 监控池上限根据情绪周期动态调整
    """
    try:
        log.info("========== 首板模块选股流程(v2) ==========")

        # Step 1: 候选池构建（从独立initial_list）
        candidates = get_sb_candidate_pool(context, initial_list, date_str)
        if not candidates:
            log.warning("【首板选股v2】候选池为空，跳过")
            return []

        # Step 2: 概念过滤（三层降级策略）
        filtered_candidates = []

        # 尝试1：使用传入的概念池（扩展概念池，更宽松）
        if concept_pool:
            before_count = len(candidates)
            filtered_candidates = filter_by_concept(candidates, concept_pool)
            log.info("【首板v2-扩展概念过滤】%s只 -> %s只" % (before_count, len(filtered_candidates)))

        # 尝试2：如果扩展概念过滤后为空，使用核心概念池
        if not filtered_candidates and hasattr(g, 'concept_pool_core') and g.concept_pool_core:
            log.warning("【首板v2-降级】扩展概念过滤为空，降级为核心概念池")
            filtered_candidates = filter_by_concept(candidates, g.concept_pool_core)
            log.info("【首板v2-核心概念过滤】%s只 -> %s只" % (len(candidates), len(filtered_candidates)))

        # 尝试3：如果仍为空，取候选池评分top（保底机制）
        if not filtered_candidates:
            log.warning("【首板v2-保底】概念过滤后为空，启用候选池保底（取评分top）")
            scored_candidates = []
            for stock in candidates[:50]:
                try:
                    yq_score, _ = analyze_attack_quality(stock, context, use_yesterday=True)
                    scored_candidates.append((stock, yq_score))
                except:
                    scored_candidates.append((stock, 0))
            scored_candidates.sort(key=lambda x: x[1], reverse=True)
            filtered_candidates = [s[0] for s in scored_candidates[:20]]
            log.info("【首板v2-保底】取评分top%s只" % len(filtered_candidates))

        # Step 3: 动态监控池上限（根据情绪周期）
        sentiment_phase = getattr(g, 'sentiment_cache', {}).get('phase', 'unknown')
        if sentiment_phase in ['main', 'repair']:
            max_pool = getattr(g, 'sb_max_positions', 5) * 2
        elif sentiment_phase == 'freeze':
            max_pool = max(5, getattr(g, 'sb_max_positions', 5))
        else:
            max_pool = getattr(g, 'sb_max_positions', 5)

        # Step 4: 分数计算与排序
        g.sb_strength_scores = {}
        for stock in filtered_candidates:
            try:
                stock = str(stock)
                yq_score, _ = analyze_attack_quality(stock, context, use_yesterday=True)
                g.sb_strength_scores[stock] = {
                    'score': 20 + min(yq_score, 65),
                    'detail': '昨日攻击质量%s分' % yq_score
                }
            except:
                g.sb_strength_scores[stock] = {'score': 20, 'detail': '默认20分'}

        sorted_stocks = sorted(g.sb_strength_scores.items(),
                               key=lambda x: x[1]['score'], reverse=True)
        final_list = [s[0] for s in sorted_stocks[:min(max_pool, len(sorted_stocks))]]

        log.info("【首板选股结果v2】监控池%s只（上限%s，情绪%s）" % (len(final_list), max_pool, sentiment_phase))
        return [str(s) for s in final_list]
    except Exception as e:
        log.error("【首板选股重大错误v2】%s" % str(e))
        return []
def buy_sb_mode(context):
    current_time = context.current_dt.strftime('%H:%M:%S')
    # 确保pending_list即使为空列表也被创建，避免后续报错
    if not g.sb_stock_list:
        log.warning("【买入-首板模式】股票池为空，跳过")
        g.sb_pending_list = []
        g.sb_bought_list = []
        g.sb_weibi_bought = []
        return
    g.sb_auction_scores = {}
    time_now = context.current_dt.strftime('%H:%M')
    if time_now <= '09:30':
        log.info("【首板-竞价预计算】正在计算监控池竞价强度...")
        valid_count = 0
        for stock in g.sb_stock_list:
            try:
                stock = str(stock)
                score, details = get_auction_signal(stock, context)
                g.sb_auction_scores[stock] = (score, details)
                if score > 0:
                    valid_count += 1
                    log.info(f"【首板-竞价详情】{stock} | 总分:{score}/90 | 换手:{details.get('turnover_score',0)}({details.get('turnover_level','N/A')}) | "
                            f"量比:{details.get('vol_ratio_score',0)}({details.get('vol_ratio_level','N/A')}) | "
                            f"涨幅:{details.get('chg_score',0)}({details.get('chg_level','N/A')}) | "
                            f"委比:{details.get('weibi_score',0)}({details.get('weibi_level','N/A')}) | "
                            f"jd_v2:{details.get('jd_factor_v2',0)}")
            except Exception as e:
                g.sb_auction_scores[stock] = (0, {'error': str(e)})
        sorted_auction = sorted(g.sb_auction_scores.items(), key=lambda x: x[1][0], reverse=True)
        log.info(f"【首板-竞价预计算完成】共{len(g.sb_auction_scores)}只，有效评分{valid_count}只")
    else:
        log.info("【首板-竞价预计算】已过09:30，跳过竞价评分")
    
    # 确保这行无论如何都会执行
    g.sb_pending_list = [str(s) for s in g.sb_stock_list]
    g.sb_bought_list = []
    g.sb_weibi_bought = []
    one_word_count = sum(1 for s in g.sb_stock_list if is_one_word_limit(str(s), context))
    tradable_count = len(g.sb_stock_list) - one_word_count
    sb_value_per = context.portfolio.total_value * g.sb_max_ratio / g.sb_buy_max_positions
    
    # 【新增】打印首板股票池
    log.info("========== 首板股票池 ==========")
    current_data = get_current_data()
    for stock in g.sb_stock_list:
        try:
            name = current_data[str(stock)].name
            log.info(f"  {stock}({name})")
        except:
            log.info(f"  {stock}(未知)")
    
    log.info(f"========== 首板买入初始化（{current_time}）==========")
    log.info(f"【首板-开盘状态】监控池{len(g.sb_stock_list)}只 | 可交易{tradable_count}只 | 一字板{one_word_count}只")
    log.info(f"【首板-买入配置】最多买入{g.sb_buy_max_positions}只 | 单只金额{sb_value_per:.0f}元")

def check_sb_weibi_signal(context):
    """首板五维监控（9:30-11:00）- 满分320分制 + 详细拆解日志"""
    time_now = context.current_dt
    hour = time_now.hour
    minute = time_now.minute
    
    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)
    
    if not (is_morning or is_afternoon):
        return
    if minute == g.last_sb_weibi_minute:
        return
    g.last_sb_weibi_minute = minute
    
    # 强制初始化检查，如果不存在则尝试重新初始化
    if not hasattr(g, 'sb_pending_list') or g.sb_pending_list is None:
        if hasattr(g, 'sb_stock_list') and g.sb_stock_list:
            g.sb_pending_list = [str(s) for s in g.sb_stock_list]
            log.info(f"【首板-紧急初始化】sb_pending_list未创建，已从stock_list重建")
        else:
            return
    
    if not g.sb_pending_list:
        return
        
    current_data = get_current_data()
    current_sb_count = sum(1 for s in context.portfolio.positions.keys()
                          if g.position_modes.get(str(s)) == 'sb')
    available_slots = g.sb_buy_max_positions - current_sb_count
    if available_slots <= 0:
        return
    sb_value_per = context.portfolio.total_value * g.sb_max_ratio / g.sb_buy_max_positions
    monitor_list = [s for s in g.sb_pending_list
                    if str(s) not in context.portfolio.positions
                    and str(s) not in getattr(g, 'sb_bought_list', [])
                    and str(s) not in getattr(g, 'sb_weibi_bought', [])
                    and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not monitor_list:
        return
    log.info(f"【首板-五维监控-{time_now.strftime('%H:%M:%S')}】监控{len(monitor_list)}只 | 槽位{available_slots}")
    bought_this_round = 0
    for stock in monitor_list:
        try:
            stock = str(stock)
            if is_one_word_limit(stock, context):
                continue

            # 【新增】过滤创业板/科创板
            if is_growth_board(stock):
                continue
            if current_sb_count >= g.sb_buy_max_positions:
                break
            current_price = current_data[stock].last_price
            day_open = current_data[stock].day_open
            
            # 【v2修改】涨幅基于昨日收盘价pre_close计算
            hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
            pre_close = hist['close'][0] if len(hist) > 0 else day_open
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
            
            should_buy, total_score, signals = check_3d_buy_signal(stock, context)
            
            # ========== 【新增】拦截后二次复活机制（3.5分钟窗口） ==========
            blocked_info = getattr(g, 'sb_blocked_by_rise_risk', {}).get(stock)
            if not should_buy and blocked_info:
                minutes_since = (context.current_dt - blocked_info['time']).total_seconds() / 60
                if minutes_since <= 3.5:
                    rise_risk_now, _ = calculate_rise_risk(stock, context)
                    five_d_now = signals.get('five_dimension_score', 0)
                    total_now = total_score
                    pct_now = signals.get('current_pct', 0)
                    if rise_risk_now < 15 and (pct_now >= 5.0) and (five_d_now >= 130 or total_now >= 170):
                        should_buy = True
                        signals['trigger'] = f'二次复活-rise_risk回落({rise_risk_now:.0f}<15)'
                        log.info(f"【首板-二次复活】{context.current_dt.strftime('%H:%M:%S')} | {stock} | "
                                f"rise_risk从{blocked_info.get('rise_risk','?')}回落到{rise_risk_now:.0f}，五维{five_d_now}/总分{total_now:.1f}，触发复活买入！")
                        g.sb_blocked_by_rise_risk.pop(stock, None)
                else:
                    g.sb_blocked_by_rise_risk.pop(stock, None)
            
            # 成功触发时清理拦截记录
            if should_buy:
                g.sb_blocked_by_rise_risk.pop(stock, None)
            
            # 记录本次被rise_risk拦截的情况（供下次复活）
            if not should_buy and signals.get('trigger') == '未触发':
                five_d = signals.get('five_dimension_score', 0)
                total_s = total_score
                pct = signals.get('current_pct', 0)
                if (pct >= 5.0) and (five_d >= 130 or total_s >= 170):
                    rise_risk_now, _ = calculate_rise_risk(stock, context)
                    if rise_risk_now >= 15:
                        g.sb_blocked_by_rise_risk[stock] = {
                            'time': context.current_dt,
                            'rise_risk': rise_risk_now,
                            'five_d': five_d,
                            'total': total_s
                        }
                        log.info(f"【首板-拦截记录】{context.current_dt.strftime('%H:%M:%S')} | {stock} | "
                                f"rise_risk={rise_risk_now}拦截，五维{five_d}/总分{total_s:.1f}已达标，进入3分钟复活观察")
            # ================================================================
            
            
            # 【新增】SB深度复盘日志（每1分钟或触发时）
            try:
                auction_score = signals.get('auction_score', 0)
                attack_score = signals.get('today_attack_quality', 0)
                attack_details = signals.get('attack_details', {}) or {}
                wave_score = signals.get('attack_wave', 0)
                wave_details = signals.get('attack_wave_details', {}) or {}
                strength_score = signals.get('intraday_strength', 0)
                strength_details = signals.get('intraday_details', {}) or {}
                large_score = signals.get('large_order_score', 0)
                enhanced_score = signals.get('enhanced_score', 0)
                enhanced_breakdown = signals.get('enhanced_breakdown', {}) or {}
                five_d = signals.get('five_dimension_score', 0)
                rise_lv = signals.get('rise_low_volume_v2', 0)
                    
                slope = attack_details.get('slope_per_min', 0) if isinstance(attack_details, dict) else 0
                drawdown = attack_details.get('max_drawdown_pct', 0) if isinstance(attack_details, dict) else 0
                big_pct = attack_details.get('big_order_pct', 0) if isinstance(attack_details, dict) else 0
                final_pct = attack_details.get('final_5min_pct', 0) if isinstance(attack_details, dict) else 0
                    
                wave_raw = wave_details.get('raw_score', 0) if isinstance(wave_details, dict) else 0
                wave_con = wave_details.get('consecutive_max', 0) if isinstance(wave_details, dict) else 0
                wave_dev = wave_details.get('price_deviation', 0) if isinstance(wave_details, dict) else 0
                wave_large = wave_details.get('large_ratio', 0) if isinstance(wave_details, dict) else 0
                    
                day_high = strength_details.get('day_high', 0) if isinstance(strength_details, dict) else 0
                day_low = strength_details.get('day_low', 0) if isinstance(strength_details, dict) else 0
                day_curr = strength_details.get('current', 0) if isinstance(strength_details, dict) else 0
                day_pos = strength_details.get('position_in_range', 0) if isinstance(strength_details, dict) else 0
                    
                es = enhanced_breakdown
                speed_s = es.get('rise_speed', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                vol_s = es.get('volume_ratio', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                amp_s = es.get('volume_amplify', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                avg_s = es.get('avg_line_support', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                sector_s = es.get('sector_strength', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                    
                trigger_flag = "✅" if should_buy else "❌"
                trigger_text = signals.get('trigger', '未触发')
                    
                log.info(f"【SB-深度复盘】{time_now.strftime('%H:%M:%S')} | {stock}({current_data[stock].name}) | 涨幅(昨收):{rise_pct:.2f}% | "
                            f"竞价:{auction_score} | "
                            f"攻质:{attack_score}(斜{slope:.4f},撤{drawdown:.2f}%,大{big_pct:.2f}%,尾{final_pct:.2f}%) | "
                            f"攻波:{wave_score}(原{wave_raw},连{wave_con},偏{wave_dev:.2%},大{wave_large:.2f}) | "
                            f"强度:{strength_score:.1f}(高{day_high:.2f}/低{day_low:.2f}/当{day_curr:.2f}/位{day_pos:.1f}%) | "
                            f"大单:{large_score}(比{wave_large:.2f}) | "
                            f"增强:{enhanced_score:.1f}(速{speed_s}/量{vol_s}/放{amp_s}/均{avg_s}/板{sector_s}) | "
                            f"无量减:{rise_lv} | "
                            f"五维:{five_d}/220 | 总分:{total_score:.1f}/320 | "
                            f"触发:{trigger_flag}{trigger_text}")
                    
                log.info(f"【SB-汇总】{stock} | 综合:{total_score:.1f} | 五维:{five_d}/220 | "
                            f"竞价:{auction_score} | 攻质:{attack_score} | 攻波:{wave_score} | "
                            f"强度:{strength_score:.0f} | 大单:{large_score} | 增强:{enhanced_score:.1f} | 无量:{rise_lv} | "
                            f"触发:{trigger_text}")
            except Exception as e:
                log.error(f"【SB-深度复盘错误】{stock}: {e}")     
               
            
            if should_buy:
                amount = int(sb_value_per / current_price / 100) * 100
                actual_value = amount * current_price
                if context.portfolio.available_cash < actual_value or amount <= 0:
                    continue
                log.info(f"【首板-评分买入】{stock}({current_data[stock].name}) | "
                        f"价格:{current_price:.2f} | 涨幅(昨收):{rise_pct:.1f}% | "
                        f"总分:{total_score}/320 | 五维:{signals.get('five_dimension_score',0)}/220 | "
                        f"原因:{signals.get('trigger', '未知')}")
                order_target_value(stock, sb_value_per)
                g.position_modes[stock] = 'sb'
                g.today_bought[stock] = current_price
                g.sb_bought_list.append(stock)

                # 【新增】记录买入
                g.buy_records[stock] = {
                    'time': context.current_dt,
                    'price': current_price,
                    'mode': 'sb',
                    'reason': signals.get('trigger', '未知'),
                    'score': total_score
                }
                g.sb_weibi_bought.append(stock)
                current_sb_count += 1
                bought_this_round += 1
                if current_sb_count >= g.sb_buy_max_positions:
                    break
        except Exception as e:
            log.error(f"【首板-评分错误】{stock}: {str(e)}")

def check_sb_compatibility_buy(context):
    """
    首板兜底买入（7%+技术形态）- 增强因子验证 + 详细日志
    【v2修改】攻击质量>=20 或 涨幅>=7% 满足其一即通过，增强>=50，涨幅基于pre_close
    【v2新增】rise_low_volume_v2检查，严重无量(-15)时阻止买入
    """
    time_now = context.current_dt
    hour = time_now.hour
    minute = time_now.minute
    
    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)
    
    if not (is_morning or is_afternoon):
        return
    if not hasattr(g, 'sb_pending_list') or not g.sb_pending_list:
        return
    current_data = get_current_data()
    sb_value_per = context.portfolio.total_value * g.sb_max_ratio / g.sb_buy_max_positions
    current_sb_count = sum(1 for s in context.portfolio.positions.keys()
                          if g.position_modes.get(str(s)) == 'sb')
    available_slots = g.sb_buy_max_positions - current_sb_count
    if available_slots <= 0:
        return
    compat_list = [str(s) for s in g.sb_pending_list
                   if str(s) not in context.portfolio.positions
                   and str(s) not in getattr(g, 'sb_bought_list', [])
                   and str(s) not in getattr(g, 'sb_weibi_bought', [])
                   and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not compat_list:
        return
    current_time = context.current_dt.strftime('%H:%M:%S')
    for stock in compat_list:
        try:
            stock = str(stock)
            if is_one_word_limit(stock, context):
                continue

            # 【新增】过滤创业板/科创板
            if is_growth_board(stock):
                continue
            if current_sb_count >= g.sb_buy_max_positions:
                return
            current_price = current_data[stock].last_price
            # 涨幅基于昨日收盘价计算，门槛7%
            hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
            pre_close = hist['close'][0] if len(hist) > 0 else current_price
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
            if not (7.0 <= rise_pct < 9.5):
                continue
            
            # 【新增】检查是否已持仓
            if stock in context.portfolio.positions:
                continue
            
            # 【新增】检查是否已买入
            if stock in g.sb_weibi_bought:
                continue
            
            today_attack_quality, attack_details = analyze_attack_quality(stock, context)
            
            # 兜底买入也检查增强因子
            enhanced_factors = calculate_factors_enhanced(context, stock, current_price)
            enhanced_score, enhanced_breakdown = evaluate_stock_enhanced(enhanced_factors)
            
            # 【v2新增】检查上涨无量
            rise_lv_penalty, rise_lv_details = calculate_rise_low_volume_v2(stock, context)
            
            # 【v2修改】攻击质量>=20 或 涨幅>=7% 满足其一即通过
            if today_attack_quality < 20 and rise_pct < 7.0:
                log.info(f"【首板-兜底跳过】{stock} 攻击质量{today_attack_quality}<20且涨幅{rise_pct:.2f}%<7%")
                continue
            if enhanced_score < 50:
                log.info(f"【首板-兜底跳过】{stock} 增强因子{enhanced_score:.1f}<50")
                continue
            if rise_lv_penalty <= -10:
                log.info(f"【首板-兜底跳过】{stock} 上涨无量{rise_lv_penalty}分({rise_lv_details.get('level')})，诱多拦截")
                continue
            
            # 输出详细拆解
            log.info(f"【首板-兜底买入详情】{stock}({current_data[stock].name})")
            log.info(f"  ├─ 涨幅: {rise_pct:.2f}% (基于昨收，要求7%-9.5%)")
            log.info(f"  ├─ 攻击质量: {today_attack_quality}分 (要求>=20, 或涨幅>=7%免)")
            log.info(f"  │   斜率评分:{attack_details.get('slope_score',0)} 回撤:{attack_details.get('drawdown_score',0)} 大单:{attack_details.get('big_order_score',0)} 尾盘:{attack_details.get('final_vol_score',0)}")
            log.info(f"  ├─ 增强因子: {enhanced_score:.1f}分 (要求>=50)")
            log.info(f"  │   涨速:{enhanced_breakdown.get('rise_speed',{}).get('raw_score',0):.1f} 量比:{enhanced_breakdown.get('volume_ratio',{}).get('raw_score',0):.1f} 量放大:{enhanced_breakdown.get('volume_amplify',{}).get('raw_score',0):.1f}")
            log.info(f"  └─ 无量减分: {rise_lv_penalty}分 ({rise_lv_details.get('level', 'N/A')})")
                
            amount = int(sb_value_per / current_price / 100) * 100
            actual_value = amount * current_price
            if context.portfolio.available_cash < actual_value or amount <= 0:
                continue
            log.info(f"【首板-7%兜底买入（基于昨收）】{current_time} | {stock}({current_data[stock].name}) | "
                    f"涨幅:{rise_pct:.2f}% | 今日攻击质量:{today_attack_quality}分 | 增强因子:{enhanced_score:.1f} | 无量:{rise_lv_penalty}")
            order_target_value(stock, sb_value_per)
            g.position_modes[stock] = 'sb'
            g.today_bought[stock] = current_price
            g.sb_bought_list.append(stock)
            g.sb_weibi_bought.append(stock)
            current_sb_count += 1
            if current_sb_count >= g.sb_buy_max_positions:
                return
        except Exception as e:
            log.error(f"【首板-兜底错误】{stock}: {str(e)}")

def record_mode_trade_result(context, stock, mode, profit_pct):
    """
    [新增] 记录各模式的交易结果，用于动态优先级调整
    调用时机：建议在每次卖出后调用
    参数：
        context: 策略上下文
        stock: 股票代码
        mode: 'sb' | 'yje' | 'rzq' | 'zrzq'
        profit_pct: 盈亏百分比
    """
    mode_key = '%s_trade_stats' % mode
    if not hasattr(g, mode_key):
        setattr(g, mode_key, [])
    stats = getattr(g, mode_key)
    stats.append({
        'date': context.current_dt.date(),
        'stock': stock,
        'profit_pct': profit_pct,
        'success': profit_pct > 0
    })
    while len(stats) > 20:
        stats.pop(0)

def after_trading_end(context):
    """盘后处理"""
    current_time = context.current_dt.strftime('%H:%M:%S')
    log.info(f"========== 盘后处理（{current_time}）==========")
    cleanup_zrzq_expired_stocks(context)
    total_profit = 0
    for stock, position in context.portfolio.positions.items():
        stock = str(stock)
        try:
            current_data = get_current_data()
            current_price = current_data[stock].last_price
            avg_cost = position.avg_cost
            if avg_cost > 0:
                profit_pct = (current_price - avg_cost) / avg_cost * 100
                total_profit += profit_pct
        except:
            continue
    log.info(f"【盘后统计】当日持仓平均盈亏: {total_profit:.2f}%")
    log.info("========== 盘后处理完成 ==========")

def record_sb_buy(context, stock, price, amount, value):
    stock = str(stock)
    commission = max(value * 0.0003, 5)
    total_cost = value + commission
    record = {
        'type': 'buy', 'date': context.current_dt.date(), 'stock': stock,
        'name': get_security_info(stock).display_name, 'price': round(price, 2),
        'amount': amount, 'value': round(value, 2), 'commission': round(commission, 2),
        'total_cost': round(total_cost, 2), 'mode': 'sb'
    }
    g.sb_trade_log.append(record)
    log.info(f"【首板-买入记录】{stock}({record['name']}) | 价格:{record['price']} | 市值:{record['value']}元")

def record_sb_sell(context, stock, reason, sell_price):
    stock = str(stock)
    position = context.portfolio.positions.get(stock)
    if not position or position.total_amount == 0:
        return
    buy_record = None
    for log_entry in reversed(g.sb_trade_log):
        if log_entry['stock'] == stock and log_entry['type'] == 'buy':
            buy_record = log_entry
            break
    if not buy_record:
        order_target(stock, 0)
        g.position_modes.pop(stock, None)
        g.sell_conditions.pop(stock, None)
        return
    sell_value = sell_price * position.total_amount
    commission = max(sell_value * 0.0003, 5)
    tax = sell_value * 0.001
    total_fee = commission + tax
    net_proceeds = sell_value - total_fee
    cost_value = buy_record['total_cost']
    net_profit = net_proceeds - cost_value
    profit_pct = (net_profit / cost_value) * 100 if cost_value else 0
    hold_time = "当日"
    if buy_record['date'] != context.current_dt.date():
        hold_days = (context.current_dt.date() - buy_record['date']).days
        hold_time = f"{hold_days}日"
    record = {
        'type': 'sell', 'date': context.current_dt.date(), 'stock': stock,
        'name': get_security_info(stock).display_name, 'sell_price': round(sell_price, 2),
        'amount': position.total_amount, 'sell_value': round(sell_value, 2),
        'commission': round(commission, 2), 'tax': round(tax, 2),
        'net_profit': round(net_profit, 2), 'profit_pct': round(profit_pct, 2),
        'reason': reason, 'mode': 'sb', 'hold_time': hold_time
    }
    g.sb_trade_log.append(record)
    log.info(f"【首板-卖出记录】{stock}({record['name']}) | 原因:{reason} | 盈亏:{profit_pct:.2f}%")
    order_target(stock, 0)

    # 【新增】委托失败保护
    if stock in context.portfolio.positions and context.portfolio.positions[stock].total_amount > 0:
        log.info(f"【卖出委托失败】{stock} 持仓仍在，保留模式标签")
    else:
        g.position_modes.pop(stock, None)
        g.sell_conditions.pop(stock, None)

def print_sb_trade_summary(context):
    if not g.sb_trade_log:
        log.info("【首板-交易汇总】今日无首板交易记录")
        return
    log.info("========== 首板交易汇总 ==========")
    buy_records = [x for x in g.sb_trade_log if x['type'] == 'buy']
    sell_records = [x for x in g.sb_trade_log if x['type'] == 'sell']
    log.info(f"总买入次数: {len(buy_records)} 次 | 总卖出次数: {len(sell_records)} 次")
    if sell_records:
        profit_count = sum(1 for x in sell_records if x['net_profit'] > 0)
        win_rate = profit_count / len(sell_records) * 100
        total_profit = sum(x['net_profit'] for x in sell_records)
        log.info(f"胜率: {profit_count}/{len(sell_records)} = {win_rate:.1f}%")
        log.info(f"总净盈亏: {total_profit:.2f}元")

# ============================================================================
# 第四部分：弱转强模块（RZQ）- 已添加40%资金硬上限
# ============================================================================

def calculate_mainline_score_optimized(stock, context):
    try:
        stock = str(stock)
        stock_info = get_security_info(stock)
        if stock_info and stock_info.concepts and len(stock_info.concepts) > 0:
            return 2
        else:
            return 0
    except:
        return 2

def get_factor_filter_df(context, stock_list, jqfactor, sort):
    stock_list = [str(s) for s in stock_list]
    if len(stock_list) != 0:
        yesterday = context.previous_date
        score_list = get_factor_values(stock_list, jqfactor, end_date=yesterday,
                                       count=1)[jqfactor].iloc[0].tolist()
        df = pd.DataFrame(index=stock_list, data={'score': score_list}).dropna()
        df = df.sort_values(by='score', ascending=sort)
    else:
        df = pd.DataFrame(index=[], data={'score': []})
    return df



# ============================================================================
# 【新增】换手率计算与评分（弱转强/主动弱转强共用）
# ============================================================================

def calculate_5d_avg_turnover(stock, date_str):
    """
    计算昨日（炸板日）往前5日平均换手率
    返回: (avg_turnover: float, data_count: int)
    """
    try:
        stock = str(stock)
        hist = get_price(stock, end_date=date_str, frequency='daily',
                         fields=['volume', 'close'], count=6, skip_paused=True)
        if len(hist) < 6:
            return 999, 0
        valuation = get_valuation(stock, start_date=date_str, end_date=date_str,
                                  fields=['circulating_market_cap'])
        if valuation.empty:
            return 999, 0
        circ_cap = valuation['circulating_market_cap'].iloc[0] * 1e8
        prev_5d = hist.iloc[:-1]
        turnovers = []
        for i in range(len(prev_5d)):
            vol = prev_5d['volume'].iloc[i]
            close = prev_5d['close'].iloc[i]
            turnover = (vol * close) / circ_cap if circ_cap > 0 else 0
            turnovers.append(turnover)
        avg_turnover = sum(turnovers) / len(turnovers) if turnovers else 0
        return avg_turnover, len(turnovers)
    except Exception as e:
        return 999, 0


def calculate_turnover_score(stock, context):
    """
    低换手率评分（满分20分）：换手率越低，筹码锁定越好，主力控盘度越高
    """
    try:
        stock = str(stock)
        date_str = context.current_dt.strftime('%Y-%m-%d')
        avg_turnover, _ = calculate_5d_avg_turnover(stock, date_str)
        if avg_turnover <= 0.02:
            score = 20
        elif avg_turnover <= 0.03:
            score = 17
        elif avg_turnover <= 0.05:
            score = 14
        elif avg_turnover <= 0.08:
            score = 10
        elif avg_turnover <= 0.12:
            score = 5
        else:
            score = 0
        return score, {
            'avg_turnover_5d_pct': round(avg_turnover * 100, 2),
            'score': score,
            'max_score': 20
        }
    except Exception as e:
        return 0, {'error': str(e), 'score': 0}



# ============================================================================
# 【新增】弱转强盘前过滤：上涨无量诱多识别
# ============================================================================

def check_rise_low_volume_filter(stock, date_str, lookback_days=20, high_lookback=60, threshold=0.9, high_threshold=0.8):
    """
    【盘前过滤】上涨无量诱多识别（弱转强专用）
    昨日炸板量 vs 近lookback_days最大量 / 历史高点区间量能
    返回: (is_valid: bool, details: dict)
    """
    try:
        stock = str(stock)
        yesterday_data = attribute_history(stock, 1, '1d', ['volume', 'close'], skip_paused=True)
        if yesterday_data.empty:
            return True, {'error': '无昨日数据', 'is_valid': True}
        yesterday_vol = int(yesterday_data['volume'][0])
        hist = get_price(stock, end_date=date_str, frequency='daily',
                         fields=['volume', 'close', 'high'], count=lookback_days + 1, skip_paused=True)
        if len(hist) < lookback_days + 1:
            return True, {'error': f'历史数据不足({len(hist)})', 'is_valid': True}
        prev_hist = hist.iloc[:-1]
        max_vol = int(prev_hist['volume'].max())
        avg_vol = int(prev_hist['volume'].mean())
        ratio_max = yesterday_vol / max_vol if max_vol > 0 else 0
        is_low_vs_max = (yesterday_vol <= max_vol * threshold)
        high_lookback_hist = get_price(stock, end_date=date_str, frequency='daily',
                                        fields=['volume', 'close', 'high'], count=high_lookback + 1, skip_paused=True)
        high_vol_avg = max_vol
        if len(high_lookback_hist) >= 10:
            high_idx = high_lookback_hist['high'].idxmax()
            high_pos = high_lookback_hist.index.get_loc(high_idx)
            start_pos = max(0, high_pos - 2)
            end_pos = min(len(high_lookback_hist), high_pos + 3)
            high_range_vol = high_lookback_hist.iloc[start_pos:end_pos]['volume']
            high_vol_avg = int(high_range_vol.mean())
        ratio_high = yesterday_vol / high_vol_avg if high_vol_avg > 0 else 0
        is_low_vs_high = (yesterday_vol <= high_vol_avg * high_threshold)
        is_invalid = is_low_vs_max or is_low_vs_high
        details = {
            'yesterday_vol': yesterday_vol,
            'max_20d_vol': max_vol,
            'avg_20d_vol': avg_vol,
            'high_range_avg_vol': high_vol_avg,
            'ratio_vs_max': round(ratio_max, 3),
            'ratio_vs_high': round(ratio_high, 3),
            'threshold_max': threshold,
            'threshold_high': high_threshold,
            'is_low_vs_max': is_low_vs_max,
            'is_low_vs_high': is_low_vs_high,
            'is_valid': not is_invalid
        }
        return not is_invalid, details
    except Exception as e:
        return True, {'error': str(e), 'is_valid': True}

def check_rzq_weibi_signal(context):
    """
    弱转强盘中五维评分监控（9:30-11:30, 13:00-14:30）
    【v2修改】触发条件：五维>=100分 或 总分>=130分，涨幅>=3%（基于pre_close）
    【v2修改】极速/早市通道加入rise_risk>=15拦截
    """
    time_now = context.current_dt
    hour = time_now.hour
    minute = time_now.minute

    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)

    if not (is_morning or is_afternoon):
        return
    if minute == g.last_rzq_weibi_minute:
        return
    g.last_rzq_weibi_minute = minute
        # 【修复】14:25后禁止弱转强模块新开仓，保留14:00-14:24窗口
    if hour == 14 and minute >= 25:
        return

    current_data = get_current_data()

    # 弱转强40%仓位控制检查
    rzq_current_value = 0
    rzq_current_count = 0
    for pos in context.portfolio.positions.values():
        if g.position_modes.get(str(pos.security)) == 'rzq':
            rzq_current_value += pos.value
            rzq_current_count += 1

    total_value = context.portfolio.total_value
    rzq_max_value = total_value * g.rzq_max_ratio

    if rzq_current_value >= rzq_max_value:
        return
    if rzq_current_count >= g.rzq_max_positions:
        return

    available_value = rzq_max_value - rzq_current_value
    available_slots = min(
        g.rzq_max_positions - rzq_current_count,
        g.max_positions - len(context.portfolio.positions)
    )

    if available_slots <= 0 or available_value < 1e4:
        return

    if not hasattr(g, 'rzq_pending_list') or not g.rzq_pending_list:
        return

    monitor_list = [str(s) for s in g.rzq_pending_list
                    if str(s) not in context.portfolio.positions
                    and str(s) not in getattr(g, 'rzq_weibi_bought', [])
                    and str(s) not in [str(x) for x in g.failed_buy_list]]

    # 【ZRZQ优先】主动弱转强股票排在前面优先处理
    zrzq_stocks = [s for s in monitor_list if s in getattr(g, 'zrzq_priority_set', set())]
    other_stocks = [s for s in monitor_list if s not in getattr(g, 'zrzq_priority_set', set())]
    monitor_list = zrzq_stocks + other_stocks

    if not monitor_list:
        return

    current_time = context.current_dt.strftime('%H:%M:%S')
    log.info(f"【弱转强监控-{current_time}】监控{len(monitor_list)}只 | 剩余槽位{available_slots} | 剩余额度{available_value/1e4:.1f}万")

    # 动态调整单票金额
    standard_value = (context.portfolio.total_value * g.position_ratio) / g.max_positions
    adjusted_value = min(standard_value, available_value / max(available_slots, 1))

    for stock in monitor_list:
        try:
            stock = str(stock)
            if is_one_word_limit(stock, context):
                continue

            # 【新增】过滤创业板/科创板
            if is_growth_board(stock):
                continue
            if rzq_current_count >= g.rzq_max_positions:
                break

            current_price = current_data[stock].last_price
            day_open = current_data[stock].day_open
            
            # 【v2修改】涨幅基于昨日收盘价pre_close计算
            hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
            pre_close = hist['close'][0] if len(hist) > 0 else day_open
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0

            # 【P1新增】ZRZQ平台突破独立买入逻辑（优先于五维评分）
            if stock in getattr(g, 'zrzq_priority_set', set()):
                zrzq_info = g.zrzq_first_limit_stocks.get(stock, {})
                first_limit_price = zrzq_info.get('first_limit_price', 0)
                if first_limit_price > 0:
                    breakout_threshold = first_limit_price * 1.01  # 突破首板价1%
                    if current_price >= breakout_threshold and rise_pct >= 3.0:
                        # 放量验证
                        try:
                            today_vol = get_today_volume(stock, context.current_dt)
                            avg_vol_5d = get_avg_volume(stock, 5, context.current_dt)
                            vol_ratio = today_vol / avg_vol_5d if avg_vol_5d > 0 else 0

                            if vol_ratio >= 1.2 or rise_pct >= 5.0:
                                amount = int(adjusted_value / current_price / 100) * 100
                                actual_value = amount * current_price
                                if context.portfolio.available_cash >= actual_value and amount > 0:
                                    log.info(f"【ZRZQ-平台突破买入】{current_time} | {stock}({current_data[stock].name}) | "
                                            f"首板价:{first_limit_price:.2f} 现价:{current_price:.2f} 涨幅(昨收):{rise_pct:.2f}% "
                                            f"量比:{vol_ratio:.2f}")
                                    order_target_value(stock, adjusted_value)
                                    g.position_modes[stock] = 'rzq'
                                    g.today_bought[stock] = current_price
                                    g.rzq_weibi_bought.append(stock)

                                    # 【新增】记录买入
                                    g.buy_records[stock] = {
                                        'time': context.current_dt,
                                        'price': current_price,
                                        'mode': 'rzq',
                                        'reason': 'ZRZQ平台突破',
                                        'score': 0
                                    }

                                    rzq_current_count += 1
                                    continue  # 买入成功，跳过后续常规逻辑
                        except:
                            pass

            # 【关键】使用五维评分买入逻辑（弱转强阈值：五维>=100或总分>=130，涨幅>=3%）
            should_buy, total_score, signals = check_rzq_5d_buy_signal(stock, context)

            # 【新增】RZQ深度复盘日志（每1分钟或触发时）
            try:
                auction_score = signals.get('auction_score', 0)
                attack_score = signals.get('today_attack_quality', 0)
                attack_details = signals.get('attack_details', {}) or {}
                wave_score = signals.get('attack_wave', 0)
                wave_details = signals.get('attack_wave_details', {}) or {}
                strength_score = signals.get('intraday_strength', 0)
                strength_details = signals.get('intraday_details', {}) or {}
                large_score = signals.get('large_order_score', 0)
                enhanced_score = signals.get('enhanced_score', 0)
                enhanced_breakdown = signals.get('enhanced_breakdown', {}) or {}
                five_d = signals.get('five_dimension_score', 0)
                rise_lv = signals.get('rise_low_volume_v2', 0)
                    
                slope = attack_details.get('slope_per_min', 0) if isinstance(attack_details, dict) else 0
                drawdown = attack_details.get('max_drawdown_pct', 0) if isinstance(attack_details, dict) else 0
                big_pct = attack_details.get('big_order_pct', 0) if isinstance(attack_details, dict) else 0
                final_pct = attack_details.get('final_5min_pct', 0) if isinstance(attack_details, dict) else 0
                    
                wave_raw = wave_details.get('raw_score', 0) if isinstance(wave_details, dict) else 0
                wave_con = wave_details.get('consecutive_max', 0) if isinstance(wave_details, dict) else 0
                wave_dev = wave_details.get('price_deviation', 0) if isinstance(wave_details, dict) else 0
                wave_large = wave_details.get('large_ratio', 0) if isinstance(wave_details, dict) else 0
                    
                day_high = strength_details.get('day_high', 0) if isinstance(strength_details, dict) else 0
                day_low = strength_details.get('day_low', 0) if isinstance(strength_details, dict) else 0
                day_curr = strength_details.get('current', 0) if isinstance(strength_details, dict) else 0
                day_pos = strength_details.get('position_in_range', 0) if isinstance(strength_details, dict) else 0
                    
                es = enhanced_breakdown
                speed_s = es.get('rise_speed', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                vol_s = es.get('volume_ratio', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                amp_s = es.get('volume_amplify', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                avg_s = es.get('avg_line_support', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                sector_s = es.get('sector_strength', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                    
                trigger_flag = "✅" if should_buy else "❌"
                trigger_text = signals.get('trigger', '未触发')
                    
                log.info(f"【RZQ-深度复盘】{current_time} | {stock}({current_data[stock].name}) | 涨幅(昨收):{rise_pct:.2f}% | "
                            f"竞价:{auction_score} | "
                            f"攻质:{attack_score}(斜{slope:.4f},撤{drawdown:.2f}%,大{big_pct:.2f}%,尾{final_pct:.2f}%) | "
                            f"攻波:{wave_score}(原{wave_raw},连{wave_con},偏{wave_dev:.2%},大{wave_large:.2f}) | "
                            f"强度:{strength_score:.1f}(高{day_high:.2f}/低{day_low:.2f}/当{day_curr:.2f}/位{day_pos:.1f}%) | "
                            f"大单:{large_score}(比{wave_large:.2f}) | "
                            f"增强:{enhanced_score:.1f}(速{speed_s}/量{vol_s}/放{amp_s}/均{avg_s}/板{sector_s}) | "
                            f"无量减:{rise_lv} | "
                        f"总分:{total_score}/320 | 五维:{signals.get('five_dimension_score',0)}/220 | "
                        f"原因:{signals.get('trigger', '未知')}")
                    
                log.info(f"【RZQ-汇总】{stock} | 综合:{total_score:.1f} | 五维:{five_d}/220 | "
                            f"竞价:{auction_score} | 攻质:{attack_score} | 攻波:{wave_score} | "
                            f"强度:{strength_score:.0f} | 大单:{large_score} | 增强:{enhanced_score:.1f} | 无量:{rise_lv} | "
                            f"触发:{trigger_text}")
            except Exception as e:
                log.error(f"【RZQ-深度复盘错误】{stock}: {e}")             
                

            if should_buy:
                amount = int(adjusted_value / current_price / 100) * 100
                actual_value = amount * current_price
                if context.portfolio.available_cash < actual_value or amount <= 0:
                    continue
                log.info(f"【弱转强-五维买入】{current_time} | {stock}({current_data[stock].name}) | "
                        f"价格:{current_price:.2f} | 涨幅(昨收):{rise_pct:.2f}% | "
                        f"总分:{total_score} | 五维:{signals.get('five_dimension_score',0)} | "
                        f"原因:{signals.get('trigger', '未知')}")
                order_target_value(stock, adjusted_value)
                g.position_modes[stock] = 'rzq'
                g.today_bought[stock] = current_price
                g.rzq_weibi_bought.append(stock)

                # 【新增】记录买入
                g.buy_records[stock] = {
                    'time': context.current_dt,
                    'price': current_price,
                    'mode': 'rzq',
                    'reason': signals.get('trigger', '未知'),
                    'score': total_score
                }

                rzq_current_count += 1
                continue

            # 【P2修复】保留传统委比买入逻辑（兜底），使用统一委比获取
            weibi_value, weibi_source = get_weibi_value(stock, context)

            # 弱转强委比阈值可适当降低（>=70%），因其本身已是炸板后修复
            if weibi_value is not None and weibi_value >= 70:
                amount = int(adjusted_value / current_price / 100) * 100
                actual_value = amount * current_price
                if context.portfolio.available_cash < actual_value or amount <= 0:
                    continue
                log.info(f"【弱转强-委比买入】{current_time} | {stock} | 委比:{weibi_value:.1f}%({weibi_source}) | 涨幅(昨收):{rise_pct:.2f}%")
                order_target_value(stock, adjusted_value)
                g.position_modes[stock] = 'rzq'
                g.today_bought[stock] = current_price
                g.rzq_weibi_bought.append(stock)
                rzq_current_count += 1

        except Exception as e:
            log.error(f"【弱转强监控错误】{stock}: {str(e)}")


def get_zrzq_stock_list(context, initial_list, date_str, concept_pool):
    """主动弱转强（ZRZQ）选股：找到首次涨停后2-8天平台整理的股票"""
    log.info("========== 主动弱转强（ZRZQ）选股流程 ==========")
    if not initial_list:
        log.info("【ZRZQ】初始股票池为空")
        return []
    candidates = []
    rejected = {
        'not_first_limit': 0, 'increase_too_high': 0, 'turnover_invalid': 0,
        'money_too_low': 0, 'ma5_deviation_high': 0,
        'volume_not_shrunk': 0, 'platform_invalid': 0, 'data_error': 0
    }
    for stock in initial_list:
        try:
            stock = str(stock)
            first_limit_date, first_limit_price, first_limit_volume, first_limit_money = find_first_limit_for_zrzq(stock, date_str)
            if not first_limit_date:
                rejected['not_first_limit'] += 1; continue
            increase_10d = calculate_10day_increase(stock, date_str)
            if increase_10d >= 0.30:
                rejected['increase_too_high'] += 1; continue
            turnover = calculate_turnover_on_date(stock, date_str)
            if not (0.02 <= turnover <= 0.20):
                rejected['turnover_invalid'] += 1; continue
            if first_limit_money < 1e8:
                rejected['money_too_low'] += 1; continue
            candidates.append({
                'stock': stock, 'first_limit_date': first_limit_date,
                'first_limit_price': first_limit_price, 'first_limit_volume': first_limit_volume,
                'first_limit_money': first_limit_money, 'increase_10d': increase_10d, 'turnover': turnover
            })
        except Exception as e:
            rejected['data_error'] += 1; continue
    log.info(f"【ZRZQ-首板基础筛选】{len(candidates)}只通过")
    if not candidates:
        return []
    platform_candidates = []
    for candidate in candidates:
        stock = candidate['stock']
        try:
            ma5_deviation = calculate_ma5_deviation(stock, date_str)
            if ma5_deviation >= 0.05:
                rejected['ma5_deviation_high'] += 1; continue
            vol_shrink_ratio = calculate_volume_shrinkage(stock, candidate['first_limit_date'], date_str)
            if vol_shrink_ratio >= 0.70:  # 【修改】量缩阈值放宽至70%
                rejected['volume_not_shrunk'] += 1; continue
            is_platform, platform_days = is_platform_consolidation(
                stock, candidate['first_limit_date'], date_str, candidate['first_limit_price'])
            if not is_platform:
                rejected['platform_invalid'] += 1; continue
            candidate['ma5_deviation'] = ma5_deviation
            candidate['volume_shrinkage_ratio'] = vol_shrink_ratio
            candidate['consolidation_days'] = platform_days
            candidate['platform_status'] = 'ready'
            platform_candidates.append(candidate)
        except Exception as e:
            rejected['data_error'] += 1; continue
    log.info(f"【ZRZQ-平台整理筛选】{len(platform_candidates)}只通过")
    if not platform_candidates:
        return []

    # 【新增】5日平均换手率过滤：取最低的30只（日级过滤）
    if len(platform_candidates) > 30:
        turnover_list = []
        for candidate in platform_candidates:
            avg_to, _ = calculate_5d_avg_turnover(candidate['stock'], date_str)
            turnover_list.append((candidate, avg_to))
        turnover_list.sort(key=lambda x: x[1])
        log.info(f"【ZRZQ-换手率过滤】5日平均换手率范围: {turnover_list[0][1]*100:.2f}% ~ {turnover_list[-1][1]*100:.2f}%")
        platform_candidates = [x[0] for x in turnover_list[:30]]
        log.info(f"【ZRZQ-换手率过滤】取最低30只后: {len(platform_candidates)}只")

    for candidate in platform_candidates:
        candidate['sector_score'] = 0
    sector_filtered = platform_candidates
    log.info(f"【ZRZQ-板块强度过滤】已跳过，保留{len(sector_filtered)}只")

    auction_filtered = []
    for candidate in sector_filtered:
        stock = candidate['stock']
        try:
            auction_score, auction_details = get_auction_signal(stock, context)
            candidate['auction_score'] = auction_score
            
            # 【新增】竞价量/昨日成交量 ≥ 3% 前置过滤
            if 'auction_turnover' in auction_details:
                if auction_details['auction_turnover'] < 0.03:
                    log.info(f"【ZRZQ-竞价量过滤】{stock} 竞价量/昨日量={auction_details['auction_turnover']:.2%}<3%，剔除")
                    continue
            
            auction_filtered.append(candidate)
        except:
            continue
    log.info(f"【ZRZQ-竞价过滤】保留{len(auction_filtered)}只(含评分0)")
    if not auction_filtered:
        return []
    if concept_pool:
        final_candidates = []
        for candidate in auction_filtered:
            stock = candidate['stock']
            try:
                stock_info = get_security_info(stock)
                if stock_info and stock_info.concepts:
                    stock_concepts = set(c['name'] for c in stock_info.concepts if c.get('name'))
                    if stock_concepts & set(concept_pool):
                        candidate['concept_match'] = True
                        final_candidates.append(candidate)
            except:
                continue
        log.info(f"【ZRZQ-概念过滤】{len(auction_filtered)}只 -> {len(final_candidates)}只")
    else:
        final_candidates = auction_filtered
    g.zrzq_first_limit_stocks = {}
    g.zrzq_monitor_stocks = {}
    for candidate in final_candidates:
        stock = candidate['stock']
        g.zrzq_first_limit_stocks[stock] = {
            'first_limit_date': candidate['first_limit_date'],
            'first_limit_price': candidate['first_limit_price'],
            'first_limit_volume': candidate['first_limit_volume'],
            'consolidation_days': candidate['consolidation_days'],
            'ma5_deviation': candidate['ma5_deviation'],
            'volume_shrinkage': candidate['volume_shrinkage_ratio'],
            'auction_score': candidate.get('auction_score', 0),
            'sector_score': candidate.get('sector_score', 0),
            'increase_10d': candidate['increase_10d'],
            'turnover': candidate['turnover'],
            'status': 'ready'
        }
        g.zrzq_monitor_stocks[stock] = g.zrzq_first_limit_stocks[stock].copy()
    result = [c['stock'] for c in final_candidates]
    log.info(f"【ZRZQ-最终结果】{len(result)}只进入主动弱转强监控池")
    if result:
        for stock in result:
            info = g.zrzq_first_limit_stocks.get(stock, {})
            log.info(f" ZRZQ候选: {stock} | 整理{info.get('consolidation_days',0)}天 | 量缩:{info.get('volume_shrinkage',0)*100:.0f}% | 偏离5日:{info.get('ma5_deviation',0)*100:.1f}% | 板块:{info.get('sector_score',0)*100:.2f}%")
    return result


# ============================================================================
# 第五部分：概念与选股（四模块统一入口）
# ============================================================================

# 弱转强买入初始化（仅做竞价预计算和监控池设置，不立即买入）
def handle_rzq_buy(context):
    """
    弱转强买入初始化（09:28仅做竞价预计算，不立即买入）
    盘中监控由check_rzq_weibi_signal在handle_data中每分钟调用
    """
    current_time = context.current_dt.strftime('%H:%M:%S')

    # 弱转强40%仓位控制检查
    rzq_current_value = 0
    rzq_current_count = 0
    for pos in context.portfolio.positions.values():
        if g.position_modes.get(str(pos.security)) == 'rzq':
            rzq_current_value += pos.value
            rzq_current_count += 1

    total_value = context.portfolio.total_value
    rzq_max_value = total_value * g.rzq_max_ratio

    if rzq_current_value >= rzq_max_value:
        log.info(f"【买入-弱转强模式】已达资金上限40%（{rzq_current_value/1e4:.1f}万/{rzq_max_value/1e4:.1f}万），跳过初始化")
        g.rzq_pending_list = []
        g.rzq_weibi_bought = []
        return
    if rzq_current_count >= g.rzq_max_positions:
        log.info(f"【买入-弱转强模式】已达持仓上限{g.rzq_max_positions}只，跳过初始化")
        g.rzq_pending_list = []
        g.rzq_weibi_bought = []
        return

    # 【修改】给RZQ和ZRZQ都做竞价预计算
    g.rzq_auction_scores = {}
    time_now = context.current_dt.strftime('%H:%M')
    if time_now <= '09:30':
        log.info("【弱转强-竞价预计算】正在计算候选股竞价强度...")
        valid_count = 0
        all_rzq_stocks = list(set(g.rzq_stock_list + g.zrzq_stock_list))
        for stock in all_rzq_stocks:
            try:
                stock = str(stock)
                score, details = get_auction_signal(stock, context)
                g.rzq_auction_scores[stock] = (score, details)
                if score > 0:
                    valid_count += 1
            except Exception as e:
                g.rzq_auction_scores[stock] = (0, {'error': str(e)})
        log.info(f"【弱转强-竞价预计算完成】共{len(g.rzq_auction_scores)}只，有效评分{valid_count}只")

    # 设置监控池，供09:30后盘中监控使用
    all_rzq = list(set(g.rzq_stock_list + g.zrzq_stock_list))
    g.rzq_pending_list = [str(s) for s in all_rzq]
    g.rzq_weibi_bought = []

    # 【新增】打印弱转强股票池
    current_data = get_current_data()
    if g.rzq_stock_list:
        log.info("========== 弱转强股票池 ==========")
        for stock in g.rzq_stock_list:
            try:
                name = current_data[str(stock)].name
                log.info(f"  {stock}({name})")
            except:
                log.info(f"  {stock}(未知)")
    
    # 【新增】打印主动弱转强股票池
    if g.zrzq_stock_list:
        log.info("========== 主动弱转强股票池 ==========")
        for stock in g.zrzq_stock_list:
            try:
                name = current_data[str(stock)].name
                log.info(f"  {stock}({name})")
            except:
                log.info(f"  {stock}(未知)")

    one_word = sum(1 for s in g.rzq_stock_list if is_one_word_limit(str(s), context))
    tradable = len(g.rzq_stock_list) - one_word

    log.info(f"【弱转强买入初始化-{current_time}】候选{len(g.rzq_stock_list)}只 | 可交易{tradable}只 | 一字板{one_word}只")
    log.info(f"【弱转强-盘中监控】09:30后启动五维评分监控（阈值：五维>=100或总分>=130，涨幅>=3%）")


# 弱转强兜底买入函数（8%+技术形态）
def check_rzq_compatibility_buy(context):
    """
    弱转强兜底买入（8%+涨幅，攻击质量>=20分，增强因子>=50分）
    【v2修改】攻击质量>=20 或 涨幅>=7% 满足其一即通过，涨幅基于pre_close
    【v2新增】rise_low_volume_v2检查，严重无量时阻止买入
    """
    time_now = context.current_dt
    hour = time_now.hour
    minute = time_now.minute

    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)

    if not (is_morning or is_afternoon):
        return
    if not hasattr(g, 'rzq_pending_list') or not g.rzq_pending_list:
        return

    current_data = get_current_data()

    # 弱转强40%仓位控制检查
    rzq_current_value = 0
    rzq_current_count = 0
    for pos in context.portfolio.positions.values():
        if g.position_modes.get(str(pos.security)) == 'rzq':
            rzq_current_value += pos.value
            rzq_current_count += 1

    total_value = context.portfolio.total_value
    rzq_max_value = total_value * g.rzq_max_ratio

    if rzq_current_value >= rzq_max_value or rzq_current_count >= g.rzq_max_positions:
        return

    available_value = rzq_max_value - rzq_current_value
    available_slots = min(
        g.rzq_max_positions - rzq_current_count,
        g.max_positions - len(context.portfolio.positions)
    )

    if available_slots <= 0 or available_value < 1e4:
        return

    standard_value = (context.portfolio.total_value * g.position_ratio) / g.max_positions
    adjusted_value = min(standard_value, available_value / max(available_slots, 1))

    compat_list = [str(s) for s in g.rzq_pending_list
                   if str(s) not in context.portfolio.positions
                   and str(s) not in getattr(g, 'rzq_weibi_bought', [])
                   and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not compat_list:
        return

    current_time = context.current_dt.strftime('%H:%M:%S')
    for stock in compat_list:
        try:
            stock = str(stock)
            if is_one_word_limit(stock, context):
                continue

            # 【新增】过滤创业板/科创板
            if is_growth_board(stock):
                continue
            if rzq_current_count >= g.rzq_max_positions:
                return

            current_price = current_data[stock].last_price
            day_open = current_data[stock].day_open
            
            # 【v2修改】涨幅基于昨日收盘价pre_close计算
            hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
            pre_close = hist['close'][0] if len(hist) > 0 else day_open
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0

            # 弱转强兜底阈值：8%+涨幅
            if not (8.0 <= rise_pct < 9.5):
                continue

            # 【新增】检查是否已持仓
            if stock in context.portfolio.positions:
                continue

            # 【新增】检查是否已买入
            if stock in g.rzq_weibi_bought:
                continue

            today_attack_quality, _ = analyze_attack_quality(stock, context)
            enhanced_factors = calculate_factors_enhanced(context, stock, current_price)
            enhanced_score, _ = evaluate_stock_enhanced(enhanced_factors)
            
            # 【v2新增】检查上涨无量
            rise_lv_penalty, rise_lv_details = calculate_rise_low_volume_v2(stock, context)

            # 【v2修改】攻击质量>=20 或 涨幅>=7% 满足其一即通过
            if today_attack_quality < 20 and rise_pct < 7.0:
                continue
            if enhanced_score < 50:
                continue
            if rise_lv_penalty <= -10:
                log.info(f"【弱转强-兜底跳过】{stock} 上涨无量{rise_lv_penalty}分({rise_lv_details.get('level')})，诱多拦截")
                continue

            amount = int(adjusted_value / current_price / 100) * 100
            actual_value = amount * current_price
            if context.portfolio.available_cash < actual_value or amount <= 0:
                continue

            log.info(f"【弱转强-8%兜底买入】{current_time} | {stock}({current_data[stock].name}) | "
                    f"涨幅(昨收):{rise_pct:.2f}% | 攻击质量:{today_attack_quality}分 | 增强因子:{enhanced_score:.1f} | 无量:{rise_lv_penalty}")
            order_target_value(stock, adjusted_value)
            g.position_modes[stock] = 'rzq'
            g.today_bought[stock] = current_price
            g.rzq_weibi_bought.append(stock)

            # 【新增】记录买入
            g.buy_records[stock] = {
                'time': context.current_dt,
                'price': current_price,
                'mode': 'rzq',
                'reason': '弱转强8%兜底',
                'score': rise_pct
            }

            rzq_current_count += 1

            if rzq_current_count >= g.rzq_max_positions:
                return
        except Exception as e:
            log.error(f"【弱转强兜底买入错误】{stock}: {str(e)}")


def get_concept_filter_pool_v2(context):
    """
    [v2重构] 概念池构建（解决09:25:45竞价数据不完整问题）
    修改点：
    1. 竞价时间窗口扩展到09:25:45（含），确保数据完整
    2. 增加竞价数据完整性校验，缺失时自动降级
    3. 增加实时涨速补充概念（作为竞价概念的备选）
    4. 概念池分层：核心概念（昨日+竞价）+ 扩展概念（含实时涨幅补充）
    """
    date = context.previous_date
    date_str = transform_date(date, 'str')
    initial_list = prepare_stock_list(date_str)

    # ========== 第一层：昨日涨停概念（稳定数据源）==========
    hl_yesterday = get_hl_stock(initial_list, date_str)
    concept_yesterday = get_concept_stats_weighted(
        hl_yesterday, date_str, context, top_n=4, is_today=False
    )

    # ========== 第二层：今日竞价涨停概念（时效性修复）==========
    date_now = context.current_dt.strftime("%Y-%m-%d")

    # [关键修复] 竞价结束时间改为当前实际时间（09:25:45），而非固定09:25:00
    auction_start = date_now + ' 09:15:00'
    auction_end = context.current_dt.strftime("%Y-%m-%d %H:%M:%S")

    concept_today = []
    auction_data_complete = False

    try:
        auction_data = get_call_auction(
            initial_list,
            start_date=auction_start,
            end_date=auction_end,
            fields=['time', 'current', 'volume']
        )

        hl_auction = []
        current_data = get_current_data()
        auction_vol_data = {}

        for stock in initial_list:
            stock = str(stock)
            stock_data = auction_data[auction_data['code'] == stock]
            if not stock_data.empty:
                last_time = stock_data['time'].iloc[-1] if 'time' in stock_data.columns else None
                if last_time and last_time >= '09:25:00':
                    current_price = stock_data['current'].iloc[-1]
                    high_limit = current_data[stock].high_limit
                    if current_price >= high_limit * 0.998:
                        hl_auction.append(stock)
                        auction_vol_data[stock] = stock_data['volume'].iloc[-1]

        # [新增] 数据完整性校验：至少3只竞价涨停，否则降级
        if len(hl_auction) >= 3:
            auction_data_complete = True
            concept_today = get_concept_stats_weighted(
                hl_auction, date_str, context, top_n=4,
                is_today=True, auction_data=auction_vol_data
            )
        else:
            log.warning("【概念池v2】竞价涨停数据不足(%s只)，降级使用实时涨幅补充" % len(hl_auction))
    except Exception as e:
        log.info("【概念池v2】获取竞价数据失败: %s" % str(e))

    # ========== 第三层：实时涨幅补充（降级方案）==========
    concept_realtime = []
    if not auction_data_complete:
        try:
            realtime_leaders = []
            current_data = get_current_data()
            for stock in initial_list[:500]:
                stock = str(stock)
                try:
                    price = current_data[stock].last_price
                    hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
                    pre_close = hist['close'][0] if not hist.empty else price
                    rise_pct = (price - pre_close) / pre_close * 100 if pre_close > 0 else 0
                    if rise_pct >= 5.0:
                        realtime_leaders.append(stock)
                except:
                    continue
            if realtime_leaders:
                concept_realtime = get_concept_stats_weighted(
                    realtime_leaders, date_str, context, top_n=4, is_today=False
                )
                log.info("【概念池v2】实时涨幅补充：%s只强势股 -> %s个概念" % (len(realtime_leaders), len(concept_realtime)))
        except Exception as e:
            log.warning("【概念池v2】实时补充获取失败: %s" % str(e))

    # ========== 合并概念池（去重 + 分层标记）==========
    concept_pool_core = list(set(concept_yesterday) | set(concept_today))
    concept_pool_extended = list(set(concept_pool_core) | set(concept_realtime))

    g.concept_pool_core = concept_pool_core
    g.concept_pool_extended = concept_pool_extended
    g.concept_pool = concept_pool_extended

    log.info("【概念池v2构建】昨日概念: %s" % concept_yesterday)
    log.info("【概念池v2构建】今日竞价概念: %s" % concept_today)
    log.info("【概念池v2构建】实时补充概念: %s" % concept_realtime)
    log.info("【概念池v2构建】核心概念: %s (%s个)" % (concept_pool_core, len(concept_pool_core)))
    log.info("【概念池v2构建】扩展概念: %s (%s个)" % (concept_pool_extended, len(concept_pool_extended)))
    log.info("【概念池v2构建】竞价数据完整: %s" % auction_data_complete)
    return g.concept_pool
def get_stock_list_v2(context):
    """
    [v2重构] 四模式并行选股，消除顺序依赖
    核心修改：
    1. 每个模块从独立的 initial_list 副本开始选股，消除竞争
    2. concept_pool 分层使用：一进二/弱转强用核心概念，首板/ZRZQ用扩展概念
    3. 弱转强的过滤逻辑完全保留，但运行在独立候选池上
    """
    date = context.previous_date
    date = transform_date(date, 'str')
    date_1 = get_shifted_date(date, -1, 'T')
    date_2 = get_shifted_date(date, -2, 'T')

    # ========== 公共基础数据准备（一次性）==========
    initial_list = prepare_stock_list(date)
    if not initial_list:
        log.error("【选股错误】初始股票池为空")
        g.yje_stock_list = []
        g.rzq_stock_list = []
        g.sb_stock_list = []
        g.zrzq_stock_list = []
        return

    concept_pool = get_concept_filter_pool_v2(context)

    # ========== [关键修改] 每个模式独立获取初始候选池 ==========
    initial_yje = list(initial_list)
    initial_rzq = list(initial_list)
    initial_sb = list(initial_list)
    initial_zrzq = list(initial_list)

    # ========== 模块一：一进二选股（监控池20只）==========
    log.info("========== 一进二选股流程 ==========")
    hl_list = get_hl_stock(initial_yje, date)
    log.info("【一进二-初始】昨日涨停股: %s只" % len(hl_list))

    g.limit_up_count = len(hl_list)
    log.info("【情绪数据】昨日涨停数: %s只" % g.limit_up_count)

    # 一进二使用核心概念池（更严格，优先锁定最强题材）
    concept_for_yje = getattr(g, 'concept_pool_core', concept_pool)
    if concept_for_yje and hl_list:
        hl_list_filtered = filter_by_concept(hl_list, concept_for_yje)
        log.info("【一进二-核心概念过滤后】%s只 -> %s只" % (len(hl_list), len(hl_list_filtered)))
        hl_list = hl_list_filtered

    g.yje_strength_scores = {}
    if hl_list:
        log.info("【一进二-评分计算】计算涨停股综合评分...")
        for stock in hl_list:
            stock = str(stock)
            score, details = calculate_yje_score(stock, date, concept_for_yje, context)
            g.yje_strength_scores[stock] = {'score': score, 'details': details}
        sorted_stocks = sorted(g.yje_strength_scores.items(),
                               key=lambda x: x[1]['score'], reverse=True)
        log.info("【一进二评分TOP10】：")
        for stock, data in sorted_stocks[:10]:
            stock = str(stock)
            name = get_security_info(stock).display_name
            log.info(" %s(%s): 总分%s分" % (stock, name, data['score']))
        yje_stock_list = [str(s[0]) for s in sorted_stocks[:20]]
    else:
        yje_stock_list = []
    g.yje_stock_list = [s for s in yje_stock_list if not is_growth_board(s)]
    g.yje_pending_list = [str(s) for s in g.yje_stock_list]
    g.yje_weibi_bought = []
    log.info("【一进二-过滤创业板后】%s只 -> %s只" % (len(yje_stock_list), len(g.yje_stock_list)))

    # ========== 模块二：弱转强选股（独立候选池）==========
    log.info("========== 弱转强选股流程 ==========")
    h1_list = get_ever_hl_stock2(initial_rzq, date)
    log.info("【弱转强-初始】昨日炸板股: %s只" % len(h1_list))

    if len(h1_list) == 0:
        log.warning("【弱转强】昨日无炸板股")
        rzq_stock_list = []
    else:
        # [关键] 弱转强从独立的 initial_rzq 开始，不受一进二影响
        hl_prev_list = get_hl_stock(initial_rzq, date_1)
        hl_prev2_list = get_hl_stock(initial_rzq, date_2) if date_2 else []
        elements_to_remove = set(hl_prev_list + hl_prev2_list)
        reversal_candidates = [str(s) for s in h1_list if str(s) not in elements_to_remove]
        log.info("【弱转强-候选】去除前1-2日涨停后: %s只" % len(reversal_candidates))

        # 上涨无量过滤
        rise_lv_filtered = []
        rise_lv_rejected = 0
        for s in reversal_candidates:
            is_valid, lv_details = check_rise_low_volume_filter(
                s, date, lookback_days=20, threshold=0.9, high_threshold=0.8
            )
            if is_valid:
                rise_lv_filtered.append(s)
            else:
                rise_lv_rejected += 1
                log.info("【弱转强-无量剔除】%s | 昨日量:%s | 20日最大:%s(占比%s%%) | 高点区间:%s(占比%s%%)" % (
                    s, lv_details['yesterday_vol'], lv_details['max_20d_vol'],
                    lv_details['ratio_vs_max'] * 100, lv_details['high_range_avg_vol'],
                    lv_details['ratio_vs_high'] * 100))
        log.info("【弱转强-无量过滤】%s只 -> %s只，剔除%s只" % (
            len(reversal_candidates), len(rise_lv_filtered), rise_lv_rejected))
        reversal_candidates = rise_lv_filtered

        # 5日平均换手率过滤：取最低的30只
        if len(reversal_candidates) > 30:
            turnover_list = []
            for s in reversal_candidates:
                avg_to, _ = calculate_5d_avg_turnover(s, date)
                turnover_list.append((s, avg_to))
            turnover_list.sort(key=lambda x: x[1])
            log.info("【弱转强-换手率过滤】5日平均换手率范围: %.2f%% ~ %.2f%%" % (
                turnover_list[0][1] * 100, turnover_list[-1][1] * 100))
            reversal_candidates = [x[0] for x in turnover_list[:30]]
            log.info("【弱转强-换手率过滤】取最低30只后: %s只" % len(reversal_candidates))

        rzq_stock_list = []
        rejected = {k: 0 for k in ['data_insufficient', 'ma_fail', 'increase_too_high', 'kline_bad',
                 'volume_fail', 'market_cap_fail', 'auction_data_missing', 'auction_too_low',
                 'auction_too_high', 'auction_vol_too_low', 'limit_up_count_invalid']}
        has_auction_data = True
        try:
            if len(reversal_candidates) > 0:
                test_auction = get_call_auction(reversal_candidates[0], start_date=date, end_date=date, fields=['volume'])
                if test_auction is None or test_auction.empty:
                    has_auction_data = False
        except:
            has_auction_data = False
        for s in reversal_candidates:
            try:
                s = str(s)
                price_data = attribute_history(s, 10, '1d', fields=['close'], skip_paused=True)
                if len(price_data) < 6:
                    rejected['data_insufficient'] += 1
                    continue
                ma5 = price_data['close'][-5:].mean()
                ma10 = price_data['close'][-10:].mean()
                last_close = price_data['close'][-1]
                prev_6_data = attribute_history(s, 6, '1d', fields=['close', 'high_limit'], skip_paused=True)
                if len(prev_6_data) < 6:
                    rejected['data_insufficient'] += 1
                    continue
                prev_limit_up_count = sum(1 for i in range(5) if prev_6_data['close'].iloc[i] >= prev_6_data['high_limit'].iloc[i] * 0.998)
                distance_to_ma5 = abs(last_close - ma5) / ma5
                if not (prev_limit_up_count in [1, 2, 3] or distance_to_ma5 <= 0.1):
                    rejected['limit_up_count_invalid'] += 1
                    continue
                if not (last_close > ma10):
                    rejected['ma_fail'] += 1
                    continue
                increase_ratio = (last_close - price_data['close'][-6]) / price_data['close'][-6]
                if increase_ratio > 0.50:
                    rejected['increase_too_high'] += 1
                    continue
                prev_day_data = attribute_history(s, 1, '1d', fields=['open', 'close', 'volume', 'money'], skip_paused=True)
                if len(prev_day_data) < 1:
                    rejected['data_insufficient'] += 1
                    continue
                open_close_ratio = ((prev_day_data['close'].iloc[-1] - prev_day_data['open'].iloc[-1]) / prev_day_data['open'].iloc[-1])
                if open_close_ratio <= -0:
                    rejected['kline_bad'] += 1
                    continue
                if prev_day_data['money'].iloc[-1] < 1e8 or prev_day_data['money'].iloc[-1] > 60e8:
                    rejected['volume_fail'] += 1
                    continue
                valuation_data = get_valuation(s, start_date=context.previous_date, end_date=context.previous_date,
                                               fields=['market_cap', 'circulating_market_cap'])
                if valuation_data.empty:
                    rejected['market_cap_fail'] += 1
                    continue
                if (valuation_data['market_cap'].iloc[-1] < 30 or valuation_data['circulating_market_cap'].iloc[-1] > 1500):
                    rejected['market_cap_fail'] += 1
                    continue
                if has_auction_data:
                    try:
                        date_now = context.current_dt.strftime('%Y-%m-%d')
                        auction_data = get_call_auction(s, start_date=date_now, end_date=date_now, fields=['time', 'volume', 'current'])
                        if auction_data.empty:
                            rejected['auction_data_missing'] += 1
                            continue
                        final_auction_price = auction_data['current'].iloc[-1]
                        yesterday_close = prev_day_data['close'].iloc[-1]
                        open_chg_pct = (final_auction_price - yesterday_close) / yesterday_close
                        if open_chg_pct <= 0.00:
                            rejected['auction_too_low'] += 1
                            continue
                        if open_chg_pct > 0.06:
                            rejected['auction_too_high'] += 1
                            continue
                        final_auction_vol = auction_data['volume'].iloc[-1]
                        yesterday_vol = prev_day_data['volume'].iloc[-1]
                        auction_vol_ratio = final_auction_vol / yesterday_vol if yesterday_vol > 0 else 0
                        if auction_vol_ratio < 0.03:
                            rejected['auction_vol_too_low'] += 1
                            continue
                    except:
                        pass
                rzq_stock_list.append(s)
            except:
                continue
        log.info("【弱转强-筛选统计】数据不足:%s | 均线不符:%s | 6日涨幅过大:%s | K线不良:%s | 成交量不符:%s | 市值不符:%s" % (
            rejected['data_insufficient'], rejected['ma_fail'], rejected['increase_too_high'],
            rejected['kline_bad'], rejected['volume_fail'], rejected['market_cap_fail']))
        log.info("【弱转强-最终候选】%s只" % len(rzq_stock_list))
    g.rzq_stock_list = [str(s) for s in rzq_stock_list]
    g.rzq_stock_list = [s for s in g.rzq_stock_list if not is_growth_board(s)]
    log.info("【弱转强-过滤创业板后】%s只 -> %s只" % (len(rzq_stock_list), len(g.rzq_stock_list)))

    # ========== 模块三：首板选股（独立候选池 + 扩展概念）==========
    log.info("========== 首板选股流程 ==========")
    # [关键修复] 首板使用扩展概念池（比一进二的概念池更宽松），确保候选池不被压缩
    concept_for_sb = getattr(g, 'concept_pool_extended', concept_pool)
    sb_stock_list = get_sb_stock_list_v2(context, initial_sb, date, concept_for_sb)
    g.sb_stock_list = [str(s) for s in sb_stock_list]

    # ========== 模块四：主动弱转强选股（独立候选池 + 扩展概念）==========
    log.info("========== 主动弱转强选股流程 ==========")
    concept_for_zrzq = getattr(g, 'concept_pool_extended', concept_pool)
    zrzq_stock_list = get_zrzq_stock_list(context, initial_zrzq, date, concept_for_zrzq)
    g.zrzq_stock_list = [str(s) for s in zrzq_stock_list]

    # 合并弱转强总监控池（RZQ + ZRZQ）
    g.rzq_pending_list = list(set(g.rzq_stock_list + g.zrzq_stock_list))
    log.info("【弱转强-合并监控池】原RZQ:%s只 + ZRZQ:%s只 = 合并池:%s只" % (
        len(g.rzq_stock_list), len(g.zrzq_stock_list), len(g.rzq_pending_list)))
    g.zrzq_priority_set = set(g.zrzq_stock_list)

    update_strategy_priority_v2(context)

    log.info("========== 选股总结（四模块-v2并行模式） ==========")
    log.info("一进二: %s只 | 弱转强: %s只 | 首板: %s只 | 主动弱转强: %s只" % (
        len(g.yje_stock_list), len(g.rzq_stock_list), len(g.sb_stock_list), len(g.zrzq_stock_list)))
    log.info("情绪周期策略: %s" % g.priority_config)
def update_sentiment_phase(context):
    try:
        success_rate, is_valid = check_strategy_effectiveness(context)
        if not is_valid:
            log.warning(f"【策略有效性】近3日一进二成功率{success_rate:.1%}<30%，暂停一进二！")
            return 'low_success_rate'
        limit_up_today = getattr(g, 'limit_up_count', 0)
        limit_up_yesterday = g.sentiment_cache.get('prev_limit_up', 0)
        index_data = attribute_history('000001.XSHG', 2, '1d', ['close'], skip_paused=True)
        if len(index_data) < 2:
            return 'unknown'
        pct_change = (index_data['close'][-1] / index_data['close'][-2] - 1) * 100
        if pct_change > 2 and limit_up_today > 50:
            phase = 'main'
        elif pct_change > 0 and limit_up_today > limit_up_yesterday:
            phase = 'repair'
        elif pct_change < -1.5 and limit_up_today < 20:
            phase = 'freeze'
        elif pct_change > 0 and limit_up_today < 30:
            phase = 'divergence'
        else:
            phase = 'decline'
        g.sentiment_cache['phase'] = phase
        g.sentiment_cache['prev_limit_up'] = limit_up_today
        log.info(f"当前情绪周期: {phase} (大盘涨幅:{pct_change:.2f}%, 涨停:{limit_up_today})")
        return phase
    except Exception as e:
        log.error(f"更新情绪阶段失败: {str(e)}")
        return 'unknown'

def update_strategy_priority_v2(context):
    """
    [v2增强] 策略优先级动态调整（增加首板优先模式）
    修改点：
    1. 增加首板近期胜率权重
    2. 根据各模式近期胜率动态调整优先级
    3. 首板模式在decline/divergence阶段与弱转强同等优先
    4. 情绪上升期首板获得更大候选池(1.5x)
    """
    phase = update_sentiment_phase(context)

    # [新增] 获取各模式近期胜率
    def calc_rate(stats):
        if not stats or len(stats) < 3:
            return 0.5
        recent = stats[-10:]
        success = sum(1 for t in recent if t.get('success', False))
        return float(success) / len(recent) if recent else 0.5

    sb_stats = getattr(g, 'sb_trade_stats', [])
    rzq_stats = getattr(g, 'rzq_trade_stats', [])

    sb_success_rate = calc_rate(sb_stats)
    rzq_success_rate = calc_rate(rzq_stats)

    if phase == 'low_success_rate':
        # 一进二失效时，根据首板vs弱转强的近期表现决定
        if sb_success_rate >= rzq_success_rate:
            g.priority_config = ["sb", "rzq"]
            log.warning("【策略优先级v2】一进二失效，首板胜率更高(%s%%)：首板 > 弱转强" % int(sb_success_rate * 100))
        else:
            g.priority_config = ["rzq", "sb"]
            log.warning("【策略优先级v2】一进二失效，弱转强胜率更高(%s%%)：弱转强 > 首板" % int(rzq_success_rate * 100))
        return

    if phase in ['main', 'repair']:
        # 上升期：一进二优先，但首板获得更大候选池
        g.priority_config = ["yje", "sb", "rzq"]
        g.sb_pool_boost = 1.5
        log.info("情绪阶段[%s]，策略优先级：一进二 > 首板 > 弱转强 | 首板池加成: 1.5x" % phase)
    elif phase == 'divergence':
        # 分歧期：首板和弱转强并列优先
        if sb_success_rate > 0.4:
            g.priority_config = ["sb", "rzq", "yje"]
            log.info("情绪阶段[%s]，首板表现好：首板 > 弱转强 > 一进二" % phase)
        else:
            g.priority_config = ["rzq", "sb", "yje"]
            log.info("情绪阶段[%s]，策略优先级：弱转强 > 首板 > 一进二" % phase)
    elif phase == 'freeze':
        g.priority_config = ["rzq", "sb", "yje"]
        log.info("情绪阶段[%s]，策略优先级：弱转强 > 首板 > 一进二" % phase)
    else:
        # decline阶段：根据首板实际胜率动态调整
        if sb_success_rate >= 0.45:
            g.priority_config = ["sb", "rzq", "yje"]
            log.warning("情绪阶段[%s]，首板胜率高(%s%%)：首板 > 弱转强 > 一进二" % (phase, int(sb_success_rate * 100)))
        else:
            g.priority_config = ["rzq", "sb", "yje"]
            log.warning("情绪阶段[%s]，策略优先级：弱转强 > 首板 > 一进二（全模式开启）" % phase)
def check_weibi_signal(context):
    time_now = context.current_dt
    hour = time_now.hour
    minute = time_now.minute
    
    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)
    
    if not (is_morning or is_afternoon):
        return
        
    if minute == g.last_weibi_check_minute:
        return
    g.last_weibi_check_minute = minute
    current_data = get_current_data()
    max_pos = max(1, int(g.max_positions * g.position_ratio))
    if not hasattr(g, 'yje_pending_list') or not g.yje_pending_list:
        return
    monitor_list = [str(s) for s in g.yje_pending_list
                    if str(s) not in context.portfolio.positions
                    and str(s) not in getattr(g, 'yje_weibi_bought', [])
                    and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not monitor_list:
        return
    current_time = context.current_dt.strftime('%H:%M:%S')
    log.info(f"【一进二委比监控-{current_time}】监控{len(monitor_list)}只")
    for stock in monitor_list:
        try:
            stock = str(stock)
            if is_one_word_limit(stock, context):
                continue

            # 【新增】过滤创业板/科创板
            if is_growth_board(stock):
                continue
            if len(context.portfolio.positions) >= max_pos:
                break

            current_price = current_data[stock].last_price
            day_open = current_data[stock].day_open
            
            # 【v2修改】涨幅基于昨日收盘价pre_close计算
            hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
            pre_close = hist['close'][0] if len(hist) > 0 else day_open
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0

            # 一进二五维评分买入（阈值：五维>=125或总分>=165，涨幅>=5%）
            should_buy_5d, total_score, signals = check_yje_5d_buy_signal(stock, context)

            # 【新增】YJE深度复盘日志（每1分钟或触发时）
            try:
                auction_score = signals.get('auction_score', 0)
                attack_score = signals.get('today_attack_quality', 0)
                attack_details = signals.get('attack_details', {}) or {}
                wave_score = signals.get('attack_wave', 0)
                wave_details = signals.get('attack_wave_details', {}) or {}
                strength_score = signals.get('intraday_strength', 0)
                strength_details = signals.get('intraday_details', {}) or {}
                large_score = signals.get('large_order_score', 0)
                enhanced_score = signals.get('enhanced_score', 0)
                enhanced_breakdown = signals.get('enhanced_breakdown', {}) or {}
                five_d = signals.get('five_dimension_score', 0)
                rise_lv = signals.get('rise_low_volume_v2', 0)
                    
                slope = attack_details.get('slope_per_min', 0) if isinstance(attack_details, dict) else 0
                drawdown = attack_details.get('max_drawdown_pct', 0) if isinstance(attack_details, dict) else 0
                big_pct = attack_details.get('big_order_pct', 0) if isinstance(attack_details, dict) else 0
                final_pct = attack_details.get('final_5min_pct', 0) if isinstance(attack_details, dict) else 0
                    
                wave_raw = wave_details.get('raw_score', 0) if isinstance(wave_details, dict) else 0
                wave_con = wave_details.get('consecutive_max', 0) if isinstance(wave_details, dict) else 0
                wave_dev = wave_details.get('price_deviation', 0) if isinstance(wave_details, dict) else 0
                wave_large = wave_details.get('large_ratio', 0) if isinstance(wave_details, dict) else 0
                    
                day_high = strength_details.get('day_high', 0) if isinstance(strength_details, dict) else 0
                day_low = strength_details.get('day_low', 0) if isinstance(strength_details, dict) else 0
                day_curr = strength_details.get('current', 0) if isinstance(strength_details, dict) else 0
                day_pos = strength_details.get('position_in_range', 0) if isinstance(strength_details, dict) else 0
                    
                es = enhanced_breakdown
                speed_s = es.get('rise_speed', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                vol_s = es.get('volume_ratio', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                amp_s = es.get('volume_amplify', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                avg_s = es.get('avg_line_support', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                sector_s = es.get('sector_strength', {}).get('raw_score', 0) if isinstance(es, dict) else 0
                    
                trigger_flag = "✅" if should_buy_5d else "❌"
                trigger_text = signals.get('trigger', '未触发')
                    
                log.info(f"【YJE-深度复盘】{current_time} | {stock}({current_data[stock].name}) | 涨幅(昨收):{rise_pct:.2f}% | "
                            f"竞价:{auction_score} | "
                            f"攻质:{attack_score}(斜{slope:.4f},撤{drawdown:.2f}%,大{big_pct:.2f}%,尾{final_pct:.2f}%) | "
                            f"攻波:{wave_score}(原{wave_raw},连{wave_con},偏{wave_dev:.2%},大{wave_large:.2f}) | "
                            f"强度:{strength_score:.1f}(高{day_high:.2f}/低{day_low:.2f}/当{day_curr:.2f}/位{day_pos:.1f}%) | "
                            f"大单:{large_score}(比{wave_large:.2f}) | "
                            f"增强:{enhanced_score:.1f}(速{speed_s}/量{vol_s}/放{amp_s}/均{avg_s}/板{sector_s}) | "
                            f"无量减:{rise_lv} | "
                            f"五维:{five_d}/220 | 总分:{total_score:.1f}/320 | "
                            f"触发:{trigger_flag}{trigger_text}")
                    
                log.info(f"【YJE-汇总】{stock} | 综合:{total_score:.1f} | 五维:{five_d}/220 | "
                            f"竞价:{auction_score} | 攻质:{attack_score} | 攻波:{wave_score} | "
                            f"强度:{strength_score:.0f} | 大单:{large_score} | 增强:{enhanced_score:.1f} | 无量:{rise_lv} | "
                            f"触发:{trigger_text}")
            except Exception as e:
                log.error(f"【YJE-深度复盘错误】{stock}: {e}")    

                
            if should_buy_5d:
                target_value = context.portfolio.total_value * g.position_ratio / g.yje_max_positions
                amount = int(target_value / current_price / 100) * 100
                actual_value = amount * current_price
                if context.portfolio.available_cash < actual_value or amount <= 0:
                    continue
                log.info(f"【一进二-五维买入】{current_time} | {stock}({current_data[stock].name}) | "
                        f"涨幅(昨收):{rise_pct:.2f}% | 总分:{total_score} | 五维:{signals.get('five_dimension_score',0)} | "
                        f"原因:{signals.get('trigger', '未知')}")
                order_target_value(stock, target_value)
                g.position_modes[stock] = 'yje'
                g.today_bought[stock] = current_price
                g.yje_weibi_bought.append(stock)
                record_yje_trade_result(context, stock, 0)

                # 【新增】记录买入
                g.buy_records[stock] = {
                    'time': context.current_dt,
                    'price': current_price,
                    'mode': 'yje',
                    'reason': '一进二8%兜底',
                    'score': rise_pct
                }

                # 【新增】记录买入
                g.buy_records[stock] = {
                    'time': context.current_dt,
                    'price': current_price,
                    'mode': 'yje',
                    'reason': signals.get('trigger', '未知'),
                    'score': total_score
                }
                continue

            # 【P2修复】使用统一委比获取函数
            weibi_value, weibi_source = get_weibi_value(stock, context)
            if weibi_value is not None and weibi_value >= 80:
                target_value = context.portfolio.total_value * g.position_ratio / g.yje_max_positions
                amount = int(target_value / current_price / 100) * 100
                actual_value = amount * current_price
                if context.portfolio.available_cash < actual_value or amount <= 0:
                    continue
                log.info(f"【一进二委比买入】{current_time} | {stock} | 委比:{weibi_value:.1f}%({weibi_source}) | 涨幅(昨收):{rise_pct:.2f}%")
                order_target_value(stock, target_value)
                g.position_modes[stock] = 'yje'
                g.today_bought[stock] = current_price
                g.yje_weibi_bought.append(stock)
                record_yje_trade_result(context, stock, 0)
        except Exception as e:
            log.error(f"【一进二委比监控错误】{stock}: {str(e)}")

def check_compatibility_buy(context):
    time_now = context.current_dt
    hour = time_now.hour
    minute = time_now.minute
    
    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)
    
    if not (is_morning or is_afternoon):
        return
        
    if not hasattr(g, 'yje_pending_list') or not g.yje_pending_list:
        return
    current_data = get_current_data()
    max_pos = max(1, int(g.max_positions * g.position_ratio))
    if not hasattr(g, 'yje_weibi_bought'):
        g.yje_weibi_bought = []
    compat_list = [str(s) for s in g.yje_pending_list
                    if str(s) not in context.portfolio.positions
                    and str(s) not in g.yje_weibi_bought
                    and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not compat_list:
        return
    current_time = context.current_dt.strftime('%H:%M:%S')
    for stock in compat_list:
        try:
            stock = str(stock)
            if is_one_word_limit(stock, context):
                continue

            # 【新增】过滤创业板/科创板
            if is_growth_board(stock):
                continue
            if len(context.portfolio.positions) >= max_pos:
                return
            current_price = current_data[stock].last_price
            # 【v2修改】涨幅基于昨日收盘价pre_close计算
            hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
            pre_close = hist['close'][0] if len(hist) > 0 else current_price
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
            # 【新增】检查是否已持仓
            if stock in context.portfolio.positions:
                continue

            # 【新增】检查是否已买入（防止重复兜底）
            if stock in g.yje_weibi_bought:
                continue

            # 【新增】检查是否涨停或接近涨停（涨幅>=9.8%视为不可买入）
            if rise_pct >= 9.8:
                log.info(f"【一进二兜底跳过】{stock} 涨幅{rise_pct:.1f}%>=9.8%，已涨停或即将涨停，不买入")
                continue

            if 8.0 <= rise_pct < 9.8:
                target_value = context.portfolio.total_value * g.position_ratio / g.yje_max_positions
                amount = int(target_value / current_price / 100) * 100
                actual_value = amount * current_price
                if context.portfolio.available_cash < actual_value or amount <= 0:
                    continue
                log.info(f"【一进二8%兜底买入】{current_time} | {stock} | 涨幅(昨收):{rise_pct:.2f}%")
                order_target_value(stock, target_value)
                g.position_modes[stock] = 'yje'
                g.today_bought[stock] = current_price
                g.yje_weibi_bought.append(stock)
                record_yje_trade_result(context, stock, 0)
        except Exception as e:
            log.error(f"【一进二兜底买入错误】{stock}: {str(e)}")

def buy_yje_mode(context):
    current_time = context.current_dt.strftime('%H:%M:%S')
    if len(g.yje_stock_list) == 0:
        log.info("【买入-一进二模式】股票池为空，跳过")
        return
    
    # 【新增】一进二竞价预计算
    g.yje_auction_scores = {}
    time_now = context.current_dt.strftime('%H:%M')
    if time_now <= '09:30':
        log.info("【一进二-竞价预计算】正在计算监控池竞价强度...")
        valid_count = 0
        for stock in g.yje_stock_list:
            try:
                stock = str(stock)
                score, details = get_auction_signal(stock, context)
                g.yje_auction_scores[stock] = (score, details)
                if score > 0:
                    valid_count += 1
            except Exception as e:
                g.yje_auction_scores[stock] = (0, {'error': str(e)})
        log.info(f"【一进二-竞价预计算完成】共{len(g.yje_auction_scores)}只，有效评分{valid_count}只")
    
    g.yje_pending_list = [str(s) for s in g.yje_stock_list]
    g.yje_weibi_bought = []
    
    # 【新增】打印一进二股票池
    log.info("========== 一进二股票池 ==========")
    current_data = get_current_data()
    for stock in g.yje_stock_list:
        try:
            name = current_data[str(stock)].name
            log.info(f"  {stock}({name})")
        except:
            log.info(f"  {stock}(未知)")
    
    one_word = sum(1 for s in g.yje_stock_list if is_one_word_limit(str(s), context))
    tradable = len(g.yje_stock_list) - one_word
    log.info(f"【一进二买入初始化-{current_time}】候选{len(g.yje_stock_list)}只 | 可交易{tradable}只 | 一字板{one_word}只")

def buy(context):
    use_yje = 'yje' in g.priority_config and len(g.yje_stock_list) > 0
    use_sb = 'sb' in g.priority_config and len(g.sb_stock_list) > 0
    use_rzq = 'rzq' in g.priority_config and len(g.rzq_stock_list) > 0

    # 【新增】09:28开盘前清理僵尸持仓，释放仓位
    try:
        pre_buy_cleanup(context)
    except Exception as e:
        log.error(f"【buy】仓位预清理错误: {e}")

    log.info(f"【策略选择】优先级:{g.priority_config} | 一进二:{len(g.yje_stock_list)}只 | 首板:{len(g.sb_stock_list)}只 | 弱转强:{len(g.rzq_stock_list)}只")
    if use_yje:
        buy_yje_mode(context)
    if use_sb:
        buy_sb_mode(context)
    if use_rzq:
        handle_rzq_buy(context)

# ============================================================================
# 第七部分：卖出相关（四模块分别处理）
# ============================================================================

def record_sell_result(context, stock, profit_pct, reason):
    """记录卖出结果（供各卖出函数调用）"""
    stock = str(stock)
    log.info(f"【卖出记录】{stock} | 盈亏:{profit_pct:.2f}% | 原因:{reason}")
    mode = g.position_modes.get(stock, 'unknown')
    if mode == 'yje' and context is not None:
        record_yje_trade_result(context, stock, profit_pct)

def initialize_sell_conditions(stock, open_price, pre_close, context):
    stock = str(stock)
    mode = g.position_modes.get(stock, 'unknown')
    g.opening_prices[stock] = open_price
    if mode == 'sb':
        condition = {'type': 'sb_intraday', 'was_limit_up': False, 'description': '首板尾盘止盈止损策略'}
        g.sell_conditions[stock] = condition
        if stock not in g.sb_sell_conditions:
            g.sb_sell_conditions[stock] = {}
        return condition
    open_pct = (open_price - pre_close) / pre_close * 100
    if open_pct > 5:
        condition = {'type': 'high_open', 'open_pct': open_pct, 'stop_loss': 0, 'time_exit': '14:30'}
    elif 0 <= open_pct <= 5:
        condition = {'type': 'flat_open', 'open_pct': open_pct, 'stop_loss': -2, 'time_exit': '10:00'}
    elif -2 <= open_pct < 0:
        condition = {'type': 'low_open', 'open_pct': open_pct, 'stop_loss': -7, 'time_exit': '10:00'}
    else:
        condition = {'type': 'extreme_low', 'open_pct': open_pct, 'immediate_sell': True}
    g.sell_conditions[stock] = condition
    mode_str = '一进二' if mode == 'yje' else '弱转强'
    log.info(f"【卖出策略-{mode_str}】{stock}: 开盘{open_pct:.2f}% → {condition['type']}")
    return condition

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
        if mode == 'sb' and open_pct <= -7:
            if open_price > current_data[stock].low_limit:
                log.info(f"【首板-开盘止损】{stock} 低开{open_pct:.2f}%")
                record_sb_sell(context, stock, '开盘止损-7%', open_price)
                continue
        condition = initialize_sell_conditions(stock, open_price, pre_close, context)
        if condition.get('type') == 'extreme_low':
            if open_price > current_data[stock].low_limit:
                mode_str = '一进二' if mode == 'yje' else '弱转强'
                log.info(f"【大幅低开-立即卖出-{mode_str}】{stock} 低开{condition['open_pct']:.2f}%")
                if mode == 'yje':
                    profit_pct = (open_price - context.portfolio.positions[stock].avg_cost) / context.portfolio.positions[stock].avg_cost * 100
                    record_yje_trade_result(context, stock, profit_pct)
                order_target(stock, 0)
                g.position_modes.pop(stock, None)
                g.sell_conditions.pop(stock, None)
        elif open_price >= current_data[stock].high_limit * 0.995:
                log.info(f"【竞价涨停-{mode}】{stock} 开盘涨停，继续持有")
                if stock not in g.sell_conditions:
                    g.sell_conditions[stock] = {}
                g.sell_conditions[stock]['is_limit_up'] = True
                if mode == 'sb':
                    g.sb_sell_conditions[stock] = {'was_limit_up': True}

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
        position = context.portfolio.positions.get(stock)
        cost = position.avg_cost if position else pre_close
        profit_pct = (curr_price - cost) / cost * 100 if cost else 0
        mode = g.position_modes.get(stock, 'unknown')
        if mode == 'sb':
            if profit_pct <= -7.0:
                log.info(f"【首板止损-跌破-7%】{stock} 盈亏:{profit_pct:.2f}%")
                record_sb_sell(context, stock, '盘中止损:跌破-7%', curr_price)
                continue
            if curr_price >= current_data[stock].high_limit * 0.998:
                if stock not in g.sb_sell_conditions:
                    g.sb_sell_conditions[stock] = {}
                g.sb_sell_conditions[stock]['was_limit_up'] = True
                if stock not in g.sell_conditions:
                    g.sell_conditions[stock] = {}
                g.sell_conditions[stock]['is_limit_up'] = True
                log.info(f"【首板封板】{stock} 成功封板，持有")
                continue
        mode_str = '一进二' if mode == 'yje' else '弱转强'
        if profit_pct <= -7.0:
            log.info(f"【盘中止损-{mode_str}】{stock} 盈亏:{profit_pct:.2f}% 跌破-7%")
            if mode == 'yje':
                record_yje_trade_result(context, stock, profit_pct)
            order_target(stock, 0)
            g.position_modes.pop(stock, None)
            g.sell_conditions.pop(stock, None)
            continue
        if curr_price >= current_data[stock].high_limit * 0.995:
            log.info(f"【盘中涨停-{mode_str}】{stock} 封板，持有")
            if stock not in g.sell_conditions:
                g.sell_conditions[stock] = {}
            g.sell_conditions[stock]['is_limit_up'] = True
            continue

def sell_intraday_monitor(context):
    """
    【v2增强版】盘中实时监控止损（-7%硬止损 + 涨停开板检测 + fall_low_volume保护）
    执行频率：handle_data 每分钟调用（9:30-11:30, 13:00-14:30）
    T+1隔离：当日买入（g.today_bought）不卖
    【v2新增】fall_low_volume>=10时暂停硬止损防被洗出
    """
    current_data = get_current_data()
    current_time = context.current_dt.strftime('%H:%M:%S')

    for stock in list(context.portfolio.positions.keys()):
        stock = str(stock)

        # T+1隔离：当日买入不卖
        if stock in g.today_bought:
            continue

        position = context.portfolio.positions[stock]
        # 只有可卖持仓（closeable_amount > 0）才处理
        if position.closeable_amount <= 0:
            continue

        try:
            current_price = current_data[stock].last_price
            avg_cost = position.avg_cost
            if avg_cost <= 0:
                continue

            profit_pct = (current_price - avg_cost) / avg_cost * 100
            mode = g.position_modes.get(stock, 'unknown')
            mode_name = {'yje': '一进二', 'sb': '首板', 'rzq': '弱转强'}.get(mode, '未知')
            high_limit = current_data[stock].high_limit

            # 涨停状态维护与开板检测（封单不足1000手立即卖出）
            if current_price >= high_limit * 0.998:
                try:
                    tick = get_current_tick(stock)
                    if tick and tick['b1_v'] is not None and tick['b1_v'] < 1000:
                        log.info(f"【盘中开板卖出-{mode_name}】{current_time} | {stock} | 封单{tick['b1_v']}手 | 触发开板保护")
                        order_target_value(stock, 0)
                        g.position_modes.pop(stock, None)
                        g.sell_conditions.pop(stock, None)
                        g.sb_sell_conditions.pop(stock, None)
                        record_sell_result(context, stock, profit_pct, '盘中涨停开板保护')
                        continue
                except:
                    pass

                # 封单充足，标记涨停持有
                if stock not in g.sell_conditions:
                    g.sell_conditions[stock] = {}
                g.sell_conditions[stock]['is_limit_up'] = True
                if mode == 'sb':
                    if stock not in g.sb_sell_conditions:
                        g.sb_sell_conditions[stock] = {}
                    g.sb_sell_conditions[stock]['was_limit_up'] = True
                continue

            # 如果卖出档案标记为已涨停（且当前未涨停），清除标记并恢复盘中监控
            if g.sell_conditions.get(stock, {}).get('is_limit_up'):
                g.sell_conditions[stock]['is_limit_up'] = False
                log.info(f"【盘中监控-{mode_name}】{current_time} | {stock} | 涨停开板，清除持有标记，恢复止损监控")

            # 1. 盘中硬止损：亏损超过7%立即卖出（fall_low_volume保护除外）
            if profit_pct <= -7.0:
                # 【v2新增】下跌无量保护：fall_low_volume>=10时暂停硬止损
                flv_score, flv_details = calculate_fall_low_volume(stock, context)
                if flv_score >= 10:
                    log.info(f"【盘中止损保护-{mode_name}】{current_time} | {stock} | 盈亏:{profit_pct:.2f}% | 下跌无量({flv_details.get('level')})，暂停硬止损防被洗出")
                    continue  # 跳过本次止损，等待量能恢复或反弹
                
                log.info(f"【盘中止损-{mode_name}】{current_time} | {stock} | 盈亏:{profit_pct:.2f}% | 触发-7%硬止损")
                order_target_value(stock, 0)

                # 【新增】委托失败保护
                if stock in context.portfolio.positions and context.portfolio.positions[stock].total_amount > 0:
                    log.info(f"【盘中委托失败】{stock} 持仓仍在，保留模式标签")
                else:
                    g.position_modes.pop(stock, None)
                    g.sell_conditions.pop(stock, None)
                    g.sb_sell_conditions.pop(stock, None)
                    record_sell_result(context, stock, profit_pct, '盘中-7%硬止损')
                continue

        except Exception as e:
            log.error(f"【盘中卖出监控错误】{stock}: {str(e)}")



def monitor_limit_up_stocks(context):
    """
    【新增】实时监控持仓涨停股票的封单量
    每分钟执行，扫描所有标记为涨停持有的股票
    封单<1000手：立即卖出（炸板保护）
    1000<=封单<5000：预警日志
    封单>=5000：正常持有
    """
    current_data = get_current_data()
    current_time = context.current_dt.strftime('%H:%M:%S')

    for stock in list(context.portfolio.positions.keys()):
        stock = str(stock)

        # 只监控标记为涨停持有的股票
        if not g.sell_conditions.get(stock, {}).get('is_limit_up'):
            continue

        # 获取tick数据检查封单
        try:
            tick = get_current_tick(stock)
            if tick and tick.get('b1_v') is not None:
                fengdan = tick['b1_v']

                if fengdan < 1000:
                    # 【炸板保护】封单不足1000手，立即全仓卖出
                    position = context.portfolio.positions.get(stock)
                    if position and position.closeable_amount > 0:
                        mode = g.position_modes.get(stock, '未知')
                        mode_name = {'yje':'一进二','sb':'首板','rzq':'弱转强'}.get(mode, mode)
                        profit_pct = (current_data[stock].last_price - position.avg_cost) / position.avg_cost * 100

                        log.info(f"【炸板保护-紧急卖出】{current_time} | {stock}({current_data[stock].name}) | "
                                f"模式:{mode_name} | 封单:{fengdan}手<1000 | 盈亏:{profit_pct:.2f}% | 立即全仓卖出！")

                        order_target(stock, 0)

                        # 清理状态
                        if stock not in context.portfolio.positions or context.portfolio.positions[stock].total_amount == 0:
                            g.position_modes.pop(stock, None)
                            g.sell_conditions.pop(stock, None)
                            g.sb_sell_conditions.pop(stock, None)
                            record_sell_result(context, stock, profit_pct, '炸板保护-封单不足1000手')

                elif fengdan < 5000:
                    # 【预警】封单不足5000手，密切监控
                    mode = g.position_modes.get(stock, '未知')
                    mode_name = {'yje':'一进二','sb':'首板','rzq':'弱转强'}.get(mode, mode)
                    log.info(f"【炸板预警】{current_time} | {stock} | 模式:{mode_name} | 封单:{fengdan}手(不足5000，密切监控)")
        except:
            continue




def pre_buy_cleanup(context):
    """【新增】09:28开盘前只清理僵尸持仓（模式为'unknown'），释放仓位给新买入"""
    current_data = get_current_data()
    current_time = context.current_dt.strftime('%H:%M:%S')

    cleared = 0
    for stock in list(context.portfolio.positions.keys()):
        stock = str(stock)
        position = context.portfolio.positions.get(stock)
        if not position or position.closeable_amount <= 0:
            continue

        mode = g.position_modes.get(stock, 'unknown')

        # 只清理僵尸持仓（模式为'unknown'）
        if mode == 'unknown':
            log.info(f"【仓位清理-僵尸持仓】{current_time} | {stock} 模式未知，开盘卖出释放仓位")
            order_target(stock, 0)
            if stock not in context.portfolio.positions or context.portfolio.positions[stock].total_amount == 0:
                g.position_modes.pop(stock, None)
                g.sell_conditions.pop(stock, None)
                g.sb_sell_conditions.pop(stock, None)
            cleared += 1

    if cleared > 0:
        log.info(f"【仓位预清理完成】释放{cleared}只僵尸持仓，当前持仓:{len(context.portfolio.positions)}只")


def sell_1030_half_position(context):
    """
    【进阶版】10:30半仓止盈：仅对未涨停的昨日持仓执行
    首板涨停→保护到尾盘博次日溢价；一进二/弱转强涨停→保护博连板
    """
    current_data = get_current_data()
    current_time = context.current_dt
    hour = current_time.hour
    minute = current_time.minute
    if not (hour == 10 and minute == 30):
        return
    if not hasattr(g, 'half_sold_1030'):
        g.half_sold_1030 = set()
    
    for stock in list(context.portfolio.positions.keys()):
        stock = str(stock)
        mode = g.position_modes.get(stock, 'unknown')
        if mode not in ['yje', 'sb', 'rzq']:
            continue
        if stock in g.half_sold_1030:
            continue
            
        position = context.portfolio.positions.get(stock)
        if not position or position.total_amount == 0:
            continue
        
        # T+1隔离：当日买入不卖
        if position.closeable_amount == 0:
            continue
        
        # ========== 【核心进阶】涨停保护逻辑 ==========
        curr_price = current_data[stock].last_price
        high_limit = current_data[stock].high_limit
        
        if curr_price >= high_limit * 0.998:
            mode_name = {'yje': '一进二', 'rzq': '弱转强', 'sb': '首板'}.get(mode, mode)
            
            if mode == 'sb':
                protect_reason = '首板涨停，保护到尾盘博次日溢价'
            elif mode == 'yje':
                protect_reason = '一进二涨停，保护博连板'
            else:
                protect_reason = '弱转强涨停，保护博连板'
            
            log.info(f"【10:30涨停保护-{mode_name}】{stock} 已封板({curr_price:.2f}/{high_limit:.2f})，{protect_reason}，跳过半仓卖出")
            g.half_sold_1030.add(stock)
            continue
        
        if current_data[stock].paused:
            continue
        
        # ========== 未涨停股：执行半仓止盈 ==========
        half_amount = (position.closeable_amount // 2 // 100) * 100
        
        if half_amount >= 100:
            mode_name = {'yje': '一进二', 'rzq': '弱转强', 'sb': '首板'}.get(mode, mode)
            target_amount = position.total_amount - half_amount
            try:
                stock_name = get_security_info(stock).display_name
            except:
                stock_name = '未知'
            log.info(f"【10:30半仓止盈-{mode_name}】{stock}({stock_name}) 10:30未涨停，"
                    f"卖出可卖持仓{half_amount}股（可卖{position.closeable_amount}股），"
                    f"目标持仓{target_amount}股（含当日{position.total_amount - position.closeable_amount}股保留）")
            order_target(stock, target_amount)
            g.half_sold_1030.add(stock)
def sell_check_afternoon(context):
    current_data = get_current_data()
    current_time = context.current_dt
    hour = current_time.hour
    minute = current_time.minute
    if not (hour == 14 and minute >= 30):
        return
    for stock in list(context.portfolio.positions):
        stock = str(stock)
        mode = g.position_modes.get(stock, 'unknown')
        if mode not in ['yje', 'rzq', 'sb']:
            continue
        position = context.portfolio.positions.get(stock)
        if not position:
            continue

        # 【新增】T+1检查：当日买入不可卖
        if position.closeable_amount <= 0:
            log.info(f"【尾盘跳过-T+1】{stock} 当日买入(closeable_amount=0)，不卖出")
            continue

        # 【新增】当日买入标记检查（双重保险）
        if stock in g.today_bought:
            log.info(f"【尾盘跳过-T+1】{stock} 在今日买入列表中，不卖出")
            continue
        curr_price = current_data[stock].last_price
        high_limit = current_data[stock].high_limit
        cost = position.avg_cost
        profit_pct = (curr_price - cost) / cost * 100 if cost > 0 else 0
        if curr_price >= high_limit * 0.995:
            log.info(f"【尾盘-{mode}】{stock} 封板，持有过夜")
            if stock not in g.sell_conditions:
                g.sell_conditions[stock] = {}
            g.sell_conditions[stock]['is_limit_up'] = True
            if mode == 'sb':
                g.sb_sell_conditions[stock] = {'was_limit_up': True}
            continue
        mode_str = '一进二' if mode == 'yje' else ('弱转强' if mode == 'rzq' else '首板')
        if profit_pct > 0:
            log.info(f"【尾盘止盈-{mode_str}】{stock} 未涨停，盈亏:{profit_pct:.2f}%")
        else:
            log.info(f"【尾盘止损-{mode_str}】{stock} 未涨停，盈亏:{profit_pct:.2f}%")
        # 执行卖出委托
        order_target(stock, 0)

        # 【新增】委托后检查：如果持仓仍在（委托失败），保留模式标签
        if stock in context.portfolio.positions and context.portfolio.positions[stock].total_amount > 0:
            log.info(f"【尾盘委托失败】{stock} 持仓仍在，保留模式标签(模式:{mode})")
            # 不 pop position_modes 和 sell_conditions
        else:
            # 只有持仓真正清除了才清除模式
            if mode == 'yje':
                record_yje_trade_result(context, stock, profit_pct)
            elif mode == 'sb':
                record_sb_sell(context, stock, f'尾盘未涨停{profit_pct:.2f}%', curr_price)
            g.position_modes.pop(stock, None)
            g.sell_conditions.pop(stock, None)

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
                if stock_info is None or not hasattr(stock_info, 'concepts'):
                    continue
                concepts = stock_info.concepts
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
                today_data = get_price(stock, start_date=date_str, end_date=date_str,
                                       frequency='1m', fields=['high', 'close'], skip_paused=True)
                if today_data.empty:
                    continue
                if (today_data['high'].max() >= high_limit * 0.998 and current_data[stock].last_price < high_limit * 0.995):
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
                            if mode == 'yje':
                                profit_pct = (current_data[stock].last_price - context.portfolio.positions[stock].avg_cost) / context.portfolio.positions[stock].avg_cost * 100
                                record_yje_trade_result(context, stock, profit_pct)
                            elif mode == 'sb':
                                record_sb_sell(context, stock, f'概念炸板({concept})', current_data[stock].last_price)
                            else:
                                order_target(stock, 0)
                            g.position_modes.pop(stock, None)
                            g.sell_conditions.pop(stock, None)
    except Exception as e:
        log.error(f"【炸板监控错误】{str(e)}")

# ============================================================================
# 第八部分：持仓管理与日志（已添加仓位分布打印）
# ============================================================================

def print_position_info(context):
    all_value = context.portfolio.total_value
    current_data = get_current_data()
    log.info("========== 持仓信息（三模块）==========")
    mode_label = {'yje': '一进二', 'rzq': '弱转强', 'sb': '首板'}
    sb_positions = []
    other_positions = []
    for position in list(context.portfolio.positions.values()):
        securities = str(position.security)
        mode = g.position_modes.get(securities, 'unknown')
        if mode == 'sb':
            sb_positions.append(position)
        else:
            other_positions.append(position)
    
    # 新增：显示各模式资金占比
    total_value = context.portfolio.total_value
    rzq_value = sum(pos.value for pos in context.portfolio.positions.values() 
                   if g.position_modes.get(str(pos.security)) == 'rzq')
    yje_value = sum(pos.value for pos in context.portfolio.positions.values() 
                   if g.position_modes.get(str(pos.security)) == 'yje')
    sb_value = sum(pos.value for pos in context.portfolio.positions.values() 
                  if g.position_modes.get(str(pos.security)) == 'sb')
    
    log.info(f"【仓位分布】弱转强:{rzq_value/total_value*100:.1f}% | "
             f"一进二:{yje_value/total_value*100:.1f}% | "
             f"首板:{sb_value/total_value*100:.1f}%")
    
    if sb_positions:
        log.info(f"【首板持仓】共{len(sb_positions)}只:")
        for position in sb_positions:
            securities = str(position.security)
            cost = position.avg_cost
            price = position.price
            ret = 100 * (price / cost - 1)
            value = position.value
            amount = position.total_amount
            was_hl = g.sb_sell_conditions.get(securities, {}).get('was_limit_up', False)
            status = "已封板" if was_hl else "未涨停"
            log.info(f"  {securities}({get_security_info(securities).display_name}) [{status}]")
            log.info(f"    成本:{cost:.2f} 现价:{price:.2f} 收益:{ret:.2f}% 市值:{value:.2f}元")
    if other_positions:
        log.info(f"【其他持仓】共{len(other_positions)}只:")
        for position in other_positions:
            securities = str(position.security)
            cost = position.avg_cost
            price = position.price
            ret = 100 * (price / cost - 1)
            value = position.value
            amount = position.total_amount
            mode = g.position_modes.get(securities, 'unknown')
            mode_str = mode_label.get(mode, '未知')
            today_profit_str = ""
            if securities in g.today_bought:
                buy_price = g.today_bought[securities]
                today_profit = (price - buy_price) / buy_price * 100
                today_profit_str = f" | 当日盈亏:{today_profit:.2f}%"
            log.info(f"  {securities}({get_security_info(securities).display_name}) 模式:{mode_str}{today_profit_str}")
            log.info(f"    成本:{cost:.2f} 现价:{price:.2f} 收益:{ret:.2f}% 持仓:{amount}股 市值:{value:.2f}元")
    # 【新增】打印当日买入记录
    if hasattr(g, 'buy_records') and g.buy_records:
        log.info("========== 当日买入记录 ==========")
        for stock, r in g.buy_records.items():
            log.info(f"  {stock} | 模式:{r['mode']} | 价格:{r['price']:.2f} | 原因:{r['reason']} | 总分:{r['score']}")
    else:
        log.info("========== 当日买入记录: 无 ==========")

    log.info(f"总资产: {all_value:.2f}")

def daily_reset(context):
    current_positions = set([str(s) for s in context.portfolio.positions.keys()])
    yje_f = sum(1 for s in g.failed_buy_list if str(s) in [str(x) for x in g.yje_stock_list])
    rzq_f = sum(1 for s in g.failed_buy_list if str(s) in [str(x) for x in g.rzq_stock_list])
    sb_f = sum(1 for s in g.failed_buy_list if str(s) in [str(x) for x in g.sb_stock_list])
    if g.failed_buy_list:
        log.info(f"【当日统计】买入失败:{len(g.failed_buy_list)}只 (一进二:{yje_f} 弱转强:{rzq_f} 首板:{sb_f})")
    if g.yje_trade_stats:
        recent_3d = [t for t in g.yje_trade_stats if (context.current_dt.date() - t['date']).days <= 3]
        if recent_3d:
            sc = sum(1 for t in recent_3d if t['success'])
            log.info(f"【一进二近3日】{len(recent_3d)}笔 成功{sc}笔 胜率{sc/len(recent_3d):.1%}")
    print_sb_trade_summary(context)
    g.position_modes = {str(k): v for k, v in g.position_modes.items() if str(k) in current_positions}
    g.sell_conditions = {str(k): v for k, v in g.sell_conditions.items() if str(k) in current_positions}
    g.sb_sell_conditions = {str(k): v for k, v in g.sb_sell_conditions.items() if str(k) in current_positions}
    g.half_sold_1030 = set()
    g.failed_buy_list = []
    g.opening_prices = {}
    g.last_check_minute = -1
    g.last_concept_check = -1
    g.last_weibi_check_minute = -1
    g.last_sb_weibi_minute = -1
    g.last_rzq_weibi_minute = -1
    g.today_bought = {}
    g.rzq_auction_scores = {}
    g.rzq_weibi_bought = []
    try:
        cleanup_zrzq_expired_stocks(context)
    except Exception as e:
        log.error(f"【daily_reset】ZRZQ清理错误: {e}")
    # 【新增】归档当日买入记录
    if hasattr(g, 'buy_records'):
        for stock, record in g.buy_records.items():
            g.buy_history.append(record)
        log.info(f"【当日统计】买入记录归档: {len(g.buy_records)}条")
        g.buy_records = {}

    log.info(f"【每日重置】完成，当前持仓: {len(current_positions)}只")

# ============================================================================
# 第九部分：初始化（四模块）
# ============================================================================

def initialize(context):
    set_option('use_real_price', True)
    set_option('avoid_future_data', True)
    set_option("match_by_signal", True)
    log.set_level('system', 'error')
    set_order_cost(OrderCost(open_tax=0, close_tax=0.001, open_commission=0.0003,
                             close_commission=0.0003, close_today_commission=0, min_commission=5), type='stock')
    set_slippage(FixedSlippage(0.005))
    # ---- 通用参数 ----
    g.max_positions = 10
    g.position_ratio = 1.0
    g.jqfactor = 'VOL5'
    g.sort = True
    # ---- 一进二参数 ----
    g.yje_max_positions = 4
    g.yje_stock_list = []
    g.yje_pending_list = []
    g.yje_weibi_bought = []
    g.yje_trade_stats = []
    g.yje_strength_scores = {}
    g.yje_auction_scores = {}       # 【新增】一进二竞价评分缓存
    # ---- 弱转强参数（含ZRZQ共享40%） ----
    g.rzq_stock_list = []
    g.rzq_max_ratio = 0.40
    g.rzq_max_positions = 4
    g.rzq_pending_list = []
    g.rzq_weibi_bought = []
    g.rzq_auction_scores = {}
    g.last_rzq_weibi_minute = -1

    # ---- 主动弱转强参数（ZRZQ） ----
    g.zrzq_stock_list = []
    g.zrzq_first_limit_stocks = {}
    g.zrzq_monitor_stocks = {}
    g.zrzq_priority_set = set()
    # ---- 首板参数 ----
    g.sb_max_positions = 100
    g.sb_buy_max_positions = 4
    g.sb_max_ratio = 0.30
    g.sb_stock_list = []
    g.sb_pending_list = []
    g.sb_bought_list = []
    g.sb_weibi_bought = []
    g.sb_trade_log = []
    g.sb_sell_conditions = {}
    g.buy_records = {}  # 【新增】当日买入记录
    g.buy_history = []  # 【新增】历史买入记录（用于回测统计）
    g.last_sb_weibi_minute = -1
    g.sb_auction_scores = {}
    g.sb_blocked_by_rise_risk = {}  # 【新增】首板rise_risk拦截复活池
    # ---- 情绪与风控 ----
    g.sentiment_cache = {'phase': 'unknown', 'prev_limit_up': 0}
    g.priority_config = ["yje", "sb", "rzq"]
    g.trade_stats = {}
    g.limit_up_count = 0
    g.concept_pool = []
    # ---- 持仓与状态 ----
    g.position_modes = {}
    g.sell_conditions = {}
    g.failed_buy_list = []
    g.opening_prices = {}
    g.today_bought = {}
    g.half_sold_1030 = set()
    # ---- 监控参数 ----
    g.last_check_minute = -1
    g.last_weibi_check_minute = -1
    g.last_concept_check = -1
    # ---- 定时任务 ----
    run_daily(get_stock_list_v2, '09:25:45')
    run_daily(sell_check_open, '09:27:00')
    run_daily(buy, '09:28:00')
    run_daily(sell_1030_half_position, '10:30:00')
    run_daily(sell_check_afternoon, '14:30:00')
    run_daily(print_position_info, '15:02:00')
    run_daily(daily_reset, '15:05:00')
    log.info("========== 四模式量化策略 v2 初始化完成 ==========")
    log.info("【v2分数体系】竞价90(75+jd15)+攻击质量65+攻击波20+日内强度35+大单10=五维220分")
    log.info("【v2分数体系】增强因子100分 + rise_low_volume_v2(0~-15分) = 综合320分")
    log.info("模块1：一进二（yje）五维评分体系 | 监控池20只")
    log.info("模块2：弱转强（rzq）40%资金硬上限 | 最多4只（含ZRZQ主动弱转强）")
    log.info("模块3：首板（sb）五维320分制评分体系 + 增强因子100分直接叠加")
    log.info("模块4：主动弱转强（zrzq）首板后平台整理2-8天选股 | 优先买入")
    log.info("【v2-首板买入触发】五维>=130分 或 总分>=170分 且涨幅(昨收)>=5%")
    log.info("【v2-首板兜底买入】涨幅7%-9.5%(基于昨收)，攻击质量>=20或涨幅>=7%，增强>=50，无量>-10")
    log.info("【v2-一进二买入触发】五维>=125 或 总分>=165 且涨幅(昨收)>=5%")
    log.info("【v2-弱转强买入触发】五维>=100 或 总分>=130 且涨幅(昨收)>=3%")
    log.info("【v2-极速通道】竞价>=70 + 涨幅达标 + rise_risk<15（防诱多）")
    log.info("【v2-早市低门槛】五维>=90 + 涨幅>=7% + 委比>=60% + rise_risk<15")
    log.info("【v2-卖出保护】profit_pct<=-7%且fall_low_volume>=10时暂停硬止损防被洗出")
    log.info("【v2-涨幅计算】所有模块涨幅统一基于昨日收盘价(pre_close)计算")
    log.info("【卖出策略】尾盘未涨停 或 跌破-7%（一进二/首板/弱转强统一）")
    log.info("【10:30半仓】10:30未涨停卖出50%可卖仓位（T+1合规，只卖昨日持仓）")

# ============================================================================
# 第十部分：handle_data主循环函数（盘中监控入口）
# ============================================================================

def before_trading_start(context):
    """盘前准备（聚宽自动调用，留空避免与09:25:45 run_daily重复执行）"""
    current_time = context.current_dt.strftime('%H:%M:%S')
    log.info(f"========== 盘前准备（{current_time}）==========")
    log.info("【盘前】09:25:45将通过run_daily执行选股，此处跳过避免重复")

def handle_data(context, data):
    """
    【v2】盘中主循环函数 - 每分钟执行一次
    负责调用各模式的实时监控逻辑（首板五维评分、一进二委比监控等）
    """
    current_time = context.current_dt
    hour = current_time.hour
    minute = current_time.minute
    
    # 只在交易时间内执行监控 (9:30-11:30, 13:00-14:30)
    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)
    
    if not (is_morning or is_afternoon):
        return
    
    # 确保pending_list已初始化（防御性编程）
    if not hasattr(g, 'yje_pending_list'):
        g.yje_pending_list = []
    if not hasattr(g, 'sb_pending_list'):
        g.sb_pending_list = []
    if not hasattr(g, 'rzq_pending_list'):
        g.rzq_pending_list = []
    
    # 执行一进二委比监控
    try:
        check_weibi_signal(context)
    except Exception as e:
        log.error(f"【handle_data】一进二监控错误: {e}")
    
    # 执行一进二兜底买入监控
    try:
        check_compatibility_buy(context)
    except Exception as e:
        log.error(f"【handle_data】一进二兜底错误: {e}")
    
    # 执行首板五维监控（核心买入逻辑）
    try:
        check_sb_weibi_signal(context)
    except Exception as e:
        log.error(f"【handle_data】首板监控错误: {e}")
    
    # 执行首板兜底买入监控
    try:
        check_sb_compatibility_buy(context)
    except Exception as e:
        log.error(f"【handle_data】首板兜底错误: {e}")
    
    # 执行弱转强(含ZRZQ)五维评分监控
    try:
        check_rzq_weibi_signal(context)
    except Exception as e:
        log.error(f"【handle_data】弱转强监控错误: {e}")
    
    # 执行弱转强(含ZRZQ)兜底买入监控
    try:
        check_rzq_compatibility_buy(context)
    except Exception as e:
        log.error(f"【handle_data】弱转强兜底错误: {e}")
    
    # 执行实时卖出监控
    try:
        sell_realtime_monitor(context)
    except Exception as e:
        log.error(f"【handle_data】卖出监控错误: {e}")
    
    # 执行概念炸板风控
    try:
        check_concept_implosion(context)
    except Exception as e:
        log.error(f"【handle_data】炸板风控错误: {e}")
    
    # 【v2新增】执行盘中增强止损监控（含fall_low_volume保护）
    try:
        sell_intraday_monitor(context)
    except Exception as e:
        log.error(f"【handle_data】盘中止损监控错误: {e}")

        # 【新增】实时监控持仓涨停板封单
        try:
            monitor_limit_up_stocks(context)
        except Exception as e:
            log.error(f"【handle_data】涨停板监控错误: {e}")