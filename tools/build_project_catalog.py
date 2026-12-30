#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate the static, searchable Dovish workspace catalog."""
from __future__ import annotations

from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import quote
import json

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "项目目录.html"

EXCLUDED_DIRS = {
    ".git", ".venv", "node_modules", ".next", "__pycache__", ".pytest_cache",
    ".ruff_cache", ".mypy_cache",
}
EXCLUDED_RELATIVE_DIRS = {"backend/data"}  # runtime caches, credentials and future raw snapshots
SKIP_FILES = {".gitkeep", ".DS_Store", "Thumbs.db"}
SENSITIVE_FILES = {".env", "eastmoney_cookies.txt"}
COLLAPSED_DIRS = {"408导图资源", "408题库图片"}

CATEGORIES = [
    {
        "key": "backend", "eyebrow": "SERVICE", "title": "后端服务", "accent": "#0b7557", "soft": "#dff3ea",
        "desc": "分层 FastAPI 后端：api 薄路由、services 编排、repositories 读写、data_sources 采集、core 基础设施；旧混写模块隔离在 app/legacy。",
        "tags": ["FastAPI", "Python 3.13", "数据服务"],
    },
    {
        "key": "frontend", "eyebrow": "INTERFACE", "title": "前端应用", "accent": "#225ea8", "soft": "#e3effb",
        "desc": "Next.js App Router 页面、图表交互与应用内 API 路由。已清除可重建的 .next 构建目录。",
        "tags": ["Next.js 16", "React 19", "TypeScript", "ECharts"],
    },
    {
        "key": "research", "eyebrow": "RESEARCH", "title": "策略研究", "accent": "#b5681b", "soft": "#fff0d8",
        "desc": "由原 PT策略开发 目录改名而来，汇集 PTrade、聚宽、斜率、做T与动量研究，以及量化专题报告。",
        "tags": ["策略回测", "专题报告", "研究数据"],
    },
    {
        "key": "docs", "eyebrow": "KNOWLEDGE", "title": "文档与导航", "accent": "#6f52a3", "soft": "#eee8fa",
        "desc": "部署指南、系统架构、策略速查、Tushare 统计、整理记录，以及你现在看到的目录页。",
        "tags": ["部署", "架构", "整理记录"],
    },
    {
        "key": "tools", "eyebrow": "UTILITIES", "title": "量化工具", "accent": "#087c8c", "soft": "#ddf5f6",
        "desc": "当前使用的因子校验与行业数据辅助脚本。凭据改为环境变量读取，不再写入源码。",
        "tags": ["因子校验", "行业数据"],
    },
    {
        "key": "personal", "eyebrow": "PERSONAL", "title": "个人资料", "accent": "#a14d61", "soft": "#f9e4ea",
        "desc": "与主应用分离的 408/考研资料、营养与中医表生成器、简历文件和简历生成脚本。",
        "tags": ["408", "个人工具", "已忽略"],
    },
    {
        "key": "archive", "eyebrow": "HISTORY", "title": "历史归档", "accent": "#68737d", "soft": "#e9edf0",
        "desc": "旧源码备份、历史设计草稿、冗余页面和本次整理清单，仅用于追溯，不参与运行。",
        "tags": ["旧备份", "草稿", "可追溯"],
    },
]

OPEN_DIRS = {
    "docs/architecture", "docs/reference",
    "research/pages", "research/reference", "research/code-exports",
}
EXT_CLASS = {
    "py": "py", "ts": "ts", "tsx": "ts", "md": "md", "html": "html", "json": "json",
    "csv": "data", "txt": "txt", "zip": "zip", "docx": "doc", "ps1": "ps",
}

def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"

def stats_for(path: Path) -> tuple[int, int]:
    if path.is_file():
        try:
            return 1, path.stat().st_size
        except OSError:
            return 0, 0
    files = size = 0
    for base, dirs, names in os.walk(path):
        kept = []
        for d in dirs:
            rel = (Path(base) / d).relative_to(ROOT).as_posix()
            if d not in EXCLUDED_DIRS and not any(rel == item or rel.startswith(item + "/") for item in EXCLUDED_RELATIVE_DIRS):
                kept.append(d)
        dirs[:] = kept
        for name in names:
            if name in SKIP_FILES:
                continue
            try:
                files += 1
                size += (Path(base) / name).stat().st_size
            except OSError:
                pass
    return files, size

