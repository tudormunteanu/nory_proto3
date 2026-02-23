"""Build and write run reports to JSON for comparing variant A vs B SQL."""

import json
from pathlib import Path

from .runner import CaseResult


def _variant_cell(result: CaseResult) -> dict:
    cell = {
        "passed": result.passed,
        "sql": result.sql_queries,
    }
    if result.error is not None:
        cell["error"] = result.error
    if result.mismatch is not None:
        cell["mismatch"] = result.mismatch
    if result.raw_responses:
        cell["raw_responses"] = result.raw_responses
    return cell


def build_report(
    results: list[CaseResult],
    runs_count: int,
    *,
    system_prompts: dict[str, str] | None = None,
) -> dict:
    """Build a minimal report: per case, per run, variant_a vs variant_b.

    Schema:
      runs_count: int
      system_prompts: optional { "variant_a": str, "variant_b": str }
      cases: [
        { index (0-based, YAML order), question, category, runs: [
          {
            run: 1,
            variant_a: { passed, sql [, error] [, mismatch] [, raw_responses] },
            variant_b: { passed, sql [, error] [, mismatch] [, raw_responses] },
          },
          ...
        ]}
      ]

    raw_responses: list of LLM assistant content after each turn, incl. tool-call turns (when present).
    mismatch (when present) describes reference comparison failure:
      - type "row_count": expected, actual row counts
      - type "value": expected, actual single value
      - type "content": row_count (same count but differing rows)
    """
    questions = list(dict.fromkeys(r.question for r in results))
    cases_out = []

    for question in questions:
        q_results = [r for r in results if r.question == question]
        category = q_results[0].category if q_results else ""
        index = q_results[0].case_index if q_results else 0

        runs_out = []
        for run_idx in range(1, runs_count + 1):
            a_result = next(
                (r for r in q_results if r.variant == "a" and r.run == run_idx), None
            )
            b_result = next(
                (r for r in q_results if r.variant == "b" and r.run == run_idx), None
            )

            cell = {"run": run_idx}
            if a_result is not None:
                cell["variant_a"] = _variant_cell(a_result)
            if b_result is not None:
                cell["variant_b"] = _variant_cell(b_result)
            runs_out.append(cell)

        cases_out.append(
            {
                "index": index,
                "question": question,
                "category": category,
                "runs": runs_out,
            }
        )

    out = {"runs_count": runs_count, "cases": cases_out}
    if system_prompts:
        out["system_prompts"] = system_prompts
    return out


def write_report(
    results: list[CaseResult],
    path: Path,
    runs_count: int,
    *,
    system_prompts: dict[str, str] | None = None,
) -> None:
    """Build report and write to path as JSON (indented for readability)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    report = build_report(results, runs_count, system_prompts=system_prompts)
    with open(path, "w") as f:
        json.dump(report, f, indent=2)
