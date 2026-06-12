"""Tool definitions exposing the 3 action families to the Anthropic API.

These are the Anthropic "tool use" schemas the agent chooses among. Each maps to
a function in the ``actions`` package, applied to a sandbox network and then
validated by the power-flow solver.

STUB — schemas sketched, dispatch not wired up.
"""

from __future__ import annotations

from typing import Any

from pandapower.auxiliary import pandapowerNet

# Anthropic tool-use schema sketches. The agent loop will pass these as the
# ``tools`` argument to the Messages API. Shapes are intentionally small so the
# action space stays fixed and enumerable.
TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "redispatch",
        "description": "Shift active power (MW) from one generator to another, keeping supply balanced.",
        "input_schema": {
            "type": "object",
            "properties": {
                "gen_up": {"type": "integer", "description": "Index of generator to ramp up"},
                "gen_down": {"type": "integer", "description": "Index of generator to ramp down"},
                "delta_mw": {"type": "number", "description": "MW to move (> 0)"},
            },
            "required": ["gen_up", "gen_down", "delta_mw"],
        },
    },
    {
        "name": "set_line_state",
        "description": "Open or close a single line to reroute flow.",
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
        "name": "curtail_load",
        "description": "Shed a fraction of a load (last resort).",
        "input_schema": {
            "type": "object",
            "properties": {
                "load_index": {"type": "integer"},
                "fraction": {"type": "number", "description": "Fraction to shed in [0, 1]"},
            },
            "required": ["load_index", "fraction"],
        },
    },
]


def dispatch_tool(net: pandapowerNet, tool_name: str, tool_input: dict[str, Any]) -> Any:
    """Apply a tool call from the model to ``net`` by routing to the action fns.

    TODO: map tool_name -> actions.{redispatch,topology,curtail} and return a
    structured result the loop can feed back to the model.
    """
    raise NotImplementedError("dispatch_tool is a stub")
