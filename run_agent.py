"""MVP runner: watch the agent fix one N-1 contingency, then benchmark vs OPF.

Usage:
    python run_agent.py                 # default: line 0 outage, greedy if no key
    python run_agent.py line 5          # a specific contingency
    python run_agent.py --greedy        # force the rule-based policy (no API key)

The agent uses Claude when ANTHROPIC_API_KEY is set (in your environment or a
.env file); otherwise it falls back to the deterministic greedy policy so you can
still watch the full loop run for free.
"""

from __future__ import annotations

import os
import sys

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass

from src.agent.agent import solve_contingency
from src.baseline.opf import solve_opf
from src.grid import load_network


def _rule(title: str) -> None:
    print("\n" + "=" * 68 + f"\n{title}\n" + "=" * 68)


def main(argv: list[str]) -> None:
    args = [a for a in argv if not a.startswith("--")]
    flags = [a for a in argv if a.startswith("--")]

    element_type = args[0] if len(args) > 0 else "line"
    index = int(args[1]) if len(args) > 1 else 0

    have_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    policy = "greedy" if ("--greedy" in flags or not have_key) else "llm"

    net = load_network()

    _rule(f"CONTINGENCY: {element_type} {index}   |   policy: {policy.upper()}")
    if policy == "greedy" and not have_key:
        print("(No ANTHROPIC_API_KEY found — running the deterministic rule-based policy.\n"
              " Set ANTHROPIC_API_KEY in .env to watch the LLM agent instead.)")

    _rule("AGENT SOLVING (apply action -> solver checks -> keep if better)")
    run = solve_contingency(net, element_type, index, policy=policy)

    _rule("RESULT")
    print(f"  outage           : {run.outage_label}")
    print(f"  solved (safe)    : {run.solved}")
    print(f"  solver calls     : {run.n_solver_calls}")
    print(f"  load shed        : {run.total_shed_mw:.1f} MW")
    print(f"  agent cost       : {run.final_cost:.0f} EUR")
    print(f"\n  explanation:\n    {run.explanation}")

    _rule("BENCHMARK vs OPF (the optimal baseline)")
    opf = solve_opf(net, element_type, index)
    if not opf.feasible:
        print("  OPF: infeasible (no within-limits dispatch exists for this outage).")
    else:
        print(f"  OPF optimal cost : {opf.total_cost:.0f} EUR")
        if run.solved and opf.total_cost > 0:
            ratio = run.final_cost / opf.total_cost
            print(f"  agent / optimum  : {ratio:.2f}x  "
                  f"({(ratio - 1) * 100:+.0f}% vs the cheapest possible fix)")
        elif not run.solved:
            print("  (agent did not reach a safe state, so cost is not comparable)")


if __name__ == "__main__":
    main(sys.argv[1:])
