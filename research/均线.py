# 克隆自聚宽文章：https://www.joinquant.com/post/70276
# 标题：小市值-低换手RSI65过滤 - K线斜率对小市值的影响
# 作者：阿萨德szx



#导入函数库
from jqdata import *
from jqfactor import *
import numpy as np
import pandas as pd
from datetime import time

    




#初始化函数 
def initialize(context):
    g.signal = ''
    # 开启防未来函数
    set_option('avoid_future_data', True)
    # 设定基准
    set_benchmark('399101.XSHE')
    # 用真实价格交易
    set_option('use_real_price', True)
    # 将滑点设置为0
    set_slippage(FixedSlippage(3/10000))
    # 设置交易成本万分之三，不同滑点影响可在归因分析中查看
    set_order_cost(OrderCost(open_tax=0, close_tax=0.001, open_commission=2.5/10000, close_commission=2.5/10000, close_today_commission=0, min_commission=5),type='stock')
    # 过滤order中低于error级别的日志
    log.set_level('order', 'error')
    log.set_level('system', 'error')
    log.set_level('strategy', 'debug')
    #初始化全局变量 bool
##################################### 实盘交易配置#####################################    
    g.channel = 'trade_channelxiaoshizhi10w'  # 请保持和ThsAutoTrader里面的channel一
    
   
 ##################################### 实盘交易配置结束 #####################################   
     
    g.no_trading_today_signal = False  # 是否为可交易日
    g.pass_april = True  # 是否四月空仓
    g.run_stoploss = True  # 是否进行止损
    #全局变量list
    g.hold_list = [] #当前持仓的全部股票    
    g.yesterday_HL_list = [] #记录持仓中昨日涨停的股票
    g.target_list = []
    g.not_buy_again = []
    #全局变量
    g.stock_num = 6#买入股票数量
    g.up_price = 100  # 设置股票单价 
    g.reason_to_sell = ''
    g.stoploss_strategy = 2  # 1为止损线止损，2为市场趋势止损, 3为联合1、2策略
    g.stoploss_limit = 0.91  # 止损线
    g.stoploss_market = 0.95  # 市场趋势止损参数
    
    g.HV_control = False #新增，Ture是日频判断是否放量，False则不然
    g.HV_duration = 120 #HV_control用，周期可以是240-120-60，默认比例是0.9
    g.HV_ratio = 0.9    #HV_control用
    g.stockL = []
    g.no_trading_buy = ['600036.XSHG','518880.XSHG','600900.XSHG']  # 空仓月份持有 
    g.no_trading_hold_signal = False
    g.up_price = 100   # 股价上限
    g.low_price = 2.3  # 股价下限（低于此价格排除）
    g.trade_log = []   # 交易记录：用于统计斜率与收益的关系
    g.slope_snapshot = {}  # 买入时斜率快照 {stock: {slope20, slope60, slope120, buy_date}}
    g.big_loss_turnover = []   # 记录大亏损(>5%)时的买入换手率
    g.turnover_threshold = 5.0  # 低换手动态阈值初始值（%）
    # 设置交易运行时间
    run_daily(prepare_stock_list, '9:05')
    run_weekly(weekly_adjustment, 2, '10:30')
    run_daily(sell_stocks, time='10:00') # 止损函数
    run_daily(trade_afternoon, time='14:25') #检查持仓中的涨停股是否需要卖出
    run_daily(trade_afternoon, time='14:55') #检查持仓中的涨停股是否需要卖出
    run_daily(close_account, '14:50')
    # run_weekly(print_position_info, 5, time='15:10')
    




#1-1 准备股票池
def prepare_stock_list(context):
    #获取已持有列表
    g.hold_list= []
    for position in list(context.portfolio.positions.values()):
        stock = position.security
        g.hold_list.append(stock)
    #获取昨日涨停列表
    if g.hold_list != []:
        df = get_price(g.hold_list, end_date=context.previous_date, frequency='daily', fields=['close','high_limit','low_limit'], count=1, panel=False, fill_paused=False)
        df = df[df['close'] == df['high_limit']]
        g.yesterday_HL_list = list(df.code)
    else:
        g.yesterday_HL_list = []
    #判断今天是否为账户资金再平衡的日期
    g.no_trading_today_signal = today_is_between(context)