import os

def make_node(path: Path, rel: str) -> dict:
    is_dir = path.is_dir()
    if not is_dir:
        return {
            "type": "file", "name": path.name, "rel": rel, "bytes": path.stat().st_size,
            "sensitive": path.name in SENSITIVE_FILES or path.name.startswith(".env."),
        }
    files, size = stats_for(path)
    sensitive_dir = rel == "backend/data/private"
    collapsed = sensitive_dir or path.name in COLLAPSED_DIRS
    children = []
    if not collapsed:
        entries = []
        try:
            entries = list(path.iterdir())
        except OSError:
            entries = []
        entries.sort(key=lambda p: (not p.is_dir(), p.name.lower()))
        for child in entries:
            if child.is_dir() and child.name in EXCLUDED_DIRS:
                continue
            if child.is_dir() and any(f"{rel}/{child.name}" == item or f"{rel}/{child.name}".startswith(item + "/") for item in EXCLUDED_RELATIVE_DIRS):
                continue
            if child.is_file() and child.name in SKIP_FILES:
                continue
            children.append(make_node(child, f"{rel}/{child.name}"))
    return {
        "type": "dir", "name": path.name, "rel": rel, "files": files, "bytes": size,
        "children": children, "collapsed": collapsed, "sensitive": sensitive_dir,
    }

ICON_DIR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 6.8c0-1 .8-1.8 1.8-1.8h4.1l2 2.2h7.3c1 0 1.8.8 1.8 1.8v8.2c0 1-.8 1.8-1.8 1.8H5.3c-1 0-1.8-.8-1.8-1.8V6.8Z"/></svg>'
ICON_FILE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 3.5h7l4 4v13h-11v-17Zm7 0v4h4"/></svg>'
ICON_LOCK = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10" width="14" height="10" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>'

def link_for(rel: str) -> str:
    return "../" + quote(rel, safe="/")

def render_node(node: dict, depth: int = 0, category_root: bool = False) -> str:
    rel_attr = escape(node["rel"], quote=True)
    name = escape(node["name"])
    if node["type"] == "file":
        ext = Path(node["name"]).suffix.lower().lstrip(".") or "file"
        cls = EXT_CLASS.get(ext, "other")
        badge = escape((ext[:4] if ext else "FILE").upper())
        meta = human_size(node["bytes"])
        if node["sensitive"]:
            body = (
                f'<div class="file-row private">{ICON_LOCK}<span class="file-name">{name}</span>'
                f'<span class="private-tag">私密配置 · 不展示</span></div>'
            )
        else:
            body = (
                f'<div class="file-row"><span class="ext ext-{cls}">{badge}</span>'
                f'<a class="file-name" href="{escape(link_for(node["rel"]), quote=True)}" target="_blank" rel="noopener">{name}</a>'
                f'<span class="node-meta">{meta}</span></div>'
            )
        return f'<li class="tree-node file" data-path="{rel_attr}">{body}</li>'

    meta = f'{node["files"]:,} 个文件 · {human_size(node["bytes"])}'
    if node["collapsed"]:
        note = "私密目录，内容不列入索引" if node["sensitive"] else f'{node["files"]:,} 个资源文件 · {human_size(node["bytes"])}'
        icon = ICON_LOCK if node["sensitive"] else ICON_DIR
        return (
            f'<li class="tree-node dir collapsed" data-path="{rel_attr}">'
            f'<div class="file-row folder-summary">{icon}<span class="file-name">{name}</span>'
            f'<span class="node-meta">{note}</span></div></li>'
        )

    children_html = "".join(render_node(c, depth + 1) for c in node["children"])
    opened = " open" if category_root or node["rel"] in OPEN_DIRS else ""
    return (
        f'<li class="tree-node dir" data-path="{rel_attr}"><details{opened}>'
        f'<summary><span class="twirl">▸</span>{ICON_DIR}<span class="folder-name">{name}</span>'
        f'<span class="node-meta">{meta}</span></summary>'
        f'<ul class="tree-list">{children_html}</ul></details></li>'
    )

