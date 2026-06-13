"""Rule-based greedy solver for solar feed-in overload on distribution grids.

The problem (mv_oberrhein / E.ON DSO scenario):
    No conventional generators — only 153 rooftop solar/wind sgen units.
    On a sunny midday at high PV buildout the grid overloads with reverse flow.
    The agent must curtail solar feed-in (ask PV owners to dial back) to keep
    the grid safe, minimising the green energy wasted.

Action menu (one lever, applied one unit at a time):
    curtail_sgen(sgen_index, fraction=0.30)  — reduce one PV unit by 30%

Greedy strategy (fast, zero LLM tokens):
    Each step: trial-curtail only the sgen units whose buses are adjacent to
    overloaded lines/trafos. Pick the curtailment that most reduces the
    severity score. Apply it and re-solve. Repeat until safe or step cap hit.
"""

from __future__ import annotations

import os

from ..actions.curtail import curtail_sgen, curtailable_sgens
from ..agent.agent import MODEL, AgentRun, AgentStep, _final_explanation, severity
from ..grid.network import sandbox_copy
from ..grid.powerflow import PFResult, run_powerflow

CURTAIL_FRACTION = 0.50          # fraction of current p_mw to remove each step
CURTAIL_COST_EUR_PER_MWH = 60.0  # opportunity cost of curtailed green energy
_TOP_N = 15                      # how many sgen to trial each step (by descending p_mw)


def solve_solar_overload(
    net,
    solar_scale: float = 1.0,
    max_steps: int = 10,
    on_step=None,
) -> AgentRun:
    """Run the greedy solar-curtailment agent on a distribution network.

    Parameters
    ----------
    net:
        pandapowerNet already loaded with the desired solar_scale applied
        (call ``load_real_network("mv_oberrhein", solar_scale=X)`` first).
    solar_scale:
        Used only for labelling the run.
    max_steps:
        Hard cap on solver calls — prevents infinite curtailment loops.
    on_step:
        Optional ``on_step(AgentStep)`` callback for live UI updates.

    Returns
    -------
    AgentRun with final_net, final_result, steps, explanation populated.
    """
    state = sandbox_copy(net)
    result = run_powerflow(state)
    run = AgentRun(outage_label=f"solar_overload_x{solar_scale}", solved=False)

    for _ in range(max_steps):
        if result.is_safe:
            break

        candidates = _candidates(state, result)
        if not candidates:
            break

        best_idx, best_sev = None, severity(result)
        for sgen_idx in candidates:
            trial = sandbox_copy(state)
            curtail_sgen(trial, sgen_idx, CURTAIL_FRACTION)
            sev = severity(run_powerflow(trial))
            if sev < best_sev:
                best_sev, best_idx = sev, sgen_idx

        if best_idx is None:
            break  # curtailing nearby sgen made nothing better

        p_before = float(state.sgen.at[best_idx, "p_mw"])
        curtailed_mw = curtail_sgen(state, best_idx, CURTAIL_FRACTION)
        run.total_shed_mw += curtailed_mw
        result = run_powerflow(state)

        bus_id = int(state.sgen.at[best_idx, "bus"])
        desc = (f"Curtail solar unit {best_idx} at bus {bus_id}: "
                f"{p_before:.2f} MW → {p_before - curtailed_mw:.2f} MW "
                f"(-{curtailed_mw:.2f} MW)")

        step = AgentStep(
            action_name="curtail_sgen",
            action_input={"sgen_index": best_idx, "fraction": CURTAIL_FRACTION},
            description=desc,
            accepted=True,
            n_violations_after=result.n_violations,
            max_loading_after=result.max_line_loading_pct,
            reasoning=(f"Best of {len(candidates)} trialled units (largest active sgen + "
                       f"local to overloaded buses) — largest severity reduction at this step"),
        )
        run.steps.append(step)
        if on_step:
            on_step(step)

    run.solved = result.is_safe
    run.final_result = result
    run.final_net = state
    run.final_cost = run.total_shed_mw * CURTAIL_COST_EUR_PER_MWH
    run.explanation = _explanation(run, solar_scale)
    return run


