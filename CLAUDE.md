# CLAUDE.md — gridfans

Guidance for AI assistants working in this repo. Read this before making changes.

## What this project is

An LLM agent that automates electricity-grid operation, built for the **E.ON
hackathon challenge**. When a single grid element fails (an **N-1 contingency** —
one line or transformer goes out) and that causes overloads, the agent proposes
corrective actions, validates each against a power-flow solver, and iterates
until the grid is safe — then explains what it did. An OPF optimizer serves as a
benchmark baseline.

## Project

Hackathon build (E.ON — grid operation agent). The team shares a **limited token
budget**. The agent is a reason-act loop: the LLM proposes a remedial action
(redispatch / switch / curtail), a local power-flow solver (pandapower) checks it,
repeat until the post-contingency grid is safe, then narrate. Optimize for working
results with minimal token waste.

## The single most important framing rule

**The agent does NOT compute power-flow physics. [pandapower](https://www.pandapower.org/) does.**

The agent is a **ReAct loop**, not a solver. It:
1. observes the current violations (which lines are overloaded, which voltages
   are out of band),
2. picks ONE action from a small **fixed menu**,
3. applies it to a **sandbox copy** of the grid,
4. asks pandapower "is it better or worse?",
5. repeats until safe, then explains its reasoning.

Never write code that has the LLM reason about electrical physics directly, or
that lets the model invent actions outside the fixed menu. Every action is
applied to a network and judged by the solver. If you find yourself asking the
model to estimate flows or voltages, stop — that's pandapower's job.

## Critical engineering conventions

- **Sandbox everything.** Never mutate the canonical network for a speculative
  action. Use `sandbox_copy(net)` (a deepcopy), mutate the copy, solve, then keep
  or discard. `src/grid/network.py` owns this.
- **Non-convergence = unsafe, not a crash.** When an outage islands the grid the
  solver fails to converge. `run_powerflow` catches that and returns a
  `non_convergence` violation instead of raising. Preserve this behavior.
- **Keep the network small.** Default is **IEEE 14-bus** (`case14`). Do NOT swap
  in large real-world networks — they won't converge reliably in a live demo.
- **The grid is deliberately calibrated.** `case14` ships massively under-loaded
  (base line loadings ~1.5%), so no single outage would ever overload anything —
  nothing for the agent to solve. `load_network()` calls
  `calibrate_thermal_limits()`, which re-rates each **line's** `max_i_ka` so the
  intact grid runs at ~60% loading, leaving headroom an outage can overrun. This
  yields 13 critical N-1 cases (overloads up to ~209%).
  - **Do NOT rescale transformer `sn_mva` to do the same.** A transformer's
    `sn_mva` also defines its impedance (via `vk_percent`), so changing it alters
    the physics and breaks convergence. Trafos stay at native ratings.
  - The **voltage band is wide (0.90–1.10)** on purpose: case14's native
    generator setpoints push some buses to ~1.09 pu even in the healthy base
    case, so a textbook 0.95–1.05 band would flag a perfectly fine grid.
- **Validate before accepting.** Every agent action must be re-solved and checked
  before it's kept. An action that removes one overload but creates a worse one
  is a regression.

## Repo status (what's real vs. stubbed)

- ✅ **`src/grid/`** — fully implemented and tested: `network.py` (load +
  calibrate + sandbox), `powerflow.py` (solve → violations), `contingency.py`
  (N-1 screen). This is the trustworthy foundation; the rest builds on it.
- ⛔ **stubs** (typed signatures + docstrings + TODOs, no logic yet):
  `src/actions/`, `src/agent/`, `src/baseline/opf.py`, `src/metrics/`,
  `src/viz/`, `app.py`.
- ✅ `demo_grid.py` — runnable end-to-end proof of the foundation.
- ✅ `tests/test_powerflow.py` — covers the grid layer.

**Suggested build order:** `actions/` → `agent/` → `baseline/opf.py` →
`metrics/` → `viz/` + `app.py`.

## How to run

```bash
pip install -r requirements.txt
python demo_grid.py          # foundation demo — no API key needed
pytest tests/ -v             # grid-layer tests
streamlit run app.py         # demo UI (stub for now)
```

## LLM / API notes

- The agent uses the **Anthropic API** (`anthropic` package). Default model id in
  the stubs is `claude-opus-4-8`. When touching anything that names a Claude
  model, picks a model, or sets pricing/limits, verify against current Anthropic
  docs rather than guessing.
- The API key lives in `.env` as `ANTHROPIC_API_KEY` (gitignored). Only the grid
  foundation runs without it; the agent needs it.
- Agent actions should be exposed as Anthropic **tool-use** definitions
  (`src/agent/tools.py`) mapping 1:1 to the fixed action menu.

## How to work in this repo

### Edit surgically
- Change only the specific function or lines needed — never regenerate a whole file
  to alter a few lines. A large rewrite to fix a handful of lines is the quiet
  budget-killer.
- When practical, return a diff or just the single changed function, not the
  unchanged code.

### Don't touch working code
- Once something works, leave it alone. No "cleanup," refactor, or "improvement" of
  working code unless explicitly asked — that spends tokens to risk breaking what
  was already fine.
- Treat committed code as frozen unless the user says otherwise.

### Diagnose before rewriting
- The likely bugs here are power-flow non-convergence and infeasible OPF. Read the
  exact solver error and the relevant snippet and identify the cause BEFORE
  producing new code. Don't guess-and-regenerate; guessing is what drains the budget.
- If the failing file or function isn't in context, ask for that specific piece, not
  the whole repo.

### Keep files small and modular
- Favor small, single-purpose files (solver wrapper, action tools, agent loop,
  baseline) so the user can share just the relevant one instead of forcing large
  context every turn.

## Context hygiene (reminder to the user)
Every turn re-reads the full conversation, so a long thread costs more with each
message. **Before starting a task, the user should ask: does this task actually need
the prior context, or can it be cleared?**
- At the start of a clearly new task (a different module, an unrelated bug),
  proactively remind the user they can run `/clear` if the previous context isn't
  needed for what's next.
- Keep roughly one session per module — don't carry solver-debugging history into UI
  work.
- If the current task is self-contained, clearing context first makes the session
  cheaper and sharper.

## Agent-loop token rules (build-specific — most important)

### Lean on the solver, not the model
- The power-flow solver and the contingency screen are local compute and cost ZERO
  tokens. Use code/solver for anything deterministic. Call the LLM only to DECIDE the
  next action — never to do arithmetic, checks, or comparisons the solver already does.

### Cap the loop
- The reason-act loop MUST have a hard iteration limit (e.g. max 5–8 solver-checks per
  contingency). An uncapped loop can spin and call the model indefinitely — the single
  biggest token risk here.

### Screen contingencies offline, no LLM
- The N-1 screen (which outages cause overloads) is deterministic solver work. Run it
  offline, store the dangerous cases. Do not spend LLM tokens finding them.

### Keep observations and tool results compact
- Feed the model only the overloaded elements, generator headroom, and available
  switch/redispatch options — not the full network state. Smaller observation = fewer
  tokens per loop step.
- After a solver run, return only what changed and whether it's safe, not a full dump.

### Prompt caching is mandatory for the loop
- The system prompt, grid description, and action-tool definitions repeat on every
  iteration and every contingency. Use prompt caching so this static context isn't
  re-billed each step. Across many loop steps this is the largest single saving.

### Pre-record the demo trace
- Run the agent on the demo contingencies offline and save the action sequences +
  narration. The live demo replays a known-good trace at zero runtime token cost and no
  rate-limit risk. Keep a live run only as an optional extra, with the recorded trace as
  the guaranteed fallback.

### The baseline is free
- The optimization baseline (security-constrained OPF / redispatch LP) uses no LLM
  tokens. Run it as often as needed for the benchmark.

## Model selection (operator note)
- Use a cheap/fast model for boilerplate, config, and trivial fixes; reserve the strong
  model for architecture decisions and hard bugs. Don't burn premium tokens on CSS or
  glue code.

## Housekeeping

- **Never commit `.env`** or secrets. `.gitignore` already excludes it.
- Work currently lands directly on `main` (solo hackathon repo). Switch to
  feature branches + PRs if the team grows.
- Keep changes to the grid foundation conservative and re-run `pytest` — the
  whole project trusts that layer to be correct.
- This is a separate git repo nested inside the parent `hackathon` repo; operate
  only within `gridfans/`.
