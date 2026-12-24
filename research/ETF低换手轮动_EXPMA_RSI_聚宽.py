# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════════════════════════
 ETF 单持仓轮动策略 · EXPMA(5/20) 金叉 + 斜率打分
═══════════════════════════════════════════════════════════════════════════

【本版关键设定】
  · 单持仓：hold_num = 1，资金全押
  · 入场看 EXPMA 金叉 + 慢线斜率为正
  · **每日死叉止损**：持仓死叉当天就卖，不等换仓日
  · **每月换仓 + 缓冲带**：每月第一个交易日重新评估，
    但已持仓的排名还在前 hold_num×buffer_mult 名内就继续拿（不换）
  · 打分只用两个斜率因子（不用收益率动量、不用波动率惩罚）

⚠️ 单持仓 ⇒ 收益弹性最大、回撤也最大。务必先看回测最大回撤是否可接受。

【策略思路】
  在 66 只 ETF 池中，每月筛出「EXPMA5 在 EXPMA20 上方 且 MA20 斜率向上」的标的，
  再用两个斜率因子打分；持有第 1 名，持有期间每天查死叉，死叉即卖。
  下次月换仓时若它还在前 2 名内就继续拿，否则换成更强的。

【买入条件（硬门槛，两个都要满足）】
  1) EXPMA5 > EXPMA20
     —— 快线在慢线上方，即处于金叉状态。
     —— 死叉（EXPMA5 ≤ EXPMA20）的标的直接剔除，已持仓的会被卖出。

  2) MA20 斜率 > 0
     —— 20日均线向上，代表中长期趋势健康。

  ⚠️ 注意这里两条用的是不同的线：
     金叉看 EXPMA（反应快），斜率看 MA（与项目口径一致）。
     这是刻意设计，不是笔误 —— 理由见下方「斜率口径」。

【评分（两个因子，等权）】
  因子1：20日斜率 = MA20 的角度。越大越好，衡量中长期趋势的陡峭程度。

  因子2：20日斜率 − 5日斜率 = MA20 角度 减 MA5 角度。越大越好。
       含义：慢线还很强、但快线已经走平或走弱 → 「短期在回调、中长期趋势仍在」。
       这类标的可以回调时买入、不必追高，等短期重新转强就能吃趋势。

  两个因子各自做横截面百分位排名后加权，避免量纲差异互相淹没。

【斜率口径（与项目 backend/app/api/sectors.py 的 _gugu_angles 完全一致）】
      MA_n = closes 的 n 日等权平均         ← 与项目同一算法（np.mean）
      k    = ln( MA_n[i] / MA_n[i-1] )      ← 对数变化率
      ang  = arctan( k × 100 ) × 57.2958    ← 放大100倍后转角度（度）
      out  = 最近 2 天 ang 的算术平均        ← 两日平滑

  本策略的对应关系：
      「5日斜率」  = MA5  的角度  →  等同于项目板块页/趋势页的 a5
      「20日斜率」 = MA20 的角度  →  等同于项目的 a20
  所以本策略打出来的角度，可以直接拿去和板块页上显示的 a5/a20 对数字。

  ⚠️ 斜率作用在 MA 上，**不是 EXPMA**。项目全站的 a5/a10/a20/a30 都是 MA 口径，
     只有沿用 MA，角度数值才具备跨页面的可比性。

  放大 100 倍是必需的：ETF 日波动常只有 0.3%~1%，不放大角度会贴着 0° 无法区分。

【卖出 / 换仓（两条独立机制）】
  ① 每日死叉止损 —— **每个交易日都检查**
     持仓标的若 EXPMA5 < EXPMA20，当天 14:50 立即卖出。
     「防守」：趋势走坏时不等换仓日，当天就离场。

  ② 每月换仓（带缓冲带）—— **每月第一个交易日**
     按最新打分重新评估组合，但**不是无脑换成前 N 名**：
       · 新买入门槛：排名 <= hold_num
       · 继续持有门槛：排名 <= hold_num × buffer_mult
     「进攻」：有更强的才换，没有就继续拿着。

  ── 缓冲带是低换手的关键 ────────────────────────────────
     单持仓 + buffer_mult=2 时（持守门槛 = 前 2 名）：
       持有第 1 名 → 保留
       持有第 2 名 → 保留（即使第 1 名更强也不换）
       持有第 3 名 → 卖出，换第 1 名
     这样第 1/2 名来回交替时【完全不产生交易】，省下双边手续费 + 滑点。
     想换手更低就把 buffer_mult 调到 3（前 3 名内都不换）。

  ⚠️ ① 先于 ② 执行：死叉的标的当天就被剔除，
     ② 重新选股时不会再把它选回来（它已不满足买入门槛）。

【每次换仓之后：立即建仓，找不到就空仓】
  换仓日按缓冲带规则定出目标组合：
    · 有标的 → 等权买入（权重偏离 < weight_drift 的不下单）
    · 一个都没有（全池不合格）→ 清仓空仓
  非换仓日若因为死叉卖出而空仓，**当天立刻**去全池找排名第 1 的标的买入；
  找不到就空仓，之后每个交易日都会重新扫描。

  流程图（单持仓）：
      换仓日 ──────────────► 缓冲带判定 → 该留的留、该换的换
      非换仓日 ──死叉──► 卖出 → 全池扫描 ──有──► 立即买第1名
                                         └──无──► 空仓 ──每天重扫──► ...
      非换仓日 ──不死叉─► 什么都不做

【换手特征：低】
  三重节流让换手保持低位：
    · 闸1 每月才换一次   —— 不像周换那样频繁评估
    · 闸2 缓冲带 2×      —— 排名在前 2 名内抖动【不产生交易】
    · 闸3 权重容忍 20%   —— 目标权重偏离不到 20% 不下单
  换手只来自：
    · 月换仓时排名跌出缓冲带（真的变弱了）
    · 死叉止损（趋势走坏）

  想进一步降换手：
    · P.buffer_mult 调到 3（持守门槛放宽到前 3 名）
    · P.monthly_rebalance = False（退回纯趋势跟踪，只在死叉时动）
    · 拉长 expma_fast/slow（如 10/30）减少排名抖动

【关于空仓】
  · 空仓不产生任何收益（闲钱不计息），也不会亏钱。
  · 策略在熊市（全池死叉）里会长时间空仓 —— 这是设计如此，不是 bug。
  · 若想让闲钱赚点货币基金收益，把文件顶部 EMPTY_ETF 改成 "511880.XSHG"。

【回测建议】
  - 回测时间：2018-01-01 至今（覆盖 2018熊市 / 2019-2021牛市 / 2022-2024震荡）
  - 初始资金：100000
  - 频率：每天
  - 基准：000300.XSHG

