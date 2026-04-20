# Draft 2 — Close Maintainability (W3), Preserve Correctness

**Task:** Write a Python function that counts words in a string.
**Task ID:** police-d4e5f6a7b8
**Phase:** 1
**Draft:** 2 of 3
**Timestamp:** 2026-04-20T14:00:31Z

## Implementation

```python
"""String utilities — word counting."""
from __future__ import annotations


def count_words(s: str) -> int:
    """Return the number of whitespace-separated words in ``s``.

    A "word" is any maximal run of non-whitespace characters, as determined
    by Python's built-in :meth:`str.split` with no explicit separator. All
    Unicode whitespace categories are treated as delimiters.

    Parameters
    ----------
    s
        The input string.

    Returns
    -------
    int
        The number of words. Zero for empty or whitespace-only input.

    Examples
    --------
    >>> count_words("")
    0
    >>> count_words("hello world")
    2
    >>> count_words("  multiple   spaces  ")
    2
    """
    return len(s.split())
```

## Correctness preservation log (`draft-2-correctness.log`)

- `count_words("")` → 0 ✓ (same as Draft 1)
- `count_words("hello world")` → 2 ✓
- `count_words("  multiple   spaces  ")` → 2 ✓
- `count_words("\t\n foo \t")` → 1 ✓
- Behavior bit-for-bit identical to Draft 1 for all well-typed inputs.

## Closure log (`draft-2-closures.log`)

```
CLOSED: [W3] Maintainability — added module docstring, function docstring
         (numpydoc format), explicit return type hint, three doctest examples,
         clear contract on what "word" means.
PRESERVED: original behavior on all inputs Draft 1 handled correctly.
NOT YET CLOSED: W1 (security), W2 (failure modes), W4 (unicode edge cases),
         W5 (testing beyond doctest), W6 (performance).
```

## What Draft 3 should close

Draft 3 must pick a DIFFERENT category from W1/W2/W4/W5/W6 and close it. It
cannot re-close W3 (already done). The most load-bearing remaining category
is `[W2] Failure modes` — without explicit type validation, bytes input
silently returns a wrong answer (because `b"hello world".split()` is valid
and returns 2 bytes objects). Draft 3 will address W2.
