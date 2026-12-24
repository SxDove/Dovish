# ============================================================
# 策略名称：双翼凌霄 v5.0 — Ptrade版
# 架构：共享账户 + 虚拟50/50（七星宽基纯动量 + 五福7.0动态池）
# 七星1.72原汁原味：宽基池 + 盈利保护 + 纯动量排名（无Laplace/Gaussian）
# 五福7.0：全行业池 + 走弱期判断 + 正常/走弱双模式 + 拉普拉斯
# 共享：加价买入 + 0.995 + 邮件 + 保留资金
# ============================================================

import numpy as np
import math
import pandas as pd
from datetime import datetime, time

# ============================================================
# 一、全局共享参数
# ============================================================

# ★ 重启时手动设置初始持仓归属 ★
# 策略重启后，g.qx_owned / g.wf_owned 从空集开始
# 如果当前有持仓，在这里手动告诉策略它是谁的，避免误判"分道扬镳"
# 格式：'七星' / '五福' → ETF代码（如 '588080.SS'），空仓填 None
# 两个填同一个代码 = 全仓同一只, 各填不同 = 各自持有, 两个 None = 空仓
RESTART_OWNERSHIP = {
    '七星': '513040.SS',  # 例: '588080.SS',None
    '五福': '159985.SZ',  # 例: '159967.SZ'
}

# ============================================================
# 二、七星1.72 — 宽基池 · 纯动量 · 盈利保护（Ptrade适配版）
# ============================================================

def qx_initialize_params():
    """七星参数初始化（由主initialize调用，避免重复代码）"""
    # ================================================================
    # 一、七星ETF池 — 宽基+商品+海外+港股+风格，原版1.72大池风格
    # ================================================================
    g.qx_etf_pool = [
        # ---------- 大宗商品（6只）----------
        '518880.SS',  # 黄金ETF
        '159980.SZ',  # 有色ETF
        '159985.SZ',  # 豆粕ETF
        '501018.SS',  # 南方原油LOF
        '161226.SZ',  # 白银基金
        '159981.SZ',  # 能源化工ETF
        # ---------- 国际ETF（17只）----------
        '513100.SS',  # 纳指ETF
        '159509.SZ',  # 纳指科技ETF
        '513290.SS',  # 纳指生物ETF
        '513500.SS',  # 标普500ETF
        '159529.SZ',  # 标普消费ETF
        '513400.SS',  # 道琼斯ETF
        '513520.SS',  # 日经225ETF
        '513030.SS',  # 德国30ETF
        '513080.SS',  # 法国ETF
        '513310.SS',  # 中韩半导体ETF
        '513730.SS',  # 东南亚ETF
        '513850.SS',  # 美国50ETF
        '159502.SZ',  # 标普生物科技ETF
        '159518.SZ',  # 标普油气ETF
        '520830.SS',  # 沙特ETF
        '520870.SS',  # 巴西ETF
        # ---------- 香港ETF（7只）----------
        '159792.SZ',  # 港股互联ETF
        '513130.SS',  # 恒生科技ETF
        '513050.SS',  # 中概互联网ETF
        '159920.SZ',  # 恒生ETF
        '513690.SS',  # 港股通ETF
        '159196.SZ',  # 港股通信息技术ETF易方达（中证港股通信息技术综合指数，重仓联想/中芯/小米）
        # ---------- 宽基指数（9只）----------
        '510300.SS',  # 沪深300ETF
        '510500.SS',  # 中证500ETF
        '510050.SS',  # 上证50ETF
        '510210.SS',  # 上证综指ETF
        '159915.SZ',  # 创业板ETF
        '588080.SS',  # 科创50ETF
        '512100.SS',  # 中证1000ETF
        '563360.SS',  # A500ETF
        '563300.SS',  # 中证2000ETF
        # ---------- 风格ETF（4只）----------
        '512890.SS',  # 红利低波ETF
        '159967.SZ',  # 创业板成长ETF
        '512040.SS',  # 价值ETF
        '159201.SZ',  # 自由现金流ETF
        # ---------- 债券ETF（1只+2只备选）----------
        '511380.SS',  # 可转债ETF
        # '511010.SS',  # 国债ETF（备选，暂未启用）
        # '511220.SS',  # 城投债ETF（备选，暂未启用）
    ]

    # ---------- 精选池（手动添加，与主池合并去重后一起排名，正常期才合并）----------
    # 来源：七星1.72精华版18只精选池（2025+回测日志高贡献品种）
    g.qx_jingxuan_pool = [
        # ---- 商品 ----
        #'561910.SS',  # 电池ETF（2025 y25=+15645）
        # ---- AI / 半导体 ----
        #'512930.SS',  # AI人工智能
        #'588200.SS',  # 科创芯片
        #'512480.SS',  # 半导体
        #'588710.SS',  # 科创半导体设备
        # ---- 机器人 / 卫星 / 通信 ----
        #'562500.SS',  # 机器人华夏
        #'562950.SS',  # 消电50（2026高贡献）
        #'159206.SZ',  # 卫星永赢
        #'159218.SZ',  # 卫星招商
        #'563230.SS',  # 卫星产业
        #'515880.SS',  # 通信ETF（2025 y25=+59807，风险基准）
        # ---- TMT / 制造 ----
        #'512220.SS',  # TMT ETF
        #'159667.SZ',  # 工业母机
        #'159326.SZ',  # 电网设备
    ]

    # ================================================================
    # 二、七星核心交易参数
    # ================================================================
    g.qx_lookback_days = 25           # 动量计算周期（日）
    g.qx_holdings_num = 1             # 同时持仓数量（1=单标的满仓轮动）
    g.qx_defensive_etf = '511880.SS'  # 防御ETF（银华日利，货币ETF）
    g.qx_min_money = 5000             # 最小交易金额（低于此金额不下单）

    # ================================================================
    # 三、七星盈利保护（回撤止损）
    # ================================================================
    g.qx_enable_profit_protection = True       # 盈利保护总开关
    g.qx_profit_protection_lookback = 1        # 回看周期（日），1=从昨日最高点算
    g.qx_profit_protection_threshold = 0.05    # 回撤阈值，5%即触发
    g.qx_profit_protection_check_times = [     # 每天检查时间点
        "10:50",
    ]

    # ================================================================
    # 四、七星短期风控过滤
    # ================================================================
    g.qx_loss = 0.97                  # 近3日单日最大跌幅阈值（<0.97=当日跌幅超3%，排除）
    g.qx_min_score_threshold = 0      # 动量得分下限
    g.qx_max_score_threshold = 100.0  # 动量得分上限

    # ================================================================
    # 五、七星成交量放量过滤
    # ================================================================
    g.qx_enable_volume_check = True   # 成交量放量检查开关
    g.qx_volume_lookback = 5          # 成交量基准天数（5日均量）
    g.qx_volume_threshold = 2         # 放量倍数阈值（>2倍均量=放量）
    g.qx_volume_return_limit = 1      # 年化收益阈值（年化>100%才启用放量过滤，防止低位放量被误杀）

    # ================================================================
    # 六、七星短期动量过滤（10日动能）
    # ================================================================
    g.qx_use_short_momentum_filter = True       # 短期动量过滤开关
    g.qx_short_lookback_days = 10               # 短期动量回看天数
    g.qx_short_momentum_threshold = 0.0         # 短期年化动量阈值（<0%即下跌趋势，排除）

    # ================================================================
    # 七、七星溢价率过滤（防止高溢价买入）
    # ================================================================
    g.qx_enable_premium_filter = True   # 溢价率过滤开关
    g.qx_premium_threshold = 0.20       # 溢价率阈值（20%），QDII ETF溢价过高时排除

    # ================================================================
    # 八、七星排名缓存 + 禁回补
    # ================================================================
    g.qx_rankings_cache = {'date': None, 'data': None}   # 排名缓存（同一交易日复用）
    g.qx_enable_reentry_block = True                     # 当日禁回补开关（盈利保护卖出后当天不再买入同一只）
    g.qx_reentry_block_date = None                       # 禁回补日期跟踪
    g.qx_reentry_blocked_today = set()                   # 当日禁回补名单

    # 七星每日交易消息（用于邮件/日志汇总）
    g.qx_daily_trade_messages = []


