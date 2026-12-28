"""Legacy Miaoxiang screening adapter used by the current /leaders page.

Only the actively used screener endpoint is retained. The other Miaoxiang skills
were removed during the step-1 data-source cleanup.
"""

import importlib.util
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/mx", tags=["legacy-miaoxiang"])

MX_SKILLS_DIR = Path(__file__).resolve().parent.parent / "mx_skills"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "mx_screener"


def _import_screener():
    script_path = MX_SKILLS_DIR / "mx-stocks-screener" / "scripts" / "get_data.py"
    if not script_path.exists():
        raise HTTPException(status_code=404, detail="Miaoxiang screener script not found")
    module_name = "mx_skill_stocks_screener_get_data"
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, str(script_path))
    if spec is None or spec.loader is None:
        raise HTTPException(status_code=500, detail="Failed to load Miaoxiang screener")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class ScreenerRequest(BaseModel):
    query: str
    select_type: str = "A股"


@router.get("/skills")
async def list_skills() -> dict[str, list[dict[str, str]]]:
    """Expose only the legacy screener capability that is still in use."""
    return {
        "skills": [
            {
                "id": "screener",
                "name": "智能选股（过渡）",
                "desc": "供 /leaders 页面使用的妙想选股，后续由 Tushare 筛选能力替代",
            }
        ]
    }


@router.post("/screener")
async def screener(req: ScreenerRequest) -> dict[str, Any]:
    mod = _import_screener()
    result = await mod.query_mx_stocks_screener(
        query=req.query,
        selectType=req.select_type,
        output_dir=DATA_DIR,
    )
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return result
