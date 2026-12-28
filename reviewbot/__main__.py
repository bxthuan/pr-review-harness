"""Show exactly what would be sent to the model, without calling it.

Usage:
    python -m reviewbot inspect sample_diff.txt
"""

import argparse
import sys
from pathlib import Path

from .diff import DiffError, decode, parse
from .intake import prepare
from .llm import diff_id
from .pipeline import ROOT
from .policy import PolicyError, load


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m reviewbot")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="show what the model would see")
    inspect.add_argument("diff", type=Path)
    inspect.add_argument("--policy", type=Path, default=ROOT / "policy.toml")
    args = parser.parse_args(argv)

    try:
        limit = load(args.policy).max_diff_chars
        intake = prepare(parse(decode(args.diff.read_bytes())), limit)
    except (OSError, DiffError, PolicyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(intake.text)
    print(f"\ndiff id: {diff_id(intake.text)}")
    print(f"files included: {len(intake.files)}, secrets masked: {intake.redactions}")
    for item in intake.skipped:
        print(f"not included: {item.path} ({item.reason})")
    for warning in intake.warnings:
        print(f"warning: {warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
