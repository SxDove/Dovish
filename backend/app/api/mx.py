"""
东方财富妙想 Skills API 统一路由

将 mx-skills 各技能包装为 FastAPI endpoint，
数据源为东方财富官方 API，需配置 EM_API_KEY 环境变量。
"""

import importlib
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/mx", tags=["妙想 Skills"])

MX_SKILLS_DIR = Path(__file__).resolve().parent.parent / "mx_skills"
DATA_DIR = MX_SKILLS_DIR.parent / "data"


def _import_skill(skill_dir: str, script: str = "get_data"):
    """用 importlib.spec 动态加载模块，避免同名模块缓存冲突。"""
    import importlib.util
    scripts_dir = MX_SKILLS_DIR / skill_dir / "scripts"
    script_path = scripts_dir / f"{script}.py"
    if not script_path.exists():
        raise HTTPException(status_code=404, detail=f"Skill script not found: '{skill_dir}/scripts/{script}.py'")
    base_mod = f"mx_skill_{skill_dir.replace('-','_')}"
    mod_name = f"{base_mod}_{script}"
    sys.path.insert(0, str(scripts_dir))
    try:
        # 预加载多文件 skill 的兄弟模块，同时注册短名（使 from xxx import 可以工作）
        for sibling in scripts_dir.glob("*.py"):
            if sibling.name == f"{script}.py":
                continue
            sib_name = sibling.stem
            sib_mod_name = f"{base_mod}_{sib_name}"
            if sib_mod_name not in sys.modules and sib_name not in sys.modules:
                sib_spec = importlib.util.spec_from_file_location(sib_mod_name, str(sibling))
                if sib_spec and sib_spec.loader:
                    sib_mod = importlib.util.module_from_spec(sib_spec)
                    # 同时注册全名和短名，确保 from xxx import 可解析
                    sys.modules[sib_mod_name] = sib_mod
                    sys.modules[sib_name] = sib_mod
                    sib_spec.loader.exec_module(sib_mod)

        spec = importlib.util.spec_from_file_location(mod_name, str(script_path))
        if spec is None or spec.loader is None:
            raise HTTPException(status_code=500, detail=f"Failed to load spec for '{skill_dir}/{script}.py'")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path.pop(0)


# ── 请求模型 ──

class QueryRequest(BaseModel):
    query: str

class QuestionRequest(BaseModel):
    question: str

class ScreenerRequest(BaseModel):
    query: str
    select_type: str = "A股"

class DeepThinkRequest(BaseModel):
    question: str
    deep_think: bool = False

class ReportRequest(BaseModel):
    query: str

class CompareRequest(BaseModel):
    question: str


# ── 技能定义 ──

SKILLS = [
    {"id": "hotspot",              "name": "股市热点发现",      "desc": "今日热点、热门股票、活跃赛道"},
    {"id": "screener",             "name": "智能选股",          "desc": "多维度筛选A/港/美股、基金、板块"},
    {"id": "finance-data",         "name": "金融数据查询",      "desc": "行情、财务、估值等结构化数据"},
    {"id": "finance-search",       "name": "金融资讯搜索",      "desc": "新闻、公告、研报搜索"},
    {"id": "macro-data",           "name": "宏观经济数据",      "desc": "GDP、CPI、PMI等宏观指标"},
    {"id": "stock-diagnosis",      "name": "个股诊断",          "desc": "A股个股深度分析报告"},
    {"id": "fund-diagnosis",       "name": "基金诊断",          "desc": "基金深度分析报告"},
    {"id": "financial-assistant",  "name": "金融问答",          "desc": "综合金融问答（含溯源参考）"},
    {"id": "industry-report",      "name": "行业研究报告",      "desc": "生成行业深度研究报告"},
    {"id": "topic-report",         "name": "主题研究报告",      "desc": "生成主题研究报告"},
    {"id": "earnings-review",      "name": "财报分析",          "desc": "财报解读与回顾"},
    {"id": "comparable-company",   "name": "可比公司分析",      "desc": "同行业可比公司对比分析"},
    {"id": "initiation-report",    "name": "首次覆盖/深度研报", "desc": "生成首次覆盖或深度研究报告"},
    {"id": "industry-tracker",     "name": "行业/个股追踪",     "desc": "行业与个股动态追踪报告"},
]


@router.get("/skills")
async def list_skills():
    """列出所有可用技能。"""
    return {"skills": SKILLS}


# ── 热点发现 ──
@router.post("/hotspot", summary="股市热点发现")
async def hotspot(req: QuestionRequest):
    mod = _import_skill("stock-market-hotspot-discovery")
    result = await mod.discover_hotspot(question=req.question, save_to_file=False)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return {"question": req.question, "content": result.get("content", "")}


