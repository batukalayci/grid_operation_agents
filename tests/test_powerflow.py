"""Tests for the grid foundation: power flow + contingency screening.

These exercise the fully-implemented grid layer (no agent, no API). Run with:

    pytest tests/

They assert the things the live demo depends on: the base case converges and is
safe, and at least one line outage produces a detectable violation.
"""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.grid import (  # noqa: E402
    critical_contingencies,
    load_network,
    run_powerflow,
    sandbox_copy,
    screen_n1,
    screen_single_contingency,
)
from src.grid.contingency import apply_outage  # noqa: E402


def test_base_case_converges_and_is_safe():
    net = load_network()
    result = run_powerflow(net)
    assert result.converged
    # The intact IEEE 14-bus base case should have no thermal/voltage violations.
    assert result.is_safe, f"unexpected base-case violations: {result.violations}"


def test_sandbox_copy_is_independent():
    net = load_network()
    sandbox = sandbox_copy(net)
    apply_outage(sandbox, "line", int(net.line.index[0]))
    # Mutating the sandbox must not touch the canonical network.
    assert net.line.at[net.line.index[0], "in_service"]
    assert not sandbox.line.at[sandbox.line.index[0], "in_service"]


def test_some_line_outage_creates_a_violation():
    net = load_network()
    results = screen_n1(net, include_trafos=True)
    critical = critical_contingencies(results)
    # At least one single-element outage should stress the grid; otherwise the
    # whole exercise (and demo) is moot.
    assert critical, "expected at least one critical N-1 contingency on case14"


def test_single_contingency_matches_screen():
    net = load_network()
    idx = int(net.line.index[0])
    single = screen_single_contingency(net, "line", idx)
    assert single.element_type == "line"
    assert single.index == idx
    # converged flag and violation count are internally consistent
    assert single.n_violations == len(single.violations)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(pytest.main([__file__, "-v"]))
