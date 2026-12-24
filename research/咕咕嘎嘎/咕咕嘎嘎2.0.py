# ====================================================================
# 咕咕嘎嘎 ETF 策略 v2.0 — 末墨趋势融合版
# 聚宽(JoinQuant)平台 | 单指持仓 | 每日13:00轮动
#
# [核心逻辑]
#   ETF池(30只) → Combo六维评估 → 震仓过滤 → 顶背离扣分 → 排序轮动
#
# [评分系统]
#   总分(0-100) = Combo加权评分(0-100) - 顶背离扣分(0-20)
#   - 无RSI分、无强度分，Combo内部已包含量价/RSI/均线形态
#   - 震仓识别走在Combo之前，判定为震仓的直接过滤
#   - 顶背离：量价背离(-8) + RSI背离(-7) + MACD红柱缩短(-5)
#
# [交易规则]
#   - 买入: 评分第1名 + 总分≥50 + 价格>MA20（Combo天然已含此条件）
#   - 卖出: 评分<30 或 价格跌破MA20×0.95 或 轮动换仓
#   - 持仓: 仅持1只, 全仓
#   - 防御: 无匹配Combo时持现金
# ====================================================================

import numpy as np
import pandas as pd
from jqdata import *
from datetime import datetime, date, timedelta
import talib


# ==================== 工具函数 ====================

def get_name(code):
    """获取ETF中文名称"""
    try:
        return get_current_data()[code].name
    except:
        return "未知"


def get_security_name(code):
    """获取带代码的名称"""
    try:
        return f"{get_name(code)}({code})"
    except:
        return code


# ==================== 特征工程（末墨微观结构 · ETF适配版） ====================

def calculate_micro_structure_etf(df):
    """
    末墨微观结构特征工程，适配ETF
    输出: ma/斜率/加速度、发散度/收敛度、成交量堆叠/缩量/金叉、
          K线形态、RSI/MACD、量价背离/健康
    """
    if df is None or len(df) < 20:
        return None
    df = df.copy()
    df['returns_1d'] = df['close'].pct_change()
    df['returns_5d'] = df['close'].pct_change(5)

    # ---- MA + 斜率 + 加速度 ----
    for period in [5, 10, 20, 60]:
        df[f'ma{period}'] = df['close'].rolling(window=period).mean()
        df[f'ma{period}_slope'] = (df[f'ma{period}'] - df[f'ma{period}'].shift(5)) / \
                                   (df[f'ma{period}'].shift(5) + 0.0001)
        df[f'ma{period}_accel'] = df[f'ma{period}_slope'].diff()

    # ---- 均线发散度 / 收敛度 ----
    df['ma_spread_ratio'] = (abs(df['ma5'] - df['ma10']) / (df['ma10'] + 0.0001)) / \
                            (abs(df['ma10'] - df['ma20']) / (df['ma20'] + 0.0001) + 0.0001)
    ma_values = df[['ma5', 'ma10', 'ma20', 'ma60']]
    df['ma_convergence'] = ma_values.std(axis=1) / (ma_values.mean(axis=1) + 0.0001)

    # ---- 价格-MA角度 ----
    deviation = (df['close'] - df['ma20']) / (df['ma20'] + 0.0001)
    df['price_ma_angle'] = np.arctan(deviation * 20) * 180 / np.pi

    # ---- 成交量分析 ----
    df['volume_ma5'] = df['volume'].rolling(window=5).mean()
    df['volume_ma20'] = df['volume'].rolling(window=20).mean()
    df['volume_ratio'] = df['volume'] / (df['volume_ma5'] + 0.0001)
    df['volume_min_20'] = df['volume'].rolling(20).min()
    df['volume_max_20'] = df['volume'].rolling(20).max()

    df['volume_increasing'] = ((df['volume'] > df['volume'].shift(1)) &
                               (df['volume'].shift(1) > df['volume'].shift(2))).astype(int)
    df['volume_stack_days'] = df['volume_increasing'].rolling(5).sum()
    df['volume_shrink'] = df['volume'] < df['volume_ma20'] * 0.6
    df['volume_pulse'] = (df['volume_ratio'] > 3.0) & (df['volume_ratio'].shift(-1) < 1.5)

    df['volume_ma_golden'] = (df['volume_ma5'] > df['volume_ma5'].shift(1)) & \
                             (df['volume_ma5'] > df['volume_ma20']) & \
                             (df['volume_ma5'].shift(1) <= df['volume_ma20'].shift(1))

    # ---- K线形态 ----
    body = abs(df['close'] - df['open'])
    range_hl = df['high'] - df['low']
    df['body_ratio'] = body / (range_hl + 0.0001)

    upper_shadow = df['high'] - np.maximum(df['close'], df['open'])
    lower_shadow = np.minimum(df['close'], df['open']) - df['low']
    df['upper_shadow_ratio'] = upper_shadow / (range_hl + 0.0001)
    df['lower_shadow_ratio'] = lower_shadow / (range_hl + 0.0001)

    df['open_position'] = (df['open'] - df['low']) / (range_hl + 0.0001)
    df['close_position'] = (df['close'] - df['low']) / (range_hl + 0.0001)

    df['hammer'] = (df['lower_shadow_ratio'] > 0.5) & (df['body_ratio'] < 0.3) & \
                   (df['upper_shadow_ratio'] < 0.1)
    df['engulfing'] = (df['close'] > df['open']) & \
                      (df['close'].shift(1) < df['open'].shift(1)) & \
                      (df['close'] > df['open'].shift(1)) & \
                      (df['open'] < df['close'].shift(1))
    df['low_open_high_close'] = (df['open_position'] < 0.3) & (df['close_position'] > 0.6)

    # ---- 量价关系 ----
    price_low = df['close'] == df['close'].rolling(20).min()
    volume_not_low = df['volume'] > df['volume'].rolling(20).min() * 1.2
    df['divergence_bottom'] = price_low & volume_not_low
    df['price_volume_healthy'] = (df['close'] > df['close'].shift(1)) & \
                                  (df['volume'] > df['volume'].shift(1))

    # ---- RSI(14) ----
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / (loss + 0.0001)
    df['rsi_14'] = 100 - (100 / (1 + rs))

    # ---- MACD ----
    exp1 = df['close'].ewm(span=12, adjust=False).mean()
    exp2 = df['close'].ewm(span=26, adjust=False).mean()
    df['macd_dif'] = exp1 - exp2
    df['macd_dea'] = df['macd_dif'].ewm(span=9, adjust=False).mean()
    df['macd'] = 2 * (df['macd_dif'] - df['macd_dea'])

    return df


