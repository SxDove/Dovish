# 克隆自聚宽文章：https://www.joinquant.com/post/72545
# 标题：这是算送给一些人的一场造化跟财富至于那些无知的人就算了，千万别来
# 作者：末墨46

# ============================================================================
# 四模式量化交易策略 v2（首板 + 一进二 + 弱转强 + 主动弱转强）【实盘版·真实下单】
# 记忆#53整合版：寒菱因子+上涨无量风控+全涨幅基于pre_close
# 2026-08-10 由邮件版复制：实盘环境真实委托（买挂涨停价/卖挂跌停价）+ 模拟账本同步
# ⚠️ 本文件会真实下单，投入实盘前请确认参数与风控！
# ============================================================================

import datetime as dt
import pandas as pd
import numpy as np
from types import SimpleNamespace
try:
    import talib
except Exception:
    talib = None  # PT平台若无talib则跳过

# ============================================================================
# 【实盘版】真实下单 + 模拟账本（2026-08-10 由邮件版复制改造）
# 与邮件版差异：order_target_value/order_target 在实盘环境发送真实委托，
#   买入挂涨停价限价单（防止买不上）、卖出挂跌停价限价单（防止卖不出），
#   下单成功后同步更新模拟账本（sim_positions/sim_cash，成交价≈委托价，
#   误差一个价位内，持仓判断逻辑零改动）。
# 回测/研究环境行为与邮件版完全一致（纯模拟记账，不发真实委托）。
# 邮件通知保留：真实下单 + 交易邮件提醒并存。
# ⚠️ 真实资金风险：实盘运行前请确认策略参数与风控设置！
# ============================================================================
try:
    # 保存平台原生订单 API 引用（必须在下方同名模拟/包装函数定义之前执行，
    # 否则被遮蔽后无法调用原生委托——参见 get_industry_stocks 同款坑）
    _NATIVE_ORDER_TARGET_VALUE = order_target_value
    _NATIVE_ORDER_TARGET = order_target
except NameError:
    _NATIVE_ORDER_TARGET_VALUE = _NATIVE_ORDER_TARGET = None

# 撤单函数探测（PTrade 撤单函数名未在文档确认，运行时按常见名探测；
# 若平台用其它名字，策略日志会提示，告诉用户补名即可）
_CANCEL_ORDER = None
for _cn in ('cancel_order', 'order_cancel'):
    try:
        _CANCEL_ORDER = globals()[_cn]
        break
    except KeyError:
        continue

SIM_INIT_CASH = 1000000.0   # 模拟初始资金（元）

class _SimPosition:
    """持仓对象（兼容 pos_* 函数的 getattr 兜底）：
    回测/研究=模拟账本构建；实盘=从真实 Position 对象包装（柜台6s同步，唯一账本）"""
    @classmethod
    def from_real(cls, pos, code):
        """从 PTrade 真实 Position 对象包装（字段：sid/amount/enable_amount/
        last_sale_price/cost_basis/today_amount）"""
        amt = int(getattr(pos, 'amount', 0))
        enable = int(getattr(pos, 'enable_amount', amt))
        cb = float(getattr(pos, 'cost_basis', 0) or 0)
        px = float(getattr(pos, 'last_sale_price', 0) or 0)
        px = px if px > 0 else cb
        return cls(code, {'amount': amt, 'cost': cb if cb > 0 else px,
                          'price': px, 'closeable': enable,
                          'today': int(getattr(pos, 'today_amount', 0))})

    def __init__(self, code, info):
        self.security = code
        self.sid = code
        self.amount = int(info.get('amount', 0))
        self.total_amount = self.amount
        self.enable_amount = int(info.get('closeable', self.amount))
        self.closeable_amount = self.enable_amount
        # 今日开仓数量（T+1 判断用）：实盘来自柜台 today_amount；
        # 模拟账本按 date 字段判断（date==今日 → 全部为今日买入）
        self.today_amount = int(info.get('today', 0))
        if 'today' not in info and info.get('date') == dt.date.today().strftime('%Y-%m-%d'):
            self.today_amount = self.amount
        self.avg_cost = float(info.get('cost', 0))
        self.cost_basis = self.avg_cost
        self.price = float(info.get('price', self.avg_cost))
        self.last_sale_price = self.price
        self.value = self.price * self.amount

def sim_positions():
    """持仓 dict（code -> _SimPosition）：
    实盘 = 真实账户持仓（context.portfolio.positions，柜台6s同步，唯一账本——
    实盘版不再维护模拟仓位）；回测/研究 = 模拟账本"""
    if _is_trade_env():
        ctx = getattr(g, '_ctx', None)
        try:
            portfolio = getattr(ctx, 'portfolio', None)
            real_pos = getattr(portfolio, 'positions', None) or {}
            out = {}
            for code, pos in real_pos.items():
                amt = int(getattr(pos, 'amount', 0))
                if amt <= 0:
                    continue
                out[to_ptrade_code(code)] = _SimPosition.from_real(pos, code)
            return out
        except Exception:
            pass  # 取真实持仓失败 → 回落模拟账本（防御性，正常不会发生）
    out = {}
    for code, info in getattr(g, 'sim_positions_raw', {}).items():
        try:
            out[code] = _SimPosition(code, info)
        except Exception:
            continue
    return out

def _sim_price(security):
    try:
        return get_current_data()[security].last_price
    except Exception:
        return 0.0

def _sim_buy(security, value):
    """模拟买入：按目标金额买入（不真实委托）"""
    price = _sim_price(security)
    if price <= 0:
        return None
    amount = int(value / price / 100) * 100
    if amount <= 0:
        return None
    cost = amount * price
    g.sim_cash = getattr(g, 'sim_cash', SIM_INIT_CASH) - cost
    g.sim_positions_raw[security] = {
        'amount': amount, 'cost': price, 'price': price,
        'closeable': 0,  # T+1：当日买入不可卖
        'date': dt.date.today().strftime('%Y-%m-%d'),
    }
    log.info(f"【模拟买入】{security} {amount}股 @{price:.2f} 耗资{cost:.0f}元 剩余现金{g.sim_cash:.0f}")
    return 'SIM_BUY'

def _sim_sell(security, target_amount=0):
    """模拟卖出：与真实 order_target 语义一致 —— target_amount=目标持仓量，
    0 表示清仓；卖出数量 = 当前持仓 - 目标持仓，且不超过可卖部分（T+1）。
    【修复】原实现把 target_amount 当"卖出数量"，与调用方（sell_1030_half_position
    传目标持仓量）语义相反，含当日买入时会卖错数量并违反 T+1。"""
    pos = g.sim_positions_raw.get(security)
    if pos is None:
        return None
    closeable = int(pos.get('closeable', pos['amount']))
    if target_amount == 0:
        sell_amount = closeable  # 清仓 = 只卖可卖部分，T+1 当日买入保留
    else:
        sell_amount = max(pos['amount'] - min(target_amount, pos['amount']), 0)
        sell_amount = min(sell_amount, closeable)  # 不能卖不可卖部分
    if sell_amount <= 0:
        return None
    price = _sim_price(security) or pos['price']
    proceeds = sell_amount * price
    g.sim_cash = getattr(g, 'sim_cash', SIM_INIT_CASH) + proceeds
    pos['amount'] -= sell_amount
    pos['closeable'] = max(0, closeable - sell_amount)
    if pos['amount'] <= 0:
        g.sim_positions_raw.pop(security, None)
    log.info(f"【模拟卖出】{security} {sell_amount}股 @{price:.2f} 回笼{proceeds:.0f}元 剩余现金{g.sim_cash:.0f}")
    return 'SIM_SELL'


# ============================================================================
# 【邮件版】交易邮件通知
# 配置：QQ邮箱 + SMTP授权码（PTrade 仅支持QQ邮箱，set_email_info/send_email）
#   邮箱/授权码与双翼凌霄 send_trade_email 一致（实盘已验证可用）
# ============================================================================
EMAIL_CONFIG = {
    'address': 'your_email@example.com',     # 发件/收件邮箱
    'smtp_code': 'YOUR_EMAIL_AUTH_CODE',   # SMTP授权码（双翼凌霄同款）
    'subject': '【打板策略】交易提醒',
}
EMAIL_ENABLED = True   # 总开关：False 关闭全部邮件

# 【邮件版】竞价多时间点采集总开关
#   False（默认）：关闭 盘前预置选股(build_auction_watch_pool) + 09:15-09:25 轮询采集
#                  → 寒菱价格稳定性 std 走单点中性 3 分（与回测一致），零额外 API 调用
#   True：实盘盘前用昨日数据预置 watch_pool（昨日涨停/炸板/近10日涨停/涨幅2~9%量比>1.5，
#          Tushare 实测去重 ~1142 只），09:15-09:25 每 60 秒批量快照 →
#          09:28 寒菱 std 用真实多时间点序列计算（0~15 分）
AUCTION_COLLECT_ENABLED = False

# ============================================================================
# 【邮件版】卖出端优化总开关与参数（2026-08-08 新增，依据聚宽《卖点优化复盘》）
#   四件套（全部挂在总开关下，任一子开关可单独关）：
#     ① 早盘动态止盈 + 回落止盈（分级回撤线）：未封板持仓按冲高力度分级，
#        从日内高点回撤 N% 立刻走——锁住冲高利润，不无脑拿到尾盘
#     ② 不赌回封：曾封板但开板后观察窗口内未回封 → 到点就走，不赌下午回封
#     ③ ATR止损：从日内高点回撤 k×ATR（分钟振幅均值），随波动率自适应伸缩
#     ④ 10:00 时限真正执行：平开/低开卖出档案的 time_exit 原"仅展示"，
#        现在到点未封板即退出
#   DYNAMIC_TP_ENABLED=False → 全部回到原卖出逻辑（-7%硬止损 + 14:30尾盘清仓）
#   注意：首板(sb)模式走 sb_intraday 尾盘策略，不套用动态止盈
# ============================================================================
DYNAMIC_TP_ENABLED = True        # 总开关：动态止盈/不赌回封/ATR止损/时限
TRAIL_ENABLED = True             # ① 分级回落止盈（早盘动态止盈）
TRAIL_ACTIVATE_TIME = '09:45'    # 分级回撤线启用时间（09:45 前用宽松档）
TRAIL_EARLY_DIST = 6.0           # 09:30-09:45 宽松档回撤%（防开盘冲高回落洗盘甩下车）
TRAIL_TIERS = [                  # 分级档位: [冲高幅度下限%, 回撤%]（按冲高力度分级触发）
    (8.0, 4.0),                  # 冲高 ≥8% 未封 → 从高点回撤 4% 走
    (5.0, 3.0),                  # 冲高 5~8%     → 回撤 3% 走
    (3.0, 2.0),                  # 冲高 3~5%     → 回撤 2% 走
    # 冲高 <3% 不触发（交给 -7% 硬止损 / 时限）
]
NO_RE_SEAL_ENABLED = False       # ② 不赌回封（2026-08-08 按用户要求还原原版：开板后等回封，不设观察窗卖出）
NO_RE_SEAL_WINDOW_MIN = 5        # 开板后观察窗口（分钟），窗口内未回封 → 卖出
ATR_STOP_ENABLED = True          # ③ ATR止损（与分级回撤线并存，谁先触发谁卖）
ATR_MULT = 1.0                   # ATR倍数：回撤距离 = k × 分钟振幅均值
ATR_LOOKBACK_MIN = 30            # ATR计算窗口（最近N根分钟线；不足5根时退回固定百分比线）
TIME_EXIT_ENABLED = True         # ④ 10:00 时限真正执行

def send_trade_email(subject, content):
    """交易邮件通知（仅实盘，PTrade send_email）。
    同分钟最多发1封（直接跳过不阻塞，避免影响交易节奏）。
    参考：双翼凌霄 send_trade_email（实盘已验证）"""
    try:
        if not EMAIL_ENABLED or not _is_trade_env():
            return False
        now_min = dt.datetime.now().strftime('%Y%m%d%H%M')
        last = getattr(g, '_last_email_key', '')
        if last == now_min:
            return False
        g._last_email_key = now_min
        send_email(send_email_info=EMAIL_CONFIG['address'],
                   get_email_info=[EMAIL_CONFIG['address']],
                   smtp_code=EMAIL_CONFIG['smtp_code'],
                   info=content,
                   subject=subject)
        log.info(f"【邮件】已发送: {subject}")
        return True
    except NameError:
        return False
    except Exception as e:
        log.error(f"【邮件】发送异常: {e}")
        return False

# ============================================================================
# 买入邮件分钟级汇总（2026-08-05）
#   原 send_trade_email 有"同分钟最多发1封"限制（上方131行）→ 同分钟多笔买入时
#   后面的买入邮件被静默丢弃。改为入队攒批：同一分钟的所有买入合并为一封，
#   分钟切换时由 handle_data 统一发送，每笔含触发条件 + 五维明细。
#   增强维度仅在对应路径计算过时显示（一进二兜底/ZRZQ 无增强 → 不编造）。
# ============================================================================
def _queue_buy_email(subject, content):
    """买入邮件入队（不立即发送）。同一分钟多笔买入合并为一封。"""
    try:
        batch = getattr(g, 'buy_email_batch', None)
        if batch is None:
            g.buy_email_batch = batch = []
        if not batch:
            now = dt.datetime.now()
            g.buy_email_batch_minute = (now.hour, now.minute)
        batch.append((subject, content))
    except Exception:
        pass  # 入队失败不影响交易

def _flush_buy_emails():
    """发送攒批的买入汇总邮件（一封，含该分钟全部买入明细）。"""
    try:
        batch = getattr(g, 'buy_email_batch', None)
        if not batch:
            return
        g.buy_email_batch = []
        bm = getattr(g, 'buy_email_batch_minute', None)
        hhmm = f"{bm[0]:02d}:{bm[1]:02d}" if bm else ''
        lines = []
        for subject, content in batch:
            lines.append(f"▸ {subject}")
            for ln in str(content).split('\n'):
                lines.append(f"   {ln}")
        send_trade_email(f"【买入汇总·{len(batch)}笔】{hhmm}", "\n".join(lines))
    except Exception:
        pass

def _enh_breakdown_str(signals):
    """增强因子子维度明细：增强X/100(速X/量X/放X/均X/板X)。
    无 breakdown 数据时返回空串（增强只显示总分，不编造子项）。"""
    try:
        es = signals.get('enhanced_breakdown', {}) or {}
        if not isinstance(es, dict):
            return ''
        parts = []
        for label, key in (('速', 'rise_speed'), ('量', 'volume_ratio'), ('放', 'volume_amplify'),
                           ('均', 'avg_line_support'), ('板', 'sector_strength')):
            v = (es.get(key, {}) or {}).get('raw_score', 0)
            parts.append(f"{label}{v}")
        return '(' + '/'.join(parts) + ')'
    except Exception:
        return ''


def _w5_breakdown_str(signals):
    """五维子维度明细：攻质(斜/撤/大/尾) 攻波(连/偏/大) 强度(高/低/当/位) 竞价(换/量比/涨/委)。
    有详情才展开，无详情不编造（返回空串）。"""
    try:
        parts = []
        ad = signals.get('attack_details', {}) or {}
        if isinstance(ad, dict) and ad:
            parts.append(f"攻质{signals.get('today_attack_quality', 0)}(斜{ad.get('slope_per_min', 0):.4f}/撤{ad.get('max_drawdown_pct', 0):.2f}%/大{ad.get('big_order_pct', 0):.2f}/尾{ad.get('final_5min_pct', 0):.2f}%)")
        wd = signals.get('attack_wave_details', {}) or {}
        if isinstance(wd, dict) and wd:
            parts.append(f"攻波{signals.get('attack_wave', 0)}(连{wd.get('consecutive_max', 0)}/偏{wd.get('price_deviation', 0):.2%}/大{wd.get('large_ratio', 0):.2f})")
        sd = signals.get('intraday_details', {}) or {}
        if isinstance(sd, dict) and sd:
            parts.append(f"强度{signals.get('intraday_strength', 0):.0f}(高{sd.get('day_high', 0):.2f}/低{sd.get('day_low', 0):.2f}/当{sd.get('current', 0):.2f}/位{sd.get('position_in_range', 0):.0f}%)")
        ad2 = signals.get('auction_details', {}) or {}
        if isinstance(ad2, dict) and ad2:
            parts.insert(0, f"竞价({ad2.get('auction_turnover', 0):.1%}换/量比{ad2.get('auction_vol_ratio', 0):.0f}/涨{ad2.get('auction_chg_pct', 0):.1f}%/委{ad2.get('auction_weibi', 0):.0f})")
        return (' | ' + ' '.join(parts)) if parts else ''
    except Exception:
        return ''





def _sell_plan_text(cond):
    """09:27 开盘分类的卖出条件 → 可读文本"""
    try:
        if not cond:
            return '待开盘分类'
        if cond.get('is_limit_up'):
            return '开盘涨停→持有'
        t = cond.get('type', '')
        if t == 'sb_intraday':
            return '首板-尾盘止盈止损'
        op = cond.get('open_pct', 0)
        sl = cond.get('stop_loss', '')
        te = cond.get('time_exit', '')
        if t == 'high_open':
            return f"高开{op:.1f}%→止损0%/{te or '14:30'}退出"
        if t == 'flat_open':
            return f"平开{op:.1f}%→止损{sl}%/{te or '10:00'}退出"
        if t == 'low_open':
            return f"低开{op:.1f}%→止损{sl}%/{te or '10:00'}退出"
        if t == 'extreme_low':
            return '极端低开→立即卖出'
        return f"开盘{op:.1f}%"
    except Exception:
        return '待开盘分类'

def _send_daily_summary(context, tag, include_trade=True):
    """【邮件版】每日汇总邮件（盘前/盘尾共用）
    tag: '盘前'（09:26选股后发，持仓为昨日遗留，买入卖出未发生 → 只发持仓+选股）
         '盘尾'（14:55收盘发，持仓已更新收盘价，买入卖出完整 → 四大块）
    include_trade: True 时含【今日买入】【今日卖出】块"""
    try:
        def _fmt_stocks(stocks, limit=8):
            if not stocks:
                return "  无"
            return "\n".join(f"  {s}({get_security_name(s)})" for s in (stocks if limit is None else stocks[:limit]))
        mode_cn = {'sb': '首板', 'yje': '一进二', 'rzq': '弱转强', 'zrzq': 'ZRZQ'}

        # ① 今日选股
        sel = (f"一进二({len(g.yje_stock_list)}只):\n{_fmt_stocks(g.yje_stock_list, limit=None)}\n"
               f"弱转强({len(g.rzq_stock_list)}只):\n{_fmt_stocks(g.rzq_stock_list, limit=None)}\n"
               f"首板({len(g.sb_stock_list)}只):\n{_fmt_stocks(g.sb_stock_list, limit=None)}\n"
               f"主动弱转强({len(g.zrzq_stock_list)}只):\n{_fmt_stocks(g.zrzq_stock_list, limit=None)}\n"
               f"情绪周期:{g.sentiment_cache.get('phase', 'unknown')} | 优先级:{g.priority_config}")

        # ② 今日买入（盘前通常为空；盘尾显示当日全部）
        buy_lines = []
        for code, r in sorted(g.buy_records.items(),
                              key=lambda x: str(x[1].get('time', ''))):
            t = r.get('time', '')
            t_str = t.strftime('%H:%M') if hasattr(t, 'strftime') else str(t)[:5]
            buy_lines.append(f"  {t_str} {code}({get_security_name(code)}) "
                             f"{r.get('price', 0):.2f}元 {mode_cn.get(r.get('mode', ''), r.get('mode', ''))} | {r.get('reason', '')[:30]}")
        buys = "\n".join(buy_lines) if buy_lines else "  今日无买入"

        # ③ 今日卖出（盘前通常为空；盘尾显示当日全部）
        sell_lines = [f"  {s.get('time', '')} {s.get('stock', '')}({s.get('name', '')}) "
                      f"盈亏{s.get('profit_pct', 0):+.2f}% 回笼{s.get('amount', 0):.0f}元 | {s.get('reason', '')}"
                      for s in getattr(g, 'daily_sell_records', [])]
        sells = "\n".join(sell_lines) if sell_lines else "  今日无卖出"

        # ④ 当前持仓（盘前=昨日遗留价；盘尾=当日收盘价）
        pos_lines = []
        for code, info in getattr(g, 'sim_positions_raw', {}).items():
            p = _SimPosition(code, info)
            profit = (p.price - p.avg_cost) / p.avg_cost * 100 if p.avg_cost > 0 else 0
            pos_lines.append(f"  {code}({get_security_name(code)}) {p.amount}股 成本{p.avg_cost:.2f} 现价{p.price:.2f} 盈亏{profit:+.2f}%")
        pos = ("\n".join(pos_lines) if pos_lines else "  空仓")
        pos = (f"总资产:{portfolio_total_value(context):.0f}元 | 现金:{portfolio_cash(context):.0f}元\n" + pos)

        if include_trade:
            content = (f"【当前持仓】\n{pos}\n\n"
                       f"【今日选股】\n{sel}\n\n"
                       f"【今日买入】\n{buys}\n\n"
                       f"【今日卖出】\n{sells}")
        else:
            # 盘前（09:28 竞价预计算后发）：以候选形式展示买入卖出
            #   【当前持仓·今日卖出候选】= 昨日持仓 + 09:27开盘分类的卖出计划
            #   【今日选股·今日买入候选】= 四模式监控池 + 09:28竞价评分（买入计划）
            #   【今日卖出】= 09:27极端低开等已触发的卖出（有则显示）
            pos_lines = []
            sell_conds = getattr(g, 'sell_conditions', {})
            for code, info in getattr(g, 'sim_positions_raw', {}).items():
                p = _SimPosition(code, info)
                profit = (p.price - p.avg_cost) / p.avg_cost * 100 if p.avg_cost > 0 else 0
                plan = _sell_plan_text(sell_conds.get(code, {}))
                pos_lines.append(f"  {code}({get_security_name(code)}) {p.amount}股 成本{p.avg_cost:.2f} 现价{p.price:.2f} 盈亏{profit:+.2f}% | {plan}")
            pos = ("\n".join(pos_lines) if pos_lines else "  空仓")
            pos = (f"总资产:{portfolio_total_value(context):.0f}元 | 现金:{portfolio_cash(context):.0f}元\n" + pos)

            # 竞价评分（09:28 预计算，买入候选依据，含各维度详情）
            auction_scores = {}
            for key in ('yje_auction_scores', 'sb_auction_scores', 'rzq_auction_scores'):
                for code, val in getattr(g, key, {}).items():
                    try:
                        if isinstance(val, (tuple, list)) and len(val) >= 2:
                            auction_scores[code] = (float(val[0]),
                                                    val[1] if isinstance(val[1], dict) else {})
                        else:
                            auction_scores[code] = (float(val), {})
                    except Exception:
                        pass

            # ① 今日选股（纯股票池）
            sel = (f"一进二({len(g.yje_stock_list)}只):\n{_fmt_stocks(g.yje_stock_list, limit=None)}\n"
                   f"弱转强({len(g.rzq_stock_list)}只):\n{_fmt_stocks(g.rzq_stock_list, limit=None)}\n"
                   f"首板({len(g.sb_stock_list)}只):\n{_fmt_stocks(g.sb_stock_list, limit=None)}\n"
                   f"主动弱转强({len(g.zrzq_stock_list)}只):\n{_fmt_stocks(g.zrzq_stock_list, limit=None)}\n"
                   f"情绪周期:{g.sentiment_cache.get('phase', 'unknown')} | 优先级:{g.priority_config}")

            # ② 今日买入候选（独立一块，与【今日卖出】同格式：按竞价评分排序全量，含评分详情）
            yje_set = set(g.yje_stock_list)
            sb_set = set(g.sb_stock_list)
            rzq_set = set(g.rzq_stock_list) | set(g.zrzq_stock_list)
            buy_lines = []
            for code, (sc, det) in sorted(auction_scores.items(), key=lambda x: -x[1][0]):
                if sc <= 0:
                    continue
                if code in yje_set:
                    mode = '一进二'
                elif code in sb_set:
                    mode = '首板'
                elif code in rzq_set:
                    mode = '弱转强'
                else:
                    continue
                det = det or {}
                d_str = (f"换手{det.get('turnover_score', 0)} 量比{det.get('vol_ratio_score', 0)} "
                         f"涨幅{det.get('chg_score', 0)} 委比{det.get('weibi_score', 0)} 寒菱{det.get('jd_factor_v2', 0)}")
                buy_lines.append(f"  09:28 {code}({get_security_name(code)}) 竞价{sc:.0f}/90 {mode} | {d_str}")
            buys = "\n".join(buy_lines) if buy_lines else "  今日无买入候选"

            # ③ 今日已触发卖出（09:27 极端低开等）
            sell_lines = [f"  {s.get('time', '')} {s.get('stock', '')}({s.get('name', '')}) "
                          f"盈亏{s.get('profit_pct', 0):+.2f}% 回笼{s.get('amount', 0):.0f}元 | {s.get('reason', '')}"
                          for s in getattr(g, 'daily_sell_records', [])]
            sells = "\n".join(sell_lines) if sell_lines else "  今日无卖出"

            content = (f"【当前持仓·今日卖出候选】\n{pos}\n\n"
                       f"【今日选股】\n{sel}\n\n"
                       f"【今日买入】\n{buys}\n\n"
                       f"【今日卖出】\n{sells}")
        send_trade_email(f"【每日汇总·{tag}】{get_current_dt(context).strftime('%Y-%m-%d')}", content)
    except Exception as e:
        log.error(f"【邮件】汇总邮件异常({tag}): {e}")

# ============================================================================
# 第一部分：工具函数（四模式通用）
# ============================================================================

# ============================================================================
# PTrade 适配层（保持聚宽 API 签名，底层映射到恒生 PTrade API）
# 用途：打板策略.py（聚宽版） → 打板策略-PT.py（PTrade版）
# 参考已验证代码：趋势-pt.py（策略跑通版）+ PT-双翼凌霄5.0.py
# 依据：2026-08-01 PT研究环境第一轮字段打印结果（见 打板策略-PT转化说明.md）
#
# ⚠️ TODO 标注处 = 仍需实盘/第二轮研究环境确认
# ============================================================================

# ---------------------------------------------------------------
# 1. 代码格式转换：聚宽 XSHG/XSHE → PTrade SS/SZ
# ---------------------------------------------------------------

_code_cache = {}

def to_ptrade_code(stock):
    """转换为PTrade代码格式：600000.SS / 000001.SZ
    【性能优化】纯函数 → dict 缓存：回测实测被调 1278 万次（约53秒），
    全市场实际代码仅 ~5500 种 → 首次计算 + O(1) 查表（<1秒），逻辑零变化"""
    if stock is None:
        return stock
    try:
        hit = _code_cache.get(stock)
        if hit is not None:
            return hit
    except TypeError:
        pass  # 不可哈希输入（如list）→ 走原逻辑 str(stock)，行为与原版一致
    code = str(stock).strip()
    if code.endswith('.XSHG'):
        r = code.replace('.XSHG', '.SS')
    elif code.endswith('.XSHE'):
        r = code.replace('.XSHE', '.SZ')
    elif code.endswith('.SH'):
        r = code[:-3] + '.SS'
    elif code.endswith('.SZ') or code.endswith('.SS'):
        r = code
    else:
        raw = code.split('.')[0].zfill(6)
        r = raw + ('.SS' if raw.startswith(('5', '6', '9')) else '.SZ')
    _code_cache[stock] = r
    return r

def to_ptrade_codes(stocks):
    if isinstance(stocks, (list, tuple, set, pd.Index)):
        return [to_ptrade_code(s) for s in stocks]
    return to_ptrade_code(stocks)

def _as_yyyymmdd(date):
    return transform_date(date, 'str').replace('-', '')

# ---------------------------------------------------------------
# 2. 时间与上下文适配
# ---------------------------------------------------------------

def get_current_dt(context):
    current_dt = getattr(context, 'current_dt', None)
    if current_dt is not None:
        return current_dt
    blotter = getattr(context, 'blotter', None)
    if blotter is not None:
        return getattr(blotter, 'current_dt', None)
    return dt.datetime.now()

def get_previous_date(context):
    previous_date = getattr(context, 'previous_date', None)
    if previous_date is not None:
        return previous_date
    try:
        return get_trading_day(-1)
    except Exception:
        return dt.date.today() - dt.timedelta(days=1)

def trade_day_to_str(day):
    if hasattr(day, 'strftime'):
        return day.strftime('%Y-%m-%d')
    return str(day)[:10]

def is_backtest(context):
    return hasattr(context, 'sim_params')

# ---------------------------------------------------------------
# 3. 账户与持仓字段适配（PTrade 字段名与聚宽不同）
# ---------------------------------------------------------------

def portfolio_total_value(context):
    """总资产：实盘=真实账户 portfolio_value（6s柜台同步，买入金额按真实总资产折算
    仓位比例，绝不用模拟盘 100 万基准）；回测/研究环境=模拟账本"""
    if _is_trade_env():
        try:
            v = float(getattr(getattr(context, 'portfolio', None), 'portfolio_value', 0) or 0)
            if v > 0:
                return v
        except Exception:
            pass
    cash = getattr(g, 'sim_cash', SIM_INIT_CASH)
    return cash + sum(p.value for p in sim_positions().values())

def portfolio_cash(context):
    """可用现金：实盘=真实账户 cash（买入前资金校验用真实可用资金）；
    回测/研究环境=模拟现金"""
    if _is_trade_env():
        try:
            v = float(getattr(getattr(context, 'portfolio', None), 'cash', 0) or 0)
            if v > 0:
                return v
        except Exception:
            pass
    return getattr(g, 'sim_cash', SIM_INIT_CASH)

def _sync_initial_positions(context):
    """【实盘版】开盘打印真实持仓概览（sim_positions 已直接读真实账户，无需同步账本；
    已有持仓无模式标记 → 卖出判断走 'unknown' 兜底，统一卖出逻辑不受影响）"""
    if not _is_trade_env():
        return
    try:
        positions = sim_positions()
        if not positions:
            log.info("【实盘持仓】开盘无持仓")
            return
        log.info(f"【实盘持仓】开盘真实持仓 {len(positions)} 只：")
        for code, p in positions.items():
            log.info(f"  {code} 总{pos_amount(p)}股 可卖{pos_closeable_amount(p)}股"
                     f" 成本{pos_cost(p):.2f} 现价{pos_price(p):.2f}")
    except Exception as e:
        log.warning(f"【实盘持仓】读取异常: {str(e)[:100]}")

def pos_amount(position):
    return getattr(position, 'total_amount', getattr(position, 'amount', 0))

def pos_closeable_amount(position):
    return getattr(position, 'closeable_amount', getattr(position, 'enable_amount', 0))

def pos_cost(position):
    return getattr(position, 'avg_cost', getattr(position, 'cost_basis', 0))

def pos_price(position):
    return getattr(position, 'price', getattr(position, 'last_sale_price', 0))

def pos_security(position):
    return str(getattr(position, 'security', getattr(position, 'sid', '')))

def pos_value(position):
    value = getattr(position, 'value', None)
    if value is not None:
        return value
    return pos_price(position) * pos_amount(position)

def is_today_bought(stock):
    """今日刚买入（T+1 卖不出去）→ 卖出检测跳过（用户 2026-08-10：卖出检测
    看到今日刚交易的直接别管，否则反复触发卖出委托+卖出邮件轰炸，且卖不掉）。
    实盘 = 柜台 Position.today_amount > 0（权威，含手工单）；
    回测/研究 = g.today_bought 策略标记"""
    if _is_trade_env():
        try:
            pos = sim_positions().get(stock)
            return pos is not None and getattr(pos, 'today_amount', 0) > 0
        except Exception:
            pass
    return stock in getattr(g, 'today_bought', {})

# ---------------------------------------------------------------
# 4. 交易日 / 股票列表 / 股票信息 / 板块概念
# ---------------------------------------------------------------

def get_all_trade_days():
    """【修复】PTrade get_all_trades_days 返回 str 数组（'2026-07-29'），
    聚宽业务代码用 i.strftime('%Y-%m-%d') → 统一转成 date 对象"""
    days = get_all_trades_days()
    out = []
    for d in days:
        if isinstance(d, str):
            try:
                out.append(dt.datetime.strptime(d[:10], '%Y-%m-%d').date())
            except Exception:
                continue
        elif isinstance(d, dt.datetime):
            out.append(d.date())
        else:
            out.append(d)
    return out

def get_all_securities(type='stock', date=None):
    """聚宽 get_all_securities('stock', date) → PTrade get_Ashares（返回 list）。
    【修复 2026-08-10】8/10 实盘六层过滤只 1952 只（Tushare 真实 4343 只），
    根因疑似 get_Ashares(带日期) 实盘异常被静默吞掉 → 回退链路拿到残缺列表。
    改动：① 无参 get_Ashares() 优先（返回全量 A 股，更稳）；② 每条路径打日志
    明确走通哪条、返回多少，下次实盘一眼定位。"""
    if type != 'stock':
        return pd.DataFrame()
    codes = []
    try:
        codes = get_Ashares()
        log.info(f"【全市场】get_Ashares(无参) 返回 {len(codes)} 只")
    except Exception as e:
        log.warning(f"【全市场】get_Ashares(无参) 异常: {str(e)[:80]}，带日期重试")
        try:
            codes = get_Ashares(_as_yyyymmdd(date) if date else None)
            log.info(f"【全市场】get_Ashares(带日期) 返回 {len(codes)} 只")
        except Exception as e2:
            log.warning(f"【全市场】get_Ashares(带日期) 异常: {str(e2)[:80]}，回退 get_trend_data")
            codes = list(get_trend_data().keys())
            log.info(f"【全市场】get_trend_data 回退 返回 {len(codes)} 只")
    codes = to_ptrade_codes(codes)
    return pd.DataFrame(index=codes)

def _get_blocks_cached(stock):
    """获取股票全部板块（行业/概念），按日缓存，避免重复 get_stock_blocks。
    已验证结构（研究环境打印）：dict，键 GN(概念)/HY(行业)/DY(地域)/ZJHHY(证监会行业)，
    值 = [(板块代码, 板块名), ...]。缓存 (code, name) 对供 get_industry 反查成分股。"""
    stock = to_ptrade_code(stock)
    cache = getattr(g, '_block_cache', {})
    today = str(dt.date.today())
    if cache.get('_date') != today:
        cache.clear()
        cache['_date'] = today
    if stock not in cache:
        try:
            blocks = get_stock_blocks(stock)
            if blocks and isinstance(blocks, dict):
                parsed = {}
                for key, val in blocks.items():
                    if isinstance(val, list):
                        pairs = []
                        for item in val:
                            if isinstance(item, (list, tuple)) and len(item) >= 2:
                                pairs.append((str(item[0]), str(item[1])))
                        parsed[str(key)] = pairs
                cache[stock] = parsed
            else:
                cache[stock] = {}
        except Exception:
            cache[stock] = {}
        g._block_cache = cache
    return cache[stock]

def _get_stock_infos_batch(codes, fields=None):
    """【性能优化】get_stock_info 批量取基础信息并按日缓存（code → dict）。
    供 filter_new_stock / filter_name_stock / get_concept_stats_weighted 共享：
    原六层过滤 2 次 5000 只批量、概念统计 80 只逐次单只调用 → 全部合并为 1 次批量。
    字段统一取全量（名称/上市/退市），各消费方各取所需。"""
    codes = [str(c) for c in codes]
    if not codes:
        return {}
    cache = getattr(g, '_stock_info_cache', {})
    today = str(dt.date.today())
    if cache.get('_date') != today:
        cache = {'_date': today}
        g._stock_info_cache = cache
    fields = fields or ['stock_name', 'listed_date', 'de_listed_date']
    missing = [to_ptrade_code(c) for c in codes if to_ptrade_code(c) not in cache]
    if missing:
        try:
            infos = get_stock_info(missing, fields)
            if isinstance(infos, dict):
                for k, v in infos.items():
                    cache[to_ptrade_code(k)] = v
        except Exception:
            pass
        g._stock_info_cache = cache
    return cache

