# Draft 3 — Close Failure Modes (W2), Preserve All Prior

**Task:** Write a Python function that counts words in a string.
**Task ID:** police-d4e5f6a7b8
**Phase:** 1
**Draft:** 3 of 3
**Timestamp:** 2026-04-20T14:01:04Z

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
        The input string. Must be a :class:`str`; :class:`bytes` is rejected
        explicitly so callers cannot silently round-trip encoded bytes into
        a wrong word count (``b"hello world".split()`` is valid in Python
        but its semantics differ from the intended text-level behavior).

    Returns
    -------
    int
        The number of words. Zero for empty or whitespace-only input.

    Raises
    ------
    TypeError
        If ``s`` is not a :class:`str` instance.

    Examples
    --------
    >>> count_words("")
    0
    >>> count_words("hello world")
    2
    >>> count_words("  multiple   spaces  ")
    2
    >>> count_words("foo\\tbar\\nbaz")
    3

    >>> count_words(b"hello world")
    Traceback (most recent call last):
        ...
    TypeError: count_words expects str, got bytes
    """
    if not isinstance(s, str):
        raise TypeError(f"count_words expects str, got {type(s).__name__}")
    return len(s.split())
```

## Correctness preservation log (`draft-3-correctness.log`)

All Draft 1 assertions and all Draft 2 assertions still hold for valid
`str` input:

- `count_words("")` → 0 ✓
- `count_words("hello world")` → 2 ✓
- `count_words("  multiple   spaces  ")` → 2 ✓
- `count_words("foo\tbar\nbaz")` → 3 ✓ (new explicit doctest)

New behavior for invalid input — explicitly contracted:

- `count_words(b"hello world")` → raises `TypeError` with clear message ✓
- `count_words(None)` → raises `TypeError("count_words expects str, got NoneType")` ✓
- `count_words(42)` → raises `TypeError("count_words expects str, got int")` ✓

## Closure log (`draft-3-closures.log`)

```
CLOSED: [W2] Failure modes — explicit isinstance(str) guard with informative
         TypeError; bytes, None, and numeric inputs now fail loudly instead
         of returning wrong answers or cryptic AttributeError.
PRESERVED: [W3] — docstring / type hints / doctest examples retained and
         extended.
         Draft 1 correctness — all prior doctests still pass.
NOT YET CLOSED: [W1] security (arguably closed transitively — isinstance
         blocks str-subclass side effects because issubclass check is
         type-based, but a str subclass that overrides split() can still
         slip through since isinstance returns True; noted for implementation
         phase), [W4] exotic unicode whitespace (stated as accepted behavior
         in docstring contract, not a bug), [W5] full pytest suite (out of
         scope for a single-function hello-world), [W6] O(1) memory
         variant (not worth the complexity at this size).
```

## Ready for Police

This draft goes to Police 1 (Security) and Police 2 (Quality) in parallel
per §5.5. The weakness log from Draft 1 will be included in the P5 audit
clipboard during Phase 4 for regression verification (§B.5).
