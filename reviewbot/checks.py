"""Checks that need no judgement: does the quoted code exist, and was a secret added?"""

from .diff import FileDiff
from .intake import Intake
from .schema import Finding

MIN_QUOTE = 4  # a shorter quote, such as ")", would match almost anywhere


def evidence_problem(finding: Finding, files: list[FileDiff]) -> str | None:
    """Return why the finding is not backed by the diff, or None if it is."""
    file = next((f for f in files if f.path == finding.path), None)
    if file is None:
        return "file is not in the diff"
    quote = [row.strip() for row in finding.quote.strip().splitlines()]
    if len("".join(quote)) < MIN_QUOTE:
        return "quote is too short to check"
    found_line = False
    for hunk in file.hunks:
        for i, line in enumerate(hunk.lines):
            if finding.line != (line.old_no if line.kind == "-" else line.new_no):
                continue
            found_line = True
            actual = hunk.lines[i : i + len(quote)]
            if len(actual) == len(quote) and all(
                want in have.text for want, have in zip(quote, actual, strict=True)
            ):
                return None
    return "quote does not match that line" if found_line else "line is not in the diff"


def secret_findings(intake: Intake) -> list[Finding]:
    """The model only sees the mask, so code reports secrets that the diff adds."""
    return [
        Finding(
            path=path,
            line=number,
            quote=text.strip(),
            severity="high",
            category="security",
            reason="A credential is committed in plain text. It stays in git history even if a "
            "later commit removes it.",
            suggestion="Rotate the credential and load it from the environment or a secret store.",
        )
        for path, number, text in intake.added_secrets
    ]