#1-2 选股模块
def get_stock_list(context):
    final_list = []
    MKT_index = '399101.XSHE'
    initial_list = get_index_stocks(MKT_index)
    initial_list = filter_new_stock(context, initial_list)
    initial_list = filter_kcbj_stock(initial_list)
    initial_list = filter_st_stock(initial_list)
    initial_list = filter_paused_stock(initial_list)
    q = query(valuation.code).filter(valuation.code.in_(initial_list)).order_by(valuation.circulating_market_cap.asc()).limit(g.stock_num*20)
    initial_list = list(get_fundamentals(q).code)

    initial_list = filter_limitup_stock(context, initial_list)
    initial_list = filter_limitdown_stock(context, initial_list)
    q = query(valuation.code,indicator.eps).filter(valuation.code.in_(initial_list)).order_by(valuation.market_cap.asc())
    df = get_fundamentals(q)
    stock_list = list(df.code)
    stock_list = stock_list[:g.stock_num*10]


    final_list = stock_list[:g.stock_num+5]
    log.info('今日final_list:%s' % final_list)

    log.info('今日前10:%s' % final_list)
    """
    
    
    initial_list = list(df_fun.code)
    initial_list = filter_paused_stock(initial_list)
    initial_list = filter_limitup_stock(context, initial_list)
    initial_list = filter_limitdown_stock(context, initial_list)
    #print('initial_list中含有{}个元素'.format(len(initial_list)))
    q = query(valuation.code,valuation.market_cap).filter(valuation.code.in_(initial_list)).order_by(valuation.market_cap.asc())
    df_fun = get_fundamentals(q)
    
    df_fun = df_fun[:50]
    final_list  = list(df_fun.code)
    
    
    
    """
    
    return final_list





#1-3 整体调整持仓
def weekly_adjustment(context):
    if g.no_trading_today_signal == False:
        close_no_trading_hold(context)
        #获取应买入列表 
        g.not_buy_again = []
        g.target_list = get_stock_list(context)
        
        """
        
        target_list = filter_not_buy_again(g.target_list)
        target_list = filter_paused_stock(target_list)
        target_list = filter_limitup_stock(context, target_list)
        target_list = filter_limitdown_stock(context, target_list)
        target_list = filter_highprice_stock(context, target_list)
        
        
        """
        target_list = g.target_list[:g.stock_num*2]
        log.info(str(target_list))

        #调仓卖出
        for stock in g.hold_list:
            if (stock not in target_list) and (stock not in g.yesterday_HL_list):
                log.info("卖出[%s]" % (stock))
                position = context.portfolio.positions[stock]
                # close_position(position)
                close_position(context, position)
            else:
                pass
                log.info("已持有[%s]" % (stock))
        #调仓买入
        buy_security(context,target_list)
        #记录已买入股票
        for position in list(context.portfolio.positions.values()):
            stock = position.security
            g.not_buy_again.append(stock)
   






#1-4 调整昨日涨停股票
def check_limit_up(context):
    now_time = context.current_dt
    if g.yesterday_HL_list != []:
        #对昨日涨停股票观察到尾盘如不涨停则提前卖出，如果涨停即使不在应买入列表仍暂时持有
        for stock in g.yesterday_HL_list:
            if context.portfolio.positions[stock].closeable_amount > -100:
                current_data = get_price(stock, end_date=now_time, frequency='1m', fields=['close','high_limit'], skip_paused=False, fq='pre', count=1, panel=False, fill_paused=True)
                if current_data.iloc[0,0] <    current_data.iloc[0,1]:
                    log.info("[%s]涨停打开，卖出" % (stock))
                    position = context.portfolio.positions[stock]
                    close_position(context,position)
                    g.reason_to_sell = 'limitup'
                    # g.limitup_cash += context.portfolio.positions[stock].total_amount
                    # g.limitup_number += 1
                else:
                    log.info("[%s]涨停，继续持有" % (stock))






