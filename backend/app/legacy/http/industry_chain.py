# -*- coding: utf-8 -*-
"""
产业链行业大观 · 后端 API
========================
用同花顺行业板块(90个)构建 11 大产业链的多链路有向图：
  - 节点 = 行业板块(可属于多条链)
  - 链   = 11 大类(能源资源/材料化工/新能源/科技电子/消费医药/农林牧渔/地产基建/金融服务/军工制造/交运物流/消费服务)
  - 边   = 上游→下游(行内) + 跨链边(一个行业可跨链连接)
返回: { chains, nodes, edges }
"""
import urllib.request, re, sys, json, threading
from concurrent.futures import ThreadPoolExecutor
from fastapi import APIRouter, HTTPException

from app.core.config import get_settings

router = APIRouter(prefix="/api/industry-chain", tags=["industry-chain"])

# ═══════════════════════════════════════════════
#  产业链分类映射（一个行业可属于多条链，多层级）
#  结构: { 行业名: [ (链名, 层级) ... ] }
#  层级: 上游 / 中游 / 下游
# ═══════════════════════════════════════════════
INDUSTRY = {
    # ── 1. 能源资源 ──
    "煤炭开采加工": [("能源资源", "上游")],
    "油气开采及服务": [("能源资源", "上游")],
    "石油加工贸易": [("能源资源", "上游")],
    "贵金属": [("能源资源", "上游")],
    "工业金属": [("能源资源", "上游")],
    "小金属": [("能源资源", "上游")],
    "能源金属": [("能源资源", "上游")],
    "金属新材料": [("能源资源", "上游")],
    "电力": [("能源资源", "中游")],
    "电网设备": [("能源资源", "中游")],
    "燃气": [("能源资源", "中游")],
    "钢铁": [("能源资源", "下游"), ("地产基建", "上游")],

    # ── 2. 材料化工 ──
    "化学原料": [("材料化工", "上游"), ("消费医药", "上游")],
    "化学制品": [("材料化工", "上游")],
    "化学纤维": [("材料化工", "上游"), ("消费医药", "上游")],
    "农化制品": [("材料化工", "上游"), ("农林牧渔", "上游")],
    "塑料制品": [("材料化工", "中游")],
    "橡胶制品": [("材料化工", "中游")],
    "非金属材料": [("材料化工", "中游"), ("地产基建", "上游")],
    "包装印刷": [("材料化工", "下游"), ("消费医药", "下游")],
    "造纸": [("材料化工", "下游")],
    "纺织制造": [("材料化工", "下游"), ("消费医药", "下游")],

    # ── 3. 新能源 ──
    "光伏设备": [("新能源", "上游"), ("科技电子", "中游")],
    "风电设备": [("新能源", "上游")],
    "电池": [("新能源", "上游"), ("科技电子", "中游")],
    "电子化学品": [("新能源", "上游"), ("科技电子", "上游")],
    "其他电源设备": [("新能源", "中游")],
    "电机": [("新能源", "中游"), ("地产基建", "中游")],
    "环保设备": [("新能源", "中游")],
    "环境治理": [("新能源", "中游")],
    "汽车整车": [("新能源", "下游")],
    "汽车零部件": [("新能源", "下游")],
    "汽车服务及其他": [("新能源", "下游")],

    # ── 4. 科技电子 ──
    "半导体": [("科技电子", "上游"), ("军工制造", "上游"), ("新能源", "上游")],
    "元件": [("科技电子", "上游")],
    "光学光电子": [("科技电子", "中游")],
    "其他电子": [("科技电子", "中游")],
    "消费电子": [("科技电子", "中游")],
    "通信设备": [("科技电子", "中游")],
    "通信服务": [("科技电子", "中游")],
    "计算机设备": [("科技电子", "下游")],
    "软件开发": [("科技电子", "下游")],
    "IT服务": [("科技电子", "下游")],
    "游戏": [("科技电子", "下游")],
    "文化传媒": [("科技电子", "下游")],
    "影视院线": [("科技电子", "下游")],

    # ── 5. 消费医药 ──
    "化学制药": [("消费医药", "上游")],
    "生物制品": [("消费医药", "上游")],
    "中药": [("消费医药", "上游")],
    "医疗器械": [("消费医药", "上游")],
    "医药商业": [("消费医药", "中游")],
    "医疗服务": [("消费医药", "中游")],
    "白酒": [("消费医药", "下游")],
    "饮料制造": [("消费医药", "下游")],
    "食品加工制造": [("消费医药", "下游")],
    "零售": [("消费医药", "下游"), ("消费服务", "下游")],
    "互联网电商": [("消费医药", "下游")],
    "美容护理": [("消费医药", "下游")],
    "服装家纺": [("消费医药", "下游")],
    "小家电": [("消费医药", "下游"), ("地产基建", "下游")],
    "白色家电": [("消费医药", "下游"), ("地产基建", "下游")],
    "黑色家电": [("消费医药", "下游"), ("地产基建", "下游")],
    "厨卫电器": [("消费医药", "下游"), ("地产基建", "下游")],
    "家居用品": [("消费医药", "下游"), ("地产基建", "下游")],

    # ── 6. 农林牧渔·粮食 ──
    "种植业与林业": [("农林牧渔", "上游")],
    "养殖业": [("农林牧渔", "中游")],
    "农产品加工": [("农林牧渔", "下游")],

    # ── 7. 地产基建 ──
    "建筑材料": [("地产基建", "上游")],
    "工程机械": [("地产基建", "中游")],
    "专用设备": [("地产基建", "中游"), ("军工制造", "中游")],
    "轨交设备": [("地产基建", "中游")],
    "通用设备": [("地产基建", "中游"), ("军工制造", "中游")],
    "自动化设备": [("地产基建", "中游"), ("军工制造", "中游")],
    "建筑装饰": [("地产基建", "下游")],
    "房地产": [("地产基建", "下游")],

    # ── 8. 金融服务 ──
    "银行": [("金融服务", "中游")],
    "证券": [("金融服务", "中游")],
    "保险": [("金融服务", "中游")],
    "多元金融": [("金融服务", "下游")],
    "贸易": [("金融服务", "下游")],
    "综合": [("金融服务", "下游")],

    # ── 9. 军工制造 ──
    "军工电子": [("军工制造", "上游")],
    "军工装备": [("军工制造", "中游")],

    # ── 10. 交运物流 ──
    "公路铁路运输": [("交运物流", "中游")],
    "机场航运": [("交运物流", "中游"), ("消费服务", "中游")],
    "港口航运": [("交运物流", "中游")],
    "物流": [("交运物流", "下游")],

    # ── 11. 消费服务 ──
    "旅游及酒店": [("消费服务", "下游")],
    "教育": [("消费服务", "下游")],
    "其他社会服务": [("消费服务", "下游")],

    # ══ 题材节点（同花顺90行业无独立板块, 用对应行业ETF补数据, 涨幅来自ETF K线）══
    "半导体设备": [("科技电子", "上游")],            # ETF 159516
    "创新药": [("消费医药", "上游")],                 # ETF 159992
    "机器人": [("科技电子", "中游"), ("地产基建", "中游")],  # ETF 562500
    "算力·人工智能": [("科技电子", "中游")],          # ETF 159819
    "工业母机": [("地产基建", "中游"), ("军工制造", "中游")],  # ETF 159667
    "金融科技": [("金融服务", "中游")],               # ETF 159851
}

