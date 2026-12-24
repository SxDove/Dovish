# 克隆自聚宽文章：https://www.joinquant.com/post/67291
# 标题：五周期趋势股  科技股试验版
# 作者：末墨46

"""
野人哥波段做T量化策略 - 完整开仓版（1分钟级）
修复：添加初始建仓逻辑 + 突破买入 + 阶段评分优化
"""

import numpy as np
import pandas as pd
import talib
import datetime
from jqdata import *
from jqfactor import *

class Global:
    pass
g = Global()

def initialize(context):
    set_option('use_real_price', True)
    set_option('avoid_future_data', True)
    set_option("match_by_signal", True)
    log.set_level('system', 'error')
    
    set_order_cost(OrderCost(
        open_tax=0, close_tax=0.001, 
        open_commission=0.0003, close_commission=0.0003,
        close_today_commission=0, min_commission=5
    ), type='stock')
    
    set_slippage(FixedSlippage(0.005))
    
    g.max_positions = 3
    g.stock_pool = [
        '601138.XSHG', '000977.XSHE', '300308.XSHE', '300394.XSHE', '300502.XSHE',
        '300476.XSHE', '002463.XSHE', '002475.XSHE', '300499.XSHE', '688661.XSHG',
        '300541.XSHE', '601869.XSHG', '300548.XSHE', '002916.XSHE', '300814.XSHE',
        '688256.XSHG', '688041.XSHG', '300474.XSHE', '688008.XSHG', '688981.XSHG',
        '688630.XSHG', '688035.XSHG', '002371.XSHE', '688120.XSHG', '688012.XSHG',
        '688082.XSHG', '300604.XSHE', '688072.XSHG', '300567.XSHE', '688126.XSHG',
        '688268.XSHG', '300346.XSHE', '688019.XSHE', '300655.XSHE', '300666.XSHE',
        '603160.XSHG', '600703.XSHG', '603986.XSHG', '688325.XSHG', '002050.XSHE',
        '002472.XSHE', '300124.XSHE', '603881.XSHG', '603629.XSHG', '300017.XSHE',
        '300442.XSHE', '002929.XSHE', '300383.XSHE', '603799.XSHG', '000933.XSHE',
        '600460.XSHG', '600352.XSHG', '002004.XSHE', '600025.XSHG', '601998.XSHG'
    ]
    
    g.params = {
        'max_single_position': 0.33,
        'base_positions': {
            'accumulation': 0.40,
            'wash': 0.60,
            'shake': 0.60,
            'trend': 0.70,
            'distribution': 0.00,      # 派发期不开新仓，只减仓
            'none': 0.30               # 未识别阶段也给30%仓位（避免空仓）
        },
        't_grid_threshold': 0.015,
        't_grid_extreme': 0.025,
        't_max_ratio': 0.30,
        't_timelimit': datetime.time(14, 30),
        'score_threshold': 50,         # 降低阈值，确保有股票能达标
        'open_breakout_pct': 0.07,     # 7%突破开仓
    }
    
    g.stage_data = {}
    g.t_positions = {}
    g.pre_10am_high = {}
    g.has_opened = {}                  # 记录今日是否已开仓（避免重复）
    
    # 调度
    run_daily(pre_market_analysis, time='09:00')
    run_daily(morning_10am_decision, time='10:00')
    run_daily(open_positions, time='09:31')        # 新增：开盘后立即建仓
    run_daily(force_close_t_positions, time='14:55')
    run_daily(post_market_summary, time='15:30')
    
    log.info("策略初始化完成：含初始建仓逻辑")

def handle_data(context, data):
    current_time = context.current_dt.time()
    
    # 1分钟级做T
    for stock in getattr(g, 'selected_stocks', []):
        if stock in g.stage_data:
            minute_level_monitor(context, stock, current_time, data)
    
    # 持仓风控
    risk_management(context, data)

