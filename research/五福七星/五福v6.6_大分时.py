# 克隆自聚宽文章：https://www.joinquant.com/post/78106
# 标题：五福v6.6，7-8月实测下来效果最好的
# 作者：哈哈哥2026

# 克隆自聚宽文章：https://www.joinquant.com/post/76018
# 标题：五福 V6.6-V7｜五年半173 倍｜最大回撤下降1%+
# 作者：Andrewone

# 克隆自聚宽文章：https://www.joinquant.com/post/75511
# 标题：五福5.2日内趋势第二版收益从94倍提高到117倍
# 作者：量化Mark

# 克隆自聚宽文章：https://www.joinquant.com/post/74243
# 标题：已解密。五福大军别再被13:05狙击了，快跑！
# 作者：烟花三月ETF

# ============================================================
# 改版说明（30分钟K线斜率乖离买入·大分时版）：
# 1. 动量计算：09:30 用开盘价算一次 + 13:05 用实时价更新一次
# 2. 监控池：≥5分全体监控（动态天花板放开时高分也进池）；5分以下按 ≥ 最高分×0.8 相对筛选（弱行情保底跟最强）
# 3. 买入信号（30分钟K线，咕咕嘎嘎角度公式，单位°），两条路径任一触发即可：
#    路径1（超卖反弹）：乖离率 = A20 - A80 ≤ -g.slope_bias_threshold 且 A20 见底回升（前一根A20是近N根极小值 且 当前A20回升）
#    路径2（摆幅超跌）：上个极大值(近g.slope_swing_lookback根最大A20) → 当前极小值 摆幅 ≥ g.slope_swing_threshold(30°)，
#    且当前A20是近g.slope_bottom_lookback根极小值（无需等抬高，跌到极值即买）
#    检查时间：10:00 / 10:30 / 11:00 / 11:28 / 13:05 / 13:30 / 14:10 / 14:30
# 4. 卖出信号（g.enable_take_profit=True时生效，默认关闭）：A20-A80 > 15° 且 A20 见顶回落 止盈卖出；或摆幅超涨(上个极小值→当前极大值≥30°)卖出；
#    止盈检查跟着买入检查点走（10:00~14:30 每个检查点先止盈再买，13:05 execute_sell_trades 亦止盈）；
#    未持仓过热(A20-A80>15°)禁止买入看别的（不受止盈开关影响，始终生效）
# 5. 14:55 兜底买入（未买到则买入监控池动量最强的一只）
# 6. 原版盘中趋势买入（13:05趋势判断+复检+14:55强制买入）代码保留，
#    开关 g.use_intraday_trend_buy 默认关闭，如需启用改为 True
# ============================================================

import numpy as np
import math
import pandas as pd
from jqdata import *
from datetime import datetime, date, timedelta


def initialize(context):
    set_option("avoid_future_data", True)                               # 避免未来数据：防止回测中使用未来信息导致虚高收益
    set_option("use_real_price", True)                                  # 开启动态复权：正确处理分红、送股等事件，使用真实价格
    set_slippage(PriceRelatedSlippage(0.0001), type="fund")             # 设置百分比滑点：买入时价格提高0.01%，卖出时价格降低0.01%
    set_order_cost(OrderCost(open_tax=0, close_tax=0, open_commission=0.0001, close_commission=0.0001, close_today_commission=0.0001, min_commission=5), type="fund")  # 设置交易费用：基金类ETF免印花税，佣金万分之一（0.01%），最低5元
    log.set_level('order', 'error')                                     # 订单日志级别：只显示错误信息
    log.set_level('system', 'error')                                    # 系统日志级别：只显示错误信息
    log.set_level('strategy', 'info')                                   # 策略日志级别：显示普通信息及以上
    log.info("【五福闹新春】v6.6-30分钟斜率乖离·大分时版！（A20/A80窗口，乖离15°、摆幅30°）")

    # ==================== ETF池定义 ====================
    # 全球/海外ETF池（含大宗商品和海外市场ETF）
    g.global_etf_pool = [
#大宗商品ETF：
        '518880.XSHG',  # (黄金ETF) [ETF]-日均成交额：51.35亿元-上市日期：2013-07-29
        '501018.XSHG',  # (南方原油) [LOF]-日均成交额：24.38亿元-上市日期：2016-06-28
        '161226.XSHE',  # (国投白银LOF) [LOF]-日均成交额：5.44亿元-上市日期：2015-08-17
        '159985.XSHE',  # (豆粕ETF华夏) [ETF]-日均成交额：4.63亿元-上市日期：2019-12-05
        '159980.XSHE',  # (有色ETF大成) [ETF]-日均成交额：3.84亿元-上市日期：2019-12-24
#海外ETF：
        '513310.XSHG',  # (中韩芯片) [ETF]-日均成交额：59.37亿元-上市日期：2022-12-22
        '159518.XSHE',  # (标普油气ETF嘉实) [ETF]-日均成交额：27.93亿元-上市日期：2023-11-15
        '159509.XSHE',  # (纳指科技ETF景顺) [ETF]-日均成交额：7.24亿元-上市日期：2023-08-08
        '513100.XSHG',  # (纳指ETF) [ETF]-日均成交额：5.02亿元-上市日期：2013-05-15
        '513520.XSHG',  # (日经ETF) [ETF]-日均成交额：3.72亿元-上市日期：2019-06-25
        '513500.XSHG',  # (标普500) [ETF]-日均成交额：2.89亿元-上市日期：2014-01-15
        '159502.XSHE',  # (标普生物科技ETF嘉实) [ETF]-日均成交额：1.80亿元-上市日期：2024-01-10
        '513400.XSHG',  # (道琼斯) [ETF]-日均成交额：1.70亿元-上市日期：2024-02-02
        '513030.XSHG',  # (德国ETF) [ETF]-日均成交额：0.95亿元-上市日期：2014-09-05
        '513290.XSHG',  # (纳指生物) [ETF]-日均成交额：0.78亿元-上市日期：2022-08-29
        '520830.XSHG',  # (沙特ETF) [ETF]-日均成交额：0.62亿元-上市日期：2024-07-16
        '159529.XSHE',  # (标普消费ETF景顺) [ETF]-日均成交额：0.50亿元-上市日期：2024-02-02
    ]
    # 中国ETF池（含港股、指数、行业ETF）
    g.china_etf_pool = [
#港股ETF：
        '513090.XSHG',  # (香港证券) [ETF]-日均成交额：54.24亿元-上市日期：2020-03-26
        '513120.XSHG',  # (HK创新药) [ETF]-日均成交额：52.34亿元-上市日期：2022-07-12
        '513180.XSHG',  # (恒指科技) [ETF]-日均成交额：36.66亿元-上市日期：2021-05-25
        '513330.XSHG',  # (恒生互联) [ETF]-日均成交额：20.45亿元-上市日期：2021-02-08
        '513750.XSHG',  # (港股非银) [ETF]-日均成交额：9.55亿元-上市日期：2023-11-27
        '159892.XSHE',  # (恒生医药ETF华夏) [ETF]-日均成交额：7.90亿元-上市日期：2021-10-19
        '513190.XSHG',  # (H股金融) [ETF]-日均成交额：3.74亿元-上市日期：2023-10-11
        '159605.XSHE',  # (中概互联ETF广发) [ETF]-日均成交额：3.19亿元-上市日期：2021-12-02
        '513630.XSHG',  # (香港红利) [ETF]-日均成交额：2.84亿元-上市日期：2023-12-08
        '159323.XSHE',  # (港股通汽车ETF华夏) [ETF]-日均成交额：1.98亿元-上市日期：2025-01-08
        '510900.XSHG',  # (恒生中国) [ETF]-日均成交额：1.46亿元-上市日期：2012-10-22
        '513920.XSHG',  # (央企40) [ETF]-日均成交额：1.38亿元-上市日期：2024-01-05
        '513970.XSHG',  # (恒生消费) [ETF]-日均成交额：0.82亿元-上市日期：2023-04-21
#指数ETF：
        '511380.XSHG',  # (转债ETF) [ETF]-日均成交额：115.92亿元-上市日期：2020-04-07
        '512050.XSHG',  # (A500E) [ETF]-日均成交额：48.05亿元-上市日期：2024-11-15
        '510500.XSHG',  # (500ETF) [ETF]-日均成交额：45.45亿元-上市日期：2013-03-15
        '159915.XSHE',  # (创业板ETF易方达) [ETF]-日均成交额：43.55亿元-上市日期：2011-12-09
        '510300.XSHG',  # (300ETF) [ETF]-日均成交额：34.60亿元-上市日期：2012-05-28
        '512100.XSHG',  # (1000ETF) [ETF]-日均成交额：25.26亿元-上市日期：2016-11-04
        '159949.XSHE',  # (创业板50ETF华安) [ETF]-日均成交额：16.52亿元-上市日期：2016-07-22
        '588080.XSHG',  # (科创板50) [ETF]-日均成交额：13.32亿元-上市日期：2020-11-16
        '159967.XSHE',  # (创业板成长ETF华夏) [ETF]-日均成交额：5.29亿元-上市日期：2019-07-15
        '588220.XSHG',  # (科创100F) [ETF]-日均成交额：5.01亿元-上市日期：2023-09-15
        '563300.XSHG',  # (中证2000) [ETF]-日均成交额：4.13亿元-上市日期：2023-09-14
        '510760.XSHG',  # (上证ETF) [ETF]-日均成交额：1.45亿元-上市日期：2020-09-09
#行业ETF：
        '588200.XSHG',  # (科创芯片) [ETF]-日均成交额：28.07亿元-上市日期：2022-10-26
        '515880.XSHG',  # (通信ETF) [ETF]-日均成交额：22.39亿元-上市日期：2019-09-06
        '159981.XSHE',  # (能源化工ETF建信) [ETF]-日均成交额：21.63亿元-上市日期：2020-01-17
        '512880.XSHG',  # (证券ETF) [ETF]-日均成交额：16.21亿元-上市日期：2016-08-08
        '513350.XSHG',  # (油气ETF) [ETF]-日均成交额：15.66亿元-上市日期：2023-11-28
        '159326.XSHE',  # (电网设备ETF华夏) [ETF]-日均成交额：14.86亿元-上市日期：2024-09-09
        '159516.XSHE',  # (半导体设备ETF国泰) [ETF]-日均成交额：14.23亿元-上市日期：2023-07-27
        '159206.XSHE',  # (卫星ETF永赢) [ETF]-日均成交额：13.87亿元-上市日期：2025-03-14
        '512480.XSHG',  # (半导体) [ETF]-日均成交额：13.07亿元-上市日期：2019-06-12
        '159363.XSHE',  # (创业板人工智能ETF华宝) [ETF]-日均成交额：10.50亿元-上市日期：2024-12-16
        '159870.XSHE',  # (化工ETF鹏华) [ETF]-日均成交额：10.03亿元-上市日期：2021-03-03
        '512400.XSHG',  # (有色ETF) [ETF]-日均成交额：9.97亿元-上市日期：2017-09-01
        '159755.XSHE',  # (电池ETF广发) [ETF]-日均成交额：8.58亿元-上市日期：2021-06-24
        '588170.XSHG',  # (科创半导) [ETF]-日均成交额：7.74亿元-上市日期：2025-04-08
        '159992.XSHE',  # (创新药ETF银华) [ETF]-日均成交额：7.59亿元-上市日期：2020-04-10
        '159995.XSHE',  # (芯片ETF华夏) [ETF]-日均成交额：7.51亿元-上市日期：2020-02-10
        '512890.XSHG',  # (红利低波) [ETF]-日均成交额：6.79亿元-上市日期：2019-01-18
        '515220.XSHG',  # (煤炭ETF) [ETF]-日均成交额：6.44亿元-上市日期：2020-03-02
        '159566.XSHE',  # (储能电池ETF易方达) [ETF]-日均成交额：6.31亿元-上市日期：2024-02-08
        '159819.XSHE',  # (人工智能ETF易方达) [ETF]-日均成交额：6.26亿元-上市日期：2020-09-23
        '512800.XSHG',  # (银行ETF) [ETF]-日均成交额：6.13亿元-上市日期：2017-08-03
        '512690.XSHG',  # (酒ETF) [ETF]-日均成交额：5.99亿元-上市日期：2019-05-06
        '515050.XSHG',  # (5GETF) [ETF]-日均成交额：5.93亿元-上市日期：2019-10-16
        '562500.XSHG',  # (机器人) [ETF]-日均成交额：5.83亿元-上市日期：2021-12-29
        '512170.XSHG',  # (医疗ETF) [ETF]-日均成交额：5.63亿元-上市日期：2019-06-17
        '517520.XSHG',  # (黄金股) [ETF]-日均成交额：5.01亿元-上市日期：2023-11-01
        '159869.XSHE',  # (游戏ETF华夏) [ETF]-日均成交额：4.77亿元-上市日期：2021-03-05
        '512070.XSHG',  # (证券保险) [ETF]-日均成交额：4.61亿元-上市日期：2014-07-18
        '159611.XSHE',  # (电力ETF广发) [ETF]-日均成交额：4.42亿元-上市日期：2022-01-07
        '562800.XSHG',  # (稀有金属) [ETF]-日均成交额：4.39亿元-上市日期：2021-09-27
        '515120.XSHG',  # (创新药) [ETF]-日均成交额：4.34亿元-上市日期：2021-01-04
        '512010.XSHG',  # (医药ETF) [ETF]-日均成交额：4.27亿元-上市日期：2013-10-28
        '510880.XSHG',  # (红利ETF) [ETF]-日均成交额：3.97亿元-上市日期：2007-01-18
        '515790.XSHG',  # (光伏ETF) [ETF]-日均成交额：3.87亿元-上市日期：2020-12-18
        '515980.XSHG',  # (人工智能) [ETF]-日均成交额：3.78亿元-上市日期：2020-02-10
        '512660.XSHG',  # (军工ETF) [ETF]-日均成交额：3.75亿元-上市日期：2016-08-08
        '159928.XSHE',  # (消费ETF汇添富) [ETF]-日均成交额：3.66亿元-上市日期：2013-09-16
        '512710.XSHG',  # (军工龙头) [ETF]-日均成交额：3.60亿元-上市日期：2019-08-26
        '560860.XSHG',  # (工业有色) [ETF]-日均成交额：3.57亿元-上市日期：2023-03-13
        '515030.XSHG',  # (新汽车) [ETF]-日均成交额：3.33亿元-上市日期：2020-03-04
        '159766.XSHE',  # (旅游ETF富国) [ETF]-日均成交额：3.30亿元-上市日期：2021-07-23
        '159218.XSHE',  # (卫星ETF招商) [ETF]-日均成交额：3.21亿元-上市日期：2025-05-22
        '159852.XSHE',  # (软件ETF嘉实) [ETF]-日均成交额：3.19亿元-上市日期：2021-02-09
        '516160.XSHG',  # (新能源) [ETF]-日均成交额：3.07亿元-上市日期：2021-02-04
        '516150.XSHG',  # (稀土基金) [ETF]-日均成交额：3.03亿元-上市日期：2021-03-17
        '159227.XSHE',  # (航空航天ETF华夏) [ETF]-日均成交额：2.98亿元-上市日期：2025-05-16
        '159583.XSHE',  # (通信ETF富国) [ETF]-日均成交额：2.93亿元-上市日期：2024-07-08
        '588790.XSHG',  # (科创智能) [ETF]-日均成交额：2.62亿元-上市日期：2025-01-09
        '159865.XSHE',  # (养殖ETF国泰) [ETF]-日均成交额：2.44亿元-上市日期：2021-03-08
        '512980.XSHG',  # (传媒ETF) [ETF]-日均成交额：2.43亿元-上市日期：2018-01-19
        '159851.XSHE',  # (金融科技ETF华宝) [ETF]-日均成交额：2.27亿元-上市日期：2021-03-19
        '561360.XSHG',  # (石油ETF) [ETF]-日均成交额：2.04亿元-上市日期：2023-10-31
        '561980.XSHG',  # (芯片设备) [ETF]-日均成交额：2.01亿元-上市日期：2023-09-01
        '562590.XSHG',  # (半导材料) [ETF]-日均成交额：1.76亿元-上市日期：2023-10-18
        '512200.XSHG',  # (地产ETF) [ETF]-日均成交额：1.71亿元-上市日期：2017-09-25
        '159732.XSHE',  # (消费电子ETF华夏) [ETF]-日均成交额：1.62亿元-上市日期：2021-08-23
        '159667.XSHE',  # (工业母机ETF国泰) [ETF]-日均成交额：1.58亿元-上市日期：2022-10-26
        '516510.XSHG',  # (云计算) [ETF]-日均成交额：1.49亿元-上市日期：2021-04-07
        '159840.XSHE',  # (锂电池ETF工银) [ETF]-日均成交额：1.42亿元-上市日期：2021-08-20
        '159998.XSHE',  # (计算机ETF天弘) [ETF]-日均成交额：1.30亿元-上市日期：2020-04-13
        '159825.XSHE',  # (农业ETF富国) [ETF]-日均成交额：1.15亿元-上市日期：2020-12-29
        '512670.XSHG',  # (国防ETF) [ETF]-日均成交额：1.12亿元-上市日期：2019-08-01
        '159883.XSHE',  # (医疗器械ETF永赢) [ETF]-日均成交额：1.05亿元-上市日期：2021-04-30
        '515210.XSHG',  # (钢铁ETF) [ETF]-日均成交额：1.01亿元-上市日期：2020-03-02
        '515400.XSHG',  # (大数据) [ETF]-日均成交额：0.94亿元-上市日期：2021-01-20
        '159256.XSHE',  # (创业板软件ETF华夏) [ETF]-日均成交额：0.83亿元-上市日期：2025-08-04
        '561330.XSHG',  # (矿业ETF) [ETF]-日均成交额：0.83亿元-上市日期：2022-11-01
        '515170.XSHG',  # (食品饮料) [ETF]-日均成交额：0.67亿元-上市日期：2021-01-13
        '159638.XSHE',  # (高端装备ETF嘉实) [ETF]-日均成交额：0.56亿元-上市日期：2022-08-12
        '516520.XSHG',  # (智能驾驶) [ETF]-日均成交额：0.47亿元-上市日期：2021-03-01
        '513360.XSHG',  # (教育ETF) [ETF]-日均成交额：0.43亿元-上市日期：2021-06-17
        '516190.XSHG',  # (文娱ETF) [ETF]-日均成交额：0.18亿元-上市日期：2021-09-17
    ]
    # 固定ETF池 = 全球池 + 中国池（正常期使用）
    g.fixed_etf_pool = g.global_etf_pool + g.china_etf_pool

    g.avg_etf_money_threshold = None
    g.filtered_fixed_pool = []
    g.dynamic_etf_pool = []
    g.merged_etf_pool = []
    g.ranked_etfs_result = []
    g.filtered_global_pool = []
    g.global_threshold_divisor = 20000  # 全市场ETF流动性阈值除数，资金大建议改为3000避免买到盘子小的etf

    g.is_a_share_weak = False
    g.weak_period_ma_lookback = 10
    g.weak_start_date = None
    g.weak_days_count = 0
    g.max_weak_days = 20

    g.holdings_num = 2  # 双持仓等权：同时持有2只，各50%仓位
    g.pending_buy_etfs = []              # 待趋势确认的买入ETF列表
    g.trend_lookback_minutes = 30        # 趋势判断回看分钟数
    g.trend_slope_threshold = 0.001      # 趋势判断斜率阈值(每分钟涨跌幅%，归一化后)
    g.defensive_etf = "511880.XSHG"
    g.min_money = 10
    g.target_etfs_list = []
    g.etf_names_dict = {}
    g.cache_date = None
    g.yesterday_close_cache = {}

    g.lookback_days = 25
    g.min_score_threshold = 0
    g.max_score_threshold = 5             # 动量得分上限（固定上限5，动态天花板可调高）
    g.enable_dynamic_max_threshold = True  # 动态动量得分天花板开关（True=启用：超限占比高时自动放开上限到P90，走弱期不突破）
    g.dynamic_max_low_water = 0.10        # 动态天花板：超限占比<10%维持固定上限（少数冲高→过滤极端）
    g.dynamic_max_high_water = 0.30       # 动态天花板：超限占比>30%全放开到P90（整体回暖→让强势股进）
    g.score_threshold_ratio = 0.8

    g.enable_r2_filter = True
    g.r2_threshold = 0.4
    g.enable_ma_filter = True
    g.ma_lookback = 10
    g.ma_threshold = 1.0
    g.enable_volume_check = True
    g.volume_lookback = 5
    g.volume_threshold = 1.8
    g.enable_loss_filter = True
    g.loss = 0.97

    g.max_portfolio_value = 0
    g.drawdown_threshold = 0.03
    g.drawdown_records = []

    g.use_fixed_stop_loss = False  # 固定比例止损：先关闭
    g.fixedStopLossThreshold = 0.95

    # ==================== 30分钟K线斜率乖离买入参数（可调） ====================
    g.use_30m_slope_buy = True          # 30分钟K线斜率乖离买入总开关
    g.use_intraday_trend_buy = False    # 原版盘中趋势买入开关（默认关闭，代码保留，开启后走原版13:05趋势判断+全天多次复检+14:55强制买入）
    g.max_position_ratio = 0.5          # 单只ETF最大仓位比例：双持仓等权下每只最多半仓（目标市值 ≤ 总资产×该比例）
    g.monitor_abs_floor = 5.0           # 监控池绝对线：动量得分 ≥ 该值的ETF全体进监控池（配合得分上限10：5-10分全监控）
    g.monitor_score_ratio = 0.8         # 监控池相对线：得分 < 绝对线的，按 ≥ 最高分 × 该比例 筛选（弱行情保底跟最强）
    g.slope_a5_window = 20              # 短斜率窗口：20根30分钟K线
    g.slope_a60_window = 80             # 长斜率窗口：80根30分钟K线（≈10个交易日）
    g.slope_bias_threshold = 15.0       # 斜率乖离率阈值：A20 - A80 ≤ -该值(度)才触发买入（短期超卖反弹，45°≈每根30分钟K线涨1%）
    g.enable_take_profit = False    # 止盈卖出总开关：持仓过热见顶回落 / 摆幅超涨 → 止盈卖出（False=关闭止盈，保留未持仓过热禁止买入）
    g.enable_overbought_filter = True   # 过热风控总开关：未持仓过热→禁止买入看别的（止盈由 g.enable_take_profit 单独控制）
    g.slope_overbought_threshold = 15.0 # 过热乖离阈值：A20 - A80 > 该值(度)视为短期过热（大分时版：小分时的30°降为15°）
    g.slope_overbought_lookback = 4     # A20见顶回落检测窗口：前一根A20是最近N根中的极大值 且 当前A20下降
    g.slope_bottom_lookback = 4         # A20见底回升检测窗口：前一根A20是最近N根中的极小值 且 当前A20抬高
    g.slope_swing_lookback = 60         # 摆幅极值回看窗口：找"上个极大值/极小值"的A20窗口（60根30分钟K线≈7.5个交易日，覆盖A20一个完整摆动周期）
    g.slope_swing_threshold = 30.0      # 摆幅阈值：上个极大值→当前极小值 ≥ 该值(度)可买入；上个极小值→当前极大值 ≥ 该值可卖出（大分时版：小分时的60°降为30°）

    # ==================== 日内择时卖出参数 ====================
    g.enable_intraday_timing = False  # 日内择时卖出：先关闭（09:45/10:00/10:30不再提前卖出，保留13:05调仓卖+斜率信号买+14:55兜底）
    g.intraday_index_weight_csi1000 = 0.65
    g.intraday_index_weight_csi500 = 0.35
    g.intraday_window_w_15m = 0.40
    g.intraday_window_w_30m = 0.40
    g.intraday_window_w_60m = 0.20
    g.intraday_signal_thr_positive = 0.005
    g.intraday_signal_thr_negative = -0.005
    g.intraday_signal_thr_neutral = 0.002
    g.intraday_signal_confidence_min = 0.55
    g.intraday_crash_thr = -0.03
    g.intraday_position_loss_deep = -0.03
    g.intraday_trend_ma_days = 20
    g.intraday_choppy_thr = 0.010
    g.intraday_vol_lookback = 20
    g.intraday_vol_pct_high = 80
    g.intraday_vol_ema_alpha = 0.1
    g.intraday_max_consecutive_timing = 3

    g.intraday_timing_today_executed = False
    g.intraday_timing_today_sell_count = 0
    g.intraday_timing_consecutive_days = 0
    g.intraday_timing_disabled_until = None
    g.intraday_timing_pending_action = None

    g.intraday_morning_price_snapshots = {
        '000852.XSHG': {'open': None, '0945': None, '1000': None, '1030': None},
        '000905.XSHG': {'open': None, '0945': None, '1000': None, '1030': None},
    }
    g.intraday_signal_history = []
    g.intraday_rolling_ic_6m = 0.15
    g.intraday_vol_ema = 0.0
    g.intraday_vol_history = []

    g.take_profit_today = False  # 当日是否发生止盈卖出：15:10 record(止盈标志) 画图，止盈日跳变为1

    set_benchmark("510300.XSHG")
