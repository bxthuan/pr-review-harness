"""Rules that engineers own, in policy.toml. The model never decides an outcome."""

import tomllib
from fnmatch import fnmatchcase
from pathlib import Path

from pydantic import Field, ValidationError

from .schema import RANK, Severity, Strict


class PolicyError(ValueError):
    """policy.toml is missing or wrong."""


class Models(Strict):
    """Per role, tried in order until one answers."""

    review: list[str] = Field(min_length=1)
    verify: list[str] = Field(min_length=1)


class Policy(Strict):
    sensitive_paths: list[str]
    needs_human_at: Severity
    challenge_at: Severity
    max_diff_chars: int
    guidance: list[str]
    models: Models

    def sensitive(self, path: str) -> bool:
        return any(fnmatchcase(path.lower(), p.lower()) for p in self.sensitive_paths)


def load(path: Path) -> Policy:
    try:
        return Policy(**tomllib.loads(path.read_text(encoding="utf-8")))
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise PolicyError(f"{path.name}: {error}") from error


def decide(policy: Policy, intake, items: list, dropped: list) -> tuple[str, list[str]]:
    """Return the outcome and why. There is deliberately no "approved" outcome."""
    reasons = []
    paths = [f.path for f in intake.files] + [s.path for s in intake.skipped]
    if hits := sorted({p for p in paths if policy.sensitive(p)}):
        reasons.append(f"touches sensitive paths: {', '.join(hits)}")
    if unseen := [s.path for s in intake.skipped if s.reason in ("too large", "binary")]:
        reasons.append(f"not reviewed: {', '.join(unseen)}")
    if not intake.files:
        reasons.append("no file in this diff was reviewed")
    serious = [i for i in items if RANK[i.finding.severity] >= RANK[policy.needs_human_at]]
    if serious:
        reasons.append(f"{len(serious)} finding(s) at {policy.needs_human_at} severity or above")
    if dropped and not items:
        reasons.append("every finding from the model failed the evidence check")
    if reasons:
        return "NEEDS_HUMAN", reasons
    return ("COMMENTS" if items else "NO_FINDINGS"), []