def calculate_technical_indicators(hist):
    close = hist['close']
    high = hist['high']
    low = hist['low']
    volume = hist['volume']
    
    ma5 = close.rolling(5).mean().iloc[-1]
    ma10 = close.rolling(10).mean().iloc[-1]
    ma20 = close.rolling(20).mean().iloc[-1]
    ma60 = close.rolling(60).mean().iloc[-1] if len(close) >= 60 else ma20
    
    ma_convergence = close.rolling(5).mean().iloc[-5:].std() / ma5 if ma5 != 0 else 0
    
    dif, dea, macd_hist = talib.MACD(close.values, fastperiod=12, slowperiod=26, signalperiod=9)
    macd_dif = dif[-1] if len(dif) > 0 else 0
    macd_dea = dea[-1] if len(dea) > 0 else 0
    macd_bar = macd_hist[-1] if len(macd_hist) > 0 else 0
    
    rsi = talib.RSI(close.values, timeperiod=14)[-1] if len(close) >= 14 else 50
    cci = talib.CCI(high.values, low.values, close.values, timeperiod=14)[-1] if len(close) >= 14 else 0
    
    turnover_ratio = volume.iloc[-5:].mean() / volume.iloc[-20:].mean() if volume.iloc[-20:].mean() > 0 else 1
    
    high_20 = high.iloc[-20:].max()
    low_20 = low.iloc[-20:].min()
    price_position = (close.iloc[-1] - low_20) / (high_20 - low_20) if (high_20 - low_20) != 0 else 0.5
    
    price_gain = (close.iloc[-1] - close.iloc[-60]) / close.iloc[-60] if len(close) >= 60 else 0
    
    return {
        'close': close.iloc[-1],
        'ma5': ma5, 'ma10': ma10, 'ma20': ma20, 'ma60': ma60,
        'ma_convergence': ma_convergence,
        'macd_dif': macd_dif, 'macd_dea': macd_dea, 'macd_bar': macd_bar,
        'macd_above_zero': macd_dif > 0,
        'rsi': rsi,
        'cci': cci,
        'turnover_ratio': turnover_ratio,
        'price_position': price_position,
        'price_gain': price_gain,
        'volatility': close.pct_change().std() * np.sqrt(252)
    }

def detect_lifecycle_stage(indicators, hist):
    p = g.params
    scores = {'accumulation': 0, 'shake': 0, 'wash': 0, 'trend': 0, 'distribution': 0}
    
    # 吸筹期
    if indicators['ma_convergence'] < 0.02:
        scores['accumulation'] += 20
    if 1.0 <= indicators['turnover_ratio'] <= 1.5:
        scores['accumulation'] += 15
    if abs(indicators['macd_dif']) < 0.02 and indicators['macd_dif'] < 0:
        scores['accumulation'] += 20
    if 30 <= indicators['rsi'] <= 50:
        scores['accumulation'] += 15
    if abs(indicators['cci']) <= 100:
        scores['accumulation'] += 10
    if indicators['price_position'] < 0.3:
        scores['accumulation'] += 20
    
    # 震仓期
    if indicators['turnover_ratio'] > 2.0:
        scores['shake'] += 25
    if indicators['rsi'] < 35:
        scores['shake'] += 20
    if indicators['cci'] < -100:
        scores['shake'] += 15
    if 0.10 <= indicators['price_gain'] <= 0.25:
        scores['shake'] += 10
    
    # 洗盘期
    if indicators['ma_convergence'] < 0.03 and abs(indicators['ma5'] - indicators['ma10']) / indicators['ma10'] < 0.02:
        scores['wash'] += 25
    if 40 <= indicators['rsi'] <= 60:
        scores['wash'] += 15
    if 0.30 <= indicators['price_gain'] <= 0.60:
        scores['wash'] += 10
    
    # 主升浪
    if (indicators['ma5'] > indicators['ma10'] > indicators['ma20'] > indicators['ma60']):
        scores['trend'] += 30
    if indicators['macd_above_zero'] and indicators['macd_bar'] > 0:
        scores['trend'] += 20
    if 50 <= indicators['rsi'] <= 80:
        scores['trend'] += 15
    if indicators['cci'] > 100:
        scores['trend'] += 10
    if 0.50 <= indicators['price_gain'] <= 1.50:
        scores['trend'] += 10
    
    # 派发期
    if indicators['turnover_ratio'] > 2.0 and indicators['price_position'] > 0.8:
        scores['distribution'] += 25
    if indicators['rsi'] > 80:
        scores['distribution'] += 15
    if indicators['price_gain'] > 0.80:
        scores['distribution'] += 10
    
    max_stage = max(scores, key=scores.get)
    max_score = scores[max_stage]
    
    # 降低门槛，只要有基本趋势特征就给予阶段
    if max_score >= p['score_threshold']:
        return max_stage, scores
    else:
        # 默认根据趋势给阶段，避免全部'none'导致无法买入
        if indicators['ma5'] > indicators['ma20'] and indicators['price_gain'] > 0.20:
            return 'trend', scores
        elif indicators['ma5'] > indicators['ma20']:
            return 'wash', scores
        else:
            return 'accumulation', scores

