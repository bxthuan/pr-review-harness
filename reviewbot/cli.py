"""Command line entry point, used by review_bot.py."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from . import gate, report
from .diff import DiffError, decode
from .llm import LLMError, ReplayClient
from .openrouter import KEY_NAME, OpenRouterClient, find_key
from .pipeline import ROOT, run
from .policy import PolicyError, load
from .progress import Progress
from .style import Terminal

NOT_REVIEWED = 3  # argparse already uses 2 for a wrong command line


def main(argv: list[str] | None = None, client=None, log: Path = ROOT / "runs/runs.jsonl") -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Review a diff and print a draft comment.")
    parser.add_argument("diff", type=Path, help="path to a unified diff")
    parser.add_argument("--interactive", action="store_true", help="decide on each finding")
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    parser.add_argument(
        "--replay", action="store_true", help=f"use recorded answers even if {KEY_NAME} is set"
    )
    parser.add_argument("--color", action="store_true", help="format the text for a terminal")
    parser.add_argument("--policy", type=Path, default=ROOT / "policy.toml")
    args = parser.parse_args(argv)
    if args.color and args.format == "json":
        parser.error("--color cannot be combined with --format json")
    style = Terminal() if args.color else report.MARKDOWN
    if args.color and os.name == "nt":
        os.system("")  # switches older Windows consoles to understand colour codes

    progress = Progress(color=args.color)
    mode = "unknown"
    try:
        rules = load(args.policy)
        if client is None:
            key = "" if args.replay else find_key(ROOT / ".env")
            client = (
                OpenRouterClient(key, rules.models.model_dump())
                if key
                else ReplayClient(ROOT / "recordings")
            )
        mode = client.mode
        state = run(decode(args.diff.read_bytes()), client, rules, progress)
    except (OSError, DiffError, PolicyError, LLMError) as error:
        # Said on stdout too: whoever pipes this into a PR must not get an empty comment.
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="seconds"),
            "mode": mode,
            "outcome": "NOT_REVIEWED",
            "reasons": [report.clean(str(error))],
            **report.calls(getattr(error, "replies", [])),
        }
        if args.format == "json":
            print(json.dumps(entry, ensure_ascii=False, indent=2))
        else:
            print(f"{style.outcome('NOT_REVIEWED')}\n- {entry['reasons'][0]}")
        _log(log, entry)
        return NOT_REVIEWED

    if args.interactive:
        gate.decide(state, style)
    entry = report.record(state, mode)
    if args.format == "json":
        print(json.dumps(entry, ensure_ascii=False, indent=2))
    else:
        print(report.comment(state, mode, args.interactive, style))
    _log(log, entry)
    return 0


def _log(path: Path, entry: dict) -> None:
    try:
        report.append_log(path, entry)
    except OSError as error:
        print(f"warning: this run was not logged: {error}", file=sys.stderr)
