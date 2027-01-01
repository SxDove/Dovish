from __future__ import annotations

from collections import Counter

from app.agent.evaluation import GOLDEN_SET, _numbers_in_text, evaluate_traces, judge_trace_claims
from app.agent.tools.registry import build_default_registry


def test_golden_set_is_balanced_and_references_registered_tools():
    registry = {spec.name for spec in build_default_registry().specs()}
    ids = [case.id for case in GOLDEN_SET]
    questions = [case.question for case in GOLDEN_SET]
    assert len(GOLDEN_SET) == 50
    assert len(ids) == len(set(ids)) == len(set(questions))
    assert Counter(case.category for case in GOLDEN_SET) == {
        "price": 10, "instrument": 5, "financial": 5, "canslim": 6, "smallcap": 5,
        "trend": 3, "industry": 3, "etf": 3, "news": 4, "backtest": 4, "clarification": 2,
    }
    assert all(set(case.expected_tools) <= registry for case in GOLDEN_SET)
    assert sum(case.expect_clarification for case in GOLDEN_SET) == 2
    assert sum(len(case.expected_facts) for case in GOLDEN_SET) >= 10


def test_trace_metrics_cover_selection_grounding_and_clarification():
    cases = [case for case in GOLDEN_SET if case.id in {"p01", "c01", "q01"}]
    traces = [
        {"case_id": "p01", "status": "success", "called_tools": ["get_market_prices"],
         "answer": "2026-12-30 收盘价 1,568.00 元，涨跌幅 2.35%。",
         "evidence": [{"close": 1568.0, "price_change_pct": 2.3499}]},
        {"case_id": "c01", "status": "success", "called_tools": ["run_smallcap_screen"],
         "answer": "最高分是 6 分，另有凭空数字 999.99。", "evidence": [{"score": 6}]},
        {"case_id": "q01", "status": "waiting_user", "called_tools": [], "answer": None, "evidence": []},
    ]
    result = evaluate_traces(cases, traces)
    assert result["cases_evaluated"] == 3
    assert result["tool_selection_cases"] == 2
    assert result["tool_selection_accuracy"] == 0.5
    assert result["extra_tool_case_rate"] == 0.5
    assert result["clarification_or_completion_accuracy"] == 1.0
    assert result["expected_facts_checked"] == 4
    assert result["numeric_consistency_rate"] == 0.75
    assert result["unsupported_numeric_claim_rate"] == 0.25
    assert result["rows"][1]["unsupported_numeric_claims"] == [999.99]
    assert result["rows"][2]["tool_selection_ok"] is None


def test_missing_trace_counts_as_failure_instead_of_being_ignored():
    cases = [case for case in GOLDEN_SET if case.id in {"p01", "q01"}]
    result = evaluate_traces(cases, [])
    assert result["cases_evaluated"] == 2
    assert result["tool_selection_accuracy"] == 0.0
    assert result["clarification_or_completion_accuracy"] == 0.0
    assert [row["status"] for row in result["rows"]] == ["missing", "missing"]


def test_numeric_extraction_ignores_dates_codes_and_product_names():
    text = "2026年12月30日，600519.SH 收盘 1,568.00 元，7×24 快讯，比较20日表现，涨跌 -1.49%。"
    assert _numbers_in_text(text) == [1568.0, 20.0, -1.49]


def test_numeric_proxy_accepts_units_rounding_unicode_minus_and_rank_cells():
    case = next(item for item in GOLDEN_SET if item.id == "p01")
    trace = {
        "case_id": "p01", "status": "success", "called_tools": ["get_market_prices"],
        "answer": "| 1 | 收盘 1568.00 元，涨跌 +2.35%，成交额 64.90 亿元，斜率 −5.8。 |",
        "evidence": [{"close": 1568.0, "price_change_pct": 2.3499, "amount": 6489692607, "slope": -5.833}],
    }
    row = evaluate_traces([case], [trace])["rows"][0]
    assert row["unsupported_numeric_claims"] == []


class _FakeJudge:
    def complete(self, messages, tools, *, response_format=None):
        assert messages[0]["role"] == "system"
        assert tools == []
        assert response_format == {"type": "json_object"}
        return {"content": '{"verdicts":[{"i":1,"verdict":"supported","reason":"证据有数值"},{"i":2,"verdict":"unsupported","reason":"证据未预测"},{"i":3,"verdict":"not_claim","reason":"建议"}]}'}


def test_optional_claim_judge_reports_without_mixing_into_deterministic_metrics():
    case = next(item for item in GOLDEN_SET if item.id == "p01")
    trace = {"case_id": "p01", "status": "success", "answer": "收入增长，会成为龙头。建议谨慎。", "evidence": [{"revenue": 10}]}
    result = judge_trace_claims([case], [trace], _FakeJudge())
    assert result["model_dependent"] is True
    assert result["claims_judged"] == 2
    assert result["unsupported_claims"] == 1
    assert result["unsupported_claim_rate"] == 0.5
    assert result["judge_errors"] == 0


class _BatchJudge:
    def __init__(self):
        self.calls = 0

    def complete(self, messages, tools, *, response_format=None):
        import json
        import re

        self.calls += 1
        items = re.findall(r"(?m)^(\d+)\. ", messages[-1]["content"])
        return {"content": json.dumps({"verdicts": [{"i": int(item), "verdict": "supported", "reason": "ok"} for item in items]})}


def test_claim_judge_batches_long_answers_without_truncating_json():
    case = next(item for item in GOLDEN_SET if item.id == "p01")
    judge = _BatchJudge()
    answer = "\n".join(f"第{i}条事实来自证据。" for i in range(10))
    trace = {"case_id": "p01", "status": "success", "answer": answer, "evidence": [{"x": 1}]}
    result = judge_trace_claims([case], [trace], judge)
    assert judge.calls == 2
    assert result["claims_judged"] == 10
    assert result["supported_claims"] == 10
    assert result["judge_errors"] == 0