def _candidates(net, result: PFResult) -> list[int]:
    """Return the _TOP_N largest active sgen to trial this step.

    Strategy: always trial the biggest units first — they contribute the most
    reverse flow through the trafos and overloaded corridors, so curtailing
    them gives the biggest single-step severity reduction.

    If any active sgen sit directly on an overloaded line's buses, they are
    prepended (they can fix a local corridor that the largest units won't).
    """
    all_active = curtailable_sgens(net)
    if not all_active:
        return []

    # Sort by descending current output
    by_size = sorted(all_active, key=lambda i: -float(net.sgen.at[i, "p_mw"]))

    # Also pick any sgen directly adjacent to an overloaded line/trafo
    hot_buses: set[int] = set()
    for i, pct in result.line_loading_pct.items():
        if pct > 100:
            hot_buses.add(int(net.line.at[i, "from_bus"]))
            hot_buses.add(int(net.line.at[i, "to_bus"]))
    for i, pct in result.trafo_loading_pct.items():
        if pct > 100:
            hot_buses.add(int(net.trafo.at[i, "hv_bus"]))
            hot_buses.add(int(net.trafo.at[i, "lv_bus"]))
    local = [i for i in all_active if int(net.sgen.at[i, "bus"]) in hot_buses]

    # Merge: local ones first, then fill from top-by-size, deduplicated
    seen: set[int] = set()
    merged: list[int] = []
    for i in local + by_size:
        if i not in seen:
            seen.add(i)
            merged.append(i)
        if len(merged) >= _TOP_N:
            break
    return merged


def _explanation(run: AgentRun, solar_scale: float) -> str:
    unique_units = len({s.action_input["sgen_index"] for s in run.steps})
    if run.solved:
        return (
            f"Grid restored to safe state in {run.n_solver_calls} curtailment steps. "
            f"Curtailed {run.total_shed_mw:.1f} MW of solar feed-in across "
            f"{unique_units} PV unit(s). "
            f"Opportunity cost: ~{run.final_cost:.0f} EUR of green energy lost."
        )
    return (
        f"Could not fully resolve all overloads within {run.n_solver_calls} steps "
        f"(solar at {solar_scale}× may require full-network reconfiguration or "
        f"more aggressive curtailment). "
        f"Curtailed {run.total_shed_mw:.1f} MW across {unique_units} unit(s); "
        f"{run.final_result.n_violations} violation(s) remain."
    )


# =========================================================================== #
# Claude-driven solar agent — same ReAct loop as the IEEE N-1 agent, but the
# lever is solar curtailment. Observe overloads -> Claude picks ONE unit to
# curtail -> power-flow check -> keep if it helped -> repeat -> explain. Returns
# the same AgentRun the UI already renders, so the solar map gets the identical
# explainable flow (live steps + reasoning + a written summary).
# =========================================================================== #

SOLAR_SYSTEM_PROMPT = """\
You are a distribution-grid (DSO) operator's assistant. It is a sunny midday and \
rooftop solar/wind is feeding so much power into this 20 kV grid that power flows \
BACKWARD toward the substation, overloading lines and/or transformers (loaded \
above 100% of their rating). Your job is to bring every line and transformer back \
to 100% or below by CURTAILING solar feed-in — asking some units to dial back.

You do NOT calculate power flows. After every action you take, a power-flow \
solver re-computes the grid and tells you the new loadings and what is still \
overloaded. Use that feedback to choose your next action.

You have ONE tool:
  - curtail_sgen(sgen_index, fraction): reduce a solar/wind unit's feed-in by \
that fraction (0-1). Curtailing the LARGEST units that feed the overloaded \
corridors shifts the most reverse flow off them.

Rules:
  - Take ONE curtailment per turn, then wait for the solver's feedback.
  - Target the biggest units nearest the overloads first, and use a decisive \
fraction — small nibbles waste turns.
  - Curtail as LITTLE total energy as possible: every curtailed MWh is wasted \
clean power. Stop as soon as the grid is safe.
  - If a curtailment doesn't help, the solver will tell you and it will be \
reverted — try a different unit.
  - When no line or transformer is above 100%, stop calling tools and write a \
short plain-language summary for the operator: which units you curtailed, how \
much energy was lost, and why.
"""

SOLAR_TOOLS = [
    {
        "name": "curtail_sgen",
        "description": (
            "Curtail one solar/wind unit: reduce its active feed-in by `fraction` "
            "(0-1). Curtailing large units feeding the overloaded corridors relieves "
            "the reverse-flow overload. Minimize total energy curtailed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "sgen_index": {"type": "integer", "description": "Index of the solar/wind unit"},
                "fraction": {"type": "number", "description": "Fraction of its current output to curtail, 0-1"},
            },
            "required": ["sgen_index", "fraction"],
        },
    },
]


