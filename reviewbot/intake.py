"""Turn a parsed diff into exactly what the model is allowed to see.

Nothing is dropped silently: each file left out is listed with the reason.
"""

from dataclasses import dataclass, field, replace
from fnmatch import fnmatch

from .diff import FileDiff, ParsedDiff
from .redact import Redactor

GENERATED = (
    "*.lock", "*-lock.json", "*-lock.yaml", "go.sum", "*.min.js", "*.min.css", "*.map",
    "dist/*", "*/dist/*", "node_modules/*", "*/node_modules/*", "vendor/*", "*/vendor/*",
)  # fmt: skip
MAX_CHARS = 60_000


@dataclass
class Skipped:
    path: str
    reason: str  # "binary", "generated", "no text changes" or "too large"


@dataclass
class Intake:
    files: list[FileDiff] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    redactions: int = 0

    @property
    def text(self) -> str:
        return "\n\n".join(render(file) for file in self.files)


def prepare(diff: ParsedDiff, max_chars: int = MAX_CHARS) -> Intake:
    intake = Intake(warnings=list(diff.warnings))
    redactor = Redactor()
    used = 0
    for file in diff.files:
        reason = _skip_reason(file)
        if not reason:
            clean = _redact(file, redactor)
            size = len(render(clean))
            if used + size > max_chars:
                reason = "too large"
        if reason:
            intake.skipped.append(Skipped(file.path, reason))
            continue
        used += size
        intake.files.append(clean)
    intake.redactions = redactor.count
    return intake


def render(file: FileDiff) -> str:
    """Number each line: the new number for added and context lines, the old one for removed."""
    out = [f"FILE {file.path}"]
    for hunk in file.hunks:
        out.append(f"@@ {hunk.section}".rstrip())
        for line in hunk.lines:
            number = line.old_no if line.kind == "-" else line.new_no
            out.append(f"{number:>5} {line.kind} {line.text}".rstrip())
    return "\n".join(out)


def _skip_reason(file: FileDiff) -> str | None:
    if file.binary:
        return "binary"
    if any(fnmatch(file.path, pattern) for pattern in GENERATED):
        return "generated"
    if not file.hunks:
        return "no text changes"
    return None


def _redact(file: FileDiff, redactor: Redactor) -> FileDiff:
    hunks = []
    for hunk in file.hunks:
        redactor.start_block()
        section = redactor.line(hunk.section)
        redactor.start_block()
        lines = [replace(line, text=redactor.line(line.text)) for line in hunk.lines]
        hunks.append(replace(hunk, section=section, lines=lines))
    return replace(file, hunks=hunks)
