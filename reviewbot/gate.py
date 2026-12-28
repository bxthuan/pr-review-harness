"""The human decision. Prompts go to stderr so stdout stays a clean comment."""

import sys

from .pipeline import State
from .report import MARKDOWN, describe
from .style import Markdown

MENU = "[a]ccept  [r]eject  [e]dit  [q]uit > "


def _read() -> str:
    answer = sys.stdin.readline()
    if not answer:
        raise EOFError
    return answer.strip()


def _write(text: str) -> None:
    print(text, end="", file=sys.stderr, flush=True)


def decide(state: State, style: Markdown = MARKDOWN) -> None:
    """Record a decision per finding. Anything left undecided stays out of the comment."""
    try:
        for n, item in enumerate(state.items, 1):
            _write(f"\n({n}/{len(state.items)}) {describe(item, style)}\n")
            while not item.decision:
                _write(MENU)
                answer = _read().lower()
                if answer == "a":
                    item.decision = "accepted"
                elif answer == "r":
                    item.decision = "rejected"
                elif answer == "e":
                    _write("New text for the comment (empty to cancel) > ")
                    if text := _read():
                        item.finding = item.finding.model_copy(update={"reason": text})
                        item.decision = "edited"
                elif answer == "q":
                    return
    except EOFError:
        left = sum(not item.decision for item in state.items)
        _write(f"\ninput ended: {left} finding(s) left undecided\n")