# ==================== 定时任务 ====================
    run_daily(morning_routine, time='09:00')            # 09:00 晨间流水线：持仓检查→回撤监控→流动性阈值计算
    run_daily(morning_momentum_routine, time='09:30')   # 09:30 开盘价动量计算 + 监控池确定
    run_daily(intraday_timing_0945, time='09:45')       # 09:45 日内择时卖出检查①（仅限上午）
    run_daily(intraday_timing_1000, time='10:00')       # 10:00 日内择时卖出检查②（仅限上午）
    run_daily(intraday_timing_1030, time='10:30')       # 10:30 日内择时卖出检查③（仅限上午）
    run_daily(check_weak_period_daily, time='09:40')    # 09:40 走弱期判断+池子更新
    run_daily(afternoon_routine, time='13:05')          #  13:05 动量计算更新（盘中实时价）
    run_daily(sell_routine, time='13:05')               #  卖出流水线（需早于买入时间）
    run_daily(buy_routine, time='13:05')                #  买入流水线（设置监控池待买）
    run_daily(check_slope_buy_routine, time='10:00')    # 10:00 30分钟K线斜率乖离买入检查（早盘，当日首根30分钟K线收盘后）
    run_daily(check_slope_buy_routine, time='10:30')    # 10:30 30分钟K线斜率乖离买入检查（早盘）
    run_daily(check_slope_buy_routine, time='11:00')    # 11:00 30分钟K线斜率乖离买入检查（早盘）
    run_daily(check_slope_buy_routine, time='11:28')    # 11:28 30分钟K线斜率乖离买入检查（午盘收盘前，11:00-11:30的K线尚未收盘，使用实时形成的K线）
    run_daily(check_slope_buy_routine, time='13:05')    # 13:05 30分钟K线斜率乖离买入检查（动量更新后立即检查，13:00-13:30的K线尚未收盘，使用实时形成的K线）
    run_daily(check_slope_buy_routine, time='13:30')    # 13:30 30分钟K线斜率乖离买入检查（午后）
    run_daily(check_slope_buy_routine, time='14:10')    # 14:10 30分钟K线斜率乖离买入检查（午后）
    run_daily(check_slope_buy_routine, time='14:30')    # 14:30 30分钟K线斜率乖离买入检查（午后）
    run_daily(force_buy_pending, time='14:55')          # 14:55 兜底买入（未买到则买入监控池动量最强的一只）
    run_daily(reset_daily_flags, time='15:10')          # 15:10 收盘流水线：重置价格缓存
    run_daily(minute_level_stop_loss, time='every_bar') # 分钟级固定止损

    log.info(f"""
【策略参数初始化完成】
=== ETF池配置 ===
- 全球/海外ETF池: {len(g.global_etf_pool)}只
- 国内ETF池: {len(g.china_etf_pool)}只
- 固定池合计: {len(g.fixed_etf_pool)}只
=== 大A走弱期判定 ===
- MA均线周期: {g.weak_period_ma_lookback}日
- 进入条件: 至少3/4指数低于MA{g.weak_period_ma_lookback}
- 退出条件: 至少3/4指数站上MA{g.weak_period_ma_lookback}
- 最长持续: {g.max_weak_days}个交易日
=== 动量得分过滤 ===
- 周期: {g.lookback_days}天
- 得分阈值: [{g.min_score_threshold}, {g.max_score_threshold}]（固定上限，动态天花板开启时超限占比高会放开到P90；走弱期不突破）
- 调仓系数: {g.score_threshold_ratio}
- 计算时机: 09:30开盘价算一次 / 13:05实时价更新一次
=== 过滤条件 ===
- 正常期 R²过滤: {'启用' if g.enable_r2_filter else '禁用'} (阈值>{g.r2_threshold:.1f})
- 走弱期 均线过滤: {'启用' if g.enable_ma_filter else '禁用'} (MA{g.ma_lookback}×{g.ma_threshold})
- 通用 成交量过滤: {'启用' if g.enable_volume_check else '禁用'} (近{g.volume_lookback}日均量比<{g.volume_threshold:.1f})
- 通用 短期风控: {'启用' if g.enable_loss_filter else '禁用'} (近3日单日跌幅<{1-g.loss:.0%})
=== 止损机制 ===
- 分钟级固定比例止损: {'启用' if g.use_fixed_stop_loss else '禁用'} (成本价×{g.fixedStopLossThreshold:.0%})
=== 30分钟K线斜率乖离买入（本版新增） ===
- 总开关: {'启用' if g.use_30m_slope_buy else '禁用'}
- 原版盘中趋势买入: {'启用' if g.use_intraday_trend_buy else '禁用(代码保留)'}
- 监控池: ≥{g.monitor_abs_floor}分全体监控（动态天花板放开时高分也进池）；{g.monitor_abs_floor}分以下按 ≥最高分×{g.monitor_score_ratio}筛选
- 斜率窗口: A20={g.slope_a5_window}根 / A80={g.slope_a60_window}根 30分钟K线（咕咕嘎嘎角度公式，度°）
- 乖离率阈值: A20-A80 ≤ -{g.slope_bias_threshold}°（短期超卖反弹买入）
- 过热乖离率规则: A20-A80 > {g.slope_overbought_threshold}° → 未持仓禁止买入看别的；持仓止盈卖出: {'启用' if g.enable_take_profit else '禁用'}
- 见底回升: 前一根A20为近{g.slope_bottom_lookback}根极小值 且 当前A20抬高
- 摆幅极值规则: A20摆幅 ≥ {g.slope_swing_threshold}°（上个极值→当前，窗口{g.slope_swing_lookback}根）→ 超跌到极值即可买入 / 超涨可卖出
- 买入检查: 10:00/10:30/11:00/11:28/13:05/13:30/14:10/14:30, 兜底买入: 14:55
=== 其他配置 ===
- 持仓数量: {g.holdings_num}只（双持仓等权）
- 单只最大仓位: 总资产×{g.max_position_ratio:.0%}（每只半仓，两只共100%）
- 防御ETF: {g.defensive_etf}
- 最小交易额: {g.min_money}元
- 基准: 510300.XSHG
""")