def wf_initialize_params():
    """五福7.0参数初始化"""
    # ================================================================
    # 一、五福ETF池 — 全球/海外池（走弱期专用）+ 中国池（港股/指数/行业）
    # ================================================================
    # ---------- 全球/海外ETF池（走弱期使用，流动性过滤后交易）----------
    g.global_etf_pool = [
#大宗商品ETF：
        '518880.SS',  # (黄金ETF)-日均成交额：51.35亿元-上市日期：2013-07-29
        '501018.SS',  # (南方原油)-日均成交额：24.38亿元-上市日期：2016-06-28
        '161226.SZ',  # (国投白银LOF)-日均成交额：5.44亿元-上市日期：2015-08-17
        '159985.SZ',  # (豆粕ETF华夏)-日均成交额：4.63亿元-上市日期：2019-12-05
        '159980.SZ',  # (有色ETF大成)-日均成交额：3.84亿元-上市日期：2019-12-24
#海外ETF：
        '513310.SS',  # (中韩芯片)-日均成交额：59.37亿元-上市日期：2022-12-22
        '159518.SZ',  # (标普油气ETF嘉实)-日均成交额：27.93亿元-上市日期：2023-11-15
        '159509.SZ',  # (纳指科技ETF景顺)-日均成交额：7.24亿元-上市日期：2023-08-08
        '513100.SS',  # (纳指ETF)-日均成交额：5.02亿元-上市日期：2013-05-15
        '513520.SS',  # (日经ETF)-日均成交额：3.72亿元-上市日期：2019-06-25
        '513500.SS',  # (标普500)-日均成交额：2.89亿元-上市日期：2014-01-15
        '159502.SZ',  # (标普生物科技ETF嘉实)-日均成交额：1.80亿元-上市日期：2024-01-10
        '513400.SS',  # (道琼斯)-日均成交额：1.70亿元-上市日期：2024-02-02
        '513030.SS',  # (德国ETF)-日均成交额：0.95亿元-上市日期：2014-09-05
        '513290.SS',  # (纳指生物)-日均成交额：0.78亿元-上市日期：2022-08-29
        '520830.SS',  # (沙特ETF)-日均成交额：0.62亿元-上市日期：2024-07-16
        '520870.SS',  # (巴西ETF)-上市日期：2024-11-29
        '159529.SZ',  # (标普消费ETF景顺)-日均成交额：0.50亿元-上市日期：2024-02-02
        '513080.SS',  # (法国ETF)-日均成交额：0.50亿元-上市日期：2024-04-16
        '513730.SS',  # (东南亚ETF)-日均成交额：6.57亿元-上市日期：2024-07-16
        '513850.SS',  # (美国50ETF)-上市日期：2023-11-17
        #'159196.SZ',  # (港股通信息技术ETF易方达)-日均成交额：待观察-上市日期：2026-03-25（中证港股通信息技术综合指数，重仓联想/中芯/小米）
    ]
    # ---------- 中国ETF池（含港股、指数、行业ETF，正常期使用）----------
    g.china_etf_pool = [
#港股ETF：
        '513090.SS',  # (香港证券)-日均成交额：54.24亿元-上市日期：2020-03-26
        '513120.SS',  # (HK创新药)-日均成交额：52.34亿元-上市日期：2022-07-12
        '513180.SS',  # (恒指科技)-日均成交额：36.66亿元-上市日期：2021-05-25
        '513330.SS',  # (恒生互联)-日均成交额：20.45亿元-上市日期：2021-02-08
        '513750.SS',  # (港股非银)-日均成交额：9.55亿元-上市日期：2023-11-27
        '159892.SZ',  # (恒生医药ETF华夏)-日均成交额：7.90亿元-上市日期：2021-10-19
        '513190.SS',  # (H股金融)-日均成交额：3.74亿元-上市日期：2023-10-11
        '159605.SZ',  # (中概互联ETF广发)-日均成交额：3.19亿元-上市日期：2021-12-02
        '513630.SS',  # (香港红利)-日均成交额：2.84亿元-上市日期：2023-12-08
        '159323.SZ',  # (港股通汽车ETF华夏)-日均成交额：1.98亿元-上市日期：2025-01-08
        '510900.SS',  # (恒生中国)-日均成交额：1.46亿元-上市日期：2012-10-22
        '513920.SS',  # (央企40)-日均成交额：1.38亿元-上市日期：2024-01-05
        '513970.SS',  # (恒生消费)-日均成交额：0.82亿元-上市日期：2023-04-21
        '159196.SZ',  # (港股通信息技术ETF易方达)-日均成交额：待观察-上市日期：2026-03-25（中证港股通信息技术综合指数，重仓联想/中芯/小米）
#指数ETF：
        '511380.SS',  # (转债ETF)-日均成交额：115.92亿元-上市日期：2020-04-07
        '512050.SS',  # (A500E)-日均成交额：48.05亿元-上市日期：2024-11-15
        '510500.SS',  # (500ETF)-日均成交额：45.45亿元-上市日期：2013-03-15
        '159915.SZ',  # (创业板ETF易方达)-日均成交额：43.55亿元-上市日期：2011-12-09
        '510300.SS',  # (300ETF)-日均成交额：34.60亿元-上市日期：2012-05-28
        '512100.SS',  # (1000ETF)-日均成交额：25.26亿元-上市日期：2016-11-04
        '159949.SZ',  # (创业板50ETF华安)-日均成交额：16.52亿元-上市日期：2016-07-22
        '588080.SS',  # (科创板50)-日均成交额：13.32亿元-上市日期：2020-11-16
        '159967.SZ',  # (创业板成长ETF华夏)-日均成交额：5.29亿元-上市日期：2019-07-15
        '588220.SS',  # (科创100F)-日均成交额：5.01亿元-上市日期：2023-09-15
        '589800.SS',  # (科创综合ETF)-上市日期：2025-02-17
        '563300.SS',  # (中证2000)-日均成交额：4.13亿元-上市日期：2023-09-14
        '510760.SS',  # (上证ETF)-日均成交额：1.45亿元-上市日期：2020-09-09
#行业ETF（按日均成交额从高到低）：
        '588200.SS',  # (科创芯片)-日均成交额：28.07亿元-上市日期：2022-10-26
        '515880.SS',  # (通信ETF)-日均成交额：22.39亿元-上市日期：2019-09-06
        '159981.SZ',  # (能源化工ETF建信)-日均成交额：21.63亿元-上市日期：2020-01-17
        '512880.SS',  # (证券ETF)-日均成交额：16.21亿元-上市日期：2016-08-08
        '513350.SS',  # (油气ETF)-日均成交额：15.66亿元-上市日期：2023-11-28
        '159326.SZ',  # (电网设备ETF华夏)-日均成交额：14.86亿元-上市日期：2024-09-09
        '159516.SZ',  # (半导体设备ETF国泰)-日均成交额：14.23亿元-上市日期：2023-07-27
        '159206.SZ',  # (卫星ETF永赢)-日均成交额：13.87亿元-上市日期：2025-03-14
        '512480.SS',  # (半导体)-日均成交额：13.07亿元-上市日期：2019-06-12
        '159363.SZ',  # (创业板人工智能ETF华宝)-日均成交额：10.50亿元-上市日期：2024-12-16
        '159870.SZ',  # (化工ETF鹏华)-日均成交额：10.03亿元-上市日期：2021-03-03
        '512400.SS',  # (有色ETF)-日均成交额：9.97亿元-上市日期：2017-09-01
        '159755.SZ',  # (电池ETF广发)-日均成交额：8.58亿元-上市日期：2021-06-24
        '588170.SS',  # (科创半导)-日均成交额：7.74亿元-上市日期：2025-04-08
        '159992.SZ',  # (创新药ETF银华)-日均成交额：7.59亿元-上市日期：2020-04-10
        '159995.SZ',  # (芯片ETF华夏)-日均成交额：7.51亿元-上市日期：2020-02-10
        '512890.SS',  # (红利低波)-日均成交额：6.79亿元-上市日期：2019-01-18
        '515220.SS',  # (煤炭ETF)-日均成交额：6.44亿元-上市日期：2020-03-02
        '159566.SZ',  # (储能电池ETF易方达)-日均成交额：6.31亿元-上市日期：2024-02-08
        '159819.SZ',  # (人工智能ETF易方达)-日均成交额：6.26亿元-上市日期：2020-09-23
        '512800.SS',  # (银行ETF)-日均成交额：6.13亿元-上市日期：2017-08-03
        '512690.SS',  # (酒ETF)-日均成交额：5.99亿元-上市日期：2019-05-06
        '515050.SS',  # (5GETF)-日均成交额：5.93亿元-上市日期：2019-10-16
        '562500.SS',  # (机器人)-日均成交额：5.83亿元-上市日期：2021-12-29
        '512170.SS',  # (医疗ETF)-日均成交额：5.63亿元-上市日期：2019-06-17
        '517520.SS',  # (黄金股)-日均成交额：5.01亿元-上市日期：2023-11-01
        '159869.SZ',  # (游戏ETF华夏)-日均成交额：4.77亿元-上市日期：2021-03-05
        '512070.SS',  # (证券保险)-日均成交额：4.61亿元-上市日期：2014-07-18
        '159611.SZ',  # (电力ETF广发)-日均成交额：4.42亿元-上市日期：2022-01-07
        '562800.SS',  # (稀有金属)-日均成交额：4.39亿元-上市日期：2021-09-27
        '515120.SS',  # (创新药)-日均成交额：4.34亿元-上市日期：2021-01-04
        '512010.SS',  # (医药ETF)-日均成交额：4.27亿元-上市日期：2013-10-28
        '510880.SS',  # (红利ETF)-日均成交额：3.97亿元-上市日期：2007-01-18
        '515790.SS',  # (光伏ETF)-日均成交额：3.87亿元-上市日期：2020-12-18
        '515980.SS',  # (人工智能)-日均成交额：3.78亿元-上市日期：2020-02-10
        '512660.SS',  # (军工ETF)-日均成交额：3.75亿元-上市日期：2016-08-08
        '159928.SZ',  # (消费ETF汇添富)-日均成交额：3.66亿元-上市日期：2013-09-16
        '512710.SS',  # (军工龙头)-日均成交额：3.60亿元-上市日期：2019-08-26
        '560860.SS',  # (工业有色)-日均成交额：3.57亿元-上市日期：2023-03-13
        '515030.SS',  # (新汽车)-日均成交额：3.33亿元-上市日期：2020-03-04
        '159766.SZ',  # (旅游ETF富国)-日均成交额：3.30亿元-上市日期：2021-07-23
        '159218.SZ',  # (卫星ETF招商)-日均成交额：3.21亿元-上市日期：2025-05-22
        '159852.SZ',  # (软件ETF嘉实)-日均成交额：3.19亿元-上市日期：2021-02-09
        '516160.SS',  # (新能源)-日均成交额：3.07亿元-上市日期：2021-02-04
        '516150.SS',  # (稀土基金)-日均成交额：3.03亿元-上市日期：2021-03-17
        '159227.SZ',  # (航空航天ETF华夏)-日均成交额：2.98亿元-上市日期：2025-05-16
        '159583.SZ',  # (通信ETF富国)-日均成交额：2.93亿元-上市日期：2024-07-08
        '588790.SS',  # (科创智能)-日均成交额：2.62亿元-上市日期：2025-01-09
        '159865.SZ',  # (养殖ETF国泰)-日均成交额：2.44亿元-上市日期：2021-03-08
        '512980.SS',  # (传媒ETF)-日均成交额：2.43亿元-上市日期：2018-01-19
        '159851.SZ',  # (金融科技ETF华宝)-日均成交额：2.27亿元-上市日期：2021-03-19
        '561360.SS',  # (石油ETF)-日均成交额：2.04亿元-上市日期：2023-10-31
        '561980.SS',  # (芯片设备)-日均成交额：2.01亿元-上市日期：2023-09-01
        '562590.SS',  # (半导材料)-日均成交额：1.76亿元-上市日期：2023-10-18
        '512200.SS',  # (地产ETF)-日均成交额：1.71亿元-上市日期：2017-09-25
        '159732.SZ',  # (消费电子ETF华夏)-日均成交额：1.62亿元-上市日期：2021-08-23
        '159667.SZ',  # (工业母机ETF国泰)-日均成交额：1.58亿元-上市日期：2022-10-26
        '516510.SS',  # (云计算)-日均成交额：1.49亿元-上市日期：2021-04-07
        '159840.SZ',  # (锂电池ETF工银)-日均成交额：1.42亿元-上市日期：2021-08-20
        '159998.SZ',  # (计算机ETF天弘)-日均成交额：1.30亿元-上市日期：2020-04-13
        '159825.SZ',  # (农业ETF富国)-日均成交额：1.15亿元-上市日期：2020-12-29
        '512670.SS',  # (国防ETF)-日均成交额：1.12亿元-上市日期：2019-08-01
        '159883.SZ',  # (医疗器械ETF永赢)-日均成交额：1.05亿元-上市日期：2021-04-30
        '515210.SS',  # (钢铁ETF)-日均成交额：1.01亿元-上市日期：2020-03-02
        '515400.SS',  # (大数据)-日均成交额：0.94亿元-上市日期：2021-01-20
        '159256.SZ',  # (创业板软件ETF华夏)-日均成交额：0.83亿元-上市日期：2025-08-04
        '561330.SS',  # (矿业ETF)-日均成交额：0.83亿元-上市日期：2022-11-01
        '515170.SS',  # (食品饮料)-日均成交额：0.67亿元-上市日期：2021-01-13
        '159638.SZ',  # (高端装备ETF嘉实)-日均成交额：0.56亿元-上市日期：2022-08-12
        '516520.SS',  # (智能驾驶)-日均成交额：0.47亿元-上市日期：2021-03-01
        '513360.SS',  # (教育ETF)-日均成交额：0.43亿元-上市日期：2021-06-17
        '516190.SS',  # (文娱ETF)-日均成交额：0.18亿元-上市日期：2021-09-17
    ]

    # ================================================================
    # 二、五福ETF池管理 — 固定池 / 动态池 / 合并池 / 缓存
    # ================================================================
    g.fixed_etf_pool = g.global_etf_pool + g.china_etf_pool  # 固定池=全球+中国（正常期交易池）
    g.filtered_fixed_pool = []           # 固定池经流动性过滤后的子集
    g.original_fixed_etf_pool = g.fixed_etf_pool[:]  # 原始固定池备份（用于每日重新过滤）
    g.dynamic_etf_pool = []              # 动态池（每日全市场扫描选入，行业冠军Top100）
    g.merged_etf_pool = []               # 合并池 = fixed + dynamic（正常期实际交易池）
    g.ranked_etfs_result = []            # 排名后的ETF列表缓存
    g.filtered_global_pool = []          # 全球池经流动性过滤后的子集（走弱期交易池）
    g.etf_names_dict = {}                # ETF代码→名称映射缓存
    g.cache_date = None                  # 缓存日期标记
    g.yesterday_close_cache = {}         # 昨日收盘价缓存

    # ================================================================
    # 三、五福走弱期判断（4指数 vs MA10，≥3低于→进入走弱期）
    # ================================================================
    g.is_a_share_weak = False              # 当前是否处于A股走弱期
    g.weak_period_ma_lookback = 10         # 走弱期判断均线周期（MA10）
    g.weak_start_date = None              # 本轮走弱期开始日期
    g.weak_days_count = 0                 # 走弱期已持续天数
    g.max_weak_days = 20                  # 走弱期最大持续天数（超期强制退出）
    # （标准模式：无冷却、无打断）

    # ================================================================
    # 四、五福持仓与交易参数
    # ================================================================
    g.holdings_num = 1                     # 同时持仓数量（1=单标的轮动）
    g.defensive_etf = "511880.SS"         # 防御ETF（银华日利，货币ETF）
    g.min_money = 10                      # 最小交易金额

    # ================================================================
    # 五、五福动量评分参数
    # ================================================================
    g.lookback_days = 25                  # 动量计算周期（日）
    g.min_score_threshold = 0             # 动量得分下限
    g.max_score_threshold = 5             # 动量得分上限（默认5，动态天花板可调高）
    g.score_threshold_ratio = 0.9         # 得分阈值比例（用于某些过滤场景）
    g.enable_dynamic_max_threshold = False  # 动态动量得分天花板开关（关闭=固定上限5）
    g.dynamic_max_low_water = 0.10        # 动态天花板：触发抬高的最低占比（10%标的超上限）
    g.dynamic_max_high_water = 0.30       # 动态天花板：触发P90的最高占比（30%标超上限→全放开）

    # ================================================================
    # 六、五福过滤器开关及参数
    # ================================================================
    g.enable_r2_filter = True             # R²趋势稳定性过滤开关
    g.r2_threshold = 0.4                  # R²阈值（>0.4才保留）
    g.enable_ma_filter = True             # 均线过滤开关
    g.ma_lookback = 20                    # 均线周期（MA20）
    g.ma_threshold = 1.0                  # 均线倍数阈值（当前价>MA20×1.0）
    g.enable_volume_check = True          # 成交量放量检查开关（开启，正常期生效）
    g.volume_lookback = 5                 # 成交量基准天数
    g.volume_threshold = 1.8              # 放量倍数阈值
    g.enable_loss_filter = True           # 近3日跌幅过滤开关
    g.loss = 0.97                         # 单日最大跌幅阈值（<0.97=跌超3%，正常期用）
    g.enable_laplace_filter = False       # 拉普拉斯滤波器开关（默认关闭）
    g.laplace_s_param = 0.05             # 拉普拉斯平滑参数
    g.laplace_min_slope = 0.001           # 拉普拉斯最小斜率阈值

    # ---- 止损（已关闭）----
    g.use_fixed_stop_loss = False        # 固定比例止损开关（已关闭）
    g.fixedStopLossThreshold = 0.95      # 固定止损阈值（跌破成本价95%触发）
    g.use_pct_stop_loss = False          # 当日百分比止损开关（已关闭）
    g.pct_stop_loss_threshold = 0.95     # 当日跌幅止损阈值（较昨收跌超5%触发）

    # ================================================================
    # 九、五福回撤监控
    # ================================================================
    g.max_portfolio_value = 0            # 历史最高净值（用于计算回撤）
    g.drawdown_threshold = 0.03          # 回撤预警阈值（3%）
    g.drawdown_records = []              # 回撤记录列表

    # ================================================================
    # 十、五福流动性门槛 & 保留资金
    # ================================================================
    g.threshold_divisor = 20000                 # 流动性门槛除数（全市场日均成交额/20000=每只ETF最低成交额）
    g.avg_etf_money_threshold = 10_000_000      # 当前流动性门槛（动态计算，默认1000万）
    g.reserve_money = 0                         # 保留资金（不参与交易的现金）

    # ================================================================
    # 十一、五福运行时状态
    # ================================================================
    g.is_first_run_init_done = False       # 首次初始化标记
    g.daily_trade_messages = []            # 每日交易消息汇总
    g.positions = {}                       # 五福持仓快照
    g.wf_morning_positions = "?"           # 五福盘前持仓摘要（字符串）
    g.qx_morning_positions = "?"           # 七星盘前持仓摘要（字符串）
    g.position_highs = {}                  # 各持仓最高价记录（用于止损）
    g.position_stop_prices = {}            # 各持仓止损价记录
    g.target_etfs_list = []                # 当日目标ETF列表
    g.wf_dynamic_max_info = None           # 动态动量天花板信息

    # ================================================================
    # 十二、分道扬镳 — 七星/五福各自持仓归属
    # ================================================================
    g.qx_owned = set()                     # 七星当前持有的标的代码集合
    g.wf_owned = set()                     # 五福当前持有的标的代码集合


