# -*- coding: utf-8 -*-
# ============================================================================
# PT平台研究环境 —— fq 复权选项实测
# 背景：fq 参数支持 pre-前复权 / post-后复权 / dypre-动态前复权 / None-不复权。
#       邮件版策略涨幅基准改用交易所 preclose 字段（双翼凌霄方案），
#       本脚本验证四种 fq 的实际效果，确认基准价取数口径。
# 验证点：
#   1. 各 fq 对历史价的调整方向（None=原始价 / pre=调低历史 / post=调高后期）
#   2. 最新一根 bar 是否等于实际价（pre/dypre 是；post 不是）
#   3. 除权日跳空的表现（None 有假跳空 / pre 平滑）
#   4. preclose/high_limit 字段是否与 fq 无关（基准价取数安全）
# 跑完把完整输出贴回给 Claude。
# ============================================================================

import pandas as pd
import datetime as dt

# 主角：近期除权除息的股票（2026-08-05 除权，实盘涨幅 12.66% 虚高案例）
CODE = '002421.SZ'
# 对照组：近期无除权的股票
CODE2 = '600875.SS'
DAYS = 30

FQ_LIST = [None, 'pre', 'post', 'dypre']
FQ_NAME = {None: 'None(不复权)', 'pre': 'pre(前复权)', 'post': 'post(后复权)', 'dypre': 'dypre(动态前复权)'}
FIELDS = ['open', 'close', 'high', 'low', 'volume', 'high_limit', 'preclose']


def fetch(code, fq):
    try:
        df = get_history(DAYS, '1d', FIELDS, security_list=[code], fq=fq, include=True)
        return df
    except Exception as e:
        print(f"  ERROR fq={fq}: {type(e).__name__} {str(e)[:120]}")
        return None


def run(code):
    print(f"\n{'=' * 78}")
    print(f"股票: {code}")
    print(f"{'=' * 78}")
    dfs = {}
    for fq in FQ_LIST:
        dfs[fq] = fetch(code, fq)
        if dfs[fq] is not None:
            print(f"\n--- fq={FQ_NAME[fq]} : {len(dfs[fq])}根, 列={list(dfs[fq].columns)} ---")
            print(dfs[fq].tail(6).to_string())

    if any(v is None for v in dfs.values()):
        print("\n!! 部分 fq 取数失败，跳过对比")
        return

    base = dfs[None]
    print(f"\n--- 四种 fq 的 close 并排对比（最近12根）---")
    merged = pd.DataFrame(index=base.index)
    for fq in FQ_LIST:
        merged[f'close_{fq}'] = dfs[fq]['close'].values
    print(merged.tail(12).to_string())

    # 1. 最新 bar 是否等于实际价
    print(f"\n--- 最新 bar（应等于实际价）---")
    for fq in FQ_LIST:
        print(f"  fq={FQ_NAME[fq]:<22} close={merged[f'close_{fq}'].iloc[-1]:.2f}")

    # 2. 与 None(实际价) 的整体偏差
    print(f"\n--- 各 fq 相对 None(实际价) 的偏差 ---")
    for fq in ('pre', 'post', 'dypre'):
        diff = (merged[f'close_{fq}'] - merged['close_None']).abs()
        print(f"  fq={FQ_NAME[fq]:<22} 最大偏差={diff.max():.4f}  非零天数={(diff > 1e-6).sum()}")

    # 3. 除权日跳空定位（None 序列中单日跌幅 >9% 的假跳空 = 除权日）
    print(f"\n--- 除权日定位（None 序列单日假跳空）---")
    chg = merged['close_None'].pct_change()
    for i in range(1, len(chg)):
        if abs(chg.iloc[i]) > 0.09:
            d = merged.index[i]
            print(f"  {d}: None 跳变 {chg.iloc[i]*100:+.2f}%  "
                  f"(pre 跳变 {(merged['close_pre'].iloc[i]/merged['close_pre'].iloc[i-1]-1)*100:+.2f}% | "
                  f"post 跳变 {(merged['close_post'].iloc[i]/merged['close_post'].iloc[i-1]-1)*100:+.2f}%)")
            print(f"     该日 close: None={merged['close_None'].iloc[i]:.2f} pre={merged['close_pre'].iloc[i]:.2f} "
                  f"post={merged['close_post'].iloc[i]:.2f} dypre={merged['close_dypre'].iloc[i]:.2f}")

    # 4. preclose / high_limit 字段是否与 fq 无关
    print(f"\n--- preclose / high_limit 字段跨 fq 一致性（最近3根）---")
    for col in ('preclose', 'high_limit'):
        vals = {fq: dfs[fq][col].values for fq in FQ_LIST}
        same = all((vals[fq] == vals[FQ_LIST[0]]).all() for fq in FQ_LIST[1:])
        print(f"  {col}: 四种 fq 完全一致 = {same}")
        if not same:
            for i in range(-3, 0):
                print(f"    {merged.index[i]}: " + " | ".join(f"{FQ_NAME[fq][:6]}={vals[fq][i]}" for fq in FQ_LIST))

    # 5. volume 是否与 fq 无关（复权不调整量）
    v_none = dfs[None]['volume'].values
    print(f"\n--- volume 跨 fq 一致性 ---")
    for fq in ('pre', 'post', 'dypre'):
        print(f"  fq={FQ_NAME[fq]:<22} 与 None 一致 = {(dfs[fq]['volume'].values == v_none).all()}")


print("#" * 78)
print("# fq 复权选项实测 —— 主角: 002421.SZ 达实智能（2026-08-05 除权）")
print("#" * 78)
run(CODE)
run(CODE2)

print("\n" + "#" * 78)
print("# 结论速查")
print("#   None : 原始实际价，除权日有假跳空（历史基准，除权日涨幅会虚高）")
print("#   pre  : 调低除权前历史价，最新价=实际价，序列平滑（技术指标用）")
print("#   post : 调高除权后价格，最新价≠实际价（复权净值用）")
print("#   dypre: 动态前复权，短期窗口通常与 pre 相同")
print("#   基准价(preclose/high_limit): 应为 fq 无关字段 → 涨幅基准可安全用 preclose")
print("#" * 78)
