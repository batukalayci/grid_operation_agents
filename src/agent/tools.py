"""Tool definitions (Anthropic tool-use schemas) for the 3 action families,
and the dispatcher that applies a tool call to a sandbox network.

Each tool maps 1:1 to a function in the ``actions`` package. The agent loop
applies the call to a sandbox copy, then re-solves to judge it.
"""

from __future__ import annotations

from typing import Any

from pandapower.auxiliary import pandapowerNet

from ..actions.curtail import curtail_load
from ..actions.redispatch import set_gen_p
from ..actions.tap import set_transformer_tap
from ..actions.topology import set_line_state

# Anthropic tool-use schemas. Kept small and enumerable so the action space is
# fixed. These are passed as `tools=` to the Messages API.
TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "set_generator_output",
        "description": (
            "Set a generator's active-power output in MW. The slack bus rebalances "
            "automatically, so this keeps supply and demand matched. Ramping a cheap "
            "or idle generator up relieves overloaded lines. Primary, lowest-cost lever."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "gen_index": {"type": "integer", "description": "Generator index"},
                "target_mw": {"type": "number", "description": "New output in MW (clamped to limits)"},
            },
            "required": ["gen_index", "target_mw"],
        },
    },
    {
        "name": "set_line_state",
        "description": (
            "Open (in_service=false) or close (in_service=true) a line to reroute flow. "
            "Free, but may overload another line or split the grid."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "line_index": {"type": "integer"},
                "in_service": {"type": "boolean"},
            },
            "required": ["line_index", "in_service"],
        },
    },
    {
        "name": "set_transformer_tap",
        "description": (
            "Move a transformer's tap changer to a new position. Adjusts the voltage on "
            "one side and the reactive-power flow — mainly a tool for fixing voltage "
            "violations, not thermal overloads. Only some transformers have a tap changer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "trafo_index": {"type": "integer"},
                "tap_pos": {"type": "integer", "description": "New tap position (clamped to range)"},
            },
            "required": ["trafo_index", "tap_pos"],
        },
    },
    {
        "name": "shed_load",
        "description": (
            "Shed a fraction of a load (cut customer demand). LAST RESORT — only when "
            "redispatch, switching, and tap changes cannot fix the grid. Minimize the fraction."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "load_index": {"type": "integer"},
                "fraction": {"type": "number", "description": "Fraction to shed, 0-1"},
            },
            "required": ["load_index", "fraction"],
        },
    },
    {
        "name": "consult_opf",
        "description": (
            "Ask the OPF optimizer for the cheapest within-limits GENERATOR dispatch for "
            "the current grid. Returns its recommended setpoints and optimal cost, or that "
            "no feasible redispatch exists. This is ADVISORY only — it does NOT change the "
            "grid. Use it as a second opinion: follow its setpoints (via set_generator_output), "
            "adapt them, or override them — and explain your decision. OPF gives the optimum "
            "but no reasoning and cannot shed load or switch lines; you can do all three."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
]


def apply_tool(net: pandapowerNet, tool_name: str, tool_input: dict[str, Any]) -> tuple[str, float]:
    """Apply a tool call to ``net`` (a sandbox), in place.

    Returns
    -------
    (description, shed_mw)
        A short human-readable description of the action, and MW of load shed
        (0.0 for non-curtailment actions, for cost accounting).
    """
    if tool_name == "set_generator_output":
        applied = set_gen_p(net, int(tool_input["gen_index"]), float(tool_input["target_mw"]))
        return f"set generator {tool_input['gen_index']} to {applied:.0f} MW", 0.0

    if tool_name == "set_line_state":
        state = bool(tool_input["in_service"])
        set_line_state(net, int(tool_input["line_index"]), state)
        verb = "closed" if state else "opened"
        return f"{verb} line {tool_input['line_index']}", 0.0

    if tool_name == "set_transformer_tap":
        applied = set_transformer_tap(net, int(tool_input["trafo_index"]), int(tool_input["tap_pos"]))
        return f"set transformer {tool_input['trafo_index']} tap to position {applied}", 0.0

    if tool_name == "shed_load":
        shed = curtail_load(net, int(tool_input["load_index"]), float(tool_input["fraction"]))
        return f"shed {shed:.1f} MW from load {tool_input['load_index']}", shed

    raise ValueError(f"Unknown tool {tool_name!r}")
