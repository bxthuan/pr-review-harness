"""The human decision. Prompts go to stderr so stdout stays a clean comment."""

import sys
from collections.abc import Callable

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


def decide(
    state: State,
    style: Markdown = MARKDOWN,
    read: Callable[[], str] = _read,
    write: Callable[[str], None] = _write,
) -> None:
    """Record a decision per finding. Anything left undecided stays out of the comment."""
    try:
        for n, item in enumerate(state.items, 1):
            write(f"\n({n}/{len(state.items)}) {describe(item, style)}\n")
            while not item.decision:
                write(MENU)
                answer = read().lower()
                if answer == "a":
                    item.decision = "accepted"
                elif answer == "r":
                    item.decision = "rejected"
                elif answer == "e":
                    write("New text for the comment (empty to cancel) > ")
                    if text := read():
                        item.finding = item.finding.model_copy(update={"reason": text})
                        item.decision = "edited"
                elif answer == "q":
                    return
    except EOFError:
        left = sum(not item.decision for item in state.items)
        write(f"\ninput ended: {left} finding(s) left undecided\n")
