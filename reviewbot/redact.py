"""Mask secrets before a diff leaves the machine.

Pattern matching is a safety net, not a guarantee: a secret with no known prefix
and no telling variable name will pass through.
"""

import re

TOKENS = [
    ("aws-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,})")),
    ("slack-token", re.compile(r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}")),
    ("google-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("api-key", re.compile(r"\bsk[-_][A-Za-z0-9_-]{16,}")),
    ("jwt", re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]+")),
    ("bearer", re.compile(r"(?i)(?<=bearer )[A-Za-z0-9._~+/=-]{16,}")),
    ("url-password", re.compile(r"(?<=://)[^\s:/@]+:[^\s/@]+(?=@)")),
]
NAME = r"(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|access[_-]?key)"
QUOTED = re.compile(rf"(?i)({NAME}[\w-]*[\"']?\]?\s*[:=]\s*)([\"'])(?!\[REDACTED)([^\"']{{6,}})\2")
DOTENV = re.compile(rf"(?i)^(\s*(?:export\s+)?\w*{NAME}\w*=)(?!\[REDACTED)([^\s\"'()]{{6,}})\s*$")
PEM_BEGIN = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
PEM_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY-----")


class Redactor:
    """Masks one line at a time and remembers when it is inside a private key block."""

    def __init__(self) -> None:
        self.count = 0
        self._in_pem = False

    def start_block(self) -> None:
        """Call between hunks, so an unterminated key cannot blank out the rest of a diff."""
        self._in_pem = False

    def line(self, text: str) -> str:
        if self._in_pem:
            self._in_pem = not PEM_END.search(text)
            return "[REDACTED:private-key]"
        if PEM_BEGIN.search(text):
            self._in_pem = not PEM_END.search(text)
            self.count += 1
            return "[REDACTED:private-key]"
        for kind, pattern in TOKENS:
            text = self._sub(pattern, f"[REDACTED:{kind}]", text)
        text = self._sub(QUOTED, r"\1\2[REDACTED:credential]\2", text)
        return self._sub(DOTENV, r"\1[REDACTED:credential]", text)

    def _sub(self, pattern: re.Pattern, replacement: str, text: str) -> str:
        text, hits = pattern.subn(replacement, text)
        self.count += hits
        return text
