# PR review harness

`review_bot.py` used to send a diff to a model and print whatever came back. This repo keeps that command and puts a harness around the model: **the model proposes, code verifies, a person decides.**

- [Quick start](#quick-start) · [Workflow](#workflow) · [Commands](#commands) · [Live models](#live-models-with-openrouter) · [Configuration](#configuration) · [Tests and evals](#tests-and-evals)
- The written note: [what I built and why](#what-i-built-and-why) · [deterministic or AI](#deterministic-or-ai-and-why) · [what I measured](#what-i-measured) · [what I would do next](#what-i-would-do-next)

## Quick start

Python 3.11 or later. No API key is needed: the two sample diffs replay recorded answers.

```
git clone https://github.com/bxthuan/pr-review-harness.git
cd pr-review-harness
pip install -e ".[dev]"
python review_bot.py sample_diff.txt --color
```

## Workflow

```mermaid
flowchart LR
    A[Diff] --> B[Read and<br>mask secrets]
    B --> C([AI 1<br>finds defects])
    C --> D[Check the<br>quoted code]
    D --> E([AI 2<br>tries to refute])
    E --> F[Apply<br>policy.toml]
    F --> G{{Person<br>decides}}
    G --> H[Comment<br>and log]
```

| Step | Done by | What happens |
|---|---|---|
| 1. Read | Code | Numbers every line. Both hunk headers in `sample_diff.txt` state wrong line counts, so it counts real lines and warns. Secrets are masked and skipped files are named. |
| 2. Find | AI 1 | Returns findings in a fixed schema. Bad output is sent back once, then the run fails. |
| 3. Verify | Code | The quoted code must exist at the quoted line. If not, the finding is dropped and counted. |
| 4. Challenge | AI 2 | A model from another vendor tries to refute each finding. If it disagrees, the finding is labelled and moved last, not hidden. |
| 5. Decide | Code | `policy.toml` sets the outcome: `NO_FINDINGS`, `COMMENTS` or `NEEDS_HUMAN`. There is no "approved". |
| 6. Review | Person | With `--interactive`: accept, reject or edit each finding. Only accepted ones reach the comment. |

If anything fails, the output says `NOT_REVIEWED` and the exit code is 3. A failure never looks like a clean review.

The code follows the same order: start at `run()` in [`reviewbot/pipeline.py`](reviewbot/pipeline.py).

## Commands

| Command | What it does |
|---|---|
| `python review_bot.py my.diff` | Print a draft comment in Markdown |
| `... --color` | Format it for reading in a terminal |
| `... --interactive` | Decide on each finding: `a` accept, `r` reject, `e` edit, `q` quit |
| `... --replay` | Use recorded answers even if a key is set (sample diffs only, free) |
| `... --format json` | Output for other programs |
| `... --policy other.toml` | Use another policy file |
| `python -m reviewbot inspect my.diff` | Show exactly what a model would see, without calling one |

To review your own changes: `git diff main > my.diff`. This needs a key, because only the sample diffs are recorded.

Every run adds a line to `runs/runs.jsonl` with the models, cost, findings and decisions.

## Live models with OpenRouter

One [OpenRouter](https://openrouter.ai) key gives access to models from many vendors.

1. Sign in and add credit at [openrouter.ai/settings/credits](https://openrouter.ai/settings/credits).
2. Create a key at [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys). Set a credit limit on it, and copy it straight away: it is shown only once.
3. Copy `.env-sample` to `.env` and paste the key:

   ```
   OPENROUTER_API_KEY=sk-or-...
   ```

`.env` is git-ignored. **Once it holds a key, every run without `--replay` calls real models and costs money.** The sample diff costs about $0.017 and takes about 12 seconds; larger diffs cost more. The comment ends with the actual cost.

Requests only go to providers that enforce the schema and do not collect the data sent. An error 402 means the account is out of credit, or that running calls have reserved what is left.

## Configuration

Engineers direct the reviewer in [`policy.toml`](policy.toml), without touching code:

| Setting | Meaning |
|---|---|
| `sensitive_paths` | Files that always need a person, such as `billing/*` |
| `needs_human_at` | Findings at or above this severity need a person |
| `challenge_at` | Findings at or above this severity go to AI 2. `low` means all |
| `max_diff_chars` | Size limit. Files that do not fit are named as not reviewed |
| `guidance` | Team rules added to the prompt |
| `[models]` | Models for `review` (AI 1) and `verify` (AI 2), with fallbacks in order |

Models are here and not in `.env` because changing one changes review quality, so it belongs in a reviewed commit. The prompts are in [`prompts/`](prompts).

## Tests and evals

```
python -m pytest        # offline and free; tests cannot reach the network
ruff check .
```

Tests show that the harness works. Evals measure how well the models review, on five diffs with known defects. They need a key and cost about $0.05 per round:

```
python evals/run.py                                                   # models from policy.toml
python evals/run.py --case clean --repeat 3                           # one case, three times
python evals/run.py --review openai/gpt-6-luna                        # try another model
```

To add a case, put a diff in `evals/cases/` and describe its defects in [`evals/cases.toml`](evals/cases.toml).

---

## What I built and why

I chose to harden it. The brief says the script is quietly relied on, so the risk is already in production, and replacing it would leave that risk in place. The need behind it, not reading every line of every PR, is real. The single shot was the wrong shape, though: nobody checked the answer and nobody owned the decision. The script had also stopped working: with `openai` 3.76.1 it exits with `APIRemovedInV1`.

## Deterministic or AI, and why

- **AI** does what needs judgement: spotting defects, and trying to refute them.
- **Code** does what a rule can settle: parsing, masking, schema, evidence, outcome, retries. These must give the same answer every time.
- **People** do what has consequences: which findings are posted, and the policy itself.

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

Two limits to know about:

- Secret masking is a safety net, not a guarantee. In `samples/secrets_diff.txt` it catches four of five planted secrets. I left the miss in rather than add a rule to hide it.
- The recordings are written by hand. Replay shows that the harness works, not that a model reviews well.

## As one entry in an agent catalogue

Intake, model client, evidence check, policy, human gate and run log know little about code review. The prompts, schema, policy and evals are what make this agent a reviewer. A security-review agent would bring its own four and reuse the rest. I did not build a framework for that: one agent is not enough to know the right abstraction.

## What I would do next

1. Track which findings people accept, and turn rejected ones into eval cases. The log already holds the data.
2. Give the model read access to callers and tests. A diff alone cannot settle questions such as "who else calls `total()`?".
3. Post accepted findings to the PR from CI, resuming when a person answers hours later. That is when a workflow engine such as LangGraph earns its place.
4. Replace the masking patterns with a dedicated scanner such as gitleaks.

**Further out: a platform for the whole catalogue.** Run agents on an existing runtime (deepagents or the Claude Agent SDK) and own the layer above it: skills, add-ons, reviewed long-term memory, tracing, evals and a trust ladder on which agents earn autonomy with evidence. The proposal, including when *not* to build it, is in [docs/PLATFORM.md](docs/PLATFORM.md).

---

Built with AI assistance (Claude Code). The direction, scope and trade-offs are mine.
