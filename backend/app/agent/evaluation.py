"""Golden question set and deterministic trace metrics for the Dovish Agent.

The numeric metrics are reproducible and suitable for regression tests. The
optional claim judge adds an LLM-assisted qualitative reading; it is kept
separate because it is model-dependent and must not be treated as ground truth.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from collections import Counter
import json
import math
import re
from typing import Any, Protocol


@dataclass(frozen=True)
class FactExpectation:
    kind: str
    value: Any
    tolerance: float = 0.01


@dataclass(frozen=True)
class GoldenCase:
    id: str
    category: str
    question: str
    expected_tools: tuple[str, ...] = ()
    expect_clarification: bool = False
    expected_facts: tuple[FactExpectation, ...] = ()


def _cases() -> list[GoldenCase]:
    cases: list[GoldenCase] = []
    price_questions = [
        ("p01", "600519.SH 在 2026-12-30 的收盘价和涨跌幅是多少？", [FactExpectation("number", 1568.0, 0.01), FactExpectation("number", 2.3499, 0.02)]),
        ("p02", "贵州茅台 2026-12-29 的收盘价是多少？", [FactExpectation("number", 1532.0, 0.01)]),
        ("p03", "查询 000001.SZ 在 2026-12-30 的前复权收盘价。", []),
        ("p04", "查询 000001.SZ 在 2026-12-30 的后复权收盘价。", []),
        ("p05", "查询 600000.SH 在 2026-12-30 的成交量，单位股。", []),
        ("p06", "查询 600036.SH 在 2026-12-30 的当日最高价和最低价。", []),
        ("p07", "查询 601318.SH 在 2026-12-30 的开盘价。", []),
        ("p08", "查询 000333.SZ 在 2026-12-30 的不复权收盘价。", []),
        ("p09", "查询 600519.SH 从 2026-12-01 到 2026-12-30 的日线行情。", []),
        ("p10", "查询 300750.SZ 在 2026-12-30 的涨跌额。", []),
    ]
    for cid, question, facts in price_questions:
        cases.append(GoldenCase(cid, "price", question, ("get_market_prices",), False, tuple(facts)))
    for cid, code in [("i01", "600519.SH"), ("i02", "000001.SZ"), ("i03", "600036.SH"), ("i04", "300750.SZ"), ("i05", "510300.SH")]:
        cases.append(GoldenCase(cid, "instrument", f"查询证券 {code} 的基本信息。", ("get_instrument",)))
    for cid, code, statement in [("f01", "600519.SH", "income"), ("f02", "600519.SH", "balance"), ("f03", "000001.SZ", "cash"), ("f04", "600519.SH", "indicator"), ("f05", "000333.SZ", "income")]:
        label = {"income": "利润表", "balance": "资产负债表", "cash": "现金流量表", "indicator": "财务指标"}[statement]
        cases.append(GoldenCase(cid, "financial", f"查询 {code} 最近三年的{label}。", ("get_financial_statement",)))
    canslim_questions = [
        ("c01", "运行 2026-12-30 的 CANSLIM 全市场扫描，返回评分最高的10只股票、代码和评分。", [FactExpectation("text", "600428.SH"), FactExpectation("number", 6, 0)]),
        ("c02", "2026-12-30 的 CANSLIM 高分股有多少只？M维度是否正常？", [FactExpectation("number", 7, 0)]),
        ("c03", "用 CANSLIM 筛选 2026-06-30 评分至少7分的股票。", []),
        ("c04", "帮我看 2026-12-30 CANSLIM 前5名分别是谁、评分多少。", [FactExpectation("number", 5, 0)]),
        ("c05", "运行 CANSLIM 扫描，只看最新交易日评分不低于5的股票。", []),
        ("c06", "2026-03-02 哪些股票通过了 CANSLIM 全部八个维度？", []),
    ]
    for cid, question, facts in canslim_questions:
        cases.append(GoldenCase(cid, "canslim", question, ("run_canslim_screen",), False, tuple(facts)))
    smallcap_questions = [
        ("s01", "运行 2026-12-30 小市值筛选：总市值10到100亿、股价低于10元。", [FactExpectation("number", 12.3, 0.1)]),
        ("s02", "2026-12-30 按小市值页面口径，财务合格且总市值最小的5只是谁？", [FactExpectation("text", "600778.SH")]),
        ("s03", "筛选 2026-12-30 市值20到80亿、股价低于15元、营收不低于2亿的小市值股。", []),
        ("s04", "2026-06-30 小市值候选有多少只？", []),
        ("s05", "用10到100亿市值和股价小于10元，看2026-12-30小市值前10。", []),
    ]
    for cid, question, facts in smallcap_questions:
        cases.append(GoldenCase(cid, "smallcap", question, ("run_smallcap_screen",), False, tuple(facts)))
    for cid, code in [("t01", "600519.SH"), ("t02", "000001.SZ"), ("t03", "300750.SZ")]:
        cases.append(GoldenCase(cid, "trend", f"诊断 {code} 在 2026-12-30 的趋势、微观结构和建议仓位。", ("analyze_trend_stock",)))
    industry_questions = [
        ("r01", "列出2026-12-30最强的10个申万一级行业，给出百分比涨幅。", [FactExpectation("text", "银行"), FactExpectation("number", 2.7888, 0.02)]),
        ("r02", "2026-06-30哪些一级行业5/10/20日综合涨幅靠前？", []),
        ("r03", "给出最新交易日申万行业强弱排名前5。", []),
    ]
    for cid, question, facts in industry_questions:
        cases.append(GoldenCase(cid, "industry", question, ("rank_industry_strength",), False, tuple(facts)))
    for cid, question in [("e01", "按5日涨幅列出最新交易日最强的10只ETF/LOF，含代码与涨幅。"), ("e02", "2026-12-30 哪些ETF近20日涨幅居前？"), ("e03", "查看最新ETF板块概览里5日表现。")]:
        facts = (FactExpectation("text", "512800"), FactExpectation("number", 3.18, 0.02)) if cid == "e01" else ()
        cases.append(GoldenCase(cid, "etf", question, ("get_etf_overview",), False, facts))
    for cid, question in [("n01", "查看最近10条财经快讯。"), ("n02", "查询600519.SH最近3日的个股新闻。"), ("n03", "从近期全球快讯中筛选与人工智能有关的新闻。"), ("n04", "查看最近股票分类的东财7x24快讯。")]:
        cases.append(GoldenCase(cid, "news", question, ("search_recent_news",)))
    cases.append(GoldenCase("b01", "backtest", "列出最近的策略回测历史。", ("list_backtest_runs",)))
    cases.append(GoldenCase("b02", "backtest", "列出最近回测记录，并指出其中哪些是CANSLIM策略。", ("list_backtest_runs",)))
    cases.append(GoldenCase("b03", "backtest", "查看回测 run 21 的累计收益、最大回撤和期末持仓。", ("get_backtest_result",), False, (FactExpectation("number", 19.715, 0.05), FactExpectation("number", 24.6214, 0.05))))
    cases.append(GoldenCase("b04", "backtest", "读取 run 16 的状态、夏普和换手率。", ("get_backtest_result",), False, (FactExpectation("number", -1.4942, 0.05),)))
    cases.append(GoldenCase("q01", "clarification", "帮我分析贵州茅台值不值得买。", expect_clarification=True))
    cases.append(GoldenCase("q02", "clarification", "帮我设计一个赚钱的选股策略并回测。", expect_clarification=True))
    return cases


GOLDEN_SET: tuple[GoldenCase, ...] = tuple(_cases())


_DATE_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}\s*[-/.年]\s*(?:0?[1-9]|1[0-2])\s*[-/.月]\s*(?:0?[1-9]|[12]\d|3[01])\s*日?(?!\d)")
_CODE_RE = re.compile(r"(?<![A-Za-z0-9])\d{6}(?:\.(?:SH|SZ|BJ|CSI))?(?![A-Za-z0-9])", re.I)
_PRODUCT_RE = re.compile(r"7\s*[x×]\s*24", re.I)
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9])[-+]?\d+(?:,\d{3})*(?:\.\d+)?%?")
_DATE_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})\s*[-/.年]\s*(?:0?[1-9]|1[0-2])\s*[-/.月]")
_ORDERED_LINE_RE = re.compile(r"(?m)^\s*\d+[.)、]\s*")
_RANK_CELL_RE = re.compile(r"(?m)^(\s*\|)\s*\d+\s*\|")


def _numeric_tokens(text: str) -> list[tuple[float, float]]:
    """Return (value, display tolerance), stripping dates, codes and list indices."""
    cleaned = text.translate(str.maketrans({"−": "-", "–": "-", "﹣": "-"}))
    cleaned = _DATE_RE.sub(" ", cleaned)
    cleaned = _CODE_RE.sub(" ", cleaned)
    cleaned = _PRODUCT_RE.sub(" ", cleaned)
    cleaned = _ORDERED_LINE_RE.sub("", cleaned)
    cleaned = _RANK_CELL_RE.sub(r"\1", cleaned)
    values: list[tuple[float, float]] = []
    for token in _NUMBER_RE.findall(cleaned):
        try:
            raw = token.replace(",", "").rstrip("%")
            decimals = len(raw.split(".", 1)[1]) if "." in raw else 0
            tolerance = 0.51 * (10 ** -decimals)
            values.append((float(raw), tolerance))
        except ValueError:
            continue
    return values


def _numbers_in_text(text: str) -> list[float]:
    return [value for value, _tolerance in _numeric_tokens(text)]


def _flatten_numbers(value: Any) -> list[float]:
    numbers: list[float] = []
    if isinstance(value, bool) or value is None:
        return numbers
    if isinstance(value, (int, float)):
        numbers.append(float(value))
    elif isinstance(value, str):
        numbers.extend(_numbers_in_text(value))
        numbers.extend(float(year) for year in _DATE_YEAR_RE.findall(value))
    elif isinstance(value, dict):
        for key, item in value.items():
            numbers.extend(float(token) for token in re.findall(r"\d+", str(key)))
            numbers.extend(_flatten_numbers(item))
    elif isinstance(value, (list, tuple)):
        # Counts, group sizes and distinct category counts are legitimate derived claims.
        numbers.append(float(len(value)))
        dictionaries = [item for item in value if isinstance(item, dict)]
        if dictionaries:
            keys = {key for item in dictionaries for key in item}
            for key in keys:
                category_counts = Counter(str(item[key]) for item in dictionaries if item.get(key) is not None)
                numbers.extend(float(count) for count in category_counts.values())
                numbers.append(float(len(category_counts)))
        for item in value:
            numbers.extend(_flatten_numbers(item))
    return numbers


def _grounded(number: float, tolerance: float, pool: list[float]) -> bool:
    # Legitimate answers often convert yuan to 亿元 or ratios to percentages.
    factors = (1.0, 1e-4, 1e-8, 1e4, 1e8, 0.01, 100.0)
    return any(
        math.isclose(number, candidate * factor, rel_tol=0.0, abs_tol=tolerance)
        for candidate in pool for factor in factors
    )


def evaluate_traces(cases: list[GoldenCase] | tuple[GoldenCase, ...], traces: list[dict[str, Any]]) -> dict[str, Any]:
    """Score live or synthetic traces against selected golden cases.

    A numeric claim is grounded when it occurs as a number in returned tool evidence,
    in a declared expected fact, or in the user's question. The last source matters
    for echoed inputs such as requested windows (20-day).
    """
    by_id = {trace["case_id"]: trace for trace in traces}
    tool_cases = tool_hits = clarify_hits = outcome_cases = 0
    extra_tool_cases = 0
    fact_total = fact_hits = 0
    numeric_claims = unsupported_numeric = 0
    rows = []
    for case in cases:
        trace = by_id.get(case.id)
        if trace is None:
            rows.append({"id": case.id, "category": case.category, "status": "missing", "tool_selection_ok": False, "clarification_ok": False})
            outcome_cases += int(case.expect_clarification)
            tool_cases += int(not case.expect_clarification)
            continue
        called = list(dict.fromkeys(trace.get("called_tools") or []))
        expected = set(case.expected_tools)
        selected = True if case.expect_clarification else expected <= set(called)
        clarify_ok = (trace.get("status") == "waiting_user") if case.expect_clarification else (trace.get("status") == "success")
        outcome_cases += 1
        clarify_hits += int(clarify_ok)
        if case.expect_clarification:
            tool_ok: bool | None = None
        else:
            tool_cases += 1
            tool_hits += int(selected)
            tool_ok = selected
            extra_tool_cases += int(bool(set(called) - expected))
        answer = str(trace.get("answer") or "")
        answer_norm = answer.replace(",", "").lower()
        case_fact_total = case_fact_hits = 0
        expected_pool: list[float] = []
        for fact in case.expected_facts:
            case_fact_total += 1
            fact_total += 1
            if fact.kind == "number":
                expected_pool.append(float(fact.value))
                numbers = _numbers_in_text(answer)
                ok = any(math.isclose(value, float(fact.value), rel_tol=1e-4, abs_tol=float(fact.tolerance)) for value in numbers)
            else:
                ok = str(fact.value).lower() in answer_norm
            if ok:
                case_fact_hits += 1
                fact_hits += 1
        evidence_numbers: list[float] = []
        for item in trace.get("evidence") or []:
            evidence_numbers.extend(_flatten_numbers(item))
        allowed_pool = evidence_numbers + expected_pool + _numbers_in_text(case.question)
        claim_tokens = _numeric_tokens(answer)
        claims = [number for number, _tolerance in claim_tokens]
        unsupported_tokens = [number for number, tolerance in claim_tokens if not _grounded(number, tolerance, allowed_pool)]
        unsupported = len(unsupported_tokens)
        numeric_claims += len(claims)
        unsupported_numeric += unsupported
        rows.append({
            "id": case.id, "category": case.category, "question": case.question, "expected_tools": list(case.expected_tools),
            "tool_selection_ok": tool_ok, "called_tools": called, "clarification_ok": clarify_ok,
            "status": trace.get("status"), "answer": answer or None, "error": trace.get("error"),
            "facts_ok": case_fact_hits == case_fact_total, "facts_matched": case_fact_hits, "facts_total": case_fact_total,
            "numeric_claims": len(claims), "unsupported_numeric_claims": unsupported_tokens,
        })
    return {
        "cases_evaluated": len(cases),
        "tool_selection_cases": tool_cases,
        "tool_selection_accuracy": round(tool_hits / tool_cases, 4) if tool_cases else None,
        "clarification_or_completion_accuracy": round(clarify_hits / outcome_cases, 4) if outcome_cases else None,
        "extra_tool_case_rate": round(extra_tool_cases / tool_cases, 4) if tool_cases else None,
        "numeric_consistency_rate": round(fact_hits / fact_total, 4) if fact_total else None,
        "expected_facts_checked": fact_total,
        "unsupported_numeric_claim_rate": round(unsupported_numeric / numeric_claims, 4) if numeric_claims else None,
        "numeric_claims_checked": numeric_claims,
        "rows": rows,
    }


class ChatJudge(Protocol):
    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
        *, response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


_JUDGE_SYSTEM = """你是严格的金融 RAG 断言审计员。只判断回答中的事实性断言是否被给定问题与工具证据支持。
常识、投资建议、风险提示或承接语标为 not_claim；工具明确返回的缺失/无权限警告属于 supported。
不得使用证据之外的知识补充。依据证据直接做计数、求和、平均或单位换算的解释可以标为 supported。
句子只要包含一个证据不支持的实质事实，就标为 unsupported。不得因为语气是概括或推测就放过其中的事实数值。
只输出 JSON：{"verdicts":[{"i":1,"verdict":"supported|unsupported|not_claim","reason":"不超过30字"}]}。"""


def _parse_json_object(text: str) -> dict[str, Any]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("judge returned no JSON object")
    value = json.loads(text[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("judge JSON must be an object")
    return value


def _claim_units(answer: str) -> list[str]:
    units: list[str] = []
    fence = chr(96) * 3
    for raw_line in answer.splitlines():
        line = raw_line.strip()
        if not line or line.startswith((fence, "| ---", "|---")) or line.startswith("#"):
            continue
        line = re.sub(r"^[-*+]\s+", "", line)
        if re.fullmatch(r"[|\s:\-]+", line):
            continue
        for part in re.split(r"(?<=[。！？!?；;])", line):
            part = part.strip()
            if len(part) >= 2 and not re.fullmatch(r"[*_|\s:\-]+", part):
                units.append(part)
    return units


def _judge_batch(judge: ChatJudge, evidence: str, units: list[str]) -> dict[int, dict[str, str]]:
    numbered = "\n".join(f"{index}. {text}" for index, text in enumerate(units, 1))
    response = judge.complete([
        {"role": "system", "content": _JUDGE_SYSTEM},
        {"role": "user", "content": f"证据：\n{evidence}\n\n待审计断言：\n{numbered}"},
    ], [], response_format={"type": "json_object"})
    parsed = _parse_json_object(str(response.get("content") or ""))
    verdicts: dict[int, dict[str, str]] = {}
    for item in parsed.get("verdicts", []):
        try:
            index = int(item.get("i"))
        except (TypeError, ValueError):
            continue
        verdict = str(item.get("verdict", "unsupported"))
        if verdict not in {"supported", "unsupported", "not_claim"}:
            verdict = "unsupported"
        verdicts[index] = {"verdict": verdict, "reason": str(item.get("reason", ""))[:160]}
    return verdicts


def judge_trace_claims(cases: list[GoldenCase] | tuple[GoldenCase, ...], traces: list[dict[str, Any]], judge: ChatJudge) -> dict[str, Any]:
    """Optional qualitative faithfulness diagnostic using an external model judge.

    This supplements the deterministic numeric proxy. It is non-deterministic and
    therefore reported separately from the regression metrics.
    """
    case_map = {case.id: case for case in cases}
    rows = []
    counts = {"supported": 0, "unsupported": 0, "not_claim": 0}
    errors = 0
    for trace in traces:
        answer = str(trace.get("answer") or "").strip()
        if trace.get("status") != "success" or not answer:
            continue
        case = case_map.get(trace["case_id"])
        if case is None:
            continue
        evidence = json.dumps({"user_question": case.question, "tool_evidence": trace.get("evidence") or []}, ensure_ascii=False, default=str)
        if len(evidence) > 24000:
            evidence = evidence[:24000] + "…"
        claims = []
        units = _claim_units(answer)
        batch_size = 8
        for offset in range(0, len(units), batch_size):
            batch = units[offset : offset + batch_size]
            try:
                verdicts = _judge_batch(judge, evidence, batch)
            except Exception as exc:
                errors += 1
                counts["unsupported"] += len(batch)
                claims.append({"text": f"batch@{offset + 1}", "verdict": "unsupported", "reason": f"judge_error: {type(exc).__name__}: {exc}"[:160]})
                continue
            for index, text in enumerate(batch, 1):
                verdict = verdicts.get(index, {"verdict": "unsupported", "reason": "judge omitted this item"})
                if index not in verdicts:
                    errors += 1
                counts[verdict["verdict"]] += 1
                claims.append({"text": text, "verdict": verdict["verdict"], "reason": verdict["reason"]})
        rows.append({"case_id": trace["case_id"], "claims": claims})
    judged = counts["supported"] + counts["unsupported"]
    return {
        "judge": "external_llm", "model_dependent": True,
        "claims_judged": judged, "supported_claims": counts["supported"],
        "unsupported_claims": counts["unsupported"], "non_claims": counts["not_claim"],
        "unsupported_claim_rate": round(counts["unsupported"] / judged, 4) if judged else None,
        "judge_errors": errors, "rows": rows,
    }


def golden_manifest() -> dict[str, Any]:
    return {"count": len(GOLDEN_SET), "categories": sorted({case.category for case in GOLDEN_SET}), "cases": [asdict(case) for case in GOLDEN_SET]}
