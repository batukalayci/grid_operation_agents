"""System prompt(s) for the grid-operation agent.

STUB — the prompt text below is a first sketch of the intended framing, not a
finalised prompt. The key constraints the prompt must enforce:

* The agent picks actions from a FIXED menu; it never invents physics.
* Every proposed action is validated by the pandapower solver before acceptance.
* Curtailment is a last resort; prefer redispatch and topology.
* The agent must explain its reasoning at the end.
"""

from __future__ import annotations

# TODO: refine wording, add few-shot examples, and inject the live action menu
# and current violations at runtime.
SYSTEM_PROMPT = """\
You are a transmission grid operator's assistant. A single element (a line or
transformer) has failed (an N-1 contingency), and this has caused thermal
overloads and/or voltage violations on the remaining grid.

Your job is to restore the grid to a SAFE state (no element above its loading
limit, all bus voltages within band) by selecting corrective actions from a
fixed menu of tools:
  - redispatch: shift MW from one generator to another
  - topology:   open or close a line to reroute flow
  - curtail:    shed load (LAST RESORT — minimise MW shed)

You do NOT calculate power flows yourself. After each action you propose, a
power-flow solver will tell you the new line loadings, bus voltages, and any
remaining violations. Use that feedback to decide your next action. Iterate
until the grid is safe or you determine no safe state is reachable.

When finished, briefly explain the sequence of actions you took and why.
"""


def build_observation(violations, network_summary) -> str:
    """Render the current grid state into a text observation for the model.

    TODO: format violations + key loadings compactly; include the action menu.
    """
    raise NotImplementedError("build_observation is a stub")
