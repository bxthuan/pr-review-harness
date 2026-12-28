"""Parse a unified diff into numbered lines.

Every later check hangs off these line numbers, so the parser counts the lines
that are really there instead of trusting the hunk header. Headers can be wrong
(those in sample_diff.txt are), and a mismatch is reported as a warning.
"""

import re
from dataclasses import dataclass, field

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


class DiffError(ValueError):
    """The input is not a diff we can review."""


@dataclass
class Line:
    kind: str  # "+", "-" or " "
    text: str
    old_no: int | None
    new_no: int | None


@dataclass
class Hunk:
    old_start: int
    new_start: int
    section: str = ""
    lines: list[Line] = field(default_factory=list)


@dataclass
class FileDiff:
    path: str
    old_path: str = ""  # set when the file was renamed
    hunks: list[Hunk] = field(default_factory=list)
    binary: bool = False


@dataclass
class ParsedDiff:
    files: list[FileDiff]
    warnings: list[str]


def decode(raw: bytes) -> str:
    """Decode a diff file. PowerShell's `git diff > x` writes UTF-16 with a BOM."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def parse(text: str) -> ParsedDiff:
    if not text.strip():
        raise DiffError("the diff is empty")

    # Not splitlines(): that also breaks on form feeds and U+2028 inside code.
    rows = [row.removesuffix("\r") for row in text.split("\n")]
    if rows[-1] == "":
        rows.pop()

    files: list[FileDiff] = []
    warnings: list[str] = []
    current: FileDiff | None = None
    i = 0
    while i < len(rows):
        row = rows[i]
        if row.startswith("diff --git "):
            current = FileDiff(_path_from_git_header(row))
            files.append(current)
        elif row.startswith("rename from ") and current:
            current.old_path = _unquote(row.removeprefix("rename from "))
        elif row.startswith("rename to ") and current:
            current.path = _unquote(row.removeprefix("rename to "))
        elif row.startswith(("Binary files ", "GIT binary patch")) and current:
            current.binary = True
        elif _is_file_header(rows, i):
            path = _path_from_file_header(row, rows[i + 1])
            if current is None or current.hunks:  # plain `diff -u` has no "diff --git" row
                current = FileDiff(path)
                files.append(current)
            current.path = path
            old = _unquote(row[4:].split("\t")[0]).removeprefix("a/")
            if old not in (path, "/dev/null"):
                current.old_path = old
            i += 1
        elif match := HUNK.match(row):
            if current is None:
                raise DiffError(f"line {i + 1}: hunk found before any file header")
            i = _read_hunk(rows, i, match, current, warnings)
            continue
        i += 1

    if not files:
        raise DiffError("no file changes found; is this a unified diff?")
    return ParsedDiff(files, warnings)


def _read_hunk(
    rows: list[str], start: int, match: re.Match, file: FileDiff, warnings: list[str]
) -> int:
    """Read one hunk and return the index of the first row after it."""
    old_no, new_no = int(match[1]), int(match[3])
    old_count = int(match[2]) if match[2] is not None else 1
    new_count = int(match[4]) if match[4] is not None else 1
    hunk = Hunk(old_no, new_no, match[5])
    file.hunks.append(hunk)

    old_seen = new_seen = 0
    i = start + 1
    while i < len(rows):
        row = rows[i]
        old_left, new_left = old_count - old_seen, new_count - new_seen
        if row.startswith("\\"):  # "\ No newline at end of file"
            i += 1
            continue
        if row and row[0] not in "+- ":
            break
        if row == "-- " and old_left <= 0 and new_left <= 0:  # git format-patch signature
            break
        # "--- x" / "+++ y" may be a changed line whose own text starts with "--" / "++".
        # That reading is right only if the pair exactly completes the hunk.
        if _is_file_header(rows, i) and (old_left, new_left) != (1, 1):
            if i + 2 >= len(rows) or HUNK.match(rows[i + 2]):
                break
        kind, text = (row[0], row[1:]) if row else (" ", "")  # editors strip the space
        line = Line(kind, text, None, None)
        if kind != "+":
            line.old_no = old_no
            old_no += 1
            old_seen += 1
        if kind != "-":
            line.new_no = new_no
            new_no += 1
            new_seen += 1
        hunk.lines.append(line)
        i += 1

    if (old_seen, new_seen) != (old_count, new_count):
        warnings.append(
            f"{file.path}: hunk at line {hunk.new_start} declares -{old_count}/+{new_count} "
            f"lines but contains -{old_seen}/+{new_seen}; line numbers may be off"
        )
    return i


def _is_file_header(rows: list[str], i: int) -> bool:
    return rows[i].startswith("--- ") and i + 1 < len(rows) and rows[i + 1].startswith("+++ ")


def _path_from_file_header(old: str, new: str) -> str:
    new_path = _unquote(new[4:].split("\t")[0])
    if new_path != "/dev/null":
        return new_path.removeprefix("b/")
    return _unquote(old[4:].split("\t")[0]).removeprefix("a/")


def _path_from_git_header(row: str) -> str:
    rest = row.removeprefix("diff --git ")
    if rest.endswith('"'):
        return _unquote(rest[rest.rindex(' "') + 1 :]).removeprefix("b/")
    # Unless renamed, both halves are the same path, which may contain spaces.
    half = rest[: len(rest) // 2]
    if half.startswith("a/") and rest == f"{half} b/{half[2:]}":
        return half[2:]
    return rest.split(" b/")[-1]


def _unquote(path: str) -> str:
    """Undo git's C-style quoting of paths with non-ASCII characters."""
    if len(path) < 2 or not (path.startswith('"') and path.endswith('"')):
        return path
    raw = path[1:-1].encode("latin-1", errors="replace").decode("unicode_escape")
    return raw.encode("latin-1", errors="replace").decode("utf-8", errors="replace")
