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

from ..actions.curtail import curtail_sgen, curtailable_sgens
from ..agent.agent import AgentRun, AgentStep, severity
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