#1-5 如果昨天有股票卖出或者买入失败，剩余的金额今天早上买入
def check_remain_amount(context):
    if g.reason_to_sell is 'limitup': #判断提前售出原因，如果是涨停售出则次日再次交易，如果是止损售出则不交易
        g.hold_list= []
        for position in list(context.portfolio.positions.values()):
            stock = position.security
            g.hold_list.append(stock)
        if len(g.hold_list) < g.stock_num:
            target_list = get_stock_list(context)
            #剔除本周一曾买入的股票，不再买入
            target_list = filter_not_buy_again(target_list)
            target_list = target_list[:min(g.stock_num, len(target_list))]
            log.info('有余额可用'+str(round((context.portfolio.cash),2))+'元。'+ str(target_list))
            buy_security(context,target_list)
        g.reason_to_sell = ''

    else:
        # log.info('虽然有余额（'+str(round((context.portfolio.cash),2))+'元）可用，但是为止损后余额，下周再交易')
        g.reason_to_sell = ''




#1-6 下午检查交易
def trade_afternoon(context):
    if g.no_trading_today_signal == False:
        check_limit_up(context)


        
        check_remain_amount(context)





        
#1-7 止盈止损
def sell_stocks(context):
    if g.run_stoploss == True:
        if g.stoploss_strategy == 1:
            for stock in context.portfolio.positions.keys():
                # 股票盈利大于等于100%则卖出
                if context.portfolio.positions[stock].price >= context.portfolio.positions[stock].avg_cost * 2:
                    order_target_value(stock, 0)
                    log.debug("收益100%止盈,卖出{}".format(stock))
                # 止损
                elif context.portfolio.positions[stock].price < context.portfolio.positions[stock].avg_cost * g.stoploss_limit:
                    order_target_value(stock, 0)
                    log.debug("收益止损,卖出{}".format(stock))
                    g.reason_to_sell = 'stoploss'
        elif g.stoploss_strategy == 2:
            stock_df = get_price(security=get_index_stocks('399101.XSHE'), end_date=context.previous_date, frequency='daily', fields=['close', 'open'], count=1,panel=False)
            #down_ratio = (stock_df['close'] / stock_df['open'] < 1).sum() / len(stock_df)
            #down_ratio = abs((stock_df['close'] / stock_df['open'] - 1).mean())
            down_ratio = (stock_df['close'] / stock_df['open']).mean()
            if down_ratio <= g.stoploss_market:
                g.reason_to_sell = 'stoploss'
                log.debug("大盘惨跌,平均降幅{:.2%}".format(down_ratio))
                for stock in context.portfolio.positions.keys():
                    order_target_value(stock, 0)
        elif g.stoploss_strategy == 3:
            stock_df = get_price(security=get_index_stocks('399101.XSHE'), end_date=context.previous_date, frequency='daily', fields=['close', 'open'], count=1,panel=False)
            #down_ratio = abs((stock_df['close'] / stock_df['open'] - 1).mean())
            down_ratio = (stock_df['close'] / stock_df['open']).mean()
            if down_ratio <= g.stoploss_market:
                g.reason_to_sell = 'stoploss'
                log.debug("大盘惨跌,平均降幅{:.2%}".format(down_ratio))
                for stock in context.portfolio.positions.keys():
                    order_target_value(stock, 0)
            else:
                for stock in context.portfolio.positions.keys():
                    if context.portfolio.positions[stock].price < context.portfolio.positions[stock].avg_cost * g.stoploss_limit:
                        order_target_value(stock, 0)
                        log.debug("收益止损,卖出{}".format(stock))
                        g.reason_to_sell = 'stoploss'