# ============================================================================
# EXCLUDE_CONCEPTS：概念热度统计/选股时排除的"非题材"概念
#   打板场景下这些不是业务题材，混入热度统计只会稀释题材信号：
#     1) 交易通道/指数成分类 —— 全市场一半股票都有（融资融券1600+只），无区分度
#     2) 市值/价格/风格分类类 —— 小盘/低价/红利/龙头等，不构成题材
#     3) 股东/资金/国资类 —— 汇金证金/QFII/国企改革等，不驱动涨停
#     4) 业绩/事件/情绪标签类 —— ST/高送转/昨日涨停等，打板场景是噪声
#   保留真正的题材：并购重组/股权转让/中特估/券商等（能独立驱动涨停）
#   依据 PT 研究环境全市场概念统计（2026-08 实跑，共 1100+ 概念）
# ============================================================================
EXCLUDE_CONCEPTS = {
    # ---- 1) 交易通道 / 指数成分 ----
    '转融券标的', '融资融券',
    '深股通', '沪股通', '沪伦通', 'AH股',
    '科创企业同股同权', '科创企业同股不同权',
    '纳入富时罗素', '标普道琼斯中国', 'MSCI概念',
    '上证50', '茅指数', '高股息100', '出海50', '筹码集中100',
    # ---- 2) 市值 / 价格 / 风格分类 ----
    '大盘股', '中盘股', '小盘股', '微盘股概念',
    '低价股', '高价股', '微利股', '红利股', '价值股',
    '周期股', '顺周期', '破净股', '红利破净', '白马股',
    '龙头股', '行业龙头', '超级品牌', '中字头', '消费精选',
    # ---- 3) 股东 / 资金 / 国资 ----
    '政府控股', '国企改革', '央企央资', '大央企重组', '双百企业',
    '上海国资改革', '深圳国资改革', '陕西国企改革', '湖北国企改革', '河南国企改革',
    '汇金持股', '证金持股', 'QFII重仓', '养老金持股', '社保重仓',
    '股权激励', '举牌概念', '回购增持再贷款',
    '国家大基金持股', '大基金二期', '独角兽概念',
    '参股民营银行', '参股券商', '参股保险', '参股基金',
    '参股新三板', '参股三板精选层',
    # ---- 4) 业绩 / 事件 / 情绪标签 ----
    'ST概念', '摘帽', '高送转', '高商誉',
    '26中报预增', '26中报预减', '26中报业绩反转',
    '含可转债', '新股与次新股', 'C股(上市次日至五日)',
    '分拆上市预期',
    '昨日涨停', '昨日首板', '昨日连板', '昨日触板',
    '昨日高振幅', '昨日高换手',
}

def get_security_info(stock, date=None):
    """模拟聚宽 get_security_info：start_date/display_name/concepts/name。
    concepts 只取 GN（概念）板块 —— 与聚宽 concepts 语义一致；
    HY/DY/ZJHHY 不混入概念热度统计。
    【性能优化】按日缓存整个结果（名称/上市日期/概念当日不变，
    原每次调用都 get_stock_info + get_stock_blocks，概念统计/邮件/评分高频调用）"""
    stock = to_ptrade_code(stock)
    cache = getattr(g, '_info_cache', {})
    today = str(dt.date.today())
    if cache.get('_date') != today:
        cache.clear()
        cache['_date'] = today
    if stock in cache:
        return cache[stock]
    # 【性能优化】优先查批量预热缓存（filter_new/filter_name/概念统计已批量填充）
    item = getattr(g, '_stock_info_cache', {}).get(stock)
    if item is None:
        try:
            info = get_stock_info(stock, ['stock_name', 'listed_date', 'de_listed_date'])
            item = info.get(stock, {}) if isinstance(info, dict) else {}
        except Exception:
            item = {}
    name = item.get('stock_name', stock)
    listed_date = item.get('listed_date', '1900-01-01')
    try:
        start_date = dt.datetime.strptime(str(listed_date)[:10], '%Y-%m-%d').date()
    except Exception:
        start_date = dt.date(1900, 1, 1)
    blocks = _get_blocks_cached(stock)
    concept_names = [n for _, n in blocks.get('GN', [])]
    concepts = [{'name': n} for n in concept_names
                if n not in EXCLUDE_CONCEPTS]
    result = SimpleNamespace(display_name=name, name=name,
                             start_date=start_date, concepts=concepts)
    cache[stock] = result
    g._info_cache = cache
    return result

def get_security_name(stock):
    try:
        return get_security_info(stock).display_name
    except Exception:
        return str(stock)

# ---------------------------------------------------------------
# 5. 实时行情：get_snapshot（仅实盘可用，回测自动降级日线）
# ---------------------------------------------------------------

_SNAPSHOT_AVAILABLE = None

def get_snapshot_safe(codes):
    global _SNAPSHOT_AVAILABLE
    codes = to_ptrade_codes(codes)
    if isinstance(codes, str):
        codes = [codes]
    if not _is_trade_env():
        # 【PTrade兼容】get_snapshot 仅交易模块可用（API文档确认），回测直接降级日线，避免平台刷警告
        _SNAPSHOT_AVAILABLE = False
        return {}
    if _SNAPSHOT_AVAILABLE is False:
        return {}
    try:
        snaps = get_snapshot(codes)
    except Exception:
        _SNAPSHOT_AVAILABLE = False
        return {}
    if not isinstance(snaps, dict):
        _SNAPSHOT_AVAILABLE = False
        return {}
    _SNAPSHOT_AVAILABLE = True
    return snaps

def get_history_snapshot(codes):
    """回测/研究环境：用日线代替实时快照（已验证 get_history 日线字段齐全）
    【PTrade兼容修复】last_px 优先用 1m 最新bar：
    回测中日线 include=True 返回当天完整bar（含收盘价=未来数据泄漏，
    实测出现 last_price > 当日high 的异常）；1m 最新bar 无此问题。
    非交易时段（如09:26选股）1m 无数据 → 自动回退日线 price。"""
    codes = to_ptrade_codes(codes)
    if isinstance(codes, str):
        codes = [codes]
    if not codes:
        return {}
    fields = ['open', 'close', 'price', 'high_limit', 'low_limit', 'is_open']
    try:
        hist = get_history(1, frequency='1d', field=fields,
                           security_list=codes, fq=None, include=True)
    except Exception:
        hist = None
    if hist is None or getattr(hist, 'empty', True):
        return {}
    # 1m 最新价（避免回测日线未来数据）
    min_close = {}
    try:
        mh = get_history(1, frequency='1m', field=['close'],
                         security_list=codes, fq=None, include=True)
        if mh is not None and not getattr(mh, 'empty', True):
            if 'code' in mh.columns:
                for _code, _grp in mh.groupby('code'):
                    min_close[to_ptrade_code(_code)] = _grp['close'].iloc[-1]
            else:
                min_close[to_ptrade_code(codes[0])] = mh['close'].iloc[-1]
    except Exception:
        pass
    result = {}
    if 'code' in hist.columns:
        iterator = hist.groupby('code')
    else:
        iterator = [(codes[0], hist)]
    for code, grp in iterator:
        if grp is None or grp.empty:
            continue
        row = grp.iloc[-1]
        last_px = min_close.get(to_ptrade_code(code))
        if last_px is None or pd.isna(last_px) or last_px == 0:
            last_px = row.get('price', row.get('close', 0))
            if pd.isna(last_px) or last_px == 0:
                last_px = row.get('close', 0)
        is_open = row.get('is_open', 1)
        result[to_ptrade_code(code)] = {
            'last_px': 0 if pd.isna(last_px) else float(last_px),
            'open_px': 0 if pd.isna(row.get('open', 0)) else float(row.get('open', 0)),
            'up_px': 0 if pd.isna(row.get('high_limit', 0)) else float(row.get('high_limit', 0)),
            'down_px': 0 if pd.isna(row.get('low_limit', 0)) else float(row.get('low_limit', 0)),
            'trade_status': 'TRADE' if is_open == 1 else 'HALT',
        }
    return result

def get_realtime_snapshot(codes):
    codes = to_ptrade_codes(codes)
    is_single = isinstance(codes, str)
    code_list = [codes] if is_single else list(codes)
    snaps = get_snapshot_safe(code_list)
    missing = [code for code in code_list if code not in snaps or not isinstance(snaps.get(code), dict)]
    if missing:
        snaps.update(get_history_snapshot(missing))
    return {codes: snaps.get(codes, {})} if is_single else snaps

class _CurrentDataItem:
    def __init__(self, code, snap=None):
        self.code = code
        self._snap = snap or {}
        self._name = None
        self.has_snapshot = bool(self._snap)
        self.last_price = float(self._snap.get('last_px') or self._snap.get('close_px') or 0)
        self.high_limit = float(self._snap.get('up_px') or 0)
        self.low_limit = float(self._snap.get('down_px') or 0)
        self.day_open = float(self._snap.get('open_px') or self.last_price or 0)
        # 【双翼凌霄方案 2026-08-06】交易所除权调整后的昨收基准价
        # （涨幅基准必须用它，历史 close 在除权日会虚高 → 误触发 7% 通道）
        self.pre_close = float(self._snap.get('preclose_px') or 0)
        self.paused = self._snap.get('trade_status') in ['HALT', 'SUSP', 'STOPT', 'DELISTED']

    @property
    def name(self):
        if self._name is None:
            self._name = get_security_name(self.code)
        return self._name

class _CurrentData(dict):
    def __missing__(self, key):
        code = to_ptrade_code(key)
        snap = get_realtime_snapshot(code).get(code, {})
        item = _CurrentDataItem(code, snap)
        self[code] = item
        return item

# 【修复】共享快照缓存不用 g 存储：PTrade 每分钟持久化 g（pickle）时，
# _CurrentData 是用户模块动态类，按模块名查找失败 →
# "全局对象g持久化对象保存失败，对象名：_cd_cache"（2026-08-05 实盘日志，每分钟报）。
# 模块级变量同进程内跨分钟有效（_SNAPSHOT_AVAILABLE 已验证），
# 进程重启最多丢失当分钟缓存（下次调用重建，行为不变）。
_CD_SHARED = None

def _reset_cd_cache():
    """【性能优化】清空实时快照共享缓存（每分钟开始/选股前调用一次）。
    原版 get_current_data() 每次调用都新建懒加载实例 → 同一分钟内同一股票
    被各评分函数重复查快照（回测实测 17842 次 get_history_snapshot ≈ 242 秒），
    共享实例后同一分钟每只股票只懒加载一次。"""
    global _CD_SHARED
    _CD_SHARED = None

def get_current_data(stocks=None):
    codes = to_ptrade_codes(stocks) if stocks else []
    if isinstance(codes, str):
        codes = [codes]
    # 【性能优化】无参数调用（盘中评分主路径）：共享同一分钟的缓存实例，
    # 由 handle_data/_master_morning 每分钟开头 _reset_cd_cache() 刷新
    global _CD_SHARED
    if not codes:
        cached = _CD_SHARED
        if cached is not None:
            return cached
        data = _CurrentData()
        # 【性能优化】批量预取监控池快照：一次批量 get_history 替代逐只懒加载
        # （回测实测：逐只 8921 次×2次get_history ≈ 276秒 → 盘中每分钟 2 次批量 <10秒）
        try:
            pool = set()
            for lst in ('yje_pending_list', 'sb_pending_list', 'rzq_pending_list'):
                pool |= set(getattr(g, lst, []) or [])
            pool |= set(getattr(g, 'sim_positions_raw', {}) or {})
            if pool:
                pool_codes = [to_ptrade_code(c) for c in pool]
                snaps = get_realtime_snapshot(pool_codes)
                for c in pool_codes:
                    data[c] = _CurrentDataItem(c, snaps.get(c, {}))
        except Exception:
            pass  # 预取失败不阻塞，池外股票仍走 __missing__ 懒加载兜底
        _CD_SHARED = data
        return data
    # 带参数调用：直接构建（调用方指定了股票列表，量小不缓存）
    data = _CurrentData()
    if codes:
        snaps = get_realtime_snapshot(codes)
        for code in codes:
            data[code] = _CurrentDataItem(code, snaps.get(code, {}))
    return data

def get_current_tick(stock):
    """聚宽 get_current_tick 兼容：五档盘口。
    仅实盘可用（get_snapshot）；回测返回全0（打板策略对tick均有except兜底）。
    【实盘修复 2026-08-05】bid_grp/offer_grp 防御解析：
    {档位: [价格, 量]}（趋势-pt.py 已验证写法），兼容 str 键('1'~'5')
    与 {价格: 量} 两种形态；解析失败该档归 0 不抛错。"""
    stock = to_ptrade_code(stock)
    snap = get_snapshot_safe(stock).get(stock, {})
    bid = snap.get('bid_grp', {}) or {}
    ask = snap.get('offer_grp', {}) or {}
    tick = {}
    for i in range(1, 6):
        b = bid.get(i, bid.get(str(i), None))
        a = ask.get(i, ask.get(str(i), None))
        bp = bv = 0
        if isinstance(b, (list, tuple)) and len(b) >= 2:
            try:
                bp, bv = float(b[0]), float(b[1])
            except Exception:
                pass
        elif isinstance(b, dict):
            try:
                for _px, _v in b.items():
                    bp, bv = float(_px), float(_v)
                    break
            except Exception:
                pass
        ap = av = 0
        if isinstance(a, (list, tuple)) and len(a) >= 2:
            try:
                ap, av = float(a[0]), float(a[1])
            except Exception:
                pass
        elif isinstance(a, dict):
            try:
                for _px, _v in a.items():
                    ap, av = float(_px), float(_v)
                    break
            except Exception:
                pass
        tick[f'b{i}_v'] = bv
        tick[f'b{i}_p'] = bp
        tick[f'a{i}_v'] = av
        tick[f'a{i}_p'] = ap
    return tick

# ---------------------------------------------------------------
# 6. ST / 停牌 / 退市 状态过滤
# ---------------------------------------------------------------

def get_status_filtered_stocks(stocks, query_types, date=None):
    stocks = to_ptrade_codes(stocks)
    if isinstance(query_types, str):
        query_types = [query_types]
    valid = list(stocks)
    query_date = _as_yyyymmdd(date) if date is not None else None
    for query_type in query_types:
        try:
            status = get_stock_status(valid, query_type, query_date)
        except Exception:
            status = None
        if not isinstance(status, dict):
            continue
        valid = [stock for stock in valid if status.get(stock) is not True]
    return valid

def get_extras(name, security_list, start_date=None, end_date=None, df=True, count=None):
    """模拟聚宽 get_extras('is_st', ...)。
    返回 df 为转置格式（index=['is_st']），配合聚宽原代码 df.T 后得到 index=code"""
    if name != 'is_st':
        return pd.DataFrame()
    codes = to_ptrade_codes(security_list)
    valid = get_status_filtered_stocks(codes, ['ST', 'DELISTING'], end_date or start_date)
    valid_set = set(valid)
    row = {to_ptrade_code(c): (to_ptrade_code(c) not in valid_set) for c in codes}
    return pd.DataFrame([row], index=['is_st'])

# ---------------------------------------------------------------
# 7. 历史K线：get_history → 聚宽 get_price / attribute_history
# ---------------------------------------------------------------

def _normalize_history(hist, fields, codes, want_code_col):
    """将 get_history 返回结果规范化为聚宽 get_price(panel=False) 风格。
    已验证：批量返回 index=DatetimeIndex（顺序排列，非MultiIndex）+ code 列；
    单代码 index=DatetimeIndex、无 code 列。"""
    if hist is None:
        return pd.DataFrame()
    if isinstance(hist, pd.Series):
        hist = hist.to_frame()
    if not isinstance(hist, pd.DataFrame) or hist.empty:
        return pd.DataFrame()
    hist = hist.copy()
    # 兼容极少数 MultiIndex 情况（保险）
    if isinstance(hist.index, pd.MultiIndex):
        hist = hist.reset_index()
    # 找代码列
    code_col = None
    for cand in ['code', 'security', 'sid', 'stock']:
        if cand in hist.columns:
            code_col = cand
            break
    if code_col is not None:
        # 【性能优化】批量数据 code 列通常已是 PTrade 格式（SS/SZ 数据源直出），
        # 采样判断后跳过整列 map（回测实测 178 次 map ≈ 142 秒 → 0）；
        # 非 PTrade 格式（如聚宽遗留）仍照常转换兜底
        try:
            _need_map = not (str(hist[code_col].iloc[0]).endswith(('.SS', '.SZ')))
        except Exception:
            _need_map = True
        if _need_map:
            hist[code_col] = hist[code_col].map(to_ptrade_code)
        codes = [to_ptrade_code(c) for c in codes]
        if len(codes) == 1 and not want_code_col:
            hist = hist[hist[code_col] == codes[0]].drop(columns=[code_col])
    # index 已是 DatetimeIndex → 直接用
    if isinstance(hist.index, pd.DatetimeIndex):
        return hist.sort_index()
    # 否则尝试从列重建时间索引
    dt_col = None
    for col in hist.columns:
        if col == code_col:
            continue
        if pd.api.types.is_datetime64_any_dtype(hist[col]):
            dt_col = col
            break
    if dt_col is None:
        for cand in ['datetime', 'time', 'date', 'index']:
            if cand in hist.columns:
                dt_col = cand
                break
    if dt_col is not None and dt_col in hist.columns:
        hist[dt_col] = pd.to_datetime(hist[dt_col], errors='coerce')
        hist = hist.set_index(dt_col).sort_index()
    return hist

def _get_price_via_history(codes, start_date, end_date, frequency, fields, count, include=True, fq=None):
    """用 get_history 实现聚宽 get_price（平台原生 get_price 失败时的兜底）"""
    codes = to_ptrade_codes(codes)
    if isinstance(codes, str):
        codes = [codes]
    freq = {'daily': '1d'}.get(frequency, frequency)
    safe_fields = _filter_fields_by_freq(fields or ['close'], freq)
    need_count = count
    if start_date is not None:
        need_count = max(count or 0, 700 if freq == '1d' else 500)
    if not need_count or need_count <= 0:
        need_count = 1
    try:
        hist = get_history(need_count, frequency=freq, field=safe_fields,
                           security_list=codes, fq=fq, include=include)
    except Exception:
        return pd.DataFrame()
    want_code_col = len(codes) > 1
    df = _normalize_history(hist, safe_fields, codes, want_code_col)
    if df.empty:
        return df
    if start_date is not None:
        s = pd.to_datetime(str(start_date))
        df = df[df.index >= s]
    if end_date is not None:
        e_str = str(end_date)
        e = pd.to_datetime(e_str)
        if ':' not in e_str:
            # 【修复】end_date 无时间部分（如 '2026-07-30'）→ 过滤边界为当天 23:59:59。
            # 原按 00:00 过滤：日线 index=00:00 恰好包含，但**分钟线 index=09:31+ 全部被滤空**
            # → 封板质量评分(240根昨日分钟线)恒 0 分、概念炸板风控失效（回测/实盘均受影响）。
            # 改后：日线等价（当天 00:00 <= 23:59:59），分钟线修复；今天 bar 仍被滤掉，无未来数据泄漏。
            e = e + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
        df = df[df.index <= e]
    return df

# 探测平台原生 get_price（已验证存在！B1/B2 返回结构与聚宽一致）
try:
    _native_get_price = get_price
except NameError:
    _native_get_price = None

# 【修复】分钟线不支持这些字段（第二轮验证：1m带high_limit/avg/weibi直接报错；
# D4验证1m支持 open/close/high/low/volume/money，money 不在剔除列表）
_UNSUPPORTED_MIN_FIELDS = {'high_limit', 'low_limit', 'preclose', 'is_open',
                           'avg', 'weibi', 'paused'}

def _filter_fields_by_freq(fields, freq):
    if not fields:
        return ['close']
    fields = list(fields)
    if freq not in ('1d', 'daily', 'D'):
        return [f for f in fields if f not in _UNSUPPORTED_MIN_FIELDS]
    return fields

def get_price(security, start_date=None, end_date=None, frequency='1d', fields=None,
              count=None, panel=False, skip_paused=True, fill_paused=None, fq=None):
    """聚宽 get_price 兼容：
    - 批量返回带 code 列，单代码返回日期索引（无 code 列）【已验证平台原生即如此】
    - end_date 含当天
    - frequency: '1d'/'daily'/'1m'（'daily' 转 '1d'）
    【修复】分钟线自动剔除不支持的字段；start_date 含时间部分时走 fallback（平台不支持）"""
    codes = to_ptrade_codes(security)
    single = not isinstance(codes, list)
    code_list = [codes] if single else list(codes)
    freq = {'daily': '1d'}.get(frequency, frequency)
    safe_fields = _filter_fields_by_freq(fields or ['close'], freq)
    use_native = True
    if start_date is not None:
        s_str = str(start_date)
        if ':' in s_str:
            use_native = False  # 平台 get_price start_date 时间切片返回None（K1验证）
        elif end_date is not None and s_str[:10] == str(end_date)[:10]:
            use_native = False  # 【修复】当天区间查询（start==end同一天）→ 回测中 start_date>=回测日期
            # 平台会报"start_date大于等于回测或交易日期"，走 get_history include=True 兜底
    if _native_get_price is not None and use_native:
        try:
            kwargs = {}
            if start_date is not None:
                kwargs['start_date'] = str(start_date)
            if end_date is not None:
                kwargs['end_date'] = str(end_date)
            if count is not None:
                kwargs['count'] = count
            if fq is not None:
                kwargs['fq'] = fq
            # 【修复】不传 skip_paused/fill_paused/panel（平台签名无此参数，K3 TypeError验证）
            df = _native_get_price(code_list[0] if single else code_list,
                                   frequency=freq,
                                   fields=safe_fields,
                                   **kwargs)
            if df is not None and isinstance(df, pd.DataFrame) and not df.empty:
                return df
        except Exception:
            pass
    return _get_price_via_history(code_list, start_date, end_date, frequency, safe_fields, count, fq=fq)

def attribute_history(security, count, unit='1d', fields=None, skip_paused=True, fq=None):
    """聚宽 attribute_history 兼容：返回整数索引 DataFrame（0..count-1，-1为最新）
    【PTrade兼容】补上 fq 参数（聚宽原版有调用 fq='pre'，缺参会 TypeError）"""
    security = to_ptrade_code(security)
    freq = {'daily': '1d'}.get(unit, unit)
    try:
        data = get_history(count, frequency=freq, field=fields, security_list=security,
                           fq=fq, include=False)
    except Exception:
        data = None
    if data is None:
        return pd.DataFrame()
    if isinstance(data, pd.Series):
        data = data.to_frame()
    if not isinstance(data, pd.DataFrame) or data.empty:
        return pd.DataFrame()
    data = data.sort_index().reset_index(drop=True)
    return data

# ---------------------------------------------------------------
# 8. 集合竞价数据 get_call_auction（⚠️ 回测/实盘分层方案）
# ---------------------------------------------------------------
# 背景：PT平台无"历史竞价"API。
#   - 实盘：get_snapshot 可用 → 盘中09:15-09:25轮询采集（get_snapshot快照）
#   - 回测：get_snapshot 不可用 → 降级用 get_history 1m 的 09:25 竞价根（若存在）
#   - 实盘若另有 get_tick_data（可按时间段回溯tick）→ 优先使用
# ⚠️ TODO 第二轮研究环境确认：get_history 1m 是否含 09:25 竞价根（count=250 看首根时间）

def build_auction_watch_pool(context):
    """【修复】盘前预置实盘竞价采集池（09:15-09:25 轮询对象）。
    原版：g.auction_watch_pool 从未赋值 → 采集器空转 → 寒菱稳定性 std 恒为单点中性 3 分。
    本函数只用昨日及历史数据（09:15 前就能算），覆盖正式监控池 90%+：
      ① 昨日涨停（一进二）  ② 昨日炸板（弱转强）  ③ 近10日涨停过（ZRZQ/连板）
      ④ 昨日涨幅 2%~9%（首板候选近似）
    一次批量 get_price（count=11 根日线）全部算完；上限 1200 只防批量快照过大，
    优先级：昨日涨停 > 昨日炸板 > 近10日涨停 > 昨日涨幅。
    涨幅层需 量比>1.5（与首板13道过滤对齐）：
      Tushare 实测（2026-07-31）：涨停104 + 炸板147 + 近10日626 + 涨幅2~9%且量比>1.5(493)
      = 去重并集 1142 只 → 上限 500 会截掉首板候选（涨幅层独占~480只），故放宽到 1200。
    仅实盘构建（回测 get_call_auction 走 get_trend_data/日线，不需要）。
    同时清空昨日 auction_cache，防止 get_call_auction 第一优先级读到昨日序列串日。"""
    try:
        if not AUCTION_COLLECT_ENABLED:
            return
        if not _is_trade_env():
            return
        g.auction_cache = {}  # 防昨日序列残留串日
        date = get_previous_date(context)
        date_str = transform_date(date, 'str')
        initial_list = prepare_stock_list(date_str)
        if not initial_list:
            return
        # 【修复 2026-08-05】涨停判定基准不复权（与实时价口径一致，防除权日误判）
        df = get_price(to_ptrade_codes(initial_list), end_date=date_str, frequency='1d',
                       fields=['close', 'high', 'high_limit', 'volume'], count=11, fq=None)
        if df is None or df.empty or 'code' not in df.columns:
            return
        watch = []
        seen = set()
        for code, grp in df.groupby('code'):
            if len(grp) < 2 or len(watch) >= 1200:
                continue
            closes = grp['close'].values
            limits = grp['high_limit'].values
            highs = grp['high'].values
            vols = grp['volume'].values
            last = closes[-1]
            limit = limits[-1]
            hit = False
            if limit > 0 and last >= limit * 0.998:
                hit = True  # 昨日涨停
            elif limit > 0 and highs[-1] >= limit * 0.998 and last < limit * 0.998:
                hit = True  # 昨日炸板
            elif (closes[-10:] >= limits[-10:] * 0.998).any():
                hit = True  # 近10日涨停过
            else:
                prev = closes[-2]
                if prev > 0 and 2.0 <= (last - prev) / prev * 100 <= 9.0:
                    # 昨日涨幅 2-9%（首板近似），加量比>1.5（首板13道过滤对齐）
                    avg5 = vols[-6:-1].mean() if len(vols) >= 6 else 0
                    if avg5 > 0 and vols[-1] > avg5 * 1.5:
                        hit = True
            if hit and code not in seen:
                seen.add(code)
                watch.append(code)
        g.auction_watch_pool = to_ptrade_codes(watch)
        log.info(f"【竞价采集池】盘前预置{len(g.auction_watch_pool)}只（昨日涨停/炸板/近10日涨停/涨幅2-9%量比>1.5）")
    except Exception as e:
        log.error(f"【竞价采集池】构建失败: {e}")
        g.auction_watch_pool = []

def auction_snapshot_collector(context):
    """实盘竞价轮询采集（挂 run_interval，09:15-09:25 每 60 秒采集，约 11 个时间点）。
    候选池：g.auction_watch_pool（盘前 build_auction_watch_pool 预置，昨日数据构建）。
    采集结果存 g.auction_cache[code] = [(HH:MM:SS, price, vol), ...]
    【修复】分批采集（每批200只），避免单次批量快照过大失败导致整轮丢失。
    ⚠️ TODO 实盘确认 get_snapshot 中"竞价累计成交量"字段名（vol/volume/...）"""
    if not AUCTION_COLLECT_ENABLED:
        return
    now = get_current_dt(context)
    if not (now.hour == 9 and 15 <= now.minute <= 25):
        return
    # 【修改】60秒轮询下每分钟最多触发1次，09:25 分钟内无需再限制秒数
    # （09:25 点含最终竞价价/量，必须记录 —— jd_factor 的 final_vol 取序列末根）
    codes = getattr(g, 'auction_watch_pool', None)
    if not codes:
        return
    codes = to_ptrade_codes(codes)
    cache = getattr(g, 'auction_cache', {})
    t_str = now.strftime('%H:%M:%S')
    for i in range(0, len(codes), 200):
        batch = codes[i:i + 200]
        snaps = get_snapshot_safe(batch)
        for code in batch:
            snap = snaps.get(code)
            if not isinstance(snap, dict):
                continue
            price = snap.get('last_px') or snap.get('price') or 0
            vol = snap.get('business_amount') or snap.get('vol') or snap.get('volume') or snap.get('total_vol') or 0
            if price is None or price == 0:
                continue
            cache.setdefault(code, []).append((t_str, float(price), float(vol)))
    g.auction_cache = cache

def _is_trade_env():
    """实盘判断。第四轮验证：get_tick 无法指定历史日期（总返回最近交易日）→
    回测中必须禁用（未来数据），只用日线近似；实盘用 get_tick/轮询缓存"""
    try:
        return bool(is_trade())
    except Exception:
        return False

def _auction_from_trend_data(codes, date_str):
    """【官方竞价接口】get_trend_data(date, stocks) —— 获取集中竞价期间代码数据，
    研究/回测/交易三模块可用（API文档+第五轮实测确认）。
    返回 dict {code: {time_stamp(YYYYMMDDHHMM), hq_px(竞价价==开盘价),
    wavg_px(加权价), business_amount(竞价量,股), business_balance(竞价额,元), amount}}。
    单点数据（无09:15-09:24多时间点）→ 寒菱稳定性维度自动0分"""
    try:
        data = get_trend_data(date=date_str.replace('-', ''), stocks=codes)
    except Exception:
        try:
            data = get_trend_data(stocks=codes)
        except Exception:
            return pd.DataFrame()
    if not isinstance(data, dict):
        return pd.DataFrame()
    frames = []
    for code in codes:
        try:
            item = data.get(code)
            if not item:
                continue
            if isinstance(item, dict):
                px = float(item.get('hq_px', 0) or 0)
                vol = float(item.get('business_amount', 0) or 0)
                if px <= 0:
                    continue
                ts = str(item.get('time_stamp', 0))
                t_str = '09:25:00'
                if len(ts) >= 12 and ts.isdigit():
                    t_str = f"{ts[8:10]}:{ts[10:12]}:00"
                frames.append({'code': code, 'time': t_str,
                               'current': px, 'volume': vol})
        except Exception:
            continue
    if not frames:
        return pd.DataFrame()
    return pd.DataFrame(frames)[['code', 'time', 'current', 'volume']]

def _auction_from_tick(codes, date_str):
    """实盘兜底：get_tick 取 09:25:00 竞价撮合点（第三轮验证：get_tick(CODE) 返回最近交易日
    全天tick，首行 09:25:00 为竞价撮合：hq_px=竞价价(开盘价) volume=竞价量 money=竞价额）
    ⚠️ 仅实盘可用（回测中 get_tick 返回的是"今天"的数据 = 未来数据！）"""
    frames = []
    for code in codes:
        try:
            raw = _pt_get_tick(code)
            if raw is None or not isinstance(raw, pd.DataFrame) or raw.empty:
                continue
            if not isinstance(raw.index, pd.DatetimeIndex):
                continue
            times = raw.index
            mask = (times.hour == 9) & (times.minute.isin([24, 25]))
            sub = raw[mask]
            if sub.empty:
                continue
            row = sub.iloc[-1]
            frames.append({'code': code,
                           'time': str(row.name.strftime('%H:%M:%S')),
                           'current': float(row.get('hq_px', 0) or 0),
                           'volume': float(row.get('volume', 0) or 0)})
        except Exception:
            continue
    if not frames:
        return pd.DataFrame()
    return pd.DataFrame(frames)[['code', 'time', 'current', 'volume']]

def _auction_from_daily(codes, date_str):
    """回测/默认：日线近似。
    集合竞价撮合价 == 开盘价 → current=open（准确！竞价涨幅/竞价涨停判定都正确）；
    volume=NaN（竞价量日线没有 → 量类评分自动0分；
    NaN 比较=False → 不会误伤弱转强 '竞价量<3%剔除' 逻辑）"""
    try:
        df = get_price(codes, end_date=date_str, frequency='1d',
                       fields=['open'], count=1)
        if df is None or df.empty:
            return pd.DataFrame()
        if 'code' not in df.columns:
            # 【修复】单只查询时 get_price 返回无 code 列（适配层规范化行为），
            # 补上后兜底链路（get_trend_data 失败时）不再返回空导致竞价评分 0
            df = df.copy()
            df['code'] = codes[0]
        df = df.dropna(subset=['open'])
        out = pd.DataFrame({
            'code': df['code'].tolist(),
            'time': ['09:25:00'] * len(df),
            'current': df['open'].tolist(),
            'volume': [float('nan')] * len(df),
        })
        return out
    except Exception:
        return pd.DataFrame()

# 探测平台原生 get_tick（第三轮验证存在；第四轮确认仅返回最近交易日，实盘专用）
try:
    _pt_get_tick = get_tick
except NameError:
    _pt_get_tick = None

def get_call_auction(security, start_date=None, end_date=None, fields=None):
    """
    聚宽 get_call_auction 兼容（打板策略核心数据，09:15-09:25 集合竞价）。
    数据来源优先级：
      1. g.auction_cache（实盘轮询采集的快照序列，多时间点含稳定性）
      2. get_trend_data（官方集中竞价接口，研究/回测/交易三模块可用）
      3. 实盘：get_tick 09:25:00 竞价撮合点（当日数据）
      4. 回测/默认：日线近似 —— current=open（竞价价准确），volume=NaN（量类降级）
    返回：DataFrame，列 code/time/current/volume（聚宽风格）
    """
    codes = to_ptrade_codes(security)
    if isinstance(codes, str):
        codes = [codes]
    if not codes:
        return pd.DataFrame()
    start_dt = pd.to_datetime(str(start_date)) if start_date else None
    date_key = (start_dt or pd.Timestamp.now()).strftime('%Y-%m-%d')

    # ---- 1. 实盘轮询缓存（多时间点） ----
    cache = getattr(g, 'auction_cache', {})
    frames = []
    for code in codes:
        seq = cache.get(code)
        if seq:
            df = pd.DataFrame(seq, columns=['time', 'current', 'volume'])
            df['code'] = code
            frames.append(df)
    if frames:
        result = pd.concat(frames, ignore_index=True).sort_values('time').reset_index(drop=True)
        return result

    # ---- 2. 官方竞价接口 get_trend_data ----
    try:
        result = _auction_from_trend_data(codes, date_key)
        if not result.empty:
            return result
    except Exception:
        pass

    # ---- 2.5 实盘 09:30 前兜底：get_snapshot（官方快照，09:25:00 撮合后即竞价价）----
    # get_trend_data 实盘 09:30 前返回空 dict（接口数据未就绪）；
    # get_snapshot 实盘 09:25:01 起 last_px=竞价价、volume=当日累计量（09:30 前即竞价量），
    # 一次批量覆盖全部代码，弥补 get_tick 只覆盖前 50 只的局限。
    # 仅限实盘且 09:30 前：09:30 后 trend_data 可用，且 snapshot 的 last_px 会变成
    # 连续竞价价（语义不符），故不作为 09:30 后的兜底。
    now_hm = dt.datetime.now().strftime('%H:%M:%S')
    if _is_trade_env() and now_hm < '09:30:00':
        try:
            snaps = get_realtime_snapshot(codes)
            frames = []
            for code in codes:
                snap = snaps.get(code)
                if not snap:
                    continue
                try:
                    px = float(snap.get('last_px', 0) or 0)
                    vol = float(snap.get('business_amount') or snap.get('vol')
                                or snap.get('volume') or snap.get('total_vol') or 0)
                except Exception:
                    continue
                if px > 0:
                    frames.append({'code': code, 'time': now_hm, 'current': px, 'volume': vol})
            if frames:
                return pd.DataFrame(frames, columns=['code', 'time', 'current', 'volume'])
        except Exception:
            pass

    # ---- 3. 实盘：get_tick 当天竞价撮合 ----
    if _is_trade_env() and _pt_get_tick is not None:
        result = _auction_from_tick(codes[:50], date_key)
        if not result.empty:
            return result

    # ---- 4. 回测/默认：日线近似 ----
    return _auction_from_daily(codes, date_key)

# ---------------------------------------------------------------
# 9. 财务数据：get_valuation（流通市值/总市值/PE）
# ---------------------------------------------------------------

def find_market_cap_column(df):
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    # 【修复】PT平台 valuation 表列名为 total_value(总市值)/float_value(流通市值)，
    # float_value 必须排在 total_value 之前，否则流通市值会被误判成总市值
    candidates = [
        'circulating_market_cap', 'circulating_market_value', 'circulation_market_value',
        'circulation_value', 'float_market_cap', 'float_mv', 'float_value',
        'free_float_market_cap', 'negotiable_value', 'negotiablemv', 'a_circulating_market_value',
        'market_cap', 'market_value', 'total_market_cap', 'total_value'
    ]
    lower_cols = {str(col).lower(): col for col in df.columns}
    for name in candidates:
        if name.lower() in lower_cols:
            return lower_cols[name.lower()]
    for col in df.columns:
        low = str(col).lower()
        if ('circulat' in low or 'float' in low or 'negotiable' in low) and (
                'cap' in low or 'value' in low or 'mv' in low):
            return col
    for col in df.columns:
        low = str(col).lower()
        if ('market' in low or low.endswith('mv')) and ('cap' in low or 'value' in low or 'mv' in low):
            return col
    return None

