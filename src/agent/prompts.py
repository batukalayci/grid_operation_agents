"""System prompt and observation rendering for the grid-operation agent.

The prompt enforces the project's core constraints: the agent picks ONE action
per turn from a fixed menu, never computes physics itself, prefers cheap actions,
treats curtailment as a last resort, and explains its reasoning.
"""

from __future__ import annotations

from pandapower.auxiliary import pandapowerNet

from ..actions.cost import dispatch_cost
from ..actions.redispatch import generator_headroom
from ..actions.tap import transformer_taps
from ..grid.powerflow import PFResult

SYSTEM_PROMPT = """\
You are a transmission grid operator's assistant. A single element (a line or \
generator) has just failed, and the resulting power flow has left some lines \
overloaded (loaded above 100% of their rating) and/or some bus voltages out of \
band. Your job is to bring the grid back to a SAFE state — every line and \
transformer at or below 100% loading, all bus voltages within limits.

You do NOT calculate power flows. After every action you take, a power-flow \
solver re-computes the grid and tells you the new loadings, voltages, and \
remaining violations. Use that feedback to choose your next action.

You have three tools (a fixed menu):
  - set_generator_output: change a generator's MW setpoint. The slack bus \
rebalances automatically. Ramping an idle/cheap generator up pulls power off \
overloaded corridors. This is your primary, lowest-cost lever.
  - set_line_state: open or close a line to reroute flow. Free, but can overload \
another line or split the grid (you'll see non-convergence if it islands).
  - set_transformer_tap: move a transformer's tap changer. Mainly adjusts a bus \
voltage (and reactive flow) — use it for VOLTAGE violations, not thermal overloads.
  - shed_load: cut part of a load. This always helps but cuts customer demand, \
so it is a LAST RESORT — only use it if redispatch, switching and tap changes \
cannot fix the grid. Minimize the MW shed.
  - consult_opf: ask an optimal power-flow optimizer for the cheapest \
within-limits generator dispatch for the current grid. It returns recommended \
setpoints and the optimal cost (or that no feasible redispatch exists). It is a \
SECOND OPINION, not an order: it changes nothing, gives no reasoning, and cannot \
switch lines or shed load. You may follow its setpoints (via set_generator_output), \
adapt them, or override them.

Rules:
  - Take ONE action per turn, then wait for the solver's feedback.
  - Prefer the cheapest fix. Redispatch and switching before curtailment.
  - Feel free to consult_opf for a target dispatch, especially early — but you are \
the decision-maker. If you deviate from OPF (e.g. it is infeasible, or you prefer \
to switch a line or shed a little load), say so and say why.
  - If an action makes things worse, the solver will tell you and it will be \
reverted — try something else.
  - Your edge over a bare optimizer is EXPLANATION: for every action, briefly state \
why you chose it and how it compares to OPF's advice. When the grid is SAFE, stop \
calling tools and write a short plain-language summary a control-room operator could \
act on.
"""


def build_observation(net: pandapowerNet, result: PFResult, outage_label: str) -> str:
    """Render the current grid state into a compact text observation.

    Keep it small — only the violations, generator headroom, and available
    switching/shedding options — so each loop step stays cheap.
    """
    lines = [f"POST-CONTINGENCY STATE (failed element: {outage_label})", ""]

    if result.is_safe:
        lines.append("The grid is SAFE — no violations.")
        return "\n".join(lines)

    if not result.converged:
        lines.append("Power flow did NOT converge (the grid has split / lost supply).")
        return "\n".join(lines)

    lines.append(f"VIOLATIONS ({result.n_violations}):")
    for v in result.violations:
        lines.append(f"  - {v.label}")
    lines.append("")

    lines.append("GENERATORS (index: bus, output / min / max MW, ramp-up headroom):")
    for g in generator_headroom(net):
        lines.append(
            f"  gen {g.gen_idx}: bus {g.bus}, "
            f"{g.p_mw:.0f} / {g.min_p_mw:.0f} / {g.max_p_mw:.0f} MW, "
            f"+{g.up_mw:.0f} up / -{g.down_mw:.0f} down"
        )
    lines.append("")

    taps = transformer_taps(net)
    if taps:
        lines.append("TRANSFORMERS with tap changers (index: buses, tap pos / range, step):")
        for t in taps:
            lines.append(
                f"  trafo {t.trafo_idx}: bus {t.hv_bus}-{t.lv_bus}, "
                f"tap {t.tap_pos} (range {t.tap_min}..{t.tap_max}), step {t.tap_step_percent:.1f}%"
            )
        lines.append("")

    in_service_lines = [int(i) for i in net.line.index if net.line.at[i, "in_service"]]
    lines.append(f"LINES currently in service (may open/close): {in_service_lines}")

    loads = [
        f"load {int(i)} (bus {int(net.load.at[i, 'bus'])}, {float(net.load.at[i, 'p_mw']):.0f} MW)"
        for i in net.load.index
        if float(net.load.at[i, "p_mw"]) > 0
    ]
    lines.append(f"LOADS (shed only as last resort): {loads}")
    lines.append("")
    lines.append(f"Current generation cost: {dispatch_cost(net):.0f} EUR")
    return "\n".join(lines)