# 链元数据（颜色 / 顺序）
CHAINS = {
    "能源资源": {"color": "#f97316", "order": 1},
    "材料化工": {"color": "#84cc16", "order": 2},
    "新能源": {"color": "#22c55e", "order": 3},
    "科技电子": {"color": "#3b82f6", "order": 4},
    "消费医药": {"color": "#ec4899", "order": 5},
    "农林牧渔": {"color": "#a3e635", "order": 6},
    "地产基建": {"color": "#d97706", "order": 7},
    "金融服务": {"color": "#eab308", "order": 8},
    "军工制造": {"color": "#ef4444", "order": 9},
    "交运物流": {"color": "#06b6d4", "order": 10},
    "消费服务": {"color": "#a855f7", "order": 11},
}

# 显式跨链边: (上游行业, 下游行业) — 跨大类连接
CROSS_EDGES = [
    ("钢铁", "建筑装饰"),          # 能源→地产基建
    ("钢铁", "汽车零部件"),        # 能源→新能源车
    ("能源金属", "电池"),          # 能源→新能源
    ("电池", "消费电子"),          # 新能源→科技
    ("化学原料", "化学制药"),      # 材料化工→医药
    ("化学纤维", "服装家纺"),      # 材料化工→消费
    ("包装印刷", "食品加工制造"),  # 材料化工→消费
    ("非金属材料", "建筑材料"),    # 材料化工→地产基建
    ("半导体", "军工电子"),        # 科技→军工
    ("半导体", "通信设备"),        # 科技→通信
    ("半导体", "汽车零部件"),      # 科技→新能源车
    ("光伏设备", "电力"),          # 新能源→能源
    ("通用设备", "军工装备"),      # 基建→军工
    ("自动化设备", "军工装备"),    # 基建→军工
    ("纺织制造", "服装家纺"),      # 材料→消费
    ("旅游及酒店", "机场航运"),    # 消费服务→交运
    ("零售", "物流"),              # 消费→交运
    ("石油加工贸易", "化学原料"),  # 能源→化工
    # 题材边（ETF题材节点 → 上下游行业）
    ("半导体设备", "半导体"),        # 设备是晶圆厂上游→半导体
    ("半导体设备", "消费电子"),      # 设备→下游电子制造
    ("创新药", "医药商业"),          # 研发→流通
    ("创新药", "医疗服务"),          # 研发→医院/服务
    ("机器人", "汽车零部件"),        # 机器人→新能源车零部件
    ("机器人", "消费电子"),          # 机器人→电子制造
    ("机器人", "自动化设备"),        # 机器人驱动自动化设备
    ("算力·人工智能", "软件开发"),   # AI算力→软件
    ("算力·人工智能", "计算机设备"), # AI算力→服务器/计算机
    ("算力·人工智能", "文化传媒"),   # AI→内容/传媒
    ("工业母机", "通用设备"),        # 机床→通用设备
    ("工业母机", "军工装备"),        # 机床→军工作业
    ("金融科技", "证券"),            # 金融IT→券商
    ("金融科技", "银行"),            # 金融IT→银行
]

