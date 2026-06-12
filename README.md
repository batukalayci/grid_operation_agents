# gridfans — LLM agent for automated N-1 grid operation

Hackathon project for the **E.ON challenge**. Goal: an LLM agent that automates
grid operation. When an **N-1 contingency** (one line or transformer fails)
causes overloads, the agent proposes corrective actions, checks each against a
power-flow solver, and iterates until the grid is safe — then explains what it
did. We also build an **OPF optimization baseline** to benchmark the agent.

## Core idea (important framing)

**The agent does NOT solve power-flow physics — [pandapower](https://www.pandapower.org/) does.**

The agent is a **ReAct loop** that:

1. **observes** the current violations (overloaded lines, out-of-band voltages),
2. **proposes** one action from a small fixed menu,
3. **applies** it to a *sandbox copy* of the grid,
4. asks the solver **"better or worse?"**,
5. repeats until the grid is safe, then **explains** its reasoning.

The action menu (all validated by the solver):

| Action       | What it does                                   | Cost     |
|--------------|------------------------------------------------|----------|
| `redispatch` | shift MW from one generator to another         | fuel     |
| `topology`   | open/close a line to reroute flow              | free-ish |
| `curtail`    | shed load                                      | last resort |

Default network: **IEEE 14-bus** (`case14`, ships with pandapower) — small and
converges reliably in a live demo. We deliberately avoid large real-world
networks.

## Project structure

```
gridfans/
├── README.md
├── requirements.txt
├── .env.example            # ANTHROPIC_API_KEY=
├── demo_grid.py            # ✅ runnable end-to-end foundation demo
├── app.py                  # ⛔ stub — Streamlit demo UI
├── src/
│   ├── grid/               # ✅ FULLY IMPLEMENTED foundation
│   │   ├── network.py      #    load case14, sandbox deep-copy, reset
│   │   ├── powerflow.py    #    run PF -> loadings %, voltages, violations
│   │   └── contingency.py  #    N-1 screen: drop each branch, find violations
│   ├── actions/            # ⛔ stubs — redispatch / topology / curtail
│   ├── agent/              # ⛔ stubs — ReAct loop, tool defs, prompts
│   ├── baseline/           # ⛔ stub  — security-constrained OPF
│   ├── metrics/            # ⛔ stub  — agent vs baseline comparison
│   └── viz/                # ⛔ stub  — grid plot coloured by loading %
└── tests/
    └── test_powerflow.py   # ✅ tests for the grid foundation
```

✅ = implemented and runnable now. ⛔ = stub with typed signatures, docstrings,
and TODOs describing intended behaviour.

## Setup

Requires Python 3.10+.

```bash
cd gridfans

# 1. virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 2. dependencies
pip install -r requirements.txt

# 3. (only needed for the agent later) API key
cp .env.example .env
# then edit .env and set ANTHROPIC_API_KEY=...
```

## Run the foundation demo

No API key required — this exercises only the grid layer (pandapower):

```bash
python demo_grid.py
```

Expected output (abridged): the 14-bus network loads, the base-case power flow
converges and is safe, the N-1 screen lists the contingencies that create
violations, and one critical contingency is expanded to show the concrete
overload(s).

## Run the tests

```bash
pytest tests/ -v
```

## What's next (build order)

1. `src/actions/*` — implement redispatch / topology / curtail on sandbox nets.
2. `src/agent/*` — wire the ReAct loop to the Anthropic API + tool definitions.
3. `src/baseline/opf.py` — add gen cost functions and `pp.runopp` for the OPF.
4. `src/metrics/evaluate.py` — agent vs OPF: success rate, cost, solver calls.
5. `src/viz/plot.py` + `app.py` — Streamlit demo.

## Demo (later)

```bash
streamlit run app.py
```
