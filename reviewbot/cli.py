"""Command line entry point, used by review_bot.py."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import gate, report
from .diff import DiffError, decode
from .llm import Client, LLMError, ReplayClient
from .openrouter import KEY_NAME, OpenRouterClient, find_key
from .pipeline import ROOT, run
from .policy import Policy, PolicyError, load
from .progress import Progress
from .style import Terminal

NOT_REVIEWED = 3  # argparse already uses 2 for a wrong command line


def main(argv: list[str] | None = None, client=None, log: Path = ROOT / "runs/runs.jsonl") -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    args = _parse(argv)
    style = Terminal() if args.color else report.MARKDOWN
    if args.color and os.name == "nt":
        os.system("")  # switches older Windows consoles to understand colour codes

    mode = "unknown"
    try:
        rules = load(args.policy)
        client = client or _choose_client(rules, args.replay)
        mode = client.mode
        text = decode(args.diff.read_bytes())
        state = run(text, client, rules, Progress(color=args.color))
    except (OSError, DiffError, PolicyError, LLMError) as error:
        # Said on stdout too: whoever pipes this into a PR must not get an empty comment.
        reason = report.clean(str(error))
        entry = report.record_failure(reason, mode, getattr(error, "replies", []))
        comment = f"{style.outcome('NOT_REVIEWED')}\n- {reason}"
        code = NOT_REVIEWED
    else:
        if args.interactive:
            gate.decide(state, style)
        entry = report.record(state, mode)
        comment = report.comment(state, mode, args.interactive, style)
        code = 0

    print(json.dumps(entry, ensure_ascii=False, indent=2) if args.format == "json" else comment)
    try:
        report.append_log(log, entry)
    except OSError as error:
        print(f"warning: this run was not logged: {error}", file=sys.stderr)
    return code


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Review a diff and print a draft comment.")
    parser.add_argument("diff", type=Path, help="path to a unified diff")
    parser.add_argument("--interactive", action="store_true", help="decide on each finding")
    parser.add_argument("--color", action="store_true", help="format the text for a terminal")
    parser.add_argument(
        "--replay", action="store_true", help=f"use recorded answers even if {KEY_NAME} is set"
    )
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    parser.add_argument("--policy", type=Path, default=ROOT / "policy.toml")
    args = parser.parse_args(argv)
    if args.color and args.format == "json":
        parser.error("--color cannot be combined with --format json")
    return args


def _choose_client(rules: Policy, replay: bool) -> Client:
    key = "" if replay else find_key(ROOT / ".env")
    if key:
        return OpenRouterClient(key, rules.models.model_dump())
    return ReplayClient(ROOT / "recordings")
