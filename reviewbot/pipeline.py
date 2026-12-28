"""The whole review, top to bottom. Read run() first.

The model proposes findings; code checks them and sets the outcome; a person
decides what is posted (see gate.py).
"""

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import checks, policy
from .diff import parse
from .intake import Intake, prepare
from .llm import Client, LLMError, Reply, Request, ask, diff_id
from .progress import Progress
from .schema import RANK, Finding, Review, Verification

ROOT = Path(__file__).parent.parent
PROMPTS = {name: ROOT / "prompts" / f"{name}.md" for name in ("review", "verify")}


@dataclass
class Item:
    """A finding that passed the evidence check, plus what happened to it since."""

    id: str
    finding: Finding
    source: str  # "model" or "rule"
    challenge: str = ""  # "", "upheld", "disputed" or "unchecked"
    challenge_reason: str = ""
    decision: str = ""  # "", "accepted", "edited" or "rejected"


@dataclass
class Dropped:
    finding: Finding
    problem: str


@dataclass
class State:
    intake: Intake
    diff_id: str
    items: list[Item] = field(default_factory=list)
    dropped: list[Dropped] = field(default_factory=list)
    replies: list[Reply] = field(default_factory=list)
    outcome: str = ""
    reasons: list[str] = field(default_factory=list)


def run(
    diff_text: str, client: Client, rules: policy.Policy, progress: Progress | None = None
) -> State:
    """Raises DiffError or LLMError if the diff could not be reviewed."""
    progress = progress or Progress()
    with progress.step("Reading diff, masking secrets") as step:
        intake = prepare(parse(diff_text), rules.max_diff_chars)
        step.result = f"{len(intake.files)} file(s), {intake.redactions} secret(s) masked"
    state = State(intake, diff_id(intake.text))
    try:
        propose(state, client, rules, progress)
    except LLMError as error:
        error.replies = state.replies  # a failed review can still have cost money
        raise
    challenge(state, client, rules, progress)
    with progress.step("Applying policy.toml") as step:
        state.outcome, state.reasons = policy.decide(rules, intake, state.items, state.dropped)
        step.result = state.outcome
    return state


def propose(state: State, client: Client, rules: policy.Policy, progress: Progress) -> None:
    """Collect findings, keeping only those whose evidence is really in the diff."""
    proposed = [("rule", finding) for finding in checks.secret_findings(state.intake)]
    with progress.step("AI is looking for defects") as step:
        step.result = "nothing to send"
        if state.intake.files:
            request = _request("review", state, Review, rules.guidance)
            review = ask(client, request, Review, state.replies)
            proposed += [("model", finding) for finding in review.findings]
            step.result = f"{len(review.findings)} from {_last_call(state)}"

    kept = []
    with progress.step("Checking quoted code is real") as step:
        for source, finding in proposed:
            problem = source == "model" and checks.evidence_problem(finding, state.intake.files)
            if problem:
                state.dropped.append(Dropped(finding, problem))
            else:
                kept.append((source, finding))
        step.result = f"{len(kept)} kept, {len(state.dropped)} dropped"
    kept.sort(key=lambda x: (-RANK[x[1].severity], x[1].path, x[1].line))
    state.items = [Item(f"F{n}", finding, source) for n, (source, finding) in enumerate(kept, 1)]


def challenge(state: State, client: Client, rules: policy.Policy, progress: Progress) -> None:
    """Ask a second time, to refute. A refuted finding is labelled, never deleted."""
    threshold = RANK[rules.challenge_at]
    targets = [
        i for i in state.items if i.source == "model" and RANK[i.finding.severity] >= threshold
    ]
    with progress.step("Second AI objects") as step:
        if not targets:
            step.result = "nothing to challenge"
            return
        _collect_verdicts(state, client, targets)
        counts = Counter(item.challenge for item in targets)
        step.result = ", ".join(f"{n} {name}" for name, n in counts.items())
        if "unchecked" not in counts:
            step.result += f" by {_last_call(state)}"
    state.items.sort(key=lambda i: i.challenge == "disputed")  # stable: disputed ones go last


def _collect_verdicts(state: State, client: Client, targets: list[Item]) -> None:
    claims = "\n".join(
        f"[{i.id}] {i.finding.path}:{i.finding.line} {i.finding.quote!r}: {i.finding.reason}"
        for i in targets
    )
    request = _request("verify", state, Verification, [], f"\n\nFINDINGS\n{claims}")
    try:
        verdicts = {v.id: v for v in ask(client, request, Verification, state.replies).verdicts}
    except LLMError as error:  # losing the second opinion must not lose the finding
        for item in targets:
            item.challenge, item.challenge_reason = "unchecked", str(error)
        return
    for item in targets:
        verdict = verdicts.get(item.id)
        if verdict is None:
            item.challenge, item.challenge_reason = "unchecked", "no verdict returned"
        else:
            item.challenge = "upheld" if verdict.holds else "disputed"
            item.challenge_reason = verdict.reason


def _last_call(state: State) -> str:
    reply = state.replies[-1]
    return reply.model.split("/")[-1] + (f", ${reply.cost:.4f}" if reply.cost is not None else "")


def prompt_version() -> str:
    text = "".join(path.read_text(encoding="utf-8") for path in PROMPTS.values())
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def _request(role: str, state: State, schema, guidance: list[str], extra: str = "") -> Request:
    system = PROMPTS[role].read_text(encoding="utf-8")
    if guidance:
        system += "\nTeam guidance:\n" + "\n".join(f"- {rule}" for rule in guidance) + "\n"
    # The id makes the closing tag hard to forge from inside the diff.
    tag = f"diff-{state.diff_id}"
    user = f"<{tag}>\n{state.intake.text}\n</{tag}>{extra}"
    return Request(role, state.intake.text, system, user, schema)
