"""Turn the state of a run into a comment, JSON, or a line in the run log."""

import dataclasses
import getpass
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from .pipeline import Item, State, prompt_version

CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
LABELS = {
    "disputed": "Disputed by the second check",
    "unchecked": "Second check did not run",
    "upheld": "Upheld by the second check",
}


def clean(text: str) -> str:
    """Drop control characters: diff and model text must not drive the terminal."""
    return CONTROL.sub("", text)


def describe(item: Item) -> str:
    f = item.finding
    fence = "`" * max(3, 1 + max((len(run) for run in re.findall("`+", f.quote)), default=0))
    rows = [
        f"**{f.severity.upper()} {f.category}** `{f.path}:{f.line}` ({item.id}, by {item.source})",
        f"{fence}\n{f.quote.strip()}\n{fence}",
        f.reason,
        f"Suggestion: {f.suggestion}",
    ]
    if item.challenge:
        rows.append(f"_{LABELS[item.challenge]}: {item.challenge_reason}_")
    return clean("\n".join(rows))


def markdown(state: State, mode: str, interactive: bool) -> str:
    items = state.items
    if interactive:
        items = [i for i in items if i.decision in ("accepted", "edited")]
    out = []
    if mode == "replay":
        out.append("> REPLAY: recorded answers, no model was called.\n")
    out.append(f"## Review: {state.outcome}")
    out += [f"- {reason}" for reason in state.reasons]
    if interactive:
        undecided = sum(not i.decision for i in state.items)
        out.append(f"- a person kept {len(items)} of {len(state.items)} finding(s)")
        if undecided:
            out.append(f"- {undecided} finding(s) left undecided and not shown")
    out += [f"\n{describe(item)}" for item in items]
    if not state.items:
        out.append("\nNo findings. This is not an approval.")

    out.append("\n---")
    for skipped in state.intake.skipped:
        out.append(f"- Not included: `{skipped.path}` ({skipped.reason})")
    if state.dropped:
        out.append(f"- Dropped {len(state.dropped)} finding(s) whose evidence is not in the diff")
    if state.intake.redactions:
        out.append(f"- Masked {state.intake.redactions} secret(s) before calling the model")
    out += [f"- Warning: {warning}" for warning in state.intake.warnings]
    models = ", ".join(dict.fromkeys(r.model for r in state.replies)) or "none"
    out.append(f"- Model: {models}; diff {state.diff_id}; prompts {prompt_version()}")
    return clean("\n".join(out))


def record(state: State, mode: str) -> dict:
    """Everything needed to audit a run, or to turn it into an eval case later."""
    costs = [r.cost for r in state.replies]
    return {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "mode": mode,
        "diff_id": state.diff_id,
        "prompt_version": prompt_version(),
        "models": [r.model for r in state.replies],
        "cost_usd": sum(costs) if costs and None not in costs else None,
        "outcome": state.outcome,
        "reasons": state.reasons,
        "findings": [
            {**dataclasses.asdict(i), "finding": i.finding.model_dump()} for i in state.items
        ],
        "dropped": [
            {"problem": d.problem, "finding": d.finding.model_dump()} for d in state.dropped
        ],
        "skipped": [dataclasses.asdict(s) for s in state.intake.skipped],
        "redactions": state.intake.redactions,
        "warnings": state.intake.warnings,
    }


def append_log(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as log:
        log.write(json.dumps({**entry, "user": getpass.getuser()}, ensure_ascii=False) + "\n")
