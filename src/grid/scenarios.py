"""Bad-state generators: turn the calm base grid into something to remediate.

The agent's job is to fix *unsafe* grids, so we need a reliable supply of unsafe
grids. There are two sources, and this module provides the noise-based one
(N-1 outages live in :mod:`contingency`):

1. **Noise injection** (here): randomly perturb demand (and optionally
   generation) until the power flow shows overloads / voltage violations. Models
   a heavy-demand or high-variability moment. Tunable difficulty, reproducible
   via a seed.
2. **N-1 outage** (``contingency.screen_n1``): drop a single line/trafo/gen.

You can also combine them — apply noise, *then* drop an element — for harder,
more realistic contingencies (a stressed grid losing a component).

Every scenario is built on a sandbox copy; the canonical base net is never
mutated. Scenarios are seeded so a given scenario is reproducible — essential
for replaying a demo and for benchmarking the agent vs OPF on the *same* state.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pandapower.auxiliary import pandapowerNet

from .contingency import apply_outage, _element_label
from .network import sandbox_copy
from .powerflow import PFResult, run_powerflow

# Escalating perturbation strengths. We start gentle and only crank up if the
# grid refuses to break — keeps scenarios as physically plausible as possible.
DEFAULT_SPREADS = (0.30, 0.50, 0.70)


@dataclass
class Scenario:
    """A concrete unsafe grid state for the agent to remediate.

    Attributes
    ----------
    name:
        Short identifier (e.g. ``"noise#7"`` or ``"n1:line 5 (bus 2-3)"``).
    net:
        The prepared bad-state network (a sandbox copy, safe to mutate further).
    result:
        The :class:`PFResult` for this state — its violations are the problem.
    description:
        Human-readable summary of how the state was created, for narration.
    seed:
        The RNG seed used (``None`` for deterministic, noise-free scenarios).
    """

    name: str
    net: pandapowerNet
    result: PFResult
    description: str
    seed: int | None = None

    @property
    def is_unsafe(self) -> bool:
        return not self.result.is_safe


def inject_load_noise(
    net: pandapowerNet,
    rng: np.random.Generator,
    spread: float = 0.30,
    scale_generation: bool = False,
) -> None:
    """Randomly scale each load up/down to stress the grid, in place.

    Each load's active and reactive power is multiplied by an independent random
    factor drawn uniformly from ``[1 - spread, 1 + spread]``. Pushing demand up
    forces more power through the lines, which is what creates overloads.

    Parameters
    ----------
    net:
        Sandbox network to perturb (not the canonical base net).
    rng:
        A seeded NumPy generator, so the perturbation is reproducible.
    spread:
        Half-width of the multiplicative noise band (0.30 == ±30%).
    scale_generation:
        If True, also nudge dispatchable generator setpoints by the same kind of
        noise. Off by default — letting the slack absorb the extra demand is the
        simplest way to provoke overloads.
    """
    n_load = len(net.load)
    if n_load:
        factors = rng.uniform(1.0 - spread, 1.0 + spread, size=n_load)
        net.load["p_mw"] = net.load["p_mw"].to_numpy() * factors
        net.load["q_mvar"] = net.load["q_mvar"].to_numpy() * factors

    if scale_generation and len(net.gen):
        g = rng.uniform(1.0 - spread, 1.0 + spread, size=len(net.gen))
        net.gen["p_mw"] = net.gen["p_mw"].to_numpy() * g


def make_noise_scenario(
    base_net: pandapowerNet,
    seed: int,
    spreads: tuple[float, ...] = DEFAULT_SPREADS,
    name: str | None = None,
    **pf_kwargs,
) -> Scenario | None:
    """Build one congested scenario by injecting load noise.

    Escalates through ``spreads`` until the perturbed grid both **converges** and
    shows at least one violation. Returns ``None`` if even the strongest spread
    fails to produce a usable (converged-but-unsafe) state.

    Returns
    -------
    Scenario | None
        A reproducible unsafe scenario, or ``None`` if the grid stayed safe or
        only ever collapsed (non-convergence) under the given spreads.
    """
    rng = np.random.default_rng(seed)
    for spread in spreads:
        net = sandbox_copy(base_net)
        inject_load_noise(net, rng, spread=spread)
        result = run_powerflow(net, **pf_kwargs)
        if result.converged and result.violations:
            return Scenario(
                name=name or f"noise#{seed}",
                net=net,
                result=result,
                description=(
                    f"Load noise (±{spread:.0%}, seed {seed}) → "
                    f"{result.n_violations} violation(s), "
                    f"max line loading {result.max_line_loading_pct:.0f}%"
                ),
                seed=seed,
            )
    return None


def make_n1_scenario(
    base_net: pandapowerNet,
    element_type: str,
    index: int,
    noise_seed: int | None = None,
    spread: float = 0.30,
    **pf_kwargs,
) -> Scenario:
    """Build a scenario by dropping one element, optionally on a noisy base.

    With ``noise_seed=None`` this is a pure N-1 outage. With a seed, load noise is
    injected *first* (a stressed grid) and *then* the element is tripped — a
    harder, more realistic contingency.
    """
    net = sandbox_copy(base_net)
    descr_prefix = ""
    if noise_seed is not None:
        inject_load_noise(net, np.random.default_rng(noise_seed), spread=spread)
        descr_prefix = f"load noise (±{spread:.0%}, seed {noise_seed}) + "

    label = _element_label(net, element_type, index)
    apply_outage(net, element_type, index)
    result = run_powerflow(net, **pf_kwargs)

    return Scenario(
        name=f"n1:{label}",
        net=net,
        result=result,
        description=(
            f"{descr_prefix}outage of {label} → "
            + ("NON-CONVERGENCE (islanding)" if not result.converged
               else f"{result.n_violations} violation(s)")
        ),
        seed=noise_seed,
    )


def generate_scenario_library(
    base_net: pandapowerNet,
    n_scenarios: int = 10,
    start_seed: int = 0,
    spreads: tuple[float, ...] = DEFAULT_SPREADS,
    **pf_kwargs,
) -> list[Scenario]:
    """Generate a reproducible library of noise-based congested scenarios.

    Tries consecutive seeds starting at ``start_seed`` and keeps the ones that
    produce a usable unsafe state, until ``n_scenarios`` are collected or the
    seed budget (``10 * n_scenarios`` attempts) is exhausted.
    """
    library: list[Scenario] = []
    seed = start_seed
    max_attempts = 10 * n_scenarios
    attempts = 0
    while len(library) < n_scenarios and attempts < max_attempts:
        scenario = make_noise_scenario(base_net, seed=seed, spreads=spreads, **pf_kwargs)
        if scenario is not None:
            library.append(scenario)
        seed += 1
        attempts += 1
    return library


if __name__ == "__main__":  # pragma: no cover - manual smoke test
    from .network import load_network

    base = load_network()
    print("Generating noise-based scenario library...")
    lib = generate_scenario_library(base, n_scenarios=5)
    for s in lib:
        print(f"  {s.name:<10} | {s.description}")
    print("\nNoise + N-1 (stressed grid losing line 5):")
    s = make_n1_scenario(base, "line", 5, noise_seed=42)
    print(f"  {s.name} | {s.description}")
