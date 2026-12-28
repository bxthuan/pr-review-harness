# From one agent to a platform

**A proposal. Nothing on this page is built yet.** Product facts were checked against the official docs in December 2026; links are at the end.

This repo hardens one agent. The next agents (security review, test planning, grooming) will need the same things: guardrails, memory, tracing, evals and a person in charge. Building those once is the platform.

**The idea in one line: an agent earns autonomy with evidence, and loses it the same way.**

```mermaid
flowchart TB
    P[People: direct, approve, set policy]
    subgraph Catalogue
        A1[PR review] ~~~ A2[Security review] ~~~ A3[Test planning] ~~~ A4[Grooming]
    end
    subgraph Harness[Shared harness]
        H1[Policy and<br>permissions] ~~~ H2[Evidence<br>checks] ~~~ H3[Skills and<br>add-ons] ~~~ H4[Long-term<br>memory] ~~~ H5[Budgets and<br>kill switch]
    end
    R[Agent runtime: deepagents or Claude Agent SDK]
    T[Traces, evals, replay]
    P --> Catalogue --> Harness --> R
    R --> T
    T -->|evidence| P
```

## Buy the loop, own the trust

A runtime already solves the agent loop, context management, subagents and tool calls. I would not write those again. What no runtime can supply is what RightShip considers proof, risk and permission. That part stays in our code.

| | Claude Agent SDK | deepagents (LangChain) |
|---|---|---|
| Strong at | The Claude Code toolset: reading, editing and running code | Choice of model vendor; pause and resume through LangGraph |
| Skills and add-ons | Skills, plugins, MCP, subagents | Skills, MCP, subagents, middleware |
| Guardrails | Hooks and permission rules before each tool call | `interrupt_on` per tool, permissions, sandbox backends |
| Memory | `CLAUDE.md` files and auto memory; we store them durably | Memory files on a pluggable store, shared across threads |
| Tracing | OpenTelemetry export built in | LangSmith |
| Watch out for | Built around Claude models, so a second vendor needs separate code | More layers to understand and upgrade |

**My starting choice is deepagents**, because the second opinion must come from another vendor, and a review may wait hours for a person. For agents that mostly write and run code, I would expect the Claude Agent SDK to fit better. I would settle it by measurement: port this reviewer to both, run the same evals, and compare defects found, cost and time. The harness sits behind a small interface, as `Client` does here, so the choice can be reversed.

## What the platform provides

| Part | What it does | Already in this repo |
|---|---|---|
| **Agent manifest** | One file per agent: owner, purpose, tools, models, budget, trust level | `policy.toml` |
| **Skills** | Team knowledge as versioned folders, such as "how we handle money", loaded only when relevant | `guidance`, `prompts/` |
| **Add-ons** | MCP connections to GitHub, issue tracker, CI and scanners; read-only by default | None |
| **Long-term memory** | Lessons that survive between runs | None |
| **Guardrails** | Masking, evidence checks, approval before any write, sandboxed execution | Masking, evidence, human gate |
| **Tracing** | One trace per run: each model call, tool call, cost and human decision | `runs/runs.jsonl` |
| **Evals** | A quality bar for each agent, run on every change to a prompt, model or skill | `evals/` |
| **Budgets and kill switch** | A spending cap per run and per team; one switch stops an agent everywhere | Cost per run |

## Five ideas that make it more than plumbing

**1. A trust ladder.** Every agent starts at the bottom. Moving up needs eval results and an acceptance rate, plus a named person who signs. Falling below the bar moves it down automatically.

| Level | The agent may | Example |
|---|---|---|
| 0 Shadow | Run silently; people compare | A new security reviewer |
| 1 Suggest | Draft; a person posts | **This repo today** |
| 2 Act with approval | Prepare the change; a person approves each write | Open a fix PR |
| 3 Act within limits | Act alone on low-risk work, with sampled audits | Comment on documentation PRs |

Sensitive paths such as `billing/` stay at level 1 whatever the score.

**2. Memory that is reviewed like code.** An agent that writes its own memory can learn a mistake, or be taught one by a malicious diff. So agents only *propose* a lesson, linked to the run it came from. A person approves it in a pull request, and it expires unless it keeps proving useful.

**3. Every rejection becomes a test.** When an engineer rejects a finding, the diff and the reason become a candidate eval case. The people using the platform improve it by doing their normal work.

**4. Drills for the people too.** Now and then, plant a known defect in a test PR. If the agent misses it, the evals have a gap. If the agent flags it and a person dismisses it, we are approving on autopilot. A human gate is only worth something while the human is awake.

**5. Replay any decision.** Store the input, prompt, model, skill and memory versions of each run. That answers "why did it say that in March?", and lets us try a new model on last month's real work before switching. Outputs vary between runs, so replay means recorded answers for audit and fresh runs for comparison.

## How I would get there

| Step | Deliver | Go on only if |
|---|---|---|
| 1 | This reviewer in shadow mode on real PRs, with traces | Engineers accept most of its findings |
| 2 | The same reviewer on both runtimes | One matches today's evals at an acceptable cost |
| 3 | A second agent, security review; extract what the two really share | The second agent reuses the harness without forking it |
| 4 | Reviewed memory, skills library, trust ladder | Rejections fall over time |
| 5 | Self-service: a team adds an agent with a manifest, a skill and evals | A team does it without our help |

The order matters. The shared layer is extracted from two working agents, not designed before them.

**What would show it works:** share of findings accepted, defects that escaped to production, engineer minutes per PR, and cost per accepted finding. Not the number of agents, and not the number of comments.

## Risks I would watch

- **More context is more attack surface.** Tools and memory give a prompt injection more to reach. Read-only defaults, sandboxes with no secrets inside, and approval on writes come before new add-ons.
- **Traces hold source code.** They need masking, access control and a retention limit.
- **Standards are still moving.** The OpenTelemetry conventions for agents are marked "Development", so I would keep our own field names and map them at the edge.
- **A platform can arrive too early.** If step 3 shows the two agents share little, the right answer is two good agents and no platform.

## Sources

- Claude Agent SDK: [overview](https://code.claude.com/docs/en/agent-sdk/overview), [hooks](https://code.claude.com/docs/en/agent-sdk/hooks), [observability](https://code.claude.com/docs/en/agent-sdk/observability), [hosting](https://code.claude.com/docs/en/agent-sdk/hosting)
- deepagents: [overview](https://docs.langchain.com/oss/python/deepagents/overview), [skills](https://docs.langchain.com/oss/python/deepagents/skills), [memory](https://docs.langchain.com/oss/python/deepagents/memory), [human in the loop](https://docs.langchain.com/oss/python/deepagents/human-in-the-loop), [sandboxes](https://docs.langchain.com/oss/python/deepagents/sandboxes)
- OpenTelemetry: [agent spans](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-agent-spans/)
