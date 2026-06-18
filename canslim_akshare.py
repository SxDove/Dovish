"""
CANSLIM A 股筛选器 — akshare 版
对标文章逻辑，七维度完整打分
"""

import time
import json
import sys
import warnings
from pathlib import Path
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

warnings.filterwarnings("ignore")

try:
    import akshare as ak
except ImportError:
    print("请先安装 akshare: pip install akshare pandas numpy")
    raise


# ═══════════════════════════════════════════
#  全局参数（可直接调）
# ═══════════════════════════════════════════

TOP_N = 100              # 扫描多少只（设为 0 则全市场）
RPS_WINDOW = 250         # RPS 计算窗口
NEAR_HIGH_RATIO = 0.85   # N: 距52周高点 ≤ 15%
TURNOVER_MIN = 0.02      # I: 最小换手率 2%
TURNOVER_MAX = 0.15      # I: 最大换手率 15%
EPS_GROWTH_MIN = 25.0    # C: 扣非同比 ≥ 25%
ROE_MIN = 17.0           # A: ROE ≥ 17%

# 市值范围（流通市值）
MIN_MARKET_CAP = 50e8    # 50亿
MAX_MARKET_CAP = 500e8   # 500亿


# RPS 缓存目录（与 akshare 全市场扫描共用，供单股查询加速）
RPS_CACHE_DIR = Path(__file__).parent / "data" / "cache"


def _rps_cache_file(date_str: str = None) -> Path:
    """RPS 缓存文件路径，按日期保存"""
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")
    return RPS_CACHE_DIR / f"rps_cache_{date_str}.json"


def _save_rps_cache(rps_raw: dict, date_str: str = None):
    """保存全市场 return_250 数据 → 供单股查询直接算 RPS 百分位"""
    fp = _rps_cache_file(date_str)
    fp.parent.mkdir(parents=True, exist_ok=True)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(rps_raw, f, ensure_ascii=False, indent=2)
    print(f"  RPS 缓存已保存: {fp.name} ({len(rps_raw)} 只)")


