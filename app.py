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
from src.grid.real_networks import load_real_network
from src.viz.geo_plot import plot_geo_network
from src.agent.solar_agent import solve_solar_overload
from src.viz.plot import plot_loadings, plot_network

st.set_page_config(page_title="gridfans — N-1 grid agent", layout="wide")


# --------------------------------------------------------------------------- #
# Cached setup
# --------------------------------------------------------------------------- #
@st.cache_resource
def get_base_network():
    return load_network()


@st.cache_resource
def get_critical_contingencies():
    net = load_network()
    crit = critical_contingencies(screen_n1(net))
    return [(c.element_type, c.index, c.label) for c in crit if c.converged]


@st.cache_data
def get_real_result(scale: float):
    net = load_real_network("mv_oberrhein", solar_scale=scale)
    result = run_powerflow(net)
    return net, result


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

# --------------------------------------------------------------------------- #
# Tabs
# --------------------------------------------------------------------------- #
tab_agent, tab_real = st.tabs(
    ["N-1 Agent (IEEE 14-bus)", "Real Grid — Oberrhein, Germany"]
)

# --------------------------------------------------------------------------- #
# Sidebar — controls for the N-1 agent tab (global, renders on both tabs)
# --------------------------------------------------------------------------- #
base = get_base_network()
critical = get_critical_contingencies()
have_key = bool(os.environ.get("ANTHROPIC_API_KEY"))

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
# TAB 1 — N-1 agent on IEEE 14-bus
# --------------------------------------------------------------------------- #
with tab_agent:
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
                       "every step — something the optimizer can't do.")
        else:
            st.metric("OPF optimum", f"{opf.total_cost:.0f} EUR")
            st.caption("Agent did not reach a safe state, so cost is not directly comparable.")
    else:
        st.info("👈 Pick a failure and click **Solve the contingency** to watch the agent work.")

# --------------------------------------------------------------------------- #
# TAB 2 — Real German grid interactive map
# --------------------------------------------------------------------------- #
with tab_real:
    st.markdown(
        "Real **20 kV distribution grid** from the Oberrhein region (near Offenburg, Germany). "
        "179 buses · 153 rooftop solar/wind units · real GPS coordinates on OpenStreetMap. "
        "Drag the slider to simulate a future solar buildout and watch the grid overload."
    )

    solar_scale = st.slider(
        "Solar buildout multiplier  (1× = today's capacity,  4× = near-future overload scenario)",
        min_value=1.0, max_value=6.0, value=4.0, step=0.5,
    )
    max_steps_solar = st.slider("Max curtailment steps (agent loop cap)", 3, 50, 35)
    run_solar = st.button("▶ Run rule-based solar agent", type="primary")

    real_net, real_result = get_real_result(solar_scale)
    overloaded = [i for i, p in real_result.line_loading_pct.items() if p > 100]
    trafo_pcts = list(real_result.trafo_loading_pct.values())

    # ── Before state ──────────────────────────────────────────────────────────
    st.subheader("Before — overloaded grid")
    col_m1, col_m2, col_m3 = st.columns(3)
    col_m1.metric("Overloaded lines", len(overloaded))
    col_m2.metric("Max line loading",
                  f"{max(real_result.line_loading_pct.values(), default=0):.1f}%")
    col_m3.metric("Max trafo loading", f"{max(trafo_pcts, default=0):.1f}%")

    if overloaded:
        st.error(f"{len(overloaded)} lines overloaded — grid is NOT safe. "
                 "Click the button to let the rule-based agent curtail solar feed-in.")
    else:
        st.success("Grid is already safe at this solar level.")

    fig_before = plot_geo_network(
        real_net, real_result,
        title=f"Oberrhein — solar x{solar_scale} (before)",
        zoom=11,
    )
    st.plotly_chart(fig_before, use_container_width=True)
    st.caption(
        "Lines: green ≤ 80% | amber 80–100% | **red > 100% (overload)**. "
        "Gold stars = solar/wind units. Black squares = HV/MV substations. "
        "Hover any element for details."
    )

    # ── Agent run ─────────────────────────────────────────────────────────────
    if run_solar:
        st.divider()
        st.subheader("Agent solving — rule-based solar curtailment")

        solar_log_box = st.empty()
        solar_logs: list[str] = []

        def on_solar_step(step):
            line = (f"**Step {len(solar_logs) + 1}** — {step.description}  ·  "
                    f"{step.n_violations_after} violations, max {step.max_loading_after:.0f}%")
            line += f"\n\n> _{step.reasoning}_"
            solar_logs.append(line)
            solar_log_box.markdown("\n\n".join(solar_logs))

        with st.spinner("Curtailing solar units and re-solving power flow…"):
            solar_run = solve_solar_overload(
                real_net,
                solar_scale=solar_scale,
                max_steps=max_steps_solar,
                on_step=on_solar_step,
            )

        st.divider()

        # Outcome metrics
        a1, a2, a3 = st.columns(3)
        a1.metric("Steps taken", solar_run.n_solver_calls)
        a2.metric("Solar curtailed", f"{solar_run.total_shed_mw:.1f} MW")
        a3.metric("Opportunity cost", f"{solar_run.final_cost:.0f} EUR")

        if solar_run.solved:
            st.success("Grid restored to SAFE state ✅")
        else:
            st.warning(
                f"Partial fix — {solar_run.final_result.n_violations} violation(s) remain "
                "after the step cap. Try increasing the loop cap or reducing solar scale."
            )

        st.info(solar_run.explanation)

        # After map
        st.subheader("After — agent's final grid state")
        if solar_run.final_net is not None and solar_run.final_result is not None:
            fig_after = plot_geo_network(
                solar_run.final_net,
                solar_run.final_result,
                title=f"Oberrhein — after curtailment ({solar_run.n_solver_calls} steps)",
                zoom=11,
            )
            st.plotly_chart(fig_after, use_container_width=True)
