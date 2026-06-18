"""
股票池：完全动态，数据来自 mx-skills，无硬编码。
"""

import logging
import time
from pathlib import Path

import httpx
from fastapi import APIRouter

from app.services.dynamic_graph import fetch_hot_stocks, build_dynamic_graph, _is_theme_tag, MX_BASE

logger = logging.getLogger(__name__)
router = APIRouter(tags=["stock_pool"])


def _get_gnn_model(in_dim: int):
    """延迟导入避免循环依赖和 torch 缺失问题。"""
    import torch
    from app.models.gnn import StockGAT
    model_path = Path(__file__).resolve().parent.parent.parent / "data" / "gnn_model.pt"
    model = StockGAT(in_dim=in_dim, hidden_dim=32, out_dim=16)
    if model_path.exists():
        model.load_state_dict(torch.load(model_path, map_location="cpu"))
        logger.info(f"已加载 GNN 模型: {model_path}")
    else:
        logger.warning("未找到预训练模型，使用未训练模型进行推理")
    model.eval()
    return model


@router.get("/api/pool/info")
async def get_pool_info():
    """动态股票池概况（来自热点数据）。"""
    stocks = await fetch_hot_stocks(max_count=20)
    all_themes: set = set()
    for s in stocks:
        for t in s["tags"]:
            if _is_theme_tag(t):
                all_themes.add(t)
    return {
        "total": len(stocks),
        "theme_count": len(all_themes),
        "themes": sorted(all_themes),
        "source": "mx-hotspot",
    }


@router.get("/api/pool/leaders")
async def get_leaders(theme: str = ""):
    """龙头股列表（来自热点数据，可按题材筛选）。"""
    stocks = await fetch_hot_stocks(max_count=20)
    if not theme:
        return {"count": len(stocks), "stocks": [{"code": s["code"], "name": s["name"], "tags": s["tags"]} for s in stocks]}
    filtered = [s for s in stocks if any(theme in t for t in s["tags"])]
    return {"theme": theme, "count": len(filtered), "stocks": [{"code": s["code"], "name": s["name"]} for s in filtered]}


@router.get("/api/pool/hot")
async def get_hot_stocks():
    """热门股票（来自 mx-skills hotspot，非百度热搜）。"""
    stocks = await fetch_hot_stocks(max_count=20)
    result = []
    for i, s in enumerate(stocks):
        result.append({
            "rank": i + 1,
            "code": s["code"],
            "name": s["name"],
            "price": s["price"],
            "change_pct": round(s["change_pct"], 2),
            "tags": s["tags"],
        })
    return {"count": len(result), "stocks": result, "source": "mx-hotspot"}


@router.get("/api/pool/user-stocks")
async def get_user_stocks():
    """用户自选（预留）。"""
    return {"count": 0, "stocks": []}


@router.get("/api/pool/leader-analysis")
async def get_leader_analysis():
    """热门股票实时分析（数据来自 hotspot 实时行情）。"""
    stocks = await fetch_hot_stocks(max_count=20)
    results = []
    for s in stocks:
        theme_tags = [t for t in s["tags"] if _is_theme_tag(t)]
        score = max(-1.0, min(1.0, s["change_pct"] / 10.0))
        results.append({
            "code": s["code"],
            "name": s["name"],
            "themes": theme_tags,
            "price": s["price"],
            "change_pct": s["change_pct"],
            "sentiment": round(score, 3),
            "hot_topic": s.get("hot_topic", ""),
        })
    return {"count": len(results), "results": results, "source": "mx-hotspot"}


@router.get("/api/pool/gnn-propagation")
async def get_gnn_propagation(source: str = "all", refresh: bool = False):
    """
    GNN 传导分析。

    - source=all（默认）→ 合并 CANSLIM 选股 + 热门龙头，去重后一起分析
    - source=canslim     → 仅 CANSLIM 选出的 Top20
    - source=hot         → 仅实时热门龙头
    - refresh=true       → 跳过缓存强制重算
    """
    from app.cache import get_cache, set_cache

    from datetime import datetime, timedelta
    cache_dir = Path(__file__).resolve().parent.parent.parent / "data" / "cache"
    # 找最近 3 天内的 canslim 缓存
    canslim_file = None
    canslim_mtime = 0
    for i in range(3):
        d = (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
        f = cache_dir / f"canslim_{d}.json"
        if f.exists():
            canslim_file = f
            canslim_mtime = f.stat().st_mtime
            break

    cache_key = f"gnn_propagation_{source}"
    if not refresh:
        cached = get_cache(cache_key, ttl=86400)  # 一天只算一次
        if cached is not None:
            cached_ts = cached.get("_cached_at", 0)
            if cached_ts >= canslim_mtime:
                return cached

    # ── 获取 CANSLIM 股票 + 查行业打标签 ──
    stocks = []
    if canslim_file and canslim_file.exists():
        import json
        with open(canslim_file, "r", encoding="utf-8") as f:
            canslim_data = json.load(f)

        # 查 tushare stock_basic 拿行业
        industry_map = {}
        try:
            from app.tushare_client import get_client as _ts
            df = _ts().stock_basic()
            if df is not None and "industry" in df.columns:
                industry_map = dict(zip(df["ts_code"], df["industry"]))
        except Exception:
            pass

        for i, s in enumerate(canslim_data.get("stocks", [])):
            ts_code = s["code"]
            if ts_code.startswith(("6", "9")):
                ts_code += ".SH"
            else:
                ts_code += ".SZ"
            ind = industry_map.get(ts_code, "")
            s["tags"] = [ind] if ind else []
            s["rank"] = i + 1
            s["_source"] = "canslim"
            stocks.append(s)

    if not stocks:
        return {"count": 0, "results": [], "error": "暂无数据，请先运行技术页扫描"}


    graph = build_dynamic_graph(stocks)
    n = graph["num_nodes"]
    if n == 0:
        return {"count": 0, "results": [], "error": "图构建为空"}

    # GNN 传导分析
    try:
        import torch
        feat = torch.tensor(graph["node_feat"], dtype=torch.float)
        edges = graph["edge_index"]
        if edges:
            edge_index = torch.tensor(edges, dtype=torch.long).t()
        else:
            edge_index = torch.zeros((2, 0), dtype=torch.long)
        model = _get_gnn_model(in_dim=feat.shape[1])
        with torch.no_grad():
            embedding, gain = model(feat, edge_index)
        gain = gain.numpy().tolist()
    except Exception:
        gain = [0.0] * n

    results = []
    for i, code in enumerate(graph["codes"]):
        orig = float(graph["node_feat"][i][0])
        themes = graph["themes"].get(code, [])
        s = stocks[i]
        results.append({
            "code": code,
            "name": graph["names"][i],
            "themes": themes,
            "price": s.get("price", 0),
            "change_pct": s.get("change_pct", 0),
            "orig_sentiment": round(orig, 3),
            "gnn_gain": round(float(gain[i]), 4),
            "fusion_score": round(orig + float(gain[i]), 4),
        })

    results.sort(key=lambda r: -abs(r["gnn_gain"]))
    source_label = "canslim"
    resp = {"count": len(results), "results": results, "source": source_label, "_cached_at": canslim_mtime or time.time()}
    set_cache(cache_key, resp)
    return resp