def check_weak_period_daily(context):
    check_a_share_weak_period(context)
    midday_routine(context)


def morning_routine(context):
    log.info("★" * 80)
    log.info("▶️ 【晨间流水线】启动...")
    log.info("【持仓检查】检查当前持仓状态...")
    check_positions(context)
    log.info("【回撤监控】监控策略回撤...")
    monitor_drawdown(context)
    log.info("【流动性阈值】计算全市场ETF流动性阈值...")
    calculate_global_etf_threshold(context)
    log.info("⏸️ 【晨间流水线】执行完毕！")


def midday_routine(context):
    log.info("★" * 80)
    log.info("▶️ 【早盘流水线】启动...")
    if g.is_a_share_weak:
        log.info(f"🔴 【走弱期池更新】仅对全球/海外ETF池进行流动性过滤...")
        filter_global_pool_by_volume(context)
        log.info(f"【走弱期池更新完成】过滤后全球池: {len(g.filtered_global_pool)}只")
    else:
        log.info(f"🟢 【正常期池更新】执行动态池更新、固定池过滤、合并池...")
        log.info("【动态池更新】更新行业ETF动态池（各行业流动性最佳ETF）...")
        update_sector_pool(context)
        log.info("【固定池过滤】过滤固定ETF池流动性...")
        filter_fixed_pool_by_volume(context)
        log.info("【合并池】合并固定池与动态池...")
        daily_merge_etf_pools(context)
        log.info(f"【正常期池更新完成】合并池: {len(g.merged_etf_pool)}只")
    log.info("⏸️ 【早盘流水线】执行完毕！")


def afternoon_routine(context):
    log.info("★" * 80)
    log.info("▶️ 【午盘流水线】启动...")
    if g.is_a_share_weak:
        if hasattr(g, 'filtered_global_pool') and g.filtered_global_pool:
            g.merged_etf_pool = list(set(g.filtered_global_pool))
        else:
            g.merged_etf_pool = list(set(g.global_etf_pool))
        g.merged_etf_pool.sort()
        log.info(f"🔴 【大A走弱期】使用过滤后全球/海外ETF池，共{len(g.merged_etf_pool)}只")
    else:
        log.info(f"🟢 【大A正常期】使用合并池，共{len(g.merged_etf_pool)}只")
    log.info("【动量计算】计算ETF动量得分与排序（盘中实时价更新）...")
    calculate_and_log_ranked_etfs(context, use_open_price=False)
    log.info("⏸️ 【午盘流水线】执行完毕！")


def morning_momentum_routine(context):
    """09:30 用开盘价计算一次动量得分，确定早盘监控池（13:05会再用实时价更新）"""
    log.info("★" * 80)
    log.info("▶️ 【晨间动量】09:30 用开盘价计算动量得分...")
    if not hasattr(g, 'merged_etf_pool') or not g.merged_etf_pool:
        g.merged_etf_pool = list(set(g.fixed_etf_pool))
        g.merged_etf_pool.sort()
        log.info(f"【晨间动量】合并池为空，暂用固定池共{len(g.merged_etf_pool)}只（09:40池子更新，13:05会重算）")
    else:
        log.info(f"【晨间动量】使用当前合并池共{len(g.merged_etf_pool)}只（09:40池子更新，13:05会重算）")
    calculate_and_log_ranked_etfs(context, use_open_price=True)
    monitor_etfs = getattr(g, 'monitor_etfs', [])
    # 早盘待买列表：监控池中未持仓的ETF（10:00/10:30/11:00/11:28斜率检查用；13:05会随动量更新重置）
    current_positions = set(context.portfolio.positions.keys())
    g.pending_buy_etfs = [etf for etf in monitor_etfs if etf not in current_positions]
    log.info(f"【晨间动量】早盘监控池({len(monitor_etfs)}只): {monitor_etfs}")
    log.info(f"【晨间动量】早盘待买列表({len(g.pending_buy_etfs)}只): {g.pending_buy_etfs}")
    log.info("⏸️ 【晨间动量】执行完毕！")


def sell_routine(context):
    log.info("★" * 80)
    log.info("▶️ 【卖出流水线】启动...")
    execute_sell_trades(context)
    log.info("⏸️ 【卖出流水线】执行完毕！")


def buy_routine(context):
    log.info("★" * 80)
    log.info("▶️ 【买入流水线】启动...")
    if g.use_intraday_trend_buy:
        # ==================== 原版趋势买入逻辑（开关默认关闭，如需启用改 g.use_intraday_trend_buy=True） ====================
        g.pending_buy_etfs = []  # 重置待买列表
        target_etfs = g.target_etfs_list
        if not target_etfs:
            log.info("根据计算的结果，今日无目标ETF，保持空仓")
            log.info("⏸️ 【买入流水线】执行完毕！")
            return
        current_positions = set(context.portfolio.positions.keys())
        etfs_to_buy = [etf for etf in target_etfs if etf not in current_positions]
        actual_holding_count = len(current_positions)
        max_buy_count = max(0, g.holdings_num - actual_holding_count)
        num_etfs_to_buy = min(len(etfs_to_buy), max_buy_count)
        if num_etfs_to_buy <= 0:
            log.info(f"当前实际持仓数量({actual_holding_count})已达到或超过目标({g.holdings_num})，无需买入")
            log.info("⏸️ 【买入流水线】执行完毕！")
            return
        etfs_to_buy = etfs_to_buy[:num_etfs_to_buy]
        g.pending_buy_etfs = list(etfs_to_buy)
        log.info(f"计划买入ETF: {etfs_to_buy}，开始趋势判断（下跌趋势将等待30分钟复检，14:55强制买入）...")
        execute_buy_with_trend(context, force=False)
        if g.pending_buy_etfs:
            log.info(f"⏳ 等待趋势确认的ETF: {g.pending_buy_etfs}，将在10:00/10:30/11:00/11:28/13:05/13:30/14:10/14:30再次判断，14:55强制买入")
        log.info("⏸️ 【买入流水线】执行完毕！")
        return
    # ==================== 新逻辑：监控池等待30分钟K线斜率乖离信号 ====================
    g.pending_buy_etfs = []  # 重置待买列表
    monitor_etfs = getattr(g, 'monitor_etfs', [])
    if not monitor_etfs:
        log.info("今日无监控ETF（动量过滤后为空），保持空仓")
        log.info("⏸️ 【买入流水线】执行完毕！")
        return
    current_positions = set(context.portfolio.positions.keys())
    etfs_to_buy = [etf for etf in monitor_etfs if etf not in current_positions]
    actual_holding_count = len(current_positions)
    max_buy_count = max(0, g.holdings_num - actual_holding_count)
    etfs_to_buy = etfs_to_buy[:max_buy_count]
    if not etfs_to_buy:
        log.info(f"当前实际持仓数量({actual_holding_count})已达到或超过目标({g.holdings_num})，无需买入")
        log.info("⏸️ 【买入流水线】执行完毕！")
        return
    g.pending_buy_etfs = list(etfs_to_buy)
    log.info(f"监控池待买 {len(etfs_to_buy)} 只: {etfs_to_buy}，等待30分钟K线斜率乖离买入信号（10:00/10:30/11:00/11:28/13:05/13:30/14:10/14:30检查，14:55兜底买入）")
    log.info("⏸️ 【买入流水线】执行完毕！")


def reset_daily_flags(context):
    g.cache_date = None
    g.yesterday_close_cache = {}
    g.pending_buy_etfs = []

    g.intraday_timing_today_executed = False
    g.intraday_timing_today_sell_count = 0
    g.intraday_timing_pending_action = None

    for idx in g.intraday_morning_price_snapshots:
        for key in g.intraday_morning_price_snapshots[idx]:
            g.intraday_morning_price_snapshots[idx][key] = None

    update_volatility_state(context)

    # ===== 止盈标志画图：每天一个点，0/1曲线，止盈日跳变为1（回测结果页可见） =====
    record(止盈标志=1 if g.take_profit_today else 0)
    if g.take_profit_today:
        log.info("📌 今日发生止盈卖出，止盈标志=1（画图跳变）")
    g.take_profit_today = False

    log.info("🔄 收盘缓存重置完成")


def check_positions(context):
    current_data = get_current_data()
    for security in context.portfolio.positions:
        position = context.portfolio.positions[security]
        if position.total_amount > 0:
            security_name = get_security_name(security)
            log.info(f"📊 【持仓检查】{security} {security_name}, 数量: {position.total_amount}, 成本: {position.avg_cost:.3f}, 当前价: {position.price:.3f}")
            if current_data[security].paused:
                log.info(f"⚠️ {security} {security_name} 今日停牌")


def monitor_drawdown(context):
    try:
        current_value = context.portfolio.total_value
        if current_value > g.max_portfolio_value:
            g.max_portfolio_value = current_value
        if g.max_portfolio_value > 0:
            current_drawdown = (g.max_portfolio_value - current_value) / g.max_portfolio_value
            if current_drawdown >= g.drawdown_threshold:
                record = {
                    'date': context.current_dt.strftime('%Y-%m-%d'),
                    'drawdown': current_drawdown,
                    'portfolio_value': current_value,
                    'max_value': g.max_portfolio_value,
                    'is_weak': g.is_a_share_weak
                }
                positions_info = []
                for security in context.portfolio.positions:
                    position = context.portfolio.positions[security]
                    if position.total_amount > 0:
                        security_name = get_security_name(security)
                        positions_info.append(f"{security_name}:{position.total_amount}股")
                record['positions'] = positions_info
                g.drawdown_records.append(record)
                log.info(f"【回撤预警】回撤达到 {current_drawdown:.2%} (阈值: {g.drawdown_threshold:.0%})")
                log.info(f"  当前净值: {current_value:,.0f}  |  最高净值: {g.max_portfolio_value:,.0f}")
                log.info(f"  大A状态: {'走弱期' if g.is_a_share_weak else '正常期'}")
                log.info(f"  持仓: {', '.join(positions_info) if positions_info else '空仓'}")
    except Exception as e:
        log.error(f"【回撤监控】计算异常: {e}")


def calculate_global_etf_threshold(context):
    log.info("【全局阈值更新】开始计算全市场ETF流动性门槛")
    try:
        df_etf = get_all_securities(['etf'], date=context.current_dt)
        etf_list = df_etf.index.tolist()
        if not etf_list:
            log.warning("未找到任何场内ETF，使用保守阈值1000万")
            g.avg_etf_money_threshold = 10000000
            return
        log.info(f"全市场ETF总数: {len(etf_list)}只")
        trade_days = get_trade_days(end_date=context.previous_date, count=3)
        start_day = trade_days[0]
        df = get_price(security=etf_list, start_date=start_day, end_date=context.previous_date, frequency='daily', fields=['money'], panel=False, skip_paused=True)
        if df is None or df.empty:
            log.warning("无法获取历史成交额数据，使用保守阈值1000万")
            g.avg_etf_money_threshold = 10000000
            return
        daily_totals = df.groupby('time')['money'].sum()
        daily_counts = df[df['money'] > 0].groupby('time')['code'].nunique()
        for day, money in daily_totals.items():
            count = daily_counts.get(day, 0)
            log.info(f"  {day.date()} 全市场ETF总成交额: {money/1e8:.2f}亿元 ({count}只ETF有成交)")
        if len(daily_totals) < 3:
            log.warning(f"仅有{len(daily_totals)}个有效交易日，使用保守阈值1000万")
            g.avg_etf_money_threshold = 10000000
            return
        avg_total_money = daily_totals.mean()
        threshold = avg_total_money / g.global_threshold_divisor
        g.avg_etf_money_threshold = threshold
        log.info(f"【全局阈值更新完成】近{len(daily_totals)}日全市场ETF日均总成交额={avg_total_money/1e8:.2f}亿元，阈值={threshold/1e4:.0f}万元({threshold:,.0f}元)")
    except Exception as e:
        log.warning(f"计算全局阈值异常: {e}，使用保守阈值1000万")
        g.avg_etf_money_threshold = 10000000


def filter_global_pool_by_volume(context):
    log.info("【全球池过滤】开始执行")
    if getattr(g, 'avg_etf_money_threshold', None) is None:
        log.info("【全球池过滤】阈值未初始化，立即计算")
        calculate_global_etf_threshold(context)
    if not g.global_etf_pool:
        log.info("【全球池过滤】全球池为空，跳过过滤")
        g.filtered_global_pool = []
        return
    dynamic_threshold = g.avg_etf_money_threshold
    log.info(f"【全球池过滤】使用流动性门槛=日均{dynamic_threshold/1e4:.0f}万元")
    end_date = context.previous_date
    TRADE_DAYS_COUNT = 3
    try:
        price_data = get_price(g.global_etf_pool, end_date=end_date, count=TRADE_DAYS_COUNT, frequency='daily', fields=['money'], panel=False)
        if price_data is None or price_data.empty:
            log.warning("【全球池过滤】无法获取成交额数据，使用原始全球池")
            g.filtered_global_pool = g.global_etf_pool[:]
            return
        total_money = price_data.groupby('code')['money'].sum()
        avg_daily_money = total_money / TRADE_DAYS_COUNT
        qualified = avg_daily_money[avg_daily_money > dynamic_threshold]
        new_global_pool = qualified.index.tolist()
        removed = set(g.global_etf_pool) - set(new_global_pool)
        if removed:
            removed_info = []
            for code in removed:
                try:
                    name = getattr(g, 'etf_names_dict', {}).get(code, str(code))
                    money = avg_daily_money.get(code, 0)
                    removed_info.append(f"{name}({code}) {money/1e8:.2f}亿")
                except:
                    removed_info.append(code)
            log.info(f"【全球池过滤】剔除低流动性ETF({len(removed)}只)")
        g.filtered_global_pool = new_global_pool
        sorted_qualified = qualified.sort_values(ascending=False)
        log.info(f"【全球池过滤】保留高流动性ETF({len(new_global_pool)}只)")
    except Exception as e:
        log.warning(f"【全球池过滤】异常: {e}")
        g.filtered_global_pool = g.global_etf_pool[:]