# ==================== 震仓识别 ====================

def identify_shakeout(df):
    """
    识别横盘震荡（均线频繁交叉+RSI混沌+振幅狭窄）
    → 判定为震仓的直接过滤，不参与轮动
    """
    if len(df) < 10:
        return False

    latest = df.iloc[-1]
    recent = df.iloc[-6:].copy()
    recent['ma5_above_ma20'] = (recent['ma5'] > recent['ma20']).astype(int)
    cross_count = abs(recent['ma5_above_ma20'].diff()).sum()
    frequent_cross = cross_count >= 2

    rsi_recent = df['rsi_14'].iloc[-5:]
    rsi_chaotic = (40 < latest['rsi_14'] < 60) and (rsi_recent.std() < 5)

    recent_close = df['close'].iloc[-10:]
    price_range = (recent_close.max() - recent_close.min()) / (latest['close'] + 0.0001) * 100
    price_sideways = price_range < 4

    return frequent_cross and rsi_chaotic and price_sideways


# ==================== Combo 评估器（六维组合） ====================

class ComboEvaluator:
    """
    六维趋势阶段评估器
    每个 combo 识别一个特定的趋势阶段，返回 weighted_score (0-100)
    core条件全满足 + weighted_score≥90 视为匹配
    """

    COMBO_CONFIG = {
        'combo_1': {'name': '吸筹期地量地价', 'priority': 4},
        'combo_2': {'name': '洗盘期缩量回调', 'priority': 3},
        'combo_3': {'name': '突破型放量启动', 'priority': 1},
        'combo_4': {'name': '主升浪回踩低吸', 'priority': 2},
        'combo_5': {'name': '极端超跌反弹',   'priority': 5},
        'combo_6': {'name': '标准多头排列',   'priority': 6}
    }

    @staticmethod
    def _safe_bool(val):
        try:
            if pd.isna(val):
                return False
            if hasattr(val, '__iter__') and not isinstance(val, (str, bytes)):
                if len(val) == 0:
                    return False
                val = val.iloc[0] if hasattr(val, 'iloc') else val[0]
            return bool(val)
        except:
            return False

    @staticmethod
    def _calculate_score(core_dict, edge_dict):
        """
        加权评分：core 占 75%，edge 占 25%
        """
        try:
            core_bool_list = [bool(ComboEvaluator._safe_bool(v)) for v in core_dict.values()]
            edge_bool_list = [bool(ComboEvaluator._safe_bool(v)) for v in edge_dict.values()]

            core_met = sum(core_bool_list)
            edge_met = sum(edge_bool_list)

            core_count = len(core_bool_list)
            edge_count = len(edge_bool_list)
            if core_count == 0:
                return False, 0.0, 0, 0

            core_pass = (core_met == core_count)
            edge_ratio = edge_met / edge_count if edge_count > 0 else 0.0

            weighted_score = (core_met / core_count * 3 + edge_ratio * 1) / 4 * 100
            return core_pass, float(weighted_score), int(core_met), int(edge_met)
        except Exception as e:
            return False, 0.0, 0, 0

    # ---- combo_1：吸筹期地量地价 ----
    @staticmethod
    def evaluate_combo_1(latest, prev):
        try:
            core = {
                'ma20_shake': abs(float(latest['close']) - float(latest['ma20'])) / float(latest['ma20']) < 0.03,
                'rsi_low': float(latest['rsi_14']) < 40,
                'volume_dry': (float(latest['volume']) < float(latest['volume_ma20']) * 0.6) or \
                               (abs(float(latest['volume']) - float(latest['volume_min_20'])) < 0.01)
            }
            edge = {
                'slope_up': float(latest['ma20_slope']) > float(prev['ma20_slope']) if not pd.isna(prev['ma20_slope']) else False,
                'convergence': float(latest['ma_convergence']) < 0.03,
                'hammer': bool(latest['hammer']),
                'divergence': bool(latest['divergence_bottom']),
                'close_pos': float(latest['close_position']) > 0.6,
                'pv_healthy': bool(latest['price_volume_healthy'])
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            return False, 0.0, 0, 0

    # ---- combo_2：洗盘期缩量回调 ----
    @staticmethod
    def evaluate_combo_2(latest, prev):
        try:
            deviation_ma10 = (float(latest['close']) - float(latest['ma10'])) / float(latest['ma10'])
            core = {
                'touch_ma10': (-0.05 < deviation_ma10 < -0.02),
                'above_ma20': float(latest['close']) > float(latest['ma20']),
                'rsi_neutral': 45 < float(latest['rsi_14']) < 60
            }
            edge = {
                'ma_bull': (float(latest['ma5']) > float(latest['ma20'])) and \
                           (float(latest['ma10']) > float(latest['ma20'])),
                'volume_shrink': float(latest['volume_ratio']) < 0.7,
                'long_shadow': float(latest['lower_shadow_ratio']) > float(latest['body_ratio']),  # 放宽：>实体即可
                'no_pulse': not bool(latest['volume_pulse']),
                'close_pos': float(latest['close_position']) > 0.5,
                'slope_diff': float(latest['ma5_slope']) > float(latest['ma10_slope'])
                if not pd.isna(latest['ma5_slope']) and not pd.isna(latest['ma10_slope']) else False
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            return False, 0.0, 0, 0

    # ---- combo_3：突破型放量启动 ----
    @staticmethod
    def evaluate_combo_3(latest, prev):
        try:
            core = {
                'breakout': float(latest['returns_1d']) > 0.03,              # 4%→3%（ETF适配）
                'volume_surge': float(latest['volume_ratio']) > 1.3,
                'ma_converge': float(latest['ma_convergence']) < 0.025,
                'price_angle': float(latest['price_ma_angle']) > 15           # 25°→15°（ETF适配）
            }
            edge = {
                'ma_spread': float(latest['ma_spread_ratio']) > 1.5,          # 1.8→1.5（ETF适配）
                'body_strong': float(latest['body_ratio']) > 0.5,
                'engulfing': bool(latest['engulfing']),
                'close_high': float(latest['close_position']) > 0.7,          # 0.8→0.7（ETF适配）
                'vol_stack': int(latest['volume_stack_days']) >= 2,
                'no_pump': not bool(latest['volume_pulse'])
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            return False, 0.0, 0, 0

    # ---- combo_4：主升浪回踩低吸 ----
    @staticmethod
    def evaluate_combo_4(latest, prev):
        try:
            core = {
                'bull_arrange': (float(latest['close']) > float(latest['ma5']) >
                                 float(latest['ma10']) > float(latest['ma20'])),
                'touch_ma10': abs((float(latest['close']) - float(latest['ma10'])) /
                                  float(latest['ma10'])) < 0.03,
                'ma20_up': float(latest['ma20_slope']) > 0,
                'vol_shrink': float(latest['volume_ratio']) < 0.8
            }
            edge = {
                'lower_shadow': float(latest['lower_shadow_ratio']) > 0.35,
                'close_pos': float(latest['close_position']) > 0.55,
                'ma_spread': float(latest['ma_spread_ratio']) > 1.3,
                'above_ma20_safe': float(latest['close']) > float(latest['ma20']) * 1.02,
                'vol_healthy': float(latest['volume']) > float(latest['volume_ma20']) * 0.4,
                'slope_accelerate': float(latest['ma5_slope']) > -0.02
                if not pd.isna(latest['ma5_slope']) else False
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            return False, 0.0, 0, 0

    # ---- combo_5：极端超跌反弹 ----
    @staticmethod
    def evaluate_combo_5(latest, prev):
        try:
            core = {
                'deep_fall': (float(latest['returns_5d']) < -0.04) or       # -6%→-4%（ETF适配）
                             (float(latest['rsi_14']) < 30),                  # 28→30（ETF适配）
                'volume_freeze': (abs(float(latest['volume']) - float(latest['volume_min_20'])) < 0.01) or \
                                 (float(latest['volume']) < float(latest['volume_ma20']) * 0.5),
                'far_ma60': (float(latest['close']) - float(latest['ma60'])) / float(latest['ma60']) < -0.04  # -6%→-4%（ETF适配）
            }
            edge = {
                'ma_converge': float(latest['ma_convergence']) < 0.04,
                'rebound': float(latest['returns_1d']) > 0,
                'hammer_engulf': bool(latest['hammer']) or \
                                 (bool(latest['engulfing']) and float(latest['returns_1d']) > 0.03),
                'divergence': bool(latest['divergence_bottom']),
                'low_open_high': bool(latest['low_open_high_close']),
                'ma_slope_recover': float(latest['ma20_slope']) > float(prev['ma20_slope'])
                if not pd.isna(prev['ma20_slope']) else False
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            return False, 0.0, 0, 0

    # ---- combo_6：标准多头排列 ----
    @staticmethod
    def evaluate_combo_6(latest, prev):
        try:
            core = {
                'ma_bull': (float(latest['ma5']) > float(latest['ma10']) >
                           float(latest['ma20'])),
                'price_above_ma5': float(latest['close']) > float(latest['ma5']),
                'ma20_up': float(latest['ma20_slope']) > 0,
                'volume_healthy': float(latest['volume_ratio']) > 1.0
            }
            edge = {
                'close_pos': float(latest['close_position']) > 0.5,
                'body_strong': float(latest['body_ratio']) > 0.4,
                'no_long_shadow': float(latest['upper_shadow_ratio']) < 0.3,
                'macd_positive': float(latest['macd']) > 0,
                'volume_ma_up': float(latest['volume_ma5']) > float(latest['volume_ma20']),
                'rsi_healthy': 40 < float(latest['rsi_14']) < 70
            }
            core_pass, weighted_score, core_met, edge_met = ComboEvaluator._calculate_score(core, edge)
            return core_pass and weighted_score >= 90, weighted_score, core_met, edge_met
        except Exception as e:
            return False, 0.0, 0, 0


# ==================== 顶背离检测（动量衰减惩罚） ====================

def detect_divergence_penalty(df):
    """
    动量衰减检测（末墨原版 momentum_fatigue_score 适配到ETF级别）
    30分起扣，量价背离-20 + RSI背离-15 + MACD缩短-10，最低0分
    返回: 扣分(0-45)
    """
    if df is None or len(df) < 20:
        return 0

    latest = df.iloc[-1]

    # 1. 量价背离：价格近期新高 + 量萎缩
    penalty = 0
    price_new_high = float(latest['close']) >= df['close'].iloc[-10:].max() * 0.998
    if price_new_high:
        vol_recent = df['volume'].iloc[-5:].mean()
        vol_prev = df['volume'].iloc[-10:-5].mean()
        if vol_prev > 0 and vol_recent < vol_prev * 0.85:
            penalty = 20

    # 2. RSI背离：价格更高但RSI更低
    if len(df) >= 10:
        rsi_now = float(latest['rsi_14'])
        rsi_5ago = float(df['rsi_14'].iloc[-5])
        price_now = float(latest['close'])
        price_5ago = float(df['close'].iloc[-5])
        if price_now > price_5ago and rsi_now < rsi_5ago * 0.98:
            penalty += 15

    # 3. MACD红柱连续缩短（末墨原版：连续3根缩短且最后1根>0）
    if 'macd' in df.columns and len(df) >= 5:
        macd_vals = df['macd'].iloc[-5:].values
        if macd_vals[-1] > 0:  # 最后是红柱
            if macd_vals[-1] < macd_vals[-2] and macd_vals[-2] < macd_vals[-3]:
                penalty += 10

    return min(penalty, 45)


# ==================== 综合评分（新核心） ====================

def calc_etf_score(etf_code, context):
    """
    单只ETF综合评分
    流程: 特征工程 → 震仓过滤 → Combo匹配 → 顶背离扣分
    返回 dict（含总分明细）或 None（被过滤）
    """
    etf_name = get_name(etf_code)
    try:
        # ---- 获取数据 ----
        df = attribute_history(etf_code, 80, '1d',
                               ['open', 'high', 'low', 'close', 'volume'],
                               skip_paused=False)
        if df is None or len(df) < 65:
            return None

        current_data = get_current_data()[etf_code]
        current_price = current_data.last_price
        if current_price is None or current_price <= 0:
            return None
        if current_data.paused:
            return None

        # ---- 特征工程 ----
        df = calculate_micro_structure_etf(df)
        if df is None:
            return None

        # ---- 震仓过滤 ----
        if identify_shakeout(df):
            log.debug(f"  ✗ {etf_name}({etf_code}) 震仓状态，过滤")
            return None

        latest = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else latest

        # ---- Combo评估（按优先级，6个完整版） ----
        evaluator = ComboEvaluator()
        combo_checks = [
            ('combo_3', evaluator.evaluate_combo_3),
            ('combo_4', evaluator.evaluate_combo_4),
            ('combo_2', evaluator.evaluate_combo_2),
            ('combo_1', evaluator.evaluate_combo_1),
            ('combo_5', evaluator.evaluate_combo_5),
            ('combo_6', evaluator.evaluate_combo_6)
        ]

        matched_combo = None
        for combo_type, eval_func in combo_checks:
            passed, score, core_met, edge_met = eval_func(latest, prev)
            if passed:
                cfg = evaluator.COMBO_CONFIG[combo_type]
                matched_combo = {
                    'type': combo_type,
                    'name': cfg['name'],
                    'score': float(score),
                    'core_met': int(core_met),
                    'edge_met': int(edge_met),
                    'priority': cfg['priority']
                }
                break

        # ---- 兜底：6个combo都不匹配时，放宽条件再试一轮 ----
        if matched_combo is None:
            try:
                ma5 = float(latest['ma5'])
                ma10 = float(latest['ma10'])
                ma20 = float(latest['ma20'])
                vol_ratio = float(latest['volume_ratio'])

                core_pass = (ma5 > ma10 > ma20) and (vol_ratio > 0.8)
                if core_pass and current_price > ma20:
                    edge_checks = [
                        float(latest['volume_ma5']) > float(latest['volume_ma20']),
                        float(latest['close']) > ma5,
                        float(latest['upper_shadow_ratio']) < 0.4,   # 放宽
                        float(latest['macd']) > 0,
                        int(latest['volume_stack_days']) >= 1,       # 放宽
                    ]
                    edge_met = sum(1 for c in edge_checks if c)
                    if edge_met >= 2:                                # 放宽
                        fallback_score = 65.0 + float(edge_met) * 4  # 65-85分，低于完整版
                        matched_combo = {
                            'type': 'fallback',
                            'name': '宽松多头(兜底)',
                            'score': fallback_score,
                            'core_met': 2,
                            'edge_met': int(edge_met),
                            'priority': 7
                        }
                        log.info(f"  ~ {etf_name}({etf_code}) 兜底匹配 | 得分{fallback_score:.0f}")
            except:
                pass

        if matched_combo is None:
            log.debug(f"  ✗ {etf_name}({etf_code}) 无Combo匹配")
            return None

        # ---- 顶背离扣分 ----
        divergence_penalty = detect_divergence_penalty(df)
        final_score = matched_combo['score'] - divergence_penalty

        # ---- 价格>MA20检查（兜底进来的需要，combo匹配的再确认一层） ----
        if current_price <= float(latest['ma20']):
            log.debug(f"  ✗ {etf_name}({etf_code}) 价格{current_price:.3f}<=MA20{float(latest['ma20']):.3f}")
            return None

        log.info(f"  ✓ {etf_name}({etf_code}) "
                 f"总分{final_score:5.1f} = Combo{matched_combo['score']:5.1f} "
                 f"- 背离{divergence_penalty:.0f} | "
                 f"{matched_combo['name']} | "
                 f"MA5:{float(latest['ma5']):.3f} MA10:{float(latest['ma10']):.3f} "
                 f"MA20:{float(latest['ma20']):.3f} | "
                 f"RSI14:{float(latest['rsi_14']):.1f}")

        return {
            'etf': etf_code,
            'etf_name': etf_name,
            'total_score': final_score,
            'combo_score': matched_combo['score'],
            'divergence_penalty': divergence_penalty,
            'combo_type': matched_combo['type'],
            'combo_name': matched_combo['name'],
            'current_price': current_price,
            'MA5': float(latest['ma5']),
            'MA10': float(latest['ma10']),
            'MA20': float(latest['ma20']),
            'rsi_14': float(latest['rsi_14']),
        }

    except Exception as e:
        log.debug(f"评分失败 {etf_code}: {e}")
        return None


# ==================== 评分排序 ====================

def get_ranked_etfs(context):
    """
    全池评分，按总分降序排列
    """
    results = []
    for etf in g.etf_pool:
        score_data = calc_etf_score(etf, context)
        if score_data:
            results.append(score_data)

    results.sort(key=lambda x: x['total_score'], reverse=True)

    # 输出排行
    if results:
        log.info(f"【评分排行】共{len(results)}只ETF通过过滤器:")
        for i, r in enumerate(results[:10]):
            log.info(f"  #{i+1} {r['total_score']:5.1f}分 | "
                     f"{r['etf_name']:>8s} | {r['combo_name']} | "
                     f"MA20:{r['MA20']:.3f} | RSI14:{r['rsi_14']:.1f}")
        if len(results) > 10:
            log.info(f"  ... 还有{len(results)-10}只")
    else:
        log.info("【评分排行】无ETF通过过滤器")

    return results


# ==================== 初始化 ====================

def initialize(context):
    """
    策略初始化:
    1. 交易设置(ETF费率)
    2. ETF池定义(11大类30只)
    3. 核心参数
    4. 定时任务
    """
    set_option('avoid_future_data', True)
    set_option('use_real_price', True)
    set_slippage(PriceRelatedSlippage(0.0001), type='fund')
    set_order_cost(OrderCost(
        open_tax=0, close_tax=0,
        open_commission=0.0005, close_commission=0.0005,
        close_today_commission=0, min_commission=5
    ), type='fund')
    set_benchmark('000300.XSHG')
    log.set_level('order', 'error')
    log.set_level('system', 'error')

    log.info("=" * 50)
    log.info("【咕咕嘎嘎ETF策略 v2.0 — 末墨融合版】初始化开始")
    log.info("=" * 50)

    # ========== ETF池 (11大类 30只) ==========
    g.etf_pool = [
        # 科技
        '513310.XSHG',  # 中韩半导体ETF
        '159516.XSHE',  # 半导体设备ETF
        '159732.XSHE',  # 消费电子ETF华夏
        '588170.XSHG',  # 科创半导
        '159995.XSHE',  # 芯片ETF华夏
        '515880.XSHG',  # 通信ETF(含CPO光通信)
        # 电力/电网
        '159611.XSHE',  # 电力ETF
        '159326.XSHE',  # 电网设备ETF
        # 机器人
        '562500.XSHG',  # 机器人ETF
        # 新能源
        '516160.XSHG',  # 新能源ETF
        '515790.XSHG',  # 光伏ETF
        '159755.XSHE',  # 电池ETF广发
        # 卫星
        '159206.XSHE',  # 卫星ETF
        # 港股创新药/港股互联网
        '513120.XSHG',  # 港股创新药ETF
        '159892.XSHE',  # 恒生医药ETF
        '513180.XSHG',  # 恒生科技ETF
        '513330.XSHG',  # 恒生互联ETF
        # 日经纳指
        '513520.XSHG',  # 日经225ETF
        '513100.XSHG',  # 纳指ETF
        '159509.XSHE',  # 纳指科技ETF景顺
        # 化工/原油/豆粕/煤炭/油气
        '159870.XSHE',  # 化工ETF
        '501018.XSHG',  # 南方原油
        '159985.XSHE',  # 豆粕ETF
        '515220.XSHG',  # 煤炭ETF
        '159518.XSHE',  # 标普油气ETF嘉实
        # 黄金/白银/有色
        '518880.XSHG',  # 黄金ETF
        '161226.XSHE',  # 国投白银LOF
        '512400.XSHG',  # 有色ETF
        # 银行/证券
        '512800.XSHG',  # 银行ETF
        '512880.XSHG',  # 证券ETF
    ]

    # ========== 参数 ==========
    g.buy_threshold = 50       # 买入最低总分
    g.sell_threshold = 30      # 卖出触发总分
    g.holdings_num = 1
    g.min_trade_amount = 5000

    # ========== 运行时变量 ==========
    g.last_trade_date = None

    # ========== 定时任务 ==========
    run_daily(check_positions, time='before_open')
    run_daily(afternoon_routine, time='13:00')
    run_daily(daily_summary, time='15:05')

    log.info(f"ETF池: {len(g.etf_pool)}只 (科技6+电力2+机器人1+新能源3+卫星1+医药2+港股互联2+日经纳指2+商品3+金融有色4)")
    log.info(f"评分: Combo六维评估 + 震仓过滤 + 顶背离扣分")
    log.info(f"买入阈值: {g.buy_threshold}  卖出阈值: {g.sell_threshold}")
    log.info("【咕咕嘎嘎 v2.0】初始化完成")


# ==================== 开盘检查 ====================

def check_positions(context):
    """开盘前重置状态"""
    log.info(f"【开盘】{context.current_dt.strftime('%Y-%m-%d')}")


# ==================== 核心交易(13:00) ====================

def afternoon_routine(context):
    """
    午后交易主流程:
    1. 遍历ETF池计算评分
    2. 排序取第1名
    3. 检查是否需要换仓
    4. 执行买卖
    """
    log.info(f"\n{'='*50}")
    log.info(f"【午后交易】{context.current_dt.strftime('%Y-%m-%d')}")

    # 获取评分排名
    ranked = get_ranked_etfs(context)

    # 当前持仓
    current_holding = None
    for sec in context.portfolio.positions:
        pos = context.portfolio.positions[sec]
        if pos.total_amount > 0:
            current_holding = sec
            break

    # 无合格标的 → 卖出持仓, 空仓
    if not ranked:
        if current_holding:
            cost_price = context.portfolio.positions[current_holding].avg_cost
            current_price = get_current_data()[current_holding].last_price
            profit_pct = (current_price / cost_price - 1) * 100 if cost_price > 0 else 0
            order_target_value(current_holding, 0)
            log.info(f"【空仓】卖出{get_security_name(current_holding)} 盈亏{profit_pct:+.2f}%, 无合格ETF")
        else:
            log.info("【空仓】无ETF满足买入条件")
        return

    best = ranked[0]
    best_code = best['etf']

    # 无持仓 → 直接买入最佳ETF
    if current_holding is None:
        available = context.portfolio.total_value
        if available > g.min_trade_amount:
            order_target_value(best_code, available)
            log.info(f"【买入开仓】{get_security_name(best_code)} 全仓{available:.0f}元 | "
                     f"评分{best['total_score']:.1f} | "
                     f"{best['combo_name']} | "
                     f"MA5:{best['MA5']:.3f} MA10:{best['MA10']:.3f} MA20:{best['MA20']:.3f} | "
                     f"RSI14:{best['rsi_14']:.1f} 现价:{best['current_price']:.3f}")
        return

    # 已有持仓 → 判断是否需要换仓
    current_score = None
    for s in ranked:
        if s['etf'] == current_holding:
            current_score = s
            break

    # 持仓不在排名中(评分跌到买入阈值以下) → 直接换入第1名
    if current_score is None:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        curr_price = get_current_data()[current_holding].last_price
        profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【降分出局】{get_security_name(current_holding)} 评分<{g.buy_threshold}退出排名 | "
                 f"持有盈亏{profit_pct:+.2f}%")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【换入#{1}】{get_security_name(best_code)} 评分{best['total_score']:.1f} "
                 f"{best['combo_name']} | "
                 f"MA20:{best['MA20']:.3f} 现价:{best['current_price']:.3f}")
        return

    # 持仓仍在排名中
    # 条件1: 持仓评分<卖出阈值
    if current_score['total_score'] < g.sell_threshold:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        curr_price = get_current_data()[current_holding].last_price
        profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【评分卖出】{get_security_name(current_holding)} "
                 f"评分{current_score['total_score']:.1f}<{g.sell_threshold} | "
                 f"持有盈亏{profit_pct:+.2f}%")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【换入#{1}】{get_security_name(best_code)} 评分{best['total_score']:.1f} "
                 f"{best['combo_name']} | "
                 f"MA20:{best['MA20']:.3f} 现价:{best['current_price']:.3f}")
        return

    # 条件2: 价格跌破MA20×0.95
    force_sell = False
    try:
        current_price = get_current_data()[current_holding].last_price
        if current_price < current_score['MA20'] * 0.95:
            force_sell = True
    except:
        pass
    if force_sell:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        profit_pct = (current_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【破位卖出】{get_security_name(current_holding)} "
                 f"现价{current_price:.3f}<MA20*0.95({current_score['MA20']*0.95:.3f}) | "
                 f"持有盈亏{profit_pct:+.2f}%")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【换入#{1}】{get_security_name(best_code)} 评分{best['total_score']:.1f} "
                 f"{best['combo_name']} | "
                 f"MA20:{best['MA20']:.3f} 现价:{best['current_price']:.3f}")
        return

    # 条件3: 轮动换仓 (持仓不是第1名, 且第1名评分更高)
    if best_code != current_holding and best['total_score'] > current_score['total_score']:
        cost_price = context.portfolio.positions[current_holding].avg_cost
        curr_price = get_current_data()[current_holding].last_price
        profit_pct = (curr_price / cost_price - 1) * 100 if cost_price > 0 else 0
        order_target_value(current_holding, 0)
        log.info(f"【轮动卖出】{get_security_name(current_holding)} "
                 f"评分{current_score['total_score']:.1f} → #{1} {get_security_name(best_code)} "
                 f"评分{best['total_score']:.1f} | 持有盈亏{profit_pct:+.2f}%")
        order_target_value(best_code, context.portfolio.total_value)
        log.info(f"【轮动买入#{1}】{get_security_name(best_code)} 评分{best['total_score']:.1f} "
                 f"{best['combo_name']} | "
                 f"MA20:{best['MA20']:.3f} 现价:{best['current_price']:.3f}")
        return

    # 持仓就是第1名, 持有不动
    log.info(f"【持有】{get_security_name(current_holding)} 评分 {current_score['total_score']:.1f} "
             f"{current_score['combo_name']} | "
             f"MA5:{current_score['MA5']:.3f} MA10:{current_score['MA10']:.3f} "
             f"MA20:{current_score['MA20']:.3f} | "
             f"RSI14:{current_score['rsi_14']:.1f}")


# ==================== 盘后总结 ====================

def daily_summary(context):
    """盘后总结"""
    total_value = context.portfolio.total_value
    total_returns = (total_value / context.portfolio.starting_cash - 1) * 100
    cash = context.portfolio.available_cash

    log.info(f"\n{'='*60}")
    log.info(f"【盘后总结】{context.current_dt.strftime('%Y-%m-%d')}")
    log.info(f"总资产: {total_value:.2f} | 累计收益: {total_returns:.2f}% | "
             f"现金: {cash:.2f}")

    for sec, pos in context.portfolio.positions.items():
        if pos.total_amount > 0:
            profit = (pos.price / pos.avg_cost - 1) * 100 if pos.avg_cost > 0 else 0
            log.info(f"  持仓: {get_security_name(sec)} | {pos.total_amount}份 | "
                     f"成本{pos.avg_cost:.3f} 现价{pos.price:.3f} | 收益{profit:+.2f}%")

    if not any(pos.total_amount > 0 for sec, pos in context.portfolio.positions.items()):
        log.info("  持仓: 空仓")

    log.info(f"{'='*60}\n")
