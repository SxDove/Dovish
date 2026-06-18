"""
文件缓存工具

所有缓存存储在 backend/data/cache/ 目录下
每个 key 一个 json 文件，带时间戳用于 TTL 判断
"""

import json
import time
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "cache"

# 默认 TTL（秒）
DEFAULT_TTL = {
    "hot_stocks": 120,        # 热门股票：2分钟
    "gnn_propagation": 120,   # GNN传导：2分钟
    "stock_news": 600,        # 个股新闻：10分钟
}


def cache_path(key: str) -> Path:
    """获取缓存文件路径"""
    # 只允许字母数字和下划线，防止路径穿越
    safe_key = "".join(c for c in key if c.isalnum() or c in ("_", "-")) or "default"
    return CACHE_DIR / f"{safe_key}.json"


def get_cache(key: str, ttl: int = None) -> object:
    """读取缓存，过期返回 None 并自动删除文件"""
    path = cache_path(key)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            entry = json.load(f)
        age = time.time() - entry.get("timestamp", 0)
        ttl = ttl or DEFAULT_TTL.get(key, 60)
        if age < ttl:
            logger.debug(f"缓存命中: {key} (age={age:.0f}s, ttl={ttl}s)")
            return entry.get("data")
        logger.debug(f"缓存过期: {key} (age={age:.0f}s > ttl={ttl}s)，删除旧文件")
        path.unlink(missing_ok=True)
    except Exception as e:
        logger.warning(f"缓存读取失败 {key}: {e}")
        path.unlink(missing_ok=True)
    return None


def set_cache(key: str, data: object) -> None:
    """写入缓存"""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = cache_path(key)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"timestamp": time.time(), "data": data}, f, ensure_ascii=False, default=str)
    except Exception as e:
        logger.warning(f"缓存写入失败 {key}: {e}")


def clear_cache(key: str = None) -> int:
    """清除缓存，key=None 则清除全部"""
    if not CACHE_DIR.exists():
        return 0
    if key:
        path = cache_path(key)
        if path.exists():
            path.unlink()
            return 1
        return 0
    count = 0
    for f in CACHE_DIR.iterdir():
        if f.suffix == ".json":
            f.unlink()
            count += 1
    logger.info(f"已清除 {count} 个缓存文件")
    return count


def cleanup_expired(ttl_overrides: dict = None) -> int:
    """
    扫描缓存目录，删除所有过期文件。
    ttl_overrides: 对特定 key 前缀覆盖 TTL（秒），如 {'canslim_': 3600}
    返回删除的文件数。
    """
    if not CACHE_DIR.exists():
        return 0
    count = 0
    now = time.time()
    merged_ttl = {**DEFAULT_TTL, **(ttl_overrides or {})}
    for f in CACHE_DIR.iterdir():
        if f.suffix != ".json":
            continue
        try:
            with open(f, "r", encoding="utf-8") as fh:
                entry = json.load(fh)
            ts = entry.get("timestamp", 0)
            age = now - ts

            # 匹配特定 key 前缀的 TTL
            stem = f.stem
            ttl = None
            for prefix, t in merged_ttl.items():
                if stem == prefix or stem.startswith(prefix):
                    ttl = t
                    break
            if ttl is None:
                ttl = 3600  # 默认 1 小时

            if age >= ttl:
                f.unlink()
                count += 1
                logger.debug(f"清理过期缓存: {f.name} (age={age:.0f}s, ttl={ttl}s)")
        except (json.JSONDecodeError, KeyError, OSError):
            # 损坏的文件直接删除
            try:
                f.unlink()
                count += 1
            except OSError:
                pass
    if count:
        logger.info(f"缓存清理完成，共删除 {count} 个过期文件")
    return count