def load_cleanup() -> dict:
    manifest = ROOT / "archive/cleanup-20261224/manifest.json"
    if not manifest.exists():
        return {"files": 0, "bytes": 0, "moves": 0, "groups": []}
    data = json.loads(manifest.read_text(encoding="utf-8"))
    groups = data.get("removed", [])
    return {
        "files": sum(int(x.get("files", 0)) for x in groups),
        "bytes": sum(int(x.get("bytes", 0)) for x in groups),
        "moves": len(data.get("moves", [])),
        "groups": groups,
    }

def build() -> str:
    nodes = []
    cards = []
    sections = []
    nav = []
    total_files = total_bytes = 0
    for cat in CATEGORIES:
        path = ROOT / cat["key"]
        if not path.exists():
            continue
        node = make_node(path, cat["key"])
        nodes.append(node)
        total_files += node["files"]
        total_bytes += node["bytes"]
        title = escape(cat["title"])
        desc = escape(cat["desc"])
        tags = "".join(f'<span class="tag">{escape(t)}</span>' for t in cat["tags"])
        cards.append(
            f'<a class="cat-card" href="#{cat["key"]}" style="--accent:{cat["accent"]};--soft:{cat["soft"]}">'
            f'<div class="card-top"><span class="card-eyebrow">{cat["eyebrow"]}</span><span class="card-arrow">↘</span></div>'
            f'<h3>{title}</h3><p>{desc}</p><div class="tags">{tags}</div>'
            f'<div class="card-stats"><strong>{node["files"]:,}</strong><span>文件</span><i></i><strong>{human_size(node["bytes"])}</strong><span>占用</span></div></a>'
        )
        nav.append(
            f'<a class="nav-item" href="#{cat["key"]}" style="--accent:{cat["accent"]}"><span class="nav-dot"></span>'
            f'<span>{title}</span><small>{node["files"]:,}</small></a>'
        )
        sections.append(
            f'<section class="category-section" id="{cat["key"]}" style="--accent:{cat["accent"]};--soft:{cat["soft"]}">'
            f'<div class="section-head"><div><span class="eyebrow">{cat["eyebrow"]}</span><h2>{title}</h2><p>{desc}</p></div>'
            f'<div class="section-count"><strong>{node["files"]:,}</strong><span>个文件 · {human_size(node["bytes"])}</span></div></div>'
            f'<ul class="tree-root">{render_node(node, 0, True)}</ul></section>'
        )

    cleanup = load_cleanup()
    built_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    generated_mb = cleanup["bytes"] / 1048576
    result_count = total_files

    return f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dovish · 项目目录</title>
