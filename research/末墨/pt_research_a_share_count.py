# -*- coding: utf-8 -*-
"""Tushare 查 A 股真实数量，对比实盘 8/10 六层过滤后 1952 只是否正常
用户问题：全市场到底多少只？get_Ashares 返回 1952 是接口问题还是真实如此？"""
import os
import sys

sys.path.insert(0, r'C:\Users\86134\Desktop\Dovish\backend')
import tushare as ts
from dotenv import load_dotenv

load_dotenv(r'C:\Users\86134\Desktop\Dovish\backend\.env')
ts.set_token(os.getenv('TUSHARE_TOKEN'))
pro = ts.pro_api()

df = pro.stock_basic(exchange='', list_status='L',
                     fields='ts_code,symbol,name,area,industry,market,exchange,list_date')
print(f"上市股票总数(list_status=L): {len(df)}")
print(f"exchange 字段值分布: {df['exchange'].value_counts().to_dict()}")
print(f"market 字段值分布: {df['market'].value_counts().to_dict()}")

# 按代码前缀区分市场：6=沪主板/科创板, 0/3=深主板/创业板, 4/8/920=北交所
df['mkt'] = df['ts_code'].str[:1].map({'6': '沪', '0': '深', '3': '深'}).fillna('其他')
bj = df[df['ts_code'].str.startswith(('4', '8', '92'))]
hs = df[~df['ts_code'].str.startswith(('4', '8', '92'))]
print(f"\n沪深: {len(hs)}  北交所: {len(bj)}")
print(f"  沪(6开头): {len(df[df['ts_code'].str.startswith('6')])}"
      f" | 深(0/3开头): {len(df[df['ts_code'].str.startswith(('0', '3'))])}"
      f" | 科创板(688): {len(df[df['ts_code'].str.startswith('688')])}"
      f" | 创业板(30): {len(df[df['ts_code'].str.startswith('30')])}")

# 模拟六层过滤（近似）：剔除科创板688 + ST + 近12个月次新
f = hs[~hs['ts_code'].str.startswith('688')]           # 科创板
f = f[~f['name'].str.contains('ST', na=False)]          # ST
cutoff = '20250710'                                     # 次新(近12个月, 近似filter_new_stock)
f = f[f['list_date'] < cutoff]
print(f"\n近似六层过滤后(剔除科创板/ST/近12月次新): {len(f)} 只")
print(f"实盘 8/10 日志: 1952 只 → 差 {len(f) - 1952} 只")

# 若按更严格次新(近2年)
f2 = hs[~hs['ts_code'].str.startswith('688')]
f2 = f2[~f2['name'].str.contains('ST', na=False)]
f2 = f2[f2['list_date'] < '20240810']
print(f"近似过滤(次新近2年): {len(f2)} 只")