def qx_check_positions(context):
    """09:10 七星盘前持仓检查 + 重置禁回补名单"""
    today = context.blotter.current_dt.date()
    if getattr(g, 'qx_reentry_block_date', None) != today:
        g.qx_reentry_block_date = today
        g.qx_reentry_blocked_today = set()

    for sec in list(context.portfolio.positions.keys()):
        sec_short = get_switch_code(sec)
        # 重启时g.qx_owned可能丢失，池子兜底
        if sec_short not in g.qx_owned and sec_short not in g.qx_etf_pool and sec_short not in g.qx_jingxuan_pool and sec_short != g.qx_defensive_etf:
            continue
        pos = context.portfolio.positions[sec_short]
        if pos.amount > 0:
            name = qx_get_name(sec_short)
            log.info(f"📊 [七星] 持仓: {sec_short} {name} 量{pos.amount} 成本{pos.cost_basis:.3f}")


def qx_add_reentry_block(security):
    if not getattr(g, 'qx_enable_reentry_block', False):
        return
    g.qx_reentry_blocked_today.add(get_switch_code(security))


def qx_get_prev_trade_date(context):
    today = context.blotter.current_dt.date()
    trade_days = get_trade_days(end_date=today, count=2)
    if trade_days is None or len(trade_days) == 0:
        return today
    if len(trade_days) == 1:
        return today
    prev = trade_days[0]
    if isinstance(prev, str):
        return datetime.strptime(prev, '%Y-%m-%d').date()
    return prev


# ---------- 盈利保护 ----------
def qx_profit_protection_check(context):
    if not g.qx_enable_profit_protection:
        return
    # 重置当日禁回补名单
    today = context.blotter.current_dt.date()
    if getattr(g, 'qx_reentry_block_date', None) != today:
        g.qx_reentry_block_date = today
        g.qx_reentry_blocked_today = set()

    log.info("========== [七星] 盈利保护独立检查开始 ==========")
    # 重启时g.qx_owned可能丢失，用池子兜底
    qx_all = g.qx_owned | set(g.qx_etf_pool) | set(g.qx_jingxuan_pool) | {g.qx_defensive_etf}
    for sec in list(context.portfolio.positions.keys()):
        sec_short = get_switch_code(sec)
        if sec_short not in qx_all:
            continue
        pos = context.portfolio.positions[sec_short]
        if pos.amount > 0:
            if qx_check_profit_protection(sec_short, context):
                success = smart_order_target_value(sec_short, 0, context, owned=qx_all)
                if success:
                    qx_add_reentry_block(sec_short)
                    g.qx_owned.discard(sec_short)
                    name = qx_get_name(sec_short)
                    log.info(f"🛡️ [七星] 盈利保护卖出: {sec_short} {name}")
                    g.qx_daily_trade_messages.append(f"🛡️ 盈利保护卖出: {name}({sec_short})")
                    send_trade_email(
                        subject=f"⚠️ 七星盈利保护: {name}",
                        content=f"触发盈利保护卖出\n标的: {name} ({sec_short})\n原因: 价格从近期高点回撤超过{g.qx_profit_protection_threshold*100:.0f}%"
                    )
    log.info("========== [七星] 盈利保护独立检查完成 ==========")


def qx_check_profit_protection(security, context, lookback=None, threshold=None):
    if not g.qx_enable_profit_protection:
        return False
    lookback = lookback or g.qx_profit_protection_lookback
    threshold = threshold or g.qx_profit_protection_threshold

    try:
        hist = get_history(lookback + 2, '1d', ['high'], security, fq='pre', include=True)
        if hist.empty or len(hist) < lookback:
            return False
        max_high = hist['high'].max()
    except:
        return False

    current_data = get_current_data_ptrade(security)
    if current_data is None:
        return False
    current_price = current_data['last_price']

    if current_price <= max_high * (1 - threshold):
        name = qx_get_name(security)
        log.info(f"🔻 [七星] {security} {name} 触发盈利保护: "
                 f"当前{current_price:.3f} 近{lookback}日最高{max_high:.3f} "
                 f"回撤{(1-current_price/max_high)*100:.2f}% > {threshold*100:.0f}%")
        return True
    return False


# ---------- 溢价率（Ptrade适配） ----------
def qx_get_premium_rate(code, date):
    """获取溢价率，Ptrade版：尝试get_etf_info，获取不到则返回None"""
    try:
        price_data = get_history(5, '1d', ['close'], code, fq='pre')
        if price_data.empty:
            return None, None, None
        # 找最接近date的收盘价
        date_str = date.strftime('%Y-%m-%d') if hasattr(date, 'strftime') else str(date)
        matching = price_data[price_data.index.strftime('%Y-%m-%d') == date_str]
        if not matching.empty:
            price = matching['close'].iloc[-1]
        else:
            price = price_data['close'].iloc[-1]
    except:
        return None, None, None

    # 尝试获取ETF净值（仅实盘，回测不支持get_etf_info）
    net_value = None
    if is_trade():
        try:
            etf_info = get_etf_info(code)
            if etf_info is not None:
                if isinstance(etf_info, dict):
                    net_value = etf_info.get('unit_net_value') or etf_info.get('nav') or etf_info.get('iopv')
                elif hasattr(etf_info, 'unit_net_value'):
                    net_value = etf_info.unit_net_value
        except:
            pass

    if net_value is None or net_value <= 0:
        return None, price, None

    premium_rate = (price - net_value) / net_value
    return premium_rate, price, net_value


# ---------- 核心计算 ----------
def qx_get_ranked_etfs(context):
    # 走弱期仅用主池，正常期才合并精选池
    if g.is_a_share_weak:
        merged_list = g.qx_etf_pool[:]
        if g.qx_jingxuan_pool:
            log.info(f"【七星精选池】走弱期，跳过精选池，仅用主池{len(g.qx_etf_pool)}只")
    else:
        merged_list = list(set(g.qx_etf_pool + g.qx_jingxuan_pool))
        if g.qx_jingxuan_pool:
            log.info(f"【七星精选池】正常期，合并主池{len(g.qx_etf_pool)}只 + 精选{len(g.qx_jingxuan_pool)}只 = {len(merged_list)}只")

    # ---- 预取数据（批量API调用，避免循环内重复请求）----
    prev_date = qx_get_prev_trade_date(context)  # 取一次，所有ETF共用
    try:
        halt_dict = get_stock_status(merged_list, 'HALT')  # 批量停牌，一次替代N次
    except:
        halt_dict = {}
    try:
        snap_dict = get_current_data_ptrade_batch(merged_list)  # 批量行情快照
    except:
        snap_dict = {}

    etf_metrics = []
    for etf in merged_list:
        sec_short = get_switch_code(etf)
        # 停牌过滤（用批量预取结果，不再每只单独调API）
        if halt_dict.get(sec_short, False):
            name = qx_get_name(etf)
            log.info(f"🚫 [七星] {etf} {name} 盘中临时停牌，跳过计算")
            continue
        metrics = qx_calculate_momentum_metrics(context, etf, prev_date, snap_dict)
        if metrics is not None:
            if g.qx_min_score_threshold < metrics['score'] < g.qx_max_score_threshold:
                etf_metrics.append(metrics)
    etf_metrics.sort(key=lambda x: x['score'], reverse=True)
    return etf_metrics


def qx_calculate_momentum_metrics(context, etf, prev_date=None, snap_dict=None):
    try:
        name = qx_get_name(etf)
        lookback = max(g.qx_lookback_days, g.qx_short_lookback_days) + 20

        day_history = get_history(lookback + 10, '1d', ['close', 'high', 'volume'], etf, fq='pre')
        day_history = day_history.query("volume != 0")
        if day_history.empty or len(day_history) < g.qx_lookback_days:
            return None

        # 优先用批量预取的数据，没有则单个取
        if snap_dict and etf in snap_dict:
            current_data = snap_dict[etf]
        else:
            current_data = get_current_data_ptrade(etf)
        if current_data is None:
            return None
        current_price = current_data['last_price']

        close_vals = day_history['close'].values
        high_vals = day_history['high'].values
        vol_vals = day_history['volume'].values
        price_series = np.append(close_vals, current_price)

        # 1. 盈利保护排除（含今日盘中最高）
        if g.qx_enable_profit_protection:
            lookback_p = g.qx_profit_protection_lookback
            if len(high_vals) >= lookback_p:
                max_high = np.max(high_vals[-lookback_p:])
                # 加上今日盘中最高
                try:
                    today_bar = get_history(1, '1d', ['high'], etf, fq='pre', include=True)
                    if not today_bar.empty:
                        max_high = max(max_high, today_bar['high'].iloc[-1])
                except:
                    pass
                if current_price <= max_high * (1 - g.qx_profit_protection_threshold):
                    log.info(f"🚫 [七星] {etf} {name} 触发盈利保护，从排名中排除")
                    return None

        # 2. 溢价率过滤
        premium_rate = None
        if g.qx_enable_premium_filter:
            p_date = prev_date if prev_date is not None else qx_get_prev_trade_date(context)
            premium_rate, _, _ = qx_get_premium_rate(etf, p_date)
            if premium_rate is not None and premium_rate > g.qx_premium_threshold:
                log.info(f"🚫 [七星] {etf} {name} 溢价率{premium_rate*100:.2f}% > {g.qx_premium_threshold*100:.0f}%，排除")
                return None

        # 3. 成交量过滤
        if g.qx_enable_volume_check:
            valid_vols = vol_vals[vol_vals > 0]
            if len(valid_vols) >= g.qx_volume_lookback:
                avg_vol = np.mean(valid_vols[-g.qx_volume_lookback:])
                # 计算当日预估量
                now = context.blotter.current_dt
                elapsed = minutes_from_today_930(context)
                elapsed = max(1, min(elapsed, 240))
                today_vol = 0
                try:
                    min_data = get_history(elapsed, '1m', ['volume'], etf, fq='pre', include=True)
                    if not min_data.empty:
                        today_vol = min_data['volume'].sum()
                except:
                    pass
                projected_vol = today_vol * (240.0 / elapsed) if today_vol > 0 else 0
                if avg_vol > 0 and projected_vol > 0:
                    vol_ratio = projected_vol / avg_vol
                    if vol_ratio > g.qx_volume_threshold:
                        # 计算年化收益
                        recent = price_series[-(g.qx_lookback_days + 1):]
                        y = np.log(recent)
                        x = np.arange(len(y))
                        weights = np.linspace(1, 2, len(y))
                        slope, _ = np.polyfit(x, y, 1, w=weights)
                        annualized = math.exp(slope * 250) - 1
                        if annualized > g.qx_volume_return_limit:
                            log.info(f"📉 [七星] {etf} {name} 放量{vol_ratio:.1f}倍 年化{annualized*100:.1f}%")
                            return None

        # 4. 短期动量过滤
        short_annualized = 0
        if len(price_series) >= g.qx_short_lookback_days + 1:
            short_return = price_series[-1] / price_series[-(g.qx_short_lookback_days + 1)] - 1
            short_annualized = (1 + short_return) ** (250 / g.qx_short_lookback_days) - 1
        if g.qx_use_short_momentum_filter and short_annualized < g.qx_short_momentum_threshold:
            log.info(f"🔻 [七星] {etf} {name} 短期动量{short_annualized*100:.2f}% < {g.qx_short_momentum_threshold*100:.0f}%，下跌趋势排除")
            return None

        # 5. 长期动量（np.polyfit w=weights，七星原版算法）
        recent = price_series[-(g.qx_lookback_days + 1):]
        y = np.log(recent)
        x = np.arange(len(y))
        weights = np.linspace(1, 2, len(y))
        slope, intercept = np.polyfit(x, y, 1, w=weights)
        annualized_returns = math.exp(slope * 250) - 1
        ss_res = np.sum(weights * (y - (slope * x + intercept)) ** 2)
        ss_tot = np.sum(weights * (y - np.mean(y)) ** 2)
        r_squared = 1 - ss_res / ss_tot if ss_tot != 0 else 0
        score = annualized_returns * r_squared

        # 6. 近3日单日跌幅过滤
        if len(price_series) >= 4:
            d1 = price_series[-1] / price_series[-2]
            d2 = price_series[-2] / price_series[-3]
            d3 = price_series[-3] / price_series[-4]
            if min(d1, d2, d3) < g.qx_loss:
                log.info(f"⚠️ [七星] {etf} {name} 近3日跌幅超{(1-g.qx_loss)*100:.1f}%")
                return None

        premium_str = f"溢价率{premium_rate*100:.2f}%" if premium_rate is not None else "溢价率无数据"
        log.info(f"✅ [七星] {etf} {name} 得分{score:.4f} 年化{annualized_returns*100:.2f}% R²={r_squared:.4f} {premium_str} 通过")
        return {'etf': etf, 'etf_name': name, 'annualized_returns': annualized_returns,
                'r_squared': r_squared, 'score': score, 'current_price': current_price,
                'short_annualized': short_annualized, 'premium_rate': premium_rate}
    except Exception as e:
        log.warning(f"[七星] 计算{etf}出错: {e}")
        return None


