# -*- coding: utf-8 -*-
"""
日内效应 & 星期效应 统计 (聚宽研究环境)
=====================================================
对象: 上证指数  000001.XSHG
区间: 近3年
用法: 把本文件内容整体粘到 聚宽研究(JoinQuant Research) 的 IPython Notebook 单元格,
      逐段执行(或整单元格运行), 输出即统计结果。

输出分四块:
  1) 各时段(开盘30分/上午/尾盘30分/下午)整体表现: 日均涨跌、胜率、平均振幅
  2) 星期效应: 分星期一~五 各时段的日均涨跌、胜率
  3) 日内形态(日线口径): 高开/低开率、日内均价涨跌、收盘位置分位
  4) 分星期之 日内均涨跌 + 收盘位置
"""
import pandas as pd
import numpy as np
from jqdata import *

SEC = '000001.XSHG'          # 上证指数(聚宽代码, 1A0001 的通达信写法)
START = '2022-10-01'
END   = '2025-10-01'
WD = ['周一', '周二', '周三', '周四', '周五']


def _fix_time_col(df):
    """聚宽 get_price 返回的索引列名可能是 time/index/datetime, 统一成 'time'"""
    df = df.reset_index()
    df.columns = [str(c) for c in df.columns]
    if 'time' not in df.columns and 'datetime' in df.columns:
        df = df.rename(columns={'datetime': 'time'})
    if 'time' not in df.columns:
        df = df.rename(columns={df.columns[0]: 'time'})
    return df


# =============================================================================
# 1. 拉上证指数 近3年 5分钟数据 (分年拉, 避免单次过大)
# =============================================================================
frames = []
for y in range(int(START[:4]), int(END[:4]) + 1):
    ys = max(START, '%d-01-01' % y)
    ye = min(END, '%d-12-31' % y)
    if ys > ye:
        continue
    df = get_price(SEC, start_date=ys, end_date=ye, frequency='5m',
                   fields=['open', 'close', 'high', 'low', 'volume'])
    frames.append(df)
price = _fix_time_col(pd.concat(frames))
price['date'] = price['time'].dt.date
price['hhmm'] = price['time'].dt.strftime('%H:%M')
price['weekday'] = price['date'].apply(lambda d: pd.Timestamp(d).weekday())
print('分钟数据总行数:', len(price))


# =============================================================================
# 2. 分时段统计: 开盘30分/上午/尾盘30分/下午
# =============================================================================
SEGMENTS = {
    '开盘后30分(9:30-10:00)':   ('09:30', '10:00'),
    '上午(9:30-11:30)':         ('09:30', '11:30'),
    '尾盘前30分(14:30-15:00)':  ('14:30', '15:00'),
    '下午(13:00-15:00)':        ('13:00', '15:00'),
}


def seg_ret_amp(sub):
    """某段当天的区间涨跌幅 + 振幅"""
    if len(sub) == 0:
        return None
    fo = sub['open'].iloc[0]
    lc = sub['close'].iloc[-1]
    hi = sub['high'].max()
    lo = sub['low'].min()
    if fo == 0 or lo == 0:
        return None
    return (lc - fo) / fo * 100.0, (hi - lo) / lo * 100.0


def collect(name, t0, t1, weekday=None):
    rets, amps = [], []
    if weekday is None:
        pool = price
    else:
        pool = price[price['weekday'] == weekday]
    for dt in pool['date'].unique():
        sub = pool[(pool['date'] == dt) & (pool['hhmm'] >= t0) & (pool['hhmm'] <= t1)]
        r = seg_ret_amp(sub)
        if r:
            rets.append(r[0])
            amps.append(r[1])
    return rets, amps


print('\n===== 各时段整体表现 (近3年) =====')
rows = []
for name, (t0, t1) in SEGMENTS.items():
    rets, amps = collect(name, t0, t1)
    if rets:
        rows.append({
            '时段': name,
            '日均涨跌%': round(np.mean(rets), 3),
            '胜率(涨)%': round(np.mean([x > 0 for x in rets]) * 100, 1),
            '平均振幅%': round(np.mean(amps), 2),
            '样本天数': len(rets),
        })
print(pd.DataFrame(rows).set_index('时段').to_string())


# =============================================================================
# 3. 星期效应: 分周一~五, 各时段的日均涨跌/胜率
# =============================================================================
print('\n===== 星期效应 (近3年) =====')
for name, (t0, t1) in SEGMENTS.items():
    print('\n--- %s ---' % name)
    for wd in range(5):
        rets, amps = collect(name, t0, t1, weekday=wd)
        if rets:
            print('%s: 日均%+.3f%%  胜率%.1f%%  振幅%.2f%%  (样本%d)' % (
                WD[wd], np.mean(rets), np.mean([x > 0 for x in rets]) * 100,
                np.mean(amps), len(rets)))


# =============================================================================
# 4. 日内形态(日线口径): 高低开 / 收盘位置 / 分星期
# =============================================================================
print('\n===== 日内形态 (日线口径) =====')
d = _fix_time_col(get_price(SEC, start_date=START, end_date=END,
                            frequency='daily',
                            fields=['open', 'close', 'high', 'low']))
d = d[d['low'] > 0].copy()
d['chg'] = (d['close'] - d['open']) / d['open'] * 100        # 日内涨跌(开->收)
d['pos'] = (d['close'] - d['low']) / (d['high'] - d['low'])  # 收盘位置分位
d['gap'] = (d['open'] - d['close'].shift(1)) / d['close'].shift(1) * 100  # 高低开
d['weekday'] = d['time'].dt.weekday

print('高开比例(开盘>昨收): %.1f%%   低开比例(开盘<昨收): %.1f%%' % (
    (d['gap'] > 0).mean() * 100, (d['gap'] < 0).mean() * 100))
print('日内均涨跌(开->收): %+.3f%%   胜率 %.1f%%' % (
    d['chg'].mean(), (d['chg'] > 0).mean() * 100))
print('收盘位置分位均值: %.2f  (越近1=收在日内高, 尾盘拉升; 越近0=收在日内低, 尾盘跳水)' % d['pos'].mean())

print('\n--- 分星期之 日内均涨跌 + 收盘位置 ---')
for wd in range(5):
    sub = d[d['weekday'] == wd]
    if len(sub):
        print('%s: 日均%+.3f%%  胜率%.1f%%  收盘位置%.2f' % (
            WD[wd], sub['chg'].mean(), (sub['chg'] > 0).mean() * 100, sub['pos'].mean()))