def update_sector_pool(context):
    log.info("【动态池更新】开始执行")
    if g.avg_etf_money_threshold is None:
        log.info("【动态池更新】阈值未初始化，立即计算")
        calculate_global_etf_threshold(context)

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
        '全指现金', '现金全指', 'ESG', 'MSCI', 'MS', '债',
    ])), key=len, reverse=True)

    try:
        df_etf = get_all_securities(['etf'])
        etf_list = df_etf.index.tolist()
        g.etf_names_dict = df_etf['display_name'].to_dict()
    except Exception as e:
        log.warning(f"获取全市场ETF列表失败: {e}")
        return

    log.info(f"【动态池更新】全市场ETF总数: {len(etf_list)}只")
    normal_etfs = []
    special_etfs = []
    special_group_map = {}
    excluded_count = 0

    for code in etf_list:
        try:
            name = g.etf_names_dict.get(code, str(code))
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
                    excluded_count += 1
                    break
            if not is_excluded:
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
    log.info(f"【动态池更新】特别组分布: {group_counts}")
    log.info(f"【动态池更新】进入特别组: {len(special_etfs)}只")
    log.info(f"【动态池更新】进入普通组: {len(normal_etfs)}只")
    log.info(f"【动态池更新】排除ETF: {excluded_count}只")

    end_date = context.previous_date
    TRADE_DAYS_COUNT = 3
    dynamic_threshold = g.avg_etf_money_threshold

    def filter_by_liquidity(etf_codes, group_name):
        if not etf_codes:
            return pd.Series(dtype=float), 0
        try:
            price_data = get_price(etf_codes, end_date=end_date, count=TRADE_DAYS_COUNT, frequency='daily', fields=['money'], panel=False)
            if price_data is None or price_data.empty:
                return pd.Series(dtype=float), len(etf_codes)
            total_money = price_data.groupby('code')['money'].sum()
            avg_daily_money = total_money / TRADE_DAYS_COUNT
            qualified_series = avg_daily_money[avg_daily_money > dynamic_threshold].sort_values(ascending=False)
            filtered_out = len(etf_codes) - len(qualified_series)
            return qualified_series, filtered_out
        except Exception:
            return pd.Series(dtype=float), len(etf_codes)

    normal_qualified, normal_filtered_out = filter_by_liquidity(normal_etfs, "普通组")
    special_qualified, special_filtered_out = filter_by_liquidity(special_etfs, "特别组")
    normal_sorted = normal_qualified.index.tolist()
    special_sorted = special_qualified.index.tolist()
    log.info(f"【动态池更新】特别组流动性过滤: {len(special_etfs)}→{len(special_sorted)}只")
    log.info(f"【动态池更新】普通组流动性过滤: {len(normal_etfs)}→{len(normal_sorted)}只")

    if not normal_sorted and not special_sorted:
        log.warning("【动态池更新】无ETF通过流动性过滤")
        g.dynamic_etf_pool = []
        return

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
    for code in normal_sorted:
        try:
            original_name = g.etf_names_dict.get(code, str(code))
            money = normal_qualified[code]
            cleaned = clean_name(original_name, is_special=False)
            if cleaned == '':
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
    for code in special_sorted:
        try:
            original_name = g.etf_names_dict.get(code, str(code))
            matched_group = special_group_map.get(code, '未知')
            money = special_qualified[code]
            cleaned = clean_name(original_name, is_special=True, matched_group_name=matched_group)
            if cleaned == '':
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

    final_pool_info = []
    for industry_key, items in normal_industry_groups.items():
        sorted_items = sorted(items, key=lambda x: x['money'], reverse=True)
        final_pool_info.append(sorted_items[0])
    for group_key, items in special_industry_groups.items():
        sorted_items = sorted(items, key=lambda x: x['money'], reverse=True)
        final_pool_info.append(sorted_items[0])

    final_pool_info_sorted = sorted(final_pool_info, key=lambda x: x['money'], reverse=True)
    top_300 = final_pool_info_sorted[:300]
    g.dynamic_etf_pool = [item['code'] for item in top_300]
    log.info(f"【动态池更新完成】动态池共{len(g.dynamic_etf_pool)}只ETF")
    if len(g.dynamic_etf_pool) <= 10:
        for item in top_300[:10]:
            log.info(f"  {item['code']} {item['original_name']} 日均成交额: {item['money']/1e8:.2f}亿")


def filter_fixed_pool_by_volume(context):
    log.info("【固定池过滤】开始执行")
    if getattr(g, 'avg_etf_money_threshold', None) is None:
        log.info("【固定池过滤】阈值未初始化，立即计算")
        calculate_global_etf_threshold(context)
    if not g.fixed_etf_pool:
        log.info("【固定池过滤】固定池为空，跳过过滤")
        return
    dynamic_threshold = g.avg_etf_money_threshold
    log.info(f"【固定池过滤】使用流动性门槛=日均{dynamic_threshold/1e4:.0f}万元")
    end_date = context.previous_date
    TRADE_DAYS_COUNT = 3
    try:
        price_data = get_price(g.fixed_etf_pool, end_date=end_date, count=TRADE_DAYS_COUNT, frequency='daily', fields=['money'], panel=False)
        if price_data is None or price_data.empty:
            log.warning("【固定池过滤】无法获取成交额数据，跳过过滤")
            g.filtered_fixed_pool = g.fixed_etf_pool[:]
            return
        total_money = price_data.groupby('code')['money'].sum()
        avg_daily_money = total_money / TRADE_DAYS_COUNT
        qualified = avg_daily_money[avg_daily_money > dynamic_threshold]
        new_fixed_pool = qualified.index.tolist()
        removed = set(g.fixed_etf_pool) - set(new_fixed_pool)
        if removed:
            removed_info = []
            for code in removed:
                try:
                    name = getattr(g, 'etf_names_dict', {}).get(code, str(code))
                    money = avg_daily_money.get(code, 0)
                    removed_info.append(f"{name}({code}) {money/1e8:.2f}亿")
                except:
                    removed_info.append(code)
            log.info(f"【固定池过滤】剔除低流动性ETF({len(removed)}只)")
        g.filtered_fixed_pool = new_fixed_pool
        sorted_qualified = qualified.sort_values(ascending=False)
        log.info(f"【固定池过滤】保留高流动性ETF({len(new_fixed_pool)}只)")
    except Exception as e:
        log.warning(f"【固定池过滤】异常: {e}")
        g.filtered_fixed_pool = g.fixed_etf_pool[:]


def daily_merge_etf_pools(context):
    if not hasattr(g, 'filtered_fixed_pool'):
        g.filtered_fixed_pool = g.fixed_etf_pool[:]
    merged = list(set(g.filtered_fixed_pool + g.dynamic_etf_pool))
    merged.sort()
    log.info("【合并ETF池】开始执行")
    log.info(f"【合并池统计】固定池: {len(g.filtered_fixed_pool)}只, 动态池: {len(g.dynamic_etf_pool)}只, 合并后: {len(merged)}只")
    g.merged_etf_pool = merged


def calculate_and_log_ranked_etfs(context, use_open_price=False):
    if not hasattr(g, 'merged_etf_pool') or not g.merged_etf_pool:
        log.warning("【动量计算】合并池为空，无法计算")
        g.ranked_etfs_result = []
        return
    final_list = get_final_ranked_etfs(context, use_open_price=use_open_price)
    g.ranked_etfs_result = final_list


# ---------- 动态动量得分天花板 ----------
def _get_dynamic_max_threshold(all_metrics, fixed_max, low_water=0.10, high_water=0.30):
    """
    动态动量得分天花板：
    用"得分>fixed_max的占比"区分局部行情和系统行情。

    - 占比 < low_water：少数标的冲高，维持 fixed_max，过滤极端
    - 占比 > high_water：整体市场回暖，天花板提到 P90
    - 中间地带：线性插值，平滑过渡
    """
    scores = []
    for m in all_metrics:
        s = m.get('momentum_score', float('-inf'))
        if s != float('-inf') and not pd.isna(s):
            scores.append(s)

    if len(scores) < 10:
        return fixed_max

    scores_sorted = sorted(scores, reverse=True)
    above_count = sum(1 for s in scores_sorted if s > fixed_max)
    over_rate = above_count / len(scores_sorted)

    p90_idx = max(0, int(len(scores_sorted) * 0.1) - 1)
    p90_score = scores_sorted[p90_idx]

    if p90_score <= fixed_max:
        return fixed_max

    expand = max(0, min(1, (over_rate - low_water) / (high_water - low_water)))
    new_max = fixed_max + (p90_score - fixed_max) * expand
    return new_max


def calculate_momentum_score(price_series, lookback_days):
    if len(price_series) < lookback_days + 1:
        return None, None, None
    recent_price_series = price_series[-(lookback_days + 1):]
    y = np.log(recent_price_series)
    x = np.arange(len(y))
    weights = np.linspace(1, 2, len(y))
    W = weights ** 2
    W_sum = np.sum(W)
    x_bar = np.sum(W * x) / W_sum
    y_bar = np.sum(W * y) / W_sum
    dx = x - x_bar
    dy = y - y_bar
    variance_x = np.sum(W * dx**2)
    if variance_x == 0:
        return 0, 0, 0
    slope = np.sum(W * dx * dy) / variance_x
    intercept = y_bar - slope * x_bar
    annualized_returns = math.exp(slope * 250) - 1
    y_pred = slope * x + intercept
    ss_res = np.sum(weights * (y - y_pred) ** 2)
    ss_tot = np.sum(weights * (y - np.mean(y)) ** 2)
    r_squared = 1 - ss_res / ss_tot if ss_tot else 0
    momentum_score = annualized_returns * r_squared
    return momentum_score, annualized_returns, r_squared


def calculate_all_metrics_for_etf(etf, etf_name, hist_closes, hist_volumes, current_price, today_vol, context, m30_closes=None):
    try:
        price_series = np.append(hist_closes, current_price)
        if len(price_series) < g.lookback_days * 0.8:
            return None
        momentum_score, annualized_returns, r_squared = calculate_momentum_score(price_series, g.lookback_days)
        if momentum_score is None:
            return None
        passed_momentum = (g.min_score_threshold <= momentum_score <= getattr(g, 'dynamic_max_threshold', g.max_score_threshold))
        volume_ratio = get_volume_ratio(hist_volumes, today_vol, context, g.volume_lookback)

        passed_loss_filter = True
        day_ratios = []
        if len(price_series) >= 4:
            day1 = price_series[-1] / price_series[-2]
            day2 = price_series[-2] / price_series[-3]
            day3 = price_series[-3] / price_series[-4]
            day_ratios = [day1, day2, day3]
            if min(day_ratios) < g.loss:
                passed_loss_filter = False

        passed_r2 = r_squared > g.r2_threshold

        passed_ma = True
        ma_value = None
        if len(price_series) >= g.ma_lookback:
            ma_value = np.mean(price_series[-g.ma_lookback:])
            passed_ma = current_price > ma_value * g.ma_threshold
        else:
            passed_ma = False

        # 过热乖离观测（表格显示用，已从过滤链移除改到买卖）：A20-A80 > 阈值 = 短期过热
        passed_overbought = True
        ob_value = float('nan')
        if m30_closes is not None:
            a5 = gugu_angle(m30_closes, g.slope_a5_window)
            a60 = gugu_angle(m30_closes, g.slope_a60_window)
            if a5 is not None and a60 is not None:
                ob_value = a5 - a60
                passed_overbought = ob_value <= g.slope_overbought_threshold

        return {
            'etf': etf,
            'etf_name': etf_name,
            'momentum_score': momentum_score,
            'annualized_returns': annualized_returns,
            'r_squared': r_squared,
            'current_price': current_price,
            'volume_ratio': volume_ratio,
            'day_ratios': day_ratios,
            'passed_momentum': passed_momentum,
            'passed_r2': passed_r2,
            'passed_ma': passed_ma,
            'passed_volume': volume_ratio is not None and volume_ratio < g.volume_threshold,
            'passed_loss': passed_loss_filter,
            'passed_overbought': passed_overbought,
            'ob_value': ob_value,
            'ma_value': ma_value,
        }
    except Exception as e:
        log.debug(f"【指标计算】{etf} {etf_name} 计算失败: {e}")
        return None


def get_volume_ratio(hist_volumes, today_vol, context, lookback_days=None):
    if lookback_days is None:
        lookback_days = g.volume_lookback
    try:
        if hist_volumes is None or len(hist_volumes) < lookback_days:
            return None
        past_n_days_vol = hist_volumes[-lookback_days:]
        if np.any(np.isnan(past_n_days_vol)) or np.any(past_n_days_vol == 0):
            return None
        avg_volume = np.mean(past_n_days_vol)
        if avg_volume == 0:
            return None
        now = context.current_dt
        elapsed_minutes = (now.hour - 9) * 60 + now.minute - 30
        if now.hour >= 13:
            elapsed_minutes -= 90
        elapsed_minutes = max(1, min(elapsed_minutes, 240))
        projected_today_vol = today_vol * (240.0 / elapsed_minutes)
        return projected_today_vol / avg_volume if avg_volume > 0 else 0
    except Exception:
        return None


def check_a_share_weak_period(context):
    today = context.current_dt.date()
    indexes = {
        '大盘': '000300.XSHG',
        '小盘': '399101.XSHE',
        '创业板': '399006.XSHE',
        '中证A500': '000510.XSHG'
    }

    above_count = 0
    below_count = 0
    for name, code in indexes.items():
        df = attribute_history(code, g.weak_period_ma_lookback + 1, '1d', ['close'], skip_paused=False)
        if df is None or len(df) < g.weak_period_ma_lookback:
            log.warning(f"📊 【走弱期判断】{name}({code})数据不足，跳过该指数")
            continue
        current_price = df['close'][-1]
        ma_val = df['close'][-g.weak_period_ma_lookback:].mean()
        is_above = current_price > ma_val
        is_below = current_price < ma_val
        if is_above:
            above_count += 1
        if is_below:
            below_count += 1
        status_emoji = "⬆️站上" if is_above else ("⬇️低于" if is_below else "➡️持平")
        log.info(f"📊 【走弱期判断】{name}({code}): 收盘{current_price:.2f} / MA{g.weak_period_ma_lookback} {ma_val:.2f} → {status_emoji}")

    weak_condition_met = (below_count >= 3)
    exit_condition_met = (above_count >= 3)
    log.info(f"📊 【走弱期判断】低于MA{g.weak_period_ma_lookback}: {below_count}/4, 站上MA{g.weak_period_ma_lookback}: {above_count}/4")

    if g.is_a_share_weak and g.weak_start_date is not None:
        g.weak_days_count = len(get_trade_days(start_date=g.weak_start_date, end_date=today))
    else:
        g.weak_days_count = 0
    max_days_exceeded = (g.weak_days_count >= g.max_weak_days)

    if g.is_a_share_weak:
        if max_days_exceeded:
            log.info(f"🔔 【走弱期退出】已达到最大持续天数{g.max_weak_days}个交易日，强制退出")
            g.is_a_share_weak = False
            g.weak_start_date = None
            g.weak_days_count = 0
        elif exit_condition_met:
            log.info(f"🟢 【走弱期退出】满足退出条件，退出走弱期")
            g.is_a_share_weak = False
            g.weak_start_date = None
            g.weak_days_count = 0
        elif weak_condition_met:
            old_start = g.weak_start_date
            g.weak_start_date = today
            g.weak_days_count = 0
            log.info(f"🟡 【走弱期延续】再次触发进入条件，重置计数器")
        else:
            log.info(f"🔴 【走弱期中】已持续{g.weak_days_count}/{g.max_weak_days}个交易日")
    else:
        if weak_condition_met:
            log.info(f"🔴 【走弱期进入】触发进入条件，进入大A走弱期")
            g.is_a_share_weak = True
            g.weak_start_date = today
            g.weak_days_count = 0
        else:
            log.info(f"🟢 【正常期中】未满足进入条件")

    status_emoji = "🔴" if g.is_a_share_weak else "🟢"
    status_str = f"{status_emoji} 最终状态: 走弱期={g.is_a_share_weak}"
    if g.is_a_share_weak:
        status_str += f" (已持续{g.weak_days_count}/{g.max_weak_days}个交易日)"
        record(走弱期状态=1)
    else:
        record(走弱期状态=0)
    log.info(f"📊 【走弱期判断】{status_str}")
    return g.is_a_share_weak


