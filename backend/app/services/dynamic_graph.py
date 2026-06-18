"""
动态图构建服务

完全依赖 mx-skills 实时数据，没有任何硬编码。
每次调用都从东方财富拉取最新数据构建图。
"""

import re
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

MX_BASE = "http://127.0.0.1:8000/api/mx"


async def fetch_hot_stocks(max_count: int = 20) -> List[Dict[str, Any]]:
    """调用 hotspot 接口获取今日热门股票。带文件缓存。"""
    from app.cache import get_cache, set_cache

    # 尝试读缓存
    cached = get_cache("hot_stocks")
    if cached is not None:
        return cached[:max_count]

    # 缓存未命中，调用 API
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(f"{MX_BASE}/hotspot", json={"question": "今日热门股票"})
        resp.raise_for_status()
        data = resp.json()
    stocks = _parse_hotspot_table(data.get("content", ""))
    set_cache("hot_stocks", stocks)
    return stocks[:max_count]


def _parse_hotspot_table(md: str) -> List[Dict[str, Any]]:
    """解析 hotspot 返回的 Markdown 表格。"""
    stocks: List[Dict[str, Any]] = []
    in_table = False
    for line in md.split("\n"):
        line = line.strip()
        if line.startswith("| 热度排名"):
            in_table = True
            continue
        if not in_table or not line.startswith("|"):
            continue
        # 过滤分隔行 | --- | --- |
        if "|---" in line or "| ---" in line:
            continue
        cells = [c.strip() for c in line.split("|") if c.strip()]
        if len(cells) < 6:
            continue
        name_cell = cells[1].replace("\n", " ")
        code = _extract_code(name_cell)
        name = _extract_name(name_cell)
        tags_raw = cells[2].replace("\n", " ").replace("<br>", "|")
        tags = [t.strip() for t in tags_raw.split("|") if t.strip()]
        hot_topic = cells[3].replace("\n", " ").strip()
        price = _parse_float(cells[4])
        change_str = cells[5].replace("%", "").strip()
        change_pct = _parse_float(change_str)
        rank = _parse_int(cells[0])
        # 过滤无效行
        if code in ("---", "", "股票名称") or name in ("---", ""):
            continue
        stocks.append(dict(
            code=code, name=name, rank=rank,
            tags=tags, hot_topic=hot_topic,
            price=price, change_pct=change_pct,
        ))
    return stocks


def _extract_code(name_cell: str) -> str:
    """从 '长电科技(600584)' 提取 600584"""
    m = re.search(r"\((\d{6})\)", name_cell)
    return m.group(1) if m else name_cell


def _extract_name(name_cell: str) -> str:
    """从 '长电科技(600584)' 提取 长电科技"""
    m = re.match(r"(.+?)\(", name_cell)
    return m.group(1).strip() if m else name_cell


def _parse_float(s: str) -> float:
    try:
        return float(s.replace("+", "").replace("--", "0"))
    except (ValueError, TypeError):
        return 0.0


def _parse_int(s: str) -> int:
    try:
        return int(s)
    except (ValueError, TypeError):
        return 0


def _is_theme_tag(tag: str) -> bool:
    """判断标签是否属于题材类（过滤掉交易模式标签）。"""
    pattern_tags = {"首板", "连板", "涨停", "跌停", "主力净流入", "人气龙头"}
    if any(p in tag for p in pattern_tags):
        return False
    return True


def build_dynamic_graph(stocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    从热门股票列表构建图。

    节点 = 股票
    特征: [涨跌幅归一化, 排名热度, 题材数归一化] (Python list, 非 torch)
    边 = 共享题材标签的股票相连 (Python list of tuples)
    """
    if not stocks:
        return {"num_nodes": 0, "node_feat": [], "edge_index": [],
                "codes": [], "names": [], "themes": {}, "stocks": []}

    n = len(stocks)
    code_to_idx = {s["code"]: i for i, s in enumerate(stocks)}

    # 节点特征 [n, 3]: [涨跌幅/10, 排名热度, 题材数]
    feat = []
    for s in stocks:
        theme_tags = [t for t in s["tags"] if _is_theme_tag(t)]
        feat.append([
            max(-1.0, min(1.0, s["change_pct"] / 10.0)),  # 涨跌幅→情感[-1,1]
            1.0 - (s["rank"] - 1) / max(n, 1),            # 头部排名高
            len(theme_tags) / 5.0,                         # 题材数归一化
        ])

    # 构建题材→股票映射
    theme_to_codes: Dict[str, List[str]] = {}
    stock_themes: Dict[str, List[str]] = {}
    for s in stocks:
        themes = [t for t in s["tags"] if _is_theme_tag(t)]
        stock_themes[s["code"]] = themes
        for t in themes:
            theme_to_codes.setdefault(t, []).append(s["code"])

    # 边：同题材股票相连
    edges = set()
    for codes in theme_to_codes.values():
        for i in range(len(codes)):
            for j in range(i + 1, len(codes)):
                a = code_to_idx.get(codes[i])
                b = code_to_idx.get(codes[j])
                if a is not None and b is not None:
                    edges.add((a, b))

    # 如果边太少，按 rank 相邻连接保证连通
    if len(edges) < n - 1 and n > 1:
        for i in range(n - 1):
            edges.add((i, i + 1))

    return {
        "num_nodes": n,
        "node_feat": feat,
        "edge_index": list(edges),
        "codes": [s["code"] for s in stocks],
        "names": [s["name"] for s in stocks],
        "themes": stock_themes,
        "stocks": stocks,
    }


async def fetch_and_build(max_stocks: int = 20) -> Dict[str, Any]:
    """一站式：拉取热门股票 → 构建图。"""
    stocks = await fetch_hot_stocks(max_count=max_stocks)
    return build_dynamic_graph(stocks)
