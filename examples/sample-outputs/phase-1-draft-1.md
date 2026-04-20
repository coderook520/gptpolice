# Draft 1 — Correctness + Working Baseline

**Task:** Write a Python function that counts words in a string.
**Task ID:** police-d4e5f6a7b8
**Phase:** 1
**Draft:** 1 of 3
**Timestamp:** 2026-04-20T14:00:03Z

## Implementation

```python
def count_words(s):
    return len(s.split())
```

## Correctness statement

Given the problem "count words in a string", this implementation:

- Returns an integer ≥ 0 for any string input.
- Treats the default Python definition of "word" (runs of non-whitespace
  separated by whitespace) as the correct boundary.
- For `count_words("")` returns 0. For `count_words("hello world")`
  returns 2. For `count_words("  multiple   spaces  ")` returns 2.

## Weakness-categories log

This draft is a deliberate MINIMUM-VIABLE baseline, not the final work. The
following categories of weakness are NOT yet addressed:

```
[W1] Security: no input-type validation. Accepts any object with a .split()
     method; a subclass of str that overrides split() to do I/O could cause
     side effects inside the counter.

[W2] Failure modes: no None handling (AttributeError on s.split()), no
     explicit bytes rejection (b"hello world".split() works and returns a
     list of bytes, len = 2 — silently wrong semantics for a word-count
     function).

[W3] Maintainability: no docstring, no type hints, no examples, function
     contract is implicit.

[W4] Edge cases: no handling of exotic unicode whitespace (U+00A0
     NO-BREAK SPACE, U+2028 LINE SEPARATOR); str.split() treats all
     whitespace categories as splitters, which may or may not be desired.

[W5] Testing: no doctest, no pytest file, no reproducible verification.

[W6] Performance: str.split() materializes a full list just to take len;
     re.finditer + sum(1 for _ in ...) would be O(1) space. Irrelevant for
     short inputs, relevant for multi-megabyte strings.
```

## What Draft 2 should close

Draft 2 must pick at least ONE of W1-W6 and close it (address every
weakness in that category). It must preserve the correctness above. It
cannot introduce a new weakness category that Draft 1 didn't already list
without logging the new category explicitly.

Draft 2 will most naturally close `[W3] Maintainability` because docstring
and type hints are prerequisites for reviewing the remaining categories.