def apply_filters(metrics_list, skip_volume=False):
    # 走弱期过滤放宽（借鉴v5-37）：走弱期只保留R²，其余全关
    # 原因：走弱期池子已很小（全球ETF~17只），全过滤会筛空
    if g.is_a_share_weak:
        steps = [
            ('动量得分', lambda m: m['passed_momentum'], True),
            ('R²', lambda m: m['passed_r2'], g.enable_r2_filter),
        ]
    else:
        steps = [
            ('动量得分', lambda m: m['passed_momentum'], True),
            ('R²', lambda m: m['passed_r2'], g.enable_r2_filter),
            ('均线', lambda m: m['passed_ma'], g.enable_ma_filter),
            # skip_volume: 09:30开盘价计算时早盘量比失真（只开盘几分钟就外推到全天），跳过成交量过滤
            ('成交量', lambda m: m['passed_volume'], g.enable_volume_check and not skip_volume),
            ('短期风控', lambda m: m['passed_loss'], g.enable_loss_filter),
        ]
    filtered = metrics_list[:]
    for name, condition, is_enabled in steps:
        if is_enabled:
            filtered = [m for m in filtered if condition(m)]
    return filtered


def get_final_ranked_etfs(context, use_open_price=False):
    all_metrics = []
    etf_set = list(g.merged_etf_pool)
    end_date = context.previous_date
    log.info(f"【动量得分计算】使用合并池，合计{len(etf_set)}只ETF")
    log.info(f"【当前状态】{'🔴 大A走弱期' if g.is_a_share_weak else '🟢 大A正常期'}")
    log.info(f"【动量口径】{'开盘价计算（09:30晨间）' if use_open_price else '盘中实时价（13:05更新）'}")
    lookback = max(g.lookback_days, g.volume_lookback, g.ma_lookback) + 20
    today = context.current_dt.date()
    current_data = get_current_data()
    safe_lookback = lookback + 20
    hist_df = get_price(etf_set, count=safe_lookback, end_date=end_date, frequency='1d', fields=['close', 'volume'], panel=False)
    if use_open_price:
        today_vol_df = None  # 早盘量比失真，跳过今日分钟量
    else:
        today_vol_df = get_price(etf_set, start_date=today, end_date=context.current_dt, frequency='1m', fields=['volume'], panel=False, fill_paused=False)
    if hist_df is None or hist_df.empty:
        log.warning("【动量计算】无法获取历史价格数据")
        return []
    today_vols = today_vol_df.groupby('code')['volume'].sum() if (today_vol_df is not None and not today_vol_df.empty) else pd.Series(dtype=float)
    close_pivot = hist_df.pivot(index='time', columns='code', values='close')
    volume_pivot = hist_df.pivot(index='time', columns='code', values='volume')
    # 过热乖离观测用30分钟K线：批量拉取一次（A20/A80需要80+3=83根，取90保险），构造 code → closes 映射
    m30_closes_map = {}
    if getattr(g, 'enable_overbought_filter', True):
        m30_df = get_price(etf_set, count=90, end_date=context.current_dt, frequency='30m', fields=['close'], panel=False)
        if m30_df is not None and not m30_df.empty:
            m30_pivot = m30_df.pivot(index='time', columns='code', values='close')
            for code in etf_set:
                if code not in m30_pivot.columns:
                    continue
                vals = m30_pivot[code].values
                vals = vals[~np.isnan(vals)]
                vals = vals[vals > 0]
                if len(vals) >= 90:
                    m30_closes_map[code] = vals
    # ========== 遍历ETF计算动量得分 ==========
    for etf in etf_set:
        if current_data[etf].paused:
            continue
        if is_temporarily_suspended(etf, context):
            log.debug(f"{etf} {get_security_name(etf)} 盘中临时停牌，跳过计算")
            continue
        if etf not in close_pivot.columns:
            continue
        raw_closes = close_pivot[etf].values
        raw_volumes = volume_pivot[etf].values
        valid_mask = (~np.isnan(raw_volumes)) & (raw_volumes > 0)
        hist_closes = raw_closes[valid_mask]
        hist_volumes = raw_volumes[valid_mask]
        hist_closes = hist_closes[-lookback:]
        hist_volumes = hist_volumes[-lookback:]
        if len(hist_closes) < g.lookback_days:
            continue
        etf_name = get_security_name(etf)
        if use_open_price:
            current_price = current_data[etf].day_open  # 09:30 用开盘价
            if not current_price or current_price <= 0:
                current_price = current_data[etf].last_price
        else:
            current_price = current_data[etf].last_price  # 13:05 用实时价
        today_vol = today_vols.get(etf, 0)
        metrics = calculate_all_metrics_for_etf(etf, etf_name, hist_closes, hist_volumes, current_price, today_vol, context, m30_closes_map.get(etf))
        if metrics:
            if metrics['etf'] in {m['etf'] for m in all_metrics}:
                continue
            all_metrics.append(metrics)
    for item in all_metrics:
        score = item.get('momentum_score')
        if pd.isna(score) or (isinstance(score, float) and np.isnan(score)):
            item['momentum_score'] = float('-inf')
    # 按动量得分排序
    all_metrics.sort(key=lambda x: x.get('momentum_score', float('-inf')), reverse=True)

    # ---- 动态动量得分天花板：超限占比低→维持固定上限；高→放开到P90；中间线性插值（走弱期不做上限突破，维持固定上限） ----
    g.dynamic_max_threshold = g.max_score_threshold  # 默认无调整
    if getattr(g, 'enable_dynamic_max_threshold', False) and not g.is_a_share_weak:
        dynamic_max = _get_dynamic_max_threshold(all_metrics, g.max_score_threshold,
                                                  g.dynamic_max_low_water, g.dynamic_max_high_water)
        above_count = sum(1 for m in all_metrics if m.get('momentum_score', float('-inf')) > g.max_score_threshold)
        pct_above = above_count / len(all_metrics) * 100 if all_metrics else 0
        if dynamic_max > g.max_score_threshold:
            log.info("【动量天花板】%.1f%%(%d/%d)的标的超过固定上限%d，动态上限=%.2f ✅" %
                     (pct_above, above_count, len(all_metrics), g.max_score_threshold, dynamic_max))
            g.dynamic_max_threshold = dynamic_max
            for m in all_metrics:
                score = m.get('momentum_score', float('-inf'))
                m['passed_momentum'] = (g.min_score_threshold <= score <= dynamic_max)
        else:
            log.info("【动量天花板】%.1f%%(%d/%d)的标的超过固定上限%d，维持上限=%d" %
                     (pct_above, above_count, len(all_metrics), g.max_score_threshold, g.max_score_threshold))
    elif g.is_a_share_weak:
        log.info("🔴 【动量天花板】走弱期不做上限突破，维持固定上限%d" % g.max_score_threshold)

    # ========== 第一步：输出所有ETF排序表格 ==========
    log_buffer = []
    log_buffer.append("")
    log_buffer.append(">>> 第一步：所有ETF按动量得分从大到小排序 <<<")
    for m in all_metrics[:100]:
        def fmt_status(value_str, passed):
            return f"{value_str} {'✅' if passed else '❌'}"
        score_str = f"{m['momentum_score']:.4f}" if m['momentum_score'] != float('-inf') else "nan"
        r2_str = f"{m['r_squared']:.3f}" if not pd.isna(m['r_squared']) else "nan"
        vol_val = f"{m['volume_ratio']:.2f}" if m['volume_ratio'] is not None else "N/A"
        min_ratio = min(m['day_ratios']) if m['day_ratios'] else 'N/A'
        loss_val = f"{min_ratio:.4f}" if isinstance(min_ratio, float) and not pd.isna(min_ratio) else str(min_ratio)
        ma_str = f"MA{g.ma_lookback}: {m['ma_value']:.2f}" if m['ma_value'] is not None else "MA:N/A"
        ob_val = f"{m['ob_value']:.2f}" if not pd.isna(m.get('ob_value', float('nan'))) else "N/A"
        line = (
            f"{m['etf']} {m['etf_name']}: "
            f"动量得分: {fmt_status(score_str, m['passed_momentum'])}，"
            f"R²: {fmt_status(r2_str, m['passed_r2'])}，"
            f"均线: {fmt_status(ma_str, m['passed_ma'])}，"
            f"成交量比值: {fmt_status(vol_val, m['passed_volume'])}，"
            f"短期风控: {fmt_status(loss_val, m['passed_loss'])}，"
            f"过热乖离: {fmt_status(ob_val, m['passed_overbought'])}"
        )
        log_buffer.append(line)
    # ========== 第二步：应用过滤条件 ==========
    filtered_list = apply_filters(all_metrics, skip_volume=use_open_price)
    filtered_list.sort(key=lambda x: x.get('momentum_score', float('-inf')), reverse=True)
    top_10 = filtered_list[:10]
    # ========== 记录监控池：5-10分全体监控；5分以下按 ≥ 最高分×0.8 相对筛选（弱行情保底跟最强） ==========
    if filtered_list:
        top_score = filtered_list[0].get('momentum_score', float('-inf'))
        # 下限 = min(绝对线5分, 最高分×0.8)：5-10分全进池；最高分不足5分时按最高分80%跟最强
        monitor_floor = min(g.monitor_abs_floor, top_score * g.monitor_score_ratio)
        g.monitor_etfs = [m['etf'] for m in filtered_list if m.get('momentum_score', float('-inf')) >= monitor_floor]
        log.info(f"【监控池】动量最强得分={top_score:.4f}，监控下限=min({g.monitor_abs_floor}分, 最高×{g.monitor_score_ratio})={monitor_floor:.4f}，纳入共{len(g.monitor_etfs)}只: {g.monitor_etfs}")
    else:
        top_score = float('-inf')
        g.monitor_etfs = []
        log.info("【监控池】无ETF通过过滤，监控池为空")
    log_buffer.append("")
    log_buffer.append(">>> 第二步：符合全部过滤条件的ETF按动量得分从大到小排序(前10名) <<<")
    if top_10:
        for m in top_10:
            def fmt_status(value_str, passed):
                return f"{value_str} {'✅' if passed else '❌'}"
            score_str = f"{m['momentum_score']:.4f}" if m['momentum_score'] != float('-inf') else "nan"
            r2_str = f"{m['r_squared']:.3f}" if not pd.isna(m['r_squared']) else "nan"
            vol_val = f"{m['volume_ratio']:.2f}" if m['volume_ratio'] is not None else "N/A"
            min_ratio = min(m['day_ratios']) if m['day_ratios'] else 'N/A'
            loss_val = f"{min_ratio:.4f}" if isinstance(min_ratio, float) and not pd.isna(min_ratio) else str(min_ratio)
            ma_str = f"MA{g.ma_lookback}: {m['ma_value']:.2f}" if m['ma_value'] is not None else "MA:N/A"
            line = (
                f"{m['etf']} {m['etf_name']}: "
                f"动量得分: {fmt_status(score_str, m['passed_momentum'])}，"
                f"R²: {fmt_status(r2_str, m['passed_r2'])}，"
                f"均线: {fmt_status(ma_str, m['passed_ma'])}，"
                f"成交量比值: {fmt_status(vol_val, m['passed_volume'])}，"
                f"短期风控: {fmt_status(loss_val, m['passed_loss'])}"
            )
            log_buffer.append(line)
    else:
        log_buffer.append("（无符合条件的ETF）")
        full_log = "\n".join(log_buffer)
        log.info(full_log)
        return []
    # ========== 第三步：确定候选池 ==========
    score_key = 'momentum_score'
    if len(top_10) >= g.holdings_num:
        reference_score = top_10[g.holdings_num - 1].get(score_key, float('-inf'))
        ratio = g.score_threshold_ratio if not g.is_a_share_weak else 1.0
        score_threshold = reference_score * ratio
        log_buffer.append("")
        log_buffer.append(f">>> 第三步：选取动量得分≥第{g.holdings_num}名({top_10[g.holdings_num - 1]['etf_name']})得分{reference_score:.4f}×{g.score_threshold_ratio}={score_threshold:.4f}的ETF <<<")
        candidate_pool = [item for item in top_10 if item.get(score_key, float('-inf')) >= score_threshold]
    else:
        log_buffer.append("")
        log_buffer.append(f">>> 第三步：前10名不足{g.holdings_num}只，全部作为候选池 <<<")
        candidate_pool = top_10[:]
    log_buffer.append(f"【候选池】共{len(candidate_pool)}只ETF（按动量得分排序）：")
    for i, item in enumerate(candidate_pool):
        log_buffer.append(f"  {i+1}. {item['etf_name']}({item['etf']}) {score_key}: {item.get(score_key, 0):.4f}")
    # ========== 第四步：结合当前持仓进行调整 ==========
    log_buffer.append("")
    log_buffer.append(">>> 第四步：结合当前持仓进行调整 <<<")
    current_holdings = [sec for sec, pos in context.portfolio.positions.items() if pos.total_amount > 0]
    log_buffer.append(f"当前持仓ETF：{current_holdings}")
    candidate_dict = {item['etf']: item for item in candidate_pool}
    retained = [candidate_dict[etf] for etf in current_holdings if etf in candidate_dict]
    log_buffer.append(f"其中存在于候选池中的持仓ETF：{[item['etf'] for item in retained]}")
    if len(retained) >= g.holdings_num:
        retained_sorted = sorted(retained, key=lambda x: x.get(score_key, float('-inf')), reverse=True)
        final_result = retained_sorted[:g.holdings_num]
        log_buffer.append(f"保留的持仓ETF数量({len(retained)})超过目标持仓数({g.holdings_num})，将从保留的ETF中按动量得分取前{g.holdings_num}只作为最终目标。")
    else:
        need = g.holdings_num - len(retained)
        remaining_pool = [item for item in candidate_pool if item['etf'] not in {r['etf'] for r in retained}]
        additional = remaining_pool[:need]
        final_result = retained + additional
        log_buffer.append(f"保留持仓ETF {len(retained)}只，还需补充{need}只。")
        if retained:
            log_buffer.append("保留的ETF（按原有顺序）：")
            for item in retained:
                log_buffer.append(f"  {item['etf_name']}({item['etf']})")
        if additional:
            log_buffer.append("补充的ETF（按动量得分排序）：")
            for i, item in enumerate(additional):
                log_buffer.append(f"  {i+1}. {item['etf_name']}({item['etf']}) {score_key}: {item.get(score_key, 0):.4f}")
    log_buffer.append(f"【最终目标】共{len(final_result)}只ETF：")
    for i, item in enumerate(final_result):
        log_buffer.append(f"  {i+1}. {item['etf_name']}({item['etf']})")
    log_buffer.append("==================================================")
    full_log = "\n".join(log_buffer)
    log.info(full_log)
    return final_result