<style>
:root{{--ink:#18211c;--muted:#68726c;--paper:#f3f0e8;--panel:#fffdf8;--line:#dedbd0;--green:#0b7557;--shadow:0 16px 45px rgba(32,43,36,.08)}}
*{{box-sizing:border-box}} html{{scroll-behavior:smooth}}
body{{margin:0;background:radial-gradient(circle at 12% 8%,rgba(11,117,87,.08),transparent 26rem),var(--paper);color:var(--ink);font-family:"Segoe UI Variable","Microsoft YaHei UI","PingFang SC",system-ui,sans-serif;line-height:1.6}}
a{{color:inherit}} button,input{{font:inherit}}
.layout{{display:grid;grid-template-columns:250px minmax(0,1fr);min-height:100vh}}
.sidebar{{position:sticky;top:0;height:100vh;padding:28px 20px 22px;background:#15231d;color:#edf4ef;display:flex;flex-direction:column;overflow:auto}}
.brand{{display:flex;align-items:center;gap:12px;margin:0 6px 26px}} .brand-mark{{width:42px;height:42px;border-radius:13px;background:linear-gradient(145deg,#2bb98c,#0b7557);display:grid;place-items:center;font-family:Georgia,serif;font-size:25px;font-weight:700;color:white;box-shadow:0 8px 22px rgba(0,0,0,.22)}}
.brand strong{{display:block;font-size:17px;letter-spacing:.03em}} .brand small{{color:#9fb3a8;font-size:11px;letter-spacing:.14em}}
.search-wrap{{position:relative;margin:0 0 20px}} .search{{width:100%;padding:12px 16px 12px 38px;border:1px solid rgba(255,255,255,.12);border-radius:12px;background:rgba(255,255,255,.07);color:#fff;outline:none;transition:.2s}} .search::placeholder{{color:#94a89d}} .search:focus{{border-color:#45c79c;background:rgba(255,255,255,.1);box-shadow:0 0 0 3px rgba(43,185,140,.13)}}
.search-icon{{position:absolute;left:13px;top:11px;width:17px;height:17px;fill:none;stroke:#9fb3a8;stroke-width:2}}
.nav-label{{font-size:10px;letter-spacing:.18em;color:#82968b;margin:0 8px 9px}} .nav{{display:grid;gap:4px}}
.nav-item{{display:grid;grid-template-columns:9px 1fr auto;align-items:center;gap:10px;padding:9px 10px;border-radius:10px;text-decoration:none;color:#d6e2dc;font-size:13px;transition:.18s}} .nav-item:hover{{background:rgba(255,255,255,.08);color:#fff;transform:translateX(2px)}} .nav-dot{{width:7px;height:7px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 25%,transparent)}} .nav-item small{{color:#83968c;font-variant-numeric:tabular-nums}}
.side-note{{margin-top:auto;padding:15px;border:1px solid rgba(255,255,255,.09);border-radius:14px;background:rgba(255,255,255,.045);font-size:11px;color:#a9bdb2}} .side-note strong{{display:block;color:#f3faf6;font-size:12px;margin-bottom:5px}} .side-note b{{color:#55d3a9;font-weight:600}}
.main{{min-width:0;padding:48px clamp(24px,5vw,72px) 72px;max-width:1540px;width:100%;margin:auto}}
.hero{{display:flex;justify-content:space-between;gap:30px;align-items:flex-end;margin-bottom:30px}} .eyebrow{{font-size:10px;font-weight:700;letter-spacing:.19em;color:var(--green)}} .hero h1{{font-family:Georgia,"Songti SC","SimSun",serif;font-size:clamp(38px,5.4vw,72px);line-height:1.05;letter-spacing:-.035em;font-weight:600;margin:10px 0 15px}} .hero h1 em{{font-style:normal;color:var(--green)}} .lead{{max-width:700px;margin:0;color:var(--muted);font-size:15px}}
.stamp{{flex:none;text-align:right;color:var(--muted);font-size:12px}} .stamp strong{{display:block;color:var(--ink);font-size:13px;margin-bottom:3px}} .stamp span{{display:block}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:28px}} .stat{{background:rgba(255,253,248,.72);border:1px solid var(--line);border-radius:16px;padding:17px 18px}} .stat strong{{display:block;font:600 25px/1.2 Georgia,serif;color:var(--ink)}} .stat span{{color:var(--muted);font-size:12px}} .stat.primary{{background:#173b2f;color:#fff;border-color:#173b2f}} .stat.primary strong{{color:#fff}} .stat.primary span{{color:#b5cfc3}}
.cards-head,.index-head{{display:flex;align-items:end;justify-content:space-between;gap:20px;margin:34px 0 15px}} .cards-head h2,.index-head h2{{font:600 23px/1.2 Georgia,"Songti SC",serif;margin:0}} .cards-head p,.index-head p{{margin:0;color:var(--muted);font-size:12px}}
.cards{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:13px}} .cat-card{{position:relative;text-decoration:none;background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:19px 19px 16px;box-shadow:0 2px 0 rgba(24,33,28,.02);overflow:hidden;transition:transform .2s,box-shadow .2s,border-color .2s}} .cat-card:before{{content:"";position:absolute;left:0;top:0;width:100%;height:4px;background:var(--accent)}} .cat-card:hover{{transform:translateY(-4px);box-shadow:var(--shadow);border-color:color-mix(in srgb,var(--accent) 35%,var(--line))}}
.card-top{{display:flex;justify-content:space-between;align-items:center}} .card-eyebrow{{font-size:9px;font-weight:700;letter-spacing:.16em;color:var(--accent)}} .card-arrow{{color:var(--accent);font-size:17px}} .cat-card h3{{font:600 21px/1.2 Georgia,"Songti SC",serif;margin:7px 0 8px}} .cat-card p{{color:var(--muted);font-size:12px;line-height:1.65;margin:0 0 13px;min-height:60px}}
.tags{{display:flex;flex-wrap:wrap;gap:6px}} .tag{{font-size:10px;padding:3px 8px;border-radius:20px;background:var(--soft);color:color-mix(in srgb,var(--accent) 78%,#1b211d)}} .card-stats{{display:flex;align-items:center;gap:6px;border-top:1px solid #ece8dd;margin-top:15px;padding-top:12px;color:var(--muted);font-size:10px}} .card-stats strong{{font-size:13px;color:var(--ink)}} .card-stats i{{width:1px;height:12px;background:var(--line);margin:0 5px}}
.cleanup-banner{{margin:20px 0 4px;border-radius:18px;background:linear-gradient(118deg,#173b2f,#1d5140);color:#fff;padding:21px 23px;display:grid;grid-template-columns:auto 1fr auto;gap:16px;align-items:center;box-shadow:var(--shadow)}} .bubble{{width:42px;height:42px;border-radius:12px;display:grid;place-items:center;background:rgba(255,255,255,.1);font-size:20px}} .cleanup-banner h3{{font-size:14px;margin:0 0 3px}} .cleanup-banner p{{font-size:12px;color:#bdd4ca;margin:0}} .banner-stats{{display:flex;gap:18px;text-align:right}} .banner-stats strong{{display:block;font:600 18px Georgia,serif}} .banner-stats span{{font-size:10px;color:#a9c6b9}}
.index-head{{margin-top:45px}} .index-count{{font-size:11px;color:var(--muted);white-space:nowrap}} .index-count strong{{color:var(--green)}}
.category-section{{scroll-margin-top:24px;background:rgba(255,253,248,.78);border:1px solid var(--line);border-radius:19px;margin:14px 0;overflow:hidden}}
.section-head{{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:20px 22px;border-bottom:1px solid var(--line);background:linear-gradient(100deg,var(--soft),rgba(255,255,255,.35))}} .section-head h2{{font:600 21px/1.2 Georgia,"Songti SC",serif;margin:3px 0 4px}} .section-head p{{margin:0;color:var(--muted);font-size:11px;max-width:760px}} .section-head .eyebrow{{color:var(--accent)}} .section-count{{text-align:right;white-space:nowrap}} .section-count strong{{display:block;font:600 20px Georgia,serif;color:var(--accent)}} .section-count span{{font-size:10px;color:var(--muted)}}
.tree-root,.tree-list{{list-style:none;margin:0;padding:0}} .tree-root{{padding:9px 13px 15px}} .tree-list{{margin-left:19px;padding-left:14px;border-left:1px solid #e4dfd3}}
.tree-node{{position:relative}} details>summary{{list-style:none;cursor:pointer;user-select:none}} details>summary::-webkit-details-marker{{display:none}}
details>summary,.file-row{{display:flex;align-items:center;gap:8px;min-height:34px;padding:4px 8px;border-radius:8px;font-size:12px}} details>summary:hover,.file-row:hover{{background:#f2efe5}}
.twirl{{display:inline-grid;place-items:center;width:15px;height:15px;flex:none;color:#8a948e;transition:transform .16s;font-size:11px}} details[open]>summary .twirl{{transform:rotate(90deg)}}
svg{{width:16px;height:16px;flex:none;fill:none;stroke:#68736d;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}} .tree-node.dir>details>summary>svg{{stroke:var(--accent);fill:color-mix(in srgb,var(--accent) 11%,transparent)}} .folder-name{{font-weight:600;color:#26322c}} .folder-summary{{color:#35413b}} .collapsed .file-name{{font-weight:600}}
.node-meta{{margin-left:auto;color:#929a95;font-size:10px;white-space:nowrap;font-variant-numeric:tabular-nums}} .file-row .ext{{flex:none;width:34px;text-align:center;border-radius:6px;padding:1px 0;font-size:8px;font-weight:800;letter-spacing:.04em;background:#eeeae0;color:#626a65}} .ext-py{{background:#e1f2ea!important;color:#0b7557!important}} .ext-ts{{background:#e2edfc!important;color:#245ea6!important}} .ext-md{{background:#efe8fb!important;color:#6b4fa0!important}} .ext-html{{background:#fff0df!important;color:#b15e15!important}} .ext-json,.ext-data{{background:#e2f3f4!important;color:#087482!important}} .ext-zip{{background:#ece9e2!important;color:#5c625e!important}} .ext-doc{{background:#e5edfc!important;color:#285c9f!important}}
.file-name{{color:#26322c;text-decoration:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}} a.file-name:hover{{color:var(--accent);text-decoration:underline;text-underline-offset:3px}}
.file-row.private{{color:#7e6a45;background:#faf3df}} .private-tag{{margin-left:auto;font-size:9px;padding:2px 7px;border-radius:10px;background:#f1e3bd;color:#7e642c}} .private svg{{stroke:#947a45}}
.no-results{{display:none;padding:28px;text-align:center;color:var(--muted);border:1px dashed #cfcbbf;border-radius:16px;margin-bottom:14px}} .no-results.show{{display:block}}
footer{{margin-top:35px;padding-top:18px;border-top:1px solid var(--line);display:flex;justify-content:space-between;gap:20px;color:#7a847e;font-size:10px}} footer code{{background:#eae6dc;padding:2px 6px;border-radius:5px;color:#4e5a53}}
@media(max-width:1050px){{.layout{{grid-template-columns:210px minmax(0,1fr)}}.cards{{grid-template-columns:repeat(2,1fr)}}.stats{{grid-template-columns:repeat(2,1fr)}}.cleanup-banner{{grid-template-columns:auto 1fr}}.banner-stats{{grid-column:2;text-align:left;justify-content:flex-start}}}}
@media(max-width:760px){{.layout{{display:block}}.sidebar{{position:relative;height:auto;padding:17px 18px}}.brand{{margin-bottom:14px}}.nav{{grid-template-columns:repeat(2,1fr)}}.side-note,.nav-label{{display:none}}.main{{padding:30px 17px 50px}}.hero{{display:block}}.stamp{{text-align:left;margin-top:15px}}.cards{{grid-template-columns:1fr}}.cat-card p{{min-height:0}}.section-head{{align-items:flex-start}}.section-count{{display:none}}.tree-list{{margin-left:10px;padding-left:8px}}footer{{display:block}}}}
@media print{{.sidebar{{display:none}}.layout{{display:block}}.main{{padding:20px}}.cat-card{{break-inside:avoid}}details{{display:block}}details>ul{{display:block!important}}}}
</style>
</head>
<body>
<div class="layout">
<aside class="sidebar">
  <div class="brand"><div class="brand-mark">D</div><div><strong>Dovish</strong><small>QUANT WORKSPACE</small></div></div>
  <div class="search-wrap"><svg class="search-icon" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg><input id="search" class="search" type="search" placeholder="搜索目录或文件…  /" autocomplete="off"></div>
  <div class="nav-label">项目分区</div><nav class="nav">{"".join(nav)}</nav>
  <div class="side-note"><strong>目录索引边界</strong>已排除 <b>.git</b>、<b>node_modules</b>、<b>.venv</b>、运行缓存与本地工具源码。依赖与私密内容仅保留在磁盘，不纳入索引。</div>
</aside>
<main class="main">
  <header class="hero"><div><span class="eyebrow">WORKSPACE MAP · DOVISH</span><h1>目录已经<em>归位</em>。</h1><p class="lead">业务代码留在应用目录，策略研究、架构文档、个人资料与历史备份各自归档。点击卡片可下钻，展开文件夹即可查看每个文件；顶部搜索会同步定位路径。</p></div><div class="stamp"><strong>Dovish 项目导航</strong><span>生成于 {built_at}</span><span>本地静态页面 · 无需联网</span></div></header>
  <div class="stats">
    <div class="stat primary"><strong>{len(nodes)}</strong><span>清晰的一级业务分区</span></div>
    <div class="stat"><strong>{total_files:,}</strong><span>目录索引内的文件</span></div>
    <div class="stat"><strong>{human_size(total_bytes)}</strong><span>活动资料总占用</span></div>
    <div class="stat"><strong id="visibleCount">{result_count:,}</strong><span>当前匹配条目</span></div>
  </div>
  <div class="cards-head"><div><h2>按用途分区</h2></div><p>应用与研究分开，个人材料不混入主仓库</p></div>
  <div class="cards">{"".join(cards)}</div>
  <div class="cleanup-banner"><div class="bubble">✦</div><div><h3>本次整理：2026-12-24</h3><p>清除可重建产物，合并量化报告与文档，把不相关脚本归到 personal，并归档旧备份。</p></div><div class="banner-stats"><div><strong>{cleanup["files"]:,}</strong><span>清理文件</span></div><div><strong>{generated_mb:.0f} MB</strong><span>释放占用</span></div><div><strong>{cleanup["moves"]}</strong><span>迁移 / 处理</span></div></div></div>
  <div class="index-head"><div><h2>完整目录</h2><p>点击文件夹展开 · 点击文件名在新标签页打开</p></div><div class="index-count">匹配 <strong id="matchCount">{result_count:,}</strong> 项</div></div>
  <div id="noResults" class="no-results">没有找到匹配的目录或文件，试试更短的关键词。</div>
  {"".join(sections)}
  <footer><span>由 <code>python tools/build_project_catalog.py</code> 自动生成。显示的是当前工作区实际文件。</span><span>Dovish · 项目目录</span></footer>
</main>
</div>
<script>
(function() {{
  var input = document.getElementById('search');
  var nodes = Array.prototype.slice.call(document.querySelectorAll('.tree-node'));
  var sections = Array.prototype.slice.call(document.querySelectorAll('.category-section'));
  var matchCount = document.getElementById('matchCount');
  var visibleCount = document.getElementById('visibleCount');
  var noResults = document.getElementById('noResults');
  var total = nodes.length;
  function applyFilter() {{
    var q = input.value.trim().toLowerCase();
    nodes.forEach(function(node) {{
      var self = !q || (node.dataset.path || '').toLowerCase().indexOf(q) !== -1;
      var childShown = Array.prototype.some.call(node.querySelectorAll(':scope > .tree-list > .tree-node, :scope > details > .tree-list > .tree-node'), function(child) {{
        return child.style.display !== 'none';
      }});
      var visible = self || childShown;
      node.style.display = visible ? '' : 'none';
      if (visible && q) {{
        var details = node.querySelector(':scope > details');
        if (details) details.open = true;
      }}
    }});
    var shownRoots = 0;
    sections.forEach(function(section) {{
      var root = section.querySelector('.tree-root > .tree-node');
      var on = root && root.style.display !== 'none';
      section.style.display = on ? '' : 'none';
      if (on) shownRoots += 1;
    }});
    var matchedFiles = nodes.filter(function(n) {{ return n.classList.contains('file') && n.style.display !== 'none'; }}).length;
    var shownDirs = nodes.filter(function(n) {{ return n.classList.contains('dir') && n.style.display !== 'none'; }}).length;
    var shown = matchedFiles + shownDirs;
    matchCount.textContent = shown.toLocaleString();
    visibleCount.textContent = shown.toLocaleString();
    noResults.classList.toggle('show', q && shownRoots === 0);
  }}
  input.addEventListener('input', applyFilter);
  document.addEventListener('keydown', function(e) {{
    if (e.key === '/' && document.activeElement !== input) {{ e.preventDefault(); input.focus(); }}
    if (e.key === 'Escape' && document.activeElement === input) {{ input.value = ''; applyFilter(); input.blur(); }}
  }});
}})();
</script>
</body>
</html>
'''

if __name__ == "__main__":
    html = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"generated {OUTPUT} ({len(html.encode('utf-8')) / 1024:.1f} KB)")

