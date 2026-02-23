#!/usr/bin/env python3

import argparse
import asyncio
import logging
from datetime import datetime
from pathlib import Path

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)

from src.config import DEFAULT_RUNS, PROTO_DIR, PROVIDER_AUTH, PROVIDER_HOST
from src.llm import LLMClient
from src.report import write_report
from src.runner import print_summary, run_all

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def parse_args():
    p = argparse.ArgumentParser(description="Annotated-schema accuracy A/B test")
    p.add_argument(
        "--runs",
        type=int,
        default=DEFAULT_RUNS,
        help=f"Repeat each question N times (default {DEFAULT_RUNS})",
    )
    p.add_argument("--variant", choices=["a", "b"], help="Run only one variant")
    p.add_argument(
        "--case",
        type=int,
        default=None,
        help="Run only test case at this index (0-based)",
    )
    p.add_argument(
        "--report",
        "-o",
        type=Path,
        default=None,
        help="Write run report to this JSON file (default: reports/run_YYYYMMDD_HHMMSS.json)",
    )
    p.add_argument(
        "--skip-setup",
        action="store_true",
        help="Skip creating schema and populating data; use existing DB (default: run setup)",
    )
    return p.parse_args()


async def main():
    args = parse_args()
    variants = [args.variant] if args.variant else ["a", "b"]

    from src.db import init_db

    init_db(populate=not args.skip_setup)

    async with LLMClient(PROVIDER_HOST, PROVIDER_AUTH) as llm:
        results, prompts_by_variant = await run_all(
            llm,
            variants=variants,
            runs=args.runs,
            case_index=args.case,
        )

    print_summary(results, args.runs)

    if set(variants) == {"a", "b"} and results:
        report_path = args.report or (
            PROTO_DIR
            / "reports"
            / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        system_prompts = {}
        if "a" in prompts_by_variant:
            system_prompts["variant_a"] = prompts_by_variant["a"]
        if "b" in prompts_by_variant:
            system_prompts["variant_b"] = prompts_by_variant["b"]
        write_report(
            results, report_path, args.runs, system_prompts=system_prompts or None
        )
        print(f"Report written to {report_path}")


if __name__ == "__main__":
    asyncio.run(main())
