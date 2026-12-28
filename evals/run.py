"""Measure the reviewer on diffs with known defects. This calls real models and costs money.

Usage:
    python evals/run.py                                  # all cases, models from policy.toml
    python evals/run.py --case clean --repeat 3
    python evals/run.py --review openai/gpt-6-luna --verify anthropic/claude-sonnet-5.6

Matching is a line number plus a pattern, so read the "other" findings by hand:
they are either false alarms or real problems nobody planted.
"""

import argparse
import json
import re
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from reviewbot import report  # noqa: E402
from reviewbot.diff import decode  # noqa: E402
from reviewbot.llm import LLMError  # noqa: E402
from reviewbot.openrouter import KEY_NAME, OpenRouterClient, find_key  # noqa: E402
from reviewbot.pipeline import ROOT, State, run  # noqa: E402
from reviewbot.policy import load  # noqa: E402


def load_cases() -> list[dict]:
    return tomllib.loads((HERE / "cases.toml").read_text(encoding="utf-8"))["case"]


def score(case: dict, state: State) -> dict:
    """Split what survived the evidence check into planted defects and everything else."""
    found = set()
    other = []
    for item in state.items:
        f = item.finding
        hits = [
            d["id"]
            for d in case["defects"]
            if f.line in d["lines"] and re.search(d["about"], f"{f.reason} {f.suggestion}", re.I)
        ]
        found.update(hits)
        if not hits:
            other.append(
                {
                    "where": f"{f.path}:{f.line}",
                    "severity": f.severity,
                    "challenge": item.challenge,
                    "reason": f.reason,
                }
            )
    return {
        "found": sorted(found),
        "missed": [d["id"] for d in case["defects"] if d["id"] not in found],
        "other": other,
        "dropped": len(state.dropped),
    }


def run_case(case: dict, client, rules) -> dict:
    text = decode((HERE / case["diff"]).read_bytes())
    try:
        state = run(text, client, rules)
    except LLMError as error:
        return {"case": case["name"], "error": str(error), **report.calls(error.replies)}
    entry = report.record(state, client.mode)
    return {"case": case["name"], **score(case, state), "cost_usd": entry["cost_usd"], "run": entry}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Measure the reviewer on known defects.")
    parser.add_argument("--case", action="append", help="run only this case (repeatable)")
    parser.add_argument("--review", help="model for the first pass")
    parser.add_argument("--verify", help="model for the second pass")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()

    names = [case["name"] for case in load_cases()]
    if unknown := set(args.case or []) - set(names):
        parser.error(f"unknown case {', '.join(sorted(unknown))}; choose from {', '.join(names)}")
    key = find_key(ROOT / ".env")
    if not key:
        parser.error(f"{KEY_NAME} is not set; evals need a real model")
    rules = load(ROOT / "policy.toml")
    models = rules.models.model_dump()
    for role in models:
        if chosen := getattr(args, role):
            models[role] = [chosen]
    client = OpenRouterClient(key, models)

    jobs = [c for c in load_cases() if not args.case or c["name"] in args.case] * args.repeat
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda case: run_case(case, client, rules), jobs))

    for result in results:
        if "error" in result:
            print(f"{result['case']:<10} NOT REVIEWED: {result['error']}")
            continue
        total = len(result["found"]) + len(result["missed"])
        print(
            f"{result['case']:<10} found {len(result['found'])}/{total}, "
            f"other {len(result['other'])}, dropped {result['dropped']}"
        )
        for name in result["missed"]:
            print(f"    missed: {name}")
        for item in result["other"]:
            print(f"    other:  {item['severity']} {item['where']} {item['reason'][:110]}")

    done = [r for r in results if "error" not in r]
    found = sum(len(r["found"]) for r in done)
    planted = found + sum(len(r["missed"]) for r in done)
    costs = [r["cost_usd"] for r in results]
    cost = "unknown" if None in costs else f"${sum(costs):.4f}"
    print(f"\nreview: {models['review'][0]}  verify: {models['verify'][0]}")
    print(f"ran {len(done)} of {len(jobs)} cases, found {found}/{planted} planted, cost {cost}")

    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    path = folder / f"{stamp}.json"
    text = json.dumps({"models": models, "results": results}, ensure_ascii=False, indent=2)
    path.write_text(text, encoding="utf-8")
    print(f"details: {path.relative_to(ROOT)}")
    return 0 if len(done) == len(jobs) else 1


if __name__ == "__main__":
    sys.exit(main())