def pre_market_analysis(context):
    """
    盘前分析：选股 + 阶段识别（不含买入，买入在09:31执行）
    """
    vol_data = {}
    valid_stocks = []
    
    for stock in g.stock_pool:
        try:
            hist = attribute_history(stock, 60, '1d', ['volume', 'close', 'high', 'low', 'money'], skip_paused=True)
            if len(hist) < 60:
                continue
            
            indicators = calculate_technical_indicators(hist)
            
            # 基础过滤：年线之上+20日线向上（趋势基本要求）
            ma250 = hist['close'].rolling(250).mean().iloc[-1] if len(hist) >= 250 else hist['close'].mean()
            if indicators['close'] > ma250 * 1.05 and indicators['close'] > indicators['ma20']:
                vol5_ratio = hist['volume'][-5:].mean() / hist['volume'][-10:-5].mean() if hist['volume'][-10:-5].mean() > 0 else 1
                
                vol_data[stock] = {
                    'vol5': vol5_ratio,
                    'indicators': indicators,
                    'hist': hist,
                    'ma250': ma250
                }
                valid_stocks.append(stock)
        except:
            continue
    
    # 选前3只
    if valid_stocks:
        sorted_stocks = sorted(valid_stocks, key=lambda x: vol_data[x]['vol5'], reverse=True)
        g.selected_stocks = sorted_stocks[:g.max_positions]
    else:
        g.selected_stocks = []
    
    log.info(f"盘前选股：{len(g.selected_stocks)}只进入监控")
    
    # 阶段识别
    for stock in g.selected_stocks:
        try:
            data = vol_data[stock]
            indicators = data['indicators']
            hist = data['hist']
            
            stage, scores = detect_lifecycle_stage(indicators, hist)
            
            g.stage_data[stock] = {
                'stage': stage,
                'scores': scores,
                'vol5': data['vol5'],
                **indicators,
                'ma250': data['ma250'],
                'yesterday_vwap': hist['money'].iloc[-1] / hist['volume'].iloc[-1] if hist['volume'].iloc[-1] > 0 else indicators['close'],
                'allowed_t': get_allowed_t_direction(stage),
                'base_position_ratio': g.params['base_positions'][stage]
            }
            
            if stock not in g.t_positions:
                g.t_positions[stock] = {'intraday_buy': 0, 'intraday_sell': 0, 'today_cost': 0}
            if stock not in g.pre_10am_high:
                g.pre_10am_high[stock] = 0
            if stock not in g.has_opened:
                g.has_opened[stock] = False
                
            log.info(f"{stock}: [{stage}] RSI={indicators['rsi']:.1f} 涨幅={indicators['price_gain']:.1%}")
        except Exception as e:
            log.error(f"{stock} 分析错误: {str(e)}")

def open_positions(context):
    """
    新增：开盘后初始建仓（09:31执行）
    对选中且无持仓的股票，根据阶段建立底仓
    """
    if not hasattr(g, 'selected_stocks'):
        return
    
    current_positions = context.portfolio.positions
    
    for stock in g.selected_stocks:
        if stock not in g.stage_data:
            continue
        
        # 已有持仓则跳过（避免重复开仓）
        if stock in current_positions and current_positions[stock].total_amount > 0:
            continue
        
        # 今日已开仓则跳过
        if g.has_opened.get(stock, False):
            continue
        
        stage_info = g.stage_data[stock]
        stage = stage_info['stage']
        
        # 派发期不开新仓
        if stage == 'distribution':
            continue
        
        # 计算目标仓位
        target_ratio = stage_info['base_position_ratio']
        target_value = context.portfolio.total_value * target_ratio
        
        # 确保不超过单票上限
        max_value = context.portfolio.total_value * g.params['max_single_position']
        target_value = min(target_value, max_value)
        
        if target_value > 10000:  # 最小建仓金额1万
            order_target_value(stock, target_value)
            g.has_opened[stock] = True
            log.info(f"[初始建仓] {stock} 阶段[{stage}] 建仓{target_value:.0f}元 ({target_ratio:.0%})")

