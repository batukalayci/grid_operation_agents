"""Streamlit demo: pick a real-world timestamp, watch the agent fix the grid.

Flow:
  1. Pick an hour from real German grid data (SMARD.de).
  2. The IEEE 14-bus network is scaled to that hour's demand + solar output.
  3. An N-1 screen finds which single outages would overload the scaled grid.
  4. Pick one of those outages — the agent proposes fixes, pandapower checks each,
     and the result is benchmarked against the OPF optimum.

Run with:
    streamlit run app.py
"""

from __future__ import annotations

import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

import pandas as pd
import streamlit as st

from src.actions.cost import dispatch_cost
from src.agent.agent import solve_contingency
from src.baseline.opf import solve_opf
from src.grid import (
    apply_smard_scenario,
    available_timestamps,
    critical_contingencies,
    load_network,
    load_smard_data,
    run_powerflow,
    sandbox_copy,
    screen_n1,
)
from src.grid.contingency import apply_outage
from src.viz.plot import plot_loadings, plot_network

st.set_page_config(page_title="gridfans — N-1 grid agent", layout="wide")

# --------------------------------------------------------------------------- #
# Cached resources (loaded once per session)
# --------------------------------------------------------------------------- #

@st.cache_resource
def _base_net():
    return load_network()


@st.cache_resource
def _smard():
    return load_smard_data()


@st.cache_data
def _critical_for_ts(ts_str: str) -> list[tuple[str, int, str]]:
    """N-1 screen on the SMARD-scaled network for this timestamp."""
    consumption_df, generation_df = _smard()
    net = _base_net()
    scaled, _ = apply_smard_scenario(net, pd.Timestamp(ts_str), consumption_df, generation_df)
    crit = critical_contingencies(screen_n1(scaled))
    return [(c.element_type, c.index, c.label) for c in crit if c.converged]


def _scenario_net(ts_str: str):
    consumption_df, generation_df = _smard()
    net = _base_net()
    return apply_smard_scenario(net, pd.Timestamp(ts_str), consumption_df, generation_df)


# --------------------------------------------------------------------------- #
# Header
# --------------------------------------------------------------------------- #
st.title("⚡ gridfans — LLM agent for N-1 grid operation")
st.caption(
    "Pick a real-world hour from German grid data. The IEEE 14-bus network is scaled "
    "to that demand level, then stressed with an N-1 outage. The agent proposes "
    "corrective actions, pandapower checks each, and the result is benchmarked "
    "against the OPF optimum."
)

# --------------------------------------------------------------------------- #
# Step 1 — Timestamp picker
# --------------------------------------------------------------------------- #
st.subheader("1. Pick a moment in time")

consumption_df, _ = _smard()
all_timestamps = available_timestamps(consumption_df)
date_min = all_timestamps[0].date()
date_max = all_timestamps[-1].date()

col_date, col_hour, col_info = st.columns([2, 1, 3])

with col_date:
    selected_date = st.date_input(
        "Date",
        value=pd.Timestamp("2026-06-10").date(),
        min_value=date_min,
        max_value=date_max,
    )

with col_hour:
    selected_hour = st.selectbox("Hour (0–23)", options=list(range(24)), index=18)

target_ts = pd.Timestamp(selected_date) + pd.Timedelta(hours=selected_hour)

# Snap to nearest available timestamp
ts_set = set(all_timestamps)
if target_ts not in ts_set:
    diffs = [(abs((t - target_ts).total_seconds()), t) for t in all_timestamps]
    target_ts = min(diffs)[1]

ts_str = str(target_ts)

# Base case info for this scenario
scaled_net, load_scale = _scenario_net(ts_str)
base_result = run_powerflow(scaled_net)

