# -*- coding: utf-8 -*-
# ============================================================================
# PT平台研究环境 —— 全市场概念板块统计
# 用途：展示所有概念，每个概念包含几只个股，统计概念总数
# 实现：get_all_securities 全市场股票 → 逐只 get_stock_blocks 取 GN(概念)
#       聚合统计每概念成分股数量
# 注意：全市场约 5000 只，逐只调用约需几分钟，请耐心等待（每 500 只打印进度）
# 跑完把完整输出贴回给 Claude。
# ============================================================================

import pandas as pd

# 通用/交易性概念排除清单（统计业务概念时剔除，展示全部时不过滤）
# 与 打板策略-PT-邮件版.py 的 EXCLUDE_CONCEPTS 保持一致
EXCLUDE = {
    # ---- 交易通道 / 指数成分 ----
    '转融券标的', '融资融券',
    '深股通', '沪股通', '沪伦通', 'AH股',
    '科创企业同股同权', '科创企业同股不同权',
    '纳入富时罗素', '标普道琼斯中国', 'MSCI概念',
    '上证50', '茅指数', '高股息100', '出海50', '筹码集中100',
    # ---- 市值 / 价格 / 风格分类 ----
    '大盘股', '中盘股', '小盘股', '微盘股概念',
    '低价股', '高价股', '微利股', '红利股', '价值股',
    '周期股', '顺周期', '破净股', '红利破净', '白马股',
    '龙头股', '行业龙头', '超级品牌', '中字头', '消费精选',
    # ---- 股东 / 资金 / 国资 ----
    '政府控股', '国企改革', '央企央资', '大央企重组', '双百企业',
    '上海国资改革', '深圳国资改革', '陕西国企改革', '湖北国企改革', '河南国企改革',
    '汇金持股', '证金持股', 'QFII重仓', '养老金持股', '社保重仓',
    '股权激励', '举牌概念', '回购增持再贷款',
    '国家大基金持股', '大基金二期', '独角兽概念',
    '参股民营银行', '参股券商', '参股保险', '参股基金',
    '参股新三板', '参股三板精选层',
    # ---- 业绩 / 事件 / 情绪标签 ----
    'ST概念', '摘帽', '高送转', '高商誉',
    '26中报预增', '26中报预减', '26中报业绩反转',
    '含可转债', '新股与次新股', 'C股(上市次日至五日)',
    '分拆上市预期',
    '昨日涨停', '昨日首板', '昨日连板', '昨日触板',
    '昨日高振幅', '昨日高换手',
    # ---- 名称变体保险（市场数据里可能不出现，留着无害） ----
    '沪深300', '中证500', '创业板综', '科创板', '沪港通', '深港通',
    '预盈预增', '预亏预减', '送转预期', '员工持股', '标普概念', '富时概念', '含H股',
}


def main():
    print("#" * 78)
    print("# 全市场概念板块统计（get_stock_blocks / GN 键）")
    print("#" * 78)

    # PTrade 全市场股票：get_Ashares（返回 list），失败时回退 get_trend_data 键
    try:
        stocks = list(get_Ashares())
    except Exception:
        stocks = list(get_trend_data().keys())
    stocks = [str(s) for s in stocks]
    print(f"全市场股票: {len(stocks)} 只")

    concept_holder = {}   # 概念名 -> set(成分股代码)
    total_blocks = 0      # 累计取到的板块条目（含 GN 外）
    fail = 0
    for i, code in enumerate(stocks):
        try:
            blocks = get_stock_blocks(code)
            if not blocks:
                fail += 1
                continue
            gn = blocks.get('GN') or []
            for item in gn:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    name = str(item[1])
                    concept_holder.setdefault(name, set()).add(code)
                    total_blocks += 1
        except Exception:
            fail += 1
            continue
        if (i + 1) % 500 == 0:
            print(f"  进度 {i + 1}/{len(stocks)} ...")

    print(f"\n取板块成功: {len(stocks) - fail}/{len(stocks)} | 失败/无数据: {fail}")
    print(f"概念总数: {len(concept_holder)} 个")

    rows = sorted(((name, len(codes)) for name, codes in concept_holder.items()),
                  key=lambda x: (-x[1], x[0]))

    print("\n===== 全部概念（按成分股数降序） =====")
    for name, cnt in rows:
        print(f"  {name}: {cnt} 只")

    # 排除通用概念后的业务概念统计
    biz = [(n, c) for n, c in rows if n not in EXCLUDE]
    print("\n===== 业务概念（排除通用清单后） =====")
    print(f"业务概念总数: {len(biz)} 个")
    print("TOP30（成分股最多）：")
    for name, cnt in biz[:30]:
        print(f"  {name}: {cnt} 只")

    # 个股概念数分布
    print("\n===== 个股持有概念数分布 =====")
    per_stock = {}
    for name, codes in concept_holder.items():
        for c in codes:
            per_stock[c] = per_stock.get(c, 0) + 1
    from collections import Counter
    dist = Counter(per_stock.values())
    for k in sorted(dist):
        print(f"  {k} 个概念: {dist[k]} 只股票")
    print(f"  中位概念数: {sorted(per_stock.values())[len(per_stock)//2]}")

    print("\n# 结论速查")
    print(f"#   概念总数: {len(concept_holder)} | 业务概念: {len(biz)} | 个股平均概念数: {sum(per_stock.values()) / max(1, len(per_stock)):.1f}")


print("#" * 78)
print("# PT研究 —— 全市场概念统计")
print("#" * 78)
main()
