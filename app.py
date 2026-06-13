"""Streamlit demo: pick a contingency, watch the agent solve it, compare to OPF.

Run with:
    streamlit run app.py

Works with no API key (deterministic rule-based policy) and automatically uses
the Claude agent when ANTHROPIC_API_KEY is set (in the environment or a .env
file). The flow mirrors the challenge: an N-1 failure overloads the grid, the
agent proposes corrective actions checked by a power-flow solver, and the result
is benchmarked against the OPF optimum.

Layout: two tabs — the N-1 agent on IEEE grids, and the real Oberrhein grid map.
Within each tab, every stage lives in its own clearly separated card.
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
from src.grid.network import SUPPORTED_NETWORKS
from src.grid.real_networks import load_real_network
from src.viz.geo_plot import plot_geo_network
from src.agent.solar_agent import solve_solar_overload, solve_solar_overload_llm
from src.viz.plot import plot_loadings, plot_network

st.set_page_config(
    page_title="gridfans — N-1 grid agent",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --------------------------------------------------------------------------- #
# Brand palette — forest-green primary with lighter mint/emerald accents.
# --------------------------------------------------------------------------- #
INK = "#15271b"        # deep forest-green ink — headings, hero banner, text
CANVAS = "#f3f6ef"     # bright cream canvas
CARD = "#ffffff"       # white cards
FOREST = "#1e4d34"     # primary forest green — buttons, strong accents
ACCENT = "#1f9d57"     # emerald — readable highlight on the bright canvas
MINT = "#5fd08a"       # light mint — accents on the dark hero banner
MUTED = "#5b6b5e"      # secondary gray-green text on light
EYEBROW = "#3a9d5b"    # monospace section labels
AMBER = "#d8841f"      # danger / failure accent

# --------------------------------------------------------------------------- #
# Page styling — the brand identity: forest-green canvas, mint accent, cream
# text, monospace eyebrow labels, rounded cards. This block is the only place
# visual tuning lives; everything below just composes Streamlit primitives.
# --------------------------------------------------------------------------- #
st.markdown(
    f"""
    <style>
      /* Fill the screen — wide content with comfortable side gutters.
         Generous top padding clears Streamlit's toolbar so the hero banner's
         rounded top corners aren't clipped. */
      .block-container {{
        max-width: 1760px;
        padding: 3.5rem 3.5rem 4rem;
        margin: 0 auto;
      }}

      /* Typography — bold grotesque headings in forest-green ink, like the deck. */
      h1, h2, h3, h4, h5 {{ color: {INK}; letter-spacing: -0.01em; }}
      h2, h3 {{ margin-top: 0.6rem; }}

      /* Monospace uppercase eyebrow label above each section heading. */
      .eyebrow {{
        font-family: "SFMono-Regular", "Roboto Mono", ui-monospace, monospace;
        text-transform: uppercase;
        letter-spacing: 0.22em;
        font-size: 0.78rem;
        color: {EYEBROW};
        margin: 0 0 0.15rem 0;
      }}

      /* Cards — white panels with a soft border and gentle shadow (deck light slides). */
      div[data-testid="stVerticalBlockBorderWrapper"] {{
        padding: 0.6rem 0.6rem;
        border-radius: 16px;
        border: 1px solid rgba(21, 39, 27, 0.08);
        background: {CARD};
        box-shadow: 0 1px 3px rgba(21, 39, 27, 0.06);
      }}

      /* Metrics — ink values, monospace muted labels (deck stat style). */
      div[data-testid="stMetricValue"] {{ font-size: 1.7rem; color: {INK}; }}
      div[data-testid="stMetricLabel"] p {{
        font-family: "SFMono-Regular", "Roboto Mono", ui-monospace, monospace;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        font-size: 0.72rem;
        color: {MUTED};
      }}

      /* The two tabs are the main navigation — big, full-width, emerald when active. */
      .stTabs [data-baseweb="tab-list"] {{
        gap: 0.75rem;
        width: 100%;
        margin-bottom: 0.5rem;
        border-bottom: 1px solid rgba(21, 39, 27, 0.1);
      }}
      .stTabs [data-baseweb="tab-list"] button[data-baseweb="tab"] {{
        flex: 1;                       /* each tab takes an equal half of the bar */
        justify-content: center;
        height: 62px;
        padding: 0 1.5rem;
        border-radius: 14px 14px 0 0;
        background: #ffffff;
        border: 1px solid rgba(21, 39, 27, 0.06);
        border-bottom: none;
      }}
      .stTabs [data-baseweb="tab-list"] button[data-baseweb="tab"] p {{
        font-size: 1.2rem;
        font-weight: 600;
        color: {MUTED};
      }}
      .stTabs [data-baseweb="tab-list"] button[aria-selected="true"] {{
        background: rgba(30, 77, 52, 0.1);
      }}
      .stTabs [data-baseweb="tab-list"] button[aria-selected="true"] p {{
        color: {FOREST};
      }}
      /* Forest-green underline highlight on the active tab. */
      .stTabs [data-baseweb="tab-highlight"] {{ background-color: {FOREST}; }}

      /* Primary button — solid forest green with white text. */
      .stButton button[kind="primary"] {{
        background: {FOREST};
        color: #ffffff;
        border: none;
        font-weight: 700;
        border-radius: 10px;
      }}
      .stButton button[kind="primary"]:hover {{
        background: {ACCENT};
        color: #ffffff;
      }}

      /* Dividers in a faint ink so they recede on the bright canvas. */
      hr {{ border-color: rgba(21, 39, 27, 0.12) !important; }}
    </style>
    """,
    unsafe_allow_html=True,
)


def section_title(eyebrow: str, text: str, sub: str | None = None) -> None:
    """A centered section block: monospace eyebrow, bold heading, optional subtitle.

    Mirrors the pitch-deck layout (small uppercase label over a large title).
    """
    st.markdown(
        f"<p class='eyebrow' style='text-align:center'>{eyebrow}</p>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<h2 style='text-align:center; margin-top:0; margin-bottom:0.2rem'>{text}</h2>",
        unsafe_allow_html=True,
    )
    if sub:
        st.markdown(
            f"<p style='text-align:center; color:{MUTED}; margin-top:0; "
            f"margin-bottom:1.2rem'>{sub}</p>",
            unsafe_allow_html=True,
        )


# --------------------------------------------------------------------------- #
# Cached setup
# --------------------------------------------------------------------------- #
@st.cache_resource
def get_base_network(network_name: str):
    return load_network(network_name)


@st.cache_resource
def get_critical_contingencies(network_name: str):
    net = load_network(network_name)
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


have_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
policy = "llm"  # the Claude agent is the only solver

# --------------------------------------------------------------------------- #
# Hero — a forest-green banner holding the brand lockup, headline, and the
# three pillars, so the whole masthead reads as one designed block.
# --------------------------------------------------------------------------- #
_mono = '"SFMono-Regular","Roboto Mono",ui-monospace,monospace'
_pillars = [
    ("Reason", "Works through the contingency the way an experienced operator would."),
    ("Explain", "Lays out why each action is recommended, in language operators can question."),
    ("Guide", "Walks the operator through the next steps to a secure, stable state."),
]
_pillar_html = "".join(
    f"<div style='flex:1'>"
    f"<div style='width:34px; height:3px; background:{MINT}; border-radius:2px; margin-bottom:0.7rem'></div>"
    f"<div style='font-weight:700; font-size:1.1rem; color:{CANVAS}'>{t}</div>"
    f"<div style='color:rgba(238,241,233,0.6); font-size:0.9rem; margin-top:0.3rem; line-height:1.45'>{b}</div>"
    f"</div>"
    for t, b in _pillars
)

def render_home():
    """Landing page: the GridFans masthead + two entry buttons to the demos."""
    st.markdown(
        f"""
        <div style='background:{INK}; border-radius:22px; padding:2.4rem 3rem 2.2rem;
                    margin-bottom:1.6rem'>
          <div style='display:flex; justify-content:space-between; align-items:center;
                      font-family:{_mono}; letter-spacing:0.22em; font-size:0.74rem;
                      text-transform:uppercase; margin-bottom:2rem'>
            <span style='color:{MINT}; font-weight:600'>⚡ GridFans</span>
            <span style='color:rgba(238,241,233,0.45)'>Grid Intelligence</span>
          </div>
          <p style='font-family:{_mono}; text-transform:uppercase; letter-spacing:0.22em;
                    font-size:0.78rem; color:{MINT}; margin:0 0 0.6rem 0'>
            Reasoning for the power grid
          </p>
          <h1 style='color:{CANVAS}; font-size:3.4rem; margin:0 0 0.8rem 0; letter-spacing:-0.02em'>
            GridFans
          </h1>
          <p style='font-size:1.35rem; color:{CANVAS}; max-width:780px; margin:0; line-height:1.5'>
            An LLM agent that keeps the grid <span style='color:{MINT}; font-weight:700'>N−1 secure</span>
            — and explains every move to the operator.
          </p>
          <p style='color:rgba(238,241,233,0.6); max-width:820px; margin:0.7rem 0 0 0; line-height:1.55'>
            When something trips, the agent proposes corrective actions, a power-flow solver
            (pandapower) checks each, and it iterates until the grid is safe — then explains itself.
            Benchmarked against the OPF optimum.
          </p>
          <div style='display:flex; gap:2.5rem; margin-top:2rem; padding-top:1.6rem;
                      border-top:1px solid rgba(95,208,138,0.2)'>
            {_pillar_html}
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        "<p class='eyebrow' style='text-align:center; margin-top:0.5rem'>Choose a demo</p>",
        unsafe_allow_html=True,
    )
    col_t, col_r = st.columns(2, gap="large")
    with col_t:
        with st.container(border=True):
            st.markdown("#### 🔌 Try the theory")
            st.markdown(
                f"<p style='color:{MUTED}; min-height:3.6rem'>The N−1 agent on textbook IEEE "
                "grids (14–118 bus). Knock out a line or generator and watch the agent restore "
                "the grid step by step — benchmarked against the OPF optimum.</p>",
                unsafe_allow_html=True,
            )
            if st.button("Open the N−1 Agent  →", type="primary",
                         use_container_width=True, key="go_theory"):
                st.switch_page(THEORY_PAGE)
    with col_r:
        with st.container(border=True):
            st.markdown("#### 🗺️ Try a real-life example")
            st.markdown(
                f"<p style='color:{MUTED}; min-height:3.6rem'>The real 20 kV Oberrhein grid "
                "(Germany) under a future solar buildout. Watch it overload on the live map, "
                "then let the agent curtail solar — with its reasoning.</p>",
                unsafe_allow_html=True,
            )
            if st.button("Open the Real Grid  →", type="primary",
                         use_container_width=True, key="go_real"):
                st.switch_page(REAL_PAGE)


