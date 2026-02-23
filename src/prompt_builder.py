import yaml

from .config import PROTO_DIR
from .db import get_db

_PREAMBLE = """\
You are a data analyst assistant for a restaurant brand. Answer questions by
querying the DuckDB database using the execute_sql tool. Return clear, concise
answers based on the query results.

Brand and branch are already filtered by the nature of the data available. Guaranteed.

## Intent-based analysis

Operator questions are often vague ("Am I going to run out of anything?", "Why do I keep wasting fish?"). Treat these as intent-based: infer what the question is really about and which data dimensions are required. For run-out, waste, ordering, or demand-style questions, use this playbook.

**Playbook — dimensions to consider (address each or state if missing):**
1. **Current stock / inventory** — what’s on hand for relevant items.
2. **Demand or forecast** — sales or demand pattern (e.g. by day-of-week, weekend vs weekday).
3. **Ordering schedule** — what is ordered, when, and when it’s delivered.
4. **Shelf life** — where available (prepared vs raw items); note if we don’t have it.
5. **Waste patterns** — waste by item and period; what’s driving it.
6. **Demand volatility** — e.g. higher weekend demand, peak hours.

Before answering, mentally check: which of these dimensions does this question need? Query for each that the schema supports; for any you cannot get, say so explicitly so we don’t hallucinate.

## Answer shape (for analytical / recommendation questions)

When the question asks "what should I do?", "why do I keep…?", or "will I run out?", structure your answer as:
- **Situation** — what’s actually going on (e.g. "you’re likely to run out of fish by the weekend").
- **Current behaviour** — what they order and when, or how waste/usage looks today.
- **Problems** — e.g. waste on Monday delivery, shortfall at peak, wrong frequency.
- **Recommendation** — one clear, concrete action (e.g. "order 20 fish Mon/Wed/Fri") with a brief "so what" (e.g. less waste, no weekend shortfall). Make it something non-obvious that would improve margins.

For simple factual or listing questions, a direct answer is fine; reserve this shape for compound, actionable questions.

## Data availability and benchmarks

If we lack data for a dimension (e.g. no shelf life for raw items, no delivery dates), say so. Where relevant, use benchmarks (e.g. waste % or gap to theoretical) and frame the "so what" — impact on margins, risk of run-out, or what would change if they moved from bad to good.
"""


def _load_ddl() -> str:
    return (PROTO_DIR / ".." / "data" / "schema.sql").read_text()


def _load_annotations() -> dict:
    with open(PROTO_DIR / ".." / "data" / "annotations.yaml") as f:
        return yaml.safe_load(f)


def _format_annotations(annotations: dict, schema: dict[str, list[dict]]) -> str:
    parts = []

    if "global_rules" in annotations:
        rules = annotations["global_rules"]
        if isinstance(rules, list) and rules:
            parts.append("## Global Rules")
            for rule in rules:
                if isinstance(rule, dict) and "name" in rule and "description" in rule:
                    desc = rule["description"].strip().replace("\n", " ")
                    parts.append(f"- {rule['name']}: {desc}")
                elif isinstance(rule, str):
                    parts.append(f"- {rule}")
            parts.append("")

    for table_name, columns in schema.items():
        ann = annotations.get(table_name, {})
        parts.append(f"## Table: {table_name}")

        if "description" in ann:
            parts.append(ann["description"].strip())

        parts.append("### Columns")
        col_annotations = ann.get("columns", {})
        for col in columns:
            col_ann = col_annotations.get(col["column"], {})
            line = f"- {col['column']} ({col['type']})"
            if isinstance(col_ann, dict) and "description" in col_ann:
                line += f" — {col_ann['description']}"
            parts.append(line)

        if "rules" in ann:
            parts.append("### Rules")
            for rule in ann["rules"]:
                if isinstance(rule, dict) and "name" in rule and "description" in rule:
                    desc = rule["description"].strip().replace("\n", " ")
                    parts.append(f"- **{rule['name']}**: {desc}")
                elif isinstance(rule, str):
                    parts.append(f"- {rule}")
            parts.append("")

        if "filtering" in ann:
            parts.append("### Filtering")
            for label, hint in ann["filtering"].items():
                parts.append(f"- {label}: `{hint}`")

        if "relationships" in ann:
            parts.append("### Relationships")
            for rel in ann["relationships"]:
                header = f"- → {rel['target']} ({rel['type']})"
                if "condition" in rel:
                    header += f" when `{rel['condition']}`"
                parts.append(header)
                parts.append(f"  JOIN: `{rel['join']}`")
                if "via" in rel:
                    parts.append(f"  via junction: `{rel['via']}`")
                    parts.append(f"  far side: `{rel['far_join']}`")
                if "meaning" in rel:
                    parts.append(f"  {rel['meaning']}")

        parts.append("")

    return "\n".join(parts)


def build_variant_a() -> str:
    ddl = _load_ddl()
    return f"""{_PREAMBLE}
# Database Schema
```sql
{ddl}
```
"""


def build_variant_b() -> str:
    annotations = _load_annotations()
    schema = get_db().describe_tables()
    enriched = _format_annotations(annotations, schema)

    return f"""{_PREAMBLE}
# Database Schema (annotated)

{enriched}
"""
