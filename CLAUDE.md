# CLAUDE.md — gridfans

Guidance for AI assistants in this repo. Read before making changes.

This is a separate git repo nested inside the parent `hackathon` repo — operate only within `gridfans/`.

## What this is

An LLM agent for the **E.ON hackathon challenge**. On an **N-1 contingency** (one line or transformer goes out) that causes overloads, the agent proposes corrective actions, validates each against a power-flow solver, and iterates until the grid is safe — then explains what it did. An OPF optimizer is the benchmark baseline. The team shares a **limited token budget**; optimize for working results with minimal token waste.

## The single most important framing rule

**The agent does NOT compute power-flow physics. [pandapower](https://www.pandapower.org/) does.** The agent is a **ReAct loop**, not a solver:

1. observe current violations (overloaded lines, out-of-band voltages),
2. pick ONE action from a small **fixed menu**,
3. apply it to a **sandbox copy** of the grid,
4. ask pandapower "better or worse?",
5. repeat until safe, then explain.

Never have the LLM reason about electrical physics directly or invent actions outside the fixed menu. The solver and the N-1 screen are local compute and cost ZERO tokens — call the LLM only to DECIDE the next action, never to estimate flows/voltages or do checks the solver already does. If you're asking the model to estimate a flow, stop — that's pandapower's job.

## Critical engineering conventions

- **Sandbox everything.** Never mutate the canonical network for a speculative action. Use `sandbox_copy(net)` (deepcopy), mutate the copy, solve, keep or discard. `src/grid/network.py` owns this.
- **Non-convergence = unsafe, not a crash.** When an outage islands the grid the solver fails to converge. `run_powerflow` catches that and returns a `non_convergence` violation instead of raising. Preserve this.
- **Keep the network small.** Default is **IEEE 14-bus** (`case14`). Do NOT swap in large real-world networks — they won't converge reliably in a live demo.
- **The grid is deliberately calibrated.** `case14` ships massively under-loaded (~1.5% base line loadings), so no outage would overload anything. `load_network()` calls `calibrate_thermal_limits()`, which re-rates each **line's** `max_i_ka` so the intact grid runs ~60% loaded, leaving headroom an outage can overrun. Yields 13 critical N-1 cases (overloads up to ~209%).
  - **Do NOT rescale transformer `sn_mva`** to do the same — it also sets impedance (via `vk_percent`), so changing it alters the physics and breaks convergence. Trafos stay at native ratings.
  - **Voltage band is wide (0.90–1.10) on purpose:** case14's native generator setpoints push some buses to ~1.09 pu even healthy, so a 0.95–1.05 band would flag a fine grid.
- **Validate before accepting.** Re-solve and re-check every action. One that removes an overload but creates a worse one is a regression.

## Repo status

- ✅ **`src/grid/`** — implemented + tested: `network.py` (load/calibrate/sandbox), `powerflow.py` (solve → violations), `contingency.py` (N-1 screen). Trustworthy foundation; keep changes here conservative and re-run `pytest`.
- ⛔ **stubs** (typed signatures + docstrings + TODOs, no logic): `src/actions/`, `src/agent/`, `src/baseline/opf.py`, `src/metrics/`, `src/viz/`, `app.py`.
- ✅ `demo_grid.py` (runnable foundation proof), `tests/test_powerflow.py`.
- **Build order:** `actions/` → `agent/` → `baseline/opf.py` → `metrics/` → `viz/` + `app.py`.

## How to run

```bash
pip install -r requirements.txt
python demo_grid.py          # foundation demo — no API key needed
pytest tests/ -v             # grid-layer tests
streamlit run app.py         # demo UI (stub for now)
```

## LLM / API notes

- Uses the **Anthropic API** (`anthropic` package). Default model id in stubs is `claude-opus-4-8`. When naming a model, picking one, or setting pricing/limits, verify against current Anthropic docs rather than guessing.
- API key lives in `.env` as `ANTHROPIC_API_KEY` (gitignored). Only the grid foundation runs without it.
- Expose agent actions as Anthropic **tool-use** definitions in `src/agent/tools.py`, mapping 1:1 to the fixed action menu.

## Agent-loop token rules

- **Cap the loop.** Hard iteration limit (max 5–8 solver-checks per contingency). An uncapped loop can call the model indefinitely — the single biggest token risk.
- **Screen contingencies offline, no LLM.** The N-1 screen is deterministic; run it offline and store the dangerous cases.
- **Compact observations + tool results.** Feed only overloaded elements, generator headroom, and available actions — not the full network state. After a solve, return only what changed and whether it's safe.
- **Prompt caching is mandatory.** System prompt, grid description, and tool definitions repeat every iteration and every contingency — cache them so the static context isn't re-billed. Largest single saving.
- **Pre-record the demo trace.** Run the agent on demo contingencies offline; save action sequences + narration. The live demo replays a known-good trace at zero runtime cost and no rate-limit risk. A live run is optional, with the trace as guaranteed fallback.
- **The baseline is free** (no LLM tokens) — run the OPF as often as needed.

## Working in this repo

- **Edit surgically** — change only the lines needed; prefer a diff or the single changed function over regenerating a file.
- **Don't touch working code** — no unprompted cleanup/refactor; treat committed code as frozen unless told otherwise.
- **Diagnose before rewriting** — the likely bugs are power-flow non-convergence and infeasible OPF; read the exact solver error and find the cause before producing new code. Ask for the specific failing piece, not the whole repo.
- **At the start of a clearly new task**, remind the user they can `/clear` if prior context isn't needed.

## Housekeeping

- **Never commit `.env`** or secrets (already gitignored).
- Work lands on `main` (solo hackathon repo); switch to feature branches + PRs if the team grows.