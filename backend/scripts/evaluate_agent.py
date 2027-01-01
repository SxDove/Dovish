"""Validate or live-run the 50-case Dovish Agent golden set.

Examples (from backend/):
    python scripts/evaluate_agent.py --validate-only
    python scripts/evaluate_agent.py --live --ids p01,c02,r01,e01,b03,q01
    python scripts/evaluate_agent.py --live --ids p01,c02,r01 --judge --output ../docs/agent-evaluation-report.json
"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import delete, select  # noqa: E402

from app.agent.evaluation import GOLDEN_SET, evaluate_traces, golden_manifest, judge_trace_claims  # noqa: E402
from app.agent.llm import DeepSeekChatClient  # noqa: E402
from app.agent.runtime import AgentRuntime  # noqa: E402
from app.agent.runtime_contracts import AgentRunRequest  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.agent import AgentEvidence, AgentSession  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Dovish Agent against its golden question set")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--ids", help="逗号分隔的黄金题 ID，例如 p01,c01,r01,b03,q01")
    parser.add_argument("--judge", action="store_true", help="live 评测后追加 LLM 断言支持度审计（有额外调用成本）")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    manifest = golden_manifest()
    if args.validate_only or not args.live:
        payload = {"generated_at": datetime.now(UTC).isoformat(), "mode": "validate_only", **manifest}
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text, encoding="utf-8")
        print(json.dumps({"count": manifest["count"], "categories": manifest["categories"]}, ensure_ascii=False))
        return 0
    if args.ids:
        by_id = {case.id: case for case in GOLDEN_SET}
        requested = [item.strip() for item in args.ids.split(",") if item.strip()]
        unknown = [item for item in requested if item not in by_id]
        if unknown:
            parser.error("未知黄金题 ID: " + ", ".join(unknown))
        selected = [by_id[item] for item in dict.fromkeys(requested)]
    else:
        selected = list(GOLDEN_SET[: args.limit] if args.limit else GOLDEN_SET)
    traces = []
    for case in selected:
        with SessionLocal() as db:
            runtime = AgentRuntime(db)
            try:
                run = runtime.create_run(AgentRunRequest(content=case.question))
                evidence = list(db.scalars(select(AgentEvidence).where(AgentEvidence.run_id == run["run_id"])))
                traces.append({"case_id": case.id, "status": run["status"], "called_tools": [item["tool_name"] for item in run["tool_calls"]], "answer": run.get("answer"), "evidence": [item.value for item in evidence]})
                db.execute(delete(AgentSession).where(AgentSession.id == run["session_id"]))
                db.commit()
            except Exception as exc:
                traces.append({"case_id": case.id, "status": "evaluator_error", "called_tools": [], "answer": None, "evidence": [], "error": f"{type(exc).__name__}: {exc}"})
        print(f"{case.id} {traces[-1]['status']} tools={traces[-1]['called_tools']}", flush=True)
    report = {
        "generated_at": datetime.now(UTC).isoformat(), "mode": "live", "golden_count": len(GOLDEN_SET),
        "sampled": len(selected), "selected_ids": [case.id for case in selected],
        **evaluate_traces(selected, traces),
    }
    if args.judge:
        report["claim_grounding"] = judge_trace_claims(selected, traces, DeepSeekChatClient())
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    summary = {key: value for key, value in report.items() if key not in {"rows", "claim_grounding"}}
    if "claim_grounding" in report:
        summary["claim_grounding"] = {key: value for key, value in report["claim_grounding"].items() if key != "rows"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
