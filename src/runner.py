import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

import yaml

from .config import CHAT_MODEL, MAX_TOOL_ITERATIONS, PROTO_DIR
from .db import get_db
from .llm import LLMClient, SQL_TOOL
from .prompt_builder import build_variant_a, build_variant_b

logger = logging.getLogger(__name__)


def _json_default(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    raise TypeError(f"Not serializable: {type(obj).__name__}")


def _make_tool_executor():
    sql_log: list[str] = []

    def executor(name: str, arguments: dict) -> str:
        if name == "execute_sql":
            query = arguments.get("query", "")
            sql_log.append(query)
            try:
                rows = get_db().query(query)
                return json.dumps(
                    {"results": rows, "row_count": len(rows)}, default=_json_default
                )
            except Exception as e:
                return json.dumps({"error": str(e)})
        return json.dumps({"error": f"Unknown tool: {name}"})

    return executor, sql_log


@dataclass
class CaseResult:
    question: str
    category: str
    variant: str
    run: int
    passed: bool
    case_index: int
    sql_queries: list[str] = field(default_factory=list)
    error: str | None = None
    mismatch: dict | None = None
    raw_responses: list[str] = field(default_factory=list)


def load_test_cases() -> list[dict]:
    with open(PROTO_DIR / "test_cases.yaml") as f:
        return yaml.safe_load(f)


def _normalize_value(v):
    if v is None:
        return None
    if isinstance(v, (int, float, Decimal)):
        return round(float(v), 6)
    return str(v).strip()


def _comparable_for_sort(v) -> tuple:
    n = _normalize_value(v)
    if n is None:
        return (0, "")
    if isinstance(n, float):
        return (1, n)
    return (2, str(n))


def _row_to_tuple(row: dict) -> tuple:
    return tuple(sorted(_comparable_for_sort(v) for v in row.values()))


def _results_match(rows: list[dict], reference: list[dict]) -> tuple[bool, dict | None]:
    logger.debug("Comparing results: rows=%d, reference=%d", len(rows), len(reference))
    if len(rows) != len(reference):
        return False, {
            "type": "row_count",
            "expected": len(reference),
            "actual": len(rows),
        }
    if not rows:
        return True, None
    if len(rows) == 1 and len(rows[0]) == 1 and len(reference[0]) == 1:
        actual_val = _normalize_value(list(rows[0].values())[0])
        expected_val = _normalize_value(list(reference[0].values())[0])
        if actual_val != expected_val:
            return False, {
                "type": "value",
                "expected": expected_val,
                "actual": actual_val,
            }
        return True, None
    rows_tuples = sorted(_row_to_tuple(r) for r in rows)
    ref_tuples = sorted(_row_to_tuple(r) for r in reference)
    if rows_tuples != ref_tuples:
        return False, {"type": "content", "row_count": len(rows)}
    return True, None


def _get_reference_result(case: dict) -> list[dict] | None:
    query = case.get("reference_query")
    if not query or not query.strip():
        return None
    try:
        return get_db().query(query.strip())
    except Exception as e:
        logger.warning(
            "Reference query failed for case: %s — %s", case["question"][:40], e
        )
        return None


async def run_single(
    llm: LLMClient,
    system_prompt: str,
    case: dict,
    variant: str,
    run_idx: int,
    *,
    case_index: int,
    reference_rows: list[dict] | None = None,
) -> CaseResult:
    question = case["question"]

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]

    executor, sql_log = _make_tool_executor()

    try:
        response_text, sql_queries, raw_responses = await llm.complete_with_tools(
            messages,
            model=CHAT_MODEL,
            tools=[SQL_TOOL],
            tool_executor=executor,
            max_iterations=MAX_TOOL_ITERATIONS,
        )

        if sql_queries:
            last_sql = sql_queries[-1]
            rows = get_db().query(last_sql)
        else:
            rows = []

        if reference_rows is not None:
            passed, mismatch_info = _results_match(rows, reference_rows)
        else:
            mismatch_info = None
            validate_expr = case.get("validate", "len(rows) >= 0")
            passed = bool(
                eval(
                    validate_expr,
                    {
                        "rows": rows,
                        "len": len,
                        "all": all,
                        "any": any,
                        "str": str,
                        "list": list,
                    },
                )
            )

        return CaseResult(
            question=question,
            category=case["category"],
            variant=variant,
            run=run_idx,
            passed=passed,
            case_index=case_index,
            sql_queries=sql_queries,
            mismatch=mismatch_info,
            raw_responses=raw_responses,
        )

    except Exception as e:
        logger.exception("Error running case: %s", question[:60])
        return CaseResult(
            question=question,
            category=case["category"],
            variant=variant,
            run=run_idx,
            passed=False,
            case_index=case_index,
            sql_queries=[],
            error=str(e),
        )


async def run_all(
    llm: LLMClient,
    *,
    variants: list[str] | None = None,
    runs: int = 3,
    case_index: int | None = None,
) -> tuple[list[CaseResult], dict[str, str]]:
    variants = variants or ["a", "b"]
    cases = load_test_cases()
    if case_index is not None:
        cases = [cases[case_index]]

    prompts = {"a": build_variant_a(), "b": build_variant_b()}
    results: list[CaseResult] = []

    total = len(cases) * len(variants) * runs
    done = 0

    for i, case in enumerate(cases):
        yaml_index = case_index if case_index is not None else i
        reference_rows = _get_reference_result(case)
        for variant in variants:
            for run_idx in range(runs):
                done += 1
                logger.info(
                    "[%d/%d] variant=%s run=%d q=%s",
                    done,
                    total,
                    variant,
                    run_idx + 1,
                    case["question"][:50],
                )
                result = await run_single(
                    llm,
                    prompts[variant],
                    case,
                    variant,
                    run_idx + 1,
                    case_index=yaml_index,
                    reference_rows=reference_rows,
                )
                results.append(result)
                status = "PASS" if result.passed else "FAIL"
                logger.info("  → %s", status)

    return results, prompts


def print_summary(results: list[CaseResult], runs: int):
    questions = list(dict.fromkeys(r.question for r in results))

    hdr = f"{'Question':<65} {'Variant A':>12} {'Variant B':>12}"
    print("\n" + hdr)
    print("=" * len(hdr))

    totals = {"a": 0, "b": 0}
    total_possible = {"a": 0, "b": 0}

    for q in questions:
        q_results = [r for r in results if r.question == q]
        category = q_results[0].category if q_results else ""
        idx = q_results[0].case_index if q_results else 0
        q_display = f"{q[:55]}..." if len(q) > 55 else q
        label = f"{idx}. {q_display} ({category})"

        scores = {}
        for v in ("a", "b"):
            v_results = [r for r in q_results if r.variant == v]
            passed = sum(1 for r in v_results if r.passed)
            total = len(v_results)
            scores[v] = f"{passed}/{total}" if total else "—"
            totals[v] += passed
            total_possible[v] += total

        print(f"{label:<65} {scores.get('a', '—'):>12} {scores.get('b', '—'):>12}")

    print("=" * len(hdr))
    for v in ("a", "b"):
        label = "Variant A" if v == "a" else "Variant B"
        tp = total_possible[v]
        if tp:
            pct = totals[v] / tp * 100
            print(f"{label}: {totals[v]}/{tp} ({pct:.0f}%)")