# =========================================================================== #
# PAGE — N-1 agent on IEEE grids
# =========================================================================== #
def render_theory():
    if st.button("← Back to home", key="back_theory"):
        st.switch_page(HOME_PAGE)
    section_title(
        "THE CHALLENGE",
        "N−1 Agent — IEEE test grids",
        "Knock out a line or generator and watch the agent restore the grid.",
    )

    # ── Controls card ─────────────────────────────────────────────────────── #
    with st.container(border=True):
        st.markdown("##### ⚙️ Set up the scenario")
        c_grid, c_who = st.columns([1, 1.3])
        with c_grid:
            net_labels = [f"{name} — {desc}" for name, desc in SUPPORTED_NETWORKS.items()]
            net_names = list(SUPPORTED_NETWORKS)
            net_choice = st.selectbox("Grid", net_labels, index=0)
            network_name = net_names[net_labels.index(net_choice)]
        with c_who:
            solver_mode = st.radio(
                "Who solves it?",
                ["LLM Agent (explainable)", "OPF Optimizer (blackbox)"],
                horizontal=True,
                help="Run the optimizer alone to see its raw output (just a dispatch + a cost), "
                     "then run the agent on the *same* failure to see the reasoning behind it.",
            )
            is_agent = solver_mode.startswith("LLM")

        if network_name == "case118":
            st.caption("⏳ Large grid — first load runs a bigger N-1 screen and the "
                       "agent's prompt is larger (more tokens).")
        with st.spinner(f"Loading {network_name} and screening contingencies…"):
            base = get_base_network(network_name)
            critical = get_critical_contingencies(network_name)

        max_steps = 8  # internal loop cap (runaway safety net; not user-facing)

        if is_agent and not have_key:
            st.error("No `ANTHROPIC_API_KEY` found. The Claude agent needs one — add it to "
                     "`.env` (or the environment) and reload.")
        solve = st.button("▶ Solve the contingency", type="primary",
                          use_container_width=True, disabled=(is_agent and not have_key))

    # ── Failure choice + resulting grid ───────────────────────────────────── #
    with st.container(border=True):
        st.markdown("##### 🩺 The grid right after the failure")
        left, right = st.columns([3, 2])
        with right:
            labels = [lbl for (_, _, lbl) in critical]
            choice = st.selectbox("Which element fails (N-1)?", labels, index=0)
            et, idx, _ = critical[labels.index(choice)]
        sandbox, before = post_contingency_state(base, et, idx)
        with left:
            st.pyplot(plot_network(sandbox, before, title=f"After losing {choice}"))
            with st.expander("Show as loading bar chart"):
                st.pyplot(plot_loadings(before, title=f"After losing {choice}"))
        with right:
            st.markdown("**Violations to fix**")
            if before.violations:
                for v in before.violations:
                    st.markdown(f"- 🔴 {v.label}")
            else:
                st.success("This contingency is already safe.")
            st.metric("Max line loading", f"{before.max_line_loading_pct:.0f}%")
            st.metric("Generation cost now", f"{dispatch_cost(sandbox):.0f} EUR")

    # ── Results ───────────────────────────────────────────────────────────── #
    if solve and not is_agent:
        # OPF blackbox: the optimizer's raw output — a dispatch and a cost, no reasoning.
        with st.container(border=True):
            st.markdown("##### 📊 OPF optimizer output (blackbox)")
            opf_only = solve_opf(base, et, idx)
            if not opf_only.feasible:
                st.error("OPF is **INFEASIBLE** for this outage — the optimizer returns no "
                         "solution (no within-limits generator redispatch exists). It cannot "
                         "tell you what to do instead.")
            else:
                st.metric("Optimal generation cost", f"{opf_only.total_cost:.0f} EUR")
                st.caption("Recommended generator setpoints (MW):")
                st.code("\n".join(f"gen {gi}: {p:.1f} MW"
                                  for gi, p in sorted(opf_only.gen_setpoints_mw.items())))
            st.caption("☝️ This is the raw optimizer output — a dispatch and a cost, with **no "
                       "explanation of why**. Now switch to the Claude agent and solve the *same* "
                       "failure to see the reasoning that accompanies the same OPF.")

    elif solve:  # Claude agent
        with st.container(border=True):
            st.markdown("##### 🤖 Claude agent solving the contingency")

            log_box = st.empty()
            logs: list[str] = []

            def on_step(step):
                if step.action_name == "consult_opf":
                    line = f"**Step {len(logs) + 1}** — 🧮 **Consulted OPF** (advisory — grid unchanged)"
                    if step.opf_advice:
                        line += f"\n\n```\n{step.opf_advice}\n```"
                    if step.reasoning:
                        line += f"\n\n> 🧠 _{step.reasoning}_"
                else:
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

        # Outcome card
        with st.container(border=True):
            st.markdown("##### 🏁 Outcome")
            c1, c2 = st.columns([3, 2])
            with c1:
                if run.final_net is not None and run.final_result is not None:
                    st.pyplot(plot_network(run.final_net, run.final_result, title="Final state"))
                    with st.expander("Show as loading bar chart"):
                        st.pyplot(plot_loadings(run.final_result, title="Final state"))
            with c2:
                if run.solved:
                    st.success("Grid restored to a SAFE state ✅")
                else:
                    st.error("Could not fully fix the grid within the step limit ❌")
                m1, m2 = st.columns(2)
                m1.metric("Actions taken", run.n_actions)
                m2.metric("OPF consults", run.n_opf_consults)
                m3, m4 = st.columns(2)
                m3.metric("Load shed", f"{run.total_shed_mw:.0f} MW")
                m4.metric("Agent cost", f"{run.final_cost:.0f} EUR")

                st.markdown("**Agent's explanation**")
                st.info(run.explanation or "_(no explanation produced)_")
                if run.n_opf_consults > 0:
                    st.caption(
                        f"🧮 The agent consulted the OPF optimizer {run.n_opf_consults} time(s) "
                        "and decided for itself which advice to follow — see the steps below for "
                        "where it agreed with or overrode the optimum."
                    )

        # Step-by-step reasoning card
        with st.container(border=True):
            st.markdown("##### 🧠 Agent's reasoning, step by step")
            if not run.steps:
                st.write("_No steps were taken._")
            for i, step in enumerate(run.steps, 1):
                if step.action_name == "consult_opf":
                    with st.expander(f"Step {i}: 🧮 Consulted OPF (advisory)", expanded=(i == 1)):
                        st.caption("The agent asked the OPF optimizer for a second opinion. "
                                   "This changes nothing — the agent decides what to do with it.")
                        if step.opf_advice:
                            st.code(step.opf_advice)
                        if step.reasoning:
                            st.markdown(f"> {step.reasoning}")
                    continue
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

        # Benchmark card
        with st.container(border=True):
            st.markdown("##### 📊 Benchmark vs OPF (the optimal baseline)")
            opf = solve_opf(base, et, idx)
            if not opf.feasible:
                st.warning("OPF is infeasible for this outage (no within-limits dispatch exists).")
            elif run.solved and opf.total_cost > 0:
                ratio = run.final_cost / opf.total_cost
                b1, b2, b3 = st.columns(3)
                b1.metric("Agent cost", f"{run.final_cost:.0f} EUR")
                b2.metric("OPF optimum", f"{opf.total_cost:.0f} EUR")
                b3.metric("Agent vs optimum", f"{ratio:.2f}×", f"{(ratio - 1) * 100:+.0f}%")
                st.caption("The agent can consult OPF *during* solving, so it may land close to "
                           "the optimum when it chose to follow that advice — but unlike the bare "
                           "optimizer it explains every step and can override OPF when judgement "
                           "(or infeasibility) calls for it.")
            else:
                st.metric("OPF optimum", f"{opf.total_cost:.0f} EUR")
                st.caption("Agent did not reach a safe state, so cost is not directly comparable.")

