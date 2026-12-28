"""Turn the state of a run into a comment, JSON, or a line in the run log."""

import dataclasses
import getpass
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from .llm import Reply
from .pipeline import Item, State, prompt_version
from .style import Markdown

CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
MARKDOWN = Markdown()
SECOND_OPINION = {
    "upheld": "Agrees.",
    "disputed": "Disagrees, check this one yourself.",
    "unchecked": "Not available:",
}


def clean(text: str) -> str:
    """Drop control characters: diff and model text must not drive the terminal."""
    return CONTROL.sub("", text)


def describe(item: Item, style: Markdown = MARKDOWN) -> str:
    f = item.finding
    note = "found by code, not AI" if item.source == "rule" else ""
    rows = [
        style.title(f.severity, f.category, clean(f"{f.path}:{f.line}"), note),
        style.code(clean(f.quote.strip())),
        "",
        style.field("Problem", clean(f.reason)),
        style.field("Suggestion", clean(f.suggestion)),
    ]
    if item.challenge:
        text = clean(f"{SECOND_OPINION[item.challenge]} {item.challenge_reason}")
        rows.append(style.field("Second opinion", text, item.challenge))
    return "\n".join(rows)


def comment(state: State, mode: str, interactive: bool, style: Markdown = MARKDOWN) -> str:
    items = state.items
    if interactive:
        items = [i for i in items if i.decision in ("accepted", "edited")]
    out = []
    if mode == "replay":
        out.append(style.banner("REPLAY: recorded answers, no model was called."))
    out.append(style.outcome(state.outcome))
    out += [clean(f"- {reason}") for reason in state.reasons]
    if interactive:
        undecided = sum(not i.decision for i in state.items)
        out.append(f"- a person kept {len(items)} of {len(state.items)} finding(s)")
        if undecided:
            out.append(f"- {undecided} finding(s) left undecided and not shown")
    out += [f"\n{describe(item, style)}" for item in items]
    if not state.items:
        out.append("\nNo findings. This is not an approval.")

    out.append(style.rule())
    for skipped in state.intake.skipped:
        out.append(style.warning(clean(f"Not included: `{skipped.path}` ({skipped.reason})")))
    if state.dropped:
        text = f"Dropped {len(state.dropped)} finding(s) whose evidence is not in the diff"
        out.append(style.warning(text))
    if state.intake.redactions:
        text = f"Masked {state.intake.redactions} secret(s) before calling the model"
        out.append(style.warning(text))
    out += [style.warning(clean(f"Warning: {warning}")) for warning in state.intake.warnings]
    models = ", ".join(dict.fromkeys(r.model for r in state.replies)) or "none"
    text = f"Model: {models}; diff {state.diff_id}; prompts {prompt_version()}"
    if mode != "replay":
        cost = calls(state.replies)["cost_usd"]
        text += f"; cost {'unknown' if cost is None else f'${cost:.4f}'}"
        text += f"; {sum(r.seconds for r in state.replies):.0f}s"
    out.append(style.detail(clean(text)))
    return "\n".join(out)


def calls(replies: list[Reply]) -> dict:
    """The total is None if any cost is unknown: a partial sum would look like the total."""
    costs = [reply.cost for reply in replies]
    return {
        "calls": [dataclasses.asdict(reply) for reply in replies],
        "cost_usd": None if None in costs else sum(costs),
    }


def record(state: State, mode: str) -> dict:
    """Everything needed to audit a run, or to turn it into an eval case later."""
    return {
        "time": _now(),
        "mode": mode,
        "diff_id": state.diff_id,
        "prompt_version": prompt_version(),
        **calls(state.replies),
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


def record_failure(reason: str, mode: str, replies: list[Reply]) -> dict:
    return {
        "time": _now(),
        "mode": mode,
        "outcome": "NOT_REVIEWED",
        "reasons": [reason],
        **calls(replies),
    }


def append_log(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as log:
        log.write(json.dumps({**entry, "user": getpass.getuser()}, ensure_ascii=False) + "\n")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