def morning_10am_decision(context):
    """
    10:00决策点：强势突破加仓（或开仓）
    """
    for stock in getattr(g, 'selected_stocks', []):
        try:
            if stock not in g.pre_10am_high or stock not in g.stage_data:
                continue
            
            # 跳过派发期
            if g.stage_data[stock]['stage'] == 'distribution':
                continue
            
            high_10am = g.pre_10am_high[stock]
            hist = attribute_history(stock, 1, '1d', ['open'], skip_paused=True)
            if len(hist) < 1:
                continue
            
            open_price = hist['open'].iloc[-1]
            breakout_pct = (high_10am - open_price) / open_price
            
            # 10:00前涨幅>7%，强势确认
            if breakout_pct > g.params['open_breakout_pct']:
                stage_info = g.stage_data[stock]
                target_ratio = stage_info['base_position_ratio']
                
                current_pos = context.portfolio.positions.get(stock, None)
                
                if current_pos:
                    # 已有持仓：加仓至阶段标准
                    current_ratio = current_pos.value / context.portfolio.total_value
                    if current_ratio < target_ratio * 0.9:  # 低于目标90%才加
                        target_value = context.portfolio.total_value * target_ratio
                        order_target_value(stock, target_value)
                        log.info(f"[10:00加仓] {stock} 突破{breakout_pct:.1%} 加仓至{target_ratio:.0%}")
                else:
                    # 无持仓：开仓（突破买入）
                    target_value = context.portfolio.total_value * min(target_ratio, 0.33)
                    order_target_value(stock, target_value)
                    g.has_opened[stock] = True
                    log.info(f"[10:00开仓] {stock} 突破{breakout_pct:.1%} 开仓{target_ratio:.0%}")
        except Exception as e:
            log.error(f"{stock} 10点决策错误: {str(e)}")

def get_allowed_t_direction(stage):
    rules = {
        'accumulation': 'short_first',
        'wash': 'both',
        'shake': 'long_first',
        'trend': 'none',
        'distribution': 'short_only',
        'none': 'both'
    }
    return rules.get(stage, 'both')

def minute_level_monitor(context, stock, current_time, data):
    if stock not in g.stage_data:
        return
        
    try:
        if current_time > g.params['t_timelimit']:
            return
        
        min_bars = attribute_history(stock, 30, '1m', ['close', 'high', 'low', 'volume', 'money'], skip_paused=True)
        if len(min_bars) < 5:
            return
        
        vwap = min_bars['money'].sum() / min_bars['volume'].sum() if min_bars['volume'].sum() > 0 else min_bars['close'].iloc[-1]
        current_price = min_bars['close'].iloc[-1]
        
        if current_time < datetime.time(10, 0):
            if current_price > g.pre_10am_high.get(stock, 0):
                g.pre_10am_high[stock] = current_price
        
        deviation = (current_price - vwap) / vwap
        grid_th = g.params['t_grid_threshold']
        grid_ex = g.params['t_grid_extreme']
        
        pattern = detect_minute_pattern(min_bars)
        position = context.portfolio.positions.get(stock, None)
        
        if not position or position.total_amount == 0:
            return
        
        base_amount = position.total_amount
        max_t_value = position.value * g.params['t_max_ratio']
        t_amount = int(max_t_value / current_price / 100) * 100
        
        if t_amount < 100:
            return
        
        stage = g.stage_data[stock]['stage']
        t_pos = g.t_positions[stock]
        
        # 吸筹期
        if stage == 'accumulation':
            if deviation > grid_th and pattern['sharp_top'] and t_pos['intraday_sell'] == 0:
                order_target(stock, base_amount - t_amount)
                t_pos['intraday_sell'] += t_amount
                log.info(f"[吸筹倒T] {stock} 卖{t_amount}股")
            
            elif deviation < -grid_th * 0.5 and t_pos['intraday_sell'] > 0:
                order_target(stock, base_amount)
                t_pos['intraday_sell'] = 0
        
        # 洗盘期
        elif stage == 'wash':
            if deviation < -grid_th and pattern['round_bottom'] and t_pos['intraday_buy'] == 0:
                order_value(stock, max_t_value)
                buy_amount = int(max_t_value / current_price / 100) * 100
                t_pos['intraday_buy'] += buy_amount
                log.info(f"[洗盘正T] {stock} 买{buy_amount}股")
            
            elif deviation > grid_th and pattern['sharp_top'] and t_pos['intraday_sell'] == 0:
                order_target(stock, base_amount - t_amount)
                t_pos['intraday_sell'] += t_amount
                log.info(f"[洗盘倒T] {stock} 卖{t_amount}股")
            
            if t_pos['intraday_buy'] > 0 and deviation > grid_th * 0.8:
                order_target(stock, base_amount)
                t_pos['intraday_buy'] = 0
        
        # 震仓期
        elif stage == 'shake':
            if deviation < -grid_ex and pattern['panic_selling'] and t_pos['intraday_buy'] == 0:
                order_value(stock, max_t_value * 0.7)
                buy_amount = int(max_t_value * 0.7 / current_price / 100) * 100
                t_pos['intraday_buy'] += buy_amount
                log.info(f"[震仓正T] {stock} 买{buy_amount}股")
            
            if t_pos['intraday_buy'] > 0 and deviation > grid_th:
                order_target(stock, base_amount)
                t_pos['intraday_buy'] = 0
        
        # 派发期
        elif stage == 'distribution':
            if deviation > grid_th and pattern['sharp_top'] and t_pos['intraday_sell'] == 0:
                order_target(stock, base_amount - t_amount)
                t_pos['intraday_sell'] += t_amount
                log.info(f"[派发减仓] {stock} 卖{t_amount}股")
            
            elif deviation < -grid_th and t_pos['intraday_sell'] > 0:
                buy_back = int(t_pos['intraday_sell'] * 0.8 / 100) * 100
                if buy_back >= 100:
                    target = base_amount - t_pos['intraday_sell'] + buy_back
                    order_target(stock, target)
                    t_pos['intraday_sell'] = 0
        
    except Exception as e:
        log.error(f"{stock} 监控错误: {str(e)}")