# ---------- 交易执行 ----------
def qx_get_name(security):
    """Ptrade: get_stock_name返回dict, 需用[security]取值"""
    try:
        name = get_stock_name(security)
        return name[security]
    except:
        return "未知"


def qx_check_defensive_etf_available(context):
    try:
        data = get_current_data_ptrade(g.qx_defensive_etf)
        if data is None:
            return False
        # 停牌检查
        halt = get_stock_status(g.qx_defensive_etf, 'HALT')
        if halt.get(get_switch_code(g.qx_defensive_etf), False):
            return False
        if data['last_price'] >= data['high_limit'] or data['last_price'] <= data['low_limit']:
            return False
        return True
    except:
        return True


# ============================================================
# 三、五福7.0 — 走弱期判断 + 正常/走弱双模式 + 拉普拉斯（Ptrade适配版）
# ============================================================

def initialize(context):
    """双翼凌霄 v5.0 主初始化"""
    set_benchmark('510300.SS')
    set_limit_mode('UNLIMITED')
    set_fixed_slippage(fixedslippage=0.001)
    set_commission(commission_ratio=0.0002, min_commission=5.0, type="ETF")

    log.info("========== 双翼凌霄 v5.0 初始化开始 ==========")

    # ---- 运行模式 ----
    g.mode = 'both'  # 'both'=双翼 | 'qx_only'=仅七星 | 'wf_only'=仅五福

    # ---- 七星参数初始化 ----
    qx_initialize_params()

    # ---- 五福7.0参数初始化 ----
    wf_initialize_params()

    # ---- 首次启动走弱期状态初始化（判断当前是否在走弱期以及第几天了）----
    init_weak_period_status(context)

    # 调度：七星
    run_daily(context, qx_check_positions, '09:37')
    for check_time in g.qx_profit_protection_check_times:
        run_daily(context, qx_profit_protection_check, check_time)
    # 调度：五福
    run_daily(context, calculate_global_etf_threshold, '09:31')
    run_daily(context, monitor_drawdown, '09:32')
    run_daily(context, midday_routine, '09:40')
    run_daily(context, check_positions, '09:36')
    # run_daily(context, initial_cleanup, '13:07')  # 不需要，13:08正常调仓会处理
    run_daily(context, unified_rotation_trade, '13:05')
    run_daily(context, reset_daily_flags, '14:55')
    # run_interval(context, minute_level_stop_loss, seconds=60)
    # run_interval(context, minute_level_pct_stop_loss, seconds=60)
    g._initial_cleanup_done = False

    # 重启时手动认领初始持仓归属（覆盖"分道扬镳"重启后丢失的历史信息）
    for who, code in RESTART_OWNERSHIP.items():
        if code:
            short_code = get_switch_code(code)
            if who == '七星':
                g.qx_owned.add(short_code)
                log.info(f"📋 [重启认领] 七星 → {short_code}")
            elif who == '五福':
                g.wf_owned.add(short_code)
                log.info(f"📋 [重启认领] 五福 → {short_code}")

    log.info(f"""双翼凌霄 v5.0 初始化完成:
=== 运行模式 === {'双翼(七星+五福)' if g.mode == 'both' else ('仅七星' if g.mode == 'qx_only' else '仅五福')}

=== 七星1.72 ===
- ETF池: {len(g.qx_etf_pool)}只宽基+防御
- 盈利保护: 1个时间点(10:50), 阈值5%, 当日禁回补
- 得分范围: 0~100, 纯动量(无滤波器)
- 溢价率过滤: {'启用' if g.qx_enable_premium_filter else '关闭'}

=== 五福7.0 ===
- 全球/海外ETF池: {len(g.global_etf_pool)}只
- 国内ETF池: {len(g.china_etf_pool)}只
- 固定池合计: {len(g.fixed_etf_pool)}只
- 走弱期判断: MA{g.weak_period_ma_lookback} 四指数法(大盘/小盘/创业板/A500)
- 正常期过滤: R² > {g.r2_threshold}
- 走弱期过滤: 均线 (MA{g.ma_lookback} × {g.ma_threshold})
- 通用过滤: 动量得分 + 成交量比 + 短期风控 + 拉普拉斯
- 止损: 已关闭
- 保留资金: {g.reserve_money}元

=== 资金分配 ===
- 七星预算: (总资产-保留) × {1.0 if g.mode == 'qx_only' else 0.5} × 0.995
- 五福预算: (总资产-保留) × {1.0 if g.mode == 'wf_only' else 0.5} × 0.995
- 加价买入: order_price = 最新价 + 0.001
- 卖出减价: order_price = 最新价 - 0.001
""")


def initial_cleanup(context):
    """首次启动清仓：12:05 卖出所有持仓，清空归属，让策略自行建仓"""
    if g._initial_cleanup_done:
        return
    g._initial_cleanup_done = True
    for sec in list(context.portfolio.positions.keys()):
        pos = context.portfolio.positions[sec]
        if pos.amount > 0:
            smart_order_target_value(sec, 0, context)
    g.qx_owned.clear()
    g.wf_owned.clear()
    log.info("🧹 首次启动清仓完成，等待策略自行建仓")


# ==================== 五福流水线 ====================
def calculate_global_etf_threshold(context):
    """计算并更新全局的ETF流动性门槛"""
    try:
        etf_list = get_all_securities_ptrade()
    except Exception as e:
        log.warning(f"获取全市场基金列表失败: {e}")
        g.avg_etf_money_threshold = 10000000
        return

    if not etf_list:
        log.warning("未找到任何场内ETF")
        g.avg_etf_money_threshold = 10000000
        return

    try:
        h = get_history(3, '1d', ['money'], etf_list, fq='pre')
        if h.empty:
            log.warning("未能计算3日的ETF总成交额，使用默认阈值")
            g.avg_etf_money_threshold = 10000000
            return

        daily_sum = h.groupby(level=0)['money'].sum()
        daily_counts = h.groupby(level=0)['money'].count()

        daily_totals = []
        for date, total_money in daily_sum.items():
            daily_totals.append(total_money)
            count = daily_counts[date]
            log.info(f"{date.strftime('%Y-%m-%d')} 全市场ETF总成交额: {total_money:,.0f}元 ({count}只ETF有成交)")

        if len(daily_totals) == 0:
            log.warning("未能计算3日的ETF总成交额，使用默认阈值")
            g.avg_etf_money_threshold = 10000000
            return

        avg_total_money = sum(daily_totals) / len(daily_totals)
        threshold = avg_total_money / g.threshold_divisor
        g.avg_etf_money_threshold = threshold
        latest_count = daily_counts[daily_counts.index[-1]]
        log.info(
            f"【全局流动性门槛更新】全市场ETF近3日日均总成交额 = {avg_total_money/1e8:.2f}亿元，"
            f"日均总成交/{g.threshold_divisor} = {g.avg_etf_money_threshold/1e4:.0f}万元 "
            f"({g.avg_etf_money_threshold:,.0f}元)（最晚{latest_count}只有成交数据）"
        )
    except Exception as e:
        log.warning(f"计算全市场ETF成交额失败: {e}")
        g.avg_etf_money_threshold = 10000000


def monitor_drawdown(context):
    try:
        reserve = getattr(g, 'reserve_money', 0)
        current_value = max(0, context.portfolio.portfolio_value - reserve)
        if current_value > g.max_portfolio_value:
            g.max_portfolio_value = current_value
        if g.max_portfolio_value > 0:
            current_drawdown = (g.max_portfolio_value - current_value) / g.max_portfolio_value
            if current_drawdown >= g.drawdown_threshold:
                record_info = {
                    'date': context.blotter.current_dt.strftime('%Y-%m-%d'),
                    'drawdown': current_drawdown,
                    'portfolio_value': current_value,
                    'max_value': g.max_portfolio_value,
                    'is_weak': g.is_a_share_weak,
                }
                g.drawdown_records.append(record_info)
                log.info(f"【回撤预警】回撤达到 {current_drawdown:.2%} (阈值: {g.drawdown_threshold:.0%})")
                log.info(f"  当前净值: {current_value:,.0f}  |  最高净值: {g.max_portfolio_value:,.0f}")
                log.info(f"  大A状态: {'走弱期' if g.is_a_share_weak else '正常期'}")
    except Exception as e:
        log.error(f"【回撤监控】计算异常: {e}")


def check_a_share_weak_period(context):
    """走弱期判断：4指数 vs MA10，至少3个低于MA10 → 走弱期（标准模式，无冷却无打断）"""
    indexes = {
        '大盘': '510300.SS',
        '小盘': '512100.SS',
        '创业板': '159915.SZ',
        '中证A500': '563360.SS'
    }

    above_count = 0
    below_count = 0
    for name, code in indexes.items():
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
    return g.is_a_share_weak


def init_weak_period_status(context):
    """首次启动：回看历史数据判断当前是否在走弱期以及第几天了"""
    log.info("【走弱期初始化】回看历史数据判断当前状态...")
    try:
        # 先调一次判断，得到状态
        check_a_share_weak_period(context)
        if g.is_a_share_weak:
            # 从前往后找走弱期的起点：逐日回测，找最早连续满足走弱条件的那天
            today = context.blotter.current_dt.date()
            trade_days = get_trade_days(end_date=today, count=g.max_weak_days + 10)
            if trade_days is None or len(trade_days) < 2:
                return
            weak_start = None
            consecutive_weak = 0
            for d in reversed(trade_days):
                d_date = d if isinstance(d, datetime) else d
                if hasattr(d_date, 'date'):
                    d_date = d_date.date()
                df_list = []
                for code in ['510300.SS', '512100.SS', '159915.SZ', '563360.SS']:
                    hist = get_history(g.weak_period_ma_lookback + 1, '1d', ['close'], code, fq='pre')
                    if hist is not None and not hist.empty and len(hist) >= g.weak_period_ma_lookback:
                        cp = hist['close'].iloc[-1]
                        ma = hist['close'].iloc[-g.weak_period_ma_lookback:].mean()
                        df_list.append(cp < ma)
                below_count = sum(df_list)
                if below_count >= 3:
                    if consecutive_weak == 0:
                        weak_start = d_date
                    consecutive_weak += 1
                else:
                    if consecutive_weak > 0:
                        break
            if weak_start is not None:
                g.weak_start_date = weak_start
                trade_days_from_start = get_trade_days(start_date=weak_start, end_date=today)
                g.weak_days_count = len(trade_days_from_start) - 1 if (trade_days_from_start is not None and len(trade_days_from_start) > 0) else 0
                log.info(f"【走弱期初始化】当前在走弱期，起点{weak_start}，已持续{g.weak_days_count}/{g.max_weak_days}天")
    except Exception as e:
        log.warning(f"【走弱期初始化】异常: {e}")
        g.is_a_share_weak = False


def filter_global_pool_by_volume(context):
    """走弱期：对全球/海外ETF池进行成交金额过滤"""
    log.info("【全球池过滤】开始执行")
    if getattr(g, 'avg_etf_money_threshold', None) is None:
        log.info("【全球池过滤】阈值未初始化，立即计算")
        calculate_global_etf_threshold(context)
    if not g.global_etf_pool:
        log.info("【全球池过滤】全球池为空，跳过过滤")
        g.filtered_global_pool = []
        return

    dynamic_threshold = g.avg_etf_money_threshold
    log.info(f"【全球池过滤】使用流动性门槛 = 日均{dynamic_threshold/1e4:.0f}万元")

    TRADE_DAYS_COUNT = 3
    try:
        h = get_history(TRADE_DAYS_COUNT, '1d', ['money'], g.global_etf_pool, fq='pre')
        if h.empty:
            log.warning("【全球池过滤】无法获取成交额数据，使用原始全球池")
            g.filtered_global_pool = g.global_etf_pool[:]
            return

        h_reset = h.reset_index()
        total_money = h_reset.groupby('code')['money'].sum()
        avg_daily_money = total_money / TRADE_DAYS_COUNT
        qualified = avg_daily_money[avg_daily_money > dynamic_threshold]
        new_global_pool = qualified.index.tolist()

        removed = set(g.global_etf_pool) - set(new_global_pool)
        if removed:
            removed_info = [
                f"{get_security_name(code)}({code}) {avg_daily_money[code]/1e8:.2f}亿"
                for code in removed if code in avg_daily_money
            ]
            log.info(f"【全球池过滤】剔除低流动性ETF ({len(removed)}只): {removed_info}")

        g.filtered_global_pool = new_global_pool
        sorted_qualified = qualified.sort_values(ascending=False)
        kept_info = [
            f"{get_security_name(code)}({code})日均{money/1e8:.2f}亿"
            for code, money in sorted_qualified.items()
        ]
        log.info(f"【全球池过滤】保留高流动性ETF ({len(new_global_pool)}只): {kept_info}")
    except Exception as e:
        log.warning(f"【全球池过滤】异常: {e}")
        g.filtered_global_pool = g.global_etf_pool[:]


