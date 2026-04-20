"""Budget gate (port of §12).

Claude Code's ccusage -> OpenAI token projection via tiktoken.
Halts Phase 1 if projected cost exceeds $BUDGET_MAX env var (default $20).

Pricing is a moving target; we keep a config constant + env override.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

try:
    import tiktoken  # type: ignore
except ImportError:  # pragma: no cover
    tiktoken = None  # type: ignore


# GPT-5 pricing (placeholder — override via env; user said research latest).
# Per 1M tokens USD.
DEFAULT_PRICING = {
    "gpt-5": {"input": 2.50, "output": 10.00},
    "gpt-5-mini": {"input": 0.50, "output": 2.00},
    "gpt-5-nano": {"input": 0.15, "output": 0.60},
    "gpt-5-codex": {"input": 3.00, "output": 12.00},
}

BUDGET_MAX = float(os.environ.get("BUDGET_MAX", "20.0"))


@dataclass
class BudgetEstimate:
    projected_usd: float
    input_tokens: int
    output_tokens: int
    model: str
    within_budget: bool
    budget_max: float


def _encoding_for(model: str):
    if tiktoken is None:
        return None
    try:
        return tiktoken.encoding_for_model(model)
    except (KeyError, ValueError):
        try:
            return tiktoken.get_encoding("cl100k_base")
        except Exception:  # noqa: BLE001
            return None


def estimate_tokens(text: str, model: str = "gpt-5") -> int:
    enc = _encoding_for(model)
    if enc is None:
        # rough fallback: 4 chars/token
        return max(1, len(text) // 4)
    try:
        return len(enc.encode(text))
    except Exception:  # noqa: BLE001
        return max(1, len(text) // 4)


def project_cost(
    prompts: list[str],
    expected_output_per_prompt: int = 2000,
    model: str = "gpt-5",
    n_agents: int = 1,
) -> BudgetEstimate:
    """Sum input tokens across prompts, multiply by expected agents + output."""
    total_in = sum(estimate_tokens(p, model) for p in prompts) * n_agents
    total_out = expected_output_per_prompt * n_agents
    prices = DEFAULT_PRICING.get(model, DEFAULT_PRICING["gpt-5"])
    cost = (total_in / 1_000_000) * prices["input"] + (total_out / 1_000_000) * prices["output"]
    return BudgetEstimate(
        projected_usd=round(cost, 4),
        input_tokens=total_in,
        output_tokens=total_out,
        model=model,
        within_budget=cost <= BUDGET_MAX,
        budget_max=BUDGET_MAX,
    )


def gate_or_raise(estimate: BudgetEstimate) -> None:
    """§12 hard-reject equivalent."""
    if not estimate.within_budget:
        raise RuntimeError(
            f"BUDGET GATE FAILURE: projected ${estimate.projected_usd:.2f} "
            f"exceeds BUDGET_MAX ${estimate.budget_max:.2f} (model={estimate.model}, "
            f"in_tok={estimate.input_tokens}, out_tok={estimate.output_tokens}). "
            f"Set BUDGET_MAX env higher to override."
        )