def _load_latest_rps_cache() -> dict | None:
    """加载最近一期的 RPS 缓存：今天 → 昨天 → 前天 → 大前天
    返回 (data_dict, date_str) 或 (None, None)
    """
    for i in range(4):
        d = (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
        fp = _rps_cache_file(d)
        if fp.exists():
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    data = json.load(f)
                print(f"  RPS 缓存命中: {fp.name} ({len(data)} 只)")
                return data, d
            except Exception:
                continue
    print("  ⚠️ 无 RPS 缓存，将无法计算百分位排名")
    return None, None


# ═══════════════════════════════════════════
#  1) 股票池
# ═══════════════════════════════════════════

def get_stock_pool() -> pd.DataFrame:
    """
    获取 A 股池，剔除：
    - ST / 退市
    - 北交所 (8开头)
    - 科创板 (68开头)
    - 创业板 (30开头, 可选)
    """
    df = ak.stock_zh_a_spot_em()
    print(f"  全市场: {len(df)} 只")

    df = df[~df['名称'].str.contains('ST|退', regex=False, na=False)]
    df = df[~df['代码'].str.startswith('8')]   # 北交所
    df = df[~df['代码'].str.startswith('68')]  # 科创板
    df = df[~df['代码'].str.startswith('30')]  # 创业板（可选）

    print(f"  过滤后: {len(df)} 只")
    return df[['代码', '名称', '总市值', '流通市值', '换手率']].copy()


# ═══════════════════════════════════════════
#  2) 技术指标 + RPS
# ═══════════════════════════════════════════

def fetch_hist(code: str) -> dict | None:
    """取历史 K 线，计算技术指标"""
    try:
        start = (datetime.now() - timedelta(days=380)).strftime("%Y%m%d")
        end = datetime.now().strftime("%Y%m%d")
        hist = ak.stock_zh_a_hist(
            symbol=code, period="daily",
            start_date=start, end_date=end, adjust="qfq"
        )
        if hist is None or len(hist) < RPS_WINDOW:
            return None

        # akshare 是正序（旧→新），iloc[-1]=最新
        close = hist['收盘'].values.astype(float)
        high = hist['最高'].values.astype(float)
        low = hist['最低'].values.astype(float)

        ret_250 = (close[-1] - close[-RPS_WINDOW]) / close[-RPS_WINDOW]
        high_52w = float(np.max(close[-RPS_WINDOW:]))
        ma200 = float(np.mean(close[-200:]))

        return {
            'return_250': round(float(ret_250), 6),
            'price': float(close[-1]),
            'high_52w': high_52w,
            'ma200': ma200,
        }
    except Exception:
        return None


# ═══════════════════════════════════════════
#  3) 财务数据（akshare 版）
# ═══════════════════════════════════════════

def fetch_financial(code: str) -> dict:
    """
    获取 C、A 维度所需的财务数据。
    返回: {np_cut_yoy, roe, avg_growth_5yr} 或 {}
    """
    result = {}

    # --- C: 扣非净利润同比 ---
    try:
        df = ak.stock_profit_sheet_by_quarterly_em(symbol=code)
        if df is not None and not df.empty:
            col = '扣除非经常性损益后的净利润'
            if col in df.columns:
                vals = df[col].dropna().values
                if len(vals) >= 2:
                    cur, prev = float(vals[0]), float(vals[1])
                    if prev != 0:
                        result['np_cut_yoy'] = round((cur - prev) / abs(prev) * 100, 2)
    except Exception:
        pass

    # --- A: ROE ---
    try:
        df = ak.stock_financial_abstract(symbol=code)
        if df is not None and not df.empty:
            if '净资产收益率' in df.columns:
                roe_val = df['净资产收益率'].dropna().values
                if len(roe_val) > 0:
                    result['roe'] = round(float(roe_val[0]), 2)
    except Exception:
        pass

    return result


# ═══════════════════════════════════════════
#  4) 逐只打分
# ═══════════════════════════════════════════

def canslim_a_share_screener() -> pd.DataFrame:
    """主流程：获取数据 → 计算 RPS → 逐只打分 → 输出 CSV"""
    t0 = time.time()
    print("=" * 52)
    print("  CANSLIM A 股筛选器")
    print("=" * 52)

    # ── Step 1: 股票池 ──
    print("\n[1/4] 加载股票池...")
    pool = get_stock_pool()

    if TOP_N > 0 and len(pool) > TOP_N:
        pool = pool.nlargest(TOP_N, '流通市值')
        print(f"  取流通市值前 {TOP_N} 只")

    codes = pool['代码'].tolist()
    total = len(codes)
    print(f"\n[2/4] 获取技术指标和财务数据 ({total} 只)...")

    results = []
    for idx, code in enumerate(codes):
        row = pool[pool['代码'] == code].iloc[0]

        # 技术指标
        tech = fetch_hist(code)
        if tech is None:
            continue

        # 财务数据
        fin = fetch_financial(code)

        name = row['名称']
        circ_mv = float(row.get('流通市值', row.get('总市值', 0)))
        turnover = float(row.get('换手率', 0)) / 100.0  # akshare 换手率是 %

        # ── C: 扣非净利润同比 ≥ 25% ──
        eps_growth = fin.get('np_cut_yoy')
        c_pass = eps_growth is not None and eps_growth >= EPS_GROWTH_MIN

        # ── A: ROE ≥ 17% ──
        roe = fin.get('roe')
        a_pass = roe is not None and roe >= ROE_MIN

        # ── N: 接近52周新高 ──
        high_52w = tech['high_52w']
        price = tech['price']
        near_high = price / high_52w if high_52w > 0 else 0
        n_pass = near_high >= NEAR_HIGH_RATIO

        # ── S: 流通市值适中（50~500亿） ──
        s_pass = MIN_MARKET_CAP <= circ_mv <= MAX_MARKET_CAP

        # ── L: RPS ≥ 80（留到后面算，先标记） ──

        # ── I: 换手率适中 ──
        i_pass = TURNOVER_MIN <= turnover <= TURNOVER_MAX

        # ── M: 价格 > 200日均线 ──
        m_pass = price > tech['ma200']

        results.append({
            '代码': code,
            '名称': name,
            'price': price,
            '流通市值(亿)': round(circ_mv / 1e8, 1),
            'return_250': tech['return_250'],
            'near_high_ratio': round(near_high, 4),
            '换手率': round(turnover * 100, 2),
            'ma200': tech['ma200'],
            'c_pass': c_pass,
            'a_pass': a_pass,
            'n_pass': n_pass,
            's_pass': s_pass,
            'i_pass': i_pass,
            'm_pass': m_pass,
            'C': eps_growth,
            'A_roe': roe,
        })

        # 进度
        if (idx + 1) % 20 == 0 or idx == total - 1:
            pct = (idx + 1) / total * 100
            print(f"  进度: {idx+1}/{total} ({pct:.0f}%) — 当前 {name}")

    if not results:
        print("  无有效数据！")
        return pd.DataFrame()

    # ── 保存 RPS 缓存（供单股查询复用） ──
    rps_raw = {r['代码']: r['return_250'] for r in results}
    _save_rps_cache(rps_raw)

    df = pd.DataFrame(results)

    # ── Step 3: 计算 RPS（全市场百分位） ──
    print(f"\n[3/4] 计算 RPS ({len(df)} 只)...")
    df['rps'] = df['return_250'].rank(pct=True) * 100

    # ── L: RPS ≥ 80 ──
    df['l_pass'] = df['rps'] >= 80

    # ── Step 4: 综合打分 ──
    print("\n[4/4] 七维度打分...")
    score_cols = ['c_pass', 'a_pass', 'n_pass', 's_pass', 'l_pass', 'i_pass', 'm_pass']
    df['得分'] = df[score_cols].sum(axis=1)

    # 排序
    df = df.sort_values(['得分', 'rps'], ascending=[False, False])

    # 格式化输出
    output = pd.DataFrame({
        '代码': df['代码'],
        '名称': df['名称'],
        '得分': df['得分'].astype(int),
        'RPS': df['rps'].round(1),
        'C_扣非同比': df['C'].apply(lambda x: f"{x:.1f}%" if pd.notna(x) else "-"),
        'A_ROE': df['A_roe'].apply(lambda x: f"{x:.1f}%" if pd.notna(x) else "-"),
        'N_距高点': df['near_high_ratio'].apply(lambda x: f"{x:.1%}"),
        'S_流通市值': df['流通市值(亿)'].apply(lambda x: f"{x:.0f}亿"),
        'I_换手率': df['换手率'].apply(lambda x: f"{x:.1f}%"),
        'M_均线上方': df['m_pass'].apply(lambda x: "✅" if x else "❌"),
        '价格': df['price'].round(2),
    })

    # 保存 CSV
    csv_path = f"canslim_a_share_{datetime.now().strftime('%Y%m%d')}.csv"
    output.to_csv(csv_path, index=False, encoding='utf-8-sig')
    elapsed = round(time.time() - t0, 1)

    print(f"\n{'=' * 52}")
    print(f"  扫描完成！耗时 {elapsed} 秒")
    print(f"  共扫描 {len(df)} 只，得分分布:")
    for score in range(7, -1, -1):
        count = len(df[df['得分'] == score])
        if count > 0:
            bar = "█" * count
            print(f"    {score}分: {count}只 {bar}")
    print(f"\n  结果已保存: {csv_path}")
    print(f"{'=' * 52}")

    return output


# ═══════════════════════════════════════════
#  单股查询
# ═══════════════════════════════════════════

def query_single_stock(code: str) -> dict | None:
    """
    查询单只股票的 CANSLIM 评分。

    思路：
    - 技术面（N/M）和财务面（C/A）单只快速算出
    - RPS（L 维度）从全市场缓存中读，避免扫描全场
    - 缓存优先今天，没有就用最近一天
    """
    t0 = time.time()
    print(f"\n🔍 单股 CANSLIM 查询: {code}")

    # ── Step 1: 快照行情中定位该股 ──
    try:
        spot = ak.stock_zh_a_spot_em()
        stock_row = spot[spot['代码'] == code]
        if stock_row.empty:
            print(f"  ❌ 未找到代码 {code}")
            return None
        row = stock_row.iloc[0]
        name = row['名称']
        circ_mv = float(row.get('流通市值', 0))
        turnover = float(row.get('换手率', 0)) / 100.0  # akshare 是 %
        price = float(row.get('最新价', 0))
        print(f"  📄 {name} | 价格={price:.2f} | 流通市值={circ_mv/1e8:.1f}亿 | 换手率={turnover*100:.2f}%")
    except Exception as e:
        print(f"  ❌ 获取行情失败: {e}")
        return None

    # ── Step 2: 技术指标 ──
    tech = fetch_hist(code)
    if tech is None:
        print("  ❌ 技术指标获取失败（历史数据不足 250 日？）")
        return None

    high_52w = tech['high_52w']
    near_high = price / high_52w if high_52w > 0 else 0
    print(f"  📊 250日涨幅={tech['return_250']*100:.2f}% | 距52周高={near_high:.1%} | MA200={tech['ma200']:.2f}")

    # ── Step 3: 财务数据 ──
    fin = fetch_financial(code)
    eps_growth = fin.get('np_cut_yoy')
    roe = fin.get('roe')
    print(f"  💰 扣非同比={eps_growth}% | ROE={roe}%" if eps_growth and roe else
          f"  💰 扣非同比={eps_growth or '暂无'}% | ROE={roe or '暂无'}%")

    # ── Step 4: RPS — 优先从缓存加载 ──
    rps_cache, cache_date_str = _load_latest_rps_cache()
    if rps_cache and code in rps_cache:
        ret_250 = rps_cache[code]
        values = np.array(list(rps_cache.values()))
        pct_rank = (values < ret_250).sum() / len(values) * 100
        rps = round(pct_rank, 1)
        suffix = "缓存（今天）" if cache_date_str == datetime.now().strftime("%Y%m%d") else f"缓存（{cache_date_str}）"
        print(f"  📈 RPS={rps}（{suffix}，基于{len(values)}只全市场排名）")
    else:
        rps = None
        print("  ⚠️ 该股不在 RPS 缓存中，L 维度无法评分")

    # ── Step 5: M 维度（沪深300大势） ──
    try:
        idx = ak.stock_zh_index_daily(symbol="sh000300")
        idx_close = idx['close'].values
        m_pass = idx_close[-1] > np.mean(idx_close[-200:])
    except Exception:
        m_pass = False
    print(f"  🌐 沪深300 > 200MA: {'✅' if m_pass else '❌'}")

    # ── Step 6: 七维度打分 ──
    score = 0
    score_detail = {}

    # C
    c_pass = eps_growth is not None and eps_growth >= EPS_GROWTH_MIN
    score_detail['C'] = {'pass': c_pass, 'val': f"{eps_growth:.1f}%" if eps_growth else "暂无"}
    if c_pass:
        score += 1

    # A
    a_pass = roe is not None and roe >= ROE_MIN
    score_detail['A'] = {'pass': a_pass, 'val': f"{roe:.1f}%" if roe else "暂无"}
    if a_pass:
        score += 1

    # N
    n_pass = near_high >= NEAR_HIGH_RATIO
    score_detail['N'] = {'pass': n_pass, 'val': f"{near_high:.1%}"}
    if n_pass:
        score += 1

    # S
    s_pass = MIN_MARKET_CAP <= circ_mv <= MAX_MARKET_CAP
    score_detail['S'] = {'pass': s_pass, 'val': f"{circ_mv/1e8:.1f}亿"}
    if s_pass:
        score += 1

    # L
    l_pass = rps is not None and rps >= 80
    score_detail['L'] = {'pass': l_pass, 'val': rps if rps else "无缓存"}
    if l_pass:
        score += 1

    # I
    i_pass = TURNOVER_MIN <= turnover <= TURNOVER_MAX
    score_detail['I'] = {'pass': i_pass, 'val': f"{turnover*100:.2f}%"}
    if i_pass:
        score += 1

    # M
    score_detail['M'] = {'pass': m_pass, 'val': m_pass}

    elapsed = round(time.time() - t0, 1)
    print(f"\n{'=' * 52}")
    print(f"  {name} ({code}) — CANSLIM 评分: {score}/7")
    print(f"{'=' * 52}")
    print(f"  ✅ C（扣非同比≥{EPS_GROWTH_MIN}%）: {'通过' if c_pass else '未通过'} ({score_detail['C']['val']})")
    print(f"  ✅ A（ROE≥{ROE_MIN}%）    : {'通过' if a_pass else '未通过'} ({score_detail['A']['val']})")
    print(f"  ✅ N（距52周高≤{1-NEAR_HIGH_RATIO:.0%}%） : {'通过' if n_pass else '未通过'} ({score_detail['N']['val']})")
    print(f"  ✅ S（{MIN_MARKET_CAP/1e8:.0f}~{MAX_MARKET_CAP/1e8:.0f}亿流通）: {'通过' if s_pass else '未通过'} ({score_detail['S']['val']})")
    print(f"  ✅ L（RPS≥80）: {'通过' if l_pass else '未通过'} ({score_detail['L']['val']})")
    print(f"  ✅ I（换手率{TURNOVER_MIN*100:.0f}~{TURNOVER_MAX*100:.0f}%） : {'通过' if i_pass else '未通过'} ({score_detail['I']['val']})")
    print(f"  ✅ M（沪深300>200MA）: {'通过' if m_pass else '未通过'}")
    print(f"\n  耗时: {elapsed} 秒")
    print(f"{'=' * 52}")

    return {
        '代码': code,
        '名称': name,
        '得分': score,
        'RPS': rps,
        '价格': price,
        'C_扣非同比': score_detail['C']['val'],
        'A_ROE': score_detail['A']['val'],
        'N_距高点': score_detail['N']['val'],
        'S_流通市值': score_detail['S']['val'],
        'I_换手率': score_detail['I']['val'],
        'M_均线上方': '✅' if m_pass else '❌',
    }


# ═══════════════════════════════════════════
#  入口
# ═══════════════════════════════════════════

if __name__ == '__main__':
    if len(sys.argv) > 1:
        code = sys.argv[1].strip()
        query_single_stock(code)
    else:
        df = canslim_a_share_screener()
        print("\n>>> Top 10:")
        print(df.head(10)[['代码', '名称', '得分', 'RPS', 'C_扣非同比', 'A_ROE', 'N_距高点']].to_string(index=False))
