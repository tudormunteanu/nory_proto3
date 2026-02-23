# Prototype 3 — Annotated Schema Accuracy Test

## Intent

Test a single hypothesis:

> **Does adding semantic annotations (relationship join paths, business rules,
> column descriptions) to the LLM's system prompt improve SQL generation
> accuracy compared to raw DDL alone?**

This prototype runs the same set of natural-language questions against two prompt variants and compares how often each produces correct SQL results.

## Prompt variants

| Variant | System prompt contains | File |
|---------|----------------------|------|
| **A** (baseline) | Raw DDL from `schema.sql` | `src/prompt_builder.py → build_variant_a` |
| **B** (enriched) | DDL + semantic annotations from `annotations.yaml` | `src/prompt_builder.py → build_variant_b` |

Both variants use the same DuckDB database, the same LLM, and the same
`execute_sql` tool. The only variable is the system prompt content.

## Schema subset

Uses a subset of the full Nory schema (13 tables) selected to cover the
relationship patterns most likely to differentiate the two variants:

- **Junction table joins** — `brand_item_branches`, `supplier_branches`, `menu_item_branches`
- **Conditional relationships** — `batch_recipes` (only for `item_type = 'batch_item'`),
  `brand_item_purchasing_info` (only for `item_type = 'supplied_item'`)
- **Soft-delete / active filtering** — `is_active`, `is_deleted`, `status`
- **Multi-hop joins** — `menu_ingredients → brand_items → purchasing_info → suppliers`

## Test cases

Defined in `test_cases.yaml`. Each case has:
- A natural-language question
- A `category` tag indicating which relationship pattern it tests
- Either:
  - **`reference_query`** — a gold-standard SQL query. The LLM passes only if its final query returns the *same* result (row count and values). This makes the test discriminating: wrong joins or missing filters produce different results and fail.
  - **`validate`** — a Python expression over `rows` (fallback when no reference query; less conclusive)

## How to run

```bash
cp .env.example .env
# Edit .env with your LLM provider credentials

pip install -r requirements.txt
python run.py
```

Options:
```
python run.py --runs 3          # Repeat each question N times (default: 3)
python run.py --variant a       # Run only variant A
python run.py --variant b       # Run only variant B
python run.py --case 2          # Run only test case index 2
```

## Output

Prints a per-question pass/fail table and a summary:

```
                              Variant A   Variant B
Question 1 (junction)         2/3         3/3
Question 2 (conditional)      1/3         3/3
...
Total                         18/30       27/30
```

## Making results more conclusive

If both variants score 100%, the test isn't discriminating. Improvements:

1. **Use `reference_query` for every case** — Pass = LLM's final query returns the *exact* same result (row count and values). Wrong joins or missing filters (e.g. forgetting `is_deleted` or `item_type = 'batch_item'`) then produce different counts/sets and fail. The runner compares with `_results_match()` (order-independent, normalises numbers).

2. **Harder questions** — Prefer questions where a plausible mistake gives a *different* answer: e.g. "How many batch items have a recipe?" (must join on `item_type = 'batch_item'`); "How many branches have at least one active menu item?" (must count branches via junction, not menu items).

3. **More runs** — Run each question 5+ times; report pass rate. LLM output is stochastic; a single run can mask differences.

4. **Category-level analysis** — If overall scores are equal, compare by category (junction vs conditional vs soft_delete). One variant might win on conditional and lose on junction.

## Architecture

```
run.py                      Entry point
src/
  config.py                 Env vars and paths
  db.py                     DuckDB setup — loads schema subset + seeds data from ../data/
  llm.py                    LLM client (async httpx, OpenAI-compatible API)
  prompt_builder.py         Builds variant A and B system prompts
  runner.py                 The A/B scoring loop
annotations.yaml            Semantic metadata (the thing being tested)
test_cases.yaml             Questions + validators
```
