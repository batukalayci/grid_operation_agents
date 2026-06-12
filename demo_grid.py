"""End-to-end smoke test of the grid foundation (no agent, no LLM).

Run this to confirm the foundation actually works:

    python demo_grid.py

It will:
  1. load the IEEE 14-bus network,
  2. run a base-case power flow and confirm it converges and is safe,
  3. run a full N-1 screen and list the contingencies that create violations,
  4. drill into one critical contingency and print the resulting overload(s).

This is the "apply a change -> solve -> what broke?" loop the agent will later
drive. Here we drive it by hand to prove the plumbing.
"""

from __future__ import annotations

from src.grid import (
    critical_contingencies,
    load_network,
    network_summary,
    run_powerflow,
    screen_n1,
)


def _rule(title: str) -> None:
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


def main() -> None:
    # 1) Load -------------------------------------------------------------------
    _rule("1. LOAD IEEE 14-BUS NETWORK")
    net = load_network()
    for k, v in network_summary(net).items():
        print(f"  {k:>16}: {v}")

    # 2) Base-case power flow ---------------------------------------------------
    _rule("2. BASE-CASE POWER FLOW")
    base = run_powerflow(net)
    print(f"  converged       : {base.converged}")
    print(f"  safe (no viol.) : {base.is_safe}")
    print(f"  max line loading: {base.max_line_loading_pct:.1f}%")
    print(f"  max trafo load. : {base.max_trafo_loading_pct:.1f}%")
    if base.violations:
        print("  base-case violations:")
        for v in base.violations:
            print(f"    - {v}")

    # 3) Full N-1 screen --------------------------------------------------------
    _rule("3. N-1 CONTINGENCY SCREEN (drop each branch, re-solve)")
    results = screen_n1(net)
    critical = critical_contingencies(results)
    print(f"  screened {len(results)} single-element outages")
    print(f"  {len(critical)} of them leave the grid UNSAFE:\n")
    for r in critical:
        if not r.converged:
            print(f"    ! {r.label:<24} -> NON-CONVERGENCE (islanding)")
        else:
            print(f"    ! {r.label:<24} -> {r.n_violations} violation(s)")

    # 4) Drill into one critical contingency -----------------------------------
    _rule("4. DETAIL: ONE CRITICAL CONTINGENCY")
    # Prefer a converged-but-violating case so we can show concrete overloads.
    detail = next((r for r in critical if r.converged), None)
    if detail is None:
        detail = critical[0] if critical else None

    if detail is None:
        print("  No critical contingency found (unexpected for case14).")
        return

    print(f"  Outaged element: {detail.label}")
    print(f"  Converged after outage: {detail.converged}")
    print(f"  Resulting violations ({detail.n_violations}):")
    for v in detail.violations:
        print(f"    - {v}")

    _rule("DONE — foundation works: load -> power flow -> outage -> detect overload")


if __name__ == "__main__":
    main()