def midday_routine(context):
    """9:40 走弱期判断 + 池更新"""
    log.info("【早盘流水线】9:40 开始执行走弱期判断+池更新...")

    # 1. 走弱期判断
    check_a_share_weak_period(context)

    # 2. 根据走弱/正常更新池子
    if g.is_a_share_weak:
        log.info(f"🔴 【走弱期池更新】仅对全球/海外ETF池进行流动性过滤...")
        filter_global_pool_by_volume(context)
        log.info(f"【走弱期池更新完成】过滤后全球池: {len(g.filtered_global_pool)}只")
    else:
        log.info(f"🟢 【正常期池更新】执行动态池更新、固定池过滤、合并池...")
        log.info("【动态池更新】更新行业ETF动态池...")
        update_sector_pool(context)
        log.info("【固定池过滤】过滤固定ETF池流动性...")
        filter_fixed_pool_by_volume(context)
        log.info("【合并池】合并固定池与动态池...")
        daily_merge_etf_pools(context)
        log.info(f"【正常期池更新完成】合并池: {len(g.merged_etf_pool)}只")

    log.info("【早盘流水线】执行完毕！")


def filter_fixed_pool_by_volume(context):
    """固定池流动性过滤（正常期使用）"""
    if not g.original_fixed_etf_pool:
        log.info("【固定池过滤】原始固定池为空，跳过过滤")
        return

    dynamic_threshold = g.avg_etf_money_threshold
    log.info(f"【固定池过滤】使用全局流动性门槛 = 日均{dynamic_threshold/1e4:.0f}万元")

    try:
        TRADE_DAYS_COUNT = 3
        h = get_history(TRADE_DAYS_COUNT, '1d', ['money'], g.original_fixed_etf_pool, fq='pre')
        if h.empty:
            log.warning("【固定池过滤】未能获取到固定池历史成交数据，跳过过滤")
            return

        h_reset = h.reset_index()
        total_money = h_reset.groupby('code')['money'].sum()
        avg_daily_money = total_money / TRADE_DAYS_COUNT
        qualified = avg_daily_money[avg_daily_money > dynamic_threshold]
        new_fixed_pool = qualified.index.tolist()

        removed = set(g.original_fixed_etf_pool) - set(new_fixed_pool)
        if removed:
            removed_info = [
                f"{get_security_name(code)}({code}) {avg_daily_money[code]/1e8:.2f}亿"
                for code in removed if code in avg_daily_money
            ]
            log.info(f"【固定池过滤】剔除低流动性ETF ({len(removed)}只): {removed_info}")

        g.fixed_etf_pool = new_fixed_pool
        sorted_qualified = qualified.sort_values(ascending=False)
        kept_info = [
            f"{get_security_name(code)}({code})日均{money/1e8:.2f}亿"
            for code, money in sorted_qualified.items()
        ]
        log.info(f"【固定池过滤】保留高流动性ETF ({len(new_fixed_pool)}只): {kept_info}")
    except Exception as e:
        log.warning(f"【固定池过滤】异常: {e}")


def update_sector_pool(context):
    """更新行业ETF动态池（正常期使用）"""
    log.info("=" * 70)
    log.info("【动态池更新】开始执行")

    if g.avg_etf_money_threshold is None:
        log.info("【动态池更新】阈值未初始化，立即计算")
        calculate_global_etf_threshold(context)

    # ========== 名称清理常量 ==========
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

    # ========== 第一步：获取所有ETF ==========
    try:
        all_funds = get_all_securities_ptrade()
    except Exception as e:
        log.warning(f"获取全市场基金列表失败: {e}")
        return

    etf_list = all_funds
    log.info(f"【动态池更新】全市场ETF总数: {len(etf_list)} 只")

    # ========== 第二步：分类筛选 ==========
    normal_etfs = []
    special_etfs = []
    special_group_map = {}
    excluded_count = 0
    special_excluded_count = 0
    special_excluded_list = []
    normal_excluded_list = []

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
            excluded_match = None
            for k in exclude_keywords:
                if k in name:
                    is_excluded = True
                    excluded_match = k
                    break

            if is_excluded:
                excluded_count += 1
                if is_special:
                    special_excluded_count += 1
                    special_excluded_list.append(f"{name}({code}) - 匹配: {excluded_match}")
                else:
                    normal_excluded_list.append(f"{name}({code}) - 匹配: {excluded_match}")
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

    log.info(f"【动态池更新】特别组分布: {group_counts}")
    log.info(f"【动态池更新】进入特别组: {len(special_etfs)} 只")
    if special_excluded_list:
        log.info(f"【动态池更新】特别组中被排除（宽基/债券等）: {special_excluded_count} 只")
    log.info(f"【动态池更新】进入普通组: {len(normal_etfs)} 只")
    if normal_excluded_list:
        log.info(f"【动态池更新】普通组中被排除（宽基/债券等）: {len(normal_excluded_list)} 只")
    log.info(f"【动态池更新】共计被排除ETF: {excluded_count} 只")

    # ========== 第三步：流动性筛选 ==========
    TRADE_DAYS_COUNT = 3
    dynamic_threshold = g.avg_etf_money_threshold

    def filter_by_liquidity(etf_codes, group_name):
        if not etf_codes:
            return [], 0, {}
        try:
            price_data = get_history(TRADE_DAYS_COUNT, '1d', ['money'], etf_codes, fq='pre')
            if price_data.empty:
                log.warning(f"【{group_name}】无法获取成交额数据")
                return [], len(etf_codes), {}
            price_data_reset = price_data.reset_index()
            total_money = price_data_reset.groupby('code')['money'].sum()
            avg_daily_money = total_money / TRADE_DAYS_COUNT
            qualified = avg_daily_money[avg_daily_money > dynamic_threshold]
            return qualified.sort_values(ascending=False).index.tolist(), len(etf_codes) - len(qualified), avg_daily_money.to_dict()
        except Exception as e:
            log.warning(f"【{group_name}】计算成交额异常: {e}")
            return [], len(etf_codes), {}

    normal_sorted, normal_filtered_out, normal_avg_money = filter_by_liquidity(normal_etfs, "普通组")
    special_sorted, special_filtered_out, special_avg_money = filter_by_liquidity(special_etfs, "特别组")

    log.info(f"【普通组】通过流动性筛选: {len(normal_sorted)} 只，过滤: {normal_filtered_out} 只")
    log.info(f"【特别组】通过流动性筛选: {len(special_sorted)} 只，过滤: {special_filtered_out} 只")

    if not normal_sorted and not special_sorted:
        log.info("【动态池更新】没有ETF满足流动性条件")
        g.dynamic_etf_pool = []
        return

    # ========== 第四步：名称清理和行业分组 ==========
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
        log.info(f"【动态池更新】清理后为空被剔除: 普通组 {normal_cleaned_empty_count} 只，特别组 {special_cleaned_empty_count} 只")
    log.info(f"【动态池更新】普通组行业分类完成: {len(normal_industry_groups)} 个类别")
    log.info(f"【动态池更新】特别组行业分类完成: {len(special_industry_groups)} 个类别")

    # ========== 第五步：每个行业选冠军 ==========
    final_pool_info = []
    for industry_key, items in normal_industry_groups.items():
        sorted_items = sorted(items, key=lambda x: x['money'], reverse=True)
        final_pool_info.append(sorted_items[0])
    for group_key, items in special_industry_groups.items():
        sorted_items = sorted(items, key=lambda x: x['money'], reverse=True)
        final_pool_info.append(sorted_items[0])

    # ========== 第六步：取前100只 ==========
    final_pool_info_sorted = sorted(final_pool_info, key=lambda x: x['money'], reverse=True)
    top_100 = final_pool_info_sorted[:100]
    g.dynamic_etf_pool = [item['code'] for item in top_100]

    log.info(f"【动态池更新】行业去重完成，合计{len(normal_industry_groups) + len(special_industry_groups)}个行业类别，取前100只")
    etf_display_list = []
    for item in top_100:
        group_flag = f"【{item.get('display_group', '普通')}】" if item.get('group_type') != '普通' else ""
        etf_display_list.append(f"{group_flag}{item['original_name']}({item['code']})日均{item['money']/1e8:.2f}亿 -> [{item['cleaned_name']}]")
    log.info(f"【动态池更新完成】热点资金涌入行业池(前{len(g.dynamic_etf_pool)}只): {etf_display_list}")


def daily_merge_etf_pools(context):
    """每日合并固定池和动态池（正常期使用）"""
    merged = list(set(g.fixed_etf_pool + g.dynamic_etf_pool))
    merged.sort()
    g.merged_etf_pool = merged
    log.info(f"【合并池】共{len(merged)}只ETF")


def check_positions(context):
    """五福盘前持仓检查"""
    for sec in list(context.portfolio.positions.keys()):
        sec_short = get_switch_code(sec)
        if sec_short in g.wf_owned:
            pos = context.portfolio.positions[sec_short]
            if pos.amount > 0:
                name = get_security_name(sec_short)
                log.info(f"📊 [五福] 持仓: {sec_short} {name} 量{pos.amount} 成本{pos.cost_basis:.3f}")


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


# ---------- 五福指标计算 ----------
def calculate_all_metrics_for_etf(context, etf_list):
    all_metrics = []
    for etf in etf_list:
        try:
            name = get_security_name(etf)
            lookback = max(g.lookback_days, g.volume_lookback, g.ma_lookback) + 20
            day_history = get_history(lookback + 10, '1d', ['close', 'volume'], etf, fq='pre')
            day_history = day_history.query("volume != 0")
            if day_history.empty or len(day_history) < g.lookback_days:
                continue

            current_data = get_current_data_ptrade(etf)
            if current_data is None:
                continue
            # 盘中临时停牌检查
            try:
                halt = get_stock_status(etf, 'HALT')
                if halt.get(get_switch_code(etf), False):
                    log.debug(f"🚫 [五福] {etf} {name} 盘中临时停牌，跳过计算")
                    continue
            except:
                pass
            current_price = current_data['last_price']
            close_vals = day_history['close'].values
            if len(close_vals) > lookback:
                close_vals = close_vals[-lookback:]
            price_series = np.append(close_vals, current_price)
            vol_vals = day_history['volume'].values

            # 动量得分（权重平方：W=weights²，五福7.0原版算法）
            recent_price_series = price_series[-(g.lookback_days + 1):]
            y = np.log(recent_price_series)
            x = np.arange(len(y))
            weights = np.linspace(1, 2, len(y))
            W = weights ** 2
            W_sum = np.sum(W)
            x_bar = np.sum(W * x) / W_sum
            y_bar = np.sum(W * y) / W_sum
            dx = x - x_bar; dy = y - y_bar
            variance_x = np.sum(W * dx ** 2)
            if variance_x == 0:
                momentum_score = 0; annualized_returns = 0; r_squared = 0
            else:
                slope = np.sum(W * dx * dy) / variance_x
                intercept = y_bar - slope * x_bar
                annualized_returns = math.exp(slope * 250) - 1
                y_pred = slope * x + intercept
                ss_res = np.sum(weights * (y - y_pred) ** 2)
                ss_tot = np.sum(weights * (y - np.mean(y)) ** 2)
                r_squared = 1 - ss_res / ss_tot if ss_tot else 0
                momentum_score = annualized_returns * r_squared

            # 成交量比
            volume_ratio = None
            valid_vols = vol_vals[vol_vals > 0]
            if len(valid_vols) >= g.volume_lookback:
                avg_vol = np.mean(valid_vols[-g.volume_lookback:])
                elapsed = minutes_from_today_930(context)
                elapsed = max(1, min(elapsed, 240))
                today_vol = 0
                try:
                    min_data = get_history(elapsed, '1m', ['volume'], etf, fq='pre', include=True)
                    if not min_data.empty:
                        today_vol = min_data['volume'].sum()
                except:
                    pass
                projected_vol = today_vol * (240.0 / elapsed) if today_vol > 0 else 0
                if avg_vol > 0 and projected_vol > 0:
                    volume_ratio = projected_vol / avg_vol

            # 近3日跌幅
            day_ratios = []
            passed_loss = True
            if len(price_series) >= 4:
                d1 = price_series[-1] / price_series[-2]
                d2 = price_series[-2] / price_series[-3]
                d3 = price_series[-3] / price_series[-4]
                day_ratios = [d1, d2, d3]
                if min(day_ratios) < g.loss:
                    passed_loss = False

            # 均线（走弱期过滤用）
            ma_value = np.mean(close_vals[-g.ma_lookback:]) if len(close_vals) >= g.ma_lookback else 0
            passed_ma = current_price > ma_value * g.ma_threshold if ma_value > 0 else False

            # 拉普拉斯滤波
            laplace_val = 0; laplace_slope = 0; passed_laplace = False
            if len(price_series) >= 10:
                try:
                    laplace_vals = laplace_filter(price_series, s=g.laplace_s_param)
                    if len(laplace_vals) >= 2:
                        laplace_val = laplace_vals[-1]
                        laplace_slope = (laplace_vals[-1] - laplace_vals[-2]) / laplace_vals[-2]
                        passed_laplace = (current_price > laplace_vals[-1] and laplace_slope > g.laplace_min_slope)
                except:
                    pass

            all_metrics.append({
                'etf': etf, 'etf_name': name, 'momentum_score': momentum_score,
                'annualized_returns': annualized_returns, 'r_squared': r_squared,
                'current_price': current_price, 'volume_ratio': volume_ratio,
                'day_ratios': day_ratios, 'ma_value': ma_value,
                'passed_momentum': g.min_score_threshold <= momentum_score <= g.max_score_threshold,
                'passed_r2': r_squared > g.r2_threshold,
                'passed_ma': passed_ma,
                'passed_volume': volume_ratio is not None and volume_ratio < g.volume_threshold,
                'passed_loss': passed_loss,
                'laplace_val': laplace_val, 'laplace_slope': laplace_slope,
                'passed_laplace': passed_laplace,
            })
        except Exception as e:
            log.debug(f"[五福] 指标计算 {etf} 失败: {e}")
            continue
    return all_metrics