# 3-2 调整放量股票
def check_high_volume(context):
    current_data = get_current_data()
    for stock in context.portfolio.positions:
        if current_data[stock].paused == True:
            continue
        if current_data[stock].last_price == current_data[stock].high_limit:
            continue
        if context.portfolio.positions[stock].closeable_amount ==0:
            continue
        df_volume = get_bars(stock,count=g.HV_duration,unit='1d',fields=['volume'],include_now=True, df=True)
        if df_volume['volume'].values[-1] > g.HV_ratio*df_volume['volume'].values.max():
            log.info("[%s]天量，卖出" % stock)
            position = context.portfolio.positions[stock]
            close_position(context, position)
            






            
            
#2-1 过滤停牌股票
def filter_paused_stock(stock_list):
    current_data = get_current_data()
    return [stock for stock in stock_list if not current_data[stock].paused]




#2-2 过滤ST及其他具有退市标签的股票
def filter_st_stock(stock_list):
    current_data = get_current_data()
    return [stock for stock in stock_list
            if not current_data[stock].is_st
            and 'ST' not in current_data[stock].name
            and '*' not in current_data[stock].name
            and '退' not in current_data[stock].name]



#2-3 过滤科创北交股票
def filter_kcbj_stock(stock_list):
    for stock in stock_list[:]:
        if stock[0] == '4' or stock[0] == '8' or stock[:2] == '68' or stock[:2] == '30':
            stock_list.remove(stock)
    return stock_list




#2-4 过滤涨停的股票
def filter_limitup_stock(context, stock_list):
    last_prices = history(1, unit='1m', field='close', security_list=stock_list)
    current_data = get_current_data()
    return [stock for stock in stock_list if stock in context.portfolio.positions.keys()
            or last_prices[stock][-1] <    current_data[stock].high_limit]




#2-5 过滤跌停的股票
def filter_limitdown_stock(context, stock_list):
    last_prices = history(1, unit='1m', field='close', security_list=stock_list)
    current_data = get_current_data()
    return [stock for stock in stock_list if (stock in context.portfolio.positions.keys()
            or last_prices[stock][-1] > current_data[stock].low_limit) 
            ]




#2-6 过滤次新股
def filter_new_stock(context,stock_list):
    yesterday = context.previous_date
    return [stock for stock in stock_list if not yesterday - get_security_info(stock).start_date <  datetime.timedelta(days=375)]




#2-6.5 过滤股价
def filter_highprice_stock(context,stock_list):
	last_prices = history(1, unit='1m', field='close', security_list=stock_list)
	return [stock for stock in stock_list if stock in context.portfolio.positions.keys()
			or (last_prices[stock][-1] <= g.up_price and last_prices[stock][-1] >= g.low_price)]




#2-7 删除本周一买入的股票
def filter_not_buy_again(stock_list):
    return [stock for stock in stock_list if stock not in g.not_buy_again]


#2-9 低换手+RSI<65过滤（使用动态阈值）
def filter_low_turnover_rsi(stock_list, context):
    """只保留低换手且RSI<65的股票，换手阈值使用动态计算值"""
    if not stock_list:
        return []

    threshold = g.turnover_threshold
    filtered = []

    for stock in stock_list:
        try:
            # 换手率
            q = query(valuation.turnover_ratio).filter(valuation.code == stock)
            df_tr = get_fundamentals(q, date=context.previous_date)
            turnover = df_tr['turnover_ratio'].iloc[0] if not df_tr.empty else 999

            # RSI(14)
            df_rsi = get_price(stock, end_date=context.previous_date,
                               frequency='daily', fields=['close'], count=20, panel=False)
            rsi = 50.0
            if len(df_rsi) >= 15:
                closes = df_rsi['close'].values
                deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
                gains  = [d if d > 0 else 0 for d in deltas[-14:]]
                losses = [-d if d < 0 else 0 for d in deltas[-14:]]
                avg_gain = sum(gains) / 14
                avg_loss = sum(losses) / 14
                if avg_loss > 0:
                    rsi = round(100 - 100 / (1 + avg_gain / avg_loss), 1)

            if turnover < threshold and rsi < 65:
                filtered.append(stock)
                log.info(f"[{stock}]低换手RSI通过 换手:{turnover:.2f}%<{threshold:.2f}% RSI:{rsi:.1f}")
            else:
                log.info(f"[{stock}]低换手RSI过滤 换手:{turnover:.2f}% RSI:{rsi:.1f} 阈值:{threshold:.2f}%")
        except Exception as e:
            log.info(f"[{stock}]换手RSI计算失败:{e}，保留")
            filtered.append(stock)

    log.info(f"低换手RSI过滤(阈值{threshold:.2f}%): {len(stock_list)}只→{len(filtered)}只")
    # 过滤后无股票则返回原列表，避免空仓
    return filtered if filtered else stock_list


            