def execute_sell_trades(context):
    log.info("========== 卖出操作开始 ==========")
    # ===== 止盈卖出（先执行）：A20-A80>阈值且A20见顶回落 或 摆幅超涨 → 获利了结（g.enable_take_profit=False 关闭） =====
    if getattr(g, 'enable_take_profit', False):
        for security in list(context.portfolio.positions.keys()):
            position = context.portfolio.positions[security]
            if position.total_amount <= 0:
                continue
            if check_overbought_peak(security, context):
                security_name = get_security_name(security)
                log.info(f"🌡️ {security} {security_name} 止盈卖出信号触发（过热见顶回落 或 摆幅超涨），止盈卖出（即使仍在目标列表也卖）")
                if smart_order_target_value(security, 0, context):
                    g.take_profit_today = True  # 止盈画图标志：今天发生过止盈，15:10画图跳变
    ranked_etfs = getattr(g, 'ranked_etfs_result', [])
    target_etfs = []

    if ranked_etfs:
        for metrics in ranked_etfs[:g.holdings_num]:
            target_etfs.append(metrics['etf'])
            log.info(f"确定最终目标: {metrics['etf']} {metrics['etf_name']}")
    else:
        if check_defensive_etf_available(context):
            target_etfs = [g.defensive_etf]
            etf_name = get_security_name(g.defensive_etf)
            log.info(f"🛡️ 确定最终目标(防御模式): {g.defensive_etf} {etf_name}")
        else:
            log.info("💤 无最终目标(空仓模式)")
            target_etfs = []

    g.target_etfs_list = target_etfs
    current_positions = list(context.portfolio.positions.keys())
    target_set = set(target_etfs)
    sell_count = 0

    for security in current_positions:
        position = context.portfolio.positions[security]
        if position.total_amount > 0 and security not in target_set:
            security_name = get_security_name(security)
            success = smart_order_target_value(security, 0, context)
            if success:
                sell_count += 1
                log.info(f"✅ 已成功卖出: {security} {security_name}")

    log.info(f"本次共计划卖出{sell_count}只ETF。")
    log.info("========== 卖出操作完成 ==========")


def execute_buy_trades(context):
    log.info("========== 买入操作开始 ==========")
    target_etfs = g.target_etfs_list

    if not target_etfs:
        log.info("根据计算的结果，今日无目标ETF，保持空仓")
        log.info("========== 买入操作完成 ==========")
        return

    current_positions = set(context.portfolio.positions.keys())
    etfs_to_buy = [etf for etf in target_etfs if etf not in current_positions]
    actual_holding_count = len(current_positions)
    max_buy_count = max(0, g.holdings_num - actual_holding_count)
    num_etfs_to_buy = min(len(etfs_to_buy), max_buy_count)

    if num_etfs_to_buy <= 0:
        log.info(f"当前实际持仓数量({actual_holding_count})已达到或超过目标({g.holdings_num})，无需买入")
        log.info("========== 买入操作完成 ==========")
        return

    etfs_to_buy = etfs_to_buy[:num_etfs_to_buy]
    log.info(f"当前实际持仓: {actual_holding_count}只, 目标持仓: {g.holdings_num}只, 本次计划买入: {num_etfs_to_buy}只")

    # 修复：动态分配资金，避免可用现金为负
    for i, etf in enumerate(etfs_to_buy):
        remaining_cash = context.portfolio.available_cash
        if remaining_cash < g.min_money:
            log.info(f"可用现金 {remaining_cash:.2f} 不足最小交易额 {g.min_money:.2f}，停止买入")
            break

        remaining_to_buy = len(etfs_to_buy) - i
        target_value_for_this_etf = remaining_cash // remaining_to_buy

        # 最后一笔可使用剩余全部现金，但确保不小于最小交易额
        if target_value_for_this_etf < g.min_money and remaining_cash >= g.min_money:
            target_value_for_this_etf = remaining_cash

        log.info(f"为 {etf} 分配目标金额: {target_value_for_this_etf:.2f} 元 (剩余现金 {remaining_cash:.2f}, 待买数量 {remaining_to_buy})")

        success = smart_order_target_value(etf, target_value_for_this_etf, context)
        if success:
            log.info(f"✅ ETF {etf} 下单成功")
        else:
            log.info(f"❌ ETF {etf} 下单失败")

    log.info("========== 买入操作完成 ==========")


def check_intraday_trend(security, context):
    """
    判断ETF盘中短期趋势（原版趋势买入用，当前默认关闭）
    基于最近N分钟分钟线收盘价的线性回归斜率（归一化处理）
    返回True表示上涨趋势，False表示下跌趋势
    """
    try:
        minute_data = get_price(
            security,
            end_date=context.current_dt,
            count=g.trend_lookback_minutes,
            frequency='1m',
            fields=['close'],
            skip_paused=False,
            fq='pre'
        )
        if minute_data is None or minute_data.empty:
            log.info(f"【趋势判断】{security} 无分钟数据，默认上涨趋势")
            return True

        closes = minute_data['close'].values
        # 过滤掉价格为0的无效数据（停牌时段）
        closes = closes[closes > 0]
        if len(closes) < 5:
            log.info(f"【趋势判断】{security} 有效分钟数据不足({len(closes)}根)，默认没有上涨趋势")
            return False

        # 线性回归斜率判断趋势方向
        x = np.arange(len(closes))
        slope = np.polyfit(x, closes, 1)[0]

        # 斜率归一化：转为每分钟涨跌幅(%)，消除价格量纲影响，便于跨标的比较
        mean_price = closes.mean()
        slope_pct = slope / mean_price * 100 if mean_price > 0 else 0

        # 归一化斜率 > 阈值 才判定为上涨趋势
        is_uptrend = slope_pct > g.trend_slope_threshold
        trend_desc = "上涨" if is_uptrend else "下跌"
        log.info(f"【趋势判断】{security} 最近{len(closes)}分钟归一化斜率={slope_pct:.6f}%/min (阈值{g.trend_slope_threshold})，判定为{trend_desc}趋势")
        return is_uptrend
    except Exception as e:
        log.info(f"【趋势判断】{security} 异常: {e}，默认上涨趋势")
        return True


def execute_buy_with_trend(context, force=False):
    """
    带趋势判断的买入执行函数（原版趋势买入用，当前默认关闭）
    force=False: 仅买入上涨趋势的ETF，下跌趋势的保留在待买列表
    force=True:  强制买入所有待买ETF（用于14:55）
    """
    if not g.pending_buy_etfs:
        return

    # 过滤掉已持仓的ETF
    current_positions = set(context.portfolio.positions.keys())
    g.pending_buy_etfs = [etf for etf in g.pending_buy_etfs if etf not in current_positions]

    if not g.pending_buy_etfs:
        return

    current_time = context.current_dt.strftime('%H:%M')
    mode_desc = "强制买入" if force else "趋势判断"
    log.info(f"========== 买入操作开始（{mode_desc} {current_time}）==========")

    # 区分：本次买入的ETF 和 仍待等待的ETF
    etfs_to_buy_now = []
    still_pending = []

    for etf in g.pending_buy_etfs:
        etf_name = get_security_name(etf)
        if force:
            etfs_to_buy_now.append(etf)
            log.info(f"⏰ {current_time} 强制买入 {etf} {etf_name}")
        else:
            is_uptrend = check_intraday_trend(etf, context)
            if is_uptrend:
                etfs_to_buy_now.append(etf)
                log.info(f"📈 {current_time} {etf} {etf_name} 趋势上涨，立即买入")
            else:
                still_pending.append(etf)
                log.info(f"📉 {current_time} {etf} {etf_name} 趋势下跌，等待下次判断")

    # 动态分配资金：本次买入 + 仍待等待 的ETF均分可用现金
    total_count = len(etfs_to_buy_now) + len(still_pending)
    for i, etf in enumerate(etfs_to_buy_now):
        remaining_cash = context.portfolio.available_cash
        if remaining_cash < g.min_money:
            log.info(f"可用现金 {remaining_cash:.2f} 不足最小交易额 {g.min_money:.2f}，停止买入")
            break

        remaining_to_buy = total_count - i
        target_value_for_this_etf = remaining_cash // remaining_to_buy

        # 最后一笔可使用剩余全部现金，但确保不小于最小交易额
        if target_value_for_this_etf < g.min_money and remaining_cash >= g.min_money:
            target_value_for_this_etf = remaining_cash
        max_position_value = context.portfolio.total_value * g.max_position_ratio  # 每只仓位上限
        target_value_for_this_etf = min(target_value_for_this_etf, max_position_value)

        etf_name = get_security_name(etf)
        log.info(f"为 {etf} {etf_name} 分配目标金额: {target_value_for_this_etf:.2f} 元 (剩余现金 {remaining_cash:.2f}, 总待买 {remaining_to_buy})")

        success = smart_order_target_value(etf, target_value_for_this_etf, context)
        if success:
            log.info(f"✅ ETF {etf} 下单成功")
        else:
            log.info(f"❌ ETF {etf} 下单失败")

    g.pending_buy_etfs = still_pending

    if still_pending:
        log.info(f"⏳ 仍待趋势确认的ETF: {still_pending}")
    else:
        log.info("✅ 所有待买ETF已处理完毕")
    log.info(f"========== 买入操作完成（{mode_desc}）==========")


def check_pending_buys_trend(context):
    """10:00/10:30/11:00/11:28/13:05/13:30/14:10/14:30 趋势复检（原版趋势买入用，当前默认关闭）：对待买ETF重新判断趋势"""
    if not g.pending_buy_etfs:
        return
    log.info("★" * 80)
    log.info("▶️ 【趋势复检】检查待买ETF趋势...")
    execute_buy_with_trend(context, force=False)
    if g.pending_buy_etfs:
        log.info(f"⏳ 仍在等待的ETF: {g.pending_buy_etfs}")
    log.info("⏸️ 【趋势复检】执行完毕！")


def gugu_angle(closes, n):
    """咕咕嘎嘎均线角度斜率（30分钟K线版）
    公式：MA_n → LN(MA_n / REF(MA_n,1)) → ATAN(×100) → 两日平滑，单位：度°
    参考：research/斜率研究/咕咕嘎嘎斜率公式.md（45° ≈ 每根K线涨1%）
    数据要求：len(closes) >= n + 3
    """
    if closes is None or len(closes) < n + 3:
        return None
    vals = []
    for end in (len(closes), len(closes) - 1):  # 当前 + 前一根（两日平滑）
        ma_now = float(np.mean(closes[end - n:end]))
        ma_prev = float(np.mean(closes[end - n - 1:end - 1]))
        k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        vals.append(math.atan(k * 100) * 57.2958)
    return (vals[0] + vals[1]) / 2.0


def check_slope_buy_signal(etf, context):
    """30分钟K线斜率乖离买入信号（本版核心）：
    1. A20 = 20根30分钟K线角度，A80 = 80根30分钟K线角度（咕咕嘎嘎公式，度°）
    2. 乖离率 = A20 - A80 ≤ -g.slope_bias_threshold（短斜率显著低于中期 = 回调充分/超卖）
    3. A20 从极小值开始抬高：前一根A20是最近g.slope_bottom_lookback根中的极小值，且当前A20 > 前一根A20（见底回升）
    4. 过高乖离禁止买入：A20-A80（过热乖离率）> g.slope_overbought_threshold → 禁止买入，看别的
    5. 摆幅超跌买入（路径2，与3见底回升互为替代）：近g.slope_swing_lookback根最大A20（上个极大值）− 当前A20 ≥ g.slope_swing_threshold，且当前A20是近g.slope_bottom_lookback根极小值（无需等抬高，跌到极值即买）
    """
    try:
        etf_name = get_security_name(etf)
        need = max(g.slope_a60_window, g.slope_swing_lookback) + g.slope_bottom_lookback + 20  # 需包含A80(80+3根)与摆幅窗口(60根)所需历史
        minute_data = get_price(
            etf,
            end_date=context.current_dt,
            count=need,
            frequency='30m',
            fields=['close'],
            skip_paused=False,
            fq='pre'
        )
        if minute_data is None or minute_data.empty:
            log.info(f"【斜率乖离】{etf} {etf_name} 无30分钟K线数据，跳过")
            return False
        closes = minute_data['close'].values
        closes = closes[closes > 0]
        if len(closes) < max(g.slope_a60_window, g.slope_swing_lookback) + 3:
            log.info(f"【斜率乖离】{etf} {etf_name} 30分钟K线不足({len(closes)}根)，跳过")
            return False

        a5_now = gugu_angle(closes, g.slope_a5_window)
        a60_now = gugu_angle(closes, g.slope_a60_window)
        if a5_now is None or a60_now is None:
            return False
        bias = a5_now - a60_now

        # 过热乖离率检查：A20-A80 > 阈值 → 禁止买入（看别的）
        ob_value = bias
        overheated = ob_value > g.slope_overbought_threshold

        # A20 见底回升检测：滚动计算最近 bottom_lookback 根（不含当前）的 A20
        n = g.slope_bottom_lookback
        hist = []
        for end in range(len(closes) - n - 1, len(closes) - 1):
            a = gugu_angle(closes[:end + 1], g.slope_a5_window)
            if a is None:
                return False
            hist.append(a)
        a5_prev = hist[-1]
        if len(hist) >= 2 and a5_prev > min(hist[:-1]):
            bottom_ok = False
        else:
            bottom_ok = True
        rising = a5_now > a5_prev

        # 摆幅超跌买入（路径2）：上个极大值(近swing_lookback根最大A20) → 当前极小值 摆幅≥阈值，
        # 且当前A20是近bottom_lookback根极小值（无需等极值抬高，跌到极值即买）
        swing_drop = 0.0
        swing_buy = False
        if len(closes) >= g.slope_swing_lookback + g.slope_a5_window + 3:
            swing_hist = []
            for end in range(len(closes) - g.slope_swing_lookback, len(closes)):
                a = gugu_angle(closes[:end + 1], g.slope_a5_window)
                if a is None:
                    swing_hist = None
                    break
                swing_hist.append(a)
            if swing_hist is not None:
                swing_high = max(swing_hist[:-1])
                swing_drop = swing_high - a5_now
                cur_min = min(swing_hist[-g.slope_bottom_lookback:])
                swing_buy = (swing_drop >= g.slope_swing_threshold) and (a5_now <= cur_min + 1e-9)

        log.info(
            f"【斜率乖离】{etf} {etf_name} A20={a5_now:.2f}° A80={a60_now:.2f}° "
            f"乖离={bias:.2f}°(需≤-{g.slope_bias_threshold}°) "
            f"过热乖离率A20-A80={ob_value:.2f}°(上限{g.slope_overbought_threshold}) "
            f"前一根A20={a5_prev:.2f}° "
            f"见底={'✅' if bottom_ok else '❌'} 回升={'✅' if rising else '❌'} 过热={'❌' if overheated else '✅'} "
            f"摆幅超跌={'✅' if swing_buy else '❌'}({swing_drop:.1f}°/需≥{g.slope_swing_threshold}°)"
        )
        if bias > -g.slope_bias_threshold:
            return False
        if overheated:
            log.info(f"⛔ {etf} {etf_name} 过热乖离率(A20-A80={ob_value:.2f}°>{g.slope_overbought_threshold}°)，禁止买入，看别的")
            return False
        if swing_buy:
            return True
        if not bottom_ok:
            return False
        if not rising:
            return False
        return True
    except Exception as e:
        log.debug(f"【斜率乖离】{etf} 计算异常: {e}")
        return False


