"""The contract for model output. Anything that does not fit is refused, not repaired."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["low", "medium", "high"]
RANK = {"low": 0, "medium": 1, "high": 2}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Finding(Strict):
    path: str
    line: int = Field(description="Line number exactly as shown in the diff")
    quote: str = Field(description="Code copied verbatim from that line, without the number or +/-")
    severity: Severity
    category: Literal["bug", "security", "risk", "question"]
    reason: str = Field(description="What goes wrong, and when")
    suggestion: str


class Review(Strict):
    findings: list[Finding]


class Verdict(Strict):
    id: str
    holds: bool = Field(description="False only if the diff itself shows the finding is wrong")
    reason: str


class Verification(Strict):
    verdicts: list[Verdict]