def normalize_market_cap_to_yi(values):
    """PTrade 估值单位可能是 元/万元/亿元，统一转成亿元"""
    series = pd.to_numeric(values, errors='coerce')
    median = series.dropna().median()
    if pd.isna(median):
        return series
    if median > 1000000:
        return series / 1e8
    if median > 10000:
        return series / 10000.0
    return series

def get_valuation(stock, start_date=None, end_date=None, fields=None):
    """聚宽 get_valuation 兼容。
    已验证：PT平台 valuation 表列名 total_value(总市值,元)/float_value(流通市值,元)/
    pe_ttm/pe_dynamic/pe_static，单位统一归一化为亿元。
    指定日期取不到时自动往前回退（财务日频文件可能滞后）。
    【优化】stock 支持 list 批量（get_fundamentals 原生支持多股票，返回 index=股票代码）。"""
    stock = to_ptrade_codes(stock)
    date_str = _as_yyyymmdd(end_date or start_date)
    cand_dates = [date_str]
    try:
        d0 = dt.datetime.strptime(date_str, '%Y%m%d').date()
        for i in range(1, 8):
            cand_dates.append((d0 - dt.timedelta(days=i)).strftime('%Y%m%d'))
    except Exception:
        pass
    cand_dates.append(None)  # 最后尝试最新
    df = None
    for cand in cand_dates:
        for use_df in (True, False):
            try:
                df = get_fundamentals(stock, 'valuation', date=cand, is_dataframe=use_df)
            except Exception:
                df = None
            if df is not None and isinstance(df, pd.DataFrame) and not df.empty:
                break
        if df is not None and isinstance(df, pd.DataFrame) and not df.empty:
            break
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    df = df.copy()
    cap_col = find_market_cap_column(df)
    if cap_col and 'circulating_market_cap' not in df.columns:
        df['circulating_market_cap'] = normalize_market_cap_to_yi(df[cap_col])
    for cand in ['total_market_cap', 'total_market_value', 'total_cap', 'total_value', 'market_cap']:
        if cand in df.columns and 'market_cap' not in df.columns:
            df['market_cap'] = normalize_market_cap_to_yi(df[cand])
            break
    for cand in ['pe_ratio', 'pe', 'pe_ttm', 'pe_dynamic', 'pe_lyr']:
        if cand in df.columns and 'pe_ratio' not in df.columns:
            df['pe_ratio'] = pd.to_numeric(df[cand], errors='coerce')
            break
    return df

# ---------------------------------------------------------------
# 10. 行业/板块（第三轮确认：get_industry_stocks 可用，板块强度因子恢复）
# ---------------------------------------------------------------

def get_industry(stock, date=None):
    """聚宽 get_industry 兼容：返回 {行业代码: 行业名}。
    行业代码来自 get_stock_blocks 的 HY 板块（如 '480300.XBHS'），
    供 get_industry_stocks 反查成分股"""
    stock = to_ptrade_code(stock)
    blocks = _get_blocks_cached(stock)
    hy = blocks.get('HY', [])
    return {code: name for code, name in hy}

# 探测平台原生 get_industry_stocks（第三轮确认存在，签名 (security)）
try:
    _pt_get_industry_stocks = get_industry_stocks
except NameError:
    _pt_get_industry_stocks = None

def get_industry_stocks(industry_code, date=None):
    """聚宽 get_industry_stocks 兼容：返回行业成分股（PT平台签名 (security)）"""
    if not industry_code:
        return []
    try:
        r = _pt_get_industry_stocks(str(industry_code))
        if isinstance(r, list):
            return [to_ptrade_code(s) for s in r]
    except Exception:
        pass
    return []

# ---------------------------------------------------------------
# 11. 下单（平台原生 order_target_value / order_target）
# ---------------------------------------------------------------
# 【实盘版】实盘环境发送真实委托：每次都是加价买低价卖（用户 2026-08-10 拍板，
# 确保交易成功率）——买入挂涨停价限价单（买单最高价，价格优先排队最前，防买不上）、
#   卖出挂跌停价限价单（防卖不出）；限价单保证成交价不劣于涨/跌停价
#   （买：≤涨停价成交于对手盘卖一；卖：≥跌停价成交于买一）。
#   【每分钟新开始】买入：有在途挂单（上一分钟没买上）→ 撤旧单 → 本分钟不再下 →
#   下一分钟按最新评估（仓位+分数）重新买入；之前的错误不影响新交易。
#   【账本零漂移】下单成功后只记 pending（在途挂单），由 _sync_ledger_from_trades()
#   轮询 get_trades() 以真实成交价/成交量入账（账本=真实账户，无委托价-成交价漂移）；
#   未成交挂单不记账（避免假持仓误判卖出）。
#   回测/研究环境保持纯模拟（与邮件版行为一致）。

def _get_limit_price(security, side):
    """实盘取涨/跌停价（get_snapshot.up_px/down_px）做限价单；
    取不到返回 None → 平台默认用最新价报单（文档：快照失败会委托失败并日志提醒）"""
    try:
        snap = get_snapshot_safe(security).get(to_ptrade_code(security), {})
        px = float(snap.get('up_px' if side == 'up' else 'down_px', 0) or 0)
        return px if px > 0 else None
    except Exception:
        return None

def _live_order_guard(security, side):
    """【实盘版】防重复委托双层护栏（文档 1857-1861 行明确：
    order_target_value 交易场景柜台持仓同步 6s 时滞 + 未成交再下同目标 → 重复下单）。
    打板信号分钟级触发，若首笔涨停/跌停价排队未成交，下分钟同向信号再触发会重复委托。
    第一层【在途拦截】pending 未结清 → 同向直接拦（成交同步后自然放行）；
    第二层【30秒兜底】同股票同方向 30 秒内仅发一单。
    side: 'buy'/'sell'，买卖方向互不拦截"""
    if not _is_trade_env():
        return True
    now = dt.datetime.now()
    g.live_order_guard = getattr(g, 'live_order_guard', {})
    g.pending_trades = getattr(g, 'pending_trades', {})
    # 第一层：同方向在途挂单未结清 → 拦截（防重复下单，最可靠）
    pinfo = g.pending_trades.get(security)
    if pinfo is not None and pinfo['side'] == side:
        log.info(f"【防重复委托】{security} {side} 在途委托({pinfo['order_id']})未结清，跳过（成交后自动放行）")
        return False
    # 第二层：30 秒兜底（pending 已结清但 30 秒内防重）
    last = g.live_order_guard.get(security)
    if last is not None and last[1] == side and (now - last[0]).total_seconds() < 30:
        log.info(f"【防重复委托】{security} {side} 委托 30 秒内已发，跳过")
        return False
    g.live_order_guard[security] = (now, side)
    return True

def _cancel_pending(security):
    """【实盘版】撤掉该股在途挂单（每分钟新开始：旧决策作废，按最新评估重来）。
    撤单同时重置 30 秒护栏（允许按新评估立即重下）；撤单失败恢复在途（不丢状态）。
    返回 True=已撤 / False=无在途或撤单失败"""
    g.pending_trades = getattr(g, 'pending_trades', {})
    g.live_order_guard = getattr(g, 'live_order_guard', {})
    pinfo = g.pending_trades.pop(security, None)
    if pinfo is None:
        return False
    g.live_order_guard.pop(security, None)   # 重置护栏：撤单后按新评估重下不受30秒限
    if _CANCEL_ORDER is None:
        g.pending_trades[security] = pinfo   # 无撤单函数：保留在途，等收盘自动撤
        log.warning(f"【撤单】{security} 未探测到撤单函数(cancel_order/order_cancel)，"
                    f"在途{pinfo['side']}委托{pinfo['order_id']}无法撤，如平台有其它撤单API请告知函数名")
        return False
    try:
        _CANCEL_ORDER(pinfo['order_id'])
        log.info(f"【撤单】{security} 在途{pinfo['side']}委托{pinfo['order_id']} 已撤（旧决策作废）")
        return True
    except Exception as e:
        g.pending_trades[security] = pinfo   # 撤单失败：恢复在途，下一轮会再尝试
        log.warning(f"【撤单】{security} 撤单异常 {str(e)[:100]}，保留在途委托")
        return False

def to_stock_code(code):
    """带后缀代码 → 裸代码（'600570.XSHG' → '600570'）"""
    return str(code).split('.')[0]

def _apply_trade(security, side, amount, price, money):
    """【实盘版】成交同步：
    实盘：真实持仓/资金由柜台自动更新（唯一账本，不维护模拟仓位），这里只做成交确认日志；
    回测/研究：按真实成交更新模拟账本（买入加权成本 + 现金增减）。
    amount/price/money 为 get_trades 实际成交值"""
    if amount <= 0:
        return
    if _is_trade_env():
        log.info(f"【成交确认·{'买入' if side == 'buy' else '卖出'}】{security} {int(amount)}股 "
                 f"实成价{price:.2f} 金额{money:.0f}元（真实账户已更新）")
        return
    if side == 'buy':
        pos = g.sim_positions_raw.get(security)
        if pos is None:
            pos = {'amount': 0, 'cost': price, 'price': price,
                   'closeable': 0, 'date': dt.date.today().strftime('%Y-%m-%d')}
            g.sim_positions_raw[security] = pos
        old_amt = int(pos['amount'])
        pos['amount'] = old_amt + int(amount)
        pos['cost'] = (float(pos.get('cost', price)) * old_amt + money) / pos['amount']
        pos['price'] = price
        g.sim_cash = getattr(g, 'sim_cash', SIM_INIT_CASH) - money
        log.info(f"【成交同步·买入】{security} {int(amount)}股 实成价{price:.2f} 耗资{money:.0f}元"
                 f" 持仓{pos['amount']}股 成本{pos['cost']:.2f}")
    else:  # 'sell'
        pos = g.sim_positions_raw.get(security)
        if pos is None:
            log.warning(f"【成交同步·卖出】{security} 账本无此持仓（人工挂单？）回笼{money:.0f}元")
            return
        amt = int(amount)
        pos['amount'] = max(0, int(pos['amount']) - amt)
        pos['closeable'] = max(0, int(pos.get('closeable', pos['amount'])) - amt)
        if pos['amount'] <= 0:
            g.sim_positions_raw.pop(security, None)
        g.sim_cash = getattr(g, 'sim_cash', SIM_INIT_CASH) + money
        log.info(f"【成交同步·卖出】{security} {amt}股 实成价{price:.2f} 回笼{money:.0f}元"
                 f" 剩余现金{g.sim_cash:.0f}")

def _sync_ledger_from_trades():
    """【实盘版】轮询 get_trades() 以真实成交价/数量同步模拟账本：
    - 全部成交 → 入账并移除 pending
    - 部分成交 → 已成交部分入账，pending 保留（剩余仍拦截同向下单）
    - 未成交 → 跳过等下一轮（账本不记挂单，避免假持仓）
    get_trades 返回 {'订单编号': [[成交编号,委托编号,标的代码,买卖类型,成交数量,
    成交价格,成交金额,成交时间]]}；标的代码为四位尾缀(600570.XSHG)需转换；
    同分钟多次调用返回首次查询缓存 → 主循环每分钟自然跨分钟刷新。"""
    if not _is_trade_env():
        return
    pending = getattr(g, 'pending_trades', {})
    if not pending:
        return
    try:
        trades = get_trades() or {}
    except Exception as e:
        log.warning(f"【成交同步】get_trades 查询异常: {str(e)[:100]}")
        return
    for security, pinfo in list(pending.items()):
        order_id = str(pinfo.get('order_id'))
        records = trades.get(order_id)
        if not records:
            continue  # 未成交，保留 pending 等下一轮
        try:
            amounts = [float(r[4]) for r in records if len(r) >= 8]
            total_amt = int(sum(amounts))
            total_money = float(sum(float(r[6]) for r in records if len(r) >= 8))
        except Exception:
            continue
        if total_amt <= 0:
            continue
        # 成交代码与委托一致才入账（get_trades 标的为四位尾缀 600570.XSHG，
        # pending key 同为带后缀代码 → 双侧转裸代码比对）
        match = [r for r in records if to_stock_code(r[2]) == to_stock_code(security)]
        if match and total_amt > 0:
            avg_px = total_money / total_amt if total_amt else 0
            _apply_trade(security, pinfo['side'], total_amt, avg_px, total_money)
        done_amt = sum(int(float(r[4])) for r in records if len(r) >= 8)
        est_qty = int(pinfo.get('qty', done_amt))
        # 容差 90%：估算委托数量（value/限价取整百）与柜台实际委托可能差一手，
        # 全成交必然 done >= est_qty*0.9；真部分成交(如60%)会保留 pending 继续跟踪
        if est_qty <= 0 or done_amt >= est_qty * 0.9:
            del pending[security]
            log.info(f"【成交同步】{security} 委托{pinfo['order_id']} 全部成交({done_amt}股)，移除在途")
        else:
            log.info(f"【成交同步】{security} 委托{pinfo['order_id']} 部分成交 {done_amt}/{est_qty}股，继续跟踪")

def order_target_value(security, value, **kwargs):
    """【实盘版】按目标金额买入：实盘挂涨停价真实委托，成功后记 pending
    （在途挂单，由 _sync_ledger_from_trades 按真实成交价入账，账本零漂移）；
    回测/研究环境纯模拟记账"""
    security = to_ptrade_code(security)
    # 【修复 2026-08-05】不能用 truthiness 判断：g.sim_positions_raw 初始化为 {}
    # （空 dict 为 falsy）→ not {} 恒 True → 所有模拟买入被拦截，仓位永不记录。
    # 应判断属性是否存在（hasattr），{} 表示已初始化、可正常买入。
    if not hasattr(g, 'sim_positions_raw'):
        return None  # initialize 未执行
    if _is_trade_env() and _NATIVE_ORDER_TARGET_VALUE is not None:
        # value=0 = 清仓卖出（策略多处 order_target_value(stock, 0) 用于卖出）
        # → 必须挂跌停价限价（防卖不出），否则挂涨停价卖单会卖不掉
        side = 'sell' if value <= 0 else 'buy'
        # 【每分钟新开始 2026-08-10】买入永远加价买（限价=涨停价=买单最高价，排队最前）；
        # 每分钟重新评估：上一分钟没买上（在途挂单排队）不碍事——先撤旧单，本分钟不再下，
        # 下一分钟按最新评估（仓位+分数）重新买入；之前的错误不影响新交易。
        # 卖出不受此限（低价卖=挂跌停价，保持原逻辑）。
        if side == 'buy':
            g.pending_trades = getattr(g, 'pending_trades', {})
            g.rebuy_wait = getattr(g, 'rebuy_wait', {})
            now_m = (dt.datetime.now().hour, dt.datetime.now().minute)
            pinfo = g.pending_trades.get(security)
            if pinfo is not None and pinfo['side'] == 'buy':
                # 有在途买入挂单（上一分钟没买上）→ 撤掉旧单，本分钟不再下
                _cancel_pending(security)
                g.rebuy_wait[security] = now_m   # 标记本分钟撤过单
                log.info(f"【撤单重评】{security} 旧买入委托已撤，本分钟不再下，下一分钟按最新评估重买")
                return None
            # 本分钟撤过单 → 拦截（只读不删标记，防同分钟多个调用者轮番绕过）
            if g.rebuy_wait.get(security) == now_m:
                log.info(f"【撤单保护】{security} 本分钟已撤单，跳过本次买入（防撤单未生效双挂单）")
                return None
            # 标记为更早分钟 → 已过期，清除（新一分钟，重新开始），放行按最新评估买入
            g.rebuy_wait.pop(security, None)
        if not _live_order_guard(security, side):
            return None
        limit = _get_limit_price(security, 'down' if value == 0 else 'up')
        try:
            order_id = _NATIVE_ORDER_TARGET_VALUE(security, value, limit_price=limit)
        except Exception as e:
            log.info(f"【真实买入委托异常】{security} {str(e)[:120]}")
            return None
        if not order_id:
            log.info(f"【真实委托被拒】{security} 目标{value:.0f}元（无可用资金/风控拦截）")
            return None
        # 记 pending（在途挂单）：不立即记账，成交后按真实价格/数量入账
        g.pending_trades = getattr(g, 'pending_trades', {})
        est_qty = 0
        if value > 0:
            px = limit if limit else (_sim_price(security) or 0)
            if px > 0:
                est_qty = int(value / px / 100) * 100
        g.pending_trades[security] = {'order_id': str(order_id), 'side': side,
                                      'qty': est_qty, 'value': value}
        log.info(f"【真实{'卖出' if side == 'sell' else '买入'}已委托】{security}"
                 f" 目标{value:.0f}元 限价{limit if limit else '最新价'} 委托ID:{order_id} 在途待成交")
        return order_id
    return _sim_buy(security, value)

def order_target(security, amount, **kwargs):
    """【实盘版】按目标数量卖出（0=清仓）：实盘挂跌停价真实委托，成功后记 pending
    （在途挂单，由 _sync_ledger_from_trades 按真实成交价入账，账本零漂移）；
    回测/研究环境纯模拟记账"""
    security = to_ptrade_code(security)
    if not hasattr(g, 'sim_positions_raw'):
        return None
    if _is_trade_env() and _NATIVE_ORDER_TARGET is not None:
        # order_target 语义=调整到目标数量：需对比当前持仓判断买卖方向
        # （amount=0 清仓=卖；amount>当前持仓=加仓买；amount<当前持仓=减仓卖）
        cur = sim_positions().get(security)
        cur_amt = pos_amount(cur) if cur is not None else 0
        side = 'buy' if amount > cur_amt else 'sell'
        if not _live_order_guard(security, side):
            return None
        limit = _get_limit_price(security, 'up' if amount > cur_amt else 'down')
        try:
            order_id = _NATIVE_ORDER_TARGET(security, amount, limit_price=limit)
        except Exception as e:
            log.info(f"【真实卖出委托异常】{security} {str(e)[:120]}")
            return None
        if not order_id:
            log.info(f"【真实卖出委托被拒】{security} 目标{amount}股")
            return None
        # 记 pending（在途挂单）：不立即记账，成交后按真实价格/数量入账
        g.pending_trades = getattr(g, 'pending_trades', {})
        g.pending_trades[security] = {'order_id': str(order_id), 'side': side,
                                      'qty': amount, 'value': 0}
        log.info(f"【真实{'买入' if side == 'buy' else '卖出'}已委托】{security}"
                 f" 目标{amount}股 限价{limit if limit else '最新价'} 委托ID:{order_id} 在途待成交")
        return order_id
    return _sim_sell(security, amount)

# ---------------------------------------------------------------
# 12. 其他兜底
# ---------------------------------------------------------------

def get_factor_values(security_list, factor, end_date=None, count=None):
    """jqfactor 因子（原策略中 get_factor_filter_df 未被调用，此处空实现兜底）"""
    return {}


# ============================================================================
# transform_date：统一日期格式转换
#   将 str / datetime / date 三种 Python 日期类型统一转换为目标格式，
#   是全策略日期处理的统一入口，避免各函数重复写类型判断。
#   参数:
#     date      - 任意格式的日期
#     date_type - 目标格式标识:
#                 'str' → 'YYYY-MM-DD' 字符串
#                 'dt'  → datetime 对象
#                 'd'   → date 对象
#   返回: 对应格式的日期（通过字典 dct 取值）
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

# ============================================================================
# get_shifted_date：交易日偏移计算
#   从指定日期往前/往后偏移 N 个交易日，得到目标日期字符串。
#   参数:
#     date      - 基准日期（任意格式）
#     days      - 偏移量（正数=往后，负数=往前）
#     days_type - 偏移基准:
#                 'N' → 自然日偏移（按日历日简单加减）
#                 'T' → 交易日偏移（基于聚宽/PTrade 交易日历，
#                       跳过周末和节假日，优先取"昨天"往前找最近交易日）
#   返回: 'YYYY-MM-DD' 字符串
#   用途: 弱转强选股中计算 T-1/T-2 交易日（date_1/date_2），
#         过滤"前1-2日已涨停"的股票（避免接力高位连板）
# ============================================================================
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

# ============================================================================
# filter_new_stock：次新股过滤
#   剔除上市时间不足 days 天（默认50天）的股票。
#   为什么过滤次新：新股上市初期筹码不稳定、无历史筹码分布参考，
#   且常有上市首日/连续涨停的异常波动，不适合打板评分体系。
#   参数:
#     initial_list - 股票代码列表（聚宽或PTrade格式均可）
#     date         - 当前交易日
#     days         - 上市天数门槛，默认50
#   返回: 过滤后的股票列表
#   实现: 用 get_security_info().start_date（上市日期）与当前日期比较
# ============================================================================
def filter_new_stock(initial_list, date, days=50):
    """【性能优化】get_stock_info 一次批量取上市日期（原逐只 get_security_info
    ≈ 5000 次 API，六层过滤最大瓶颈；改后 1 次批量调用）。逻辑不变：
    上市不足 days 天剔除；取数失败视为老股放行（与原 get_security_info 兜底一致）。"""
    d_date = transform_date(date, 'd')
    initial_list = [str(s) for s in initial_list]
    if not initial_list:
        return initial_list
    # 【优化】走统一批量缓存（与 filter_name_stock 共享 1 次全市场批量）
    infos = _get_stock_infos_batch(initial_list)
    out = []
    for stock in initial_list:
        try:
            listed = str((infos.get(to_ptrade_code(stock)) or {}).get('listed_date', '1900-01-01'))[:10]
            start_date = dt.datetime.strptime(listed, '%Y-%m-%d').date()
        except Exception:
            start_date = dt.date(1900, 1, 1)  # 失败视为老股放行（保守）
        if d_date - start_date > dt.timedelta(days=days):
            out.append(stock)
    return out

# ============================================================================
# filter_st_stock：ST/*ST 股票过滤
#   剔除 ST 标记股票。ST 股有 5% 涨跌幅限制（非主板10%），
#   打板评分体系的所有阈值都基于 10% 涨停设计，ST 股会完全失真。
#   参数:
#     initial_list - 股票代码列表
#     date         - 查询日期（用于 get_extras 获取该日的 ST 状态）
#   返回: 非 ST 股票列表
#   实现:
#     1. 先做交易日校准（get_shifted_date 'N' vs 'T' 不一致时回退一天，
#        确保 get_extras 查询的日期是真实交易日）
#     2. get_extras('is_st', ...) 批量取 ST 标记（转置为 index=code 格式）
#     3. 保留 is_st == False 的股票
# ============================================================================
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

# ============================================================================
# filter_kcbj_stock：北交所/科创板过滤
#   剔除代码规则：
#     4开头 / 8开头 → 北交所（原新三板精选层，30%涨跌幅，流动性差）
#     68开头       → 科创板（20%涨跌幅）
#   为什么过滤：本策略所有阈值（涨幅5%、涨停10%、委比等）都是
#   基于主板 10% 涨跌幅设计的，北交所/科创板 20-30% 幅度会导致
#   评分失真，且两类市场散户参与门槛高、流动性特征不同。
#   参数: initial_list - 股票代码列表
#   返回: 过滤后的列表（仅剩沪深主板股票）
# ============================================================================
def filter_kcbj_stock(initial_list):
    initial_list = [str(s) for s in initial_list]
    return [stock for stock in initial_list
            if str(stock)[0] != '4' and str(stock)[0] != '8' and str(stock)[:2] != '68']


def is_growth_board(stock):
    """判断是否为创业板(300/301/302)或科创板(688)
    【PTrade兼容】302 为创业板新代码段（实测出现 302132.SZ），一并过滤"""
    stock_str = str(stock)
    code = stock_str.split('.')[0]
    return (code.startswith('300') or code.startswith('301') or
            code.startswith('302') or code.startswith('688'))


# ============================================================================
# filter_invalid_stocks：无效代码过滤
#   剔除两类垃圾标的：
#     1. 深市 005 开头 → 深市基金/其他品种（非股票，不能打板）
#     2. 代码长度 ≠ 6 位 → 指数、板块、其他非个股标的
#   参数: initial_list - 代码列表
#   返回: 有效股票列表
#   背景: get_all_securities 返回的全市场列表可能混入非股票品种，
#         打板策略只操作 A 股个股，先做代码级清洗。
# ============================================================================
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
    """PTrade兼容修复：官方文档推荐 volume==0 过滤停牌
    （PT日K线停牌日不跳日期，用停牌前数据填充、成交量为0）
    实盘：get_snapshot.trade_status 实时判断
    【2026-08-10 修复】单次批量 get_snapshot 5000+ 只被平台截断：
    实盘 8/7 六层过滤 5206→396 只（一进二昨日涨停 12 vs 真实 77、
    弱转强炸板 3 vs 20），改为分批 200（对齐 _collect_auction 1211 行做法）"""
    initial_list = [str(s) for s in initial_list]
    try:
        if _is_trade_env():
            filtered = []
            for i in range(0, len(initial_list), 200):
                batch = initial_list[i:i + 200]
                snaps = get_snapshot_safe(to_ptrade_codes(batch))
                if not snaps:
                    continue
                for s in batch:
                    if snaps.get(to_ptrade_code(s), {}).get('trade_status') == 'TRADE':
                        filtered.append(str(s))
            return filtered if filtered else initial_list
        # 回测：start_date/end_date 模式查当天，成交量==0 → 停牌
        df = get_price(to_ptrade_codes(initial_list), start_date=date, end_date=date,
                       frequency='1d', fields=['volume'])
        if df is None or df.empty or 'code' not in df.columns:
            return initial_list
        valid = set()
        for code, grp in df.groupby('code'):
            vol = grp['volume'].iloc[-1]
            if pd.notna(vol) and float(vol) > 0:
                valid.add(to_ptrade_code(code))
        if not valid:
            return initial_list
        return [str(s) for s in initial_list if to_ptrade_code(s) in valid]
    except Exception:
        return initial_list

# ============================================================================
# filter_name_stock：股票名称过滤（ST/退市股 二次保险）
#   通过实时快照里的股票名称关键词过滤：
#     'ST'  / '※ST' → 风险警示股（涨跌幅5%）
#     '退'          → 退市整理期股票
#   为什么要有这层：get_stock_status 的 ST 标记可能滞后或缺失，
#   名称过滤是最直接的兜底（ST 股必带 ST 字样）。
#   参数: initial_list - 代码列表
#   返回: 名称合法的股票列表
#   注意: 逐只调用 get_current_data()[s].name，慢但可靠；
#         单只失败（如退市无快照）直接跳过不误杀。
# ============================================================================
def filter_name_stock(initial_list):
    """【性能优化】名称过滤批量版：get_stock_info 一次批量取全部名称+退市日期
    （API 文档确认 stocks 支持 list，返回 {code: {stock_name, de_listed_date}}，三模块可用）。
    原版逐只 get_current_data().name（每只 2-3 次 API，全市场 5000+ 只 ≈ 1万+ 次调用，
    实盘 09:26 会超时挤掉 09:27/09:28 任务）。逻辑不变：
    名称含 ST/※ST/退 剔除 + de_listed_date 非 2900-01-01（已退市）剔除。
    批量整体失败时保守全放行（原版逐只失败=过滤掉，全市场会选空，更危险）。"""
    initial_list = [str(s) for s in initial_list]
    if not initial_list:
        return initial_list
    # 【优化】走统一批量缓存（与 filter_new_stock 共享 1 次全市场批量）
    try:
        infos = _get_stock_infos_batch(initial_list)
    except Exception as e:
        log.warning(f"【名称过滤】批量获取失败({e})，保守放行{len(initial_list)}只")
        return initial_list
    filtered_list = []
    for s in initial_list:
        info = infos.get(to_ptrade_code(s)) or {}
        name = str(info.get('stock_name') or '')
        de_listed = str(info.get('de_listed_date') or '2900-01-01')
        if 'ST' in name or '※ST' in name or '退' in name:
            continue
        if de_listed != '2900-01-01':
            continue
        filtered_list.append(str(s))
    return filtered_list

# ============================================================================
# filter_stock_list：六层通用过滤链（全策略共用的股票清洗管道）
#   顺序执行（每层都在上一层结果上继续过滤，保证执行顺序稳定）：
#     ① filter_kcbj_stock    - 剔除北交所(4/8开头)/科创板(68开头)
#     ② filter_invalid_stocks- 剔除基金/非6位代码
#     ③ filter_new_stock     - 剔除上市不足50天的次新股
#     ④ filter_st_stock      - 剔除 ST 标记股（get_stock_status）
#     ⑤ filter_paused_stock  - 剔除当日停牌股（volume==0 判断）
#     ⑥ filter_name_stock    - 剔除名称含 ST/退 的股票（兜底）
#   参数:
#     stock_list - 待过滤股票列表
#     date       - 交易日（各层过滤的日期基准）
#   返回: 通过全部六层过滤的"干净"股票列表
#   用途: 全市场选股（prepare_stock_list）和概念池构建的入口管道
# ============================================================================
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

# ============================================================================
# prepare_stock_list：全市场股票池准备
#   流程: 全市场股票列表 → 六层过滤链 → 干净股票池
#   参数: date - 交易日
#   返回: 通过全部过滤的沪深主板 A 股列表（约 3000+ 只）
#   用途: 每天 09:26 选股时最先调用，产出四模式共享的初始候选池；
#         后续每个模式（一进二/弱转强/首板/ZRZQ）在此基础上
#         再套各自专属的选股条件。
# ============================================================================
def prepare_stock_list(date):
    """【性能优化】同日多次调用复用结果（概念池构建 + 四模式选股各调一次
    全市场六层过滤，原重复执行 ≈ 2 倍耗时）。各调用方均拷贝使用，缓存安全。"""
    key = transform_date(date, 'str')
    cache = getattr(g, '_prepare_cache', {})
    if cache.get('key') == key:
        return cache['list']
    initial_list = get_all_securities('stock', date).index.tolist()
    raw_count = len(initial_list)
    initial_list = [str(s) for s in initial_list]
    initial_list = filter_stock_list(initial_list, date)
    result = [str(s) for s in initial_list]
    log.info(f"【全市场池】原始 {raw_count} 只 → 六层过滤后 {len(result)} 只"
             f"（Tushare 真实沪深约 5206，过滤后约 4343）")
    cache['key'] = key
    cache['list'] = result
    g._prepare_cache = cache
    return result

# ============================================================================
# get_ever_hl_stock2：昨日"炸板股"筛选（弱转强模式专用）
#   定义"炸板"：盘中曾触及涨停价（high == high_limit），
#   但收盘没封住（close != high_limit）。
#   炸板股是弱转强的核心标的池——昨天冲板失败，
#   今天如果能"弱转强"重新走强，就是二次买点。
#   参数:
#     initial_list - 候选股票列表
#     date         - 交易日（查该日收盘数据）
#   返回: 昨日炸板股列表
#   实现: 批量取 close/high/high_limit 三字段，
#         同时满足 high==high_limit 且 close!=high_limit 即炸板。
# ============================================================================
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

# ============================================================================
# get_hl_stock：昨日"涨停股"筛选（一进二模式专用）
#   定义"涨停"：收盘价 == 涨停价（close == high_limit），封板到收盘。
#   涨停股是一进二的标的池——昨天首板封死，
#   今天有望"二连板"（一进二）。
#   参数:
#     initial_list - 候选股票列表
#     date         - 交易日
#   返回: 昨日涨停股列表
#   用途:
#     1. 一进二选股：从昨日涨停股中按封板质量评分取 top20
#     2. 情绪数据：g.limit_up_count（全市场涨停数，情绪周期判断用）
#     3. 弱转强：剔除"前1-2日已涨停"的股票（避免接力高位）
# ============================================================================
def get_hl_stock(initial_list, date):
    initial_list = [str(s) for s in initial_list]
    df = get_price(initial_list, end_date=date, frequency='daily',
                   fields=['close', 'high_limit'], count=1,
                   panel=False, fill_paused=False, skip_paused=False)
    df = df.dropna()
    df = df[df['close'] == df['high_limit']]
    hl_list = list(df.code)
    return [str(s) for s in hl_list]

# ============================================================================
# get_concept_stats_weighted：概念热度加权统计（选股核心之一）
#   统计候选股所属概念的"热度"，产出当日最强题材池。
#   两个维度加权：
#     count 维度 - 该概念内候选股数量（数量越多=资金越集中）
#     volume 维度 - 该概念内竞价成交金额（金额越大=主力抢筹越凶）
#   计分规则：
#     按 count / volume 分别排名，第1名1.0、第2名0.8、第3名0.7、
#     第4名0.6、第5名0.5、之后0.4（score_map）
#     total_score = count_score*0.5 + volume_score*0.5（各占一半权重）
#     若竞价金额全为0（如非今日统计），则只用 count_score
#   参数:
#     stock_list   - 候选股列表（如昨日涨停股/今日竞价涨停股）
#     date         - 日期
#     context      - 上下文
#     top_n        - 返回热度最高的概念数，默认5
#     is_today     - 是否今日竞价统计（True 时叠加竞价金额权重）
#     auction_data - {code: 竞价量} 字典（is_today=True 时使用）
#   返回: 热度 top_n 概念名称列表（如 ['芯片概念','光通信',...]）
#   排除的非题材概念（通道/指数/风格/股东/事件标签）见 EXCLUDE_CONCEPTS
#                   （这些是交易机制类标签，非题材，无热度意义）
# ============================================================================
def get_concept_stats_weighted(stock_list, date, context, top_n=5, is_today=False, auction_data=None):
    if not stock_list:
        return []
    stock_list = [str(s) for s in stock_list]
    # 【性能优化】批量预热基础信息缓存（原 80 只逐次 get_stock_info → 1 次批量）
    try:
        _get_stock_infos_batch(stock_list)
    except Exception:
        pass
    # 【性能优化】并行预热板块缓存：get_stock_blocks 无批量接口（文档确认单只参数），
    # 80 只串行 ≈ 32 秒 → 8 线程并行 ≈ 5 秒。平台不支持并发时自动回退
    # （预热失败 → _get_blocks_cached 缓存 miss 时逐个顺序取，逻辑不受影响）
    try:
        from concurrent.futures import ThreadPoolExecutor
        def _fetch_block(s):
            try:
                return to_ptrade_code(s), get_stock_blocks(to_ptrade_code(s))
            except Exception:
                return None, None
        with ThreadPoolExecutor(max_workers=8) as ex:
            _block_results = list(ex.map(_fetch_block, stock_list))
        _bc = getattr(g, '_block_cache', {})
        for _code, _blocks in _block_results:
            if not _code or not isinstance(_blocks, dict):
                continue
            _parsed = {}
            for _key, _val in _blocks.items():
                if isinstance(_val, list):
                    _pairs = []
                    for _item in _val:
                        if isinstance(_item, (list, tuple)) and len(_item) >= 2:
                            _pairs.append((str(_item[0]), str(_item[1])))
                    _parsed[str(_key)] = _pairs
            _bc[_code] = _parsed
        _bc['_date'] = str(dt.date.today())
        g._block_cache = _bc
    except Exception:
        pass
    concept_stats = {}
    current_data = get_current_data()
    for stock in stock_list:
        try:
            stock = str(stock)
            stock_info = get_security_info(stock, date)
            concept_names = [c['name'] for c in stock_info.concepts
                             if c['name'] not in EXCLUDE_CONCEPTS]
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

# ============================================================================
# normalize_stock_code：股票代码规范化（聚宽格式 XSHG/XSHE）
#   把 int（如 600519）或 6 位字符串（如 '000001'）统一转成
#   聚宽格式 '600519.XSHG' / '000001.XSHE'。
#   规则: 6/9 开头 → 沪市 .XSHG；其余 → 深市 .XSHE
#   参数: stock - int / str / 带后缀代码
#   返回: 聚宽格式代码字符串
#   用途: filter_by_concept 里概念比对前的代码统一（概念接口按聚宽代码返回）
#   注意: 与 to_ptrade_code（转PTrade格式）方向相反，别混用
# ============================================================================
def normalize_stock_code(stock):
    """代码规范化（int/裸代码 → 带后缀格式）。
    【优化】直接输出 PTrade 格式（SS/SZ）——原版输出聚宽格式 XSHG/XSHE，
    但唯一消费者 filter_by_concept → get_security_info 内部又 to_ptrade_code 转回，
    纯属画蛇添足二次转换。带后缀输入保持原样（get_security_info 内会统一）。"""
    try:
        if isinstance(stock, int):
            code_str = f"{stock:06d}"
            return f"{code_str}.SS" if (code_str.startswith('6') or code_str.startswith('9')) else f"{code_str}.SZ"
        elif isinstance(stock, str):
            if '.' in stock:
                return stock
            if len(stock) == 6:
                return f"{stock}.SS" if (stock.startswith('6') or stock.startswith('9')) else f"{stock}.SZ"
            code_num = int(stock)
            code_str = f"{code_num:06d}"
            return f"{code_str}.SS" if (code_str.startswith('6') or code_str.startswith('9')) else f"{code_str}.SZ"
        else:
            return str(stock)
    except:
        return str(stock)