def get_m30_closes(etf, context, need=90):
    """获取ETF的30分钟K线收盘价（过滤无效值），供过热买卖规则共用"""
    try:
        minute_data = get_price(
            etf,
            end_date=context.current_dt,
            count=need,
            frequency='30m',
            fields=['close'],
            skip_paused=False,
            fq='pre'
        )
        if minute_data is None or minute_data.empty:
            return None
        closes = minute_data['close'].values
        closes = closes[closes > 0]
        if len(closes) < g.slope_a60_window + 3:
            return None
        return closes
    except Exception:
        return None


def is_overbought(etf, context):
    """过热乖离率检查（禁止买入用）：A20 - A80 > g.slope_overbought_threshold → 过热，不买看别的"""
    closes = get_m30_closes(etf, context)
    if closes is None:
        return False
    a5 = gugu_angle(closes, g.slope_a5_window)
    a60 = gugu_angle(closes, g.slope_a60_window)
    if a5 is None or a60 is None:
        return False
    return (a5 - a60) > g.slope_overbought_threshold


def check_overbought_peak(etf, context):
    """持仓止盈卖出信号（两条路径任一触发即可）：
    路径1: A20-A80 > 阈值 且 A20 见顶回落（前一根A20是近N根极大值，当前A20下降）
    路径2: 摆幅超涨：当前A20 − 上个极小值(近swing_lookback根最小A20) ≥ swing_threshold，且当前A20是近N根极大值"""
    try:
        etf_name = get_security_name(etf)
        need = max(g.slope_a60_window, g.slope_swing_lookback) + g.slope_overbought_lookback + 10
        minute_data = get_price(
            etf,
            end_date=context.current_dt,
            count=need,
            frequency='30m',
            fields=['close'],
            skip_paused=False,
            fq='pre'
        )
        if minute_data is None or minute_data.empty:
            return False
        closes = minute_data['close'].values
        closes = closes[closes > 0]
        if len(closes) < max(g.slope_a60_window, g.slope_swing_lookback) + 3:
            return False
        a5_now = gugu_angle(closes, g.slope_a5_window)
        a60_now = gugu_angle(closes, g.slope_a60_window)
        if a5_now is None or a60_now is None:
            return False
        ob_value = a5_now - a60_now
        # A20 见顶回落检测（路径1用）：滚动计算最近 lookback 根（不含当前）的 A20
        n = g.slope_overbought_lookback
        hist = []
        for end in range(len(closes) - n - 1, len(closes) - 1):
            a = gugu_angle(closes[:end + 1], g.slope_a5_window)
            if a is None:
                return False
            hist.append(a)
        a5_prev = hist[-1]
        if len(hist) >= 2 and a5_prev < max(hist[:-1]):
            peak_ok = False
        else:
            peak_ok = True
        falling = a5_now < a5_prev
        # 摆幅超涨卖出（路径2）：当前A5 − 上个极小值(近swing_lookback根最小A5) ≥ 阈值
        swing_rise = 0.0
        swing_sell = False
        if len(closes) >= g.slope_swing_lookback + g.slope_a5_window + 3:
            swing_hist = []
            for end in range(len(closes) - g.slope_swing_lookback, len(closes)):
                a = gugu_angle(closes[:end + 1], g.slope_a5_window)
                if a is None:
                    swing_hist = None
                    break
                swing_hist.append(a)
            if swing_hist is not None:
                swing_low = min(swing_hist[:-1])
                swing_rise = a5_now - swing_low
                cur_max = max(swing_hist[-g.slope_overbought_lookback:])
                swing_sell = (swing_rise >= g.slope_swing_threshold) and (a5_now >= cur_max - 1e-9)
        log.info(
            f"🌡️【止盈卖出】{etf} {etf_name} A20-A80={ob_value:.2f}°(上限{g.slope_overbought_threshold}°) "
            f"A20当前={a5_now:.2f}° 前一根={a5_prev:.2f}° 见顶={'✅' if peak_ok else '❌'} 回落={'✅' if falling else '❌'} "
            f"摆幅超涨={'✅' if swing_sell else '❌'}({swing_rise:.1f}°/需≥{g.slope_swing_threshold}°)"
        )
        if swing_sell:
            return True
        if ob_value <= g.slope_overbought_threshold:
            return False
        return peak_ok and falling
    except Exception as e:
        log.debug(f"【止盈卖出】{etf} 计算异常: {e}")
        return False


def check_slope_buy_routine(context):
    """10:00/10:30/11:00/11:28/13:05/13:30/14:10/14:30 检查点（本版核心）：
    1. 先扫持仓止盈（g.enable_take_profit=False时跳过）：过热见顶回落 / 摆幅超涨 → 止盈卖出（跟着检查点走，不只在13:05）
    2. 再遍历待买列表（按动量得分降序），有ETF触发信号时直接买入（不换仓，不动旧持仓；持仓满则跳过，跌出池子的持仓由13:05卖出腾名额）；
    若 g.use_30m_slope_buy=False 且启用原版趋势买入，则回退原版趋势复检
    """
    if not g.use_30m_slope_buy:
        if g.use_intraday_trend_buy:
            check_pending_buys_trend(context)
        return
    # ===== 止盈检查（每个检查点先止盈再买）：过热见顶回落 / 摆幅超涨 → 止盈卖出（g.enable_take_profit=False 关闭；13:05 execute_sell_trades 亦止盈，已卖出的持仓这里 total_amount=0 自动跳过，幂等） =====
    if getattr(g, 'enable_take_profit', False):
        for security in list(context.portfolio.positions.keys()):
            position = context.portfolio.positions[security]
            if position.total_amount <= 0:
                continue
            if check_overbought_peak(security, context):
                security_name = get_security_name(security)
                log.info(f"🌡️ {security} {security_name} 止盈卖出信号触发（过热见顶回落 或 摆幅超涨），止盈卖出（即使仍在目标列表也卖）")
                if smart_order_target_value(security, 0, context):
                    g.take_profit_today = True  # 止盈画图标志：今天发生过止盈，15:10画图跳变
    if not g.pending_buy_etfs:
        return
    log.info("★" * 80)
    log.info("▶️ 【斜率乖离复检】检查30分钟K线斜率乖离买入信号...")
    # 剔除已持仓
    current_positions = set(context.portfolio.positions.keys())
    g.pending_buy_etfs = [etf for etf in g.pending_buy_etfs if etf not in current_positions]
    if not g.pending_buy_etfs:
        log.info("⏸️ 【斜率乖离复检】待买ETF均已持仓，无需买入")
        return
    bought_count = 0
    for etf in list(g.pending_buy_etfs):
        etf_name = get_security_name(etf)
        if not check_slope_buy_signal(etf, context):
            continue
        # ===== 触发买入信号：买入不换仓（不动旧持仓） =====
        # 旧持仓只要还在池子里就继续持有；跌出池子（不在最终目标列表）的持仓由13:05卖出腾出名额
        current_positions = set(context.portfolio.positions.keys())
        if len(current_positions) >= g.holdings_num:
            log.info(f"持仓已达{len(current_positions)}只（≥目标{g.holdings_num}），本次跳过买入（不换仓；跌出池子的持仓13:05自动卖出腾名额）")
            continue
        remaining_cash = context.portfolio.available_cash
        if remaining_cash < g.min_money:
            log.info(f"可用现金 {remaining_cash:.2f} 不足最小交易额 {g.min_money:.2f}，停止买入")
            break
        # 双持仓等权：每只最多半仓，剩余现金不足半仓则用剩余现金
        max_position_value = context.portfolio.total_value * g.max_position_ratio  # 每只仓位上限（半仓）
        target_value = min(remaining_cash, max_position_value)
        if target_value < g.min_money:
            log.info(f"可用资金 {target_value:.2f} 不足最小交易额 {g.min_money:.2f}，停止买入")
            break
        log.info(f"📈 {etf} {etf_name} 触发30分钟K线斜率乖离买入信号，分配 {target_value:.2f} 元（仓位上限{max_position_value:.2f}）")
        success = smart_order_target_value(etf, target_value, context)
        if success:
            log.info(f"✅ ETF {etf} 下单成功")
            g.pending_buy_etfs.remove(etf)
            bought_count += 1
            # 每次检查点只买动量最强的一只触发者：避免多只同时触发时，
            # 下一轮循环把刚买入的ETF当"旧持仓"换仓卖掉（买→卖→买打架）
            break
        else:
            log.info(f"❌ ETF {etf} 下单失败")
    log.info("⏸️ 【斜率乖离复检】执行完毕！")


def force_buy_pending(context):
    """14:55 兜底买入：
    新逻辑：未买到则按动量得分买入监控池最强且未持仓的一只
    原版逻辑（g.use_intraday_trend_buy=True时）：14:55强制买入所有待买ETF（无论趋势）
    """
    if g.use_intraday_trend_buy:
        # ==================== 原版强制买入（开关启用时） ====================
        if not g.pending_buy_etfs:
            return
        log.info("★" * 80)
        log.info("▶️ 【14:55强制买入】强制买入所有待买ETF...")
        execute_buy_with_trend(context, force=True)
        log.info("⏸️ 【14:55强制买入】执行完毕！")
        return
    # ==================== 新逻辑：14:55 兜底买入 ====================
    if not g.pending_buy_etfs:
        return
    log.info("★" * 80)
    log.info("▶️ 【14:55兜底买入】...")
    current_positions = set(context.portfolio.positions.keys())
    g.pending_buy_etfs = [etf for etf in g.pending_buy_etfs if etf not in current_positions]
    if not g.pending_buy_etfs:
        log.info("所有待买ETF均已持仓，无需兜底买入")
        log.info("⏸️ 【14:55兜底买入】执行完毕！")
        return
    # 兜底买入：按动量得分降序循环买（双持仓等权下把剩余名额补齐），过热的跳过（A20-A80>阈值禁止买入，看别的）
    current_positions = set(context.portfolio.positions.keys())
    bought_any = False
    for etf in list(g.pending_buy_etfs):
        if len(current_positions) >= g.holdings_num:
            log.info(f"持仓已达{len(current_positions)}只（≥目标{g.holdings_num}），停止兜底买入（不换仓；跌出池子的持仓13:05自动卖出腾名额）")
            break
        if getattr(g, 'enable_overbought_filter', True) and is_overbought(etf, context):
            cand_name = get_security_name(etf)
            log.info(f"⛔ {etf} {cand_name} 过热乖离率(A20-A80>{g.slope_overbought_threshold}°)，兜底跳过，看别的")
            continue
        remaining_cash = context.portfolio.available_cash
        if remaining_cash < g.min_money:
            log.info(f"可用现金 {remaining_cash:.2f} 不足最小交易额 {g.min_money:.2f}，停止兜底买入")
            break
        max_position_value = context.portfolio.total_value * g.max_position_ratio  # 每只仓位上限（半仓）
        target_value = min(remaining_cash, max_position_value)
        if target_value < g.min_money:
            log.info(f"仓位上限内可用资金 {target_value:.2f} 不足最小交易额，停止兜底买入")
            break
        etf_name = get_security_name(etf)
        log.info(f"⏰ 14:55 兜底买入 {etf} {etf_name}（仓位上限{max_position_value:.2f}）")
        success = smart_order_target_value(etf, target_value, context)
        if success:
            log.info(f"✅ ETF {etf} 兜底买入成功")
            g.pending_buy_etfs.remove(etf)
            current_positions.add(etf)
            bought_any = True
        else:
            log.info(f"❌ ETF {etf} 兜底买入失败")
    if not bought_any and g.pending_buy_etfs:
        log.info("监控池待买全部过热乖离率超标，跳过14:55兜底买入")
    log.info("⏸️ 【14:55兜底买入】执行完毕！")


def is_temporarily_suspended(security, context, minute_count=10):
    """
    判断ETF是否盘中临时停牌
    通过检查最近N分钟是否有成交来判断，若无成交则视为临时停牌
    """
    try:
        # 获取最近N分钟的分钟线数据
        minute_data = get_price(
            security,
            end_date=context.current_dt,
            count=minute_count,
            frequency='1m',
            fields=['volume'],
            skip_paused=False,
            fq='pre'
        )
        # 无数据或数据为空，视为停牌
        if minute_data is None or minute_data.empty:
            return True
        # 最近N分钟成交量都为0，视为临时停牌
        if (minute_data['volume'] == 0).all():
            return True
        return False
    except Exception as e:
        log.debug(f"临时停牌检测异常 {security}: {e}")
        return False  # 异常时默认认为正常，避免误判


