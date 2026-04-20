"""Cop-spawning helper — parallel agent launches via openai-agents SDK.

Port of Claude Code Task tool -> openai-agents Agent + Runner.run.
Each cop is an Agent instance. Parallel spawns via asyncio.gather.

Dependencies:
    openai-agents>=0.0.12
    openai>=1.40.0
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

# openai-agents SDK — imported lazily so module loads without SDK installed
# (lets `gptpolice --help`, `doctor`, `list` work on a bare system).
Agent = None  # type: ignore[assignment]
Runner = None  # type: ignore[assignment]


def _load_sdk() -> None:
    global Agent, Runner
    if Agent is not None and Runner is not None:
        return
    try:
        from agents import Agent as _A, Runner as _R  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise ImportError(
            "openai-agents SDK not installed. `pip install openai-agents`"
        ) from e
    Agent, Runner = _A, _R


from .state import TaskState, atomic_write, clear_pending_launch, set_pending_launch


# --- model config ---------------------------------------------------------
# User instruction: research model IDs, fallback to `gpt-5` generic.
# Config constants at top so easy swap.
DEFAULT_COP_MODEL = os.environ.get("GPTPOLICE_COP_MODEL", "gpt-5")
DEFAULT_TCOP_MODEL = os.environ.get("GPTPOLICE_TCOP_MODEL", "gpt-5")
DEFAULT_DRAFT_MODEL = os.environ.get("GPTPOLICE_DRAFT_MODEL", "gpt-5")
MAX_TURNS = int(os.environ.get("GPTPOLICE_MAX_TURNS", "20"))


# --- verdict parsing ------------------------------------------------------

VERDICT_PASS = "PASS"
VERDICT_REJECT = "REJECT"
VERDICT_PREFLIGHT_FAIL = "PRE-FLIGHT FAILED"

_VERDICT_RE = re.compile(
    r"^\s*VERDICT:\s*(PASS|REJECT|PRE-FLIGHT\s+FAILED.*)\s*$",
    re.MULTILINE | re.IGNORECASE,
)
_CRITICAL_RE = re.compile(r"^\s*Severity:\s*CRITICAL\s*$", re.MULTILINE | re.IGNORECASE)


@dataclass
class CopResult:
    name: str
    cycle: int
    verdict: str  # "PASS" | "REJECT" | "PRE-FLIGHT FAILED"
    has_critical: bool
    raw_output: str
    audit_path: str
    elapsed_sec: float
    error: str | None = None


def parse_verdict(text: str) -> tuple[str, bool]:
    """Extract verdict + critical flag from cop output."""
    m = _VERDICT_RE.search(text or "")
    if not m:
        return VERDICT_REJECT, True  # no verdict = fail closed
    v = m.group(1).upper().strip()
    if v.startswith("PASS"):
        verdict = VERDICT_PASS
    elif v.startswith("PRE-FLIGHT"):
        verdict = VERDICT_PREFLIGHT_FAIL
    else:
        verdict = VERDICT_REJECT
    crit = bool(_CRITICAL_RE.search(text or "")) and verdict == VERDICT_REJECT
    return verdict, crit


# --- cop launch -----------------------------------------------------------


def _build_agent(name: str, instructions: str, model: str):
    _load_sdk()
    return Agent(name=name, instructions=instructions, model=model)


async def _run_one_cop(
    state: TaskState,
    name: str,
    briefing: str,
    cycle: int,
    model: str,
) -> CopResult:
    start = time.time()
    audit_path = os.path.join(state.audit_dir, f"police-{name}-cycle-{cycle}.md")
    set_pending_launch(state, name, cycle)

    err: str | None = None
    raw = ""
    try:
        _load_sdk()
        agent = _build_agent(f"Police{name}", briefing, model)
        # openai-agents Runner.run is async; input is the prompt body.
        # We put all context in instructions so input is a simple kickoff.
        result = await Runner.run(
            starting_agent=agent,
            input="Execute the review per instructions. Return your full verdict.",
            max_turns=MAX_TURNS,
        )
        raw = getattr(result, "final_output", None) or str(result)
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
        raw = f"VERDICT: REJECT\n[LAUNCH ERROR] {err}\n"

    elapsed = time.time() - start
    verdict, crit = parse_verdict(raw)

    # Persist audit verbatim (§15).
    Path(state.audit_dir).mkdir(parents=True, exist_ok=True)
    with open(audit_path, "w", encoding="utf-8") as f:
        f.write(f"# Police {name} — cycle {cycle}\n")
        f.write(f"Task: {state.task_id}\n")
        f.write(f"Model: {model}\n")
        f.write(f"Elapsed: {elapsed:.2f}s\n")
        f.write(f"Verdict: {verdict}\n")
        f.write(f"Critical: {crit}\n")
        if err:
            f.write(f"Error: {err}\n")
        f.write("\n---\n\n")
        f.write(raw)

    state.global_agent_count += 1
    state.last_verdicts[name] = verdict
    clear_pending_launch(state)

    return CopResult(
        name=name,
        cycle=cycle,
        verdict=verdict,
        has_critical=crit,
        raw_output=raw,
        audit_path=audit_path,
        elapsed_sec=elapsed,
        error=err,
    )


async def run_cops_parallel(
    state: TaskState,
    cops: Sequence[tuple[str, str]],
    cycle: int,
    model: str = DEFAULT_COP_MODEL,
) -> list[CopResult]:
    """Launch multiple cops concurrently. Returns in submission order.

    cops: [(name, briefing_text), ...]
    """
    coros = [_run_one_cop(state, name, brief, cycle, model) for name, brief in cops]
    return await asyncio.gather(*coros)


async def run_tcop(
    state: TaskState,
    name: str,
    briefing: str,
    cycle: int,
    model: str = DEFAULT_TCOP_MODEL,
) -> CopResult:
    """Tiebreaker cop — identical mechanism, different model constant."""
    return await _run_one_cop(state, name, briefing, cycle, model)


async def run_draft_agent(
    state: TaskState,
    name: str,
    instructions: str,
    user_prompt: str,
    model: str = DEFAULT_DRAFT_MODEL,
) -> str:
    """Run a single agent for draft generation (not a cop). Returns text."""
    _load_sdk()
    agent = _build_agent(name, instructions, model)
    try:
        result = await Runner.run(
            starting_agent=agent,
            input=user_prompt,
            max_turns=MAX_TURNS,
        )
        return getattr(result, "final_output", None) or str(result)
    except Exception as e:  # noqa: BLE001
        return f"[DRAFT ERROR] {type(e).__name__}: {e}"


# sync convenience for CLI entry
def run_sync(coro: Any) -> Any:
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():  # pragma: no cover
            return asyncio.run_coroutine_threadsafe(coro, loop).result()
    except RuntimeError:
        pass
    return asyncio.run(coro)
