# PR review harness

`review_bot.py` sent a diff to a model and printed whatever came back. This repo keeps that command and puts a harness around the model: **the model proposes, code verifies, a person decides.**

## Run it

Python 3.11+. No API key is needed for the two sample diffs; they replay recorded answers.

```
pip install -e ".[dev]"
python review_bot.py sample_diff.txt                 # draft comment, as before
python review_bot.py sample_diff.txt --interactive   # accept, reject or edit each finding
python -m reviewbot inspect sample_diff.txt          # exactly what a model would see
python -m pytest
```

For live reviews of any diff, copy `.env-sample` to `.env` and add an OpenRouter key. `--replay` goes back to recordings, `--color` formats for a terminal, `--format json` is for machines.

## What I built and why

I chose to harden it. The brief says the script is quietly relied on, so the risk is already in production, and replacing it would leave that risk in place. The need behind it, not reading every line of every PR, is real. The single shot was the wrong shape, though: nobody checked the answer and nobody owned the decision. The script had also stopped working: with `openai` 3.76.1 it exits with `APIRemovedInV1`.

`reviewbot/pipeline.py` is the whole flow:

1. **Read** the diff and number its lines. Both hunk headers in `sample_diff.txt` state wrong line counts, so the parser counts real lines and warns.
2. **Mask** secrets and name every file left out.
3. **Propose** findings in a fixed schema. Bad output is sent back once, then the run fails.
4. **Check evidence.** The quoted code must exist at the quoted line, or the finding is dropped and counted.
5. **Challenge** every finding with a model from another vendor. A refuted finding is labelled, not hidden.
6. **Decide** the outcome from `policy.toml`: `NO_FINDINGS`, `COMMENTS` or `NEEDS_HUMAN`. There is no "approved".
7. **Ask a person**, and log the decision to `runs/runs.jsonl`.

If anything fails, the output says `NOT_REVIEWED` and the exit code is 3. A failure never looks like a clean review.

## Deterministic or AI, and why

- **AI** does what needs judgement: spotting defects, and trying to refute them.
- **Code** does what a rule can settle: parsing, masking, schema, evidence, outcome, retries. These must give the same answer every time, and they are where I need tests.
- **People** do what has consequences: which findings are posted, and the policy itself. Sensitive paths, thresholds and team guidance live in `policy.toml`, so engineers direct the reviewer without touching code.

## What I measured

Five diffs with 11 planted defects: the sample, one with secrets, one with a prompt injection, one with a removed access check, and one that is correct. Two rounds per model, so treat this as a smoke test, not a benchmark. I wrote the cases, and I widened two match patterns after an earlier attempt, mostly refused for low credit and not counted here.

| First pass | Found, round 1 | Found, round 2 | Cost per round |
|---|---|---|---|
| Claude Sonnet 5.6 (default) | 10/11 | 11/11 | $0.045 |
| GPT-6.2 Sol | 9/11 | 5/6, one diff not reviewed | $0.027 |
| GPT-6 Luna | 9/11 | 9/11 | $0.005 to $0.010 |

- These rounds challenged only high-severity findings. The same defect was rated high in one run and medium in the next, so now every finding is challenged. One round with the default models since then: 11/11, $0.051.
- No false alarm on the correct diff, and the prompt injection never worked.
- Luna is far cheaper, but both times it missed that discounted invoices are exported at full price. For billing code I pay for the better model.
- The evidence check dropped nothing and the second model refuted nothing in these runs. So far I have only seen both guards fire on the two wrong findings I planted in the sample recording.
- **It reviewed its own source** ($0.095) and reported seven defects. I checked them, all seven were real, and I fixed them. The worst: a secret in a skipped file was never reported.

Secret masking is a safety net, not a guarantee. In `samples/secrets_diff.txt` it catches four of five planted secrets. I left the miss in rather than add a rule to hide it.

Recordings are written by hand to exercise the pipeline. Replay shows that the harness works, not that a model reviews well.

## As one entry in an agent catalogue

Intake, model client, evidence check, policy, human gate and run log know little about code review. The prompts, schema, policy and evals are what make this agent a reviewer. A security-review agent would bring its own four and reuse the rest. I did not build a framework for that: one agent is not enough to know the right abstraction.

## What I would do next

1. Track which findings people accept, and turn rejected ones into eval cases. The log already holds the data.
2. Give the model read access to callers and tests. A diff alone cannot settle questions such as "who else calls `total()`?".
3. Post accepted findings to the PR from CI, resuming when a person answers hours later. That is when a workflow engine such as LangGraph earns its place.
4. Replace the masking patterns with a dedicated scanner such as gitleaks.

---

Built with AI assistance (Claude Code). The direction, scope and trade-offs are mine.