def detect_minute_pattern(min_bars):
    closes = min_bars['close']
    volumes = min_bars['volume']
    pattern = {'sharp_top': False, 'round_bottom': False, 'panic_selling': False}
    
    if len(closes) >= 3:
        recent_high = closes.iloc[-3:].max()
        recent_start = closes.iloc[-3]
        if (recent_high - recent_start) / recent_start > 0.015 and closes.iloc[-1] < recent_high * 0.998:
            pattern['sharp_top'] = True
    
    if len(closes) >= 8:
        lows = closes.iloc[-8:]
        if lows.idxmin() != lows.index[-1] and closes.iloc[-1] > lows.min() * 1.003:
            pattern['round_bottom'] = True
    
    if len(volumes) >= 3:
        if volumes.iloc[-1] > volumes.iloc[-3:].mean() * 1.3 and closes.iloc[-1] < closes.iloc[-2]:
            pattern['panic_selling'] = True
    
    return pattern

def force_close_t_positions(context):
    for stock, t_pos in g.t_positions.items():
        position = context.portfolio.positions.get(stock, None)
        if not position:
            continue
        
        base_amount = position.total_amount
        stage = g.stage_data.get(stock, {}).get('stage', 'none')
        
        if t_pos['intraday_buy'] > 0:
            order_target(stock, base_amount - t_pos['intraday_buy'])
            t_pos['intraday_buy'] = 0
        
        if t_pos['intraday_sell'] > 0:
            if stage == 'distribution':
                t_pos['intraday_sell'] = 0
            else:
                order_target(stock, base_amount + t_pos['intraday_sell'])
                t_pos['intraday_sell'] = 0

def risk_management(context, data):
    for stock, position in list(context.portfolio.positions.items()):
        if stock not in g.stage_data:
            continue
        
        stage_info = g.stage_data[stock]
        current_price = data[stock].close
        avg_cost = position.avg_cost
        stage = stage_info['stage']
        
        # 止损
        if current_price < stage_info['ma20'] * 0.98:
            order_target(stock, 0)
            log.info(f"[止损] {stock} 破20日线")
            continue
        
        if avg_cost > 0 and (current_price - avg_cost) / avg_cost < -0.08:
            order_target(stock, 0)
            log.info(f"[止损] {stock} -8%")
            continue
        
        # 派发期破10日线清仓
        if stage == 'distribution' and current_price < stage_info['ma10'] * 0.97:
            order_target(stock, 0)
            log.info(f"[派发止损] {stock} 破10日线")
            continue
        
        # 止盈
        profit = (current_price - avg_cost) / avg_cost if avg_cost > 0 else 0
        if profit > 0.30:
            sell_amount = int(position.total_amount / 3 / 100) * 100
            if sell_amount >= 100:
                order_target(stock, position.total_amount - sell_amount)
                log.info(f"[止盈] {stock} 盈利{profit:.1%}减仓")

def post_market_summary(context):
    # 重置状态
    for stock in g.t_positions:
        g.t_positions[stock] = {'intraday_buy': 0, 'intraday_sell': 0, 'today_cost': 0}
    g.has_opened = {}
    
    log.info(f"盘后报告：总资产{context.portfolio.total_value:,.0f}，持仓{len(context.portfolio.positions)}只")
    for stock, pos in context.portfolio.positions.items():
        if stock in g.stage_data:
            stage = g.stage_data[stock]['stage']
            log.info(f"  {stock}: [{stage}] 市值{pos.value:,.0f}")

def mid_session_check(context):
    pass

def afternoon_session(context):
    pass