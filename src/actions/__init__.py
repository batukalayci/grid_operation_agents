"""Action families the agent can choose from.

Each action takes a (sandbox) network and parameters, mutates it in place, and is
designed to be cheap to apply and undo. The agent selects an action, applies it
to a sandbox copy, then asks the power-flow solver whether things improved.

STUB MODULE — signatures and intended behaviour only.
"""