# 题材节点 → 代表ETF(用来补涨幅; 同花顺90行业无这些板块)
# 格式: { 题材名: (tushare代码, ETF名称) }
THEME_ETF = {
    "半导体设备": ("159516.SZ", "半导体设备ETF"),
    "创新药": ("159992.SZ", "创新药ETF"),
    "机器人": ("562500.SH", "机器人ETF"),
    "算力·人工智能": ("159819.SZ", "人工智能ETF"),
    "工业母机": ("159667.SZ", "工业母机ETF"),
    "金融科技": ("159851.SZ", "金融科技ETF"),
}

# THS 行业板块 Cookie 从本机环境变量读取，禁止把登录凭据写入源码。
_THS_COOKIE = get_settings().ths_cookie


def _ths_cookie():
    if not _THS_COOKIE:
        raise HTTPException(
            status_code=503,
            detail="缺少 THS_COOKIE 环境变量；请先从同花顺网页登录并配置本机环境变量。",
        )
    return _THS_COOKIE


# ── 缓存: 90 个板块日K/加权涨幅, 避免每次请求重复抓取 ──
_trend_cache_lock = threading.Lock()
_trend_cache = {"ts": None, "data": None}
_CACHE_TTL = 300  # 秒, 5 分钟


def _fetch_ths_board_codes():
    """从同花顺行业板块总页抓取 {行业名: 板块指数code}, 共 90 个。

    主页导航区罗列全部 90 个板块的 detail/code 链接:
      <a href=".../detail/code/881121/" ...>半导体</a>
    """
    headers = {"User-Agent": "Mozilla/5.0 Chrome/120 Safari/537.36",
               "Cookie": _ths_cookie(), "Referer": "https://q.10jqka.com.cn/"}
    req = urllib.request.Request("https://q.10jqka.com.cn/thshy/", headers=headers)
    html = urllib.request.urlopen(req, timeout=15).read().decode("gbk", "ignore")
    pairs = re.findall(r"detail/code/(\d+)[^>]*>\s*([^<]+?)\s*</a>", html)
    return {name.strip(): code for code, name in pairs}