# ── 智能选股 ──
@router.post("/screener", summary="智能选股")
async def screener(req: ScreenerRequest):
    mod = _import_skill("mx-stocks-screener")
    out = DATA_DIR / "mx_screener"
    result = await mod.query_mx_stocks_screener(
        query=req.query, selectType=req.select_type, output_dir=out
    )
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    # 读取 CSV 返回数据行
    rows = []
    csv_path = result.get("csv_path")
    if csv_path:
        p = Path(csv_path)
        if p.exists():
            import csv
            with p.open(encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = [row for row in reader]
    result["rows"] = rows
    return result


# ── 金融数据 ──
@router.post("/finance-data", summary="金融数据查询")
async def finance_data(req: QueryRequest):
    mod = _import_skill("mx-finance-data")
    out = DATA_DIR / "mx_finance_data"
    result = await mod.query_mx_finance_data(query=req.query, output_dir=out)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return result


# ── 金融资讯 ──
@router.post("/finance-search", summary="金融资讯搜索")
async def finance_search(req: QueryRequest):
    mod = _import_skill("mx-finance-search")
    result = await mod.query_financial_news(query=req.query, save_to_file=False)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return {"query": req.query, "content": result.get("content", "")}


# ── 宏观数据 ──
@router.post("/macro-data", summary="宏观经济数据")
async def macro_data(req: QueryRequest):
    mod = _import_skill("mx-macro-data")
    out = DATA_DIR / "mx_macro_data"
    result = await mod.query_mx_macro_data(query=req.query, output_dir=out)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return result


# ── 个股诊断 ──
@router.post("/stock-diagnosis", summary="个股诊断")
async def stock_diagnosis(req: QuestionRequest):
    mod = _import_skill("stock-diagnosis")
    result = await mod.diagnose_stock(question=req.question, save_to_file=False)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return {"question": req.question, "content": result.get("content", "")}


# ── 基金诊断 ──
@router.post("/fund-diagnosis", summary="基金诊断")
async def fund_diagnosis(req: QuestionRequest):
    mod = _import_skill("fund-diagnosis")
    result = await mod.diagnose_fund(question=req.question, save_to_file=False)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return {"question": req.question, "content": result.get("content", "")}


# ── 金融问答 ──
@router.post("/financial-assistant", summary="金融问答")
async def financial_assistant(req: DeepThinkRequest):
    mod = _import_skill("mx-financial-assistant", script="generate_answer")
    payload = await mod._call_api(question=req.question, deep_think=req.deep_think)
    output = mod.build_qa_output(question=req.question, deep_think=req.deep_think, payload=payload)
    if not output.get("ok"):
        raise HTTPException(status_code=502, detail=output.get("message", "unknown error"))
    return output


# ── 行业研报 ──
@router.post("/industry-report", summary="行业研究报告")
async def industry_report(req: QueryRequest):
    mod = _import_skill("industry-research-report")
    out = DATA_DIR / "mx_industry_report"
    try:
        result = await mod.get_industry_research_report(query=req.query, output_dir=out)
        return result
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


# ── 主题研报 ──
@router.post("/topic-report", summary="主题研究报告")
async def topic_report(req: QuestionRequest):
    mod = _import_skill("topic-research-report")
    out = DATA_DIR / "mx_topic_report"
    result = await mod.generate_topic_research_report(question=req.question, output_dir=out)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return result


# ── 财报分析 ──
@router.post("/earnings-review", summary="财报分析")
async def earnings_review(req: QuestionRequest):
    mod = _import_skill("stock-earnings-review", script="call_review_api")
    result = await mod.call_review_api(question=req.question)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return result


# ── 可比公司 ──
@router.post("/comparable-company", summary="可比公司分析")
async def comparable_company(req: CompareRequest):
    mod = _import_skill("comparable-company-analysis")
    result = await mod.fetch_comparable_company_data(question=req.question)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return {"question": req.question, "data": result.get("data")}


# ── 首次覆盖研报 ──
@router.post("/initiation-report", summary="首次覆盖/深度研报")
async def initiation_report(req: ReportRequest):
    mod = _import_skill("initiation-of-coverage-or-deep-dive", script="generate_deep_research_report")
    out = DATA_DIR / "mx_initiation_report"
    try:
        result = await mod.generate_report(query=req.query, output_dir=out)
        return result
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


# ── 行业追踪 ──
@router.post("/industry-tracker", summary="行业/个股追踪")
async def industry_tracker(req: QuestionRequest):
    mod = _import_skill("industry-stock-tracker", script="generate_industry_stock_tracker_report")
    out = DATA_DIR / "mx_industry_tracker"
    out.mkdir(parents=True, exist_ok=True)
    try:
        result = mod.build_report_output(query=req.question, output_dir=str(out))
        if "error" in result:
            raise HTTPException(status_code=502, detail=result["error"])
        return result
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))