def smart_order_target_value(security, target_value, context):
    """
    智能下单：根据目标市值调整持仓，处理停牌、涨跌停、最小交易金额、T+1
    """
    data = get_current_data()
    name = get_security_name(security)
    # ========== 1. 全天停牌检测 ==========
    if data[security].paused:
        log.info(f"{security} {name} 全天停牌，跳过交易")
        return False
    # ========== 2. 盘中临时停牌检测 ==========
    if is_temporarily_suspended(security, context):
        log.info(f"{security} {name} 盘中临时停牌，跳过交易")
        return False
    price = data[security].last_price
    if price == 0:
        log.info(f"{security} {name} 当前价格为0，跳过交易")
        return False
    # ========== 3. 买入时使用预估成交价（包含佣金+滑点）计算股数 ==========
    if target_value > 0:
        buy_commission_rate = 0.0001   # 买入佣金
        slippage_rate = 0.0001         # 滑点
        estimated_price = price * (1 + buy_commission_rate + slippage_rate)
        target_amount = int(target_value / estimated_price)
        target_amount = (target_amount // 100) * 100
        if target_amount <= 0:
            target_amount = 100
        # 二次校验：用实时可用现金和当前价格严格限制（兜底）
        max_shares = int(context.portfolio.available_cash / price)
        max_shares = (max_shares // 100) * 100
        if max_shares < target_amount:
            target_amount = max_shares
        if target_amount <= 0:
            log.info(f"{security} {name}: 现金不足买100股，跳过")
            return False
    else:
        target_amount = 0
    cur_pos = context.portfolio.positions.get(security, None)
    cur_amount = cur_pos.total_amount if cur_pos else 0
    diff = target_amount - cur_amount
    # ========== 4. 涨跌停检测（统一：涨停跌停都不交易） ==========
    if data[security].last_price >= data[security].high_limit:
        log.info(f"{security} {name} 当前涨停，跳过交易")
        return False
    if data[security].last_price <= data[security].low_limit:
        log.info(f"{security} {name} 当前跌停，跳过交易")
        return False
    trade_val = abs(diff) * price
    if 0 < trade_val < g.min_money:
        log.info(f"{security} {name} 交易金额{trade_val:.2f} < {g.min_money}，跳过")
        return False
    # ========== 5. T+1检查（仅卖出时） ==========
    if diff < 0:
        closeable = cur_pos.closeable_amount if cur_pos else 0
        if closeable == 0:
            log.info(f"{security} {name} 当天买入不可卖出(T+1)")
            return False
        diff = -min(abs(diff), closeable)
    # ========== 6. 执行下单 ==========
    if diff != 0:
        order_result = order(security, diff)
        if order_result:
            if diff > 0:
                log.info(f"📥 买入 {security} {name} 数量{abs(diff)} 价格{price:.3f} (预估含成本价: {estimated_price:.3f})")
            else:
                log.info(f"📤 卖出 {security} {name} 数量{abs(diff)} 价格{price:.3f}")
            return True
        else:
            log.warning(f"下单失败: {security} {name}，数量{diff}")
            return False
    return False


def minute_level_stop_loss(context):
    if not g.use_fixed_stop_loss:
        return
    current_time = context.current_dt.strftime('%H:%M')
    if not (('09:40' < current_time < '10:29') or ('10:40' < current_time < '11:30') or ('13:00' < current_time < '14:57')):
        return
    current_data = get_current_data()
    for security in list(context.portfolio.positions.keys()):
        position = context.portfolio.positions[security]
        if position.total_amount <= 0 or position.closeable_amount <= 0:
            continue
        current_price = current_data[security].last_price
        if current_price <= 0:
            continue
        cost_price = position.avg_cost
        if cost_price <= 0:
            continue
        if current_price <= cost_price * g.fixedStopLossThreshold:
            security_name = get_security_name(security)
            loss_percent = (current_price / cost_price - 1) * 100
            log.info(f"🚨 【分钟级固定止损】{security} {security_name} 触发止损，亏损: {loss_percent:.2f}%")
            smart_order_target_value(security, 0, context)


def get_security_name(security):
    try:
        if hasattr(g, 'etf_names_dict') and security in g.etf_names_dict:
            return g.etf_names_dict[security]
        return get_security_info(security).display_name
    except Exception:
        return "未知名称"


def check_defensive_etf_available(context):
    current_data = get_current_data()
    defensive_etf = g.defensive_etf
    if current_data[defensive_etf].paused:
        log.info(f"防御性ETF {defensive_etf} 今日停牌")
        return False
    if current_data[defensive_etf].last_price >= current_data[defensive_etf].high_limit:
        log.info(f"防御性ETF {defensive_etf} 当前涨停")
        return False
    if current_data[defensive_etf].last_price <= current_data[defensive_etf].low_limit:
        log.info(f"防御性ETF {defensive_etf} 当前跌停")
        return False
    return True


def trade(context):
    pass


# ============================================================
# 日内择时卖出 - 核心函数
# ============================================================

def capture_morning_prices(context, window_tag):
    indices = ['000852.XSHG', '000905.XSHG']
    for idx in indices:
        try:
            if g.intraday_morning_price_snapshots[idx]['open'] is None:
                open_price = attribute_history(idx, 1, '1d', ['open'], skip_paused=True)['open'][0]
                g.intraday_morning_price_snapshots[idx]['open'] = open_price
            current_price = get_current_data()[idx].last_price
            if current_price and current_price > 0:
                g.intraday_morning_price_snapshots[idx][window_tag] = current_price
        except Exception as e:
            log.warn(f"早盘价格采集失败 [{idx}]: {e}")


def compute_intraday_momentum_signal(context):
    index_config = [
        ('000852.XSHG', g.intraday_index_weight_csi1000),
        ('000905.XSHG', g.intraday_index_weight_csi500),
    ]
    window_config = [
        ('0945', g.intraday_window_w_15m),
        ('1000', g.intraday_window_w_30m),
        ('1030', g.intraday_window_w_60m),
    ]

    total_score = 0.0
    all_signals = []

    for idx_code, idx_w in index_config:
        snap = g.intraday_morning_price_snapshots.get(idx_code, {})
        open_p = snap.get('open')

        if open_p is None or open_p == 0:
            continue

        for tag, win_w in window_config:
            cut_p = snap.get(tag)
            if cut_p is None or cut_p == 0:
                available = [snap.get(t) for t in ['1030', '1000', '0945']
                             if snap.get(t) is not None and snap.get(t) > 0]
                if not available:
                    continue
                cut_p = available[0]

            factor = cut_p / open_p - 1.0
            weighted_factor = idx_w * win_w * factor
            total_score += weighted_factor
            all_signals.append(factor)

    if all_signals:
        pos_count = sum(1 for s in all_signals if s > 0)
        neg_count = sum(1 for s in all_signals if s < 0)
        total = len(all_signals)
        confidence = max(pos_count, neg_count) / total if total > 0 else 0.5
    else:
        confidence = 0.5

    signal_label = classify_momentum_signal(total_score, confidence)

    return total_score, confidence, signal_label


def classify_momentum_signal(score, confidence):
    if confidence < g.intraday_signal_confidence_min:
        return 'neutral'

    if score >= g.intraday_signal_thr_positive:
        return 'strong_positive'
    elif score >= g.intraday_signal_thr_neutral:
        return 'weak_positive'
    elif score <= g.intraday_signal_thr_negative:
        return 'strong_negative'
    elif score <= -g.intraday_signal_thr_neutral:
        return 'weak_negative'
    else:
        return 'neutral'


def detect_market_regime(context):
    above_ma = 0
    below_ma = 0

    regime_indices = ['000300.XSHG', '399101.XSHE', '399006.XSHE', '000510.XSHG']

    for idx in regime_indices:
        try:
            df = attribute_history(idx, g.intraday_trend_ma_days + 1, '1d', ['close'], skip_paused=True)
            if df is None or len(df) < g.intraday_trend_ma_days:
                continue

            close = df['close'].iloc[-1]
            ma20 = df['close'].iloc[-g.intraday_trend_ma_days:].mean()

            if close > ma20:
                above_ma += 1
            else:
                below_ma += 1
        except:
            continue

    is_choppy = detect_choppy_market(context)
    is_high_vol = detect_high_volatility(context)

    if is_high_vol:
        regime = 'EXTREME_VOL'
    elif is_choppy:
        regime = 'CHOPPY'
    elif above_ma >= 3:
        regime = 'TRENDING_UP'
    elif below_ma >= 3:
        regime = 'TRENDING_DOWN'
    else:
        regime = 'CHOPPY'

    return regime


def detect_choppy_market(context):
    all_choppy = True
    checked = 0

    regime_indices = ['000300.XSHG', '399101.XSHE', '399006.XSHE', '000510.XSHG']

    for idx in regime_indices:
        try:
            df = attribute_history(idx, 11, '1d', ['close'], skip_paused=True)
            if df is None or len(df) < 11:
                continue
            checked += 1
            ret_10d = df['close'].iloc[-1] / df['close'].iloc[-11] - 1.0
            if abs(ret_10d) >= g.intraday_choppy_thr:
                all_choppy = False
                break
        except:
            continue

    return all_choppy and checked >= 3


def detect_high_volatility(context):
    if not g.intraday_vol_history or len(g.intraday_vol_history) < g.intraday_vol_lookback:
        return False

    current_vol = g.intraday_vol_ema
    if current_vol <= 0:
        return False

    count_below = sum(1 for v in g.intraday_vol_history if v < current_vol)
    percentile = count_below / len(g.intraday_vol_history) * 100

    return percentile >= g.intraday_vol_pct_high


def update_volatility_state(context):
    try:
        df = attribute_history('000852.XSHG', g.intraday_vol_lookback + 1,
                               '1d', ['close'], skip_paused=True)
        if df is None or len(df) < g.intraday_vol_lookback:
            return

        closes = df['close'].values
        log_rets = np.diff(np.log(closes))
        current_vol = np.std(log_rets) * np.sqrt(252)

        if g.intraday_vol_ema == 0:
            g.intraday_vol_ema = current_vol
        else:
            g.intraday_vol_ema = g.intraday_vol_ema_alpha * current_vol + (1 - g.intraday_vol_ema_alpha) * g.intraday_vol_ema

        g.intraday_vol_history.append(current_vol)
        if len(g.intraday_vol_history) > 252:
            g.intraday_vol_history = g.intraday_vol_history[-252:]

    except Exception as e:
        log.warn(f"波动率更新失败: {e}")


def get_regime_signal_adjustment(regime):
    adjustments = {
        'TRENDING_UP':    (1.0,  0.000),
        'TRENDING_DOWN':  (0.6,  0.001),
        'CHOPPY':         (0.3,  0.002),
        'EXTREME_VOL':    (0.0,  0.000),
    }
    return adjustments.get(regime, (0.5, 0.001))


def get_current_holding(context):
    for security, position in context.portfolio.positions.items():
        if position.total_amount > 0 and not security.startswith('511880'):
            return security
    return None


def get_position_today_return(etf_code, context):
    try:
        current_data = get_current_data()
        if etf_code in current_data:
            df = attribute_history(etf_code, 2, '1d', ['close'], skip_paused=True)
            if df is not None and len(df) >= 2:
                prev_close = df['close'].iloc[-2]
                current_price = current_data[etf_code].last_price
                if prev_close and prev_close > 0:
                    return current_price / prev_close - 1.0
            open_p = current_data[etf_code].day_open
            current_p = current_data[etf_code].last_price
            if open_p and open_p > 0 and current_p and current_p > 0:
                return current_p / open_p - 1.0
    except:
        pass
    return 0.0


def get_position_unrealized_pnl(etf_code, context):
    try:
        position = context.portfolio.positions.get(etf_code)
        if position is None or position.total_amount <= 0:
            return 0.0
        current_price = get_current_data()[etf_code].last_price
        if current_price and current_price > 0 and position.avg_cost > 0:
            return current_price / position.avg_cost - 1.0
    except:
        pass
    return 0.0


def can_use_intraday_timing(context):
    if not g.enable_intraday_timing:
        return False

    if g.intraday_timing_disabled_until is not None:
        if context.current_dt.date() <= g.intraday_timing_disabled_until:
            return False
        else:
            g.intraday_timing_disabled_until = None

    if g.intraday_timing_today_executed:
        return False

    if g.intraday_timing_today_sell_count >= 1:
        return False

    return True


def make_sell_decision(context):
    current_holding = get_current_holding(context)
    if current_holding is None:
        return 'hold', '无持仓', 0

    composite_score, confidence, signal_label = compute_intraday_momentum_signal(context)

    regime = detect_market_regime(context)
    sig_multiplier, thr_offset = get_regime_signal_adjustment(regime)

    if sig_multiplier == 0:
        return 'sell_at_normal', '高波动市禁用择时', 0

    adjusted_signal = composite_score * sig_multiplier

    pos_return = get_position_today_return(current_holding, context)
    pos_unrealized = get_position_unrealized_pnl(current_holding, context)

    current_time = context.current_dt.strftime('%H:%M')
    log.info(
        f"[{current_time} 择时检查] "
        f"持仓={current_holding} "
        f"当日涨跌={pos_return:.3%} "
        f"未实现盈亏={pos_unrealized:.3%} "
        f"复合信号={composite_score:.4f} (调整后={adjusted_signal:.4f}) "
        f"信号标签={signal_label} "
        f"置信度={confidence:.0%} "
        f"市场状态={regime}"
    )

    if adjusted_signal < g.intraday_crash_thr:
        return 'sell_now', f'大盘暴跌保护触发 (信号={adjusted_signal:.3%})', 10

    if pos_return is not None and pos_return < g.intraday_position_loss_deep:
        if signal_label in ('strong_negative', 'weak_negative'):
            return 'sell_now', f'持仓深度亏损且大盘同步走弱 (持仓={pos_return:.3%})', 9

    if pos_unrealized > 0.05:
        if signal_label == 'strong_positive':
            return 'hold_till_close', '大幅盈利+强正向动量，让利润奔跑', 0
        elif signal_label == 'weak_positive':
            return 'hold', '盈利+弱正向，继续观察', 1
        elif signal_label == 'neutral':
            return 'sell_at_normal', '盈利+信号中性，正常调仓', 3
        elif signal_label in ('weak_negative', 'strong_negative'):
            return 'sell_now', '盈利+趋势转弱，锁定利润', 5

    elif pos_unrealized >= 0:
        if signal_label == 'strong_positive':
            return 'hold', '微利+强正向，给趋势空间', 1
        elif signal_label == 'weak_positive':
            return 'sell_at_normal', '微利+弱正向，正常调仓', 3
        elif signal_label == 'neutral':
            return 'sell_at_normal', '微利+中性，正常调仓', 4
        elif signal_label in ('weak_negative', 'strong_negative'):
            return 'sell_now', '微利+趋势转弱，提前退出', 6

    elif pos_unrealized > -0.03:
        if signal_label in ('strong_positive', 'weak_positive'):
            return 'sell_at_normal', '浅亏+正向动量，给修复机会', 4
        elif signal_label == 'neutral':
            return 'sell_now', '浅亏+中性，减仓观望', 5
        elif signal_label in ('weak_negative', 'strong_negative'):
            return 'sell_now', '浅亏+趋势恶化，降低风险', 7

    else:
        if signal_label == 'strong_positive':
            return 'sell_now', '深度亏损+强正向，观察片刻', 5
        elif signal_label == 'weak_positive':
            return 'sell_now', '深度亏损+弱正向，不足以修复', 6
        elif signal_label in ('neutral', 'weak_negative'):
            return 'sell_now', '深度亏损+趋势恶化，立即止损', 8
        else:
            return 'sell_now', '深度亏损+强负向，紧急止损', 10

    return 'sell_at_normal', '默认正常调仓', 2


def execute_intraday_sell(context, reason, urgency):
    current_holding = get_current_holding(context)
    if current_holding is None:
        return

    quantity = context.portfolio.positions[current_holding].total_amount
    if quantity <= 0:
        return

    try:
        current_price = get_current_data()[current_holding].last_price
    except:
        current_price = 0

    smart_order_target_value(current_holding, 0, context)

    log.info(
        f"[日内择时卖出] ETF={current_holding} "
        f"数量={quantity} "
        f"价格≈{current_price:.4f} "
        f"紧急度={urgency} "
        f"原因={reason}"
    )

    g.intraday_timing_today_executed = True
    g.intraday_timing_today_sell_count += 1
    g.intraday_timing_consecutive_days += 1

    if g.intraday_timing_consecutive_days >= g.intraday_max_consecutive_timing:
        g.intraday_timing_disabled_until = context.current_dt.date() + timedelta(days=1)
        log.warn(
            f"[风控] 日内择时已连续触发 {g.intraday_timing_consecutive_days} 天，"
            f"暂停至 {g.intraday_timing_disabled_until}"
        )


def intraday_timing_0945(context):
    if not g.enable_intraday_timing:
        return
    if g.intraday_timing_today_executed:
        return
    if not can_use_intraday_timing(context):
        return

    capture_morning_prices(context, '0945')

    action, reason, urgency = make_sell_decision(context)

    if action == 'sell_now' and urgency >= 9:
        execute_intraday_sell(context, reason, urgency)
        log.info(f"!!! [09:45 紧急卖出] {reason}")


def intraday_timing_1000(context):
    if not g.enable_intraday_timing:
        return
    if g.intraday_timing_today_executed:
        return
    if not can_use_intraday_timing(context):
        return

    capture_morning_prices(context, '1000')

    action, reason, urgency = make_sell_decision(context)

    if action == 'sell_now' and urgency >= 7:
        execute_intraday_sell(context, reason, urgency)
        log.info(f"!!! [10:00 紧急卖出] {reason}")


def intraday_timing_1030(context):
    if not g.enable_intraday_timing:
        return
    if g.intraday_timing_today_executed:
        return
    if not can_use_intraday_timing(context):
        return

    capture_morning_prices(context, '1030')

    action, reason, urgency = make_sell_decision(context)

    if action == 'sell_now' and urgency >= 5:
        execute_intraday_sell(context, reason, urgency)
        log.info(f"!!! [10:30 紧急卖出] {reason}")