#换手率计算
def huanshoulv(context, stock, is_avg=False):
    if is_avg:
        # 计算平均换手率
        start_date = context.current_dt - datetime.timedelta(days=20)
        end_date = context.previous_date
        df_volume = get_price(stock,end_date=end_date, frequency='daily', fields=['volume'],count=20)
        df_cap = get_valuation(stock, end_date=end_date, fields=['circulating_cap'], count=1)
        circulating_cap = df_cap['circulating_cap'].iloc[0] if not df_cap.empty else 0
        if circulating_cap == 0:
            return 0.0
        df_volume['turnover_ratio'] = df_volume['volume'] / (circulating_cap * 10000)
        return df_volume['turnover_ratio'].mean()
    else:
        # 计算实时换手率
        date_now = context.current_dt
        df_vol = get_price(stock, start_date=date_now.date(), end_date=date_now, frequency='1m', fields=['volume'],
                           skip_paused=False, fq='pre', panel=True, fill_paused=False)
        volume = df_vol['volume'].sum()
        date_pre = context.previous_date
        df_circulating_cap = get_valuation(stock, end_date=date_pre, fields=['circulating_cap'], count=1)
        circulating_cap = df_circulating_cap['circulating_cap'].iloc[0]  if not df_circulating_cap.empty else 0
        if circulating_cap == 0:
            return 0.0
        turnover_ratio = volume / (circulating_cap * 10000)
        return turnover_ratio            
            





# 换手检测
def huanshou(context):
    ss = []
    current_data = get_current_data()
    shrink, expand = 0.003, 0.1
    for stock in context.portfolio.positions:
        if current_data[stock].paused == True:
            continue
        if current_data[stock].last_price >= current_data[stock].high_limit*0.97:
            continue
        if context.portfolio.positions[stock].closeable_amount ==0:
            continue
        rt = huanshoulv(context, stock, False)
        avg = huanshoulv(context, stock, True)
        if avg == 0: continue
        r = rt / avg
        action, icon = '', ''
        if avg < 0.003:
            action, icon = '缩量', '❄️'
        elif rt > expand and r > 2:
            action, icon = '放量', '🔥'
        if action:
            log.info(f"{action} {stock} {get_security_info(stock).display_name} 换手率:{rt:.2%}→均:{avg:.2%} 倍率:{r:.1f}x {icon}")
            position = context.portfolio.positions[stock]
            close_position(context, position)
            g.reason_to_sell = 'limitup'
            
            
            
            
            
            
#3-1 交易模块-自定义下单
# def order_target_value_(security, value):
def order_target_value_1_(context,security, value):
    if value == 0:
        pass
        #log.debug("Selling out %s" % (security))
    else:
        pass
        # log.debug("Order %s to value %f" % (security, value))
    # return order_target_value(security, value)
    return order_target_value(security, value, MarketOrderStyle())
    
                            