# ============================================================================
# filter_by_concept：概念池过滤（题材匹配）
#   只保留"所属概念与热点概念池有交集"的股票，
#   实现"只做最强题材"的选股纪律。
#   参数:
#     stock_list   - 候选股列表
#     concept_pool - 热点概念名称集合（来自 get_concept_stats_weighted）
#   返回: 命中热点概念的股票列表
#   逻辑:
#     1. normalize_stock_code 统一代码格式（聚宽格式）
#     2. get_security_info(stock).concepts 取股票所属概念名称
#     3. 与 concept_pool 求交集，非空即保留
#   失败处理: 获取概念失败的股票计入 error_stocks 并打警告，
#            但不阻塞整体流程（错误股直接跳过）
# ============================================================================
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

# ============================================================================
# is_one_word_limit：一字板判断（开盘即封死涨停）
#   一字板 = 开盘价直接顶在涨停价上，全天基本无成交机会。
#   为什么判断：一字板无法买入（买不到），且次日风险高，
#   所有模式的盘中监控都先跳过一字板。
#   判断逻辑（三级）:
#     1. 快速通道: 开盘价 < 涨停价*0.995 → 不是一字板，直接返回 False
#     2. 实盘 Tick 精确判断:
#        - 买一挂单量 > 10000 手 且 卖一挂单量 == 0 → 一字板（封死）
#        - 或 最新价 ≥ 涨停价*0.998 且 开盘价 ≥ 涨停价*0.995 → 一字板
#     3. 兜底（无 Tick 数据，如回测）:
#        开盘价 ≥ 涨停价*0.995 → 判定为一字板
#   参数: stock - 股票代码 | context - 上下文
#   返回: True=一字板（不可交易） / False=可交易
# ============================================================================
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

# ============================================================================
# record_buy_attempt：买入失败记录
#   记录某只股票在某模式的买入失败原因，并加入当日失败黑名单。
#   g.failed_buy_list 的作用: 当天不再对该股重复尝试买入
#   （防止因资金不足/涨停买不到等原因反复消耗监控资源）。
#   参数:
#     stock  - 股票代码
#     mode   - 'yje'(一进二) / 'rzq'(弱转强) / 其他(首板)
#     reason - 失败原因描述
#   注意: 该列表在 daily_reset 每日清空，只影响当日
# ============================================================================
def record_buy_attempt(stock, mode, reason=''):
    stock = str(stock)
    mode_name = "一进二" if mode == 'yje' else ("弱转强" if mode == 'rzq' else "首板")
    log.info(f"【买入失败-{mode_name}】{stock} | 原因: {reason}")
    g.failed_buy_list.append(stock)

# ============================================================================
# 【v2新增】寒菱因子与风控因子（记忆#53）
# ============================================================================

# ============================================================================
# calculate_jd_factor_v2：寒菱竞价情绪因子 v2（竞价评分的加分项，0~15分）
#   核心思想：集合竞价阶段的"资金抢筹强度 + 价格稳定性"直接反映
#   当天主力做多意愿，情绪越强、价格越稳，打板胜率越高。
#   三个维度各 0~5 分：
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 竞价金额占比 money_score (0~5)                            │
#   │    竞价金额/昨日成交额:                                      │
#   │      >15% → 5分（主力重金抢筹）                              │
#   │      >10% → 3分 | >5% → 1分 | 否则 0分                      │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ② 竞价量占比 vol_score (0~5)                                │
#   │    竞价量/昨日成交量:                                        │
#   │      >20% → 5分 | >10% → 3分 | >5% → 1分 | 否则 0分         │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ③ 竞价价格稳定性 stability_score (0~5)                      │
#   │    stability = 1 - 价格标准差/均价（越接近1越稳定）           │
#   │      >99.5% → 5分 | >99% → 3分 | >98% → 1分 | 否则 0分      │
#   │    【PT适配】单点竞价数据算不出 std（NaN）→ 给中性 3 分      │
#   │    （实盘轮询采集多时间点后可还原真实 std）                   │
#   └─────────────────────────────────────────────────────────────┘
#   数据来源: get_call_auction（09:15-09:25 竞价数据，PTrade 降级方案）
#   返回值: (total_score, details字典)
# ============================================================================
def calculate_jd_factor_v2(stock, context):
    """
    寒菱竞价情绪因子v2（辅助加分项，+15分）
    基于竞价金额占比、量占比、价格稳定性三维情绪分析
    """
    try:
        stock = str(stock)
        date_str = get_current_dt(context).strftime('%Y-%m-%d')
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
        if pd.isna(stability):
            # 【PT适配】单点竞价无09:15-09:24序列 → std不可算，给中性分3分
            # （实盘run_interval轮询get_snapshot采集多时间点后可还原真实std）
            stability_score = 3
        elif stability > 0.995:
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

# ============================================================================
# calculate_rise_low_volume_v2：上涨无量风控因子（减分项，0~-15分）
#   核心思想：价格上涨但成交量萎缩 = 无量上涨 = 诱多陷阱。
#   真正的主力拉升一定伴随放量；缩量上涨说明没有真实买盘承接，
#   拉高后极易回落，是打板的大忌。
#   判定逻辑（涨幅>3% 时逐级判定，取最严重档）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 严重无量上涨  -15分: 量比<0.5 且 分钟量比<0.3               │
#   │ 明显无量上涨  -10分: 量比<0.8 且 分钟量比<0.5               │
#   │ 轻度无量上涨   -5分: 量比<1.0 且 分钟量比<0.8               │
#   │ 微缩量上涨     -2分: 量比<1.2                                │
#   └─────────────────────────────────────────────────────────────┘
#   量比含义:
#     vol_ratio    = 今日成交量 / 5日均量（日线级别）
#     minute_ratio = 当前分钟成交量 / 30分钟均量（分钟级别，更灵敏）
#   用途: 兜底买入通道的拦截条件（无量<=-10 时禁止兜底买入）
#   返回值: (penalty, details字典)
# ============================================================================
def calculate_rise_low_volume_v2(stock, context):
    """
    上涨无量检查因子v2（增强因子减分项，0~-15分）
    价格上涨但成交量萎缩 = 诱多信号
    """
    try:
        stock = str(stock)
        current_dt = get_current_dt(context)
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        
        # 基于昨日收盘价计算涨幅
        pre_close = _get_pre_close(stock, context) or current_price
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

# ============================================================================
# calculate_rise_risk：诱多风险因子（买入拦截用）
#   核心思想：短线拉高可能是"真突破"也可能是"主力诱多出货"。
#   从三个维度量化诱多风险，总分 >= 15 时拦截买入（防被诱多骗进去）。
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 涨速过快 speed_risk (0~10)                                │
#   │    近5分钟涨幅:                                              │
#   │      >5% → 10分（火箭拉升，追高风险极大）                    │
#   │      >3% → 6分 | >2% → 3分 | 否则 0分                       │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ② 量价背离 divergence_risk (0~10)                           │
#   │    后3分钟均量/前3分钟均量 < 阈值且涨幅>3% → 价涨量缩=背离   │
#   │      vol_change<0.8 且 涨>3% → 10分                          │
#   │      vol_change<1.0 且 涨>2% → 5分                           │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ③ 委托失衡 weibi_risk (0~10)                                │
#   │    委比<20 且 涨>3% → 10分（卖压远大于买盘）                 │
#   │    委比<40 且 涨>3% → 5分                                    │
#   └─────────────────────────────────────────────────────────────┘
#   用途:
#     - 极速通道（09:30-09:35）拦截：rise_risk>=15 直接不买
#     - 早市低门槛通道拦截
#     - 首板"二次复活机制"的依据（风险回落后重新买入）
#   强势豁免: 五维>=150 或 总分>=220 或 竞价>=80 时可无视拦截
#   （真强势股不怕诱多指标误杀，见 check_yje_5d_buy_signal）
#   返回值: (total_risk, details字典)
# ============================================================================
def calculate_rise_risk(stock, context):
    """
    诱多风险因子（极速/早市通道拦截用）
    rise_risk >= 15时拦截买入，防止被诱多
    """
    try:
        stock = str(stock)
        current_dt = get_current_dt(context)
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        
        # 基于昨日收盘价计算涨幅
        pre_close = _get_pre_close(stock, context) or current_price
        rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
        
        # 【优化】从分钟缓存取最近 10 根（原 count=10 语义一致，跨日混入）
        mh = _cached_hist(stock, current_dt, '1m')
        min_data = mh.iloc[-10:] if mh is not None and len(mh) > 0 else mh
        if min_data is None or len(min_data) < 3:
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
        weibi_value, _, _ = get_weibi_value(stock, context)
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

# ============================================================================
# calculate_fall_low_volume：下跌无量因子（卖出端止损保护）
#   核心思想：亏损时"放量下跌"是真出货该止损，
#   但"缩量下跌"往往是主力洗盘（故意压低吓走散户），
#   此时按 -7% 硬止损会被洗出在最低点。
#   判定逻辑（跌幅<-3% 时逐级判定）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 极度无量下跌 15分: 量比<0.3 且 分钟量比<0.3 → 暂停止损       │
#   │ 严重无量下跌 10分: 量比<0.5 且 分钟量比<0.5 → 暂停止损       │
#   │ 轻度无量下跌  5分: 量比<0.8            → 继续观察            │
#   └─────────────────────────────────────────────────────────────┘
#   触发条件: profit_pct<=-7%（硬止损线）且 fall_low_volume>=10
#             → 暂停本次硬止损，等待量能恢复或反弹
#   注意: 这是双刃剑——防止洗盘被洗出，但也可能错过及时止损，
#         只在"极度/严重无量"（>=10分）时才保护，轻度无量不保护。
#   返回值: (score, details字典)
# ============================================================================
def calculate_fall_low_volume(stock, context):
    """
    下跌无量因子（卖出端止损保护）
    当profit_pct<=-7%且fall_low_volume>=10时，暂停硬止损防被洗出
    """
    try:
        stock = str(stock)
        current_dt = get_current_dt(context)
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        
        # 基于昨日收盘价计算跌幅
        pre_close = _get_pre_close(stock, context) or current_price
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
# ============================================================================
# get_weibi_value：统一委比获取（三级递进）
#   委比 = (委买量-委卖量)/(委买量+委卖量)*100，范围[-100, +100]。
#   委比 > 0 表示买盘强于卖盘，是盘中强弱的重要风向标。
#   数据来源三级递进（前一级失败自动降级到下一级）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① L2 Tick 真实委比（最准确）                                 │
#   │    get_current_tick → b1~b5 买五档 + a1~a5 卖五档挂单量       │
#   │    委比 = (买量-卖量)/(买量+卖量)*100                        │
#   │    仅实盘可用（回测 Tick 全 0 → 自动降级）                    │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ② 分钟线 weibi 字段（次准确）                                │
#   │    1m 分钟K线自带委比字段（若有）                             │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ③ 价格位置模拟（最后兜底，回测常用）                         │
#   │    simulated = (现价-最低)/(最高-最低)*120-60，范围[-60,60]  │
#   │    原理: 价格越接近当日高点，买盘越强，委比越高              │
#   └─────────────────────────────────────────────────────────────┘
#   用途:
#     - 一进二委比通道: 委比>=80 直接买入
#     - 弱转强委比通道: 委比>=70 直接买入
#     - rise_risk 委托失衡维度
#   返回值: (weibi_value, source)  source∈{'tick','minute_weibi','simulated','failed'}
# ============================================================================
def _weibi_force_str(weibi, buy_vol=None, sell_vol=None):
    """委比 → 买卖力量描述。买盘占比=(100+委比)/2，卖盘占比=(100-委比)/2。
    tick 来源可带真实手数（买X手/卖Y手），其余来源只有占比。"""
    try:
        if weibi is None:
            return ''
        buy_pct = (100 + weibi) / 2
        sell_pct = 100 - buy_pct
        if buy_vol is not None and sell_vol is not None:
            return f"买{buy_vol:.0f}手/卖{sell_vol:.0f}手(买{buy_pct:.0f}%卖{sell_pct:.0f}%)"
        return f"买盘{buy_pct:.0f}%卖盘{sell_pct:.0f}%"
    except Exception:
        return ''


def get_weibi_value(stock, context):
    """统一委比获取：L2 Tick真实委比 > 分钟线weibi字段 > 价格位置模拟。
    返回: (weibi值, 来源, 买卖力量描述串)"""
    try:
        stock = str(stock)
        # 1. 尝试L2 Tick真实委比
        tick = get_current_tick(stock)
        if tick and tick.get('b1_v') is not None and tick.get('a1_v') is not None:
            buy_vol = sum([tick.get(f'b{i}_v', 0) for i in range(1, 6)])
            sell_vol = sum([tick.get(f'a{i}_v', 0) for i in range(1, 6)])
            if buy_vol + sell_vol > 0:
                wb = (buy_vol - sell_vol) / (buy_vol + sell_vol) * 100
                return wb, 'tick', _weibi_force_str(wb, buy_vol, sell_vol)
    except:
        pass

    # 2. 尝试分钟线weibi字段
    try:
        today_str = get_current_dt(context).strftime('%Y-%m-%d')
        current_time_str = get_current_dt(context).strftime('%H:%M:%S')
        min_data = get_price(stock, start_date=today_str, end_date=current_time_str,
                             frequency='1m', fields=['weibi', 'close', 'volume', 'high', 'low'],
                             skip_paused=True)
        if not min_data.empty:
            if 'weibi' in min_data.columns:
                wb = min_data['weibi'].iloc[-1]
                return wb, 'minute_weibi', _weibi_force_str(wb)
            # 3. 价格位置模拟委比：(current-low)/(high-low)*120-60，范围[-60,60]
            last_close = min_data['close'].iloc[-1]
            day_high = min_data['high'].max() if 'high' in min_data.columns else last_close
            day_low = min_data['low'].min() if 'low' in min_data.columns else last_close
            if day_high > day_low:
                simulated = (last_close - day_low) / (day_high - day_low) * 120 - 60
                return simulated, 'simulated', _weibi_force_str(simulated)
    except:
        pass

    return None, 'failed', ''

# ============================================================================
# 第二部分：一进二模块（YJE）
# ============================================================================

# ============================================================================
# calculate_bottom_rebound_score：底部首板评分（一进二质量维度之一，0~15分）
#   核心思想：从 20 日深度回调底部起来的首板，往往是主力低位建仓后的
#   第一波启动，比高位首板（可能是一日游）更有持续性和空间。
#   评分规则（基于 20 日累计跌幅）:
#   ┌───────────────────────────────────────────────┐
#   │ 20日跌幅 < -10% → 15分（深度回调后的首板）      │
#   │ 20日跌幅 < -5%  → 8分                          │
#   │ 20日跌幅 < 0%   → 3分                          │
#   │ 20日涨幅 ≥ 0%   → 0分（高位首板不加分）         │
#   └───────────────────────────────────────────────┘
#   参数: stock - 代码 | date_str - 交易日
#   返回: (score, decline_pct 20日跌幅)
#   注意: 取 21 根K线（前20日 + 当日），数据不足 21 根返回 0 分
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

# ============================================================================
# calculate_volume_ratio_score：T-1日量比评分（一进二质量维度，0~20分）
#   核心思想：首板当天爆量（涨停巨量），次日如果大幅缩量，
#   说明抛压被充分消化、筹码锁定好，二板概率高；
#   次日如果继续爆量，说明分歧巨大，二板容易失败。
#   评分规则（T-1日量 / T日量，即"首板前一日量 ÷ 首板日量"）:
#   ┌────────────────────────────────────────────────┐
#   │ 量比 < 0.3 → 20分（首板巨量后次日极度缩量，最佳）│
#   │ 量比 < 0.5 → 15分（明显缩量）                    │
#   │ 量比 < 1.0 → 5分（温和缩量）                     │
#   │ 量比 ≥ 1.0 → 0分（未缩量，分歧大）               │
#   └────────────────────────────────────────────────┘
#   参数: stock - 代码 | date_str - 交易日
#   返回: (score, volume_ratio)
#   注意: 数据不足时返回 999（无效值，不会误给高分）
# ============================================================================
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

# ============================================================================
# calculate_board_quality_metrics：首板封板质量评估（一进二核心评分，0~60分）
#   核心思想：一进二能不能成，主要看昨天那个"首板"封得牢不牢。
#   封板质量越好（封得早、封得死、抛压小），今天二板概率越高。
#   六个子维度评分:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 封板成交占比 (0~25) 封板后成交量/全天总成交量              │
#   │    <10% → 25分（封板后几乎无抛压，最理想）                   │
#   │    <30% → 15分 | <50% → 5分 | ≥50% → 0分（封板后抛压大）     │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ② 封板时长 (0~10) 封板持续分钟数                             │
#   │    ≥180分钟 → 10分 | ≥120 → 6分 | ≥60 → 3分 | 否则 0分       │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ③ 封流比 (0~10) 封单金额/流通市值（封单越厚越安全）          │
#   │    >5% → 10分 | >2% → 6分 | >1% → 3分 | 否则 0分             │
#   │    （需 Tick 数据，回测无则 0 分）                            │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ④ 封成比 (0~5) 封单量/全天成交量                             │
#   │    >10 → 5分 | >3 → 3分 | >1 → 1分 | 否则 0分（需Tick）       │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ⑤ 一字板加分 (0~5) 开盘即封死 → 5分（最强封板形态）           │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ⑥ 价格稳定性 (0~5) 全天振幅/涨停价                           │
#   │    <2% → 5分 | <5% → 3分 | <8% → 1分 | 否则 0分               │
#   └─────────────────────────────────────────────────────────────┘
#   参数: stock - 代码 | date_str - 交易日 | context - 上下文
#   返回: (metrics 明细字典, quality_score 总分)
#   注意: 需要全天 240 根分钟线（09:30-15:00），不足返回 0 分
# ============================================================================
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

# ============================================================================
# calculate_yje_score：一进二综合评分（昨日涨停股选股排序用）
#   四个维度累加（用于昨天涨停的股票池排序，取 top20 做今日监控池）:
#   ┌───────────────────────────────────────────────────────────┐
#   │ 封板质量 board_score  (0~60)  昨天首板封得牢不牢           │
#   │ T-1日量比 vol_score   (0~20)  首板后是否缩量（缩量加分）    │
#   │ 底部首板 bottom_score(0~15)  是否从深度回调底部启动        │
#   │ 题材热度 concept_score(0~2)  是否属于热点概念              │
#   └───────────────────────────────────────────────────────────┘
#   满分约 97 分，实际得分集中在 10~40 分区间（日志里可看到）。
#   参数:
#     stock        - 股票代码
#     date_str     - 交易日
#     concept_pool - 热点概念池（题材热度判断用）
#     context      - 上下文
#   返回: (total_score, details 明细字典)
#   用途: get_stock_list_v2 中一进二模块的评分排序 → 取 top20
# ============================================================================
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

# ============================================================================
# check_strategy_effectiveness：一进二策略有效性自检
#   核心思想：策略也会"失效"——连续亏损说明当前市场环境不适合
#   一进二打法，继续交易只会扩大亏损，应该暂停该模式。
#   判定规则:
#   - 近 3 日交易记录不足 3 笔 → 样本不足，视为有效（不干预）
#   - 近 3 日胜率 >= 30% → 有效，继续交易
#   - 近 3 日胜率 < 30%  → 失效，暂停一进二
#   返回: (success_rate, is_valid)
#   用途: update_sentiment_phase 里调用，失效时优先级降到最低
#   （对应 update_strategy_priority_v2 的 'low_success_rate' 分支，
#    一进二退出优先级列表，改由首板/弱转强顶上）
# ============================================================================
def check_strategy_effectiveness(context):
    if not g.yje_trade_stats:
        return 1.0, True
    current_date = get_current_dt(context).date()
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
        'date': get_current_dt(context).date(),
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

# ============================================================================
# get_auction_signal：集合竞价评分（首板/一进二/弱转强共用，满分90分）
#   核心思想：集合竞价是全天最真实的"主力意图表"——竞价阶段
#   的换手、量比、涨幅、委比直接反映隔夜资金对这只票的态度。
#   竞价评分在五维220分中占 90 分，是开盘决策的最大单项。
#   评分构成（75基础 + 15寒菱因子）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 换手率 (25分) 竞价量/昨日成交量                            │
#   │    1.5%~5% → 25分（理想，资金充分换手）                      │
#   │    5%~10%  → 15分 | >10% → -10分（过热危险）                 │
#   │    <1.5%   → 5分（清淡）                                     │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ② 量比 (20分) 竞价量/(5日均量/240分钟)                       │
#   │    >10倍 → 20分 | 5~10倍 → 15分 | 2~5倍 → 8分 | <2倍 → 0分  │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ③ 涨幅 (15分) 竞价价相对昨收的涨幅                           │
#   │    2%~5% → 15分（理想高开区间）                              │
#   │    1%~2% → 10分 | 5%~7% → 8分 | >7% → -5分（过高）           │
#   │    <1%   → 3分（低开或平开，弱）                              │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ④ 委比 (15分) 由竞价价在昨收~涨停区间的相对位置推算          │
#   │    >30 → 15分 | 15~30 → 10分 | 0~15 → 5分 | <0 → 0分         │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ⑤ 寒菱因子 jd_factor_v2 (15分) 金额/量/稳定性三维            │
#   └─────────────────────────────────────────────────────────────┘
#   【PTrade兼容】回测 run_daily 延迟到 09:31 执行时，
#   时间检查（time_now>'09:30'）只在实盘生效，回测用降级数据继续算。
#   参数: stock - 代码 | context - 上下文
#   返回: (score 0~90, details 明细字典)
# ============================================================================
def get_auction_signal(stock, context):
    """竞价评分（满分90分=75基础+15 jd_factor_v2）- 量比20分+委比15分+换手25分+涨幅15分+jd15分"""
    try:
        stock = str(stock)
        date_str = get_current_dt(context).strftime('%Y-%m-%d')
        time_now = get_current_dt(context).strftime('%H:%M')
        # 【PTrade兼容】回测中 run_daily('09:28') 会延迟到 09:31 才执行（实测），
        # 若按聚宽原逻辑 time_now>'09:30' 直接跳过 → 竞价评分全0。
        # 只在实盘保留该检查（实盘 run_daily 精确执行）；回测用降级数据继续计算。
        if _is_trade_env() and time_now > '09:30':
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
        # 【双翼凌霄方案 2026-08-06】涨幅基准用交易所 preclose（除权日自动正确），
        # 不再用历史 close（除权日虚高 → 竞价涨幅/委比失真，08-05 达实 12.66% 案例）
        yesterday_close = _get_pre_close(stock, context) or yesterday_data['close'][0]
        yesterday_vol = yesterday_data['volume'][0]
        high_limit = yesterday_data['high_limit'][0]
        auction_turnover = final_vol / yesterday_vol if yesterday_vol > 0 else 0
        auction_chg_pct = (final_price - yesterday_close) / yesterday_close * 100 if yesterday_close > 0 else 0
        hist_vol = attribute_history(stock, 5, '1d', ['volume'], skip_paused=True)
        avg_5d_vol = hist_vol['volume'].mean() if not hist_vol.empty else yesterday_vol
        auction_vol_ratio = final_vol / (avg_5d_vol / 240) if avg_5d_vol > 0 else 0
        # 委比：由竞价价在【昨收~昨日涨停价】区间位置推算（与聚宽原版一致，实盘/回测统一）
        #   公式 (buy_ratio-0.5)*100：attribute_history 不含当日 → high_limit=昨日涨停价。
        #   语义：分母=昨日未封住的空间——昨日越接近涨停+今日竞价越延续 → 分越高；
        #   昨日涨停股（昨收=昨日涨停价）→ high_limit>yesterday_close 为 False → 区间推算失效
        #   【2026-08-10 用户定】昨日涨停 → 委比维度改按竞价涨幅分档：
        #     2%~5%→15分 | 1~2%→10分 | 5~7%→8分 | >7%→−5分 | <1%→3分
        #   消除一进二池（全为昨日涨停）委比维度恒 0 分问题；纯价格推算不依赖五档，
        #   09:25 静默期无盘口也可算，实盘/回测口径统一。
        #   （注：2026-08-05 曾临时改实盘为真实五档委比，应要求回滚，与回测/原版口径统一）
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
        if high_limit > yesterday_close:
            # 原版：竞价价在【昨收~昨日涨停价】区间相对位置（昨日未封板股）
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
        else:
            # 【2026-08-10 用户定】昨日涨停股：区间推算失效 → 委比维度按竞价涨幅分档
            details['weibi_auction_mode'] = True
            if 2 <= auction_chg_pct <= 5:
                score += 15
                details['weibi_score'] = 15
                details['weibi_level'] = '强势(涨幅2%-5%)'
            elif 1 <= auction_chg_pct < 2:
                score += 10
                details['weibi_score'] = 10
                details['weibi_level'] = '良好(涨幅1-2%)'
            elif 5 < auction_chg_pct <= 7:
                score += 8
                details['weibi_score'] = 8
                details['weibi_level'] = '略高(涨幅5-7%)'
            elif auction_chg_pct > 7:
                score -= 5
                details['weibi_score'] = -5
                details['weibi_level'] = '过高(涨幅>7%)'
            else:
                score += 3
                details['weibi_score'] = 3
                details['weibi_level'] = '偏低(涨幅<1%)'
        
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

# ============================================================================
# get_today_volume：获取当日成交量（增强因子用）
#   返回: 今日累计成交量（股）
# ============================================================================
def _cached_hist(stock, current_dt, freq, fields=None):
    """【性能优化】盘中行情缓存：同一分钟复用（全字段版）。
    1d 固定取 [close, volume, high_limit, money]（6根，含当日，昨日=iloc[-2]）
    1m 固定取 [close, volume, money, high, low]（240根，**不做当日过滤**）——
    供量能函数 + 评分函数（昨收/攻击质量/攻击波/日内强度/风险因子）共用，
    每股每分钟从 14 次调用降到 5-6 次（PT 限流风险）。
    缓存随分钟 key 失效（盘中每分钟数据更新）。
    【语义对齐】1m 保持"最近 N 根"原始语义（跨日混入昨日尾盘）——
    与聚宽原版 get_price(count=N) 行为一致；仅 analyze_attack_quality 盘中分支
    与 calculate_intraday_strength（原版 start_date=当天过滤）自行按当日过滤。"""
    try:
        key = current_dt.strftime('%Y%m%d%H%M')
    except Exception:
        key = dt.datetime.now().strftime('%Y%m%d%H%M')
    cache = getattr(g, '_hist_cache', None)
    if cache is None or cache.get('key') != key:
        cache = {'key': key, '1d': {}, '1m': {}}
        g._hist_cache = cache
    if stock not in cache[freq]:
        if freq == '1d':
            count, fields_ = 6, ['close', 'volume', 'high_limit', 'money']
        else:
            count, fields_ = 240, ['close', 'volume', 'money', 'high', 'low']
        try:
            if freq == '1d':
                # 【修复 2026-08-05】1d 必须不复权：昨收/涨停价是相对实时价(不复权)的
                # 基准，前复权在除权除息日会把历史价调低 → 涨幅虚高（实盘出现 10% 涨停板
                # 涨幅 11.5%/12.7%）。复权只用于技术指标序列（1m 前复权=当日不复权，不受影响）。
                df = get_price(stock, end_date=current_dt, frequency='1d',
                               fields=fields_, count=count, fq=None)
            else:
                df = get_price(stock, end_date=current_dt, frequency='1m',
                               fields=fields_, count=count, fq='pre')
            cache[freq][stock] = df if df is not None else None
        except Exception:
            cache[freq][stock] = None
    return cache[freq][stock]

def _get_pre_close(stock, context):
    """昨收基准价。
    【双翼凌霄方案 2026-08-06】优先取交易所 preclose 字段（除权除息日已按除权因子
    调整的基准价，涨幅永不虚高）：
      实盘 → get_snapshot.preclose_px（走 get_current_data 分钟级共享缓存，零额外调用）
      回测 → get_history(1,'1d',['preclose'],include=True) 当日 bar
    回退：1d 缓存 iloc[-2]（昨日不复权 close）→ attribute_history。
    【背景】原用历史 close 当昨收：除权日不复权虚高 → 首板兜底 7% 通道误触发
    （实盘股票从未到 7%）；前复权同样虚高（08-05 达实 12.66% 案例）。"""
    stock = str(stock)
    # 1. 交易所 preclose（首选，除权日自动正确）
    try:
        if _is_trade_env():
            pc = get_current_data()[stock].pre_close
            if pc > 0:
                return pc
        else:
            hist = get_history(1, frequency='1d', field=['preclose'],
                               security_list=[stock], fq=None, include=True)
            if hist is not None and not getattr(hist, 'empty', True) and 'preclose' in hist.columns:
                pc = float(hist['preclose'].iloc[-1])
                if pc > 0:
                    return pc
    except Exception:
        pass
    # 2. 回退：1d 缓存（含当日 → 昨日 = iloc[-2]，不复权）
    try:
        df = _cached_hist(stock, get_current_dt(context), '1d')
        if df is not None and len(df) >= 2:
            pc = float(df['close'].iloc[-2])
            if pc > 0:
                return pc
    except Exception:
        pass
    # 3. 回退：attribute_history（昨日）
    try:
        hist = attribute_history(stock, 1, '1d', ['close'], skip_paused=True)
        if len(hist) > 0:
            return float(hist['close'][0])
    except Exception:
        pass
    return 0

def _get_yesterday_hist(stock, context):
    """昨日（close/volume/high_limit/money）：从 1d 缓存取 iloc[-2]，失败返回 None。
    【优化】替代 analyze_attack_quality 里的 attribute_history(1,'1d',多字段)"""
    try:
        df = _cached_hist(stock, get_current_dt(context), '1d')
        if df is not None and len(df) >= 2:
            row = df.iloc[-2]
            return {'close': float(row['close']), 'volume': float(row['volume']),
                    'high_limit': float(row['high_limit']), 'money': float(row['money'])}
    except Exception:
        pass
    return None

def get_today_volume(stock, current_dt):
    try:
        df = _cached_hist(stock, current_dt, '1d', ['volume'])
        if df is not None and not df.empty:
            return float(df['volume'].iloc[-1])
    except:
        pass
    return 0

# ============================================================================
# get_avg_volume：获取 N 日均量（不含当日）
#   取 count=days+1 根日K，去掉最后一根（当日），求前 N 日均量。
#   返回: 前 N 日平均成交量（股），失败返回 0
#   用途: 量比因子 = 今日量 / 5日均量 的分母
# ============================================================================
def get_avg_volume(stock, days, current_dt):
    try:
        df = _cached_hist(stock, current_dt, '1d', ['volume'])
        if df is not None and len(df) > 1:
            # 与原版 count=days+1 → iloc[:-1] 语义一致：不含当日的前 days 根
            return float(df['volume'].iloc[-days-1:-1].mean())
    except:
        pass
    return 0

# ============================================================================
# get_current_minute_volume：获取当前分钟成交量（最新一根1mK线的量）
#   返回: 最近一分钟成交量（股）
#   用途: 成交量放大倍数因子的分子
# ============================================================================
def get_current_minute_volume(stock, current_dt):
    try:
        df = _cached_hist(stock, current_dt, '1m', ['volume'])
        if df is not None and not df.empty:
            return float(df['volume'].iloc[-1])
    except:
        pass
    return 0

# ============================================================================
# get_avg_minute_volume：获取近 N 分钟均量（不含当前分钟）
#   取 count=minutes+1 根1mK线，去掉最后一根，求前 N 分钟均量。
#   返回: 近 N 分钟平均每分钟成交量（股）
#   用途: 成交量放大倍数因子的分母（当前分钟量/30分钟均量），
#         以及上涨/下跌无量因子的分钟量比
# ============================================================================
def get_avg_minute_volume(stock, minutes, current_dt):
    try:
        df = _cached_hist(stock, current_dt, '1m', ['volume'])
        if df is not None and len(df) > 1:
            # 与原版 count=minutes+1 → iloc[:-1] 语义一致：不含当前分钟的前 minutes 根
            return float(df['volume'].iloc[-minutes-1:-1].mean())
    except:
        pass
    return 0

# ============================================================================
# calculate_avg_line_support：分时均价线支撑（增强因子维度，0~10分）
#   核心思想：分时均价线（当日成交总额/总成交量）是当日多空成本线。
#   现价站在均价线上方 = 当日买入的人都在赚钱 = 买盘占优；
#   跌破均价线 = 当日买入的人全被套 = 抛压沉重。
#   计算: 用当日全部 1m K线的 量×价 累计估算均价，
#         返回 (现价-均价)/均价 的偏离比例。
#   参数: stock - 代码 | current_price - 现价 | current_dt - 当前时间
#   返回: 相对均价线的偏离比例（>0 表示在均价线上方）
# ============================================================================
def calculate_avg_line_support(stock, current_price, current_dt):
    try:
        df = _cached_hist(stock, current_dt, '1m', ['close', 'volume'])
        if df is not None and len(df) > 0:
            total_amount = (df['close'] * df['volume']).sum()
            total_volume = df['volume'].sum()
            if total_volume > 0:
                avg_price = total_amount / total_volume
                return (current_price - avg_price) / avg_price
    except:
        pass
    return 0

# ============================================================================
# calculate_active_buy_ratio：主动买入比例估算（增强因子维度，0~10分）
#   用"今日量/5日均量"推算资金活跃度，除以3归一化到[0,1]：
#     今日量比 3 倍以上 → 返回 1.0（顶格，极度活跃）
#     今日量比 1.5 倍   → 返回 0.5
#   参数: stock - 代码 | current_dt - 当前时间
#   返回: 0~1 的活跃度比例（越大=资金越活跃）
#   注意: 这是量比的近似替代，非真实大单统计（无L2时的降级方案）
# ============================================================================
def calculate_active_buy_ratio(stock, current_dt):
    try:
        # 【优化】原此处有 get_price 1m 取 money 但变量未使用（纯浪费调用），已删除
        today_vol = get_today_volume(stock, current_dt)
        avg_vol_5d = get_avg_volume(stock, 5, current_dt)
        if avg_vol_5d > 0:
            return min(today_vol / avg_vol_5d / 3, 1)
    except:
        pass
    return 0

# ============================================================================
# get_limit_price：估算涨停价（主板 10% 规则）
#   涨停价 = 昨收 × 1.1（主板规则，忽略精确到分的四舍五入）
#   参数: stock - 代码
#   返回: 估算涨停价，失败返回 0
#   用途: 增强因子"涨停距离"维度（现价距涨停还有多少空间）
#   注意: 只是估算（未处理 ST 5%、科创/创业 20%——但那些已被过滤，
#         主板 10% 规则下 ×1.1 够用）
# ============================================================================
def get_limit_price(stock, current_dt=None):
    """估算涨停价（主板 10% 规则）。【优化】传入 current_dt 时走 1d 缓存
    （昨日 close = 缓存 iloc[-2]，与原 attribute_history 语义一致），失败兜底原实现"""
    try:
        if current_dt is not None:
            df = _cached_hist(stock, current_dt, '1d')
            if df is not None and len(df) >= 2:
                prev_close = float(df['close'].iloc[-2])
                if prev_close > 0:
                    return prev_close * 1.1
        # 【修复 2026-08-05】涨停价基准必须不复权（与实时价口径一致），
        # 前复权在除权日会低估昨收 → 涨停价估算偏低
        hist = attribute_history(stock, 1, '1d', ['close'], fq=None)
        if len(hist) > 0:
            prev_close = hist['close'].iloc[-1]
            return prev_close * 1.1
    except:
        pass
    return 0

