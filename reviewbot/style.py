"""How a review looks: Markdown by default, colours for a terminal with --color.

Callers pass text that is already cleaned, so every escape code comes from here.
"""

import re

RED, GREEN, YELLOW, BLUE, GREY, BOLD = "31", "32", "33", "36", "90", "1"
SEVERITY = {"high": f"{BOLD};{RED}", "medium": f"{BOLD};{YELLOW}", "low": BOLD}
OUTCOME = {"NO_FINDINGS": BOLD, "COMMENTS": f"{BOLD};{YELLOW}"}  # anything else is red
CHALLENGE = {"upheld": GREEN, "disputed": YELLOW, "unchecked": YELLOW}


class Markdown:
    def banner(self, text: str) -> str:
        return f"> {text}\n"

    def outcome(self, name: str) -> str:
        return f"## Review: {name}"

    def title(self, severity: str, category: str, place: str, origin: str) -> str:
        return f"**{severity.upper()} {category}** `{place}` ({origin})"

    def code(self, text: str) -> str:
        fence = "`" * max(3, 1 + max((len(run) for run in re.findall("`+", text)), default=0))
        return f"{fence}\n{text}\n{fence}"

    def challenge(self, kind: str, text: str) -> str:
        return f"_{text}_"

    def rule(self) -> str:
        return "\n---"

    def warning(self, text: str) -> str:
        return f"- {text}"

    def detail(self, text: str) -> str:
        return f"- {text}"


class Terminal(Markdown):
    def banner(self, text: str) -> str:
        return paint(YELLOW, text) + "\n"

    def outcome(self, name: str) -> str:
        return f"Review: {paint(OUTCOME.get(name, f'{BOLD};{RED}'), name)}"

    def title(self, severity: str, category: str, place: str, origin: str) -> str:
        label = paint(SEVERITY[severity], f"{severity.upper()} {category}")
        return f"{label} {paint(BLUE, place)} {paint(GREY, f'({origin})')}"

    def code(self, text: str) -> str:
        return "\n".join(f"  {paint(GREY, '|')} {paint(BOLD, row)}" for row in text.split("\n"))

    def challenge(self, kind: str, text: str) -> str:
        return paint(CHALLENGE[kind], text)

    def rule(self) -> str:
        return "\n" + paint(GREY, "-" * 40)

    def warning(self, text: str) -> str:
        return paint(YELLOW, f"- {text}")

    def detail(self, text: str) -> str:
        return paint(GREY, f"- {text}")


def paint(code: str, text: str) -> str:
    return f"\x1b[{code}m{text}\x1b[0m"