def apply_filters(metrics_list):
    # 正常期：全过滤（风控3%）；走弱期(海外)：R² + MA20 + 风控4%（无成交量）
    if g.is_a_share_weak:
        _r2 = True
        _ma = True
        _vol = False
        _loss = True  # 走弱期用4%单独lambda
    else:
        _r2 = True
        _ma = False
        _vol = g.enable_volume_check
        _loss = True  # 正常期直接用passed_loss（3%）

    # 走弱期用4%跌幅
    def weak_loss(m):
        if not m['day_ratios']:
            return True
        return min(m['day_ratios']) >= 0.96

    steps = [
        ('动量得分', lambda m: m['passed_momentum'], True),
        ('R²', lambda m: m['passed_r2'], _r2),
        ('均线', lambda m: m['passed_ma'], _ma),
        ('成交量', lambda m: m['passed_volume'], _vol),
        ('短期风控', weak_loss if g.is_a_share_weak else lambda m: m['passed_loss'], _loss),
        ('拉普拉斯', lambda m: m['passed_laplace'], g.enable_laplace_filter),
    ]
    filtered = metrics_list[:]
    for name, condition, enabled in steps:
        if enabled:
            filtered = [m for m in filtered if condition(m)]
    return filtered


def get_final_ranked_etfs(context):
    """最终ETF筛选与排名"""
    all_metrics = []
    if not hasattr(g, 'merged_etf_pool') or not g.merged_etf_pool:
        log.warning("【动量计算】合并池为空，无法计算")
        return []

    etf_set = list(g.merged_etf_pool)
    combined_names_and_codes = [f"{get_security_name(code)}({code})" for code in etf_set]
    log.info(f"【动量得分计算】使用合并池，合计{len(etf_set)}只ETF，分别是: {combined_names_and_codes}")

    etf_set = filter_TSTT_stock(context, etf_set)
    all_metrics = calculate_all_metrics_for_etf(context, etf_set)

    if all_metrics is None:
        return []

    g.ranked_etfs_result = all_metrics

    for item in all_metrics:
        score = item.get('momentum_score')
        if pd.isna(score) or np.isnan(score):
            item['momentum_score'] = float('-inf')

    all_metrics.sort(key=lambda x: x.get('momentum_score', float('-inf')), reverse=True)

    # ---- 动态动量得分天花板 ----
    g.wf_dynamic_max_info = None  # 默认无调整
    if g.enable_dynamic_max_threshold:
        dynamic_max = _get_dynamic_max_threshold(all_metrics, g.max_score_threshold,
                                                  g.dynamic_max_low_water, g.dynamic_max_high_water)
        above_count = sum(1 for m in all_metrics if m.get('momentum_score', float('-inf')) > g.max_score_threshold)
        pct_above = above_count / len(all_metrics) * 100 if all_metrics else 0
        if dynamic_max > g.max_score_threshold:
            log.info("【动量天花板】%.1f%%(%d/%d)的标的超过固定上限%d，动态上限=%.2f ✅" %
                     (pct_above, above_count, len(all_metrics), g.max_score_threshold, dynamic_max))
            g.wf_dynamic_max_info = {
                'adjusted': True,
                'fixed_max': g.max_score_threshold,
                'dynamic_max': dynamic_max,
                'pct_above': pct_above,
                'above_count': above_count,
                'total_count': len(all_metrics),
            }
            for m in all_metrics:
                score = m.get('momentum_score', float('-inf'))
                m['passed_momentum'] = (g.min_score_threshold <= score <= dynamic_max)
        else:
            log.info("【动量天花板】%.1f%%(%d/%d)的标的超过固定上限%d，维持上限=%d" %
                     (pct_above, above_count, len(all_metrics), g.max_score_threshold, g.max_score_threshold))
            g.wf_dynamic_max_info = {
                'adjusted': False,
                'fixed_max': g.max_score_threshold,
                'dynamic_max': g.max_score_threshold,
                'pct_above': pct_above,
                'above_count': above_count,
                'total_count': len(all_metrics),
            }

    # === 第一步日志：所有ETF按动量得分排序（前30名） ===
    log_lines_step1 = ["", ">>> 第一步：所有ETF按动量得分从大到小排序 (仅展示前30名) <<<"]
    for m in all_metrics[:30]:
        def fmt_status(value_str, passed):
            return f"{value_str} {'✅' if passed else '❌'}"

        original_score = m.get('momentum_score')
        if original_score == float('-inf'):
            mom_score_str = "nan"; mom_passed = False
        else:
            mom_score_str = f"{original_score:.4f}" if not pd.isna(original_score) else "nan"
            mom_passed = m['passed_momentum']

        r2_str = f"{m['r_squared']:.3f}" if not pd.isna(m['r_squared']) else "nan"
        r2 = fmt_status(f"R²: {r2_str}", m['passed_r2'])
        ma_str = f"MA{g.ma_lookback}: {m['ma_value']:.2f}" if m['ma_value'] else "MA:N/A"
        ma = fmt_status(f"均线: 当前价{m['current_price']:.2f} vs {ma_str}", m['passed_ma'])
        vol_val = f"{m['volume_ratio']:.2f}" if m['volume_ratio'] is not None else "N/A"
        vol = fmt_status(f"成交量比值: {vol_val}", m['passed_volume'])
        min_ratio = min(m['day_ratios']) if m['day_ratios'] else 'N/A'
        loss_val = f"{min_ratio:.4f}" if isinstance(min_ratio, float) and not pd.isna(min_ratio) else str(min_ratio)
        loss = fmt_status(f"短期风控（近3日最低比值）: {loss_val}", m['passed_loss'])
        laplace_str = f"拉普拉斯滤波值: {m['laplace_val']:.4f}, 斜率: {m['laplace_slope']:.4f}"
        laplace = fmt_status(laplace_str, m['passed_laplace'])

        line = (
            f"{m['etf']} {m['etf_name']}: "
            f"{fmt_status(f'动量得分: {mom_score_str}', mom_passed)} ，"
            f"{r2}，"
            f"{ma}，"
            f"{vol}，"
            f"{loss}，"
            f"{laplace}"
        )
        log_lines_step1.append(line)

    final_list = apply_filters(all_metrics)
    for item in final_list:
        score = item.get('momentum_score')
        if pd.isna(score) or np.isnan(score):
            item['momentum_score'] = float('-inf')
    final_list.sort(key=lambda x: x.get('momentum_score', float('-inf')), reverse=True)

    top_10_final = final_list[:10]

    # === 第二步日志：过滤后前10名 ===
    log_lines_step2 = ["", ">>> 第二步：符合全部过滤条件的ETF按动量得分从大到小排序 (前10名) <<<"]
    if top_10_final:
        for m in top_10_final:
            def fmt_status2(value_str, passed):
                return f"{value_str} {'✅' if passed else '❌'}"

            original_score = m.get('momentum_score')
            if original_score == float('-inf'):
                mom_score_str = "nan"; mom_passed = False
            else:
                mom_score_str = f"{original_score:.4f}" if not pd.isna(original_score) else "nan"
                mom_passed = m['passed_momentum']

            mom = fmt_status2(f"动量得分: {mom_score_str}", mom_passed)
            r2_str = f"{m['r_squared']:.3f}" if not pd.isna(m['r_squared']) else "nan"
            r2 = fmt_status2(f"R²: {r2_str}", m['passed_r2'])
            ma_str = f"MA{g.ma_lookback}: {m['ma_value']:.2f}" if m['ma_value'] else "MA:N/A"
            ma = fmt_status2(f"均线: 当前价{m['current_price']:.2f} vs {ma_str}", m['passed_ma'])
            vol_val = f"{m['volume_ratio']:.2f}" if m['volume_ratio'] is not None else "N/A"
            vol = fmt_status2(f"成交量比值: {vol_val}", m['passed_volume'])
            min_ratio = min(m['day_ratios']) if m['day_ratios'] else 'N/A'
            loss_val = f"{min_ratio:.4f}" if isinstance(min_ratio, float) and not pd.isna(min_ratio) else str(min_ratio)
            loss = fmt_status2(f"短期风控（近3日最低比值）: {loss_val}", m['passed_loss'])
            laplace_str = f"拉普拉斯滤波值: {m['laplace_val']:.4f}, 斜率: {m['laplace_slope']:.4f}"
            laplace = fmt_status2(laplace_str, m['passed_laplace'])

            line = (
                f"{m['etf']} {m['etf_name']}: "
                f"{mom} ，"
                f"{r2}，"
                f"{ma}，"
                f"{vol}，"
                f"{loss}，"
                f"{laplace}"
            )
            log_lines_step2.append(line)
    else:
        log_lines_step2.append("（无符合条件的ETF）")

    log_lines_step2.append("==================================================")

    # === 第三步：按得分阈值选择候选池 ===
    log_lines_step3 = []
    if len(top_10_final) >= g.holdings_num:
        reference_score = top_10_final[g.holdings_num - 1]['momentum_score']
        ratio = g.score_threshold_ratio if not g.is_a_share_weak else 1.0
        score_threshold = reference_score * ratio
        log_lines_step3.append(f">>> 第三步：选取动量得分 ≥ 第{g.holdings_num}名 ({top_10_final[g.holdings_num - 1]['etf_name']}) 得分 {reference_score:.4f} × {ratio} = {score_threshold:.4f} 的ETF <<<")
        candidate_pool = [item for item in top_10_final if item.get('momentum_score', float('-inf')) >= score_threshold]
    else:
        log_lines_step3.append(f">>> 第三步：前10名不足{g.holdings_num}只，全部作为候选池 <<<")
        candidate_pool = top_10_final[:]
    log_lines_step3.append(f"【候选池】共{len(candidate_pool)}只ETF：")
    for i, item in enumerate(candidate_pool):
        log_lines_step3.append(f"  {i+1}. {item['etf_name']}({item['etf']}) 得分: {item.get('momentum_score', 0):.4f}")

    # === 第四步：结合当前持仓进行调整（同五福5.4） ===
    log_lines_step4 = []
    log_lines_step4.append("")
    log_lines_step4.append(">>> 第四步：结合当前持仓进行调整 <<<")
    current_holdings = []
    for sec in list(context.portfolio.positions.keys()):
        sec_short = get_switch_code(sec)
        pos = context.portfolio.positions[sec_short] if sec_short in context.portfolio.positions else None
        if pos and pos.amount > 0:
            current_holdings.append(sec_short)
    log_lines_step4.append(f"当前持仓ETF：{current_holdings}")

    candidate_dict = {item['etf']: item for item in candidate_pool}
    retained = [candidate_dict[etf] for etf in current_holdings if etf in candidate_dict]
    log_lines_step4.append(f"其中存在于候选池中的持仓ETF：{[item['etf'] for item in retained]}")

    if len(retained) >= g.holdings_num:
        retained_sorted = sorted(retained, key=lambda x: x.get('momentum_score', float('-inf')), reverse=True)
        target_list = retained_sorted[:g.holdings_num]
        log_lines_step4.append(f"保留的持仓ETF数量({len(retained)})超过目标持仓数({g.holdings_num})，将从保留的ETF中按动量得分取前{g.holdings_num}只作为最终目标。")
    else:
        need = g.holdings_num - len(retained)
        remaining_pool = [item for item in candidate_pool if item['etf'] not in {r['etf'] for r in retained}]
        additional = remaining_pool[:need]
        target_list = retained + additional
        log_lines_step4.append(f"保留持仓ETF {len(retained)}只，还需补充{need}只。")
        if retained:
            log_lines_step4.append("保留的ETF（按原有顺序）：")
            for item in retained:
                log_lines_step4.append(f"  {item['etf_name']}({item['etf']})")
        if additional:
            log_lines_step4.append("补充的ETF（按动量得分排序）：")
            for i, item in enumerate(additional):
                log_lines_step4.append(f"  {i+1}. {item['etf_name']}({item['etf']}) 得分: {item.get('momentum_score', 0):.4f}")

    log_lines_step4.append(f"【最终目标】共{len(target_list)}只ETF：")
    for i, item in enumerate(target_list):
        log_lines_step4.append(f"  {i+1}. {item['etf_name']}({item['etf']})")
    log_lines_step4.append("==================================================")

    g.wf_filtered_top10 = top_10_final  # 存下来，邮件用
    log.info(f"[排名] wf_filtered_top10 设置完成，共 {len(top_10_final)} 只ETF")
    full_log = "\n".join(log_lines_step1 + log_lines_step2 + log_lines_step3 + log_lines_step4)
    log.info(full_log)
    return target_list