# ============================================================================
# calculate_sector_strength：板块强度（增强因子维度，0~10分）
#   核心思想：个股强不强，先看它所在的板块整体强不强。
#   板块普涨时个股打板成功率远高于孤军奋战（"板块效应"）。
#   计算:
#     1. get_industry 取股票所属行业（HY板块）
#     2. get_industry_stocks 取行业成分股
#     3. 遍历前 20 只成分股，计算各自的当日涨跌幅
#     4. 求平均 = 板块平均涨跌幅
#   参数: stock - 代码 | current_dt - 当前时间
#   返回: 板块平均涨跌幅（>1% 板块强势，<0 板块弱势）
#   注意: 只在成分股<20只时全取，>20只取前20（性能优化）
# ============================================================================
def calculate_sector_strength(stock, current_dt):
    try:
        industries = get_industry(stock, date=current_dt)
        if industries and len(industries) > 0:
            industry_code = list(industries.keys())[0]
            stocks_in_industry = get_industry_stocks(industry_code, date=current_dt)
            if len(stocks_in_industry) > 0:
                target = [str(s) for s in stocks_in_industry[:20]]
                # 【性能优化】批量一次取 20 只成分股 2 根日线（原版逐只 get_price
                # = 40 次调用/股/分钟，批量=1 次）。逻辑不变：成分股平均涨跌幅。
                # 【修复 2026-08-05】涨跌幅必须用不复权价（前复权跨除权日会扭曲涨跌幅）
                prices = get_price(target, end_date=current_dt, frequency='1d',
                                   fields=['close'], count=2, fq=None)
                if prices is not None and not prices.empty and 'code' in prices.columns:
                    total_pct = 0
                    count = 0
                    for s in target:
                        try:
                            sub = prices[prices['code'] == to_ptrade_code(s)]
                            if len(sub) >= 2:
                                prev_close = sub['close'].iloc[-2]
                                curr_close = sub['close'].iloc[-1]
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

# ============================================================================
# calculate_factors_enhanced：盘中增强因子计算（7个维度，满分100分）
#   在五维评分（220分）之外，用更细的盘中量价数据做二次验证，
#   判断上涨是"真突破"还是"假拉升"。与 evaluate_stock_enhanced 配对使用。
#   七个维度:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① rise_speed      涨速 (25分) 最近2根1mK线涨幅               │
#   │ ② volume_ratio    量比 (25分) 今日量/5日均量                 │
#   │ ③ volume_amplify  量放大 (20分) 当前分钟量/30分钟均量        │
#   │ ④ avg_line_support 均价支撑 (10分) 现价相对分时均价线位置     │
#   │ ⑤ big_order_ratio 大单比例 (10分) 量比法估算资金活跃度       │
#   │ ⑥ gap_to_limit    涨停距离 (0分) 距涨停空间（仅参考不评分）   │
#   │ ⑦ sector_strength 板块强度 (10分) 所属行业平均涨跌幅         │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文 | stock - 代码 | current_price - 现价
#   返回: factors 字典（原始值 + details 明细，供 evaluate_stock_enhanced 评分）
#   注意: 任一维度数据获取失败都只置 0，不中断整个计算
# ============================================================================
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
        current_dt = get_current_dt(context)
        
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
        limit_price = get_limit_price(stock, current_dt)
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

# ============================================================================
# evaluate_stock_enhanced：增强因子评分（把原始因子值映射为分数，满分100）
#   评分规则（与 calculate_factors_enhanced 配对）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 涨速 (25)  >1.5%→25 | 1~1.5%→18 | 0.5~1%→10 | <0.5%→0    │
#   │ ② 量比 (25)  >3倍→25 | 2~3倍→20 | 1.5~2倍→10 | <1.5倍→0    │
#   │ ③ 量放大 (20) >5倍→20 | 3~5倍→15 | 2~3倍→8 | <2倍→0        │
#   │ ④ 均价支撑 (10) >1%→10 | 0~1%→5 | <0%→0                    │
#   │ ⑤ 大单比例 (10) >60%→10 | 50~60%→6 | 30~50%→3 | <30%→0     │
#   │ ⑥ 涨停距离 (0)  仅参考，不参与评分                          │
#   │ ⑦ 板块强度 (10) >1%→10 | 0~1%→5 | <0%→0                    │
#   └─────────────────────────────────────────────────────────────┘
#   参数: factors - calculate_factors_enhanced 的返回值
#   返回: (score 0~100, breakdown 各维度得分与等级字典)
#   用途: 五维总分 = 五维220 + 增强100 + 无量±15；兜底买入要求增强>=50
# ============================================================================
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

# ============================================================================
# analyze_attack_quality：攻击质量评分（五维评分第二大维度，满分65分）
#   核心思想：评估"拉升过程"的质量——涨得稳不稳、抛压大不大、
#   有没有大资金参与、尾盘是否还在抢筹。攻击质量高的拉升，
#   后续延续性强；忽上忽下的拉升（大斜率大回撤）容易一日游。
#   四个子维度:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 斜率 (30分) 最近10分钟内每分钟涨幅（拉升速度）             │
#   │    0.8%~1.5%/分钟 → 30分（理想匀速拉升）                     │
#   │    0.5~0.8% → 20分 | 1.5~2.5% → 15分（过快）                │
#   │    >2.5% → 8分（火箭拉升，危险）| <0.5% → 0分（太慢）        │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ② 回撤 (10分) 拉升过程中的最大回撤                           │
#   │    <1.5% → 10分 | 1.5~2.5% → 6分 | 2.5~4% → 3分 | >4% → 0分 │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ③ 大单占比 (20分) 单分钟成交额>100万的分钟量占比             │
#   │    >50% → 20分 | 40~50% → 15分 | 30~40% → 10分              │
#   │    20~30% → 5分 | <20% → 0分                                │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ④ 尾盘量能 (5分) 最后5分钟成交量占全天比例                   │
#   │    >20% → 5分 | 15~20% → 3分 | 10~15% → 2分 | <10% → 0分    │
#   └─────────────────────────────────────────────────────────────┘
#   参数:
#     stock         - 代码
#     context       - 上下文
#     use_yesterday - True=评估昨日全天分钟线（首板选股用，评估昨日首板质量）
#                     False=评估今日盘中至今（盘中监控用）
#   返回: (score 0~65, details 明细字典)
#   注意: 昨日模式还额外用涨停时段模拟封流比，封单厚时+3分
# ============================================================================
def analyze_attack_quality(stock, context, use_yesterday=False):
    """
    【P0修复版】计算今日盘中或昨日攻击质量（满分65分）- 斜率30+回撤10+大单20+尾盘5
    【关键修复】use_yesterday=True时真正获取昨日09:30-15:00分钟线，修复SB选股时昨日攻击质量恒为0的bug
    """
    try:
        stock = str(stock)
        if use_yesterday:
            # 【P0修复】真正获取昨日分钟线
            yesterday_str = str(get_previous_date(context))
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
            # 【优化】从分钟缓存取数后按当日过滤（原版 start_date=当天09:30 语义一致）
            min_data = _cached_hist(stock, get_current_dt(context), '1m')
            if min_data is not None and len(min_data) > 0:
                try:
                    today = get_current_dt(context).date()
                    min_data = min_data[min_data.index.date == today]
                except Exception:
                    pass
            hist_day = _get_yesterday_hist(stock, context)
            if hist_day is None:
                return 0, {'error': '无昨日数据'}
            total_volume = hist_day['volume']
            total_money = hist_day['money']
            high_limit = hist_day['high_limit']
            is_yesterday = False

        if min_data is None or len(min_data) < 3:
            return 0, {'error': '分钟数据不足', 'score': 0}

        yh = _get_yesterday_hist(stock, context)
        yesterday_vol = yh['volume'] if yh else 0
        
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

# ============================================================================
# analyze_attack_wave：攻击波评分（五维评分维度，满分20分）
#   核心思想：强势拉升不是平滑上涨，而是一波一波"攻击"推进——
#   每波攻击 = 价格上涨 + 成交量放大（量价齐升的分钟）。
#   连续攻击波越多，说明买方力量持续性强，不是单根大阳线的脉冲。
#   判定规则（逐分钟扫描）:
#   - 单分钟涨幅 > 0.15% 且 量比 > 1.3（放量上涨）→ 计为一次攻击
#   - 连续攻击时递增计分（第1次1分、第2次2分、第3次3分，封顶3分/次）
#   - 出现下跌分钟（跌幅>0.1%）→ 攻击波中断，连续计数重置
#   - 总分上限 20 分
#   附带输出:
#     large_ratio - 最近3分钟均价相对开盘价的偏离度放大值（0~1），
#                   用作"大单占比"维度（int(large_ratio*10)，满分10）
#   参数: stock - 代码 | context - 上下文 | window_minutes - 扫描窗口（默认5分钟）
#   返回: (final_score 0~20, large_ratio 0~1, details 明细字典)
# ============================================================================
def analyze_attack_wave(stock, context, window_minutes=5):
    """计算攻击波得分（0-20分）- 详细拆解版"""
    try:
        stock = str(stock)
        # 【优化】从分钟缓存取最近 window+3 根（原 count=window+3 语义一致，跨日混入）
        mh = _cached_hist(stock, get_current_dt(context), '1m')
        min_data = mh.iloc[-(window_minutes + 3):] if mh is not None and len(mh) > 0 else mh
        if min_data is None or len(min_data) < 3:  # 【修改】从5放宽到3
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

