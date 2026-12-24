# -*- coding: utf-8 -*-
# 全球多资产·固定目标权重月再平衡（聚宽回测环境）
# ============================================================
# 组合结构（用户给定，合计 100%）：
#   A股组 10% ── 沪深300 3.333% + 中证主要消费 3.333% + 中证医药卫生 3.333%
#   港股组 10% ── 恒生ETF 5%    + 恒生消费 5%
#   海外股票 55%
#       纳斯达克100 15%   标普500 10%   日经225 20%
#       德国DAX 5%        法国CAC40 5%
#   半导体  5% ── 中韩半导体(QDII)
#   债券   20% ── 国债ETF
#
# 调仓：每月首个交易日 09:35，把每只 ETF 调到目标市值。
#
# ⚠ 风险提示：本组合 8/12 只是跨境 QDII ETF，溢价风险是本策略最主要的
#   隐性成本。见文件末尾「折溢价」说明与 premium_alert()。
# ============================================================

from jqdata import *


def initialize(context):
    # ---- 基础设置 ----
    set_option("avoid_future_data", True)      # 禁止使用未来数据
    set_option("use_real_price", True)         # 使用真实价格
    set_slippage(PriceRelatedSlippage(0.0002), type="fund")
    set_order_cost(OrderCost(open_tax=0, close_tax=0,
                             open_commission=0.0001,    # ETF 佣金万1
                             close_commission=0.0001,
                             close_today_commission=0.0001,
                             min_commission=5),
                   type="fund")
    set_benchmark("510300.XSHG")               # 基准：沪深300

    log.set_level('order', 'error')
    log.set_level('system', 'error')
    log.set_level('strategy', 'info')

    # ---- 目标权重：合计 1.0000（直接改这里的数字即可）----
    g.weights = {
        # A股组 10%（组内均分：10% / 3 = 3.333%）
        '沪深300':      0.033333,
        '中证消费':     0.033333,
        '中证医药':     0.033334,
        # 港股组 10%（组内均分：10% / 2 = 5%）
        '恒生ETF':      0.05,
        '恒生消费':     0.05,
        # 海外股票 55%
        '纳斯达克100':  0.15,
        '标普500':      0.10,
        '日经225':      0.20,
        '德国DAX':      0.05,
        '法国CAC40':    0.05,
        # 半导体 5%
        '中韩半导体':   0.05,
        # 债券 20%
        '国债':         0.20,
    }

    # ---- 标的映射：名称 -> (代码, 简称) ----
    g.assets = {
        '沪深300':     ('510300.XSHG', '沪深300ETF华泰柏瑞'),
        '中证消费':    ('560680.XSHG', '中证主要消费ETF广发'),
        '中证医药':    ('159929.XSHE', '中证医药卫生ETF汇添富'),
        '恒生ETF':     ('510900.XSHG', '恒生ETF易方达'),
        '恒生消费':    ('513970.XSHG', '恒生消费ETF景顺长城'),
        '纳斯达克100': ('513100.XSHG', '纳指ETF国泰'),
        '标普500':     ('513500.XSHG', '标普500ETF博时'),
        '日经225':     ('513520.XSHG', '日经225ETF华夏'),
        '德国DAX':     ('513030.XSHG', '德国30(DAX)ETF华安'),
        '法国CAC40':   ('513080.XSHG', '法国CAC40ETF华安'),
        '中韩半导体':  ('513310.XSHG', '中韩半导体ETF华泰柏瑞(QDII)'),
        '国债':        ('511010.XSHG', '国债ETF国泰(5年期)'),
    }

    # ---- 调仓参数 ----
    g.cash_buffer = 0.03      # 预留 3% 现金，避免满仓下单失败
    g.threshold = 0.02        # 偏离目标权重 <2% 则跳过，降低换手
    g.premium_warn = 0.03     # QDII 溢价告警阈值（3%）

    run_daily(rebalance, time='09:35')


def rebalance(context):
    """每月首个交易日：把每只 ETF 调到目标权重。

    用「月份是否变化」判断月初，比 month_no=1 更稳妥：
    遇节假日会自动顺延到当月第一个交易日，不会漏调。
    """
    # 同月内不重复调仓
    if context.current_dt.month == context.previous_date.month:
        return

    total = context.portfolio.total_value
    if total <= 0:
        return

    # ---- 组装目标权重 ----
    codes, names, weights = [], [], []
    for name, (code, _) in g.assets.items():
        w = g.weights.get(name)
        if w is None:
            continue
        codes.append(code)
        names.append(name)
        weights.append(w)

    wsum = sum(weights)
    if abs(wsum - 1.0) > 1e-6:                 # 以防手改权重后未凑满 100%
        weights = [w / wsum for w in weights]
        log.warning(f"⚠ 目标权重合计 {wsum:.4%}，已自动归一化到 100%")

    # ---- 折溢价检查（买入前）----
    if g.premium_warn > 0:
        for c, name in zip(codes, names):
            premium_alert(context, c, name)

    # ---- 逐只调仓 ----
    log.info("=" * 70)
    log.info(f"📊 全球多资产月再平衡  {context.current_dt.date()}  "
             f"组合总值 {total:,.0f}")

    for i, c in enumerate(codes):
        name = names[i]
        w_target = weights[i] * (1.0 - g.cash_buffer)   # 扣现金缓冲
        target_value = total * w_target

        pos = context.portfolio.positions.get(c)
        cur_value = pos.value if pos is not None else 0.0
        cur_w = cur_value / total
        drift = cur_w - w_target

        if abs(drift) < g.threshold:
            log.info(f"   {name:10s} {c}  当前{cur_w:7.2%} → 目标{w_target:7.2%}  "
                     f"偏离{drift:+7.2%}  跳过")
            continue

        try:
            order_target_value(c, target_value)
            log.info(f"   {name:10s} {c}  当前{cur_w:7.2%} → 目标{w_target:7.2%}  "
                     f"偏离{drift:+7.2%}  ✅调仓")
        except Exception as e:
            log.warning(f"   {name:10s} {c}  调仓失败: {e}")

    log.info("   ── 目标权重（已扣3%现金）──")
    log.info("   " + "  ".join(f"{n}{weights[i]*(1-g.cash_buffer):.1%}"
                               for i, n in enumerate(names)))
    log.info("=" * 70)


def premium_alert(context, code, name):
    """QDII ETF 折溢价告警。

    组合中 513100/513500/513520/513030/513080/513310/513970 均为 QDII，
    外汇额度紧张时场内价会显著高于净值（溢价），此时买入等于买贵，
    溢价回落会直接吞掉收益（513310 年内曾多次临停并发布风险提示）。
    """
    try:
        df = get_iopv(code, context.current_dt)
        iopv = float(df.iloc[0]) if df is not None and len(df) > 0 else 0.0
        price = get_current_data()[code].last_price
        if iopv > 0 and price > 0:
            premium = price / iopv - 1.0
            if premium > g.premium_warn:
                log.warning(f"⚠ {name} {code} 溢价 {premium:+.2%}（场内 {price:.3f} / "
                            f"IOPV {iopv:.3f}），建议延后买入或改用场外联接基金")
            else:
                log.info(f"   溢价检查 {name:10s} {premium:+.2%} 正常")
    except Exception as e:
        # 免费环境无 get_iopv 权限时静默跳过，不影响调仓
        log.debug(f"   溢价检查不可用({name}): {e}")


def after_code_changed(context):
    """代码修改后重建定时任务，保证调仓函数被正确挂载。"""
    unschedule_all()
    run_daily(rebalance, time='09:35')