def unified_rotation_trade(context):
    """统一调仓（13:10）：七星+五福一起排名 → 清仓 → 买入 → 发综合邮件"""
    today = context.blotter.current_dt.date()
    reserve = getattr(g, 'reserve_money', 0)
    total = max(0, context.portfolio.portfolio_value - reserve)

    # ========== 走弱期：重置合并池为过滤后全球池 ==========
    if g.is_a_share_weak:
        if hasattr(g, 'filtered_global_pool') and g.filtered_global_pool:
            g.merged_etf_pool = list(set(g.filtered_global_pool))
        else:
            g.merged_etf_pool = list(set(g.global_etf_pool))
        g.merged_etf_pool.sort()
        log.info(f"🔴 【大A走弱期】使用过滤后全球/海外ETF池，共{len(g.merged_etf_pool)}只")
    else:
        log.info(f"🟢 【大A正常期】使用合并池，共{len(g.merged_etf_pool)}只")

    # ========== 1. 获取排名 ==========
    shared_codes = g.qx_owned & g.wf_owned

    # --- 七星 ---
    old_qx_owned = set(g.qx_owned)  # 保存昨日归属，涨停检查用
    qx_ranked = []; qx_target = None
    if g.mode != 'wf_only':
        g.qx_rankings_cache = {'date': today, 'data': qx_get_ranked_etfs(context)}
        qx_ranked = g.qx_rankings_cache['data']
        # 过滤当日禁回补标的
        if getattr(g, 'qx_enable_reentry_block', False) and getattr(g, 'qx_reentry_blocked_today', None):
            qx_ranked = [m for m in qx_ranked if m['etf'] not in g.qx_reentry_blocked_today]
        g.qx_owned.clear()
        # 打印七星排名前5
        log.info("=== [七星] ETF排名前5 ===")
        for idx, m in enumerate(qx_ranked[:5]):
            score_str = f"{m['score']:.4f}" if m.get('score', float('-inf')) != float('-inf') else "nan"
            premium_str = f" 溢价率{m['premium_rate']*100:.1f}%" if m.get('premium_rate') is not None else ""
            log.info(f"  排名{idx+1}: {m['etf']} {m['etf_name']} 得分{score_str} 年化{m['annualized_returns']*100:.2f}% R²={m['r_squared']:.4f}{premium_str}")
        for m in qx_ranked[:1]:
            if m['score'] >= g.qx_min_score_threshold:
                qx_target = m

    # --- 五福 ---
    old_wf_owned = set(g.wf_owned)  # 保存昨日归属，涨停检查用
    wf_ranked = []; wf_ranked_all = []; wf_target = None
    if g.mode != 'qx_only':
        wf_ranked = get_final_ranked_etfs(context)
        wf_ranked_all = g.ranked_etfs_result
        # 过滤当日禁回补标的
        if getattr(g, 'qx_enable_reentry_block', False) and getattr(g, 'qx_reentry_blocked_today', None):
            wf_ranked = [m for m in wf_ranked if m['etf'] not in g.qx_reentry_blocked_today]
        wf_target = wf_ranked[0] if wf_ranked else None
        g.wf_owned.clear()

    # ========== 2. 确定目标和预算 ==========
    qx_code = qx_target['etf'] if qx_target else None
    wf_code = wf_target['etf'] if wf_target else None
    qx_ratio = 1.0 if g.mode == 'qx_only' else 0.5
    wf_ratio = 1.0 if g.mode == 'wf_only' else 0.5

    if qx_code and wf_code and qx_code == wf_code:
        budget = total * 0.995
        targets = [(qx_code, budget, '七星+五福(同上)')]
    else:
        targets = []
        if qx_code:
            targets.append((qx_code, total * qx_ratio * 0.995, '七星'))
        if wf_code and wf_code != qx_code:
            targets.append((wf_code, total * wf_ratio * 0.995, '五福'))

    # ========== 2.5 涨停检查：目标涨停→保留旧持仓不换仓 ==========
    for idx in reversed(range(len(targets))):
        etf, budget, who = targets[idx]
        cur_data = get_current_data_ptrade(etf)
        if cur_data and cur_data['last_price'] >= cur_data['high_limit']:
            log.info(f"🚫 [{who}] 目标{etf}涨停，无法买入，取消换仓")
            old_owned = old_qx_owned if '七星' in who else old_wf_owned
            found_old = False
            for sec in list(context.portfolio.positions.keys()):
                sec_short = get_switch_code(sec)
                if sec_short in old_owned and context.portfolio.positions[sec_short].amount > 0:
                    targets[idx] = (sec_short, budget, who)
                    # 同步更新 qx_code / wf_code，供后续清仓shared_codes分道逻辑使用
                    if '七星+五福' in who:
                        qx_code = sec_short; wf_code = sec_short
                    elif '七星' in who:
                        qx_code = sec_short
                    elif '五福' in who:
                        wf_code = sec_short
                    found_old = True
                    break
            if not found_old:
                targets.pop(idx)
                if '七星+五福' in who:
                    qx_code = None; wf_code = None
                elif '七星' in who:
                    qx_code = None
                elif '五福' in who:
                    wf_code = None

    target_codes = set(t[0] for t in targets)

    # ========== 3. 清仓 ==========
    for sec in list(context.portfolio.positions.keys()):
        sec_short = get_switch_code(sec)
        pos = context.portfolio.positions[sec_short]
        if pos.amount <= 0:
            continue
        if sec_short not in target_codes:
            # 两边都不再要 → 全卖
            smart_order_target_value(sec_short, 0, context)
        elif sec_short in shared_codes:
            both_still_want_this = (qx_code == sec_short and wf_code == sec_short)
            if not both_still_want_this:
                # 一边还想要、一边走了 → 卖一半
                current_mv = pos.amount * pos.last_sale_price
                half_target = current_mv * 0.5
                log.info(f"🔀 共享持仓分道: {sec_short} 昨共享今分拆，保留一半 → 目标{half_target:,.0f}")
                smart_order_target_value(sec_short, half_target, context)

    # ========== 4. 等待卖出成交 ==========
    if targets:
        import time as time_mod
        # 先等卖出订单成交，确保资金到账
        for wait_attempt in range(10):
            time_mod.sleep(3)
            # 检查还有没有未成交的卖出
            pending_sells = []
            for sec in list(context.portfolio.positions.keys()):
                sec_short = get_switch_code(sec)
                pos = context.portfolio.positions[sec_short]
                if sec_short not in target_codes and pos.amount > 0:
                    if pos.enable_amount > 0:  # 有可卖数量=之前没卖掉
                        pending_sells.append(sec_short)
            if not pending_sells:
                log.info("✅ 所有卖出订单已成交，资金到账，开始买入")
                break
            if wait_attempt % 5 == 0:
                log.info(f"⏳ 等待卖出成交... 剩余{len(pending_sells)}只待卖出")
        else:
            log.warning("⚠️ 卖出订单超时未全部成交，以当前现金继续")

    # ========== 5. 买入（每次以现金为上限下单，但不到budget不停止） ==========
    if targets:
        for attempt in range(30):
            time_mod.sleep(3)
            all_ok = True
            for etf, budget, who in targets:
                etf_code = get_switch_code(etf)
                current_val = 0
                if etf_code in context.portfolio.positions:
                    p = context.portfolio.positions[etf_code]
                    if p.amount > 0:
                        current_val = p.amount * p.last_sale_price
                # --- 停止条件：持仓达到预算的90% ---
                if current_val >= budget * 0.90:
                    continue
                # --- 现金不够 → 跳过本轮，等下一轮（不提前退出）---
                if context.portfolio.cash < 500:
                    if attempt % 5 == 0:
                        log.info(f"⏳ [{who}] 预算{budget:.0f} 持仓{current_val:.0f} 现金{context.portfolio.cash:.0f} 等待资金到账...")
                    all_ok = False
                    continue
                # --- 下单目标 = min(budget, 当前现金)，不超现金但也不截断停止判断 ---
                target_val = min(budget, context.portfolio.cash + current_val)
                log.info(f"💰 [{who}] 预算{budget:.0f} 持仓{current_val:.0f} 现金{context.portfolio.cash:.0f} 目标买入{target_val:.0f}")
                success = smart_order_target_value(etf, target_val, context)
                if success:
                    if '七星' in who: g.qx_owned.add(etf_code)
                    if '五福' in who: g.wf_owned.add(etf_code)
                else:
                    cur_data = get_current_data_ptrade(etf)
                    if cur_data and cur_data['last_price'] >= cur_data['high_limit']:
                        continue
                    all_ok = False
            if all_ok:
                log.info("✅ 所有买入目标已达预算")
                break
        else:
            log.warning("⚠️ 买入轮询超时，未全部达到预算")

    # 记录当前持仓股数
    for sec in list(context.portfolio.positions.keys()):
        sec_short = get_switch_code(sec)
        pos = context.portfolio.positions[sec_short]
        if pos.amount > 0:
            if '七星' in str(targets) and sec_short == qx_code: g.qx_owned.add(sec_short)
            if '五福' in str(targets) and sec_short == wf_code: g.wf_owned.add(sec_short)

    # ========== 5. 综合邮件 ==========
    try:
        # 日期 & 状态头
        date_str = context.blotter.current_dt.strftime('%Y-%m-%d')
        market_status = '🔴 走弱期' if g.is_a_share_weak else '🟢 正常期'
        if g.is_a_share_weak:
            active_filters = '动量得分 + R² + 均线(MA{g.ma_lookback}) + 短期风控'
            pool_desc = f'海外池({len(g.merged_etf_pool)}只)'
        else:
            active_filters = '动量得分 + R² + 成交量比 + 短期风控'
            pool_desc = f'合并池({len(g.merged_etf_pool)}只)'

        # 当前持仓
        current_positions = []
        for sec in list(context.portfolio.positions.keys()):
            sec_short = get_switch_code(sec)
            pos = context.portfolio.positions[sec_short]
            if pos.amount > 0:
                mv = pos.amount * pos.last_sale_price
                who = ''
                if sec_short in g.qx_owned: who = '七星'
                elif sec_short in g.wf_owned: who = '五福'
                elif sec_short in g.qx_etf_pool or sec_short in g.qx_jingxuan_pool or sec_short == g.qx_defensive_etf: who = '七星'
                elif sec_short in g.fixed_etf_pool: who = '五福'
                current_positions.append((sec_short, get_security_name(sec_short), pos.amount, pos.cost_basis, mv, who))

        sell_actions = []
        for sec_short, name, amt, cost, mv, who in current_positions:
            if sec_short not in target_codes:
                sell_actions.append((sec_short, name, amt, mv, who))

        buy_actions = []
        for etf, budget, who in targets:
            etf_code = get_switch_code(etf)
            current_mv = 0
            for sec_short, name, amt, cost, mv, w in current_positions:
                if sec_short == etf_code:
                    current_mv = mv
                    break
            actual_target = min(budget, context.portfolio.cash + current_mv)
            buy_actions.append((etf, etf_code, get_security_name(etf), budget, actual_target, current_mv, who))

        qx_budget = qx_ratio * total * 0.995 if not (qx_code and wf_code and qx_code == wf_code) else total * 0.995
        wf_budget = wf_ratio * total * 0.995 if not (qx_code and wf_code and qx_code == wf_code) else total * 0.995

        # ====== 拼接邮件 ======
        mail = ""
        # 头部摘要
        mail += f"═══════════════════════════════════════\n"
        mail += f"  📊 双翼凌霄 v5.0 · {date_str}\n"
        mail += f"  {market_status} | {pool_desc}\n"
        mail += f"  {active_filters}\n"
        mail += f"═══════════════════════════════════════\n\n"

        # 资产概览
        total_pos_mv = sum(mv for _, _, _, _, mv, _ in current_positions)
        mail += f"【资产概览】\n"
        mail += f"  总资产: {context.portfolio.portfolio_value:,.0f}  现金: {context.portfolio.cash:,.0f}  持仓市值: {total_pos_mv:,.0f}\n\n"

        # 当前持仓
        mail += "【当前持仓】\n"
        if current_positions:
            for sec_short, name, amt, cost, mv, who in current_positions:
                pct = mv / total_pos_mv * 100 if total_pos_mv > 0 else 0
                profit = (mv / (amt * cost) - 1) * 100 if amt > 0 and cost > 0 else 0
                mail += f"  [{who}] {name} {amt}股 成本{cost:.3f} 市值{mv:,.0f} ({pct:.0f}%) {'+' if profit>=0 else ''}{profit:.1f}%\n"
        else:
            mail += "  空仓\n"
        mail += "\n"

        # 七星排名
        mail += "【七星排名 · 前5】\n"
        if qx_ranked:
            for idx, m in enumerate(qx_ranked[:5]):
                marker = '★' if m == qx_target else ' '
                mail += f"  {marker}{idx+1}. {m['etf_name']}({m['etf']}) 得分{m['score']:.4f} 年化{m['annualized_returns']*100:+.1f}% R²={m['r_squared']:.3f}\n"
        else:
            mail += "  无符合条件的ETF\n"
        mail += "\n"

        # 五福排名
        mail += f"【五福排名 · {'走弱期' if g.is_a_share_weak else '正常期'} · {pool_desc}】\n"
        if g.is_a_share_weak:
            mail += f"  专属过滤: 均线(MA{g.ma_lookback}×{g.ma_threshold}) 替代 R²\n"
        else:
            mail += f"  专属过滤: R² > {g.r2_threshold}\n"
        mail += f"  通用过滤: 动量得分[{g.min_score_threshold},{g.max_score_threshold}] + 量比<{g.volume_threshold} + 风控≥{g.loss} + 拉普拉斯\n"

        # 动量天花板信息
        wf_dynamic_info = getattr(g, 'wf_dynamic_max_info', None)
        if wf_dynamic_info:
            if wf_dynamic_info['adjusted']:
                mail += f"  📈 今日动量上限: 固定{g.min_score_threshold}~{wf_dynamic_info['fixed_max']} → 动态调整至~{wf_dynamic_info['dynamic_max']:.2f}"
                mail += f" (超上限占比{wf_dynamic_info['pct_above']:.1f}%, {wf_dynamic_info['above_count']}/{wf_dynamic_info['total_count']})\n"
            else:
                mail += f"  今日动量上限: ~{wf_dynamic_info['dynamic_max']} (无调整, 超上限占比{wf_dynamic_info['pct_above']:.1f}%)\n"

        # 过滤前排名 (前8)
        mail += "\n  ── 过滤前 ──\n"
        if wf_ranked_all:
            for idx, m in enumerate(wf_ranked_all[:8]):
                score_str = f"{m.get('momentum_score', 0):.4f}" if m.get('momentum_score') != float('-inf') else "nan"
                r2_str = f"{m['r_squared']:.3f}" if not pd.isna(m['r_squared']) else "nan"
                vol_val = f"{m['volume_ratio']:.2f}" if m['volume_ratio'] is not None else "N/A"
                min_ratio = min(m['day_ratios']) if m['day_ratios'] else 'N/A'
                loss_val = f"{min_ratio:.4f}" if isinstance(min_ratio, float) and not pd.isna(min_ratio) else str(min_ratio)
                ma_str = f"MA{m['ma_value']:.2f}" if m['ma_value'] else "N/A"
                laplace = f"斜率{m['laplace_slope']:.4f}"
                # 根据走弱/正常期展示不同关键字段
                if g.is_a_share_weak:
                    extra = f"均线:{ma_str} 拉普:{laplace}"
                else:
                    extra = f"R²:{r2_str} 拉普:{laplace}"
                mail += f"  {idx+1}. {m['etf_name']}({m['etf']}) 得分:{score_str} {extra} 量比:{vol_val} 风控:{loss_val}\n"
        else:
            mail += "  无\n"

        # 过滤后排名 (前4)
        mail += "\n  ── 过滤后 ──\n"
        wf_filtered = g.wf_filtered_top10 if hasattr(g, 'wf_filtered_top10') else wf_ranked
        log.info(f"[邮件] 过滤后 wf_filtered 共 {len(wf_filtered) if wf_filtered else 0} 只ETF")
        if wf_filtered:
            for idx, m in enumerate(wf_filtered[:4]):
                score_str = f"{m.get('momentum_score', 0):.4f}" if m.get('momentum_score') != float('-inf') else "nan"
                r2_ok = '✅' if m['passed_r2'] else '❌'
                ma_ok = '✅' if m['passed_ma'] else '❌'
                vol_ok = '✅' if m['passed_volume'] else '❌'
                loss_ok = '✅' if m['passed_loss'] else '❌'
                laplace_ok = '✅' if m['passed_laplace'] else '❌'
                mom_ok = '✅' if m['passed_momentum'] else '❌'
                if g.is_a_share_weak:
                    filter_line = f"动量{mom_ok} 均线{ma_ok} 量比{vol_ok} 风控{loss_ok} 拉普{laplace_ok}"
                else:
                    filter_line = f"动量{mom_ok} R²{r2_ok} 量比{vol_ok} 风控{loss_ok} 拉普{laplace_ok}"
                mail += f"  {idx+1}. {m['etf_name']}({m['etf']}) 得分:{score_str}\n     {filter_line}\n"
        else:
            mail += "  无符合条件的ETF\n"

        if wf_target:
            mail += f"\n  ★ 五福目标: {wf_target['etf_name']}({wf_target['etf']}) 预算{wf_budget:,.0f}\n"
        else:
            mail += f"\n  ★ 五福目标: 空仓\n"
        mail += "\n"

        # 今日调仓动作
        mail += "【今日调仓】\n"
        has_action = False
        if sell_actions:
            has_action = True
            for sec_short, name, amt, mv, who in sell_actions:
                mail += f"  🔴 卖出 [{who}] {name} {amt}股 约{mv:,.0f}\n"
        for etf, etf_code, name, budget, actual_target, current_mv, who in buy_actions:
            need_buy = max(0, actual_target - current_mv)
            if need_buy > 500:
                has_action = True
                mail += f"  🟢 买入 [{who}] {name} 目标{actual_target:,.0f} 需买{need_buy:,.0f}\n"
            elif need_buy < -500:
                has_action = True
                mail += f"  🟡 减仓 [{who}] {name} 目标{actual_target:,.0f} 需卖{abs(need_buy):,.0f}\n"
            else:
                mail += f"  ⚪ 持有 [{who}] {name} 已有{current_mv:,.0f} 已达标\n"
                has_action = True  # 持有也算信息
        if not has_action:
            mail += "  无调仓\n"

        send_trade_email(subject=f"📊 双翼凌霄 {date_str} {'走弱' if g.is_a_share_weak else '正常'}", content=mail)
    except Exception as e:
        log.warning(f"综合邮件生成异常: {e}")


