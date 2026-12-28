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


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m reviewbot")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="show what the model would see")
    inspect.add_argument("diff", type=Path)
    args = parser.parse_args(argv)

    try:
        intake = prepare(parse(decode(args.diff.read_bytes())))
    except (OSError, DiffError) as error:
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
