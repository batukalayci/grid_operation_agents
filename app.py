"""Streamlit demo UI.

Intended flow:
  1. Load the IEEE 14-bus network and show the base-case grid.
  2. Let the user pick a contingency (a line/trafo to trip) from the N-1 screen.
  3. Show the resulting violations.
  4. Run the agent and stream its ReAct steps (action -> solver feedback).
  5. Show the final safe grid + the agent's explanation, and compare to OPF.

STUB — layout sketched with TODOs; wires into the (stubbed) agent later.

Run with:  streamlit run app.py
"""

from __future__ import annotations

# NOTE: imports kept light so this file can be inspected without Streamlit
# installed. Uncomment as the UI is built out.
# import streamlit as st
# from src.grid import load_network, screen_n1, critical_contingencies, run_powerflow
# from src.agent.agent import solve_contingency
# from src.baseline.opf import solve_opf
# from src.viz.plot import plot_network


def main() -> None:
    """Entry point for the Streamlit app.

    TODO
    ----
    * st.title + intro blurb framing the agent vs solver split.
    * Sidebar: choose network (case14), voltage/loading limits.
    * Run N-1 screen; present critical contingencies in a selectbox.
    * On selection: plot post-contingency grid + violations table.
    * Button "Let the agent fix it" -> solve_contingency, stream AgentSteps.
    * Final panel: safe grid, explanation, agent-vs-OPF metrics.
    """
    raise NotImplementedError("Streamlit app is a stub")


if __name__ == "__main__":
    main()
