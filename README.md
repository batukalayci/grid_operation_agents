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

The action menu (all validated by the solver), exposed as Anthropic tool-use
definitions in `src/agent/tools.py`:

| Tool                  | What it does                              | Cost        |
|-----------------------|-------------------------------------------|-------------|
| `set_generator_output`| shift MW between generators (redispatch)  | fuel        |
| `set_line_state`      | open/close a line to reroute flow         | free-ish    |
| `set_transformer_tap` | move a tap changer (a voltage lever)      | free-ish    |
| `shed_load`           | curtail load                              | last resort |

Default network: **IEEE 14-bus** (`case14`, ships with pandapower) — small and
converges reliably in a live demo. We deliberately avoid large real-world
networks.

## Project structure

```
gridfans/
├── README.md
├── requirements.txt
├── .env.example            # ANTHROPIC_API_KEY=
├── demo_grid.py            # ✅ foundation demo (no LLM): load / screen / drill-in
├── run_agent.py            # ✅ MVP runner: agent fixes one N-1, then vs OPF
├── app.py                  # ✅ Streamlit demo UI
├── src/
│   ├── grid/               # ✅ implemented + tested foundation
│   │   ├── network.py      #    load case14, calibrate limits, sandbox copy
│   │   ├── powerflow.py    #    run PF -> loadings %, voltages, violations
│   │   ├── contingency.py  #    N-1 screen: drop each branch, find violations
│   │   └── scenarios.py    #    noise-injection bad-state generator
│   ├── actions/            # ✅ implemented (each sandboxed + re-solved)
│   │   ├── redispatch.py   #    shift MW between generators
│   │   ├── topology.py     #    open/close a line to reroute flow
│   │   ├── tap.py          #    transformer tap changer (voltage lever)
│   │   ├── curtail.py      #    shed load (last resort)
│   │   └── cost.py         #    fuel + value-of-lost-load cost model
│   ├── agent/              # ✅ implemented
│   │   ├── agent.py        #    ReAct loop (LLM + greedy policies)
│   │   ├── tools.py        #    Anthropic tool-use defs (1:1 with the menu)
│   │   └── prompts.py      #    system prompt + compact observation builder
│   ├── baseline/
│   │   └── opf.py          # ✅ security-constrained OPF (pp.runopp)
│   ├── metrics/
│   │   └── evaluate.py     # ⛔ stub — agent-vs-OPF comparison (compare/summarize)
│   └── viz/
│       └── plot.py         # ✅ loading bar chart + network diagram for the UI
└── tests/
    └── test_powerflow.py   # ✅ tests for the grid foundation (4 passing)
```

✅ = implemented and runnable now. ⛔ = stub with typed signatures, docstrings,
and TODOs. `src/metrics/evaluate.py` (`compare`/`summarize`) is the only stub.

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

## Run the agent

Watch the agent fix one N-1 contingency, then benchmark it against the OPF
optimum. It uses Claude when `ANTHROPIC_API_KEY` is set; otherwise it falls back
to the deterministic greedy policy so the full loop still runs for free.

```bash
python run_agent.py                 # default outage, greedy if no key
python run_agent.py line 5          # a specific contingency
python run_agent.py --greedy        # force the rule-based policy (no API key)
```

## Run the Streamlit demo

```bash
streamlit run app.py
```

Pick a contingency, watch the agent solve it, and compare to the OPF optimum.
Works with no API key (rule-based policy) and uses Claude automatically when
`ANTHROPIC_API_KEY` is set.

## Run the tests

```bash
pytest tests/ -v
```

## What's left

The pipeline runs end to end (foundation → actions → ReAct agent → OPF baseline →
viz → Streamlit UI). Remaining work is polish, not architecture:

1. `src/metrics/evaluate.py` — the agent-vs-OPF comparison (`compare`/`summarize`)
   is still a stub: define the action-cost ratio and aggregate success rate / cost
   / solver-calls across contingencies.
2. Pre-record a known-good LLM demo trace as a zero-cost, rate-limit-proof
   fallback for the live presentation.
