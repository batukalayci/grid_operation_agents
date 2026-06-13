"""The ReAct control loop: observe -> propose action -> apply to sandbox ->
solve -> keep if better -> repeat until safe, then explain.

Two "policies" decide the next action, sharing the exact same apply/solve/accept
machinery:
  - LLMPolicy: Claude picks the action via tool use (the real agent).
  - GreedyPolicy: a deterministic rule-based chooser (the "rule-based baseline"
    from the slide) — also lets the loop run with no API key, for free.

The loop is what the slide asks for: an agent that takes an overloaded grid back
to safe, low-cost, narrating its reasoning, then is benchmarked against OPF.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from pandapower.auxiliary import pandapowerNet

from ..actions.cost import solution_cost
from ..actions.redispatch import generator_headroom
from ..baseline.opf import opf_advice
from ..grid.contingency import apply_outage, _element_label
from ..grid.network import sandbox_copy
from ..grid.powerflow import PFResult, run_powerflow
from .prompts import SYSTEM_PROMPT, build_observation
from .tools import TOOL_DEFINITIONS, apply_tool

MODEL = "claude-opus-4-8"


@dataclass
class AgentStep:
    """One iteration of the loop, recorded for metrics + explanation."""

    action_name: str
    action_input: dict[str, Any]
    description: str
    accepted: bool
    n_violations_after: int
    max_loading_after: float
    reasoning: str = ""
    opf_advice: str = ""  # for consult_opf steps: the OPF recommendation text shown


@dataclass
class AgentRun:
    """Full record of an agent solving one contingency."""

    outage_label: str
    solved: bool
    steps: list[AgentStep] = field(default_factory=list)
    explanation: str = ""
    total_shed_mw: float = 0.0
    final_cost: float = 0.0
    final_result: PFResult | None = None
    final_net: pandapowerNet | None = None

    @property
    def n_solver_calls(self) -> int:
        return len(self.steps)

    @property
    def n_opf_consults(self) -> int:
        """How many times the agent consulted OPF (advisory, no grid change)."""
        return sum(1 for s in self.steps if s.action_name == "consult_opf")

    @property
    def n_actions(self) -> int:
        """Real grid actions taken (excludes advisory OPF consultations)."""
        return sum(1 for s in self.steps if s.action_name != "consult_opf")


def severity(result: PFResult) -> float:
    """Scalar 'how unsafe' score — lower is better, 0 == safe.

    Sums thermal overshoot (loading% above limit) and voltage-band excess.
    Non-convergence is treated as maximally bad.
    """
    if not result.converged:
        return 1e9
    score = 0.0
    for v in result.violations:
        if v.kind in ("line_overload", "trafo_overload"):
            score += v.value - v.limit          # percent over the thermal limit
        else:                                    # under/over-voltage, in pu -> scaled
            score += abs(v.value - v.limit) * 100.0
    return score


def _prepare_contingency(net: pandapowerNet, element_type: str, index: int) -> tuple[pandapowerNet, str]:
    """Return a sandboxed post-contingency network and the outage label."""
    label = _element_label(net, element_type, index)
    state = sandbox_copy(net)
    apply_outage(state, element_type, index)
    return state, label


# --------------------------------------------------------------------------- #
# Greedy / rule-based policy (no LLM) — also the benchmark baseline.
# --------------------------------------------------------------------------- #

def _greedy_candidates(net: pandapowerNet) -> list[tuple[str, dict[str, Any]]]:
    """Enumerate a small set of candidate actions to try this step."""
    cands: list[tuple[str, dict[str, Any]]] = []
    step_mw = 20.0
    for g in generator_headroom(net):
        if g.up_mw > 0:
            cands.append(("set_generator_output", {"gen_index": g.gen_idx, "target_mw": g.p_mw + step_mw}))
        if g.down_mw > 0:
            cands.append(("set_generator_output", {"gen_index": g.gen_idx, "target_mw": g.p_mw - step_mw}))
    return cands


def _greedy_choose(state: pandapowerNet, current: PFResult) -> tuple[str, dict[str, Any]] | None:
    """Pick the candidate action that most reduces severity (1-step lookahead)."""
    best = None
    best_sev = severity(current)
    for name, inp in _greedy_candidates(state):
        trial = sandbox_copy(state)
        apply_tool(trial, name, inp)
        sev = severity(run_powerflow(trial))
        if sev < best_sev:
            best_sev, best = sev, (name, inp)
    return best


# --------------------------------------------------------------------------- #
# The shared loop
# --------------------------------------------------------------------------- #

def solve_contingency(
    net: pandapowerNet,
    element_type: str,
    index: int,
    policy: str = "llm",
    max_steps: int = 8,
    api_key: str | None = None,
    verbose: bool = True,
    on_step=None,
) -> AgentRun:
    """Run the ReAct agent to restore the grid after a contingency.

    Parameters
    ----------
    policy:
        "llm" (Claude chooses actions) or "greedy" (deterministic baseline).
    max_steps:
        Hard iteration cap — the single most important token/runaway guard.
    on_step:
        Optional callback ``on_step(AgentStep)`` invoked after each step is
        recorded — used by the UI to render the loop live.
    """
    state, label = _prepare_contingency(net, element_type, index)
    run = AgentRun(outage_label=label, solved=False)

    if policy == "greedy":
        return _solve_greedy(state, label, run, max_steps, verbose, on_step)
    return _solve_llm(state, label, run, max_steps, api_key, verbose, on_step)


def _accept(prev: PFResult, new: PFResult) -> bool:
    """Keep an action if it strictly reduces severity (or reaches safe)."""
    return new.is_safe or severity(new) < severity(prev)


def _solve_greedy(state, label, run, max_steps, verbose, on_step=None) -> AgentRun:
    result = run_powerflow(state)
    for _ in range(max_steps):
        if result.is_safe:
            break
        choice = _greedy_choose(state, result)
        if choice is None:
            break  # no improving action found
        name, inp = choice
        desc, shed = apply_tool(state, name, inp)
        result = run_powerflow(state)
        run.total_shed_mw += shed
        step = AgentStep(name, inp, desc, True, result.n_violations,
                         result.max_line_loading_pct,
                         reasoning="greedy: largest severity reduction")
        run.steps.append(step)
        if on_step:
            on_step(step)
        if verbose:
            print(f"  [{len(run.steps)}] {desc} -> {result.n_violations} violations, "
                  f"max {result.max_line_loading_pct:.0f}%")
    run.solved = result.is_safe
    run.final_result = result
    run.final_net = state
    run.final_cost = solution_cost(state, run.total_shed_mw)
    run.explanation = (
        f"Rule-based: reached a {'safe' if run.solved else 'still-unsafe'} grid in "
        f"{run.n_solver_calls} redispatch steps."
    )
    return run


def _solve_llm(state, label, run, max_steps, api_key, verbose, on_step=None) -> AgentRun:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
    result = run_powerflow(state)

    # Stable prefix (system + tools) is cached; only the rolling messages change.
    system = [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}]
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": build_observation(state, result, label)}
    ]

    for _ in range(max_steps):
        if result.is_safe:
            break

        response = client.messages.create(
            model=MODEL,
            max_tokens=4000,
            thinking={"type": "adaptive", "display": "summarized"},
            system=system,
            tools=TOOL_DEFINITIONS,
            tool_choice={"type": "auto", "disable_parallel_tool_use": True},
            messages=messages,
        )
        messages.append({"role": "assistant", "content": response.content})

        # The model's rationale may be in visible text and/or summarized thinking
        # blocks — capture both so the UI can show why it chose each action.
        text_parts = [b.text for b in response.content if b.type == "text" and b.text.strip()]
        think_parts = [
            b.thinking for b in response.content
            if b.type == "thinking" and getattr(b, "thinking", "").strip()
        ]
        reasoning = " ".join(p.strip() for p in text_parts).strip()
        if not reasoning:
            reasoning = " ".join(p.strip() for p in think_parts).strip()
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            run.explanation = reasoning  # the model decided it's done / explaining
            break

        tool_results = []
        for tu in tool_uses:
            # consult_opf is advisory: it reads the current grid and returns the
            # OPF optimum, but changes nothing — so it bypasses the apply/solve/
            # accept machinery. The agent decides what to do with the advice next.
            if tu.name == "consult_opf":
                advice = opf_advice(state)
                step = AgentStep(tu.name, {}, "consulted the OPF optimizer", True,
                                 result.n_violations, result.max_line_loading_pct,
                                 reasoning=reasoning, opf_advice=advice)
                run.steps.append(step)
                if on_step:
                    on_step(step)
                if verbose:
                    print(f"  [{len(run.steps)}] consulted OPF (advisory)")
                tool_results.append({"type": "tool_result", "tool_use_id": tu.id,
                                     "content": advice})
                continue

            trial = sandbox_copy(state)
            desc, shed = apply_tool(trial, tu.name, dict(tu.input))
            new = run_powerflow(trial)
            accepted = _accept(result, new)
            if accepted:
                state, result = trial, new
                run.total_shed_mw += shed

            step = AgentStep(tu.name, dict(tu.input), desc, accepted,
                             result.n_violations, result.max_line_loading_pct,
                             reasoning=reasoning)
            run.steps.append(step)
            if on_step:
                on_step(step)
            if verbose:
                tag = "OK" if accepted else "rejected (worse)"
                print(f"  [{len(run.steps)}] {desc} -> {tag}; "
                      f"{result.n_violations} violations, max {result.max_line_loading_pct:.0f}%")

            verdict = "ACCEPTED" if accepted else "REJECTED (made the grid worse, reverted)"
            feedback = (f"Action {desc}: {verdict}.\n\n"
                        + build_observation(state, result, label))
            tool_results.append({"type": "tool_result", "tool_use_id": tu.id, "content": feedback})

        messages.append({"role": "user", "content": tool_results})

    run.solved = result.is_safe
    run.final_result = result
    run.final_net = state
    run.final_cost = solution_cost(state, run.total_shed_mw)
    if not run.explanation:
        run.explanation = _final_explanation(client, messages, run.solved)
    return run


def _final_explanation(client, messages, solved) -> str:
    """Ask the model for a short closing summary of what it did and why."""
    ask = ("The grid is now safe." if solved else
           "You could not fully fix the grid within the step limit.") + \
          " In 2-4 sentences, summarize the actions you took and why, for a grid operator."
    response = client.messages.create(
        model=MODEL,
        max_tokens=1000,
        messages=messages + [{"role": "user", "content": ask}],
    )
    return " ".join(b.text for b in response.content if b.type == "text").strip()
