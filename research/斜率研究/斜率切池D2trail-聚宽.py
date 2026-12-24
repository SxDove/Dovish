# -*- coding: utf-8 -*-
"""
咕咕嘎嘎斜率 · 改进切池 + 确认3天 + D2 + trail6% —— 聚宽版
（2026-08-21 由斜率研究回测移植，原版：research/斜率研究/dd_control.py run_rot_dd）

【回测口径】（tushare 修复后数据，43只ETF × 3年 2023-08 ~ 2026-08，t日信号 → t+1持有，无费用）
  全仓切池 + D2 + trail6%：累计 +1875.4% / 最大回撤 −19.4%
  D2 触发 81 次 + trail 触发 7 次 = 空仓 87 天（12%），避开暴跌日后重新选强吃反弹
  换手约 96 次/年；双边费用 0.2%/次后 +1820%

【每日规则】（t 日收盘信号 → t+1 执行）
  ⓐ 大盘状态：510300 沪深300ETF 的 A20 角度（MA20 斜率角度，咕咕嘎嘎公式）
       A20 > +5° → 牛 ｜ A20 < −5° → 熊 ｜ 其余 → 震荡
  ⓑ 确认过滤：连续 3 天同一状态才切换（防震荡期信号抖动来回换池）
  ⓒ 池内选强（信号日数据：池内 A10>0 且 A20>0 中按 A10 降序取前 k）
       牛 → 成长池 top3（等权）｜ 熊 → 全池单强 ｜ 震 → 商品池 top1
  ⓓ 风控（持仓票任一触发 → 次日空仓，空仓 1 天后恢复选强）：
       D2   ：A5 角度单日变化 < −20°（斜率暴跌）
       trail：收盘 ≤ 信号日收盘 × 0.94（信号日收盘=每日刷新买入参考价 buy_ref）
  ⓔ buy_ref 每次信号日都刷新为信号日收盘（对齐回测实现，trail 基准跟随最新信号）

【聚宽实现要点】
  1. attribute_history(fq='pre') 前复权 → 天然规避 ETF 份额折算脏数据
     （tushare fund_daily 未复权在折算日 close 跳变 ±50%~220%，曾致收益虚高最多 4.4 倍）
  2. before_trading_start 用截至昨日的 K 线算信号（t-1 数据）存 g.target；
     handle_data 在 14:55 尾盘调仓（≈收盘价，对齐回测收盘价口径）
     ⚠️ 回测频率必须选「分钟」，日频下 handle_data 只在 09:30 调用（变开盘成交）
  3. 只在选票集合变化时才调仓（回测口径：picks 不变不换手，防每日微调摩擦）
  4. 显式 set_slippage(0)：聚宽默认滑点会吃掉高换手策略大半收益
     （实测本地：开盘成交+2‰费用 → +25.7%；尾盘+2‰ → +241.4%；开盘追高是最大杀手）
  5. 风控时序差异：回测循环用当日数据清零触发日收益（轻微乐观/前视）；聚宽无前视，
     触发次日才执行空仓 → 触发日收益实打实，聚宽结果会比回测略低（触发日多为暴跌日）

【咕咕嘎嘎公式】（与 fetch_slope_csv.gugu_angles 一致）
  MA_n(t) = mean(close[t-n+1..t])
  K(t)    = LN(MA_n(t) / MA_n(t-1))
  ANG(t)  = ATAN(K × 100) × 57.2958
  A_n(t)  = (ANG(t) + ANG(t-1)) / 2      # 两日平滑
"""
from jqdata import *
import numpy as np
import math
from collections import deque

RAD = 57.2958                # 180/π
CONFIRM_DAYS = 3             # 连续 3 天同状态才切换
D2_THR = -20.0               # A5 单日变化 < −20° → 次日空仓
TRAIL = 0.06                 # 收盘 ≤ buy_ref × 0.94 → 次日空仓
LOOKBACK = 90                # 角度计算取 K 线根数（A20 需 ≥23 根）

