# -*- coding: utf-8 -*-
"""测试 Tushare 封装层: index_daily(指数日线) + stk_mins(分钟) 权限"""
import sys, os
os.environ.pop('http_proxy', None); os.environ.pop('https_proxy', None)
os.environ.pop('all_proxy', None); os.environ.pop('HTTP_PROXY', None); os.environ.pop('HTTPS_PROXY', None)
sys.path.insert(0, r'C:\Users\86134\Desktop\Dovish\backend')
import sys
sys.stdout.reconfigure(encoding='utf-8')

from app.data_sources.tushare.client import get_client
c = get_client()

# 1) 指数日线 (应该可用)
df = c.index_daily('000001.SH', start_date='20250901', end_date='20251009')
print('index_daily 上证指数:', 0 if df is None else len(df), '行')
if df is not None and not df.empty:
    print(df.head(2).to_string())

# 2) 分钟数据 权限测试 (免费档通常无此权限)
for freq in ['5min', '15min']:
    try:
        df2 = c.stk_mins('000001.SH', freq=freq, start_date='20251008', end_date='20251009')
        if df2 is None or df2.empty:
            print('stk_mins %s: 空(无权限或无数)' % freq)
        else:
            print('stk_mins %s: %d 行' % (freq, len(df2)))
            print(df2.head(3).to_string())
    except Exception as e:
        print('stk_mins %s 异常: %s' % (freq, repr(e)))