# ============================================================================
# calculate_intraday_strength：日内强度（五维评分维度，满分35分）
#   核心思想：价格在当日高低点区间中的相对位置，反映多头掌控力。
#   位置越接近当日最高点，说明买方全程压制卖方，强度越高。
#   计算:
#     strength = (现价 - 当日最低) / (当日最高 - 当日最低) × 35
#   - 现价=当日最低 → 0分（全天最弱）
#   - 现价=当日最高 → 35分（全天最强，接近封板位置）
#   - 结果限制在 [0, 35]
#   【P0修复】数据不足3根分钟线时，用已有的少量数据算真实强度，
#   而不是固定返回中值 17.5（修复前 SB 选股时强度恒为17.5的失真）。
#   参数: stock - 代码 | context - 上下文
#   返回: (strength 0~35, 0, details 明细字典)
# ============================================================================
def calculate_intraday_strength(stock, context):
    """计算日内强度（满分35分）- 详细拆解版"""
    try:
        stock = str(stock)
        # 【优化】从分钟缓存取数后按当日过滤（原版 start_date=当天 语义一致）
        min_data = _cached_hist(stock, get_current_dt(context), '1m')
        if min_data is not None and len(min_data) > 0:
            try:
                today = get_current_dt(context).date()
                min_data = min_data[min_data.index.date == today]
            except Exception:
                pass
        if min_data is None or len(min_data) < 3:
            # 【P0修复】数据不足时基于已有数据计算真实强度，而非固定中值17.5
            if min_data is not None and len(min_data) > 0:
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
            # 【修复 2026-08-05】09:30 首分钟 1m bar 未生成 → 完全无数据时
            # 用快照开盘价兜底（高=低=当=开盘价 → 位50%中性），替代固定17.5+全0显示
            try:
                snap_open = get_current_data()[stock].day_open
            except Exception:
                snap_open = 0
            if snap_open > 0:
                details = {
                    'day_high': snap_open, 'day_low': snap_open, 'current': snap_open,
                    'range': 0, 'position_in_range': 50.0, 'score': 17.5,
                    'interpretation': '首分钟无1m数据，以开盘价中性兜底(50%)'
                }
                return 17.5, 0, details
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
        min_data = get_price(stock, end_date=get_current_dt(context), frequency='1m',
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

# ============================================================================
# check_3d_buy_signal：首板模式买入信号检查（综合320分制，决策核心）
#   这是首板模块每只监控股每分钟都要跑一遍的总闸门，
#   汇总全部维度分数并判断是否触发买入。
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 分数构成:                                                    │
#   │   五维 220分 = 竞价90 + 攻击质量65 + 攻击波20                │
#   │               + 日内强度35 + 大单10                          │
#   │   增强因子 100分（盘中量价二次验证）                          │
#   │   无量减分 0~-15分（上涨无量风控）                            │
#   │   综合总分 320分                                             │
#   ├─────────────────────────────────────────────────────────────┤
#   │ 触发通道（任意一条命中即买，按优先级）:                       │
#   │   ① 早盘极速通道 09:30-09:35:                                │
#   │      竞价>=70 + 涨幅>=5% + rise_risk<15（免分钟线）           │
#   │   ② 早市低门槛通道 09:30-10:00:                              │
#   │      五维>=90 + 涨幅>=7% + 委比>=60% + rise_risk<15           │
#   │   ③ 主条件: 五维>=130 + 涨幅>=5%                              │
#   │   ④ 兜底: 总分>=170 + 涨幅>=5%                                │
#   └─────────────────────────────────────────────────────────────┘
#   【v2核心修改】所有涨幅统一基于昨日收盘价 pre_close 计算
#   （聚宽原版曾用开盘价，导致竞价高开股涨幅虚高）
#   参数: stock - 代码 | context - 上下文
#   返回: (should_buy 是否买入, total_score 总分, signals 明细字典)
#   注意: 只输出详细拆解日志到控制台（触发时），避免日志淹没
# ============================================================================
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
        minute = get_current_dt(context).minute
        hour = get_current_dt(context).hour

        current_data = get_current_data()
        current_price = current_data[stock].last_price
        day_open = current_data[stock].day_open
        
        # 【v2修改】涨幅基于昨日收盘价pre_close计算
        pre_close = _get_pre_close(stock, context) or day_open
        current_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
        
        detailed_log.append(f"=== 首板评分详细拆解 [{stock}] {get_current_dt(context).strftime('%H:%M:%S')} ===")
        detailed_log.append(f"当前价格: {current_price:.2f}, 昨收: {pre_close:.2f}, 涨幅(基于昨收): {current_pct:.2f}%")
        
        # 维度1: 竞价评分 (90分制，含jd_factor_v2)
        if hasattr(g, 'sb_auction_scores') and stock in g.sb_auction_scores:
            auction_score, auction_details = g.sb_auction_scores[stock]
        else:
            auction_score, auction_details = 0, {'error': '无竞价缓存'}
        signals['auction_score'] = auction_score
        signals['auction_details'] = auction_details or {}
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
            if auction_details.get('weibi_auction_mode'):
                detailed_log.append(f"  │   昨日涨停→按竞价涨幅分档, 竞价涨幅: {auction_details.get('auction_chg_pct', 0):.2f}%")
            else:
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
            weibi_value, weibi_source, _ = get_weibi_value(stock, context)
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

# ============================================================================
# check_yje_5d_buy_signal：一进二模式买入信号检查（综合320分制）
#   与 check_3d_buy_signal（首板）同一套 320 分体系，
#   但针对"昨天已涨停今天做二板"的场景微调了通道逻辑。
#   触发通道（任意一条命中即买）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 早盘极速通道 09:30-09:35:                                  │
#   │    竞价>=70 + 涨幅>=5% + rise_risk<15（免分钟线）             │
#   │ ② 早市低门槛通道 09:30-10:00:                                │
#   │    五维>=90 + 涨幅>=7% + 委比>=60%                           │
#   │    ★ rise_risk 强势豁免: 五维>=150 或 总分>=220 或 竞价>=80  │
#   │      时即使 rise_risk>=15 也放行（真强势不误杀）              │
#   │ ③ 主条件: 五维>=130 + 涨幅>=5%                                │
#   │ ④ 兜底: 总分>=170 + 涨幅>=5%                                  │
#   └─────────────────────────────────────────────────────────────┘
#   额外通道（在 check_weibi_signal 中）: 委比>=80 直接买入
#   参数: stock - 代码 | context - 上下文
#   返回: (should_buy, total_score, signals 明细字典)
#   注意: 与首板差异在 rise_risk 豁免逻辑（一进二标的更强，
#         不能因为诱多指标一票否决真强势股）
# ============================================================================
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
        hour = get_current_dt(context).hour
        minute = get_current_dt(context).minute
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        day_open = current_data[stock].day_open
        
        # 【v2修改】涨幅基于昨日收盘价pre_close计算
        pre_close = _get_pre_close(stock, context) or day_open
        current_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0

        # 维度1: 竞价评分
        if hasattr(g, 'yje_auction_scores') and stock in g.yje_auction_scores:
            auction_score, auction_detail = g.yje_auction_scores[stock]
        else:
            auction_score, auction_detail = 0, {}
        signals['auction_score'] = auction_score
        signals['auction_details'] = auction_detail or {}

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
            weibi_value, weibi_source, _ = get_weibi_value(stock, context)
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

# ============================================================================
# find_first_limit_for_zrzq：查找"符合条件的首板"（ZRZQ模式核心）
#   主动弱转强（ZRZQ）要找的是: 首板涨停后 2-8 天平台整理的股票，
#   在整理末期埋伏，等待第二波拉升。
#   这里从最近 15 个交易日倒序寻找"合格的首板日"，要求:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 该日收盘封住涨停（close >= high_limit*0.998）              │
#   │ ② 不是一字板（open < high_limit*0.995，换手涨停才有洗盘）    │
#   │ ③ 前一日未涨停（排除连板股，只要"首板"）                     │
#   │ ④ 首板后已整理 2~8 天（consolidation_days，太短没洗透，      │
#   │    太长人气散）                                              │
#   │ ⑤ 最新一日未涨停（排除当天又涨停的，没机会买）               │
#   └─────────────────────────────────────────────────────────────┘
#   参数: stock - 代码 | date_str - 交易日
#   返回: (first_limit_date 首板日期, first_limit_price 首板收盘价,
#          first_limit_volume 首板成交量, first_limit_money 首板成交额)
#         找不到返回 (None, None, None, None)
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

# ============================================================================
# is_platform_consolidation：平台整理形态判断（ZRZQ核心条件）
#   首板后的 2-8 天里，价格必须在首板价附近横盘震荡（"平台整理"），
#   既不能深跌（跌破首板价15%说明首板被完全证伪），
#   也不能大涨（突破首板价10%说明已启动，错过埋伏点）。
#   判定条件（全部满足才算平台）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 整理期最低价 >= 首板价 × 0.85（回撤不超15%）               │
#   │ ② 整理期最高价 <= 首板价 × 1.10（未突破首板高点）            │
#   │ ③ 整理期振幅 <= 首板价 × 15%（振幅过大=分歧严重，非整理）    │
#   └─────────────────────────────────────────────────────────────┘
#   参数:
#     stock            - 代码
#     first_limit_date - 首板日期
#     current_date     - 当前日期
#     first_limit_price- 首板收盘价（整理区间基准）
#   返回: (is_platform 是否平台整理, days 整理天数)
# ============================================================================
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
        current_date = get_current_dt(context).date()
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

# ============================================================================
# check_rzq_5d_buy_signal：弱转强模式买入信号检查（综合320分制）
#   与首板/一进二同一套 320 分体系，但门槛整体下调——
#   弱转强标的昨天是"炸板股"（冲板失败），本身强度弱于首板/一进二，
#   用更低的分数门槛捕捉"转强"的早期信号。
#   触发通道（任意一条命中即买）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 早盘极速通道 09:30-09:35:                                  │
#   │    竞价>=70 + 涨幅>=3%（门槛比首板低）+ rise_risk<15          │
#   │ ② 早市低门槛通道 09:30-10:00:                                │
#   │    五维>=90 + 涨幅>=7% + 委比>=60% + rise_risk<15             │
#   │ ③ 主条件: 五维>=100 + 涨幅>=3%（比首板的130/5%低）            │
#   │ ④ 兜底: 总分>=130 + 涨幅>=3%                                  │
#   └─────────────────────────────────────────────────────────────┘
#   参数: stock - 代码 | context - 上下文
#   返回: (should_buy, total_score, signals 明细字典)
#   注意: 弱转强没有 rise_risk 强势豁免（炸板修复股优先防守，
#         不让诱多风险误判放行）
# ============================================================================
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
        hour = get_current_dt(context).hour
        minute = get_current_dt(context).minute
        current_data = get_current_data()
        current_price = current_data[stock].last_price
        day_open = current_data[stock].day_open
        
        # 【v2修改】涨幅基于昨日收盘价pre_close计算
        pre_close = _get_pre_close(stock, context) or day_open
        current_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0

        # 维度1: 竞价评分
        if hasattr(g, 'rzq_auction_scores') and stock in g.rzq_auction_scores:
            auction_score, auction_detail = g.rzq_auction_scores[stock]
        else:
            auction_score, auction_detail = 0, {}
        signals['auction_score'] = auction_score
        signals['auction_details'] = auction_detail or {}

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
            weibi_value, weibi_source, _ = get_weibi_value(stock, context)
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

# ============================================================================
# check_sb_history_condition：首板历史洁净度检查
#   核心思想：首板 = "第一次"涨停。如果近 10 日已经涨停过，
#   今天再涨就是二板/三板，不属于首板模式范畴。
#   判定: 近 10 个交易日中任意一天收盘封住涨停（close>=high_limit*0.998）
#         → 该股不是"首板"，剔除。
#   参数: stock - 代码 | date_str - 交易日
#   返回: True=近10日无涨停（合格首板候选）/ False=近期涨停过（剔除）
# ============================================================================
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

# ============================================================================
# get_sb_candidate_pool：首板候选池构建（13 道技术过滤 + 评分门槛）
#   从全市场（已过滤创业板）筛选"明天可能首板"的候选股。
#   过滤链（每道不过就计入 rejected 统计并跳过）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 近10日无涨停（check_sb_history_condition，首板定义）        │
#   │ ② 昨日涨幅 2%~9%（太低不活跃，太高已涨停）                   │
#   │ ③ 昨日振幅 > 2%（有波动才有机会）                            │
#   │ ④ 昨日量比 > 1.5（放量）                                     │
#   │ ⑤ 收盘价 >= MA5×0.98（不破5日线，趋势健康）                  │
#   │ ⑥ 近4日中至少2天量比>1.3（持续放量）                         │
#   │ ⑦ MA20 斜率 >= 0（中期趋势不向下）                           │
#   │ ⑧ 5日均量 > 10日均量（量能递增）                             │
#   │ ⑨ 总市值 >= 50亿（太小易被操纵）                             │
#   │ ⑩ PE > 0（剔除亏损股）                                       │
#   │ ⑪ 60日均成交额 >= 1亿（流动性充足）                          │
#   │ ⑫ 流通市值 50~1500亿（打板舒适区）                           │
#   │ ⑬ 昨日综合评分 > 20（涨幅/量比/实体/均线位置 + 昨日攻击质量）│
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文 | initial_list - 全市场股票 | date_str - 交易日
#   返回: 通过全部过滤的首板候选股列表
#   注意: rejected 字典统计每道过滤的剔除数量，用于日志诊断
# ============================================================================
def get_sb_candidate_pool(context, initial_list, date_str):
    """首板候选池构建（13 道技术过滤 + 评分门槛）。
    【性能优化 2026-08-05】全市场逐只 get_price → 分块批量取数 + 本地过滤：
      原来 ~2000 只 × 5-6 次 API ≈ 8000+ 次调用（8-16 分钟，PT 限速瓶颈），
      改后 ① 全市场日线批量（每批300只×11根）② 技术过滤幸存者市值/60日均额批量
      ③ 攻击质量仅对最终候选逐只（几十只）≈ 100-150 次调用（20-30 秒）。
    过滤条件、顺序、评分公式与原版逐只实现一字未改。"""
    log.info("========== 首板候选池构建 ==========")
    _t0 = dt.datetime.now()

    initial_list = [s for s in initial_list if not str(s).startswith(('300', '301', '302'))]
    log.info(f"【首板-过滤创业板】剩余{len(initial_list)}只股票")

    candidates = []
    rejected = {'history_hl': 0, 'market_cap': 0, 'market_cap_total': 0, 'pe_invalid': 0,
                'avg_money_60d_low': 0, 'data_insufficient_60d': 0, 'price_change': 0,
                'amplitude': 0, 'volume_ratio': 0, 'ma_fail': 0, 'data_error': 0,
                'volume_ratio_5d': 0, 'ma20_slope': 0, 'vol_ma5_10': 0, 'net_buy': 0,
                'ma5_slope': 0, 'vol_ma5_slope': 0, 'yesterday_score_low': 0}

    # ── ① 分块批量取全市场 11 根日线（原逐只 get_price count=10 + check_sb_history_condition）──
    fields10 = ['close', 'open', 'high', 'low', 'volume', 'money', 'high_limit']
    hist_map = {}
    codes_list = [str(s) for s in initial_list]
    batch_size = 200  # 200只×11根=2200行，防平台单次返回行数限制
    for i in range(0, len(codes_list), batch_size):
        batch = codes_list[i:i + batch_size]
        try:
            df = get_price(batch, end_date=date_str, frequency='daily',
                           fields=fields10, count=11, skip_paused=True)
            if df is not None and not df.empty and 'code' in df.columns:
                for code, grp in df.groupby('code'):
                    grp = grp.sort_index()
                    if len(grp) >= 5:
                        hist_map[str(code)] = grp
        except Exception as e:
            log.warning(f"【首板-批量日线】批次失败({i // batch_size + 1}): {e}")
    log.info(f"【首板-批量日线】{len(codes_list)}只分{(len(codes_list) + batch_size - 1) // batch_size}批，有效{len(hist_map)}只 | "
             f"耗时{(dt.datetime.now() - _t0).total_seconds():.1f}秒")

    # ── ② 技术过滤（①~⑧，全部基于本地 hist）──
    survivors = []  # (stock, hist, last_close, yesterday_chg, yesterday_high, yesterday_low, vol_ratio)
    for stock in initial_list:
        try:
            stock = str(stock)
            hist = hist_map.get(stock)
            if hist is None or len(hist) < 5:
                rejected['data_error'] += 1
                continue
            # ① 近10日无涨停（原 check_sb_history_condition 内联：count=10 → iloc[-10:]）
            hl_count = (hist['close'].iloc[-10:] >= hist['high_limit'].iloc[-10:] * 0.998).sum()
            if hl_count > 0:
                rejected['history_hl'] += 1
                continue
            # ② 昨日涨幅 2~9%
            last_close = hist['close'].iloc[-1]
            prev_close = hist['close'].iloc[-2] if len(hist) >= 2 else last_close
            yesterday_chg = (last_close - prev_close) / prev_close * 100 if prev_close > 0 else 0
            if yesterday_chg < 2.0 or yesterday_chg > 9.0:
                rejected['price_change'] += 1
                continue
            # ③ 昨日振幅 > 2%
            yesterday_high = hist['high'].iloc[-1]
            yesterday_low = hist['low'].iloc[-1]
            amplitude = (yesterday_high - yesterday_low) / prev_close * 100 if prev_close > 0 else 0
            if amplitude <= 2.0:
                rejected['amplitude'] += 1
                continue
            # ④ 昨日量比 > 1.5
            vol_yesterday = hist['volume'].iloc[-1]
            vol_ma5 = hist['volume'].iloc[-6:-1].mean() if len(hist) >= 6 else hist['volume'].mean()
            vol_ratio = vol_yesterday / vol_ma5 if vol_ma5 > 0 else 0
            if vol_ratio <= 1.5:
                rejected['volume_ratio'] += 1
                continue
            # ⑤ 不破 MA5
            if len(hist) >= 5:
                ma5 = hist['close'].iloc[-5:].mean()
                if last_close < ma5 * 0.98:
                    rejected['ma_fail'] += 1
                    continue
            # ⑥ 近4日中至少2天量比>1.3
            if len(hist) >= 4:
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
            # ⑦ MA20 斜率 >= 0（原 len(hist)>=20 恒不执行，保留同条件）
            if len(hist) >= 20:
                ma20_today = hist['close'].iloc[-20:].mean()
                ma20_yesterday = hist['close'].iloc[-21:-1].mean() if len(hist) >= 21 else ma20_today
                ma20_slope = (ma20_today - ma20_yesterday) / ma20_yesterday if ma20_yesterday > 0 else 0
                if ma20_slope < 0:
                    rejected['ma20_slope'] += 1
                    continue
            # ⑧ 5日均量 > 10日均量
            if len(hist) >= 10:
                vol_ma5_line = hist['volume'].iloc[-5:].mean()
                vol_ma10_line = hist['volume'].iloc[-10:].mean()
                if vol_ma5_line <= vol_ma10_line:
                    rejected['vol_ma5_10'] += 1
                    continue
            survivors.append((stock, hist, last_close, yesterday_chg, yesterday_high, yesterday_low, vol_ratio))
        except Exception as e:
            rejected['data_error'] += 1
            continue
    log.info(f"【首板-技术过滤】{len(codes_list)}只 -> {len(survivors)}只 | "
             f"耗时{(dt.datetime.now() - _t0).total_seconds():.1f}秒")

    # ── ③ 幸存者批量：市值/PE（get_valuation 批量）+ 60日均额（分块批量）──
    val_map = {}
    money60_map = {}
    if survivors:
        surv_codes = [s[0] for s in survivors]
        try:
            vdf = get_valuation(surv_codes, start_date=get_previous_date(context),
                                end_date=get_previous_date(context),
                                fields=['market_cap', 'circulating_market_cap', 'pe_ratio'])
            if vdf is not None and not vdf.empty:
                for code in vdf.index:
                    val_map[str(code)] = vdf.loc[code]
        except Exception as e:
            log.warning(f"【首板-批量估值】失败: {e}")
        for i in range(0, len(surv_codes), 80):
            batch = surv_codes[i:i + 80]
            try:
                mdf = get_price(batch, end_date=date_str, frequency='daily',
                                fields=['money'], count=60, skip_paused=True)
                if mdf is not None and not mdf.empty and 'code' in mdf.columns:
                    for code, grp in mdf.groupby('code'):
                        money60_map[str(code)] = grp
            except Exception as e:
                log.warning(f"【首板-批量60日均额】批次失败({i // 80 + 1}): {e}")
        log.info(f"【首板-批量估值/60日均额】幸存{len(surv_codes)}只 -> 估值{len(val_map)}只/60日均额{len(money60_map)}只 | "
                 f"耗时{(dt.datetime.now() - _t0).total_seconds():.1f}秒")

    # ── ④ 逐只：市值/PE/60日均额过滤（⑨~⑫）+ 昨日攻击质量 + 评分（⑬）──
    for stock, hist, last_close, yesterday_chg, yesterday_high, yesterday_low, vol_ratio in survivors:
        try:
            v_row = val_map.get(stock)
            if v_row is None:
                rejected['data_error'] += 1
                continue
            # ⑨ 总市值 >= 50亿
            market_cap = float(v_row['market_cap'])
            if market_cap < 50:
                rejected['market_cap_total'] += 1
                continue
            # ⑩ PE > 0
            pe_ratio = float(v_row['pe_ratio'])
            if pe_ratio <= 0:
                rejected['pe_invalid'] += 1
                continue
            # ⑪ 60日均成交额 >= 1亿
            hist_60d = money60_map.get(stock)
            if hist_60d is None or len(hist_60d) < 60:
                rejected['data_insufficient_60d'] += 1
                continue
            avg_money_60d = hist_60d['money'].mean()
            if avg_money_60d < 1e8:
                rejected['avg_money_60d_low'] += 1
                continue
            # ⑫ 流通市值 50~1500亿
            circ_cap = float(v_row['circulating_market_cap'])
            if circ_cap < 50 or circ_cap > 1500:
                rejected['market_cap'] += 1
                continue

            # 【P0修复】使用真正的analyze_attack_quality计算昨日攻击质量（满分65分）
            try:
                yesterday_attack_quality, _ = analyze_attack_quality(stock, context, use_yesterday=True)
            except:
                yesterday_attack_quality = 0

            # ⑬ 昨日综合评分（涨幅/量比/实体/均线 + 攻击质量），公式与原版一致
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
    log.info(f"【首板-候选池结果】共 {len(candidates)} 只股票进入候选池 | "
             f"耗时{(dt.datetime.now() - _t0).total_seconds():.1f}秒（批量取数版，原逐只版为8-16分钟）")
    log.info(f"【首板-过滤统计】昨日分数<=20: {rejected['yesterday_score_low']}只")
    return [str(s) for s in candidates]

# ============================================================================
# get_sb_stock_list_v2：首板最终选股（4步：候选池→概念过滤→动态上限→排序）
#   从候选池里挑出今日首板监控池（盘中每分钟打分监控的对象）。
#   ┌─────────────────────────────────────────────────────────────┐
#   │ Step1 候选池: get_sb_candidate_pool（13道技术过滤）           │
#   │ Step2 概念过滤（三层降级，避免候选池被概念卡死）:             │
#   │   ① 扩展概念池过滤 → ② 核心概念池过滤 → ③ 保底取评分top20    │
#   │ Step3 监控池上限（情绪周期动态）:                             │
#   │   情绪 main/repair → 上限×2（进攻）                           │
#   │   情绪 freeze      → 保底5只（防守）                          │
#   │   其他             → 默认上限                                 │
#   │ Step4 评分排序: 昨日攻击质量20+min(yq,65) → 降序取前N只       │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文 | initial_list - 全市场 | date_str - 交易日
#         concept_pool - 扩展概念池（热点题材）
#   返回: 首板监控池列表（盘中 check_sb_weibi_signal 逐只打分）
# ============================================================================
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
    current_time = get_current_dt(context).strftime('%H:%M:%S')
    # 确保pending_list即使为空列表也被创建，避免后续报错
    if not g.sb_stock_list:
        log.warning("【买入-首板模式】股票池为空，跳过")
        g.sb_pending_list = []
        g.sb_bought_list = []
        g.sb_weibi_bought = []
        return
    g.sb_auction_scores = {}
    time_now = get_current_dt(context).strftime('%H:%M')
    # 【PTrade兼容】回测 run_daily 可能延迟到09:31执行，不跳过（与get_auction_signal一致）
    if time_now <= '09:30' or not _is_trade_env():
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
    sb_value_per = portfolio_total_value(context) * g.sb_max_ratio / g.sb_buy_max_positions
    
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

# ============================================================================
# check_sb_weibi_signal：首板盘中五维监控（每分钟执行，核心买入循环）
#   对首板监控池每只股票每分钟跑一遍完整评分（check_3d_buy_signal），
#   触发条件即下单买入。附带两个特殊机制:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① rise_risk 二次复活机制（3.5分钟窗口）:                     │
#   │    被 rise_risk 拦截的股票会记录进 sb_blocked_by_rise_risk， │
#   │    之后 3.5 分钟内若风险回落（rise_risk<15）且评分仍达标，   │
#   │    自动复活触发买入（防止诱多指标误杀真突破）                │
#   ├─────────────────────────────────────────────────────────────┤
#   │ ② SB深度复盘日志: 每分钟输出完整维度拆解                     │
#   │    （竞价/攻质/攻波/强度/大单/增强/无量/五维/总分）           │
#   └─────────────────────────────────────────────────────────────┘
#   买入执行:
#   - 单只金额 = 总资产 × 37.5% ÷ 3（sb_max_ratio / sb_buy_max_positions）= 全仓1/8
#   - 买入后记录 g.position_modes='sb'（卖出策略识别用）
#   - 每轮最多买入 4 只（sb_buy_max_positions）
#   参数: context - 上下文
#   返回: None（内部直接下单）
# ============================================================================
def check_sb_weibi_signal(context):
    """首板五维监控（9:30-11:00）- 满分320分制 + 详细拆解日志"""
    time_now = get_current_dt(context)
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
    current_sb_count = sum(1 for s in sim_positions().keys()
                          if g.position_modes.get(str(s)) == 'sb')
    available_slots = g.sb_buy_max_positions - current_sb_count
    if available_slots <= 0:
        return
    sb_value_per = portfolio_total_value(context) * g.sb_max_ratio / g.sb_buy_max_positions
    monitor_list = [s for s in g.sb_pending_list
                    if str(s) not in sim_positions()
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
            pre_close = _get_pre_close(stock, context) or day_open
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
            
            should_buy, total_score, signals = check_3d_buy_signal(stock, context)
            
            # ========== 【新增】拦截后二次复活机制（3.5分钟窗口） ==========
            blocked_info = getattr(g, 'sb_blocked_by_rise_risk', {}).get(stock)
            if not should_buy and blocked_info:
                minutes_since = (get_current_dt(context) - blocked_info['time']).total_seconds() / 60
                if minutes_since <= 3.5:
                    rise_risk_now, _ = calculate_rise_risk(stock, context)
                    five_d_now = signals.get('five_dimension_score', 0)
                    total_now = total_score
                    pct_now = signals.get('current_pct', 0)
                    if rise_risk_now < 15 and (pct_now >= 5.0) and (five_d_now >= 130 or total_now >= 170):
                        should_buy = True
                        signals['trigger'] = f'二次复活-rise_risk回落({rise_risk_now:.0f}<15)'
                        log.info(f"【首板-二次复活】{get_current_dt(context).strftime('%H:%M:%S')} | {stock} | "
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
                            'time': get_current_dt(context),
                            'rise_risk': rise_risk_now,
                            'five_d': five_d,
                            'total': total_s
                        }
                        log.info(f"【首板-拦截记录】{get_current_dt(context).strftime('%H:%M:%S')} | {stock} | "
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
                if portfolio_cash(context) < actual_value or amount <= 0:
                    continue
                log.info(f"【首板-评分买入】{stock}({current_data[stock].name}) | "
                        f"价格:{current_price:.2f} | 涨幅(昨收):{rise_pct:.1f}% | "
                        f"总分:{total_score}/320 | 五维:{signals.get('five_dimension_score',0)}/220 | "
                        f"原因:{signals.get('trigger', '未知')}")
                order_target_value(stock, sb_value_per)
                g.position_modes[stock] = 'sb'
                g.today_bought[stock] = current_price
                g.sb_bought_list.append(stock)
                _queue_buy_email(f"【买入·首板】{stock}({current_data[stock].name})",
                                 f"{current_data[stock].name}({stock}) | 价格{current_price:.2f} | 涨幅{rise_pct:.2f}% | 金额{sb_value_per:.0f}元 | 总分{total_score:.1f}/320\n"
                                 f"  竞价{signals.get('auction_score', 0)}/90 攻质{signals.get('today_attack_quality', 0)}/65 攻波{signals.get('attack_wave', 0)}/20 强度{signals.get('intraday_strength', 0):.0f}/35 大单{signals.get('large_order_score', 0)}/10 | 增强{signals.get('enhanced_score', 0):.0f}/100{_enh_breakdown_str(signals)} 无量{signals.get('rise_low_volume_v2', 0)} | {signals.get('trigger', '未知')}{_w5_breakdown_str(signals)}")

                # 【新增】记录买入
                g.buy_records[stock] = {
                    'time': get_current_dt(context),
                    'price': current_price,
                    'mode': 'sb',
                    'reason': signals.get('trigger', '未知'),
                    'score': total_score
                }
                # 【修复】补记 sb_trade_log（原来 record_sb_buy 无人调用 →
                # record_sb_sell 找不到买入记录 → 首板卖出无邮件/无盈亏记录）
                record_sb_buy(context, stock, current_price, amount, actual_value)
                g.sb_weibi_bought.append(stock)
                current_sb_count += 1
                bought_this_round += 1
                if current_sb_count >= g.sb_buy_max_positions:
                    break
        except Exception as e:
            log.error(f"【首板-评分错误】{stock}: {str(e)}")

# ============================================================================
# check_sb_compatibility_buy：首板兜底买入（7%~9.5% 涨幅通道）
#   核心思想：五维评分通道（check_3d_buy_signal）之外的第二条买入路径——
#   即使评分没到 130/170 分门槛，只要涨幅进入 7%~9.5% 区间
#   （接近涨停但没封死），且技术面过关，也值得打板。
#   兜底条件（全部满足才买）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 涨幅(基于昨收) 7% ≤ x < 9.5%（接近涨停的强势区间）         │
#   │ ② 攻击质量 >= 20 或 涨幅 >= 7%（二者满足其一）                │
#   │ ③ 增强因子 >= 50（量价配合过关）                             │
#   │ ④ 上涨无量 > -10（无量<=-10 说明诱多，拦截）                 │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None（内部直接下单）
#   注意: 与 check_sb_weibi_signal 互斥执行（sb_weibi_bought 防重复）
# ============================================================================
def check_sb_compatibility_buy(context):
    """
    首板兜底买入（7%+技术形态）- 增强因子验证 + 详细日志
    【v2修改】攻击质量>=20 或 涨幅>=7% 满足其一即通过，增强>=50，涨幅基于pre_close
    【v2新增】rise_low_volume_v2检查，严重无量(-15)时阻止买入
    """
    time_now = get_current_dt(context)
    hour = time_now.hour
    minute = time_now.minute
    
    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)
    
    if not (is_morning or is_afternoon):
        return
    if not hasattr(g, 'sb_pending_list') or not g.sb_pending_list:
        return
    current_data = get_current_data()
    sb_value_per = portfolio_total_value(context) * g.sb_max_ratio / g.sb_buy_max_positions
    current_sb_count = sum(1 for s in sim_positions().keys()
                          if g.position_modes.get(str(s)) == 'sb')
    available_slots = g.sb_buy_max_positions - current_sb_count
    if available_slots <= 0:
        return
    compat_list = [str(s) for s in g.sb_pending_list
                   if str(s) not in sim_positions()
                   and str(s) not in getattr(g, 'sb_bought_list', [])
                   and str(s) not in getattr(g, 'sb_weibi_bought', [])
                   and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not compat_list:
        return
    current_time = get_current_dt(context).strftime('%H:%M:%S')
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
            pre_close = _get_pre_close(stock, context) or current_price
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
            if not (7.0 <= rise_pct < 9.5):
                continue
            
            # 【新增】检查是否已持仓
            if stock in sim_positions():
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
            if portfolio_cash(context) < actual_value or amount <= 0:
                continue
            log.info(f"【首板-7%兜底买入（基于昨收）】{current_time} | {stock}({current_data[stock].name}) | "
                    f"涨幅:{rise_pct:.2f}% | 今日攻击质量:{today_attack_quality}分 | 增强因子:{enhanced_score:.1f} | 无量:{rise_lv_penalty}")
            order_target_value(stock, sb_value_per)
            g.position_modes[stock] = 'sb'
            g.today_bought[stock] = current_price
            g.sb_bought_list.append(stock)
            g.sb_weibi_bought.append(stock)
            _queue_buy_email(f"【买入·首板兜底】{stock}({current_data[stock].name})",
                             f"{current_data[stock].name}({stock}) | 价格{current_price:.2f} | 涨幅{rise_pct:.2f}% | 金额{sb_value_per:.0f}元 | 触发:首板兜底(涨幅7%~9.5%+攻质≥20+增强≥50+无量>-10)\n"
                             f"  攻击{int(today_attack_quality)}/65 增强{enhanced_score:.0f}/100 无量{rise_lv_penalty}")
            # 【修复】首板兜底原来缺 buy_records/record_sb_buy →
            # 盘尾邮件【今日买入】缺首板兜底、record_sb_sell 无买入记录
            g.buy_records[stock] = {
                'time': get_current_dt(context),
                'price': current_price,
                'mode': 'sb',
                'reason': '首板7%兜底',
                'score': rise_pct
            }
            record_sb_buy(context, stock, current_price, amount, actual_value)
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
        'date': get_current_dt(context).date(),
        'stock': stock,
        'profit_pct': profit_pct,
        'success': profit_pct > 0
    })
    while len(stats) > 20:
        stats.pop(0)

def record_sb_buy(context, stock, price, amount, value):
    stock = str(stock)
    commission = max(value * 0.0003, 5)
    total_cost = value + commission
    record = {
        'type': 'buy', 'date': get_current_dt(context).date(), 'stock': stock,
        'name': get_security_info(stock).display_name, 'price': round(price, 2),
        'amount': amount, 'value': round(value, 2), 'commission': round(commission, 2),
        'total_cost': round(total_cost, 2), 'mode': 'sb'
    }
    g.sb_trade_log.append(record)
    log.info(f"【首板-买入记录】{stock}({record['name']}) | 价格:{record['price']} | 市值:{record['value']}元")

def record_sb_sell(context, stock, reason, sell_price):
    stock = str(stock)
    position = sim_positions().get(stock)
    if not position or pos_amount(position) == 0:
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
    sell_value = sell_price * pos_amount(position)
    commission = max(sell_value * 0.0003, 5)
    tax = sell_value * 0.001
    total_fee = commission + tax
    net_proceeds = sell_value - total_fee
    cost_value = buy_record['total_cost']
    net_profit = net_proceeds - cost_value
    profit_pct = (net_profit / cost_value) * 100 if cost_value else 0
    hold_time = "当日"
    if buy_record['date'] != get_current_dt(context).date():
        hold_days = (get_current_dt(context).date() - buy_record['date']).days
        hold_time = f"{hold_days}日"
    record = {
        'type': 'sell', 'date': get_current_dt(context).date(), 'stock': stock,
        'name': get_security_info(stock).display_name, 'sell_price': round(sell_price, 2),
        'amount': pos_amount(position), 'sell_value': round(sell_value, 2),
        'commission': round(commission, 2), 'tax': round(tax, 2),
        'net_profit': round(net_profit, 2), 'profit_pct': round(profit_pct, 2),
        'reason': reason, 'mode': 'sb', 'hold_time': hold_time
    }
    g.sb_trade_log.append(record)
    log.info(f"【首板-卖出记录】{stock}({record['name']}) | 原因:{reason} | 盈亏:{profit_pct:.2f}%")
    send_trade_email(f"【卖出·首板】{stock}({record['name']})",
                     f"{record['name']}({stock}) | 原因:{reason} | 盈亏:{profit_pct:.2f}% | 回笼{record['sell_value']:.0f}元 | 持仓{record['hold_time']}")
    g.daily_sell_records.append({'time': get_current_dt(context).strftime('%H:%M:%S'), 'stock': stock,
                                 'name': record['name'],
                                 'profit_pct': profit_pct,
                                 'amount': record['sell_value'],
                                 'reason': reason})
    order_target(stock, 0)

    # 【新增】委托失败保护
    if stock in sim_positions() and pos_amount(sim_positions()[stock]) > 0:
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
        yesterday = get_previous_date(context)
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
        date_str = get_current_dt(context).strftime('%Y-%m-%d')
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

# ============================================================================
# check_rzq_weibi_signal：弱转强盘中监控（每分钟执行，含ZRZQ优先逻辑）
#   对弱转强监控池（RZQ + ZRZQ 合并池）逐只评分买入。
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 资金控制: 弱转强40%资金硬上限（rzq_max_ratio=0.40）        │
#   │    最多 4 只（rzq_max_positions），单票金额动态调整           │
#   │ ② ZRZQ 优先: 主动弱转强股票排在监控列表最前面                │
#   │ ③ ZRZQ 平台突破独立买入: 现价突破首板价×1.01 + 涨幅>=3%      │
#   │    + 量比>=1.2 或 涨幅>=5% → 直接买入（不走五维评分）        │
#   │ ④ 常规五维评分买入（五维>=100 或 总分>=130，涨幅>=3%）       │
#   │ ⑤ 委比兜底: 委比>=70 直接买入（弱转强门槛低于一进二的80）    │
#   │ ⑥ 时间限制: 14:25 后禁止弱转强新开仓                         │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None（内部直接下单）
# ============================================================================
def check_rzq_weibi_signal(context):
    """
    弱转强盘中五维评分监控（9:30-11:30, 13:00-14:30）
    【v2修改】触发条件：五维>=100分 或 总分>=130分，涨幅>=3%（基于pre_close）
    【v2修改】极速/早市通道加入rise_risk>=15拦截
    """
    time_now = get_current_dt(context)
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
    for pos in sim_positions().values():
        if g.position_modes.get(str(pos_security(pos))) == 'rzq':
            rzq_current_value += pos_value(pos)
            rzq_current_count += 1

    total_value = portfolio_total_value(context)
    rzq_max_value = total_value * g.rzq_max_ratio

    if rzq_current_value >= rzq_max_value:
        return
    if rzq_current_count >= g.rzq_max_positions:
        return

    available_value = rzq_max_value - rzq_current_value
    available_slots = min(
        g.rzq_max_positions - rzq_current_count,
        g.max_positions - len(sim_positions())
    )

    if available_slots <= 0 or available_value < 1e4:
        return

    if not hasattr(g, 'rzq_pending_list') or not g.rzq_pending_list:
        return

    monitor_list = [str(s) for s in g.rzq_pending_list
                    if str(s) not in sim_positions()
                    and str(s) not in getattr(g, 'rzq_weibi_bought', [])
                    and str(s) not in [str(x) for x in g.failed_buy_list]]

    # 【ZRZQ优先】主动弱转强股票排在前面优先处理
    zrzq_stocks = [s for s in monitor_list if s in getattr(g, 'zrzq_priority_set', set())]
    other_stocks = [s for s in monitor_list if s not in getattr(g, 'zrzq_priority_set', set())]
    monitor_list = zrzq_stocks + other_stocks

    if not monitor_list:
        return

    current_time = get_current_dt(context).strftime('%H:%M:%S')
    log.info(f"【弱转强监控-{current_time}】监控{len(monitor_list)}只 | 剩余槽位{available_slots} | 剩余额度{available_value/1e4:.1f}万")

    # 动态调整单票金额
    standard_value = (portfolio_total_value(context) * g.position_ratio) / g.max_positions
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
            pre_close = _get_pre_close(stock, context) or day_open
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
                            today_vol = get_today_volume(stock, get_current_dt(context))
                            avg_vol_5d = get_avg_volume(stock, 5, get_current_dt(context))
                            vol_ratio = today_vol / avg_vol_5d if avg_vol_5d > 0 else 0

                            if vol_ratio >= 1.2 or rise_pct >= 5.0:
                                amount = int(adjusted_value / current_price / 100) * 100
                                actual_value = amount * current_price
                                if portfolio_cash(context) >= actual_value and amount > 0:
                                    log.info(f"【ZRZQ-平台突破买入】{current_time} | {stock}({current_data[stock].name}) | "
                                            f"首板价:{first_limit_price:.2f} 现价:{current_price:.2f} 涨幅(昨收):{rise_pct:.2f}% "
                                            f"量比:{vol_ratio:.2f}")
                                    order_target_value(stock, adjusted_value)
                                    g.position_modes[stock] = 'rzq'
                                    g.today_bought[stock] = current_price
                                    g.rzq_weibi_bought.append(stock)
                                    _queue_buy_email(f"【买入·ZRZQ突破】{stock}({current_data[stock].name})",
                                                     f"{current_data[stock].name}({stock}) | 价格{current_price:.2f} | 首板价{first_limit_price:.2f} | 涨幅{rise_pct:.2f}% | 金额{adjusted_value:.0f}元 | 触发:ZRZQ突破(首板价×1.01+量比≥1.2) | 量比{vol_ratio:.2f}")

                                    # 【新增】记录买入
                                    g.buy_records[stock] = {
                                        'time': get_current_dt(context),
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
                if portfolio_cash(context) < actual_value or amount <= 0:
                    continue
                log.info(f"【弱转强-五维买入】{current_time} | {stock}({current_data[stock].name}) | "
                        f"价格:{current_price:.2f} | 涨幅(昨收):{rise_pct:.2f}% | "
                        f"总分:{total_score} | 五维:{signals.get('five_dimension_score',0)} | "
                        f"原因:{signals.get('trigger', '未知')}")
                order_target_value(stock, adjusted_value)
                g.position_modes[stock] = 'rzq'
                g.today_bought[stock] = current_price
                g.rzq_weibi_bought.append(stock)
                _queue_buy_email(f"【买入·弱转强】{stock}({current_data[stock].name})",
                                 f"{current_data[stock].name}({stock}) | 价格{current_price:.2f} | 涨幅{rise_pct:.2f}% | 金额{adjusted_value:.0f}元 | 总分{total_score}/320\n"
                                 f"  竞价{signals.get('auction_score', 0)}/90 攻质{signals.get('today_attack_quality', 0)}/65 攻波{signals.get('attack_wave', 0)}/20 强度{signals.get('intraday_strength', 0):.0f}/35 大单{signals.get('large_order_score', 0)}/10 | 增强{signals.get('enhanced_score', 0):.0f}/100{_enh_breakdown_str(signals)} 无量{signals.get('rise_low_volume_v2', 0)} | {signals.get('trigger', '未知')}{_w5_breakdown_str(signals)}")

                # 【新增】记录买入
                g.buy_records[stock] = {
                    'time': get_current_dt(context),
                    'price': current_price,
                    'mode': 'rzq',
                    'reason': signals.get('trigger', '未知'),
                    'score': total_score
                }

                rzq_current_count += 1
                continue

            # 【P2修复】保留传统委比买入逻辑（兜底），使用统一委比获取
            weibi_value, weibi_source, weibi_force = get_weibi_value(stock, context)

            # 弱转强委比阈值可适当降低（>=70%），因其本身已是炸板后修复
            if weibi_value is not None and weibi_value >= 70:
                amount = int(adjusted_value / current_price / 100) * 100
                actual_value = amount * current_price
                if portfolio_cash(context) < actual_value or amount <= 0:
                    continue
                log.info(f"【弱转强-委比买入】{current_time} | {stock} | 委比:{weibi_value:.1f}%({weibi_source}) | 涨幅(昨收):{rise_pct:.2f}%")
                order_target_value(stock, adjusted_value)
                g.position_modes[stock] = 'rzq'
                g.today_bought[stock] = current_price
                g.rzq_weibi_bought.append(stock)
                rzq_current_count += 1
                g.buy_records[stock] = {
                    'time': get_current_dt(context),
                    'price': current_price,
                    'mode': 'rzq',
                    'reason': f'委比买入{weibi_value:.0f}%',
                    'score': 0
                }
                _queue_buy_email(f"【买入·弱转强委比】{stock}({current_data[stock].name})",
                                 f"{current_data[stock].name}({stock}) | 委比{weibi_value:.0f}% | 涨幅{rise_pct:.2f}% | 金额{adjusted_value:.0f}元 | 委比通道(委比{weibi_value:.0f}%,{weibi_source},{weibi_force})\n"
                                 f"  竞价{signals.get('auction_score', 0)}/90 攻质{signals.get('today_attack_quality', 0)}/65 攻波{signals.get('attack_wave', 0)}/20 强度{signals.get('intraday_strength', 0):.0f}/35 大单{signals.get('large_order_score', 0)}/10 | 增强{signals.get('enhanced_score', 0):.0f}/100{_enh_breakdown_str(signals)} 无量{signals.get('rise_low_volume_v2', 0)}{_w5_breakdown_str(signals)}")

        except Exception as e:
            log.error(f"【弱转强监控错误】{stock}: {str(e)}")


# ============================================================================
# get_zrzq_stock_list：主动弱转强（ZRZQ）选股
#   寻找"首板后 2-8 天平台整理"的股票，在整理末期埋伏等第二波。
#   过滤链（每步计数 rejected 供诊断）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 找合格首板（find_first_limit_for_zrzq）                   │
#   │    近15日内有非一字涨停 + 整理2-8天 + 最新日未涨停           │
#   │ ② 10日涨幅 < 30%（排除已大涨的高位股）                      │
#   │ ③ 当日换手率 2%~20%（换手适中，有量不虚）                   │
#   │ ④ 首板成交额 >= 1亿（封板有资金实力）                       │
#   │ ⑤ MA5 偏离 < 5%（价格贴近5日线，未过度透支）                │
#   │ ⑥ 量缩验证: 当前量 / 首板量 < 70%（缩量=抛压消化）          │
#   │ ⑦ 平台整理形态（is_platform_consolidation）                 │
#   │ ⑧ 5日平均换手率最低30只（筹码锁定度优先）                   │
#   │ ⑨ 竞价量/昨日量 >= 3%（今日竞价有资金关注）                 │
#   │ ⑩ 概念过滤（属于热点题材）                                  │
#   └─────────────────────────────────────────────────────────────┘
#   结果写入 g.zrzq_first_limit_stocks（首板信息，盘中突破买入用）
#   参数: context - 上下文 | initial_list - 全市场 | date_str - 交易日
#         concept_pool - 热点概念池
#   返回: ZRZQ 监控池列表
# ============================================================================
def _zrzq_find_first_local(hist):
    """find_first_limit_for_zrzq 本地版（hist=15根日线，判断逻辑逐行一致）"""
    if hist is None or len(hist) < 10:
        return None, None, None, None
    last_idx = len(hist) - 1
    for i in range(last_idx - 1, 0, -1):
        close_price = hist['close'].iloc[i]
        high_limit = hist['high_limit'].iloc[i]
        open_price = hist['open'].iloc[i]
        prev_close = hist['close'].iloc[i - 1]
        prev_limit = hist['high_limit'].iloc[i - 1]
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

def _zrzq_10day_increase(hist):
    """calculate_10day_increase 本地版（15根取最近11根，逻辑一致）"""
    if hist is None or len(hist) < 11:
        return 0
    sub = hist['close'].iloc[-11:]
    first_close = sub.iloc[0]
    last_close = sub.iloc[-1]
    if first_close > 0:
        return (last_close - first_close) / first_close
    return 0

def _zrzq_turnover_on_date(hist, circ_cap_yi):
    """calculate_turnover_on_date 本地版：昨日量×价/流通市值（估值来自批量表）"""
    if hist is None or len(hist) < 1:
        return 0
    volume = hist['volume'].iloc[-1]
    close_price = hist['close'].iloc[-1]
    circ_cap = circ_cap_yi * 1e8
    if circ_cap > 0:
        return volume * close_price / circ_cap
    return 0

def _zrzq_ma5_deviation(hist):
    """calculate_ma5_deviation 本地版（最近6根）"""
    if hist is None or len(hist) < 6:
        return 999
    sub = hist['close'].iloc[-6:]
    ma5 = sub.iloc[-5:].mean()
    last_close = sub.iloc[-1]
    if ma5 > 0:
        return abs(last_close - ma5) / ma5
    return 999

def _zrzq_volume_shrinkage(hist, first_limit_date):
    """calculate_volume_shrinkage 本地版：首板日量/昨日量（首板日必在15根内）"""
    if hist is None or len(hist) < 2:
        return 1.0
    first_volume = None
    for i in range(len(hist)):
        if str(hist.index[i])[:10] == str(first_limit_date)[:10]:
            first_volume = hist['volume'].iloc[i]
            break
    if first_volume is None or first_volume <= 0:
        return 1.0
    current_volume = hist['volume'].iloc[-1]
    return current_volume / first_volume

def _zrzq_platform_consolidation(hist, first_limit_date, first_limit_price):
    """is_platform_consolidation 本地版：首板日之后切片判断（逻辑一致）"""
    if hist is None or len(hist) < 3:
        return False, 0
    try:
        fd = pd.Timestamp(first_limit_date)
        consolidation_data = hist[hist.index > fd]
    except Exception:
        return False, 0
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

def _zrzq_5d_turnover(hist, circ_cap_yi):
    """calculate_5d_avg_turnover 本地版：前5日量×价/流通市值均值"""
    if hist is None or len(hist) < 6:
        return 999
    circ_cap = circ_cap_yi * 1e8
    prev_5d = hist.iloc[-6:-1]
    turnovers = []
    for i in range(len(prev_5d)):
        vol = prev_5d['volume'].iloc[i]
        close = prev_5d['close'].iloc[i]
        turnovers.append((vol * close) / circ_cap if circ_cap > 0 else 0)
    return sum(turnovers) / len(turnovers) if turnovers else 0

def get_zrzq_stock_list(context, initial_list, date_str, concept_pool):
    """主动弱转强（ZRZQ）选股：找到首次涨停后2-8天平台整理的股票。
    【性能优化 2026-08-05】全市场逐只 get_price(count=15) → 分块批量取 15 根日线
    本地筛选（原 3038 只 × 多次 API ≈ 77 秒 → 批量 ~5 秒）。过滤条件与逻辑零改动，
    原逐只函数（find_first_limit_for_zrzq 等）保留未动。"""
    log.info("========== 主动弱转强（ZRZQ）选股流程 ==========")
    if not initial_list:
        log.info("【ZRZQ】初始股票池为空")
        return []

    # ── 【批量取数】分块批量 15 根日线（原逐只 get_price count=15 ≈ 3038 次）──
    _t0 = dt.datetime.now()
    zrzq_fields = ['close', 'high', 'low', 'high_limit', 'open', 'volume', 'money']
    hist_map = {}
    zrzq_codes = [str(s) for s in initial_list]
    batch_size = 200
    for i in range(0, len(zrzq_codes), batch_size):
        batch = zrzq_codes[i:i + batch_size]
        try:
            df = get_price(batch, end_date=date_str, frequency='daily',
                           fields=zrzq_fields, count=15, skip_paused=True)
            if df is not None and not df.empty and 'code' in df.columns:
                for code, grp in df.groupby('code'):
                    hist_map[str(code)] = grp.sort_index()
        except Exception as e:
            log.warning(f"【ZRZQ-批量日线】批次失败({i // batch_size + 1}): {e}")
    # ── 批量估值（流通市值，换手率用）──
    circ_map = {}
    try:
        vdf = get_valuation(zrzq_codes, start_date=date_str, end_date=date_str,
                            fields=['circulating_market_cap'])
        if vdf is not None and not vdf.empty:
            for code in vdf.index:
                circ_map[str(code)] = float(vdf.loc[code]['circulating_market_cap'])
    except Exception as e:
        log.warning(f"【ZRZQ-批量估值】失败: {e}")
    log.info(f"【ZRZQ-批量日线/估值】{len(zrzq_codes)}只分{(len(zrzq_codes) + batch_size - 1) // batch_size}批，"
             f"日线{len(hist_map)}只/估值{len(circ_map)}只 | 耗时{(dt.datetime.now() - _t0).total_seconds():.1f}秒")

    candidates = []
    rejected = {
        'not_first_limit': 0, 'increase_too_high': 0, 'turnover_invalid': 0,
        'money_too_low': 0, 'ma5_deviation_high': 0,
        'volume_not_shrunk': 0, 'platform_invalid': 0, 'data_error': 0
    }
    for stock in initial_list:
        try:
            stock = str(stock)
            hist = hist_map.get(stock)
            first_limit_date, first_limit_price, first_limit_volume, first_limit_money = _zrzq_find_first_local(hist)
            if not first_limit_date:
                rejected['not_first_limit'] += 1; continue
            increase_10d = _zrzq_10day_increase(hist)
            if increase_10d >= 0.30:
                rejected['increase_too_high'] += 1; continue
            turnover = _zrzq_turnover_on_date(hist, circ_map.get(stock, 0))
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
        hist = hist_map.get(stock)
        try:
            ma5_deviation = _zrzq_ma5_deviation(hist)
            if ma5_deviation >= 0.05:
                rejected['ma5_deviation_high'] += 1; continue
            vol_shrink_ratio = _zrzq_volume_shrinkage(hist, candidate['first_limit_date'])
            if vol_shrink_ratio >= 0.70:  # 【修改】量缩阈值放宽至70%
                rejected['volume_not_shrunk'] += 1; continue
            is_platform, platform_days = _zrzq_platform_consolidation(
                hist, candidate['first_limit_date'], candidate['first_limit_price'])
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
            avg_to = _zrzq_5d_turnover(hist_map.get(candidate['stock']), circ_map.get(candidate['stock'], 0))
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
    auction_rejected = []   # 【日志降噪】逐只剔除日志改为汇总一行
    for candidate in sector_filtered:
        stock = candidate['stock']
        try:
            auction_score, auction_details = get_auction_signal(stock, context)
            candidate['auction_score'] = auction_score

            # 【新增】竞价量/昨日成交量 ≥ 3% 前置过滤
            if 'auction_turnover' in auction_details:
                if auction_details['auction_turnover'] < 0.03:
                    auction_rejected.append(f"{stock}({auction_details['auction_turnover']:.2%})")
                    continue

            auction_filtered.append(candidate)
        except:
            continue
    if auction_rejected:
        shown = ', '.join(auction_rejected[:15])
        log.info(f"【ZRZQ-竞价量过滤】剔除{len(auction_rejected)}只（竞价量<3%）: {shown}{'...' if len(auction_rejected) > 15 else ''}")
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
    current_time = get_current_dt(context).strftime('%H:%M:%S')

    # 弱转强40%仓位控制检查
    rzq_current_value = 0
    rzq_current_count = 0
    for pos in sim_positions().values():
        if g.position_modes.get(str(pos_security(pos))) == 'rzq':
            rzq_current_value += pos_value(pos)
            rzq_current_count += 1

    total_value = portfolio_total_value(context)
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
    time_now = get_current_dt(context).strftime('%H:%M')
    # 【PTrade兼容】回测 run_daily 可能延迟到09:31执行，不跳过（与get_auction_signal一致）
    if time_now <= '09:30' or not _is_trade_env():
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
    time_now = get_current_dt(context)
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
    for pos in sim_positions().values():
        if g.position_modes.get(str(pos_security(pos))) == 'rzq':
            rzq_current_value += pos_value(pos)
            rzq_current_count += 1

    total_value = portfolio_total_value(context)
    rzq_max_value = total_value * g.rzq_max_ratio

    if rzq_current_value >= rzq_max_value or rzq_current_count >= g.rzq_max_positions:
        return

    available_value = rzq_max_value - rzq_current_value
    available_slots = min(
        g.rzq_max_positions - rzq_current_count,
        g.max_positions - len(sim_positions())
    )

    if available_slots <= 0 or available_value < 1e4:
        return

    standard_value = (portfolio_total_value(context) * g.position_ratio) / g.max_positions
    adjusted_value = min(standard_value, available_value / max(available_slots, 1))

    compat_list = [str(s) for s in g.rzq_pending_list
                   if str(s) not in sim_positions()
                   and str(s) not in getattr(g, 'rzq_weibi_bought', [])
                   and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not compat_list:
        return

    current_time = get_current_dt(context).strftime('%H:%M:%S')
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
            pre_close = _get_pre_close(stock, context) or day_open
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0

            # 弱转强兜底阈值：8%+涨幅
            if not (8.0 <= rise_pct < 9.5):
                continue

            # 【新增】检查是否已持仓
            if stock in sim_positions():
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
            if portfolio_cash(context) < actual_value or amount <= 0:
                continue

            log.info(f"【弱转强-8%兜底买入】{current_time} | {stock}({current_data[stock].name}) | "
                    f"涨幅(昨收):{rise_pct:.2f}% | 攻击质量:{today_attack_quality}分 | 增强因子:{enhanced_score:.1f} | 无量:{rise_lv_penalty}")
            order_target_value(stock, adjusted_value)
            g.position_modes[stock] = 'rzq'
            g.today_bought[stock] = current_price
            g.rzq_weibi_bought.append(stock)
            _queue_buy_email(f"【买入·弱转强兜底】{stock}({current_data[stock].name})",
                             f"{current_data[stock].name}({stock}) | 价格{current_price:.2f} | 涨幅{rise_pct:.2f}% | 金额{adjusted_value:.0f}元 | 触发:弱转强兜底(涨幅8%~9.5%+攻质/增强门槛)\n"
                             f"  攻击{int(today_attack_quality)}/65 增强{enhanced_score:.0f}/100 无量{rise_lv_penalty}")

            # 【新增】记录买入
            g.buy_records[stock] = {
                'time': get_current_dt(context),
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


# ============================================================================
# get_concept_filter_pool_v2：当日热点概念池构建（三层数据源 + 分层输出）
#   核心思想：打板必须紧跟当日最强题材。概念池从三个数据源汇总:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 第一层 昨日涨停概念（稳定）:                                  │
#   │   昨日涨停股 → get_concept_stats_weighted 统计热度 top4       │
#   ├─────────────────────────────────────────────────────────────┤
#   │ 第二层 今日竞价涨停概念（时效性）:                            │
#   │   竞价数据中价格>=涨停价×0.998 的股票 → 概念热度 top4         │
#   │   完整性校验: 竞价涨停股 < 3 只 → 视为数据不完整，降级        │
#   ├─────────────────────────────────────────────────────────────┤
#   │ 第三层 实时涨幅补充（降级方案）:                              │
#   │   竞价数据不完整时，用盘中涨幅>=5%的股票统计概念（前500只）    │
#   └─────────────────────────────────────────────────────────────┘
#   分层输出:
#     g.concept_pool_core    = 昨日 ∪ 竞价概念（严格，一进二用）
#     g.concept_pool_extended= 核心 ∪ 实时补充（宽松，首板/ZRZQ用）
#     g.concept_pool         = 扩展概念（默认）
#   参数: context - 上下文
#   返回: 扩展概念池列表（同时写入 g 供各模式引用）
# ============================================================================
def get_concept_filter_pool_v2(context):
    """
    [v2重构] 概念池构建（解决09:25:45竞价数据不完整问题）
    修改点：
    1. 竞价时间窗口扩展到09:25:45（含），确保数据完整
    2. 增加竞价数据完整性校验，缺失时自动降级
    3. 增加实时涨速补充概念（作为竞价概念的备选）
    4. 概念池分层：核心概念（昨日+竞价）+ 扩展概念（含实时涨幅补充）
    """
    date = get_previous_date(context)
    date_str = transform_date(date, 'str')
    initial_list = prepare_stock_list(date_str)

    # ========== 第一层：昨日涨停概念（稳定数据源）==========
    hl_yesterday = get_hl_stock(initial_list, date_str)
    concept_yesterday = get_concept_stats_weighted(
        hl_yesterday, date_str, context, top_n=4, is_today=False
    )

    # ========== 第二层：今日竞价涨停概念（时效性修复）==========
    date_now = get_current_dt(context).strftime("%Y-%m-%d")

    # [关键修复] 竞价结束时间改为当前实际时间（09:25:45），而非固定09:25:00
    auction_start = date_now + ' 09:15:00'
    auction_end = get_current_dt(context).strftime("%Y-%m-%d %H:%M:%S")

    # 【性能优化】全市场竞价涨停判断只需涨停价 → 批量快照
    # 替代逐只懒加载（回测实测：3000+ 只逐只 ≈ 8921 次单只快照 ≈ 277 秒 → 2 次批量）
    # 【2026-08-10 修复】单次批量 5000+ 只 get_snapshot 被平台截断：
    # 实盘 8/7 【概念池v2】竞价涨停数据不足(0只) → 改分批 200 合并
    init_snaps = {}
    try:
        for _i in range(0, len(initial_list), 200):
            _batch = [str(s) for s in initial_list[_i:_i + 200]]
            _part = get_realtime_snapshot(_batch)
            if _part:
                init_snaps.update(_part)
    except Exception:
        pass

    concept_today = []
    auction_data_complete = False
    hl_auction = []
    auction_vol_data = {}

    try:
        if _is_trade_env():
            # 【实盘修复】get_trend_data 09:30 前不可用 → 改用 get_snapshot 判定：
            # 09:25:01 起 get_snapshot 的 last_px 即今日竞价价（09:25:00 撮合后），
            # up_px=涨停价，两者齐全 → 直接判竞价涨停（last_px >= up_px*0.998），
            # volume=当日累计成交量（09:25 时点即竞价量）。实盘日志验证：
            # 第三层实时涨幅补充用 init_snaps.last_px 算出 5 只涨幅≥5% → 已是竞价价。
            for stock in initial_list:
                snap = init_snaps.get(str(stock))
                if not snap:
                    continue
                try:
                    last_px = float(snap.get('last_px', 0) or 0)
                    up_px = float(snap.get('up_px', 0) or 0)
                    vol = float(snap.get('volume', 0) or 0)
                except Exception:
                    continue
                if up_px > 0 and last_px > 0 and last_px >= up_px * 0.998:
                    hl_auction.append(str(stock))
                    auction_vol_data[str(stock)] = vol
        else:
            # 回测：官方竞价接口可用（get_trend_data 回测模块返回当日竞价）
            auction_data = get_call_auction(
                initial_list,
                start_date=auction_start,
                end_date=auction_end,
                fields=['time', 'current', 'volume']
            )
            # 【性能优化】O(n²) 全表扫描 → dict 分组一次遍历（3000×3000 → 3000×1）
            auction_by_code = {}
            if auction_data is not None and not auction_data.empty and 'code' in auction_data.columns:
                for _c, _grp in auction_data.groupby('code'):
                    auction_by_code[str(_c)] = _grp

            for stock in initial_list:
                stock = str(stock)
                stock_data = auction_by_code.get(stock)
                if stock_data is not None and not stock_data.empty:
                    last_time = stock_data['time'].iloc[-1] if 'time' in stock_data.columns else None
                    if last_time and last_time >= '09:25:00':
                        current_price = stock_data['current'].iloc[-1]
                        high_limit = float(init_snaps.get(stock, {}).get('up_px', 0))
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
            # 【性能优化】价格从已批量预取的 init_snaps 取（last_px），不再逐只懒加载
            for stock in initial_list[:500]:
                stock = str(stock)
                try:
                    price = float(init_snaps.get(stock, {}).get('last_px', 0))
                    # 【双翼凌霄方案 2026-08-06】涨幅基准用交易所 preclose（除权日正确）
                    pre_close = _get_pre_close(stock, context) or price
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

    # 【日志降噪】概念池 6 行合并为 2 行：数据源 + 分层结果
    log.info(f"【概念池构建】昨日:{concept_yesterday} | 今日竞价:{concept_today} | 实时补充:{concept_realtime} | 竞价完整:{auction_data_complete}")
    log.info(f"【概念池构建】核心({len(concept_pool_core)}个):{concept_pool_core} | 扩展({len(concept_pool_extended)}个):{concept_pool_extended}")
    return g.concept_pool
# ============================================================================
# get_stock_list_v2：每日总选股入口（09:26 执行，四模式并行选股）
#   一天只跑一次，产出四个模式的监控池供全天使用。
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 0. 公共准备: 全市场六层过滤 → initial_list                   │
#   │    概念池构建: get_concept_filter_pool_v2（三层热点题材）     │
#   │ 1. 模块一 一进二 (YJE):                                      │
#   │    昨日涨停股 → 核心概念过滤 → 封板质量评分 → top20 监控池    │
#   │ 2. 模块二 弱转强 (RZQ):                                      │
#   │    昨日炸板股 → 去除前1-2日涨停 → 无量诱多过滤 →            │
#   │    5日换手率最低30只 → 均线/量能/市值/竞价过滤               │
#   │ 3. 模块三 首板 (SB):                                        │
#   │    13道技术过滤候选池 → 扩展概念过滤(三层降级) → topN         │
#   │ 4. 模块四 主动弱转强 (ZRZQ):                                 │
#   │    首板后2-8天平台整理 → 量缩/换手率/竞价/概念过滤            │
#   │ 5. 收尾: 合并RZQ+ZRZQ监控池、ZRZQ优先标记、情绪周期调整优先级 │
#   └─────────────────────────────────────────────────────────────┘
#   每个模块使用独立的 initial_list 副本（消除选股顺序竞争）。
#   参数: context - 上下文
#   返回: None（结果写入 g.yje_stock_list / g.rzq_stock_list /
#                g.sb_stock_list / g.zrzq_stock_list）
# ============================================================================
def get_stock_list_v2(context):
    """
    [v2重构] 四模式并行选股，消除顺序依赖
    核心修改：
    1. 每个模块从独立的 initial_list 副本开始选股，消除竞争
    2. concept_pool 分层使用：一进二/弱转强用核心概念，首板/ZRZQ用扩展概念
    3. 弱转强的过滤逻辑完全保留，但运行在独立候选池上
    """
    # 【日志】选股各环节进度 + 耗时（09:26 选股慢，逐环节确认走到哪一步）
    _t0 = dt.datetime.now()
    log.info(f"========== 选股开始（{_t0.strftime('%H:%M:%S')}）==========")
    date = get_previous_date(context)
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
    log.info(f"【选股-① 六层过滤】全市场 -> {len(initial_list)}只 | 耗时{(dt.datetime.now() - _t0).total_seconds():.1f}秒")

    concept_pool = get_concept_filter_pool_v2(context)
    log.info(f"【选股-② 概念池构建】核心{len(getattr(g, 'concept_pool_core', []))}个/扩展{len(getattr(g, 'concept_pool_extended', []))}个 | "
             f"耗时{(dt.datetime.now() - _t0).total_seconds():.1f}秒")

    # ========== [关键修改] 每个模式独立获取初始候选池 ==========
    initial_yje = list(initial_list)
    initial_rzq = list(initial_list)
    initial_sb = list(initial_list)
    initial_zrzq = list(initial_list)

    # ========== 模块一：一进二选股（监控池20只）==========
    _t1 = dt.datetime.now()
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
        log.info("【一进二评分TOP10】(封板60=占25+时10+流10+成5+一字5+稳5 | 量比20 | 底部15 | 题材2)：")
        for stock, data in sorted_stocks[:10]:
            stock = str(stock)
            name = get_security_info(stock).display_name
            d = data.get('details', {})
            log.info(" %s(%s): 总分%s分 | 封板%s(占%s 时%s 流%s 成%s 一字%s 稳%s)/60 量比%s(%.2f)/20 底部%s(跌%.1f%%)/15 题材%s/2" % (
                stock, name, data['score'],
                d.get('封板质量总分', 0),
                d.get('封板成交占比评分', 0), d.get('封板时长评分', 0),
                d.get('封流比评分', 0), d.get('封成比评分', 0),
                d.get('一字板评分', 0), d.get('价格稳定性评分', 0),
                d.get('T-1日量比评分', 0), float(d.get('T-1日量比', 0) or 0),
                d.get('底部首板评分', 0), float(d.get('20日跌幅', 0) or 0),
                d.get('题材热度评分', 0)))
        yje_stock_list = [str(s[0]) for s in sorted_stocks[:20]]
    else:
        yje_stock_list = []
    g.yje_stock_list = [s for s in yje_stock_list if not is_growth_board(s)]
    g.yje_pending_list = [str(s) for s in g.yje_stock_list]
    g.yje_weibi_bought = []
    log.info("【一进二-过滤创业板后】%s只 -> %s只" % (len(yje_stock_list), len(g.yje_stock_list)))
    log.info(f"【选股-③ 一进二完成】监控池{len(g.yje_stock_list)}只 | 耗时{(dt.datetime.now() - _t1).total_seconds():.1f}秒")

    # ========== 模块二：弱转强选股（独立候选池）==========
    _t2 = dt.datetime.now()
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
                # 【修复】[-1] 是整数标签索引（新pandas抛KeyError: -1，聚宽老pandas是位置索引）→ iloc
                last_close = price_data['close'].iloc[-1]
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
                increase_ratio = (last_close - price_data['close'].iloc[-6]) / price_data['close'].iloc[-6]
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
                valuation_data = get_valuation(s, start_date=get_previous_date(context), end_date=get_previous_date(context),
                                               fields=['market_cap', 'circulating_market_cap'])
                if valuation_data.empty:
                    rejected['market_cap_fail'] += 1
                    continue
                if (valuation_data['market_cap'].iloc[-1] < 30 or valuation_data['circulating_market_cap'].iloc[-1] > 1500):
                    rejected['market_cap_fail'] += 1
                    continue
                if has_auction_data:
                    try:
                        date_now = get_current_dt(context).strftime('%Y-%m-%d')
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
            except Exception as e:
                # 【诊断】原静默吞异常 → 7只全消失但剔除统计全0，无法定位。
                # 打印异常类型+信息，重跑后据此定位
                log.warning(f"【弱转强-异常】{s}: {type(e).__name__}: {str(e)[:100]}")
                continue
        log.info("【弱转强-筛选统计】数据不足:%s | 均线不符:%s | 6日涨幅过大:%s | K线不良:%s | 成交量不符:%s | 市值不符:%s | 竞价缺失:%s | 竞价涨幅低:%s | 竞价涨幅高:%s | 竞价量低:%s" % (
            rejected['data_insufficient'], rejected['ma_fail'], rejected['increase_too_high'],
            rejected['kline_bad'], rejected['volume_fail'], rejected['market_cap_fail'],
            rejected['auction_data_missing'], rejected['auction_too_low'],
            rejected['auction_too_high'], rejected['auction_vol_too_low']))
        log.info("【弱转强-最终候选】%s只" % len(rzq_stock_list))
    g.rzq_stock_list = [str(s) for s in rzq_stock_list]
    g.rzq_stock_list = [s for s in g.rzq_stock_list if not is_growth_board(s)]
    log.info("【弱转强-过滤创业板后】%s只 -> %s只" % (len(rzq_stock_list), len(g.rzq_stock_list)))
    log.info(f"【选股-④ 弱转强完成】监控池{len(g.rzq_stock_list)}只 | 耗时{(dt.datetime.now() - _t2).total_seconds():.1f}秒")

    # ========== 模块三：首板选股（独立候选池 + 扩展概念）==========
    _t3 = dt.datetime.now()
    log.info("========== 首板选股流程 ==========")
    # [关键修复] 首板使用扩展概念池（比一进二的概念池更宽松），确保候选池不被压缩
    concept_for_sb = getattr(g, 'concept_pool_extended', concept_pool)
    sb_stock_list = get_sb_stock_list_v2(context, initial_sb, date, concept_for_sb)
    g.sb_stock_list = [str(s) for s in sb_stock_list]
    log.info(f"【选股-⑤ 首板完成】监控池{len(g.sb_stock_list)}只（含候选池构建耗时，见上方【首板-候选池结果】）| "
             f"耗时{(dt.datetime.now() - _t3).total_seconds():.1f}秒")

    # ========== 模块四：主动弱转强选股（独立候选池 + 扩展概念）==========
    _t4 = dt.datetime.now()
    log.info("========== 主动弱转强选股流程 ==========")
    concept_for_zrzq = getattr(g, 'concept_pool_extended', concept_pool)
    zrzq_stock_list = get_zrzq_stock_list(context, initial_zrzq, date, concept_for_zrzq)
    g.zrzq_stock_list = [str(s) for s in zrzq_stock_list]

    # 合并弱转强总监控池（RZQ + ZRZQ）
    g.rzq_pending_list = list(set(g.rzq_stock_list + g.zrzq_stock_list))
    log.info("【弱转强-合并监控池】原RZQ:%s只 + ZRZQ:%s只 = 合并池:%s只" % (
        len(g.rzq_stock_list), len(g.zrzq_stock_list), len(g.rzq_pending_list)))
    g.zrzq_priority_set = set(g.zrzq_stock_list)
    log.info(f"【选股-⑥ ZRZQ完成】监控池{len(g.zrzq_stock_list)}只 | 耗时{(dt.datetime.now() - _t4).total_seconds():.1f}秒")

    update_strategy_priority_v2(context)

    log.info("========== 选股总结（四模块-v2并行模式） ==========")


    log.info("一进二: %s只 | 弱转强: %s只 | 首板: %s只 | 主动弱转强: %s只" % (
        len(g.yje_stock_list), len(g.rzq_stock_list), len(g.sb_stock_list), len(g.zrzq_stock_list)))
    log.info("情绪周期策略: %s" % g.priority_config)
    log.info(f"========== 选股全部完成 | 总耗时{(dt.datetime.now() - _t0).total_seconds():.1f}秒 ==========")

# ============================================================================
# update_sentiment_phase：市场情绪周期判断（五阶段）
#   核心思想：打板是情绪驱动的游戏——市场情绪好时人人追涨，
#   情绪差时涨停都封不住。策略必须根据情绪周期切换进攻/防守姿态。
#   五阶段判定（基于大盘涨跌幅 + 昨日涨停数）:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ main       主升期: 大盘涨>2% 且 涨停>50只 → 全力进攻         │
#   │ repair     修复期: 大盘涨>0% 且 涨停数>昨日 → 温和进攻        │
#   │ divergence 分歧期: 大盘涨>0% 且 涨停<30只 → 谨慎             │
#   │ decline    退潮期: 其他情况 → 防守                           │
#   │ freeze     冰点期: 大盘跌>1.5% 且 涨停<20只 → 极度防守        │
#   │ low_success_rate 一进二失效: 近3日胜率<30% → 暂停一进二       │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: phase 字符串（写入 g.sentiment_cache 供优先级调整使用）
#   用途: update_strategy_priority_v2 根据 phase 决定策略优先级
# ============================================================================
def update_sentiment_phase(context):
    try:
        success_rate, is_valid = check_strategy_effectiveness(context)
        if not is_valid:
            log.warning(f"【策略有效性】近3日一进二成功率{success_rate:.1%}<30%，暂停一进二！")
            return 'low_success_rate'
        limit_up_today = getattr(g, 'limit_up_count', 0)
        limit_up_yesterday = g.sentiment_cache.get('prev_limit_up', 0)
        # 【优化】上证指数直接用 PTrade 格式（原聚宽硬编码 '000001.XSHG' 每次都要转换）
        index_data = attribute_history('000001.SS', 2, '1d', ['close'], skip_paused=True)
        if len(index_data) < 2:
            return 'unknown'
        # 【修复】负索引标签 → iloc 位置索引（新pandas整数索引下 [-1] 抛 KeyError）
        pct_change = (index_data['close'].iloc[-1] / index_data['close'].iloc[-2] - 1) * 100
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

# ============================================================================
# update_strategy_priority_v2：策略优先级动态调整（情绪周期 + 模式胜率）
#   根据情绪周期和各模式近期实际胜率，决定今天主攻哪个模式:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ low_success_rate: 一进二失效 → 首板vs弱转强 谁胜率高谁优先    │
#   │ main/repair (上升期): 一进二 > 首板 > 弱转强（进攻）          │
#   │                         首板池加成 1.5x                      │
#   │ divergence (分歧期): 首板胜率>40% → 首板>弱转强>一进二        │
#   │                       否则 弱转强 > 首板 > 一进二             │
#   │ freeze (冰点期): 弱转强 > 首板 > 一进二（防守）               │
#   │ decline (退潮期): 首板胜率>=45% → 首板优先，否则弱转强优先    │
#   └─────────────────────────────────────────────────────────────┘
#   胜率计算: 取各模式最近 10 笔交易的成功率（不足3笔按0.5中性值）
#   参数: context - 上下文
#   返回: None（结果写入 g.priority_config，buy() 按此顺序执行）
# ============================================================================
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
# ============================================================================
# check_weibi_signal：一进二盘中监控（每分钟执行，双通道买入）
#   对一进二监控池（20只）逐只检查两条买入通道:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 通道① 五维评分买入:                                          │
#   │    check_yje_5d_buy_signal（五维>=130或总分>=170+涨幅>=5%）   │
#   │    附带 YJE 深度复盘日志（每个维度明细）                      │
#   ├─────────────────────────────────────────────────────────────┤
#   │ 通道② 委比兜底买入:                                          │
#   │    委比 >= 80（买盘压倒性优势）→ 直接买入，不看评分           │
#   └─────────────────────────────────────────────────────────────┘
#   买入金额: 总资产 × position_ratio ÷ 4（yje_max_positions）
#   每只股票每分钟只检查一次（last_weibi_check_minute 防重复）
#   跳过条件: 一字板 / 创业板科创板 / 持仓已满10只
#   参数: context - 上下文
#   返回: None（内部直接下单）
# ============================================================================
def check_weibi_signal(context):
    time_now = get_current_dt(context)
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
                    if str(s) not in sim_positions()
                    and str(s) not in getattr(g, 'yje_weibi_bought', [])
                    and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not monitor_list:
        return
    current_time = get_current_dt(context).strftime('%H:%M:%S')
    log.info(f"【一进二委比监控-{current_time}】监控{len(monitor_list)}只")
    for stock in monitor_list:
        try:
            stock = str(stock)
            if is_one_word_limit(stock, context):
                continue

            # 【新增】过滤创业板/科创板
            if is_growth_board(stock):
                continue
            if len(sim_positions()) >= max_pos:
                break

            current_price = current_data[stock].last_price
            day_open = current_data[stock].day_open
            
            # 【v2修改】涨幅基于昨日收盘价pre_close计算
            pre_close = _get_pre_close(stock, context) or day_open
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
                target_value = portfolio_total_value(context) * g.position_ratio / g.yje_max_positions
                amount = int(target_value / current_price / 100) * 100
                actual_value = amount * current_price
                if portfolio_cash(context) < actual_value or amount <= 0:
                    continue
                log.info(f"【一进二-五维买入】{current_time} | {stock}({current_data[stock].name}) | "
                        f"涨幅(昨收):{rise_pct:.2f}% | 总分:{total_score} | 五维:{signals.get('five_dimension_score',0)} | "
                        f"原因:{signals.get('trigger', '未知')}")
                order_target_value(stock, target_value)
                g.position_modes[stock] = 'yje'
                g.today_bought[stock] = current_price
                g.yje_weibi_bought.append(stock)
                # 【修复】不在此记录胜率（0% 会与卖出时的真实盈亏重复入账，
                # 污染近3日胜率 → 情绪周期/一进二有效性判断失真）
                _queue_buy_email(f"【买入·一进二】{stock}({current_data[stock].name})",
                                 f"{current_data[stock].name}({stock}) | 价格{current_price:.2f} | 涨幅{rise_pct:.2f}% | 金额{target_value:.0f}元 | 总分{total_score}/320\n"
                                 f"  竞价{signals.get('auction_score', 0)}/90 攻质{signals.get('today_attack_quality', 0)}/65 攻波{signals.get('attack_wave', 0)}/20 强度{signals.get('intraday_strength', 0):.0f}/35 大单{signals.get('large_order_score', 0)}/10 | 增强{signals.get('enhanced_score', 0):.0f}/100{_enh_breakdown_str(signals)} 无量{signals.get('rise_low_volume_v2', 0)} | {signals.get('trigger', '未知')}{_w5_breakdown_str(signals)}")

                # 【修复】原此处 buy_records 连续赋值两次（第一次被覆盖），
                # 已删除冗余的第一次，只保留 trigger 版本
                # 【新增】记录买入
                g.buy_records[stock] = {
                    'time': get_current_dt(context),
                    'price': current_price,
                    'mode': 'yje',
                    'reason': signals.get('trigger', '未知'),
                    'score': total_score
                }
                continue

            # 【P2修复】使用统一委比获取函数
            weibi_value, weibi_source, weibi_force = get_weibi_value(stock, context)
            if weibi_value is not None and weibi_value >= 80:
                target_value = portfolio_total_value(context) * g.position_ratio / g.yje_max_positions
                amount = int(target_value / current_price / 100) * 100
                actual_value = amount * current_price
                if portfolio_cash(context) < actual_value or amount <= 0:
                    continue
                log.info(f"【一进二委比买入】{current_time} | {stock} | 委比:{weibi_value:.1f}%({weibi_source}) | 涨幅(昨收):{rise_pct:.2f}%")
                order_target_value(stock, target_value)
                g.position_modes[stock] = 'yje'
                g.today_bought[stock] = current_price
                g.yje_weibi_bought.append(stock)
                # 【修复】不在此记录胜率（0% 会与卖出时的真实盈亏重复入账，
                # 污染近3日胜率 → 情绪周期/一进二有效性判断失真）
                g.buy_records[stock] = {
                    'time': get_current_dt(context),
                    'price': current_price,
                    'mode': 'yje',
                    'reason': f'委比买入{weibi_value:.0f}%',
                    'score': 0
                }
                _queue_buy_email(f"【买入·一进二委比】{stock}({current_data[stock].name})",
                                 f"{current_data[stock].name}({stock}) | 价格{current_price:.2f} | 涨幅{rise_pct:.2f}% | 金额{target_value:.0f}元 | 总分{total_score}/320 | 委比通道(委比{weibi_value:.0f}%,{weibi_source},{weibi_force})\n"
                                 f"  竞价{signals.get('auction_score', 0)}/90 攻质{signals.get('today_attack_quality', 0)}/65 攻波{signals.get('attack_wave', 0)}/20 强度{signals.get('intraday_strength', 0):.0f}/35 大单{signals.get('large_order_score', 0)}/10 | 增强{signals.get('enhanced_score', 0):.0f}/100{_enh_breakdown_str(signals)} 无量{signals.get('rise_low_volume_v2', 0)}{_w5_breakdown_str(signals)}")
        except Exception as e:
            log.error(f"【一进二委比监控错误】{stock}: {str(e)}")

# ============================================================================
# check_compatibility_buy：一进二兜底买入（8%~9.8% 涨幅通道）
#   核心思想：五维评分没触发但涨幅已到 8%~9.8%（接近涨停未封死），
#   说明资金正在强攻二板——这时候按评分等会错过，直接按涨幅兜底买入。
#   条件:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 涨幅(基于昨收) 8% ≤ x < 9.8%                              │
#   │ ② 涨幅 >= 9.8% → 已涨停或即将涨停，不买（买不到+风险高）     │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None（内部直接下单）
#   注意: 与 check_weibi_signal 共用 yje_weibi_bought 防重复买入
# ============================================================================
def check_compatibility_buy(context):
    time_now = get_current_dt(context)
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
                    if str(s) not in sim_positions()
                    and str(s) not in g.yje_weibi_bought
                    and str(s) not in [str(x) for x in g.failed_buy_list]]
    if not compat_list:
        return
    current_time = get_current_dt(context).strftime('%H:%M:%S')
    for stock in compat_list:
        try:
            stock = str(stock)
            if is_one_word_limit(stock, context):
                continue

            # 【新增】过滤创业板/科创板
            if is_growth_board(stock):
                continue
            if len(sim_positions()) >= max_pos:
                return
            current_price = current_data[stock].last_price
            # 【v2修改】涨幅基于昨日收盘价pre_close计算
            pre_close = _get_pre_close(stock, context) or current_price
            rise_pct = (current_price - pre_close) / pre_close * 100 if pre_close > 0 else 0
            # 【新增】检查是否已持仓
            if stock in sim_positions():
                continue

            # 【新增】检查是否已买入（防止重复兜底）
            if stock in g.yje_weibi_bought:
                continue

            # 【新增】检查是否涨停或接近涨停（涨幅>=9.8%视为不可买入）
            if rise_pct >= 9.8:
                log.info(f"【一进二兜底跳过】{stock} 涨幅{rise_pct:.1f}%>=9.8%，已涨停或即将涨停，不买入")
                continue

            if 8.0 <= rise_pct < 9.8:
                target_value = portfolio_total_value(context) * g.position_ratio / g.yje_max_positions
                amount = int(target_value / current_price / 100) * 100
                actual_value = amount * current_price
                if portfolio_cash(context) < actual_value or amount <= 0:
                    continue
                log.info(f"【一进二8%兜底买入】{current_time} | {stock} | 涨幅(昨收):{rise_pct:.2f}%")
                order_target_value(stock, target_value)
                g.position_modes[stock] = 'yje'
                g.today_bought[stock] = current_price
                g.yje_weibi_bought.append(stock)
                # 【修复】不在此记录胜率（0% 会与卖出时的真实盈亏重复入账，
                # 污染近3日胜率 → 情绪周期/一进二有效性判断失真）
                _queue_buy_email(f"【买入·一进二兜底】{stock}({current_data[stock].name})",
                                 f"{current_data[stock].name}({stock}) | 价格{current_price:.2f} | 涨幅{rise_pct:.2f}% | 金额{target_value:.0f}元 | 触发:一进二兜底(涨幅8%~9.8%)")
        except Exception as e:
            log.error(f"【一进二兜底买入错误】{stock}: {str(e)}")

def buy_yje_mode(context):
    current_time = get_current_dt(context).strftime('%H:%M:%S')
    if len(g.yje_stock_list) == 0:
        log.info("【买入-一进二模式】股票池为空，跳过")
        return
    
    # 【新增】一进二竞价预计算
    g.yje_auction_scores = {}
    time_now = get_current_dt(context).strftime('%H:%M')
    # 【PTrade兼容】回测 run_daily 可能延迟到09:31执行，不跳过（与get_auction_signal一致）
    if time_now <= '09:30' or not _is_trade_env():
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

# ============================================================================
# buy：开盘总买入入口（09:28 执行）
#   按当前策略优先级顺序，逐个启动各模式的买入初始化:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① pre_buy_cleanup: 清理"僵尸持仓"（模式unknown的股票）       │
#   │    释放仓位给今日新买入                                      │
#   │ ② 按 g.priority_config 顺序执行:                            │
#   │    buy_yje_mode  - 一进二: 竞价预计算 + 监控池设置           │
#   │    buy_sb_mode   - 首板:   竞价预计算 + 监控池设置           │
#   │    handle_rzq_buy- 弱转强: 竞价预计算 + 监控池设置           │
#   │    （优先级由 update_strategy_priority_v2 按情绪动态调整）    │
#   └─────────────────────────────────────────────────────────────┘
#   注意: 这里只做"初始化"（竞价评分缓存+监控池），不直接买入；
#   真正的买入在盘中 handle_data 的 check_*_weibi_signal 里每分钟触发。
#   参数: context - 上下文
#   返回: None
# ============================================================================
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

    # 【邮件版】盘前汇总邮件（09:28 竞价预计算后发：
    #   持仓+09:27卖出计划 / 选股+09:28竞价评分买入计划 / 今日已触发卖出）
    _send_daily_summary(context, '盘前', include_trade=False)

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

# ============================================================================
# initialize_sell_conditions：开盘卖出条件初始化（按开盘涨幅分四类）
#   每天开盘（sell_check_open 09:27）为每只持仓建立卖出档案，
#   根据开盘涨幅决定当日卖出纪律:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 开盘 > +5%   → high_open      高开，止损0%，尾盘14:30清仓    │
#   │ 开盘 0~+5%   → flat_open      平开，止损-2%，10:00时限      │
#   │ 开盘 -2%~0%  → low_open       低开，止损-7%，10:00时限      │
#   │ 开盘 < -2%   → extreme_low    极端低开，立即卖出（不留）     │
#   └─────────────────────────────────────────────────────────────┘
#   首板模式（sb）特殊: 不走开盘分类，用 sb_intraday 尾盘止盈止损策略
#   （首板倾向持有到尾盘博次日溢价，见 sell_check_afternoon）
#   参数:
#     stock      - 代码
#     open_price - 开盘价
#     pre_close  - 昨收
#     context    - 上下文
#   返回: condition 卖出档案字典（写入 g.sell_conditions[stock]）
# ============================================================================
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

# ============================================================================
# sell_check_open：开盘卖出检查（09:27 执行）
#   对每只持仓在开盘瞬间做三类处理:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 首板低开 -7% → 开盘止损（首板特殊规则）                    │
#   │ ② 极端低开（开盘<-2%）→ 立即全仓卖出（initialize_sell_       │
#   │    conditions 判定为 extreme_low 类型）                      │
#   │ ③ 竞价涨停（开盘>=涨停价×0.995）→ 继续持有并标记涨停         │
#   │ ④ 其他 → 建立当日卖出档案（initialize_sell_conditions）      │
#   │    按开盘涨幅分高开/平开/低开三类，各带止损线和尾盘时限       │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None
# ============================================================================
def sell_check_open(context):
    current_data = get_current_data()
    for stock in list(sim_positions()):
        stock = str(stock)
        # T+1隔离：今日刚买入（含手工单）直接跳过（卖不掉）
        if is_today_bought(stock):
            continue
        if pos_closeable_amount(sim_positions()[stock]) == 0:
            continue
        open_price = current_data[stock].day_open
        # 【双翼凌霄方案 2026-08-06】涨幅基准用交易所 preclose（除权日正确），
        # 原 attribute_history close 在今日除权日虚高 → 开盘分类/止损判定失真
        pre_close = _get_pre_close(stock, context)
        if pre_close <= 0:
            continue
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
                    profit_pct = (open_price - pos_cost(sim_positions()[stock])) / pos_cost(sim_positions()[stock]) * 100
                    record_yje_trade_result(context, stock, profit_pct)
                order_target(stock, 0)
                g.daily_sell_records.append({'time': get_current_dt(context).strftime('%H:%M:%S'), 'stock': stock,
                                             'name': current_data[stock].name,
                                             'profit_pct': (open_price - pos_cost(sim_positions()[stock])) / pos_cost(sim_positions()[stock]) * 100 if pos_cost(sim_positions()[stock]) > 0 else 0,
                                             'amount': open_price * pos_amount(sim_positions()[stock]),
                                             'reason': '极端低开'})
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
    for stock in list(sim_positions()):
        stock = str(stock)
        # T+1隔离：今日刚买入（含手工单）直接跳过——卖不掉，避免反复触发
        # 卖出委托+卖出邮件轰炸（用户 2026-08-10）
        if is_today_bought(stock):
            continue
        if g.sell_conditions.get(stock, {}).get('is_limit_up'):
            continue
        condition = g.sell_conditions.get(stock, {})
        if not condition:
            continue
        curr_price = current_data[stock].last_price
        # 【双翼凌霄方案 2026-08-06】涨幅基准用交易所 preclose（除权日正确）
        pre_close = _get_pre_close(stock, context)
        if pre_close <= 0:
            continue
        position = sim_positions().get(stock)
        cost = pos_cost(position) if position else pre_close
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
            g.daily_sell_records.append({'time': get_current_dt(context).strftime('%H:%M:%S'), 'stock': stock,
                                         'name': current_data[stock].name,
                                         'profit_pct': profit_pct,
                                         'amount': curr_price * pos_amount(position),
                                         'reason': f'盘中止损-{mode_str}'})
            g.position_modes.pop(stock, None)
            g.sell_conditions.pop(stock, None)
            continue
        if curr_price >= current_data[stock].high_limit * 0.995:
            log.info(f"【盘中涨停-{mode_str}】{stock} 封板，持有")
            if stock not in g.sell_conditions:
                g.sell_conditions[stock] = {}
            g.sell_conditions[stock]['is_limit_up'] = True
            continue

def _calc_intraday_atr(stock, context, lookback_min=30):
    """计算当日分钟振幅均值（近似 ATR）：取当日最近 lookback_min 根分钟线的
    (high-low) 均值。不足 5 根（刚开盘样本太少）返回 None，
    调用方自动退回固定百分比回撤线。"""
    try:
        today = get_current_dt(context).strftime('%Y-%m-%d')
        df = get_price(stock, start_date=today, end_date=today,
                       frequency='1m', fields=['high', 'low'], skip_paused=True)
        if df is None or len(df) < 5:
            return None
        recent = df.tail(lookback_min)
        return float((recent['high'] - recent['low']).mean())
    except Exception:
        return None

# ============================================================================
# sell_intraday_monitor：盘中硬止损监控（每分钟执行，核心卖出逻辑）
#   【2026-08-08】新增卖出端优化（DYNAMIC_TP_ENABLED 总开关控制）：
#     ⑤ 动态止盈块：分级回落止盈 / 不赌回封 / ATR止损 / 10:00时限
#   对每只可卖持仓逐项检查，任一条件触发即卖出:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 涨停状态维护: 现价>=涨停价×0.998 → 标记涨停持有            │
#   │    同时检查封单（Tick b1_v < 1000手）→ 开板保护，立即卖出    │
#   │ ② 涨停开板恢复: 之前标记涨停但现价跌破 → 清除标记恢复监控    │
#   │ ③ 硬止损: 亏损 <= -7% → 立即卖出                            │
#   │    ★ fall_low_volume 保护: 下跌无量>=10 时暂停硬止损         │
#   │      （缩量下跌=洗盘，防止被洗出在最低点）                   │
#   │ ④ 委托失败保护: 卖出后持仓仍在 → 保留模式标签，下分钟重试    │
#   └─────────────────────────────────────────────────────────────┘
#   执行频率: handle_data 每分钟（9:30-11:30, 13:00-14:30）
#   T+1隔离: 当日买入（g.today_bought）不卖（T+1 制度限制）
#   参数: context - 上下文
#   返回: None（内部直接下单）
# ============================================================================
def sell_intraday_monitor(context):
    """
    【v2增强版】盘中实时监控止损（-7%硬止损 + 涨停开板检测 + fall_low_volume保护）
    执行频率：handle_data 每分钟调用（9:30-11:30, 13:00-14:30）
    T+1隔离：当日买入（g.today_bought）不卖
    【v2新增】fall_low_volume>=10时暂停硬止损防被洗出
    """
    current_data = get_current_data()
    current_time = get_current_dt(context).strftime('%H:%M:%S')

    for stock in list(sim_positions().keys()):
        stock = str(stock)

        # T+1隔离：今日刚买入（含手工单）不卖（卖不掉，跳过避免反复触发）
        if is_today_bought(stock):
            continue

        position = sim_positions()[stock]
        # 只有可卖持仓（closeable_amount > 0）才处理
        if pos_closeable_amount(position) <= 0:
            continue

        try:
            current_price = current_data[stock].last_price
            avg_cost = pos_cost(position)
            if avg_cost <= 0:
                continue

            profit_pct = (current_price - avg_cost) / avg_cost * 100
            mode = g.position_modes.get(stock, 'unknown')
            mode_name = {'yje': '一进二', 'sb': '首板', 'rzq': '弱转强'}.get(mode, '未知')
            high_limit = current_data[stock].high_limit
            condition = g.sell_conditions.setdefault(stock, {})

            # 涨停状态维护与开板检测（封单不足1000手立即卖出）
            if current_price >= high_limit * 0.998:
                try:
                    tick = get_current_tick(stock)
                    # 【修复】0 < b1_v < 1000：回测 tick 全 0（无L2数据），
                    # 原 `b1_v is not None and < 1000` 会把 0 当开板 → 回测涨停持仓被误清仓。
                    # 实盘真开板封单从几百手递减到 0，>0 时仍会触发；封单直接变 0 时
                    # 价格随即跌破涨停价 → 下一分钟走开板恢复逻辑，最多延迟 1 分钟。
                    if tick and tick['b1_v'] is not None and 0 < tick['b1_v'] < 1000:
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
                g.sell_conditions[stock]['day_high'] = current_price  # 封板=当日高点
                g.sell_conditions[stock].pop('limit_break_at', None)  # 回封成功，清除不赌回封计时
                if mode == 'sb':
                    if stock not in g.sb_sell_conditions:
                        g.sb_sell_conditions[stock] = {}
                    g.sb_sell_conditions[stock]['was_limit_up'] = True
                continue

            # 如果卖出档案标记为已涨停（且当前未涨停），清除标记并恢复盘中监控
            if g.sell_conditions.get(stock, {}).get('is_limit_up'):
                g.sell_conditions[stock]['is_limit_up'] = False
                g.sell_conditions[stock]['day_high'] = current_price  # 开板重置回撤基准（从开板价重新算）
                if not g.sell_conditions[stock].get('limit_break_at'):
                    g.sell_conditions[stock]['limit_break_at'] = current_time  # 记录开板时刻（不赌回封计时起点）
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
                send_trade_email(f"【卖出·盘中止损】{stock}({current_data[stock].name})",
                                 f"{current_data[stock].name}({stock}) | 盈亏{profit_pct:.2f}% | 回笼{current_price * pos_amount(position):.0f}元 | {mode_name} | 触发-7%硬止损")
                g.daily_sell_records.append({'time': current_time, 'stock': stock,
                                             'name': current_data[stock].name,
                                             'profit_pct': profit_pct,
                                             'amount': current_price * pos_amount(position),
                                             'reason': '盘中止损'})

                # 【新增】委托失败保护
                if stock in sim_positions() and pos_amount(sim_positions()[stock]) > 0:
                    log.info(f"【盘中委托失败】{stock} 持仓仍在，保留模式标签")
                else:
                    g.position_modes.pop(stock, None)
                    g.sell_conditions.pop(stock, None)
                    g.sb_sell_conditions.pop(stock, None)
                    record_sell_result(context, stock, profit_pct, '盘中-7%硬止损')
                continue

            # ============================================================
            # 【卖出端优化 2026-08-08】动态止盈块（总开关 DYNAMIC_TP_ENABLED）
            #   ① 分级回落止盈  ② 不赌回封  ③ ATR止损  ④ 10:00时限
            #   仅 yje/rzq（首板走 sb_intraday 尾盘策略，不套用）
            # ============================================================
            if DYNAMIC_TP_ENABLED and mode in ('yje', 'rzq'):
                pre_close = _get_pre_close(stock, context)
                if pre_close > 0:
                    # 日内高点追踪（分钟级）
                    day_high = condition.get('day_high', current_price)
                    if current_price > day_high:
                        day_high = current_price
                        condition['day_high'] = day_high
                    day_high_pct = (day_high - pre_close) / pre_close * 100
                    hm = current_time[:5]

                    # ① 分级回撤线（早盘动态止盈）：09:45 前宽松档防洗盘，之后按冲高力度分级
                    trail_dist = None
                    if TRAIL_ENABLED:
                        if hm < TRAIL_ACTIVATE_TIME:
                            if day_high_pct >= 3.0:
                                trail_dist = TRAIL_EARLY_DIST
                        else:
                            for _th, _td in TRAIL_TIERS:
                                if day_high_pct >= _th:
                                    trail_dist = _td
                                    break

                    # ③ ATR止损：从高点回撤 k×ATR，随波动率自适应
                    atr_dist_pct = None
                    if ATR_STOP_ENABLED:
                        _atr = _calc_intraday_atr(stock, context, ATR_LOOKBACK_MIN)
                        if _atr and day_high > 0:
                            atr_dist_pct = _atr * ATR_MULT / day_high * 100

                    sell_reason = None
                    if day_high > 0:
                        retrace_pct = (day_high - current_price) / day_high * 100
                        # 两条线并存，谁先触发谁卖（取较紧者主导）
                        if trail_dist is not None and atr_dist_pct is not None and atr_dist_pct < trail_dist:
                            trail_dist = None
                        if trail_dist is not None and retrace_pct >= trail_dist:
                            sell_reason = f'动态止盈(冲高{day_high_pct:.1f}%回落{retrace_pct:.1f}%>线{trail_dist:.1f}%)'
                        elif atr_dist_pct is not None and retrace_pct >= atr_dist_pct:
                            sell_reason = f'ATR止损(回落{retrace_pct:.1f}%>{ATR_MULT}×ATR线{atr_dist_pct:.1f}%)'

                    # ② 不赌回封：开板后观察窗口内未回封 → 到点就走
                    if NO_RE_SEAL_ENABLED and sell_reason is None:
                        _break_at = condition.get('limit_break_at')
                        if _break_at:
                            try:
                                _bh, _bm = int(_break_at[:2]), int(_break_at[3:5])
                                _nh, _nm = int(current_time[:2]), int(current_time[3:5])
                                _elapsed = (_nh * 60 + _nm) - (_bh * 60 + _bm)
                                if _elapsed >= NO_RE_SEAL_WINDOW_MIN:
                                    sell_reason = f'不赌回封(开板{_elapsed}分钟未回封)'
                            except Exception:
                                pass

                    # ④ 10:00 时限真正执行（14:30 由 sell_check_afternoon 负责，不重复）
                    if TIME_EXIT_ENABLED and sell_reason is None:
                        _te = condition.get('time_exit')
                        if _te and ':' in _te and _te < '12:00' and hm >= _te:
                            sell_reason = f'时限退出({_te})'

                    if sell_reason:
                        log.info(f"【动态止盈-{mode_name}】{current_time} | {stock} | 盈亏:{profit_pct:.2f}% | {sell_reason}")
                        order_target_value(stock, 0)
                        send_trade_email(f"【卖出·动态止盈】{stock}({current_data[stock].name})",
                                         f"{current_data[stock].name}({stock}) | 盈亏{profit_pct:.2f}% | 回笼{current_price * pos_amount(position):.0f}元 | {mode_name} | {sell_reason}")
                        g.daily_sell_records.append({'time': current_time, 'stock': stock,
                                                     'name': current_data[stock].name,
                                                     'profit_pct': profit_pct,
                                                     'amount': current_price * pos_amount(position),
                                                     'reason': sell_reason})
                        if stock in sim_positions() and pos_amount(sim_positions()[stock]) > 0:
                            log.info(f"【动态止盈委托失败】{stock} 持仓仍在，保留模式标签")
                        else:
                            g.position_modes.pop(stock, None)
                            g.sell_conditions.pop(stock, None)
                            g.sb_sell_conditions.pop(stock, None)
                            record_sell_result(context, stock, profit_pct, sell_reason)
                        continue

        except Exception as e:
            log.error(f"【盘中卖出监控错误】{stock}: {str(e)}")



# ============================================================================
# monitor_limit_up_stocks：涨停封单监控（炸板保护，每分钟执行）
#   核心思想：涨停股最怕"炸板"（封单被砸开）。封单量是封板强度的
#   直接指标——封单快速减少说明大资金正在撤单/出货。
#   三级响应:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 封单 < 1000手  → 炸板保护: 立即全仓卖出（不犹豫）            │
#   │ 1000~5000手   → 预警: 只打日志，密切监控                    │
#   │ 封单 >= 5000手 → 正常持有                                    │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None
#   注意: 依赖 L2 Tick（get_current_tick），回测中封单恒为0
#         → 回测里该保护不生效（实盘才有意义）
# ============================================================================
def monitor_limit_up_stocks(context):
    """
    【新增】实时监控持仓涨停股票的封单量
    每分钟执行，扫描所有标记为涨停持有的股票
    封单<1000手：立即卖出（炸板保护）
    1000<=封单<5000：预警日志
    封单>=5000：正常持有
    """
    current_data = get_current_data()
    current_time = get_current_dt(context).strftime('%H:%M:%S')

    for stock in list(sim_positions().keys()):
        stock = str(stock)

        # 只监控标记为涨停持有的股票
        if not g.sell_conditions.get(stock, {}).get('is_limit_up'):
            continue

        # 获取tick数据检查封单
        try:
            tick = get_current_tick(stock)
            # 【修复】封单 >0 才处理：回测 tick 全 0（无L2数据），0 视为缺失跳过，
            # 避免回测中所有涨停持仓被炸板保护误清仓
            if tick and tick.get('b1_v', 0) > 0:
                fengdan = tick['b1_v']

                if fengdan < 1000:
                    # 【炸板保护】封单不足1000手，立即全仓卖出
                    position = sim_positions().get(stock)
                    if position and pos_closeable_amount(position) > 0:
                        mode = g.position_modes.get(stock, '未知')
                        mode_name = {'yje':'一进二','sb':'首板','rzq':'弱转强'}.get(mode, mode)
                        profit_pct = (current_data[stock].last_price - pos_cost(position)) / pos_cost(position) * 100

                        log.info(f"【炸板保护-紧急卖出】{current_time} | {stock}({current_data[stock].name}) | "
                                f"模式:{mode_name} | 封单:{fengdan}手<1000 | 盈亏:{profit_pct:.2f}% | 立即全仓卖出！")

                        order_target(stock, 0)
                        send_trade_email(f"【卖出·炸板保护】{stock}({current_data[stock].name})",
                                         f"{current_data[stock].name}({stock}) | 封单{fengdan}手<1000 | 盈亏{profit_pct:.2f}% | 回笼{current_data[stock].last_price * pos_amount(position):.0f}元 | 紧急卖出")
                        g.daily_sell_records.append({'time': current_time, 'stock': stock,
                                                     'name': current_data[stock].name,
                                                     'profit_pct': profit_pct,
                                                     'amount': current_data[stock].last_price * pos_amount(position),
                                                     'reason': '炸板保护'})

                        # 清理状态
                        if stock not in sim_positions() or pos_amount(sim_positions()[stock]) == 0:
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
    current_time = get_current_dt(context).strftime('%H:%M:%S')

    cleared = 0
    for stock in list(sim_positions().keys()):
        stock = str(stock)
        position = sim_positions().get(stock)
        if not position or pos_closeable_amount(position) <= 0:
            continue

        mode = g.position_modes.get(stock, 'unknown')

        # 只清理僵尸持仓（模式为'unknown'）
        if mode == 'unknown':
            log.info(f"【仓位清理-僵尸持仓】{current_time} | {stock} 模式未知，开盘卖出释放仓位")
            order_target(stock, 0)
            if stock not in sim_positions() or pos_amount(sim_positions()[stock]) == 0:
                g.position_modes.pop(stock, None)
                g.sell_conditions.pop(stock, None)
                g.sb_sell_conditions.pop(stock, None)
            cleared += 1

    if cleared > 0:
        log.info(f"【仓位预清理完成】释放{cleared}只僵尸持仓，当前持仓:{len(sim_positions())}只")


# ============================================================================
# sell_1030_half_position：10:30 半仓止盈（进阶版）
#   核心思想：打板股持有到 10:30 还没涨停，说明今日走弱概率大，
#   先落袋一半锁定利润，留一半博下午反抽。
#   规则:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 只处理昨日持仓（T+1隔离，当日买入不可卖）                  │
#   │ ② 10:30 已封板 → 保护持有（不卖半仓）:                       │
#   │    首板涨停   → 保护到尾盘博次日溢价                         │
#   │    一进二涨停 → 保护博连板                                   │
#   │    弱转强涨停 → 保护博连板                                   │
#   │ ③ 10:30 未涨停 → 卖出可卖持仓的 50%（半仓止盈）              │
#   │ ④ 每只股票当天只执行一次（half_sold_1030 集合防重复）        │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None
# ============================================================================
def sell_1030_half_position(context):
    """
    【进阶版】10:30半仓止盈：仅对未涨停的昨日持仓执行
    首板涨停→保护到尾盘博次日溢价；一进二/弱转强涨停→保护博连板
    """
    current_data = get_current_data()
    current_time = get_current_dt(context)
    hour = current_time.hour
    minute = current_time.minute
    if not (hour == 10 and minute == 30):
        return
    if not hasattr(g, 'half_sold_1030'):
        g.half_sold_1030 = set()
    
    for stock in list(sim_positions().keys()):
        stock = str(stock)
        mode = g.position_modes.get(stock, 'unknown')
        if mode not in ['yje', 'sb', 'rzq']:
            continue
        if stock in g.half_sold_1030:
            continue
            
        position = sim_positions().get(stock)
        if not position or pos_amount(position) == 0:
            continue

        # T+1隔离：今日刚买入（含手工单）不卖（卖不掉，跳过避免反复触发）
        if is_today_bought(stock):
            continue
        if pos_closeable_amount(position) == 0:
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
        half_amount = (pos_closeable_amount(position) // 2 // 100) * 100
        
        if half_amount >= 100:
            mode_name = {'yje': '一进二', 'rzq': '弱转强', 'sb': '首板'}.get(mode, mode)
            target_amount = pos_amount(position) - half_amount
            try:
                stock_name = get_security_info(stock).display_name
            except:
                stock_name = '未知'
            log.info(f"【10:30半仓止盈-{mode_name}】{stock}({stock_name}) 10:30未涨停，"
                    f"卖出可卖持仓{half_amount}股（可卖{pos_closeable_amount(position)}股），"
                    f"目标持仓{target_amount}股（含当日{pos_amount(position) - pos_closeable_amount(position)}股保留）")
            order_target(stock, target_amount)
            g.half_sold_1030.add(stock)
# ============================================================================
# sell_check_afternoon：尾盘卖出检查（14:30，每日收盘清仓主逻辑）
#   核心思想：打板策略是"隔日超短"，原则上不过夜——
#   尾盘未涨停的持仓一律卖出（无论盈亏），把资金留给次日新机会。
#   规则:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① T+1 隔离: 当日买入的股票不卖（closeable_amount=0 或        │
#   │    在 g.today_bought 中）                                    │
#   │ ② 尾盘已封板（>=涨停价×0.995）→ 持有过夜:                   │
#   │    首板博次日溢价，一进二/弱转强博连板                       │
#   │ ③ 尾盘未封板 → 全部卖出（止盈/止损都走）                    │
#   │ ④ 委托失败保护: 卖出后持仓仍在 → 保留模式标签等待重试        │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None
# ============================================================================
def sell_check_afternoon(context):
    current_data = get_current_data()
    current_time = get_current_dt(context)
    hour = current_time.hour
    minute = current_time.minute
    if not (hour == 14 and minute >= 30):
        return
    for stock in list(sim_positions()):
        stock = str(stock)
        mode = g.position_modes.get(stock, 'unknown')
        if mode not in ['yje', 'rzq', 'sb']:
            continue
        position = sim_positions().get(stock)
        if not position:
            continue

        # 【新增】T+1检查：当日买入不可卖
        if pos_closeable_amount(position) <= 0:
            log.info(f"【尾盘跳过-T+1】{stock} 当日买入(closeable_amount=0)，不卖出")
            continue

        # 【新增】当日买入标记检查（双重保险，实盘含手工单 today_amount）
        if is_today_bought(stock):
            log.info(f"【尾盘跳过-T+1】{stock} 今日刚买入(today_amount>0)，不卖出")
            continue
        curr_price = current_data[stock].last_price
        high_limit = current_data[stock].high_limit
        cost = pos_cost(position)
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
        send_trade_email(f"【卖出·尾盘清仓】{stock}({current_data[stock].name})",
                         f"{current_data[stock].name}({stock}) | 盈亏{profit_pct:.2f}% | 回笼{curr_price * pos_amount(position):.0f}元 | {mode_str}")
        g.daily_sell_records.append({'time': current_time.strftime('%H:%M:%S'), 'stock': stock,
                                     'name': current_data[stock].name,
                                     'profit_pct': profit_pct,
                                     'amount': curr_price * pos_amount(position),
                                     'reason': '尾盘清仓'})

        # 【新增】委托后检查：如果持仓仍在（委托失败），保留模式标签
        if stock in sim_positions() and pos_amount(sim_positions()[stock]) > 0:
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

# ============================================================================
# check_concept_implosion：概念炸板风控（板块性退潮预警）
#   核心思想：打板最怕"板块性退潮"——一个题材整体熄火时，
#   同概念多只股票同时炸板，持仓的个股大概率跟着完蛋。
#   与其等自己的股跌到止损线，不如在板块崩盘信号出现时抢先离场。
#   判定逻辑:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 统计每个概念下"今日摸过涨停但当前未封住"的持仓股数量       │
#   │    （炸板 = 最高价>=涨停价×0.998 且 现价<涨停价×0.995）      │
#   │ ② 同一概念炸板数 >= 3 只 → 触发"概念炸板风控"               │
#   │ ③ 批量卖出该概念下的全部持仓（一进二/首板走记录，其他直卖）  │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None
#   注意: 这是"板块级"风控，优先级高于个股止损——
#         信号出现就清仓，不等 -7% 止损线
# ============================================================================
def check_concept_implosion(context):
    try:
        current_data = get_current_data()
        holdings = [str(s) for s in sim_positions().keys()]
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
                                           EXCLUDE_CONCEPTS]
            except:
                continue
        if not holding_concepts:
            return
        concept_implosion = {}
        date_str = get_current_dt(context).strftime('%Y-%m-%d')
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
                        if stock in sim_positions():
                            mode = g.position_modes.get(stock, 'unknown')
                            log.info(f"【炸板卖出】{stock} ({concept}) [{mode}]")
                            # 【邮件版·模拟仓】order_target = 模拟卖出（_sim_sell），不产生真实委托
                            # 【修复】三模式统一：先算盈亏/金额 → 模拟卖出 → 汇总记录 + 实时邮件
                            #   （顺序必须"先算再卖"：order_target 全卖后 sim_positions 里已无该股，
                            #    再读 pos_cost/pos_amount 会 KeyError → 记录丢失 + 模式标签残留）
                            sell_price = current_data[stock].last_price
                            pos = sim_positions()[stock]
                            profit_pct = (sell_price - pos_cost(pos)) / pos_cost(pos) * 100 if pos_cost(pos) > 0 else 0
                            sell_value = sell_price * pos_amount(pos)
                            if mode == 'yje':
                                order_target(stock, 0)
                                g.daily_sell_records.append({'time': get_current_dt(context).strftime('%H:%M:%S'), 'stock': stock,
                                                             'name': current_data[stock].name,
                                                             'profit_pct': profit_pct,
                                                             'amount': sell_value,
                                                             'reason': f'概念炸板({concept})'})
                                send_trade_email(f"【卖出·概念炸板】{stock}({current_data[stock].name})",
                                                 f"{current_data[stock].name}({stock}) | 概念炸板({concept}) | 盈亏{profit_pct:.2f}% | 回笼{sell_value:.0f}元 | 一进二")
                                record_yje_trade_result(context, stock, profit_pct)
                            elif mode == 'sb':
                                record_sb_sell(context, stock, f'概念炸板({concept})', sell_price)
                            else:
                                order_target(stock, 0)
                                g.daily_sell_records.append({'time': get_current_dt(context).strftime('%H:%M:%S'), 'stock': stock,
                                                             'name': current_data[stock].name,
                                                             'profit_pct': profit_pct,
                                                             'amount': sell_value,
                                                             'reason': f'概念炸板({concept})'})
                                send_trade_email(f"【卖出·概念炸板】{stock}({current_data[stock].name})",
                                                 f"{current_data[stock].name}({stock}) | 概念炸板({concept}) | 盈亏{profit_pct:.2f}% | 回笼{sell_value:.0f}元 | 弱转强")
                            g.position_modes.pop(stock, None)
                            g.sell_conditions.pop(stock, None)
    except Exception as e:
        log.error(f"【炸板监控错误】{str(e)}")

# ============================================================================
# 第八部分：持仓管理与日志（已添加仓位分布打印）
# ============================================================================

def print_position_info(context):
    all_value = portfolio_total_value(context)
    current_data = get_current_data()
    log.info("========== 持仓信息（三模块）==========")
    mode_label = {'yje': '一进二', 'rzq': '弱转强', 'sb': '首板'}
    sb_positions = []
    other_positions = []
    for position in list(sim_positions().values()):
        securities = str(pos_security(position))
        mode = g.position_modes.get(securities, 'unknown')
        if mode == 'sb':
            sb_positions.append(position)
        else:
            other_positions.append(position)
    
    # 新增：显示各模式资金占比
    total_value = portfolio_total_value(context)
    rzq_value = sum(pos_value(pos) for pos in sim_positions().values() 
                   if g.position_modes.get(str(pos_security(pos))) == 'rzq')
    yje_value = sum(pos_value(pos) for pos in sim_positions().values() 
                   if g.position_modes.get(str(pos_security(pos))) == 'yje')
    sb_value = sum(pos_value(pos) for pos in sim_positions().values() 
                  if g.position_modes.get(str(pos_security(pos))) == 'sb')
    
    log.info(f"【仓位分布】弱转强:{rzq_value/total_value*100:.1f}% | "
             f"一进二:{yje_value/total_value*100:.1f}% | "
             f"首板:{sb_value/total_value*100:.1f}%")
    
    if sb_positions:
        log.info(f"【首板持仓】共{len(sb_positions)}只:")
        for position in sb_positions:
            securities = str(pos_security(position))
            cost = pos_cost(position)
            price = pos_price(position)
            ret = 100 * (price / cost - 1)
            value = pos_value(position)
            amount = pos_amount(position)
            was_hl = g.sb_sell_conditions.get(securities, {}).get('was_limit_up', False)
            status = "已封板" if was_hl else "未涨停"
            log.info(f"  {securities}({get_security_info(securities).display_name}) [{status}]")
            log.info(f"    成本:{cost:.2f} 现价:{price:.2f} 收益:{ret:.2f}% 市值:{value:.2f}元")
    if other_positions:
        log.info(f"【其他持仓】共{len(other_positions)}只:")
        for position in other_positions:
            securities = str(pos_security(position))
            cost = pos_cost(position)
            price = pos_price(position)
            ret = 100 * (price / cost - 1)
            value = pos_value(position)
            amount = pos_amount(position)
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

# ============================================================================
# daily_reset：每日重置（15:05 收盘后执行）
#   清理当日全部临时状态，为次日交易做准备:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ ① 统计当日买入失败/一进二近3日胜率/首板交易汇总              │
#   │ ② 清理: 模式标签/卖出档案只保留仍在持仓的股票                │
#   │ ③ 重置: 半仓标记/失败名单/开盘价缓存/今日买入记录/竞价缓存   │
#   │ ④ 归档: 当日买入记录 → buy_history（历史统计用）             │
#   │ ⑤ 清理 ZRZQ 过期监控股（超过11天）                           │
#   └─────────────────────────────────────────────────────────────┘
#   参数: context - 上下文
#   返回: None
# ============================================================================
def daily_reset(context):
    current_positions = set([str(s) for s in sim_positions().keys()])
    yje_f = sum(1 for s in g.failed_buy_list if str(s) in [str(x) for x in g.yje_stock_list])
    rzq_f = sum(1 for s in g.failed_buy_list if str(s) in [str(x) for x in g.rzq_stock_list])
    sb_f = sum(1 for s in g.failed_buy_list if str(s) in [str(x) for x in g.sb_stock_list])
    if g.failed_buy_list:
        log.info(f"【当日统计】买入失败:{len(g.failed_buy_list)}只 (一进二:{yje_f} 弱转强:{rzq_f} 首板:{sb_f})")
    if g.yje_trade_stats:
        recent_3d = [t for t in g.yje_trade_stats if (get_current_dt(context).date() - t['date']).days <= 3]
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
    g.buy_email_batch = []        # 【邮件版】买入邮件汇总缓冲清空（防串日）
    g.buy_email_batch_minute = None
    g.rzq_auction_scores = {}
    g.rzq_weibi_bought = []
    # 【邮件版】竞价采集缓存清空（次日盘前 build_auction_watch_pool 重建，防串日）
    g.auction_cache = {}
    g.auction_watch_pool = []
    try:
        cleanup_zrzq_expired_stocks(context)
    except Exception as e:
        log.error(f"【daily_reset】ZRZQ清理错误: {e}")
    # 【实盘版】在途挂单清理（收盘自动撤单，次日全新；未结清的已在上一步告警人工核对）
    g.pending_trades = {}
    g.rebuy_wait = {}           # 撤单重买标记：次日清空（新交易日重新开始）

    # 【邮件版】模拟持仓现价每日更新（用当日收盘价，持仓邮件显示真实盈亏）
    # 【实盘版】跳过：sim_positions 直接读真实账户（柜台6s同步），无需模拟账本
    if not _is_trade_env():
        try:
            sim_codes = list(getattr(g, 'sim_positions_raw', {}).keys())
            if sim_codes:
                close_df = get_price(sim_codes, end_date=get_current_dt(context).strftime('%Y-%m-%d'),
                                     frequency='1d', fields=['close'], count=1)
                if close_df is not None and not close_df.empty and 'code' in close_df.columns:
                    for code, info in g.sim_positions_raw.items():
                        row = close_df[close_df['code'] == code]
                        if not row.empty:
                            c = float(row['close'].iloc[-1])
                            if c > 0:
                                info['price'] = c
        except Exception as e:
            log.error(f"【邮件版】持仓价格更新异常: {e}")

    # 【邮件版】盘尾汇总邮件（今日选股 + 今日买入 + 今日卖出 + 收盘持仓）
    _send_daily_summary(context, '盘尾')

    # 【修复】买入记录归档移到盘尾邮件之后（原来在邮件前清空 →
    # 盘尾邮件的【今日买入】块恒为"今日无买入"）
    if hasattr(g, 'buy_records'):
        for stock, record in g.buy_records.items():
            g.buy_history.append(record)
        log.info(f"【当日统计】买入记录归档: {len(g.buy_records)}条")
        g.buy_records = {}

    # 【邮件版】卖出记录归档后清空（供次日汇总邮件）
    g.daily_sell_records = []

    # 【邮件版】T+1 恢复：昨日持仓次日全部可卖
    # 【实盘版】跳过：真实账户 T+1 由柜台管理（enable_amount 字段）
    if not _is_trade_env():
        for info in getattr(g, 'sim_positions_raw', {}).values():
            info['closeable'] = info['amount']



    log.info(f"【每日重置】完成，当前持仓: {len(current_positions)}只")

# ============================================================================
# 第九部分：初始化（四模块）
# ============================================================================

def _master_morning(context):
    """09:25 合并任务：选股 → 开盘分类(卖出) → 买入初始化 → 盘前汇总邮件。
    每步之间打印确认日志，便于核对选股/卖出/买入是否执行。
    【修复 2026-08-05】原 09:26 选股 / 09:27 分类 / 09:28 买入 三个 run_daily 合并：
      ① 回测 run_daily 延迟问题（09:28→09:31）自然消除（任务内串行，选完即买）；
      ② 定时任务数量压缩（实盘 5 个上限内更宽裕）；
      ③ 提前到 09:25（竞价 09:25 结束，数据齐）——接近聚宽原版 09:25:45，
         给选股+竞价预计算留缓冲，避免拖过 09:30 实盘跳过竞价评分。
    时序说明：开盘价 09:25 已定，选股完成后立即分类/买入初始化，与原时序无实质差异。"""
    t0 = dt.datetime.now()
    t_last = t0

    # 【实盘版·资金分账】开盘先对齐真实账户持仓（模拟账本=真实，仓位/卖出判断才正确）
    try:
        _sync_initial_positions(context)
    except Exception as e:
        log.error(f"【09:25】真实持仓同步异常: {e}")
    # 【性能优化】选股阶段开始时刷新实时快照共享缓存
    _reset_cd_cache()
    log.info(f"========== 【09:25 任务开始】选股→开盘分类→买入初始化→盘前邮件 ==========")
    try:
        get_stock_list_v2(context)
        t1 = dt.datetime.now()
        log.info(f"【选股完成】一进二:{len(g.yje_stock_list)}只 弱转强:{len(g.rzq_stock_list)}只 "
                 f"首板:{len(g.sb_stock_list)}只 主动弱转强:{len(g.zrzq_stock_list)}只 | "
                 f"情绪:{g.sentiment_cache.get('phase', 'unknown')} | 优先级:{g.priority_config} | "
                 f"耗时{(t1 - t_last).total_seconds():.1f}秒")
        t_last = t1
    except Exception as e:
        log.error(f"【09:25】选股异常: {e}")
    try:
        sell_check_open(context)
        t2 = dt.datetime.now()
        log.info(f"【开盘分类完成】持仓{len(sim_positions())}只，当日卖出记录{len(g.daily_sell_records)}条"
                 f"（卖出明细见上方日志）| 耗时{(t2 - t_last).total_seconds():.1f}秒")
        t_last = t2
    except Exception as e:
        log.error(f"【09:25】开盘分类异常: {e}")
    try:
        buy(context)   # 竞价预计算 + 四模式监控池初始化 + 盘前汇总邮件
        t3 = dt.datetime.now()
        log.info(f"【买入初始化完成】竞价预计算完毕，盘前汇总邮件已发送 | "
                 f"耗时{(t3 - t_last).total_seconds():.1f}秒")
    except Exception as e:
        log.error(f"【09:25】买入初始化异常: {e}")
    # 【日志】流水线完成汇总块（四池 + 总耗时，一眼看全）
    log.info("========== 盘前流水线完成 ==========")
    log.info(f"四池 | 一进二:{len(g.yje_stock_list)}只 | 弱转强:{len(g.rzq_stock_list)}只 | "
             f"首板:{len(g.sb_stock_list)}只 | ZRZQ:{len(g.zrzq_stock_list)}只 | "
             f"情绪:{g.sentiment_cache.get('phase', 'unknown')} | 优先级:{g.priority_config} | "
             f"总耗时{(dt.datetime.now() - t0).total_seconds():.1f}秒")

def _daily_end(context):
    """实盘 14:55 合并任务：成交同步 + 持仓打印 + 日终重置（原两个 run_daily 压缩，
    顺序与原主调度 14:55 分支一致）。"""
    # 【实盘版】收盘前最后一次成交同步 + 未结清在途挂单告警（需人工确认撤单/成交）
    try:
        _sync_ledger_from_trades()
    except Exception as e:
        log.error(f"【14:55】成交同步异常: {e}")
    pending = getattr(g, 'pending_trades', {})
    if pending:
        for sec, pinfo in list(pending.items()):
            log.warning(f"【收盘在途挂单】{sec} {pinfo['side']} 委托{pinfo['order_id']}"
                        f" 未成交/未结清，收盘自动撤单，请实盘终端人工核对")
    try:
        print_position_info(context)
    except Exception as e:
        log.error(f"【14:55】持仓打印异常: {e}")
    try:
        daily_reset(context)
    except Exception as e:
        log.error(f"【14:55】日终重置异常: {e}")

# ============================================================================
# initialize：策略初始化（PTrade 启动时调用一次）
#   职责:
#   1. 回测设置: 成交不限制(UNLIMITED) + 佣金万3最低5元 + 固定滑点0.005
#      （这三个函数仅回测可用，实盘跳过——API文档确认）
#   2. 全局参数: g.max_positions=8（总持仓上限）、position_ratio=1.0
#      单票金额统一 = 全仓 × 1/8 = 12.5% 总资金（max_positions/yje 分母均为8）
#   3. 四模式参数:
#      - 一进二: 最多8只，监控池20只
#      - 弱转强: 50%资金硬上限，最多4只（与ZRZQ共享）
#      - 首板:   37.5%资金上限，最多3只
#      - ZRZQ:   首板后2-8天平台整理，优先买入
#   4. 情绪/风控状态: sentiment_cache / priority_config / 各种监控标记
#   5. 定时任务（PTrade 上限5个，实盘/回测分开挂载）:
#      - 回测: 7个 run_daily（无数量限制）
#      - 实盘: 2个 run_interval（主调度60s + 竞价采集10s）
#   参数: context - 上下文
#   返回: None
# ============================================================================
def initialize(context):
    g._ctx = context   # 【实盘版】缓存 context（sim_positions 等无参函数读真实账户用）
    if not _is_trade_env():
        # 【PTrade兼容】set_limit_mode/set_commission/set_fixed_slippage 仅回测模块可用（API文档确认），实盘跳过
        set_limit_mode('UNLIMITED')
        set_commission(commission_ratio=0.0003, min_commission=5.0, type='STOCK')
        set_fixed_slippage(fixedslippage=0.005)
    # ---- 通用参数 ----
    g.max_positions = 8
    g.position_ratio = 1.0
    g.jqfactor = 'VOL5'
    g.sort = True
    # ---- 一进二参数 ----
    g.yje_max_positions = 8
    g.yje_stock_list = []
    g.yje_pending_list = []
    g.yje_weibi_bought = []
    g.yje_trade_stats = []
    g.yje_strength_scores = {}
    g.yje_auction_scores = {}       # 【新增】一进二竞价评分缓存
    # ---- 弱转强参数（含ZRZQ共享50%） ----
    g.rzq_stock_list = []
    g.rzq_max_ratio = 0.50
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
    g.sb_buy_max_positions = 3
    g.sb_max_ratio = 0.375
    g.sb_stock_list = []
    g.sb_pending_list = []
    g.sb_bought_list = []
    g.sb_weibi_bought = []
    g.sb_trade_log = []
    g.sb_sell_conditions = {}
    g.buy_records = {}  # 【新增】当日买入记录
    g.buy_email_batch = []        # 【新增】买入邮件分钟级汇总缓冲
    g.buy_email_batch_minute = None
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
    # ---- 【邮件版·模拟盘】模拟账户 ----
    g.sim_cash = SIM_INIT_CASH
    g.sim_positions_raw = {}
    g.pending_trades = {}       # 【实盘版】在途挂单（下单记 pending，成交后按真实价入账）
    g.rebuy_wait = {}           # 【实盘版】撤单重买标记（分钟戳：本分钟撤过单 → 下分钟重买）
    g.daily_sell_records = []   # 今日卖出记录（每日汇总邮件用）
    # ---- 【实盘竞价采集】预置池与缓存（盘前 build_auction_watch_pool 填充） ----
    g.auction_watch_pool = []
    g.auction_cache = {}
    # ---- 定时任务 ----
    # PTrade定时任务上限5个（run_daily+run_interval累计）：
    #   实盘 → 4个run_daily + 可选1个run_interval采集 = 5个（上限内）
    #   回测 → 4个run_daily（回测无数量限制）
    # 【修复 2026-08-05】实盘主调度从 run_interval 改为 run_daily：
    #   实盘验证（8-04 凌晨服务器重启拉起）run_interval 跨夜挂载后 09:15-09:30 未触发，
    #   导致 09:26 选股/09:28 盘前邮件全缺失、全天空仓。run_daily 按交易日历可靠触发。
    #   同时将 选股 / 开盘分类 / 买入初始化 合并为 _master_morning 一个任务（09:25 起，
    #   回测 run_daily 延迟 09:28→09:31 的问题也随之消除，选完即买）。
    #   实盘/回测统一同一流水线，每步有进度+耗时日志。
    if is_trade():
        try:
            run_daily(context, _master_morning, '09:25')   # 选股+开盘分类+买入初始化+盘前邮件（09:25竞价结束即开始）
            run_daily(context, sell_1030_half_position, '10:30')
            run_daily(context, sell_check_afternoon, '14:30')
            run_daily(context, _daily_end, '14:55')        # print_position_info + daily_reset
        except Exception as e:
            log.warning(f"【定时任务】run_daily挂载失败: {e}")
        # 竞价采集：仅开关开启时挂载（默认关 → 不占用定时任务名额）
        if AUCTION_COLLECT_ENABLED:
            try:
                run_interval(context, auction_snapshot_collector, seconds=60,
                             interval_timer_ranges='09:15-09:25')
            except Exception as e:
                log.warning(f"【定时任务】竞价采集挂载失败: {e}")
    else:
        run_daily(context, _master_morning, '09:25')       # 与实盘同一合并任务
        run_daily(context, sell_1030_half_position, '10:30')
        run_daily(context, sell_check_afternoon, '14:30')
        run_daily(context, _daily_end, '14:55')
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

def before_trading_start(context, data=None):
    """盘前准备（PTrade回调签名带data参数，留空避免与09:25 run_daily重复执行）
    【修复】实盘盘前预置竞价采集池（09:15-09:25 轮询对象，昨日数据即可构建）"""
    current_time = get_current_dt(context).strftime('%H:%M:%S')
    log.info(f"========== 盘前准备（{current_time}）==========")
    log.info("【盘前】09:25将通过run_daily执行选股，此处跳过避免重复")
    if _is_trade_env():
        try:
            build_auction_watch_pool(context)
        except Exception as e:
            log.error(f"【盘前】竞价采集池构建异常: {e}")

# ============================================================================
# handle_data：盘中主循环（每分钟执行一次，PTrade 核心回调）
#   按固定顺序调度全部盘中监控逻辑，每个模块独立 try/except
#   防止单个模块异常拖垮整个循环:
#   ┌─────────────────────────────────────────────────────────────┐
#   │ 1. 一进二委比监控   check_weibi_signal（五维+委比双通道）     │
#   │ 2. 一进二兜底买入   check_compatibility_buy（8%涨幅通道）     │
#   │ 3. 首板五维监控     check_sb_weibi_signal（核心买入）         │
#   │ 4. 首板兜底买入     check_sb_compatibility_buy（7%通道）      │
#   │ 5. 弱转强五维监控   check_rzq_weibi_signal（含ZRZQ优先）      │
#   │ 6. 弱转强兜底买入   check_rzq_compatibility_buy               │
#   │ 7. 实时卖出监控     sell_realtime_monitor（开盘分类止损）     │
#   │ 8. 概念炸板风控     check_concept_implosion（板块级预警）     │
#   │ 9. 盘中硬止损       sell_intraday_monitor（-7%+无量保护）     │
#   │ 10. 涨停封单监控    monitor_limit_up_stocks（炸板保护）       │
#   └─────────────────────────────────────────────────────────────┘
#   执行时段: 9:30-11:30 上午 + 13:00-14:30 下午（14:30后交给
#   sell_check_afternoon 尾盘清仓）
#   参数: context - 上下文 | data - 行情数据（PTrade回调签名，未使用）
#   返回: None
# ============================================================================
def handle_data(context, data):
    """
    【v2】盘中主循环函数 - 每分钟执行一次
    负责调用各模式的实时监控逻辑（首板五维评分、一进二委比监控等）
    【性能监控】每分钟开头计时，结尾打印本分钟总耗时（>60秒会警告）
    """
    _t0 = dt.datetime.now()
    current_time = get_current_dt(context)
    hour = current_time.hour
    minute = current_time.minute

    # 【买入邮件汇总】分钟切换 → 发送上一分钟的买入汇总邮件（同分钟多笔合并一封）
    # 放在交易时间闸之前：11:30→13:00、14:30 收尾的批次也能在下一分钟发出
    try:
        bm = getattr(g, 'buy_email_batch_minute', None)
        if getattr(g, 'buy_email_batch', None) and bm is not None and bm != (hour, minute):
            _flush_buy_emails()
    except Exception:
        pass

    # 只在交易时间内执行监控 (9:30-11:30, 13:00-14:30)
    is_morning = (hour == 9 and minute >= 30) or (hour == 10) or (hour == 11 and minute <= 30)
    is_afternoon = (hour == 13) or (hour == 14 and minute <= 30)

    if not (is_morning or is_afternoon):
        return

    # 【性能优化】每分钟开始刷新实时快照共享缓存（get_current_data 分钟级复用）
    _reset_cd_cache()

    # 【实盘版·账本零漂移】每分钟轮询 get_trades() 同步真实成交 → 模拟账本
    # （在途挂单成交后按真实价格/数量入账；同分钟缓存随分钟切换自然刷新）
    try:
        _sync_ledger_from_trades()
    except Exception as e:
        log.warning(f"【成交同步】每分钟同步异常: {str(e)[:100]}")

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
    # 【修复】原来缩进在 except 块内 → 只有 sell_intraday_monitor 抛异常才执行，
    # 炸板保护（封单<1000手卖出）实际从未运行   。已移出为独立 try/except。
    try:
        monitor_limit_up_stocks(context)
    except Exception as e:
        log.error(f"【handle_data】涨停板监控错误: {e}")

    # 【性能监控】本分钟监控总耗时（>60秒会拖到下一分钟，需要优化）
    _cost = (dt.datetime.now() - _t0).total_seconds()
    if _cost > 60:
        log.warning(f"【盘中监控超时】本分钟耗时{_cost:.1f}秒 > 60秒，会拖入下一分钟！")
    else:
        log.info(f"【盘中监控完成】本分钟耗时{_cost:.1f}秒")