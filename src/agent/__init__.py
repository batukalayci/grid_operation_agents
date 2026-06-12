"""The ReAct agent: observe violations, propose actions, solve, repeat.

The agent does NOT solve power-flow physics. It runs a reason-act loop that:
  1. observes the current violations (from the grid layer),
  2. proposes one action from a small fixed menu (actions package),
  3. applies it to a sandbox copy and asks the solver "better or worse?",
  4. keeps or discards it, and repeats until the grid is safe or it gives up,
  5. explains what it did.

STUB PACKAGE — interfaces only.
"""
