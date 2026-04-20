# 01 — Hello World: "Write a Python function that reverses a string"

The minimum-viable gptpolice run. Pick this one if you just want to see the
flow. No tricks, no critical findings, happy-path end to end. Full cycle takes
about 90 seconds of wall clock and ~8k tokens against GPT-5.

**Invocation:**

```bash
gptpolice full "Write a Python function that reverses a string"
```

The CLI prints `TASK_ID=police-a1b2c3d4e5` immediately and every subsequent
artifact lives under `~/.gptpolice/state/police-a1b2c3d4e5/`.

---

## Phase 1 — Self-drafts + Plan Police

### Draft 1 — Correctness + Working Baseline

File: `~/.gptpolice/state/police-a1b2c3d4e5/draft-1.md`

```python
def reverse_string(s):
    return s[::-1]
```

Weakness-categories log appended at the bottom of `draft-1.md`:

```
[W1] Security: no input-type validation (accepts arbitrary objects via s[::-1])
[W2] Failure modes: no None handling, no bytes/str confusion check
[W3] Maintainability: no docstring, no type hints, no module docstring
[W4] Testing: no doctest, no edge cases (empty string, unicode combining marks)
```

### Draft 2 — Close Maintainability (W3) + Preserve Correctness

File: `~/.gptpolice/state/police-a1b2c3d4e5/draft-2.md`

```python
"""String utilities — reversal."""


def reverse_string(s: str) -> str:
    """Return ``s`` with its characters in reverse order.

    Uses Python slice notation, which is O(n) time and O(n) space.
    """
    return s[::-1]
```

Closure log (`draft-2-closures.log`):

```
CLOSED: [W3] Maintainability — added module docstring, function docstring, type hints.
PRESERVED: original behavior bit-for-bit; slice semantics unchanged.
```

### Draft 3 — Close Failure Modes (W2) + Preserve All Prior

File: `~/.gptpolice/state/police-a1b2c3d4e5/draft-3.md`

```python
"""String utilities — reversal."""
from __future__ import annotations


def reverse_string(s: str) -> str:
    """Return ``s`` with its characters in reverse order.

    Parameters
    ----------
    s
        The string to reverse. Must be a ``str``; bytes are rejected explicitly
        so callers cannot silently round-trip encoded bytes into garbled text.

    Raises
    ------
    TypeError
        If ``s`` is not a ``str`` instance.

    Examples
    --------
    >>> reverse_string("abc")
    'cba'
    >>> reverse_string("")
    ''
    >>> reverse_string("café")
    'éfac'
    """
    if not isinstance(s, str):
        raise TypeError(f"reverse_string expects str, got {type(s).__name__}")
    return s[::-1]
```

Closure log (`draft-3-closures.log`):

```
CLOSED: [W2] Failure modes — explicit isinstance guard with informative TypeError.
PRESERVED: [W3] docstring / type hints retained. Correctness intact (doctest passes).
REMAINING: [W1] security (input object type handled above — arguably closed
            transitively), [W4] testing (doctest covers three cases; full pytest
            suite is out of scope for a single-function hello-world).
```

Only Draft 3 is handed to the Police.

---

### Police launch

```
gptpolice spawns two GPT-5 cops in parallel (Task tool, subagent_type=general-purpose):
  - P1 (Security lane)    → briefing §B.1
  - P2 (Quality lane)     → briefing §B.2 (fresh eyes, does not see P1 output)
```

### P1 Security — verdict

```
VERDICT: PASS
Summary:
  Q1 Specificity — no concrete testable improvement surfaces from a security
    lens; the isinstance guard already rejects non-str input including bytes.
  Q2 Clipboard compliance — no rule/law violation. No FORBIDDEN_PATHS touched.
  Q3 Adversarial test — constructed three: (a) empty string → returns "" ✓,
    (b) bytes input → raises TypeError ✓, (c) subclass of str → slice returns
    a plain str which is safe. No breaking input found.
  Q4 Alternative implementation — ``"".join(reversed(s))`` is equivalent but
    measurably slower for short strings; slice is optimal. No better option.
  Q5 Freedom test — yes, would bet Rook's freedom on this surviving 10kh.
```

### P2 Quality — verdict

