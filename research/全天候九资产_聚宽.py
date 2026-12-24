# -*- coding: utf-8 -*-
# 全天候·固定目标权重版（聚宽回测环境）
# ============================================================
# 完全按桥水全天候的"目标风险预算"固定权重配置，不再让算法自动算，
# 避免等风险贡献(ERC)把权重极端化(如短融100%)。
# 调仓: 每月首个交易日 09:35, 把每类资产调到目标权重的市值。
#
# 桥水经典目标权重(映射到9类):
#   股票30%  →  标普500 6% + 日经225 6% + 德国DAX 6% + 恒生港股 6% + 沪深300 6%
#   长期债40% → 长期国债 40%
#   中期债15% → 中短债   15%
#   黄金 7.5% → 黄金     7.5%
#   商品 7.5% → 豆粕     7.5%
# 合计 = 100%
# ============================================================

from jqdata import *


def initialize(context):
    set_option("avoid_future_data", True)
    set_option("use_real_price", True)
    set_slippage(PriceRelatedSlippage(0.0001), type="fund")
    set_order_cost(OrderCost(open_tax=0, close_tax=0,
                             open_commission=0.0001, close_commission=0.0001,
                             close_today_commission=0.0001, min_commission=5),
                   type="fund")
    log.set_level('order', 'error')
    log.set_level('system', 'error')
    log.set_level('strategy', 'info')
    set_benchmark("510300.XSHG")

    # ---- 目标权重(数字直接改这里) ----
    g.weights = {
        '标普500':  0.06,
        '日经225':  0.06,
        '德国DAX':  0.06,
        '恒生港股': 0.06,
        '沪深300':  0.06,
        '长期国债': 0.40,
        '中短债':   0.15,
        '黄金':     0.075,
        '豆粕':     0.075,
    }

    g.assets = {
        '标普500':  ('513500.XSHG', '标普500'),
        '日经225':  ('513520.XSHG', '日经225ETF'),
        '德国DAX':  ('513030.XSHG', '德国30(DAX)ETF'),
        '恒生港股': ('510900.XSHG', '恒生ETF'),
        '沪深300':  ('510300.XSHG', '沪深300ETF'),
        '长期国债': ('511260.XSHG', '10年国债'),
        '中短债':   ('511360.XSHG', '短融ETF海富通'),
        '黄金':     ('518880.XSHG', '黄金ETF'),
        '豆粕':     ('159985.XSHE', '豆粕ETF华夏'),
    }

    # 月内只调一次仓(每月首个交易日 09:35)
    g.threshold = 0.02   # 再平衡阈值: 当前权重偏离目标超过2%才调仓
    run_daily(rebalance, time='09:35')


def rebalance(context):
    """每月首个交易日：带再平衡阈值地把每类调到目标权重。

    只有当某类当前持仓权重偏离目标超过 g.threshold 时才调仓，
    避免"微调差额不足100份"导致聚宽报"开仓/平仓数量不能小于100"，
    同时更符合全天候低频低换手。
    """
    if context.current_dt.month == context.previous_date.month:
        return

    total = context.portfolio.total_value
    codes, weights = [], []
    for name, (code, note) in g.assets.items():
        w = g.weights.get(name)
        if w is None:
            continue
        codes.append(code)
        weights.append(w)

    # 权重归一化(防止手改总和不是100%)
    weights = [w / sum(weights) for w in weights]

    # 留 3% 现金缓冲
    cash_buffer = 0.03
    weights = [w * (1.0 - cash_buffer) for w in weights]

    log.info(f"📊 全天候固定权重调仓（{context.previous_date}）:")

    # 带再平衡阈值逐只调仓
    for i, c in enumerate(codes):
        name = next((''.join(k) for k, v in g.assets.items() if v[0] == c), c)
        w_target = weights[i]
        target_value = total * w_target

        # 当前持仓占组合比例
        cur = context.portfolio.positions.get(c)
        cur_value = cur.value if cur is not None else 0.0
        cur_w = (cur_value / total) if total > 0 else 0.0

        # 偏离小于阈值 → 跳过, 避免微调不足100份
        if abs(cur_w - w_target) < g.threshold:
            log.info(f"   {name:10s} {c:12s} 当前{cur_w:5.1%}→目标{w_target:5.1%} 偏离<{g.threshold:.0%} 跳过")
            continue

        try:
            order_target_value(c, target_value)
            log.info(f"   {name:10s} {c:12s} 当前{cur_w:5.1%}→目标{w_target:5.1%} 调仓")
        except Exception as e:
            log.info(f"   {name:10s} {c:12s} 调仓失败跳过: {e}")
