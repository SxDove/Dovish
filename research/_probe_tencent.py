# -*- coding: utf-8 -*-
"""探测腾讯分钟K线接口: 能否按日期区间分页拉多年"""
import requests, json

H = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://gu.qq.com/'}

def get(url):
    try:
        r = requests.get(url, headers=H, timeout=15)
        r.encoding = 'utf-8'
        return json.loads(r.text)
    except Exception as e:
        return {'ERR': str(e)}

# 1) 不带日期, 只取最近320根
u1 = 'https://ifzq.gtimg.cn/appstock/app/kline/mkline?param=sh000001,m5,,320'
d1 = get(u1)
n1 = d1.get('data', {}).get('sh000001', {})
k1 = n1.get('m5')
print('U1(最近320) m5 len:', len(k1) if k1 else None)
if k1:
    print('  first:', k1[0])
    print('  last :', k1[-1])
print('  data keys:', list(n1.keys())[:10])

# 2) 带日期区间 + 大count, 看能否翻页
for u2 in ['https://ifzq.gtimg.cn/appstock/app/kline/mkline?param=sh000001,m5,20250101,20250301,5000',
           'https://ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,day,2022-10-01,2025-10-01,800,qfq']:
    d = get(u2)
    print('\nURL:', u2.split('?')[1])
    if 'ERR' in d:
        print('  ERR:', d['ERR'])
        continue
    n = d.get('data', {}).get('sh000001', {})
    # 分钟是 m5, 日K是 day/qfqday
    k = n.get('m5') or n.get('day') or n.get('qfqday')
    print('  len:', len(k) if k else None)
    if k:
        print('  first:', k[0])
        print('  last :', k[-1])