#3-2 交易模块-开仓
def open_position(context, security, value):
    order = order_target_value_1_(context, security, value)
    if order != None and order.filled > 0:
        try:
            df = get_price(security, end_date=context.previous_date, frequency='daily', fields=['close'], count=120, panel=False)
            close = df['close'].values
            slope20 = slope60 = slope120 = None
            if len(close) >= 120:
                slope20  = round(np.polyfit(np.arange(1,21),  close[-20:],  1)[0], 4)
                slope60  = round(np.polyfit(np.arange(1,61),  close[-60:],  1)[0], 4)
                slope120 = round(np.polyfit(np.arange(1,121), close[-120:], 1)[0], 4)
            # 记录买入时大盘(399101)斜率
            mkt_s20 = mkt_s60 = mkt_s120 = None
            try:
                mkt_df = get_price('399101.XSHE', end_date=context.previous_date,
                                   frequency='daily', fields=['close'], count=120, panel=False)
                mkt_close = mkt_df['close'].values
                if len(mkt_close) >= 120:
                    mkt_s20  = round(np.polyfit(np.arange(1,21),  mkt_close[-20:],  1)[0], 4)
                    mkt_s60  = round(np.polyfit(np.arange(1,61),  mkt_close[-60:],  1)[0], 4)
                    mkt_s120 = round(np.polyfit(np.arange(1,121), mkt_close[-120:], 1)[0], 4)
            except Exception:
                pass
            # 用唯一id标识每次买入，避免同一股票多次买卖配对错误
            rec_id = '{}_{}_{}'.format(security, str(context.current_dt.date()), len(g.trade_log))
            # 记录买入时换手率
            buy_turnover = None
            try:
                q_tr = query(valuation.turnover_ratio).filter(valuation.code == security)
                df_tr = get_fundamentals(q_tr, date=context.previous_date)
                if not df_tr.empty:
                    buy_turnover = round(df_tr['turnover_ratio'].iloc[0], 4)
            except:
                pass
            g.trade_log.append({
                'id':       rec_id,
                'stock':    security,
                'buy_date': str(context.current_dt.date()),
                'buy_price': context.portfolio.positions[security].avg_cost,
                'slope20':  slope20,
                'slope60':  slope60,
                'slope120': slope120,
                'mkt_s20':  mkt_s20,
                'mkt_s60':  mkt_s60,
                'mkt_s120': mkt_s120,
                'buy_turnover': buy_turnover,
                'sell_price': None,
                'ret':      None,
                'closed':   False,
            })
            g.slope_snapshot[security] = rec_id  # 记录最新买入对应的id
        except Exception as e:
            log.debug(f"记录买入斜率失败[{security}]: {e}")
        return True
    return False

#3-3 交易模块-平仓
def close_position(context, position):
    security = position.security
    sell_price = position.price
    buy_price  = position.avg_cost  # 卖出时avg_cost是准确的加权均价
    order = order_target_value_1_(context, security, 0)
    if order is not None:
        if order.status == OrderStatus.held and order.filled == order.amount:
            ret = round((sell_price / buy_price - 1) * 100, 2) if buy_price > 0 else None
            # 找到最近一条未平仓的该股票记录
            for rec in reversed(g.trade_log):
                if rec['stock'] == security and not rec['closed']:
                    rec['sell_price'] = sell_price
                    rec['ret']        = ret
                    sell_date_str     = str(context.current_dt.date())
                    rec['sell_date']  = sell_date_str
                    rec['closed']     = True
                    try:
                        from datetime import datetime as _dt
                        buy_d  = _dt.strptime(rec['buy_date'], '%Y-%m-%d').date()
                        sell_d = _dt.strptime(sell_date_str, '%Y-%m-%d').date()
                        rec['hold_days'] = (sell_d - buy_d).days
                    except Exception:
                        rec['hold_days'] = None
                    # 大亏损时记录换手率并更新动态阈值
                    if ret is not None and ret < -5.0 and rec.get('buy_turnover') is not None:
                        g.big_loss_turnover.append(rec['buy_turnover'])
                        # 用大亏损换手率均值的80%作为新阈值，但不低于2%不高于10%
                        if len(g.big_loss_turnover) >= 3:
                            avg_loss_tr = sum(g.big_loss_turnover) / len(g.big_loss_turnover)
                            new_threshold = round(avg_loss_tr * 0.8, 2)
                            new_threshold = max(2.0, min(10.0, new_threshold))
                            g.turnover_threshold = new_threshold
                            log.info(f"动态阈值更新: 大亏损换手率均值{avg_loss_tr:.2f}% → 新阈值{new_threshold:.2f}%")
                    break
            return True
    return False
    