def build_solar_observation(net, result: PFResult) -> str:
    """Compact text state for the LLM: the overloads + the best units to curtail.

    Deliberately small — only the overloaded elements and a shortlist of
    candidate units (largest / nearest the overloads), never all 153 sgen — so
    each loop step stays cheap.
    """
    if result.is_safe:
        return "The grid is SAFE — no line or transformer above 100%."
    if not result.converged:
        return "Power flow did NOT converge (the grid has split / lost supply)."

    ov_lines = sorted(((i, p) for i, p in result.line_loading_pct.items() if p > 100),
                      key=lambda t: -t[1])
    ov_trafos = sorted(((i, p) for i, p in result.trafo_loading_pct.items() if p > 100),
                       key=lambda t: -t[1])

    lines = [
        "SOLAR-OVERLOAD STATE (too much PV feed-in → reverse-flow overloads)", "",
        f"OVERLOADS: {len(ov_lines)} line(s), {len(ov_trafos)} transformer(s).",
    ]
    for i, p in ov_lines[:8]:
        frm, to = int(net.line.at[i, "from_bus"]), int(net.line.at[i, "to_bus"])
        lines.append(f"  - line {i} (bus {frm}-{to}) at {p:.0f}%")
    if len(ov_lines) > 8:
        lines.append(f"  …and {len(ov_lines) - 8} more overloaded line(s)")
    for i, p in ov_trafos[:4]:
        lines.append(f"  - trafo {i} at {p:.0f}%")
    lines.append("")

    lines.append("CANDIDATE SOLAR UNITS to curtail (largest / nearest the overloads):")
    for sidx in _candidates(net, result):
        bus = int(net.sgen.at[sidx, "bus"])
        p = float(net.sgen.at[sidx, "p_mw"])
        lines.append(f"  - sgen {sidx}: bus {bus}, {p:.2f} MW")
    lines.append("")
    lines.append(f"Total solar feed-in now: {float(net.sgen['p_mw'].sum()):.1f} MW. "
                 "Curtail as little as possible.")
    return "\n".join(lines)


def solve_solar_overload_llm(
    net,
    solar_scale: float = 1.0,
    max_steps: int = 12,
    api_key: str | None = None,
    on_step=None,
    verbose: bool = False,
) -> AgentRun:
    """Claude-driven solar-curtailment agent (the explainable counterpart to the
    greedy :func:`solve_solar_overload`). Same ReAct machinery as the IEEE agent.
    """
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
    state = sandbox_copy(net)
    result = run_powerflow(state)
    run = AgentRun(outage_label=f"solar_overload_x{solar_scale}", solved=False)

    system = [{"type": "text", "text": SOLAR_SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": build_solar_observation(state, result)}]

    for _ in range(max_steps):
        if result.is_safe:
            break

        response = client.messages.create(
            model=MODEL,
            max_tokens=4000,
            thinking={"type": "adaptive", "display": "summarized"},
            system=system,
            tools=SOLAR_TOOLS,
            tool_choice={"type": "auto", "disable_parallel_tool_use": True},
            messages=messages,
        )
        messages.append({"role": "assistant", "content": response.content})

        text_parts = [b.text for b in response.content if b.type == "text" and b.text.strip()]
        think_parts = [b.thinking for b in response.content
                       if b.type == "thinking" and getattr(b, "thinking", "").strip()]
        reasoning = " ".join(p.strip() for p in text_parts).strip() or \
            " ".join(p.strip() for p in think_parts).strip()

        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            run.explanation = reasoning
            break

        tool_results = []
        for tu in tool_uses:
            sidx = int(tu.input["sgen_index"])
            frac = float(tu.input["fraction"])
            trial = sandbox_copy(state)
            bus = int(trial.sgen.at[sidx, "bus"]) if sidx in trial.sgen.index else -1
            curtailed = curtail_sgen(trial, sidx, frac)
            new = run_powerflow(trial)
            accepted = new.is_safe or severity(new) < severity(result)
            if accepted:
                state, result = trial, new
                run.total_shed_mw += curtailed

            desc = f"curtail solar unit {sidx} (bus {bus}) by {frac * 100:.0f}% (−{curtailed:.2f} MW)"
            step = AgentStep("curtail_sgen", {"sgen_index": sidx, "fraction": frac}, desc,
                             accepted, result.n_violations, result.max_line_loading_pct,
                             reasoning=reasoning)
            run.steps.append(step)
            if on_step:
                on_step(step)
            if verbose:
                tag = "OK" if accepted else "rejected (no help)"
                print(f"  [{len(run.steps)}] {desc} -> {tag}; "
                      f"{result.n_violations} violations, max {result.max_line_loading_pct:.0f}%")

            verdict = "ACCEPTED" if accepted else "REJECTED (did not help, reverted)"
            tool_results.append({
                "type": "tool_result", "tool_use_id": tu.id,
                "content": f"Action {desc}: {verdict}.\n\n" + build_solar_observation(state, result),
            })
        messages.append({"role": "user", "content": tool_results})

    run.solved = result.is_safe
    run.final_result = result
    run.final_net = state
    run.final_cost = run.total_shed_mw * CURTAIL_COST_EUR_PER_MWH
    if not run.explanation:
        run.explanation = _final_explanation(client, messages, run.solved)
    return run
