"""Streamlit demo: pick a contingency, watch the agent solve it, compare to OPF.

Run with:
    streamlit run app.py

Works with no API key (deterministic rule-based policy) and automatically uses
the Claude agent when ANTHROPIC_API_KEY is set (in the environment or a .env
file). The flow mirrors the challenge: an N-1 failure overloads the grid, the
agent proposes corrective actions checked by a power-flow solver, and the result
is benchmarked against the OPF optimum.
"""

from __future__ import annotations

import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass

import streamlit as st

from src.actions.cost import dispatch_cost
from src.agent.agent import solve_contingency
from src.baseline.opf import solve_opf
from src.grid import (
    critical_contingencies,
    load_network,
    run_powerflow,
    sandbox_copy,
    screen_n1,
)
from src.grid.contingency import apply_outage
from src.viz.plot import plot_loadings, plot_network

st.set_page_config(page_title="gridfans — N-1 grid agent", layout="wide")


# --------------------------------------------------------------------------- #
# Cached setup (the base grid and the N-1 screen don't change between runs).
# --------------------------------------------------------------------------- #
@st.cache_resource
def get_base_network():
    return load_network()


@st.cache_resource
def get_critical_contingencies():
    """Run the N-1 screen once and return the dangerous contingencies."""
    net = load_network()
    crit = critical_contingencies(screen_n1(net))
    # Only converged-but-violating cases are demo-able (islanding can't be fixed).
    return [(c.element_type, c.index, c.label) for c in crit if c.converged]


def post_contingency_state(net, element_type, index):
    sandbox = sandbox_copy(net)
    apply_outage(sandbox, element_type, index)
    return sandbox, run_powerflow(sandbox)


# --------------------------------------------------------------------------- #
# Header
# --------------------------------------------------------------------------- #
st.title("⚡ gridfans — LLM agent for N-1 grid operation")
st.caption(
    "A grid must survive losing any single line or generator without overloading "
    "(\"N-1 secure\"). When something trips, the agent proposes corrective actions, "
    "a power-flow solver (pandapower) checks each, and it iterates until the grid is "
    "safe — then explains itself. Benchmarked against the OPF optimum."
)

base = get_base_network()
critical = get_critical_contingencies()
have_key = bool(os.environ.get("ANTHROPIC_API_KEY"))

# --------------------------------------------------------------------------- #
# Sidebar controls
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.header("1. Pick a failure")
    labels = [lbl for (_, _, lbl) in critical]
    choice = st.selectbox("Which element fails (N-1)?", labels, index=0)
    et, idx, _ = critical[labels.index(choice)]

    st.header("2. Choose who solves it")
    if have_key:
        policy_label = st.radio("Policy", ["Claude agent (LLM)", "Rule-based (no LLM)"])
        policy = "llm" if policy_label.startswith("Claude") else "greedy"
    else:
        st.info("No `ANTHROPIC_API_KEY` found — running the **rule-based** policy. "
                "Add a key to `.env` and reload to enable the Claude agent.")
        policy = "greedy"

    max_steps = st.slider("Max solver-checks (loop cap)", 3, 12, 8)
    solve = st.button("▶ Solve the contingency", type="primary", use_container_width=True)


# --------------------------------------------------------------------------- #
# Before: the overloaded grid
# --------------------------------------------------------------------------- #
sandbox, before = post_contingency_state(base, et, idx)

left, right = st.columns(2)
with left:
    st.subheader("Grid right after the failure")
    st.pyplot(plot_network(sandbox, before, title=f"After losing {choice}"))
    with st.expander("Show as loading bar chart"):
        st.pyplot(plot_loadings(before, title=f"After losing {choice}"))
with right:
    st.subheader("Violations to fix")
    if before.violations:
        for v in before.violations:
            st.markdown(f"- 🔴 {v.label}")
    else:
        st.success("This contingency is already safe.")
    st.metric("Max line loading", f"{before.max_line_loading_pct:.0f}%")
    st.metric("Generation cost now", f"{dispatch_cost(sandbox):.0f} EUR")


# --------------------------------------------------------------------------- #
# Solve: watch the loop, then results + benchmark
# --------------------------------------------------------------------------- #
if solve:
    st.divider()
    st.subheader(f"Agent solving — {('Claude' if policy == 'llm' else 'rule-based')} policy")

    log_box = st.empty()
    logs: list[str] = []

    def on_step(step):
        tag = "✅ kept" if step.accepted else "↩️ reverted (made it worse)"
        line = (f"**Step {len(logs) + 1}** — {step.description} → {tag}  ·  "
                f"{step.n_violations_after} violations, max {step.max_loading_after:.0f}%")
        if step.reasoning:
            line += f"\n\n> 🧠 _{step.reasoning}_"
        logs.append(line)
        log_box.markdown("\n\n".join(logs))

    with st.spinner("Proposing actions and checking each against the solver…"):
        run = solve_contingency(base, et, idx, policy=policy, max_steps=max_steps,
                                verbose=False, on_step=on_step)

    st.divider()
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Grid after the agent")
        if run.final_net is not None and run.final_result is not None:
            st.pyplot(plot_network(run.final_net, run.final_result, title="Final state"))
            with st.expander("Show as loading bar chart"):
                st.pyplot(plot_loadings(run.final_result, title="Final state"))
    with c2:
        st.subheader("Outcome")
        if run.solved:
            st.success("Grid restored to a SAFE state ✅")
        else:
            st.error("Could not fully fix the grid within the step limit ❌")
        m1, m2, m3 = st.columns(3)
        m1.metric("Solver checks", run.n_solver_calls)
        m2.metric("Load shed", f"{run.total_shed_mw:.0f} MW")
        m3.metric("Agent cost", f"{run.final_cost:.0f} EUR")

        st.markdown("**Agent's explanation**")
        st.info(run.explanation or "_(no explanation produced)_")

    # Full step-by-step reasoning (why the agent chose each action).
    st.subheader("🧠 Agent's reasoning, step by step")
    if not run.steps:
        st.write("_No steps were taken._")
    for i, step in enumerate(run.steps, 1):
        tag = "✅ kept" if step.accepted else "↩️ reverted (made the grid worse)"
        with st.expander(f"Step {i}: {step.description} — {tag}", expanded=(i == 1)):
            if step.reasoning:
                st.markdown(f"> {step.reasoning}")
            else:
                st.caption("(no written rationale for this step)")
            st.caption(
                f"After this action: {step.n_violations_after} violation(s), "
                f"max loading {step.max_loading_after:.0f}%"
            )

    # Benchmark vs OPF
    st.subheader("Benchmark vs OPF (the optimal baseline)")
    opf = solve_opf(base, et, idx)
    if not opf.feasible:
        st.warning("OPF is infeasible for this outage (no within-limits dispatch exists).")
    elif run.solved and opf.total_cost > 0:
        ratio = run.final_cost / opf.total_cost
        b1, b2, b3 = st.columns(3)
        b1.metric("Agent cost", f"{run.final_cost:.0f} EUR")
        b2.metric("OPF optimum", f"{opf.total_cost:.0f} EUR")
        b3.metric("Agent vs optimum", f"{ratio:.2f}×", f"{(ratio - 1) * 100:+.0f}%")
        st.caption("The agent aims to get *close* to the OPF optimum while explaining "
                   "every step — something the optimizer can't do. It is not expected to "
                   "beat OPF on cost.")
    else:
        st.metric("OPF optimum", f"{opf.total_cost:.0f} EUR")
        st.caption("Agent did not reach a safe state, so cost is not directly comparable.")
else:
    st.info("👈 Pick a failure and click **Solve the contingency** to watch the agent work.")