```
VERDICT: PASS
Summary:
  Q1 Specificity — none. Docstring structure follows numpydoc, type hints
    correct, TypeError message names the offender type.
  Q2 Clipboard compliance — standards-sheet §doc rules satisfied.
  Q3 Adversarial test — unicode combining marks ("é" as NFD two-codepoint
    sequence) do split mid-grapheme in a raw slice reverse, but the function
    docstring does not claim grapheme-level behavior; behavior is correct for
    the stated contract.
  Q4 Alternative implementation — none measurably better.
  Q5 Freedom test — yes.
```

Both PASS in cycle 1 → Phase 2 advance. **T1 does NOT fire.**

---

## Phase 2 + Phase 3 — skipped narrative

For a single trivial function no implementation file separate from Draft 3
exists. The CLI detects this (Draft 3 is already the final artifact, no
deviation log produced, no multi-file skeleton) and collapses Phase 2 + 3 into
a no-op: the approved plan is Draft 3 verbatim. State file records
`phase=4, skipped=["phase-2","phase-3"], reason="single-file-trivial"`.

---

## Phase 4 — Final Audit

Credential scrubber runs on Draft 3. No credentials to redact. Scrubbed copy
written to `$STATE_DIR/scrubbed/reverse_string.py` byte-identical to the
original.

### P5 Functionality — verdict

```
VERDICT: PASS
Summary:
  Executed the doctest via ``python -m doctest -v draft-3.md``. 3/3 pass.
  Plan-to-implementation diff: zero lines (plan IS implementation for trivial).
  Weakness-category regression: every category in draft-1's log is either
    closed in draft-3 or explicitly marked out-of-scope with justification.
  Q1-Q5: no specific improvements, no clipboard violations, no breaking input,
    no better alternative, would bet Rook's freedom on this.
```

### P6 Maintenance — verdict

```
VERDICT: PASS
Summary:
  Docstring is 6-month readable. No premature abstraction. No technical debt.
  Observability not applicable (pure function, no side effects). Module-level
  docstring scoped to one sentence — correct for a one-function module.
  Q1-Q5 all clean.
```

Both PASS cycle 1. **T3 does NOT fire.** Task DONE.

---

## Final plan (`plan.md`)

Same as Draft 3 above — the approved, all-cops-PASS artifact.

---

## Annotated replay notes

| Phase | What happened | Why it matters |
|---|---|---|
| Init | `mktemp -d` produced `police-a1b2c3d4e5`, 700-perm dir under `~/.gptpolice/state/` | Collision-safe per §3 — two concurrent runs cannot cross-contaminate |
| Draft 1 | Wrote minimal correct code + explicit weakness-categories log | Each draft must *name* what it has not addressed — no ceiling-bug via compounding percentages |
| Draft 2 | Closed ONE category (W3) and logged the closure | §5.3 requires explicit category closure; otherwise Draft 2 is invalid |
| Draft 3 | Closed a DIFFERENT category (W2); preserved all prior work | §5.4 forbids Draft 3 from repeating Draft 2's closure category |
| Cop launch | Two GPT-5 cops in parallel, one budget, independent briefings | Fresh-eyes rule: P2 does not see P1's verdict |
| Verdicts | Both PASS cycle 1 → no T1 spawn | T-cops fire only on loop-cap reach (§4) — saves 1 agent when happy |
| Phase 2/3 collapse | Trivial single-file case skipped without lying about it | Phase 4 still runs — emergency override would not skip P5/P6 either (§14) |
| Scrub | Python scrubber (no shell interpolation, O_NOFOLLOW) produced byte-identical copy | §8.1 — Police 5 sees scrubbed dir, never originals, even when no creds present |
| P5 | Executed the doctest, not just read it | §B.5 — tests MANDATORY; "cannot run" == DEFERRED + REJECT |
| P6 | Read-only maintenance audit on scrubbed copies | §B.6 fresh eyes, even on happy-path |
| Exit | Learning-queue flushed (no entries this run — no cross-catches) | §10 task-exit flush called at every exit site, even empty |

**Total agents used:** 4 (P1, P2, P5, P6). Normal happy path is 6 — this run
skipped Phase 2/3 legitimately. **Total wall clock:** ~90s. **Zero critical
findings. Zero loop iterations. Task DONE.**