##3-4 买入模块
##3-4 买入模块
def buy_security(context, target_list, cash=0, buy_number=0):
    position_count = len(context.portfolio.positions)
    target_num = g.stock_num
    
    # 筛选符合条件的股票（不在当前持仓中）
    qualified_stocks = [s for s in target_list if s not in g.hold_list]
    # 超跌过滤：只买入满足超跌条件的股票（不影响持仓判断）
    # qualified_stocks = filter_chadie(qualified_stocks, context)
    # 低换手+RSI<65过滤（使用动态阈值）
    qualified_stocks = filter_low_turnover_rsi(qualified_stocks, context)
    if not qualified_stocks:
        log.info("没有符合买入条件的股票")
        return
    
    # 新的调仓买入逻辑
    if cash == 0:
        cash = context.portfolio.total_value  # 使用总资产而非可用现金
    if buy_number == 0:
        buy_number = target_num
    bought_num = 0
    log.info(f'---------------------buy_number：{buy_number}')
    
    # 如果需要买入（目标持股数 > 当前持仓数）
    if target_num > position_count:
        # 计算每只股票的资金分配（基于目标持股数，而非候选股票数）
        value = cash / target_num
        log.info(f'总资产: {cash}, 目标持股数: {target_num}, 单只股票资金: {value}')
        
        # 遍历候选股票，按顺序买入
        for rank_idx, stock in enumerate(qualified_stocks):
            # 确保只买入不在当前持仓中的股票
            if stock not in context.portfolio.positions or context.portfolio.positions[stock].total_amount == 0:
                if bought_num < buy_number:
                    try:
                        # 尝试买入
                        if open_position(context, stock, value):
                            log.info(f"成功买入 {stock}, 金额: {value}")
                            g.not_buy_again.append(stock)  # 记录已买入股票
                            bought_num += 1
                            # 补充排名信息到最新一条trade_log
                            if g.trade_log and g.trade_log[-1]['stock'] == stock:
                                g.trade_log[-1]['rank'] = rank_idx + 1
                            
                            # 达到目标持股数后停止买入
                            if len(context.portfolio.positions) == target_num:
                                log.info(f"已达到目标持股数: {target_num}")
                                break
                    except Exception as e:
                        log.error(f"买入 {stock} 失败: {e}")




#4-1 判断今天是否为四月
def today_is_between(context):
    today = context.current_dt.strftime('%m-%d')
    if g.pass_april is True:
        if (('04-01' <= today) and (today <= '04-30')) or (('01-01' <= today) and (today <= '01-30')):
            return True
        else:
           return False
    else:
        return False


#4-2 清仓后次日资金可转
def close_account(context):
    if g.no_trading_today_signal == True:
        if len(g.hold_list) != 0 and g.no_trading_hold_signal == False:
            for stock in g.hold_list:
                position = context.portfolio.positions[stock]
                if close_position(context,position):
                    log.info("卖出[%s]" % (stock))
                else:
                    log.info("卖出[%s]错误！！！！！" % (stock))
            buy_security(context, g.no_trading_buy)
            g.no_trading_hold_signal = True   
            

#4-3 清仓小市值不交易期间股票
def close_no_trading_hold(context):
    if g.no_trading_hold_signal == True:
        for stock in g.hold_list:
            position = context.portfolio.positions[stock]
            # close_position(position)
            close_position(context, position)
            log.info("卖出[%s]" % (stock))
        g.no_trading_hold_signal = False


#1-8 动态调仓代码
def adjust_stock_num(context):
    ma_para = 10  # 设置MA参数
    today = context.previous_date
    start_date = today - datetime.timedelta(days = ma_para*2)
    index_df = get_price('399101.XSHE', start_date=start_date, end_date=today, frequency='daily')
    index_df['ma'] = index_df['close'].rolling(window=ma_para).mean()
    last_row = index_df.iloc[-1]
    diff = last_row['close'] - last_row['ma']
    # 根据差值结果返回数字
    result = 3 if diff >= 500 else \
             3 if 200 <= diff < 500 else \
             4 if -200 <= diff < 200 else \
             5 if -500 <= diff < -200 else \
             6
    return result