# =========================================================================== #
# PAGE — Real German grid interactive map
# =========================================================================== #
def render_real():
    if st.button("← Back to home", key="back_real"):
        st.switch_page(HOME_PAGE)
    section_title(
        "FROM FIX TO ACTION",
        "Real Grid — Oberrhein, Germany",
        "A real 20 kV distribution grid stress-tested against a future solar buildout.",
    )

    st.markdown(
        "<p style='text-align:center; color:#8b949e; max-width:760px; margin:0 auto 1rem'>"
        "Real grid from the Oberrhein region (near Offenburg). 179 buses · 153 rooftop "
        "solar/wind units · real GPS coordinates on OpenStreetMap. Drag the slider to "
        "simulate a future solar buildout and watch the grid overload.</p>",
        unsafe_allow_html=True,
    )

    # ── Controls card ─────────────────────────────────────────────────────── #
    with st.container(border=True):
        st.markdown("##### ⚙️ Solar buildout scenario")
        solar_scale = st.slider(
            "Solar buildout multiplier  (1× = today's capacity,  4× = near-future overload scenario)",
            min_value=1.0, max_value=6.0, value=4.0, step=0.5,
        )
        solar_solver = st.radio(
            "Who solves it?",
            ["LLM Agent (explainable)", "Rule-based heuristic (blackbox)"],
            horizontal=True, key="solar_solver",
            help="Run the heuristic alone for a fast number, or the LLM agent to see "
                 "which units it curtails and why.",
        )
        is_solar_agent = solar_solver.startswith("LLM")
        # Fixed loop caps (no user slider): the agent runs leaner to save tokens,
        # the rule-based heuristic is free so it can take many more steps.
        max_steps_solar = 12 if is_solar_agent else 35
        if is_solar_agent:
            st.caption("⏳ At high solar (≈4×+) there are many overloads — if the agent can't "
                       "clear them all, lower the buildout multiplier.")
        if is_solar_agent and not have_key:
            st.error("No `ANTHROPIC_API_KEY` found. The Claude agent needs one — add it to "
                     "`.env` and reload, or use the rule-based heuristic.")
        run_solar = st.button("▶ Solve the solar overload", type="primary",
                              use_container_width=True,
                              disabled=(is_solar_agent and not have_key))

    real_net, real_result = get_real_result(solar_scale)
    overloaded = [i for i, p in real_result.line_loading_pct.items() if p > 100]
    trafo_pcts = list(real_result.trafo_loading_pct.values())

    # ── Before-state card ─────────────────────────────────────────────────── #
    with st.container(border=True):
        st.markdown("##### 🗺️ Before — overloaded grid")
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

    # ── Agent run ─────────────────────────────────────────────────────────── #
    if run_solar:
        _solar_label = "Claude agent" if is_solar_agent else "rule-based heuristic"
        with st.container(border=True):
            st.markdown(f"##### 🤖 Agent solving — {_solar_label} solar curtailment")

            solar_log_box = st.empty()
            solar_logs: list[str] = []

            def on_solar_step(step):
                line = (f"**Step {len(solar_logs) + 1}** — {step.description}  ·  "
                        f"{step.n_violations_after} violations, max {step.max_loading_after:.0f}%")
                if step.reasoning:
                    line += f"\n\n> 🧠 _{step.reasoning}_"
                solar_logs.append(line)
                solar_log_box.markdown("\n\n".join(solar_logs))

            with st.spinner("Curtailing solar units and re-solving power flow…"):
                if is_solar_agent:
                    solar_run = solve_solar_overload_llm(
                        real_net, solar_scale=solar_scale,
                        max_steps=max_steps_solar, on_step=on_solar_step,
                    )
                else:
                    solar_run = solve_solar_overload(
                        real_net, solar_scale=solar_scale,
                        max_steps=max_steps_solar, on_step=on_solar_step,
                    )

        with st.container(border=True):
            st.markdown("##### 🏁 After — agent's final grid state")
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

            if solar_run.final_net is not None and solar_run.final_result is not None:
                fig_after = plot_geo_network(
                    solar_run.final_net,
                    solar_run.final_result,
                    title=f"Oberrhein — after curtailment ({solar_run.n_solver_calls} steps)",
                    zoom=11,
                )
                st.plotly_chart(fig_after, use_container_width=True)


# --------------------------------------------------------------------------- #
# Multipage navigation — a landing page with two entry buttons. The default
# page list is hidden, so the landing buttons (and the in-page "back" buttons)
# are the only way to move between pages.
# --------------------------------------------------------------------------- #
HOME_PAGE = st.Page(render_home, title="GridFans", url_path="home", default=True)
THEORY_PAGE = st.Page(render_theory, title="N−1 Agent (IEEE grids)", url_path="theory")
REAL_PAGE = st.Page(render_real, title="Real Grid — Oberrhein", url_path="real")

st.navigation([HOME_PAGE, THEORY_PAGE, REAL_PAGE], position="hidden").run()