# ═══ 池子（与 market_timing_pool.CODE_LABELS 一致，43 只） ═══
GROWTH = [  # 成长 15：科技8 + 新能源4 + 军工 + 机床 + 创新药
    "562500", "516920", "515050", "159997", "159852", "159819",
    "512980", "159786", "515790", "159755", "516160", "512580",
    "512660", "159667", "159992",
]
COMMOD = [  # 商品 9：周期商品4（稀土/煤炭/钢铁/油气）+ 纯商品4（金银油粕）+ 有色期货
    "516780", "515220", "515210", "159697",
    "518880", "161226", "501018", "159985", "159980",
]
ALL = [  # 43 只全池
    "562500", "516920", "515050", "159997", "159852", "159819",
    "512980", "159786", "515790", "159755", "516160", "512580",
    "512660", "159667", "159992", "159825",
    "513100", "513500", "513000", "513180",
    "512690", "159730", "159647", "159883", "512010", "512890", "515080",
    "516010", "159611",
    "512800", "512400", "512880", "512070", "512200",
    "516780", "515220", "515210", "159697",
    "518880", "161226", "501018", "159985", "159980",
]


def jq(code):
    """6位代码 → 聚宽代码（5开头=沪XSHG，1开头=深XSHE）"""
    return code + (".XSHG" if code[0] == "5" else ".XSHE")


MARKET = jq("510300")  # 大盘状态代理：沪深300ETF


# ═══ 咕咕嘎嘎角度 ═══
def angle(closes, n):
    """A_n 角度（两日平滑，度）。closes 以当日为末根；数据不足返回 None。"""
    if len(closes) < n + 3:
        return None
    vals = []
    for end in (len(closes), len(closes) - 1):  # 当日 + 昨日
        ma_now = float(np.mean(closes[end - n:end]))
        ma_prev = float(np.mean(closes[end - n - 1:end - 1]))
        k = math.log(ma_now / ma_prev) if ma_prev > 0 else 0.0
        vals.append(math.atan(k * 100) * RAD)
    return (vals[0] + vals[1]) / 2.0


def snap(sec):
    """昨日收盘快照：a5(昨) / a5_y(前日) / a10 / a20 / close(昨)。
    before_trading_start 中 attribute_history 截至昨日 = 信号日数据。"""
    df = attribute_history(sec, LOOKBACK, "1d", ["close"], skip_paused=True, fq="pre")
    closes = [float(x) for x in df["close"]]
    if len(closes) < 23:
        return None
    return {
        "a5": angle(closes, 5),
        "a5_y": angle(closes[:-1], 5),
        "a10": angle(closes, 10),
        "a20": angle(closes, 20),
        "close": closes[-1],
    }


# ═══ 初始化 ═══
def initialize(context):
    set_benchmark(MARKET)
    set_option("use_real_price", True)
    set_option("avoid_future_data", True)
    # 滑点显式归零（聚宽默认滑点会吃光高换手策略；对齐回测 0 滑点口径）
    set_slippage(FixedSlippage(0.0))
    # ETF 佣金单边 0.1%（双边 0.2%/次 ≈ 回测费用口径）
    set_order_cost(OrderCost(open_tax=0, close_tax=0,
                             open_commission=0.001, close_commission=0.001,
                             close_today_commission=0, min_commission=5),
                   type="fund")
    g.all = [jq(c) for c in ALL]
    g.growth = [jq(c) for c in GROWTH]
    g.commod = [jq(c) for c in COMMOD]
    g.state = None        # 已确认状态："牛"/"熊"/"震荡"
    g.hist = deque(maxlen=CONFIRM_DAYS)  # 最近 CONFIRM_DAYS 天原始状态（滑动窗口）
    g.held = []           # 当前持仓票（尾盘调仓后更新，次日风控检查用）
    g.buy_ref = {}        # code -> 最新信号日收盘（trail 基准，每日刷新）
    g.target = []         # 今日目标持仓（before_trading_start 算出，14:55 执行）
    g.executed = False    # 当日是否已调仓
    log.info("咕咕嘎嘎切池D2trail 初始化：43只池，确认3天，D2<-20°，trail6%（请确认回测频率=分钟）")


