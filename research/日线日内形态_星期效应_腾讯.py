# -*- coding: utf-8 -*-
"""
上证指数 日内形态 + 星期效应 统计 (腾讯日K, 近3年)
=====================================================
对象: 上证指数 sh000001
区间: 2022-10-01 ~ 2025-10-01 (近3年)
输出:
  1) 高开/低开率, 日内均价涨跌(开->收), 日内振幅
  2) 收盘位置分位 (近1=收在日内高=尾盘拉升, 近0=收在日内低=尾盘跳水)
  3) 分星期几: 日内均涨跌/胜率/收盘位置  (星期效应)
"""
import requests, json, datetime
import pandas as pd
import numpy as np

# 禁用系统代理(记忆: 系统代理17890会导致python请求失败)
sess = requests.Session()
sess.trust_env = False
H = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://gu.qq.com/'}

url = ('https://ifzq.gtimg.cn/appstock/app/fqkline/get'
       '?param=sh000001,day,2022-10-01,2025-10-01,800,qfq')
r = sess.get(url, headers=H, timeout=20)
d = r.json()
data = d['data']['sh000001']
k = data.get('qfqday') or data.get('day')
print('日线根数:', len(k))
print('示例:', k[0], '...', k[-1])

# 字段: [date, open, close, high, low, volume, ...]
rows = []
for it in k:
    if len(it) >= 6:
        rows.append({
            'date': pd.to_datetime(it[0]),
            'open': float(it[1]),
            'close': float(it[2]),
            'high': float(it[3]),
            'low': float(it[4]),
        })
df = pd.DataFrame(rows).sort_values('date').reset_index(drop=True)
df = df[df['low'] > 0].copy()

# ---- 指标 ----
df['gap'] = (df['open'] - df['close'].shift(1)) / df['close'].shift(1) * 100   # 高低开
df['chg'] = (df['close'] - df['open']) / df['open'] * 100                     # 日内涨跌(开->收)
df['amp'] = (df['high'] - df['low']) / df['low'] * 100                        # 日内振幅
df['pos'] = (df['close'] - df['low']) / (df['high'] - df['low'])              # 收盘位置分位
df['weekday'] = df['date'].dt.weekday
WD = ['周一', '周二', '周三', '周四', '周五']

print('\n===== 整体 (近3年, 样本 %d 天) =====' % len(df))
print('高开比例(开盘>昨收): %.1f%%   低开比例(开盘<昨收): %.1f%%' % (
    (df['gap'] > 0).mean() * 100, (df['gap'] < 0).mean() * 100))
print('日内均涨跌(开->收): %+.3f%%   胜率 %.1f%%' % (df['chg'].mean(), (df['chg'] > 0).mean() * 100))
print('平均日内振幅: %.2f%%' % df['amp'].mean())
print('收盘位置分位均值: %.2f  (越近1=收在日内高,尾盘拉升; 越近0=收在日内低,尾盘跳水)' % df['pos'].mean())

print('\n===== 分星期之 日内均涨跌 + 收盘位置 (星期效应) =====')
for wd in range(5):
    sub = df[df['weekday'] == wd]
    if len(sub):
        print('%s: 日均%+.3f%%  胜率%.1f%%  振幅%.2f%%  收盘位置%.2f  (样本%d天)' % (
            WD[wd], sub['chg'].mean(), (sub['chg'] > 0).mean() * 100,
            sub['amp'].mean(), sub['pos'].mean(), len(sub)))