═══════════════════════════════════════════════════════════════════════════
"""

import math

import numpy as np
import pandas as pd


# ═══════════════════════════════════════════════════════════════════════
#  一、ETF 池（来源：Dovish 项目板块页面 ETF 池，66 只）
#      格式已转为聚宽代码：.SH → .XSHG，.SZ → .XSHE
# ═══════════════════════════════════════════════════════════════════════

ETF_POOL = [
    # ── 大宗商品（6）──
    ("518880.XSHG", "黄金ETF",     "大宗商品"),
    ("161226.XSHE", "国投白银LOF",  "大宗商品"),
    ("501018.XSHG", "南方原油",     "大宗商品"),
    ("159985.XSHE", "豆粕ETF",     "大宗商品"),
    ("159698.XSHE", "粮食ETF",     "大宗商品"),
    ("159980.XSHE", "有色期货ETF",  "大宗商品"),
    # ── 海外市场（7）──
    ("513310.XSHG", "中韩芯片",     "海外"),
    ("513100.XSHG", "纳指ETF",     "海外"),
    ("159502.XSHE", "标普生物科技",  "海外"),
    ("513290.XSHG", "纳指生物科技",  "海外"),
    ("513520.XSHG", "日经ETF",     "海外"),
    ("513030.XSHG", "德国ETF",     "海外"),
    ("520830.XSHG", "沙特ETF",     "海外"),
    # ── 港股（10）──
    ("513090.XSHG", "香港证券",     "港股"),
    ("513120.XSHG", "HK创新药",    "港股"),
    ("513180.XSHG", "恒指科技",     "港股"),
    ("513330.XSHG", "恒生互联",     "港股"),
    ("513750.XSHG", "港股非银",     "港股"),
    ("159605.XSHE", "中概互联",     "港股"),
    ("513630.XSHG", "香港红利",     "港股"),
    ("159323.XSHE", "港股通汽车",   "港股"),
    ("510900.XSHG", "恒生中国",     "港股"),
    ("513970.XSHG", "恒生消费",     "港股"),
    # ── 行业主题（43）──
    ("159516.XSHE", "半导体设备",   "行业"),
    ("512480.XSHG", "半导体",      "行业"),
    ("159995.XSHE", "芯片ETF",     "行业"),
    ("515880.XSHG", "通信ETF",     "行业"),
    ("159819.XSHE", "人工智能",     "行业"),
    ("159852.XSHE", "软件ETF",     "行业"),
    ("516510.XSHG", "云计算",       "行业"),
    ("515400.XSHG", "大数据ETF",   "行业"),
    ("159998.XSHE", "计算机",       "行业"),
    ("159206.XSHE", "卫星ETF",     "行业"),
    ("512660.XSHG", "军工ETF",     "行业"),
    ("159992.XSHE", "创新药",       "行业"),
    ("159883.XSHE", "医疗器械",     "行业"),
    ("512880.XSHG", "证券ETF",     "行业"),
    ("512800.XSHG", "银行ETF",     "行业"),
    ("159851.XSHE", "金融科技",     "行业"),
    ("159755.XSHE", "电池ETF",     "行业"),
    ("159840.XSHE", "锂电池",       "行业"),
    ("516160.XSHG", "新能源",       "行业"),
    ("515030.XSHG", "新汽车",       "行业"),
    ("515790.XSHG", "光伏ETF",     "行业"),
    ("159326.XSHE", "电网设备",     "行业"),
    ("159611.XSHE", "电力ETF",     "行业"),
    ("159870.XSHE", "化工ETF",     "行业"),
    ("512400.XSHG", "有色ETF",     "行业"),
    ("561360.XSHG", "石油ETF",     "行业"),
    ("515220.XSHG", "煤炭ETF",     "行业"),
    ("515210.XSHG", "钢铁ETF",     "行业"),
    ("512200.XSHG", "地产ETF",     "行业"),
    ("512690.XSHG", "酒ETF",       "行业"),
    ("159928.XSHE", "消费ETF",     "行业"),
    ("515170.XSHG", "食品饮料",     "行业"),
    ("159766.XSHE", "旅游ETF",     "行业"),
    ("159825.XSHE", "农业ETF",     "行业"),
    ("512890.XSHG", "红利低波",     "行业"),
    ("517520.XSHG", "黄金股",       "行业"),
    ("562500.XSHG", "机器人",       "行业"),
    ("159732.XSHE", "消费电子",     "行业"),
    ("159667.XSHE", "工业母机",     "行业"),
    ("159869.XSHE", "游戏ETF",     "行业"),
    ("512980.XSHG", "传媒ETF",     "行业"),
    ("516190.XSHG", "文娱ETF",     "行业"),
    ("513360.XSHG", "教育ETF",     "行业"),
]

# ⚠️ 本版【不使用】货币ETF(511880 银华日利) 避险：
#    卖出后立即去全池找新的标的，找不到就纯空仓（不持有任何资产）。
#    空仓期间每个交易日都会重新扫描，一旦有标的重回候选就立即买入。
#    如果你想让闲置资金吃点利息，把下面的 EMPTY_ETF 设为 "511880.XSHG" 即可，
#    代码里预留了处理逻辑（全池无标的时买入它）。
EMPTY_ETF = None   # 想启用货币ETF避险就改成 "511880.XSHG"


# ═══════════════════════════════════════════════════════════════════════
#  二、参数配置（想调策略只改这里）
# ═══════════════════════════════════════════════════════════════════════

class P:
    # ── 持仓 ──
    hold_num       = 1      # 单持仓：只持有排名第 1 的那只，资金全押
    buffer_mult    = 2      # 【排名缓冲带倍数】—— 低换手的关键
                            # 持守门槛 = hold_num × buffer_mult
                            # 单持仓下 = 2，即：已持仓的只要排名还在前 2 名内就继续拿，
                            # 掉到第 3 名才换。这样第 1/2 名来回交替时【不产生交易】。
                            # 调到 3 换手更低（前3名内都不换），但可能拿着次优标的更久。

    # ── EXPMA 趋势参数（用于金叉判断）──
    expma_fast     = 5      # 快线周期
    expma_slow     = 20     # 慢线周期

    # ── 斜率用的 MA 周期（与项目 sectors.py 的 a5/a20 完全对齐）──
    # ⚠️ 斜率作用在【MA】上，不是 EXPMA —— 这是刻意的：
    #    项目的咕咕嘎嘎角度 a5/a10/a20/a30 全部基于 MA（等权平均），
    #    只有用 MA 算斜率，本策略的角度数值才能与板块页/趋势页直接横向对比。
    #    金叉判断仍用 EXPMA（见 expma_fast/expma_slow），两者互不影响。
    slope_ma_fast  = 5      # 快线斜率周期，对应项目的 a5
    slope_ma_slow  = 20     # 慢线斜率周期，对应项目的 a20

    # ── 斜率算法参数（咕咕嘎嘎角度法，与项目一致）──
    #   角度 = arctan( ln(线[i] / 线[i-1]) × slope_scale ) × 180/π
    #   再对最近 slope_smooth 天做平滑。单位是「度」，>0 表示该线向上。
    slope_scale    = 100    # log 变化率放大系数（ETF 日波动小，不放大角度会趋近 0）
    slope_smooth   = 2      # 斜率平滑天数（项目里是两日平滑）

    # ── 评分权重（只有两个因子）──
    #   因子1：20日斜率（慢线角度）—— 越大越好，代表中长期趋势强度
    #   因子2：20日斜率 − 5日斜率   —— 越大越好，代表「短期在回调、但中长期趋势仍强」
    # 两者等权；想偏向哪边直接改这两个数（合计必须 = 1.0）
    # ⚠️ 评分只用于「空仓建仓时决定买哪一只」，不参与卖出决策。
    w_slope_slow   = 0.50   # 因子1 权重：20日斜率
    w_slope_gap    = 0.50   # 因子2 权重：20日斜率 − 5日斜率

    # ── RSI 过滤（可选，默认关闭）──
    # 买入条件只保留「EXPMA5 > EXPMA20」+「20日斜率 > 0」，
    # 所以 RSI 默认不参与。想加回超买保护，把 use_rsi 改成 True 即可。
    use_rsi        = False
    rsi_period     = 14     # RSI 周期（Wilder）
    rsi_max        = 78     # RSI 上限：超过则不买（不追高）

    # ── 运行控制 ──
    check_time     = '14:50'  # 每日检测时间（尾盘，避免日内噪音）
    monthly_rebalance = True  # 是否启用【每月强制换仓】
                              # True : 每月第一个交易日按最新打分重新组装组合
                              # False: 只在死叉时换，等于纯趋势跟踪
    weight_drift   = 0.20     # 【权重偏离容忍】单只目标权重偏离不超过该比例就不下单
                              # 单持仓下影响很小；多持仓时能省下不少手续费

    # ── 其他 ──
    min_history    = 60     # 需要的最少历史K线数（慢线20 + 斜率回看 + 余量）

    # ── 风控 ──
    # 单持仓风险集中，回撤过滤可考虑收紧到 0.15
    stop_drawdown  = 0.20   # 从120日高点回撤>20%则不买入该标的（仅作用于买入端）
    min_money      = 2000   # 最低日均成交额（万元），过滤流动性差的


# ═══════════════════════════════════════════════════════════════════════
#  三、技术指标计算（不依赖TA-Lib，纯numpy实现）
# ═══════════════════════════════════════════════════════════════════════

def calc_expma(values, span):
    """
    EXPMA 指数平滑移动平均（等价于通达信 EMA）
    公式：EMA(t) = α × Price(t) + (1-α) × EMA(t-1)，其中 α = 2/(span+1)
    """
    if len(values) < 2:
        return np.array(values, dtype=float)
    s = pd.Series(np.asarray(values, dtype=float))
    return s.ewm(span=span, adjust=False).mean().values


def calc_ma(values, period):
    """
    简单移动平均 MA（等权平均）。

    口径与项目完全一致：sectors.py / trend_analysis.py 里都是
        ma[i] = np.mean(closes[i-period+1 : i+1])
    这里用累积和实现，结果相同但快得多。
    预热期（前 period-1 个）返回 NaN。
    """
    v = np.asarray(values, dtype=float)
    n = len(v)
    out = np.full(n, np.nan)
    if n < period or period <= 0:
        return out
    csum = np.cumsum(np.insert(v, 0, 0.0))
    out[period - 1:] = (csum[period:] - csum[:-period]) / float(period)
    return out


def calc_slope_angle_last(series, scale=100.0, smooth=2):
    """
    咕咕嘎嘎斜率的角度值（取最新一天）。

    ── 口径完全对齐项目 backend/app/api/sectors.py 的 _gugu_angles() ──
      1) 逐日对数变化率： k = ln( series[i] / series[i-1] )
      2) 转角度（度）：   ang[i] = arctan( k × scale ) × 57.2958
      3) 平滑：           out = 最近 smooth 天 ang 的算术平均
                          （项目里是 (ang[i] + ang[i-1]) / 2，即 smooth=2）

    为什么乘 scale：ETF 日波动常只有 0.3%~1%，k ≈ 0.003~0.01，
    arctan(0.005) ≈ 0.29° 几乎贴地、看不出差异；×100 后约 26°，
    角度才具备可比性。这个系数必须与项目保持一致，否则角度不可横向对比。

    参数
      series : 要算斜率的线（本策略传 EXPMA 线，而不是原始收盘价）
      scale  : 放大系数，默认 100（与项目一致）
      smooth : 平滑天数，默认 2（与项目一致）

    返回：float 角度（度）；数据不足或无有效点时返回 None
    """
    s = np.asarray(series, dtype=float)
    if len(s) < 3:
        return None

    angs = []
    for i in range(1, len(s)):
        prev, cur = s[i - 1], s[i]
        # 非正价格或明显异常值（如份额折算脏点）跳过，避免 log 报错/爆值
        if prev <= 0 or cur <= 0:
            continue
        ratio = cur / prev
        if ratio <= 0 or ratio > 10 or ratio < 0.1:
            continue
        angs.append(math.atan(math.log(ratio) * scale) * 57.2958)

    if not angs:
        return None

    if len(angs) >= smooth:
        return float(sum(angs[-smooth:]) / smooth)
    return float(angs[-1])


def calc_slope_series(series, scale=100.0, smooth=2):
    """
    斜率角度序列（供调试/画图用）。返回与 series 等长的 list，不足处为 None。
    规则同 calc_slope_angle_last。
    """
    s = np.asarray(series, dtype=float)
    n = len(s)
    out = [None] * n
    if n < 3:
        return out

    angs = [None] * n
    for i in range(1, n):
        prev, cur = s[i - 1], s[i]
        if prev <= 0 or cur <= 0:
            continue
        ratio = cur / prev
        if ratio <= 0 or ratio > 10 or ratio < 0.1:
            continue
        angs[i] = math.atan(math.log(ratio) * scale) * 57.2958

    for i in range(2, n):
        win = [a for a in angs[max(0, i - smooth + 1): i + 1] if a is not None]
        if win:
            out[i] = round(float(sum(win) / len(win)), 3)
    return out


def calc_rsi(closes, period=14):
    """
    RSI 相对强弱指标（Wilder 平滑，与通达信/东财口径一致）

    注意：很多实现用简单平均，会和行情软件对不上。
          这里用标准 Wilder 递推：avg = (avg*(n-1) + new) / n
    """
    closes = np.asarray(closes, dtype=float)
    if len(closes) < period + 2:
        return 50.0

    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)

    # 首个平均用简单平均，之后 Wilder 递推
    avg_gain = gains[:period].mean()
    avg_loss = losses[:period].mean()

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        # 没有任何下跌：若同时也没有上涨（价格完全不动），按中性 50 处理；
        # 否则是「只涨不跌」的极端强势，RSI = 100。
        # 少了这个分支会把横盘标的误判成极度超买（RSI=100）而被永久剔除。
        return 50.0 if avg_gain == 0 else 100.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def calc_drawdown_from_high(closes, window=120):
    """当前价相对近N日最高价的回撤幅度（正数表示回撤%）"""
    closes = np.asarray(closes, dtype=float)
    seg = closes[-window:] if len(closes) >= window else closes
    hi = np.max(seg)
    if hi <= 0:
        return 0.0
    return float(1.0 - closes[-1] / hi)


def _pct_rank(series):
    """
    横截面百分位排名（0~1）

    用排名而非原始值，避免「20日收益」这种大数量级指标
    把「EXPMA乖离」这种小数量级指标完全淹没。
    """
    s = pd.Series(series)
    if len(s) <= 1:
        return pd.Series([0.5] * len(s), index=s.index)
    return s.rank(pct=True)


# ═══════════════════════════════════════════════════════════════════════
#  四、策略主体
# ═══════════════════════════════════════════════════════════════════════

def initialize(context):
    # ── 基础设置 ──
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)          # 真实价格（动态复权），避免前复权失真
    set_option('avoid_future_data', True)       # 开启未来数据检测，避免不小心用了未来数据

    # ── 手续费：ETF 无印花税，佣金按万二、最低0.1元 ──
    set_order_cost(OrderCost(
        open_commission=0.0002,     # 买入佣金万二
        close_commission=0.0002,    # 卖出佣金万二
        close_tax=0.0,              # ETF 免印花税
        min_commission=0.1,
    ), type='fund')

    # ── 滑点：ETF 流动性好，设 0.1% ──
    set_slippage(FixedSlippage(0.001))

    # ── 全局状态 ──
    g.etf_list    = [x[0] for x in ETF_POOL]
    g.etf_name    = {x[0]: x[1] for x in ETF_POOL}
    g.etf_cat     = {x[0]: x[2] for x in ETF_POOL}
    g.hold_start  = None        # 本轮持仓的建仓日期（仅用于日志/统计）
    g.buy_cnt     = 0           # 累计买入次数（统计换手用）
    g.sell_cnt    = 0           # 累计卖出次数
    g.rebal_cnt   = 0           # 换仓次数
    g.last_rebal_month = None   # 上次换仓的 (年, 月)，用于「每月只换一次」判定

    # ── 定时运行 ──
    # 本版没有定期调仓，直接 run_daily 每个交易日跑一次：
    # 每天做「死叉止损 + 空仓建仓」。
    run_daily(daily_check, time=P.check_time,
              reference_security='000300.XSHG')

    log.info("=" * 70)
    log.info("ETF 单持仓轮动策略 初始化完成（每月换仓 + 每日死叉）")
    log.info("  标的池  : %d 只 ETF" % len(g.etf_list))
    log.info("  目标持仓: %d 只%s"
             % (P.hold_num,
                "，等权各 %.0f%%" % (100.0 / P.hold_num) if P.hold_num > 1 else "（满仓单只）"))
    log.info("  买入条件: EXPMA(%d) > EXPMA(%d) 且 MA(%d) 斜率 > 0%s"
             % (P.expma_fast, P.expma_slow, P.slope_ma_slow,
                " 且 RSI < %.0f" % P.rsi_max if P.use_rsi else ""))
    log.info("  卖出条件: EXPMA(%d) < EXPMA(%d)（死叉，每个交易日检查）"
             % (P.expma_fast, P.expma_slow))
    log.info("  换仓节奏: %s"
             % ("每月第一个交易日，缓冲带 %d 倍 → 持仓排名在前 %d 名内就不换"
                % (P.buffer_mult, P.hold_num * P.buffer_mult)
                if P.monthly_rebalance else "不换仓（只在死叉时动）"))
    log.info("  评分因子: MA%d斜率(%.2f) + (MA%d斜率 - MA%d斜率)(%.2f)"
             % (P.slope_ma_slow, P.w_slope_slow,
                P.slope_ma_slow, P.slope_ma_fast, P.w_slope_gap))
    log.info("  斜率口径: 咕咕嘎嘎角度法 arctan(ln(MA_t/MA_t-1)*%d)*57.2958, %d日平滑"
             % (P.slope_scale, P.slope_smooth))
    log.info("            （与项目板块页 a%d / a%d 完全同源，角度可直接对比）"
             % (P.slope_ma_fast, P.slope_ma_slow))
    log.info("  运行节奏: 每个交易日 %s 检查一次（死叉 + 月换仓 + 空仓建仓）"
             % P.check_time)
    log.info("  空仓处理: 每个交易日重新扫描全池%s"
             % ("，闲置资金买 " + EMPTY_ETF if EMPTY_ETF else "，不买货币ETF"))
    log.info("=" * 70)


# ───────────────────────────────────────────────────────────────────────
#  每日调度：死叉止损 + 每月换仓 + 空仓建仓
# ───────────────────────────────────────────────────────────────────────
def daily_check(context):
    """
    每个交易日 14:50 跑一次，按顺序做三件事：

      ① 每日死叉止损
         持仓标的若 EXPMA5 < EXPMA20，立即卖出。
         这是「防守」—— 趋势走坏时当天离场，不等换仓日。

      ② 每月强制换仓（默认开启）
         每月第一个交易日，无视当前持仓状态，按最新打分重新组装组合：
         该卖的卖、该买的买、权重也拉回等权。
         这是「进攻」—— 主动切换到当前更强的方向。

      ③ 空仓建仓（非换仓日）
         只要当前空仓，就去全池找排名第 1 的标的买入。
         · 卖出后当天就会走这一步 —— "卖出后立即买入新的"
         · 一直空仓的话，每个交易日都会重试

    ── ① 和 ② 的分工 ──────────────────────────────────────
      ① 每天都在跑，处理「趋势坏了要跑」
      ② 每月固定跑一次，处理「有更好的该换」
      ① 先执行，所以死叉的标的在当天就被剔除，
        ② 重新选股时不会再把它选回来（它已不满足买入门槛）。

    ── 状态机一览 ──────────────────────────────────────────
      换仓日 + 任意状态 → ① 止损 → ② 重新组装组合
      非换仓日 + 死叉   → ① 卖出 → ③ 若空仓则建仓
      非换仓日 + 空仓   → ③ 建仓
      非换仓日 + 有持仓 → 什么都不做

    ── 关于「每月」的判定 ──────────────────────────────────
      用 (年, 月) 作为周期键，也就是「进入新月份的第一个交易日」调一次。
      不用 run_monthly 的原因：聚宽 run_monthly(monthday=N) 的语义在不同
      文档里描述不一致（「每月第N个交易日」vs「每月N号」）。若是后者，
      N=1 遇到 1 号是周末就会整月不调仓 —— 这是静默失效，回测时很难发现。
      改用 run_daily + 月份变化判定，行为完全确定。
    """
    # ① 每日死叉止损
    try:
        check_dead_cross(context)
    except Exception as e:
        log.error("死叉检查异常: %s" % e)

    # ② 每月强制换仓
    if P.monthly_rebalance:
        mk = (context.current_dt.year, context.current_dt.month)
        if g.last_rebal_month != mk:
            g.last_rebal_month = mk
            try:
                monthly_rebalance(context)
            except Exception as e:
                log.error("月换仓异常: %s" % e)
            return                      # 换仓日不再走空仓建仓（换仓已覆盖）

    # ③ 空仓 → 立即/每日尝试建仓
    if is_empty(context):
        try:
            try_build(context)
        except Exception as e:
            log.error("空仓建仓异常: %s" % e)


# ───────────────────────────────────────────────────────────────────────
#  每月强制换仓
# ───────────────────────────────────────────────────────────────────────
def monthly_rebalance(context):
    """
    每月强制换仓：按最新打分重新评估组合，用【缓冲带】决定换不换。

    与每日死叉的分工：
      · check_dead_cross    每天跑 → 「趋势坏了要跑」
      · monthly_rebalance   每月跑 → 「有更好的才换」

    ── 缓冲带（低换手的关键）──────────────────────────────
      不是无脑换成前 N 名，而是：
        · 新买入门槛：排名 <= hold_num
        · 继续持有门槛：排名 <= hold_num × buffer_mult
      单持仓 + buffer_mult=2 时：
        持有第 1 名 → 保留
        持有第 2 名 → 保留（即使第 1 名更强也不换）
        持有第 3 名 → 卖出，换第 1 名
      这样第 1/2 名来回交替时【完全不产生交易】，省下双边手续费 + 滑点。
    """
    g.rebal_cnt += 1
    log.info("─" * 70)
    log.info("【第 %d 次月换仓】%s"
             % (g.rebal_cnt, context.current_dt.strftime('%Y-%m-%d')))

    # 1) 收集全池指标
    metrics = collect_metrics(context)
    if not metrics:
        log.warn("  全池无有效数据，本次换仓跳过")
        return

    # 2) 打分排序
    scored = score_and_rank(metrics)
    if not scored:
        log.warn("  全池无标的通过筛选 → 清仓空仓")
        switch_to_empty(context, "全池无标的满足买入条件")
        return

    # 3) 用缓冲带决定目标组合（不是直接取前 N 名）
    targets = decide_targets(context, scored)

    if not targets:
        switch_to_empty(context, "缓冲带计算后无持仓")
        return

    # 4) 执行换仓
    execute_targets(context, targets)

    names = [g.etf_name.get(c, c) for c in targets]
    log.info("  本期目标持仓: %s" % " / ".join(names))
    log.info("  换仓后总资产: %.0f 元" % context.portfolio.total_value)


# ───────────────────────────────────────────────────────────────────────
#  缓冲带决策（低换手核心）
# ───────────────────────────────────────────────────────────────────────
def decide_targets(context, scored):
    """
    缓冲带逻辑：
      · 新开仓门槛：排名 <= hold_num
      · 继续持有门槛：排名 <= hold_num × buffer_mult
      · 已持仓的只要没跌出「前 hold_num×buffer_mult 名」就继续拿着，
        避免排名在 hold_num 附近来回抖动造成的频繁换手。

    卖出优先级低于「保留」，所以先处理保留，再补位。

    ⚠️ 两种"卖出"的区别：
      · 排名跌出缓冲带  → 这是"换股"，本轮腾出仓位给更强的
      · 不再满足买入门槛（死叉 / 斜率≤0 / 超买）→ 这是"出局"，不看排名直接卖
        注意后一种情况其实通常已被每日死叉检查提前处理掉了
        （死叉当天就卖了），这里只是兜底。
    """
    rank_map = {m['code']: m for m in scored}
    buy_gate  = P.hold_num
    hold_gate = P.hold_num * P.buffer_mult

    # 只把「有实际数量」的持仓纳入判断，避免已清仓但残留在
    # positions 里的条目被误当成持仓
    held = [c for c, p in context.portfolio.positions.items()
            if getattr(p, 'total_amount', 0) > 0 and c in g.etf_list]

    keep = []
    for code in held:
        m = rank_map.get(code)
        if m is None:
            # 不满足硬门槛（死叉 / 慢线斜率≤0 / 超买）→ 必须卖，不看排名
            log.info("  卖出 %s：不再满足买入门槛（死叉或 MA%d 斜率≤0）"
                     % (g.etf_name.get(code, code), P.slope_ma_slow))
        elif m['rank'] <= hold_gate:
            keep.append(code)
            log.info("  保留 %s：排名第 %d，仍在缓冲带内（前%d）"
                     % (g.etf_name.get(code, code), m['rank'], hold_gate))
        else:
            log.info("  卖出 %s：排名 %d 跌出缓冲带（前%d）"
                     % (g.etf_name.get(code, code), m['rank'], hold_gate))

    # 补位：按排名从高到低填充到 hold_num
    targets = list(keep)
    for m in scored:
        if len(targets) >= P.hold_num:
            break
        if m['code'] in targets:
            continue
        if m['rank'] <= buy_gate:
            targets.append(m['code'])
            log.info("  买入 %s：排名第 %d（得分 %.3f）"
                     % (m['name'], m['rank'], m['score']))

    return targets


# ───────────────────────────────────────────────────────────────────────
#  执行目标组合（等权）
# ───────────────────────────────────────────────────────────────────────
def execute_targets(context, targets):
    """
    把持仓调整成 targets（等权），清掉不在 targets 里的。

    下单顺序：先卖后买 —— A股 ETF 卖出资金当日即可用于买入，
    所以不用担心先买时资金不足。
    """
    if not targets:
        switch_to_empty(context, "目标组合为空")
        return

    total = context.portfolio.total_value
    if total <= 0:
        return
    per = total / float(len(targets))        # 每只的目标市值

    # 【关键】先对持仓做快照。
    # 不能在卖出循环里边读 positions 边下单 —— 下单会改变 positions，
    # 导致后面读到脏数据（曾导致「卖完又以为没卖」重复下单）。
    snapshot = {code: pos.value
                for code, pos in context.portfolio.positions.items()
                if getattr(pos, 'total_amount', 0) > 0}

    # ── 第一步：卖出不在目标里的 ──
    for code in list(snapshot.keys()):
        if code not in targets:
            order_target_value(code, 0)
            log.info("  清仓 %s" % g.etf_name.get(code, code))
            g.sell_cnt += 1

    # ── 第二步：买入/调整到等权 ──
    for code in targets:
        cur_val = snapshot.get(code, 0.0)

        # 权重偏离不大 → 不动（省手续费，这是降换手的第二道闸）
        if per > 0 and cur_val > 0 and abs(cur_val - per) / per < P.weight_drift:
            log.info("  持有 %s 权重偏离<%.0f%%，不调仓"
                     % (g.etf_name.get(code, code), P.weight_drift * 100))
            continue

        order_target_value(code, per)
        if cur_val <= 0:
            log.info("  买入 %s → %.0f 元" % (g.etf_name.get(code, code), per))
            g.buy_cnt += 1
        else:
            log.info("  调整 %s → %.0f 元" % (g.etf_name.get(code, code), per))

    if targets:
        g.hold_start = context.current_dt.date()


# ───────────────────────────────────────────────────────────────────────
#  清仓空仓
# ───────────────────────────────────────────────────────────────────────
def switch_to_empty(context, reason):
    """
    清掉所有持仓，进入空仓（不持有任何资产）。

    本版【不使用】货币ETF避险 —— 空闲资金就让它空着，
    下一个交易日会重新扫描全池尝试建仓。

    若想让闲置资金赚点利息，把文件顶部 EMPTY_ETF 改成 "511880.XSHG"。
    """
    log.info("  ⚠️ 清仓空仓（%s）" % reason)

    n = 0
    for code in list(context.portfolio.positions.keys()):
        pos = context.portfolio.positions.get(code)
        if pos is None or getattr(pos, 'total_amount', 0) <= 0:
            continue
        order_target_value(code, 0)
        g.sell_cnt += 1
        n += 1

    if n:
        log.info("  已清掉 %d 个持仓" % n)

    if EMPTY_ETF:
        cash_val = context.portfolio.total_value
        if cash_val > 0:
            order_target_value(EMPTY_ETF, cash_val)
            log.info("  已买入 %s 作为闲置资金理财" % EMPTY_ETF)
    else:
        log.info("  当前空仓（不持有货币ETF），等下一个交易日重新扫描")


# ───────────────────────────────────────────────────────────────────────
#  每日死叉止损
# ───────────────────────────────────────────────────────────────────────
def check_dead_cross(context):
    """
    持仓标的 EXPMA5 < EXPMA20（死叉）时立即卖出。

    返回值：本次卖出的标的数量（0 表示没有死叉）。

    只检查当前持仓（通常 1 只），不扫描全池 —— 开销极小，
    所以可以放在每个交易日执行。

    数据说明：attribute_history 默认 include_now=False，
    所以这里用的是【截至昨日的 EXPMA】。这是刻意的保守选择：
    14:50 当天的 K 线还没走完，用未完成的价格判断会引入轻微未来函数。
    若你希望更及时（但也更容易被日内波动骗），
    把下面的 attribute_history 加上 include_now=True 即可。

    注意：本函数【只负责卖】，不负责补仓。
    卖出后的资金去向由 daily_check 统一处理 ——
    先尝试立即买入新的，买不到就空仓。
    """
    positions = context.portfolio.positions
    if not positions:
        return 0

    held = [c for c in positions.keys() if c in g.etf_list]
    if not held:
        return 0

    dead = []
    for code in held:
        try:
            df = attribute_history(code, P.min_history, '1d', ['close'],
                                   df=True, skip_paused=True, fq='pre')
        except Exception as e:
            log.debug("死叉检查取数失败 %s: %s" % (code, e))
            continue

        if df is None or len(df) < P.expma_slow + 5:
            continue

        closes = df['close'].values
        if np.any(closes <= 0):
            continue

        exp_f = calc_expma(closes, P.expma_fast)
        exp_s = calc_expma(closes, P.expma_slow)

        if exp_f[-1] < exp_s[-1]:
            dead.append((code, exp_f[-1], exp_s[-1]))

    if not dead:
        return 0

    log.info("─" * 70)
    log.info("【死叉止损】%s" % context.current_dt.strftime('%Y-%m-%d'))
    for code, ef, es in dead:
        name = g.etf_name.get(code, code)
        log.info("  ⚠️ 卖出 %s：EXPMA%d(%.4f) < EXPMA%d(%.4f)"
                 % (name, P.expma_fast, ef, P.expma_slow, es))
        order_target_value(code, 0)

    return len(dead)


# ───────────────────────────────────────────────────────────────────────
#  空仓判断 / 空仓建仓
# ───────────────────────────────────────────────────────────────────────
def is_empty(context):
    """当前是否空仓（不含任何有数量的持仓）"""
    for code, pos in context.portfolio.positions.items():
        if getattr(pos, 'total_amount', 0) > 0:
            return False
    return True


def try_build(context):
    """
    空仓时扫描全池，把排名第 1 的标的满仓买入。

    返回 True 表示建仓成功。

    调用时机：
      · 死叉卖出后的当天（"卖出后立即买入新的"）
      · 空仓期间的每个交易日（"空仓就每天检查有没有能买的"）
    """
    metrics = collect_metrics(context)
    if not metrics:
        log.info("  空仓等待：全池无有效数据")
        return False

    scored = score_and_rank(metrics)
    if not scored:
        log.info("  空仓等待：当前无标的满足买入条件（需 EXPMA 金叉 + MA%d 斜率>0）"
                 % P.slope_ma_slow)
        return False

    top = scored[0]
    total = context.portfolio.total_value
    if total <= 0:
        return False

    log.info("  ★ 空仓建仓：买入 %s（排名第1，MA%d斜率 %.2f°，得分 %.3f）"
             % (top['name'], P.slope_ma_slow, top['slope_slow'], top['score']))

    # 同一天内若前面有未完成订单，先撤掉，避免资金被占住
    for o in get_open_orders():
        cancel_order(o)

    order_target_value(top['code'], total)   # 满仓
    g.hold_start = context.current_dt.date()
    return True


# ───────────────────────────────────────────────────────────────────────
#  Step 1: 收集每只 ETF 的原始指标
# ───────────────────────────────────────────────────────────────────────
def collect_metrics(context):
    """
    返回 list of dict，每只通过基础校验的 ETF 一条记录：
      code / name / cat / close / exp_fast / exp_slow
      / slope_fast(5日斜率) / slope_slow(20日斜率) / slope_gap(斜率差)
      / trend_dev / rsi / dd / money_avg
    """
    out = []
    n_need = P.min_history

    for code in g.etf_list:
        # ── 取数（带降级）──
        # 主路径取 close + money；若某些标的/环境下 money 字段取不到，
        # 降级为只取 close，并「跳过流动性过滤」而不是当成 0 成交额误剔。
        df = None
        has_money = True
        try:
            df = attribute_history(code, n_need, '1d',
                                   ['close', 'money'], df=True,
                                   skip_paused=True, fq='pre')
        except Exception as e:
            log.debug("取数(含money)失败 %s: %s，尝试降级" % (code, e))
            try:
                df = attribute_history(code, n_need, '1d',
                                       ['close'], df=True,
                                       skip_paused=True, fq='pre')
                has_money = False
            except Exception as e2:
                log.debug("取数失败 %s: %s" % (code, e2))
                continue

        if df is None or len(df) < P.expma_slow + 5:
            continue

        closes = df['close'].values
        if len(closes) < P.expma_slow + 5:
            continue

        # 剔除异常值（脏数据/份额折算）
        if np.any(closes <= 0):
            continue

        # ── 流动性过滤：近20日均成交额（万元）──
        money_avg = None
        if has_money and 'money' in df.columns:
            arr = pd.to_numeric(df['money'], errors='coerce').values
            arr = arr[~np.isnan(arr)]
            if len(arr) > 0:
                money_avg = float(np.mean(arr[-20:])) / 10000.0

        if money_avg is not None and money_avg < P.min_money:
            log.debug("流动性不足剔除 %s(%s): %.0f万"
                      % (g.etf_name.get(code, code), code, money_avg))
            continue

        # ── 回撤风控：从120日高点回撤过大则剔除 ──
        dd = calc_drawdown_from_high(closes, 120)
        if dd > P.stop_drawdown:
            log.debug("回撤超限剔除 %s: %.1f%%"
                      % (g.etf_name.get(code, code), dd * 100))
            continue

        # ── 指标计算 ──
        # 金叉判断用 EXPMA
        exp_f = calc_expma(closes, P.expma_fast)     # EXPMA5
        exp_s = calc_expma(closes, P.expma_slow)     # EXPMA20

        # 斜率用 MA（等权平均），口径与项目 sectors.py 的 a5/a20 完全一致
        ma_f_raw = calc_ma(closes, P.slope_ma_fast)
        ma_s_raw = calc_ma(closes, P.slope_ma_slow)
        ma_f = ma_f_raw[~np.isnan(ma_f_raw)]
        ma_s = ma_s_raw[~np.isnan(ma_s_raw)]

        slope_fast = calc_slope_angle_last(ma_f, P.slope_scale, P.slope_smooth)
        slope_slow = calc_slope_angle_last(ma_s, P.slope_scale, P.slope_smooth)

        # EXPMA 乖离（仅用于日志展示）
        trend_dev = (exp_f[-1] - exp_s[-1]) / exp_s[-1] if exp_s[-1] > 0 else 0.0

        rsi = calc_rsi(closes, P.rsi_period)

        # 两个门槛都要求有斜率值，缺一个就丢弃该标的
        if slope_fast is None or slope_slow is None:
            log.debug("斜率算不出 %s（数据不足）" % g.etf_name.get(code, code))
            continue

        # ── 评分用到的两个因子 ──
        #   因子1 slope_slow             : 20日斜率，越大越好
        #   因子2 slope_slow - slope_fast: 越大越好（短期回调、中长期趋势仍强）
        slope_gap = slope_slow - slope_fast

        # ── 硬门槛 ──
        #   条件1：EXPMA5 > EXPMA20（未死叉）
        #   条件2：20日斜率 > 0（中长期趋势向上）
        pass_cross = bool(exp_f[-1] > exp_s[-1])
        pass_slope = bool(slope_slow > 0)
        pass_rsi   = bool(rsi < P.rsi_max) if P.use_rsi else True

        out.append({
            'code': code,
            'name': g.etf_name.get(code, code),
            'cat':  g.etf_cat.get(code, ''),
            'close': float(closes[-1]),
            'exp_fast': float(exp_f[-1]),
            'exp_slow': float(exp_s[-1]),
            'ma_fast': float(ma_f[-1]) if len(ma_f) else None,
            'ma_slow': float(ma_s[-1]) if len(ma_s) else None,
            'slope_fast': float(slope_fast),
            'slope_slow': float(slope_slow),
            'slope_gap': float(slope_gap),
            'trend_dev': float(trend_dev),
            'rsi': float(rsi),
            'dd': float(dd),
            'money_avg': money_avg,          # None 表示未取到成交额，仅用于日志
            'pass_cross': pass_cross,
            'pass_slope': pass_slope,
            'pass_rsi': pass_rsi,
        })

    return out


# ───────────────────────────────────────────────────────────────────────
#  Step 2: 打分排序
# ───────────────────────────────────────────────────────────────────────
def score_and_rank(metrics):
    """
    1) 硬门槛过滤：
         · EXPMA5 > EXPMA20（未死叉）
         · 20日斜率 > 0（中长期趋势向上）
         · （可选）RSI 未超买
    2) 通过者做横截面打分，只有两个因子：
         · 20日斜率（越大越好）
         · 20日斜率 − 5日斜率（越大越好）
    3) 返回按分数降序 list（每项含 rank，从 1 开始）
    """
    # ── 硬门槛 ──
    passed = []
    n_cross = n_slope = n_rsi = 0
    for m in metrics:
        if not m['pass_cross']:
            n_cross += 1
            continue
        if not m['pass_slope']:
            n_slope += 1
            continue
        if not m['pass_rsi']:
            n_rsi += 1
            continue
        passed.append(m)

    log.info("通过初筛 %d 只（死叉剔除 %d，20日斜率≤0 剔除 %d%s）"
             % (len(passed), n_cross, n_slope,
                ("，超买剔除 %d" % n_rsi) if P.use_rsi else ""))

    if not passed:
        return []

    # ── 横截面百分位排名（0~1，越大越好）──
    r_slope = _pct_rank([m['slope_slow'] for m in passed]).values          # 因子1
    r_gap   = _pct_rank([m['slope_gap'] for m in passed]).values           # 因子2

    for i, m in enumerate(passed):
        m['score'] = P.w_slope_slow * r_slope[i] + P.w_slope_gap * r_gap[i]

    passed.sort(key=lambda x: x['score'], reverse=True)
    for i, m in enumerate(passed):
        m['rank'] = i + 1

    # 打印前10名
    log.info("斜率打分 TOP10（权重 MA%d斜率%.2f / 斜率差%.2f）："
             % (P.slope_ma_slow, P.w_slope_slow, P.w_slope_gap))
    log.info("  %-4s %-14s %-8s %9s %9s %9s %8s"
             % ("排名", "名称", "分类", "MA20斜率", "MA5斜率", "斜率差", "得分"))
    for m in passed[:10]:
        log.info("  %-4d %-14s %-8s %8.1f° %8.1f° %8.1f° %8.3f"
                 % (m['rank'], m['name'], m['cat'],
                    m['slope_slow'], m['slope_fast'],
                    m['slope_gap'], m['score']))

    return passed


# ═══════════════════════════════════════════════════════════════════════
#  五、设计说明与调参建议
# ═══════════════════════════════════════════════════════════════════════
#
# 【本版是「单持仓 + 斜率」版本，请先理解它的风险画像】
#   单持仓把资金全押在 1 只 ETF 上，收益弹性最大、回撤也最大。
#   斜率打分比收益率动量「平滑」—— 均线本身已经做过平均，
#   角度变化慢，所以信号比纯 5 日动量稳定，换手也相对低一些。
#   想进一步降低波动，最直接的两招：
#     · hold_num 改成 2~3（分散）
#     · slope_ma_slow 从 20 拉长到 30~40（慢线更钝，斜率为正的判定更严格）
#
# 【买入条件为什么是这两条（以及为什么用了两种均线）】
#   1) EXPMA5 > EXPMA20  —— 只要还在死叉状态就绝对不碰。
#      这条把「下跌趋势中抢反弹」全部排除掉，是策略的第一道保险。
#      金叉用 EXPMA 而不是 MA：EXPMA 对近期价格加权更高，转向更及时，
#      适合用来做「现在处于什么状态」的即时判断。
#
#   2) MA20 斜率 > 0 —— 加了「20日均线本身必须向上」的确认。
#      光有金叉不够：在长期下跌的震荡市里，快线会反复上穿下穿慢线，
#      每次金叉都可能是假信号；要求 MA20 斜率为正，可以过滤掉大部分这种假金叉。
#      斜率用 MA 而不是 EXPMA：因为项目的 a5/a20 都是 MA 口径，
#      只有沿用 MA，策略打出的角度才能和板块页上的数字直接对齐。
#      另外 MA 更钝，用在「趋势确认」上比 EXPMA 更不容易被短期波动骗。
#
#   两条同时满足 = 「已经在金叉」且「金叉发生在一个向上的中期趋势里」。
#
# 【两个评分因子的分工】
#   因子1（MA20 斜率）挑的是「趋势最陡」的标的 —— 进攻性最强。
#   因子2（MA20 斜率 − MA5 斜率）挑的是「慢线还强、快线先歇」的标的 ——
#     典型形态是：一波上涨后横盘或浅回调，快线走平甚至下穿，
#     但慢线因为惯性仍在向上。这类标的的性价比在于：
#       · 不必追在最高点，买在回调里，成本更低
#       · 一旦短期重新转强，快线斜率回升，趋势延续的概率不低
#     ⚠️ 但这个因子也有反面：如果「快线走弱」其实是趋势反转的前兆，
#        就会买在半山腰。所以它必须和硬门槛（死叉直接剔除）配合使用 ——
#        一旦 EXPMA 快线真的下穿慢线，该标的当次就被踢出候选池、不再参与打分。
#   两因子等权是保守起点。若回测发现「追高型」表现更好，把
#   w_slope_slow 调到 0.7 / w_slope_gap 调到 0.3 即可。
#
# 【换手率特征：低（三重节流）】
#   换手来源：
#     · 月换仓时排名跌出缓冲带（真的变弱了）
#     · 死叉止损（趋势走坏）
#
#   三重节流让换手保持低位：
#     · 闸1 每月才换一次   —— 不像周换那样频繁评估
#     · 闸2 缓冲带 2×      —— 排名在前 2 名内抖动【不产生交易】
#     · 闸3 权重容忍 20%   —— 目标权重偏离不到 20% 不下单
#
#   ⚠️ 缓冲带是最关键的一道闸。没有它的话，
#      第 1/2 名来回交替会导致每次调仓都换股，换手直接翻倍。
#
#   想进一步降换手：
#     · P.buffer_mult 调到 3（持守门槛放宽到前 3 名）
#     · P.monthly_rebalance = False（退回纯趋势跟踪，只在死叉时动）
#     · 拉长 expma_fast/slow（如 10/30）减少排名抖动
#
# 【换仓日 / 非换仓日的分工】
#   换仓日（每月第一个交易日）：
#     ① 先跑死叉止损 → ② 再按缓冲带规则定目标组合（该留的留、该换的换）
#   非换仓日：
#     ① 跑死叉止损 → 若因此空仓，立刻全池扫描找新的第 1 名买入
#
#   ⚠️ 换仓日「先卖后买」会让当天出现两笔独立决策（止损 + 换股），
#      手续费也是两笔。这是刻意的 —— 死叉的标的必须先出局，
#      而换仓必须按最新排名重新评估，两者不能合并。
#
#   ⚠️ 空仓不产生收益也不承担风险。策略在长期熊市里会长时间空仓，
#      这是设计如此 —— 全池都死叉的时候，正确的事就是不做。
#
# 【关键参数怎么调】
#   hold_num      持仓数。本版 = 1（单持仓，满仓一只）。
#                 改成 2~3 可显著降低波动与回撤，代价是收益被摊薄。
#   buffer_mult   排名缓冲带倍数。**这是降换手最重要的参数**。
#                 单持仓下 = 「容忍掉到第几名」：2 = 前2名内都不换，掉到第3名才换。
#                 调到 3 换手更低，但可能拿着次优标的更久；调到 1 = 严格按第1名。
#   weight_drift  权重偏离容忍。单持仓下影响很小（只有一只）；
#                 多持仓时能省下不少小额调仓手续费。
#   monthly_rebalance  是否启用每月换仓。默认 True。
#                 False = 纯趋势跟踪（只在死叉时动），换手极低但不会主动切换方向。
#   check_time    每日检测时间，默认 14:50（尾盘，避免日内噪音）。
#   expma_fast/slow  金叉/死叉用的 EXPMA 周期，默认 5/20。想更迟钝就拉长 slow。
#   slope_ma_fast / slope_ma_slow  斜率用的 MA 周期，默认 5/20。
#                 **这两个必须与项目板块页的 a5/a20 对齐**，否则角度数值
#                 无法和页面上显示的 a20 直接对数字。想更严格就把 slow 拉到 30。
#   slope_scale   角度放大系数，默认 100，**必须与项目 sectors.py 一致**，
#                 否则本策略的斜率数值无法和板块页面上的角度横向对比。
#   slope_smooth  斜率平滑天数，默认 2（项目口径）。调大更平滑、更迟钝。
#   w_slope_slow / w_slope_gap  两个因子权重，必须合计 = 1.0。
#   use_rsi       是否启用 RSI 超买过滤，默认 False（本版买入条件里不含 RSI）。
#                 若发现总在最高点接盘，可改成 True 并调 rsi_max。
#   stop_drawdown 回撤止损。本版 0.20（单持仓风险集中）。
#
# 【已知局限】（请务必了解，避免回测好看实盘吃亏）
#   1) 斜率是滞后指标：均线本身就是平均后的结果，等斜率确认向上时，
#      行情往往已经走了一段。这决定了它抓不到急涨起点，也会在顶部区
#      多扛一段才转向。这是用「稳」换来的代价。
#      再加一层滞后：EXPMA 金叉（快）与 MA20 斜率（慢）是两个不同速度的确认，
#      实际是「先金叉、若干天后 MA20 才转正」，所以入场点通常比纯金叉策略更晚。
#   2) 跨境ETF（纳指/日经/德国/沙特）有 QDII 溢价问题，溢价高时买入相当于多付钱。
#      本策略未做溢价过滤，若要严谨，应加 get_extras 查 IOPV 溢价率再决定是否买入。
#   3) ETF 上市不足 60 交易日会被自动跳过（本版 min_history=60）。
#   4) 每日检测用的是 14:50 的价格与截至昨日的指标（attribute_history 不含当日），
#      这是刻意的保守设计，避免用当天未走完的bar造成轻微未来函数。
#   5) slope_scale=100 会让 ETF 的日角度落在 ±30° 量级。这个数值本身没有
#      绝对意义（不是「真实角度」），只用于横向比较，且必须与项目口径一致。
#
# 【建议的验证方式】
#   在聚宽「研究」里先用 get_price 把这套打分逻辑离线复现一遍，
#   手动核对某个月选出的标的是否合理，再上回测，比直接看收益曲线靠谱得多。
# ═══════════════════════════════════════════════════════════════════════