# ---------- 止损 ----------
def minute_level_stop_loss(context):
    if not g.use_fixed_stop_loss:
        return
    # 时间窗口过滤（同五福5.4，避开开盘剧烈波动和盘中窄幅期）
    current_time = context.blotter.current_dt.strftime('%H:%M')
    if not (('09:40' < current_time < '10:29') or ('10:40' < current_time < '11:30') or ('13:00' < current_time < '14:57')):
        return
    for security in list(context.portfolio.positions.keys()):
        sec_short = get_switch_code(security)
        if sec_short not in g.wf_owned:
            continue
        pos = context.portfolio.positions[sec_short]
        if pos.amount <= 0 or pos.enable_amount <= 0:
            continue
        cur_data = get_current_data_ptrade(sec_short)
        if cur_data is None:
            continue
        current_price = cur_data['last_price']
        cost_price = pos.cost_basis
        if current_price <= 0 or cost_price <= 0:
            continue
        if current_price <= cost_price * g.fixedStopLossThreshold:
            name = get_security_name(sec_short)
            loss_pct = (current_price / cost_price - 1) * 100
            log.info(f"🚨 [五福] 固定止损: {sec_short} {name} 亏损{loss_pct:.2f}%")
            success = smart_order_target_value(sec_short, 0, context, owned=g.wf_owned)
            if success:
                g.wf_owned.discard(sec_short)
                if getattr(g, 'qx_enable_reentry_block', False):
                    qx_add_reentry_block(sec_short)
            send_trade_email(
                subject=f"⚠️ 五福固定止损: {name}",
                content=f"触发固定比例止损\n标的: {name} ({sec_short})\n成本: {cost_price:.3f}\n现价: {current_price:.3f}\n亏损: {loss_pct:.2f}%"
            )


def minute_level_pct_stop_loss(context):
    if not g.use_pct_stop_loss:
        return
    # 时间窗口过滤（同五福5.4）
    current_time = context.blotter.current_dt.strftime('%H:%M')
    if not (('09:40' < current_time < '10:29') or ('10:40' < current_time < '11:30') or ('13:00' < current_time < '14:57')):
        return
    for security in list(context.portfolio.positions.keys()):
        sec_short = get_switch_code(security)
        if sec_short not in g.wf_owned:
            continue
        pos = context.portfolio.positions[sec_short]
        if pos.amount <= 0 or pos.enable_amount <= 0:
            continue
        cur_data = get_current_data_ptrade(sec_short)
        if cur_data is None:
            continue
        current_price = cur_data['last_price']
        yesterday_close = cur_data.get('pre_close', 0)
        if yesterday_close <= 0 or current_price <= 0:
            continue
        if current_price <= yesterday_close * g.pct_stop_loss_threshold:
            name = get_security_name(sec_short)
            daily_loss = (current_price / yesterday_close - 1) * 100
            log.info(f"🚨 [五福] 当日跌幅止损: {sec_short} {name} 跌幅{daily_loss:.2f}%")
            success = smart_order_target_value(sec_short, 0, context, owned=g.wf_owned)
            if success:
                g.wf_owned.discard(sec_short)
                if getattr(g, 'qx_enable_reentry_block', False):
                    qx_add_reentry_block(sec_short)
            send_trade_email(
                subject=f"⚠️ 五福当日跌幅止损: {name}",
                content=f"触发当日跌幅止损\n标的: {name} ({sec_short})\n昨收: {yesterday_close:.3f}\n现价: {current_price:.3f}\n跌幅: {daily_loss:.2f}%"
            )


def reset_daily_flags(context):
    g.cache_date = None
    g.yesterday_close_cache = {}
    log.info("🔄 [五福] 收盘缓存重置完成")


# ============================================================
# 四、共享函数：智能下单 + 邮件 + Ptrade工具
# ============================================================

def smart_order_target_value(security, target_value, context, owned=None):
    current_data = get_current_data_ptrade(security)
    if current_data is None:
        return False
    security_name = get_security_name(security)

    halt_status = get_stock_status(security, 'HALT')
    if halt_status.get(get_switch_code(security), False):
        log.info(f"{security} {security_name}: 今日停牌，跳过交易")
        return False
    # 盘中临时停牌检测：最近10分钟成交量全为0 → 视为盘中停牌（get_stock_status只反映早盘状态）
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
    if own_code in context.portfolio.positions:
        current_position = context.portfolio.positions[own_code]
    else:
        current_position = None
    if owned is not None:
        current_amount = current_position.amount if (current_position and own_code in owned) else 0
    else:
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

    min_money = getattr(g, 'qx_min_money', 5000)
    if security in getattr(g, 'fixed_etf_pool', []):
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
            if security in g.fixed_etf_pool:
                g.positions[security] = target_amount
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
    """发送邮件通知"""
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


def get_current_data_ptrade(stock):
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
    """批量获取行情快照（替代循环内逐只调get_current_data_ptrade）"""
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


def get_switch_code(code):
    if "XSHG" in code:
        return code.replace("XSHG", "SS")
    elif "XSHE" in code:
        return code.replace("XSHE", "SZ")
    elif "SS" in code or "SZ" in code:
        return code
    else:
        return code


def filter_TSTT_stock(context, stock_list):
    result_halt = get_stock_status(stock_list, query_type='HALT')
    stock_list = [stock for stock in stock_list if not result_halt.get(get_switch_code(stock), False)]
    result_st = get_stock_status(stock_list, query_type='ST')
    stock_list = [stock for stock in stock_list if not result_st.get(get_switch_code(stock), False)]
    result_delisting = get_stock_status(stock_list, query_type='DELISTING')
    stock_list = [stock for stock in stock_list if not result_delisting.get(get_switch_code(stock), False)]
    return stock_list


def minutes_from_today_930(context):
    now = context.blotter.current_dt
    today_930 = datetime(now.year, now.month, now.day, 9, 30)
    if now < today_930:
        return 0
    delta = (now - today_930).total_seconds() / 60
    if now.hour >= 13:
        delta -= 90
    return max(0, int(delta))


def get_security_name(security):
    try:
        name = get_stock_name(security)
        return name[security]
    except:
        return "未知"


def check_defensive_etf_available(context):
    try:
        data = get_current_data_ptrade(g.defensive_etf)
        if data is None:
            return False
        halt = get_stock_status(g.defensive_etf, 'HALT')
        if halt.get(get_switch_code(g.defensive_etf), False):
            return False
        if data['last_price'] >= data['high_limit'] or data['last_price'] <= data['low_limit']:
            return False
        return True
    except:
        return True


# ---------- 数学工具函数 ----------
def calculate_rsi(close, period=14):
    try:
        if len(close) < period + 1:
            return None
        deltas = np.diff(close)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        avg_gain = np.mean(gains[-period:])
        avg_loss = np.mean(losses[-period:])
        if avg_loss == 0:
            return 100
        return 100 - (100 / (1 + avg_gain / avg_loss))
    except:
        return None


def laplace_filter(price, s=0.05):
    alpha = 1 - np.exp(-s)
    L = np.zeros(len(price))
    L[0] = price[0]
    for t in range(1, len(price)):
        L[t] = alpha * price[t] + (1 - alpha) * L[t - 1]
    return L


def trade(context):
    pass