# ═══ 每日开盘前：计算信号 → 调仓 ═══
def before_trading_start(context):
    # ── 1. 快照全部池 + 大盘（信号日 = 昨日数据）──
    data = {}
    ok = True
    for sec in g.all:
        s = snap(sec)
        if s is None:
            ok = False
        data[sec] = s
    mkt = snap(MARKET)

    target = []
    if mkt is None or not ok:
        log.warning("信号数据不足（预热期），今日空仓")
    else:
        # ── 2. 大盘状态 + 确认 3 天（滑动窗口：最近 3 天同状态即切换，对齐回测 conf_state）──
        st = "牛" if mkt["a20"] > 5 else ("熊" if mkt["a20"] < -5 else "震荡")
        if g.state is None:
            g.state = st
        g.hist.append(st)
        if len(g.hist) >= CONFIRM_DAYS and len(set(g.hist)) == 1:
            g.state = g.hist[-1]

        # ── 3. 风控：D2 / trail（任一持仓票触发 → 今日空仓，明日恢复选强）──
        trig = False
        for sec in g.held:
            s = data[sec]
            if s["a5"] - s["a5_y"] < D2_THR:
                trig = True
                log.info(f"风控 D2：{sec} A5 {s['a5']-s['a5_y']:+.1f}° → 空仓")
            if sec in g.buy_ref and s["close"] <= g.buy_ref[sec] * (1 - TRAIL):
                trig = True
                log.info(f"风控 trail：{sec} 收盘{s['close']:.3f} ≤ 参考{g.buy_ref[sec]:.3f}×0.94 → 空仓")
        if trig:
            pass  # target 保持 []，卖出全部
        else:
            # ── 4. 按确认状态选池选票（信号日 = 昨日数据）──
            if g.state == "牛":
                pool, k = g.growth, 3
            elif g.state == "熊":
                pool, k = g.all, 1
            else:
                pool, k = g.commod, 1
            cand = [sec for sec in pool
                    if data[sec]["a10"] > 0 and data[sec]["a20"] > 0]
            cand.sort(key=lambda sec: data[sec]["a10"], reverse=True)
            target = cand[:k]
            # buy_ref 每日刷新为信号日收盘（对齐回测：trail 基准跟随最新信号）
            for sec in target:
                g.buy_ref[sec] = data[sec]["close"]
            if target:
                log.info(f"[{g.state}段] 持仓{len(target)}只: {', '.join(target)}")

    # ── 5. 今日目标（14:55 handle_data 执行）──
    g.target = list(target)
    g.executed = False


def handle_data(context, data):
    """尾盘 14:55 调仓（对齐回测收盘价口径；需回测频率=分钟，日频下此函数只在 09:30 调用）"""
    if g.executed:
        return
    if context.current_dt.hour != 14 or context.current_dt.minute < 55:
        return
    g.executed = True
    target = g.target
    # 只在选票集合变化时换手（回测口径：picks 不变不换手，防每日微调摩擦）
    if set(target) == set(g.held):
        return
    per = context.portfolio.total_value / len(target) if target else 0
    for sec in g.all:
        cur = context.portfolio.positions[sec].total_amount \
            if sec in context.portfolio.positions else 0
        if sec in target:
            place(context, sec, per)
        elif cur > 0:
            place(context, sec, 0)
    # 持仓与 buy_ref 同步（次日风控检查用）
    g.held = list(target)
    for sec in list(g.buy_ref):
        if sec not in target:
            del g.buy_ref[sec]


def place(context, sec, target_value):
    """调仓到目标市值（100 份整数手；涨跌停/停牌聚宽自动跳过成交）"""
    price = get_current_data()[sec].last_price
    if not price or price <= 0:
        return
    amt = int(target_value / price) // 100 * 100
    if amt <= 0 and target_value > 0:
        amt = 100
    cur = context.portfolio.positions[sec].total_amount \
        if sec in context.portfolio.positions else 0
    diff = amt - cur
    if diff != 0:
        order(sec, diff)