with col_info:
    st.markdown(f"**Load scale:** `{load_scale:.2f}×` baseline "
                f"({'peak demand' if load_scale > 1.1 else 'off-peak' if load_scale < 0.9 else 'normal'})")
    st.markdown(f"**Base case max loading:** `{base_result.max_line_loading_pct:.0f}%`")
    critical = _critical_for_ts(ts_str)
    if critical:
        st.markdown(f"**N-1 critical outages:** `{len(critical)}` (grid is at risk)")
    else:
        st.success("Grid is N-1 secure at this hour — no single outage causes overloads. Try a peak demand hour.")

# --------------------------------------------------------------------------- #
# Step 2 — Pick a failure  (sidebar)
# --------------------------------------------------------------------------- #
have_key = bool(os.environ.get("ANTHROPIC_API_KEY"))

with st.sidebar:
    st.header("2. Pick a failure")
    if not critical:
        st.info("No critical N-1 cases at this hour. Change the timestamp above.")
        st.stop()

    labels = [lbl for (_, _, lbl) in critical]
    choice = st.selectbox("Which element fails (N-1)?", labels, index=0)
    et, idx, _ = critical[labels.index(choice)]

    st.header("3. Choose who solves it")
    if have_key:
        policy_label = st.radio("Policy", ["Claude agent (LLM)", "Rule-based (no LLM)"])
        policy = "llm" if policy_label.startswith("Claude") else "greedy"
    else:
        st.info("No `ANTHROPIC_API_KEY` found — running the **rule-based** policy.")
        policy = "greedy"

    max_steps = st.slider("Max solver-checks (loop cap)", 3, 12, 8)
    solve = st.button("▶ Solve the contingency", type="primary", use_container_width=True)


# --------------------------------------------------------------------------- #
# Post-contingency state
# --------------------------------------------------------------------------- #
def post_contingency_state(net, element_type, index):
    sb = sandbox_copy(net)
    apply_outage(sb, element_type, index)
    return sb, run_powerflow(sb)


sandbox, before = post_contingency_state(scaled_net, et, idx)

st.divider()
left, right = st.columns(2)
with left:
    st.subheader(f"Grid after losing {choice}")
    st.pyplot(plot_network(sandbox, before, title=f"After {choice} trips"))
    with st.expander("Show as loading bar chart"):
        st.pyplot(plot_loadings(before, title=f"After {choice} trips"))
with right:
    st.subheader("Violations to fix")
    if before.violations:
        for v in before.violations:
            st.markdown(f"- 🔴 {v.label}")
    else:
        st.success("This contingency is already safe at this load level.")
    st.metric("Max line loading", f"{before.max_line_loading_pct:.0f}%")
    st.metric("Generation cost now", f"{dispatch_cost(sandbox):.0f} EUR")


# --------------------------------------------------------------------------- #
# Solve
# --------------------------------------------------------------------------- #
if solve:
    st.divider()
    st.subheader(f"Agent solving — {'Claude' if policy == 'llm' else 'rule-based'} policy")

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
        run = solve_contingency(scaled_net, et, idx, policy=policy, max_steps=max_steps,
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

    st.subheader("Benchmark vs OPF (the optimal baseline)")
    opf = solve_opf(scaled_net, et, idx)
    if not opf.feasible:
        st.warning("OPF is infeasible for this outage (no within-limits dispatch exists).")
    elif run.solved and opf.total_cost > 0:
        ratio = run.final_cost / opf.total_cost
        b1, b2, b3 = st.columns(3)
        b1.metric("Agent cost", f"{run.final_cost:.0f} EUR")
        b2.metric("OPF optimum", f"{opf.total_cost:.0f} EUR")
        b3.metric("Agent vs optimum", f"{ratio:.2f}×", f"{(ratio - 1) * 100:+.0f}%")
        st.caption("The agent aims to get close to the OPF optimum while explaining every step — "
                   "something the optimizer can't do.")
    else:
        st.metric("OPF optimum", f"{opf.total_cost:.0f} EUR")
        st.caption("Agent did not reach a safe state; cost is not directly comparable.")
else:
    st.info("👈 Pick a failure scenario and click **Solve the contingency** to watch the agent work.")