def _fetch_ths_board_kline(code):
    """抓单个板块指数日K, 返回收盘价序列(按时间升序)。

    同花顺板块指数日K: https://d.10jqka.com.cn/v6/line/48_{code}/01/last.js
    返回 quotebridge_v6_line_48_{code}_01_last({...data:"日期,开,高,低,收,量,额,...,0;..."})
    """
    url = f"https://d.10jqka.com.cn/v6/line/48_{code}/01/last.js"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Chrome/120 Safari/537.36",
                                               "Cookie": _ths_cookie(), "Referer": "https://q.10jqka.com.cn/"})
    t = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "ignore")
    obj = json.loads(re.search(r"\((\{.*\})\)$", t, re.DOTALL).group(1))
    closes = []
    for row in obj["data"].split(";"):
        if not row:
            continue
        parts = row.split(",")
        try:
            closes.append(float(parts[4]))  # 第5列 = 收盘价
        except Exception:
            continue
    return closes


def _calc_weighted_gain(closes):
    """由收盘序列计算 5/10/20 日涨跌幅(%) 及加权值。

    加权 = 5日×0.3 + 10日×0.3 + 20日×0.4  (用户选定, 偏趋势)
    涨幅 = (收盘[last] / 收盘[last-n] - 1) * 100
    """
    if not closes or len(closes) < 21:
        return None
    close = closes[-1]

    def nday(n):
        return (close / closes[-1 - n] - 1) * 100

    d5, d10, d20 = nday(5), nday(10), nday(20)
    weighted = d5 * 0.3 + d10 * 0.3 + d20 * 0.4
    return {"d5": d5, "d10": d10, "d20": d20, "weighted": weighted}


def _fetch_ths_trend_map():
    """并发抓取全部板块的 5/10/20 日加权涨幅。

    返回 {行业名: {"d5":.., "d10":.., "d20":.., "weighted":..}}
    """
    global _trend_cache
    now = __import__("time").time()
    with _trend_cache_lock:
        if _trend_cache["data"] is not None and now - _trend_cache["ts"] < _CACHE_TTL:
            return _trend_cache["data"]
    codes = _fetch_ths_board_codes()

    def one(item):
        name, code = item
        try:
            closes = _fetch_ths_board_kline(code)
            g = _calc_weighted_gain(closes)
            return name, g
        except Exception:
            return name, None

    result = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for name, g in ex.map(one, codes.items()):
            result[name] = g
    with _trend_cache_lock:
        _trend_cache = {"ts": now, "data": result}
    return result


# 题材ETF加权涨幅缓存 (与板块缓存同 TTL)
_theme_cache_lock = threading.Lock()
_theme_cache = {"ts": None, "data": None}


def _fetch_theme_etf_trend():
    """用题材ETF拉昨日K线, 计算 5/10/20 日加权涨幅 + 当日涨跌。

    题材节点(半导体设备/创新药等)在同花顺90行业板块里没有独立板块,
    所以用对应行业 ETF 的日K(来自 tushare fund_daily, 经 sectors 的 _fetch_one)
    来算加权涨幅, 公式与行业板块一致: 5日×0.3 + 10日×0.3 + 20日×0.4。

    返回: (pct_map, trend_map)
      pct_map   {题材名: 当日涨跌幅%}
      trend_map {题材名: {"d5":..,"d10":..,"d20":..,"weighted":..}}
    """
    global _theme_cache
    import time as _t
    now = _t.time()
    with _theme_cache_lock:
        if _theme_cache["data"] is not None and now - _theme_cache["ts"] < _CACHE_TTL:
            return _theme_cache["data"]

    try:
        from app.legacy.http.sectors import _fetch_one
        from app.data_sources.tushare.client import get_client
        ts = get_client()
    except Exception:
        return {}, {}

    def nday(closes, n):
        if len(closes) > n and closes[-1 - n] > 0:
            return (closes[-1] / closes[-1 - n] - 1) * 100
        return None

    pct_map, trend_map = {}, {}
    for name, (code, etfname) in THEME_ETF.items():
        try:
            r = _fetch_one(ts, (code, etfname, "行业", name))
            if not r:
                continue
            d5, d10, d20 = r["gain_5d"], r["gain_10d"], r["gain_20d"]
            weighted = None
            if d5 is not None and d10 is not None and d20 is not None:
                weighted = d5 * 0.3 + d10 * 0.3 + d20 * 0.4
            pct_map[name] = r["change_pct"]
            trend_map[name] = {"d5": d5, "d10": d10, "d20": d20, "weighted": weighted}
        except Exception:
            continue

    with _theme_cache_lock:
        _theme_cache = {"ts": now, "data": (pct_map, trend_map)}
    return pct_map, trend_map


