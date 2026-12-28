"""Turn a parsed diff into exactly what the model is allowed to see.

Nothing is dropped silently: each file left out is listed with the reason.
"""

from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase

from .diff import FileDiff, ParsedDiff
from .redact import Redactor

GENERATED = (
    "*.lock", "*-lock.json", "*-lock.yaml", "go.sum", "*.min.js", "*.min.css", "*.map",
    "dist/*", "*/dist/*", "node_modules/*", "*/node_modules/*", "vendor/*", "*/vendor/*",
)  # fmt: skip


@dataclass
class Skipped:
    path: str
    reason: str  # "binary", "generated", "no text changes" or "too large"


@dataclass
class Intake:
    files: list[FileDiff] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)  # every path touched, old names included
    redactions: int = 0
    added_secrets: list[tuple[str, int, str]] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(render(file) for file in self.files)


def prepare(diff: ParsedDiff, max_chars: int) -> Intake:
    intake = Intake(warnings=list(diff.warnings))
    redactor = Redactor()
    used = 0
    for file in diff.files:
        intake.paths += [path for path in (file.old_path, file.path) if path]
        masked_before = redactor.count
        # Every file is scanned, so a secret in a file the model never sees is still reported.
        clean, added = _redact(file, redactor)
        intake.added_secrets += added
        reason = _skip_reason(file)
        if not reason:
            size = len(render(clean))
            if used + size > max_chars:
                reason = "too large"
        if reason:
            intake.skipped.append(Skipped(file.path, reason))
            continue
        used += size
        intake.redactions += redactor.count - masked_before
        intake.files.append(clean)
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
    if any(fnmatchcase(file.path, pattern) for pattern in GENERATED):
        return "generated"
    if not file.hunks:
        return "no text changes"
    return None


def _redact(file: FileDiff, redactor: Redactor) -> tuple[FileDiff, list[tuple[str, int, str]]]:
    """Return a masked copy of the file and the (path, line, text) of each secret it adds."""
    hunks = []
    added = []
    for hunk in file.hunks:
        redactor.start_block()
        section = redactor.line(hunk.section)
        redactor.start_block()
        lines = []
        for line in hunk.lines:
            before = redactor.count
            masked = replace(line, text=redactor.line(line.text))
            lines.append(masked)
            if masked.kind == "+" and redactor.count > before:
                added.append((file.path, masked.new_no, masked.text))
        hunks.append(replace(hunk, section=section, lines=lines))
    return replace(file, hunks=hunks), added
