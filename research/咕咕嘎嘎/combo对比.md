# Combo 评估器：原版(末墨个股) vs ETF适配版

## combo_1：吸筹期地量地价

| 维度 | 原版（个股） | ETF版 |
|---|---|---|
| **core** | | |
| ma20_shake | \|close-ma20\|/ma20 < 3% | 不变 |
| rsi_low | rsi_14 < 40 | 不变 |
| volume_dry | vol < vol_ma20×0.6 或 vol≈vol_min_20 | 不变  |
| **edge** | | |
| slope_up | ma20_slope > prev_ma20_slope | 不变 |
| convergence | ma_convergence < 0.03 | 不变 |
| hammer | 锤子线 | 不变 |
| divergence | 底背离 | 不变 |
| close_pos | 收盘位置 > 60% | 不变 |
| pv_healthy | 量价健康 | 不变 |

---

## combo_2：洗盘期缩量回调

| 维度 | 原版（个股） | ETF版 |
|---|---|---|
| **core** | | |
| touch_ma10 | -5% < (close-ma10)/ma10 < -2% | 不变 |
| above_ma20 | close > ma20 | 不变 |
| rsi_neutral | 45 < rsi_14 < 60 | 不变 |
| **edge** | | |
| ma_bull | ma5>ma20 and ma10>ma20 | 不变 |
| volume_shrink | vol_ratio < 0.7 | 不变 |
| long_shadow | 下影线>实体×1.5 | 下影线**>实体即可** |
| no_pulse | 没有脉冲放量 | 不变 |
| close_pos | 收盘位置 > 50% | 不变 |
| slope_diff | ma5_slope > ma10_slope | 不变 |

---

## combo_3：突破型放量启动

| 维度 | 原版（个股） | ETF版 |
|---|---|---|
| **core** | | |
| breakout | returns_1d > 4% | returns_1d > **3%** |
| volume_surge | vol_ratio > 1.3 | 不变 |
| ma_converge | ma_convergence < 0.025 | 不变 |
| price_angle | price_ma_angle > 25° | price_ma_angle > **15°** |
| **edge** | | |
| ma_spread | ma_spread_ratio > 1.8 | ma_spread_ratio > **1.5** |
| body_strong | body_ratio > 0.5 | 不变 |
| engulfing | 阳包阴 | 不变 |
| close_high | close_position > 0.8 | close_position > **0.7** |
| vol_stack | 堆量天数≥2 | 不变 |
| no_pump | 非脉冲放量 | 不变 |

---

## combo_4：主升浪回踩低吸

| 维度 | 原版（个股） | ETF版 |
|---|---|---|
| **core** | | |
| bull_arrange | close > ma5 > ma10 > ma20 | 不变 |
| touch_ma10 | \|close-ma10\|/ma10 < 3% | 不变 |
| ma20_up | ma20_slope > 0 | 不变 |
| vol_shrink | vol_ratio < 0.8 | 不变 |
| **edge** | | |
| lower_shadow | 下影线比例>35% | 不变 |
| close_pos | close_position > 0.55 | 不变 |
| ma_spread | ma_spread_ratio > 1.3 | 不变 |
| above_ma20_safe | close > ma20×1.02 | 不变 |
| vol_healthy | vol > vol_ma20×0.4 | 不变 |
| slope_accelerate | ma5_slope > -0.02 | 不变 |

---

## combo_5：极端超跌反弹

| 维度 | 原版（个股） | ETF版 |
|---|---|---|
| **core** | | |
| deep_fall | returns_5d < -6% 或 rsi_14 < 28 | returns_5d < **-4%** 或 rsi_14 < **30** |
| volume_freeze | vol≈vol_min_20 或 vol<vol_ma20×0.5 | 不变 |
| far_ma60 | (close-ma60)/ma60 < -6% | (close-ma60)/ma60 < **-4%** |
| **edge** | | |
| ma_converge | ma_convergence < 0.04 | 不变 |
| rebound | returns_1d > 0 | 不变 |
| hammer_engulf | 锤子线 或 阳包阴 | 不变 |
| divergence | 底背离 | 不变 |
| low_open_high | 低开高走 | 不变 |
| ma_slope_recover | ma20_slope > prev_ma20_slope | 不变 |

---

## combo_6：标准多头排列

| 维度 | 原版（个股） | ETF版 |
|---|---|---|
| **core** | | |
| ma_bull | ma5 > ma10 > ma20 | 不变 |
| price_above_ma5 | close > ma5 | 不变 |
| ma20_up | ma20_slope > 0 | 不变 |
| volume_healthy | vol_ratio > 1.0 | 不变 |
| **edge** | | |
| close_pos | close_position > 0.5 | 不变 |
| body_strong | body_ratio > 0.4 | 不变 |
| no_long_shadow | 上影线比例<30% | 不变 |
| macd_positive | macd > 0 | 不变 |
| volume_ma_up | vol_ma5 > vol_ma20 | 不变 |
| rsi_healthy | 40 < rsi_14 < 70 | 不变 |

---

## 汇总

| | core 改阈值 | edge 改动 |
|---|---|---|
| combo_1 | 0处 | 无（全部保留） |
| combo_2 | 0处 | 1个放宽（long_shadow→>实体即可） |
| combo_3 | 4处（涨幅4%→3%、角度25°→15°、发散度1.8→1.5、收盘位置0.8→0.7） | 无（全部保留） |
| combo_4 | 0处 | 无（全部保留） |
| combo_5 | 3处（跌幅6%→4%、RSI 28→30、远离MA60 6%→4%） | 无（全部保留） |
| combo_6 | 0处 | 无（全部保留） |

**core 改阈值 6 处，edge 放宽 1 处。所有条件全部保留，未删除任何 edge。**
