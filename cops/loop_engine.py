"""Universal loop threshold + T-cop auto-pass logic (port of §4).

Rules:
- Both PASS -> phase done. T-cop does NOT fire.
- Both REJECT non-critical: loop; T-cop auto-PASSES at loop 20.
- Split (1 pass 1 reject) non-critical: loop; T-cop auto-PASSES at loop 10.
- Any CRITICAL: T-cop NEVER auto-passes. War must fix or ESCALATE.
- NO-PROGRESS (two consecutive identical/empty diffs): T-cop fires early.
"""

from __future__ import annotations

import difflib
import hashlib
from dataclasses import dataclass
from enum import Enum
from typing import Sequence

from .runner import CopResult, VERDICT_PASS, VERDICT_REJECT


BOTH_REJECT_THRESHOLD = 20
SPLIT_THRESHOLD = 10
NO_PROGRESS_THRESHOLD = 2  # consecutive identical diffs


class LoopDecision(Enum):
    PASS_PHASE = "pass_phase"
    LOOP_AGAIN = "loop_again"
    FIRE_TCOP_AUTOPASS = "fire_tcop_autopass"
    FIRE_TCOP_NO_PROGRESS = "fire_tcop_no_progress"
    ESCALATE_CRITICAL = "escalate_critical"


@dataclass
class LoopStatus:
    decision: LoopDecision
    reason: str
    pass_count: int
    reject_count: int
    critical_count: int


def classify_verdicts(cops: Sequence[CopResult]) -> LoopStatus:
    """Classify the latest round of cop verdicts — before loop-count logic."""
    n_pass = sum(1 for c in cops if c.verdict == VERDICT_PASS)
    n_reject = sum(1 for c in cops if c.verdict == VERDICT_REJECT)
    n_crit = sum(1 for c in cops if c.has_critical)
    if n_pass == len(cops) and len(cops) > 0:
        return LoopStatus(LoopDecision.PASS_PHASE, "all cops PASS", n_pass, n_reject, n_crit)
    if n_crit > 0:
        return LoopStatus(
            LoopDecision.ESCALATE_CRITICAL,
            f"{n_crit} CRITICAL finding(s) — no auto-pass",
            n_pass,
            n_reject,
            n_crit,
        )
    return LoopStatus(LoopDecision.LOOP_AGAIN, "loop again", n_pass, n_reject, n_crit)


def should_fire_tcop(
    cops: Sequence[CopResult],
    loop_num: int,
    recent_diffs: Sequence[str],
) -> LoopStatus:
    """Given current cop round + loop#, decide next step.

    recent_diffs: hash or full text of last N effort diffs (for no-progress detection).
    """
    base = classify_verdicts(cops)
    if base.decision in (LoopDecision.PASS_PHASE, LoopDecision.ESCALATE_CRITICAL):
        return base

    # no-progress trap — two consecutive identical/empty diffs
    if len(recent_diffs) >= NO_PROGRESS_THRESHOLD:
        last = recent_diffs[-NO_PROGRESS_THRESHOLD:]
        hashes = [hashlib.sha256((d or "").encode("utf-8")).hexdigest() for d in last]
        all_empty = all(not (d or "").strip() for d in last)
        all_same = len(set(hashes)) == 1
        if all_empty or all_same:
            # fire early — auto-pass non-critical, escalate critical (already handled above)
            return LoopStatus(
                LoopDecision.FIRE_TCOP_NO_PROGRESS,
                "two consecutive identical/empty diffs — NO-PROGRESS",
                base.pass_count,
                base.reject_count,
                base.critical_count,
            )

    # threshold check — split vs both-reject
    split = base.pass_count == 1 and base.reject_count == 1
    both_rej = base.reject_count == len(cops)
    threshold = SPLIT_THRESHOLD if split else BOTH_REJECT_THRESHOLD if both_rej else BOTH_REJECT_THRESHOLD
    if loop_num >= threshold:
        return LoopStatus(
            LoopDecision.FIRE_TCOP_AUTOPASS,
            f"loop {loop_num} >= threshold {threshold}",
            base.pass_count,
            base.reject_count,
            base.critical_count,
        )
    return base


def diff_for_effort(old: str, new: str) -> str:
    """Unified diff used for NO-PROGRESS detection + effort log."""
    return "\n".join(
        difflib.unified_diff(
            (old or "").splitlines(),
            (new or "").splitlines(),
            lineterm="",
            n=2,
        )
    )


def tcop_verdict_from_status(status: LoopStatus) -> str:
    """Map loop decision to T-cop's auto verdict.

    Non-critical auto-pass means T-cop RETURNS PASS — this is the final verdict.
    Critical NEVER auto-passes (handled upstream as ESCALATE).
    """
    if status.decision == LoopDecision.FIRE_TCOP_AUTOPASS:
        return VERDICT_PASS
    if status.decision == LoopDecision.FIRE_TCOP_NO_PROGRESS:
        # non-critical already filtered — NO-PROGRESS with non-critical = auto-pass
        return VERDICT_PASS if status.critical_count == 0 else VERDICT_REJECT
    return VERDICT_REJECT