def _fetch_ths_board_pct():
    """抓取同花顺行业板块今日涨跌幅, 返回 {行业名: 涨跌幅%}

    同花顺行业板块共 90 个(标准一级行业), 分 2 页 (page=1/2):
      页1: 50 个, 页2: 40 个 (按涨跌幅降序)。
    旧版只抓第 1 页漏了 40 个, 这里循环两页合并补齐全部 90 个。
    """
    headers = {"User-Agent": "Mozilla/5.0 Chrome/120 Safari/537.36",
               "Cookie": _ths_cookie(), "Referer": "https://q.10jqka.com.cn/"}
    pct = {}
    for page in (1, 2):
        try:
            url = f"https://q.10jqka.com.cn/thshy/index/field/199112/order/desc/page/{page}/"
            req = urllib.request.Request(url, headers=headers)
            html = urllib.request.urlopen(req, timeout=15).read().decode("gbk", "ignore")
            rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.DOTALL)
            for row in rows:
                name_m = re.search(r"detail/code/\d+[^>]*>\s*([^<]+)</a>", row)
                if not name_m:
                    continue
                name = name_m.group(1).strip()
                # 取该行第一个浮点数(涨跌幅在名称后)
                nums = re.findall(r"-?\d+\.\d+", row)
                if nums:
                    pct[name] = float(nums[0])
        except Exception:
            continue
    return pct


def _build_graph():
    """构建 节点 + 行内边 + 跨链边 图结构"""
    nodes = []
    node_map = {}
    # 当日涨跌幅 + 5/10/20日加权涨幅
    pct_map = _fetch_ths_board_pct()
    trend_map = _fetch_ths_trend_map()
    # 题材节点(半导体设备/创新药等)用ETF补涨幅, 合并进映射
    try:
        _t_pct, _t_trend = _fetch_theme_etf_trend()
        pct_map.update(_t_pct)
        trend_map.update(_t_trend)
    except Exception:
        pass

    # 节点
    for ind, memberships in INDUSTRY.items():
        chains = [{"chain": c, "level": lv} for c, lv in memberships]
        node = {
            "id": ind,
            "name": ind,
            "chains": chains,
            "pct": pct_map.get(ind),
            "trend": trend_map.get(ind),
        }
        nodes.append(node)
        node_map[ind] = node

    edges = []
    # 行内边: 同链内 上游→中游→下游 (每级到下一级全连)
    for chain in CHAINS:
        levels = {"上游": [], "中游": [], "下游": []}
        for ind, memberships in INDUSTRY.items():
            for c, lv in memberships:
                if c == chain:
                    levels[lv].append(ind)
        for up in levels["上游"]:
            for mid in levels["中游"]:
                edges.append({"from": up, "to": mid, "type": "chain", "chain": chain})
        for mid in levels["中游"]:
            for down in levels["下游"]:
                edges.append({"from": mid, "to": down, "type": "chain", "chain": chain})

    # 跨链边
    for f, t in CROSS_EDGES:
        edges.append({"from": f, "to": t, "type": "cross"})

    chains_out = []
    for name, meta in sorted(CHAINS.items(), key=lambda x: x[1]["order"]):
        chains_out.append({"name": name, "color": meta["color"]})

    return {"chains": chains_out, "nodes": nodes, "edges": edges, "total": len(nodes)}


@router.get("")
def get_industry_chain():
    """返回产业链行业大观图结构"""
    return _build_graph()
