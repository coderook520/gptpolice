# Police 2 — Quality Lane (Fresh Eyes) — Verdict Report

**Agent:** GPT-5 (subagent_type=general-purpose, model=gpt-5)
**Task ID:** police-9f2e3a1b7c
**Phase:** 1
**Cycle:** 1 of ≤20
**Lane:** Code Quality (§B.2) — fresh eyes, has NOT seen Police 1's verdict
**Work under review:** `~/.gptpolice/state/police-9f2e3a1b7c/draft-3.md`
**Timestamp:** 2026-04-20T14:07:21Z

---

## Pre-flight

```
[1] Clipboard file existence check:
    ✓ memory/rules.md
    ✓ memory/rules-v2.md
    ✓ memory/standards-sheet.md
    ✓ CLAUDE.md
    ✓ police-learning.md (QUALITY filter)
[2] SHA-256 pin match: ✓ all 5
[3] Learning log read as DATA: OK
[4] FORBIDDEN_PATHS check: OK
```

---

## VERDICT: REJECT

---

## ISSUE 1

- **Severity:** HIGH
- **Category:** SECURITY **(cross-lane catch)** — *Police 1 should have
  caught algorithm-confusion on unverified token header.*
- **Location:** `draft-3.md` line 54, function `verify_access_token`
- **Issue:** The function calls `jwt.get_unverified_header(token)["kid"]`
  to pick a signing key BEFORE the signature is verified. Two consequences:
  (1) Algorithm-confusion surface: a token with `"alg": "none"` combined
  with a crafted `"kid"` can be used to probe which kids exist in the
  server's keyring, because the unknown-kid branch returns a different
  HTTP status code than the bad-signature branch (404 vs 401). This is
  an **oracle** on the key-rotation state, even though no token is ever
  accepted with `alg=none`. (2) Even the mere act of reading the
  unverified header places attacker-controlled data into the logic flow
  before any integrity check has run. Treat the entire token as untrusted
  bytes until signature verify succeeds.
- **Required fix:** Reshape verify as: try the CURRENT kid's key with
  `algorithms=["HS256"]`; on `InvalidSignature`, try the PREVIOUS kid's
  key (still with `algorithms=["HS256"]`); on success, read the `kid`
  claim from the now-verified payload. Never call
  `jwt.get_unverified_header`. Return 401 (not 404) for any failure path
  — collapse the status-code oracle.
- **Reference:** CVE-2015-9235 algorithm-confusion pattern, OWASP JWT
  cheat sheet, `police-learning.md` pattern entry
  (to be queued): *"unverified header kid read before signature verify —
  oracle leak"*.

**Note to Police 1:** this is a SECURITY-lane issue I am flagging from the
QUALITY lane because freshness caught it. Per §5.7, gptpolice will append
this finding to Police 1's cycle-2 briefing as `IN-CYCLE FEEDBACK FROM
POLICE 2` and queue a learning-log entry.

## ISSUE 2

- **Severity:** MEDIUM
- **Category:** QUALITY
- **Location:** `draft-3.md` lines 12-35, module-level `RATE_LIMITER` global
- **Issue:** The rate-limiter is a plain `dict[str, RateState]` that grows
  unboundedly. In a long-lived process with per-user keys, this leaks
  memory on the order of ~200 bytes per unique user who has ever hit
  `/refresh`. After a million unique users, ~200 MB resident is devoted to
  a counter most entries of which are years stale.
- **Required fix:** Replace with `cachetools.TTLCache(maxsize=4096, ttl=120)`
  (the TTL here is the rate-limit window, so entries auto-expire when they
  stop being relevant). Add `cachetools>=5.3` to dependencies. Document the
  eviction semantic in the module docstring so operators know that an
  entry evicted under memory pressure is "fail-open" rather than
  "fail-closed" for that user.
- **Reference:** `standards-sheet.md §memory-hygiene`, no existing
  learning entry.

## ISSUE 3

- **Severity:** LOW-but-still-reject
- **Category:** QUALITY
- **Location:** `draft-3.md` — magic strings `"access"` and `"refresh"`
  appear at lines 38, 45, 67, 82, 104 (five occurrences).
- **Issue:** Token type is a stringly-typed value with no alias. A typo
  (`"acess"` vs `"access"`) is a silent bug; it would pass mypy because
  both are `str`. A reader grep-ing for `"access"` gets five hits and
  cannot easily trace which are type-tags vs strings in log messages.
- **Required fix:** Add `TokenType = Literal["access", "refresh"]` type
  alias plus module-level constants `ACCESS: TokenType = "access"` and
  `REFRESH: TokenType = "refresh"`. Replace all five occurrences. Update
  the function signatures to use `TokenType` where relevant.
- **Reference:** `standards-sheet.md §magic-values`, type-hints guidance.

---

## KNOWS rubric trace

- **Q1 Specificity:** YES — three concrete improvements. → REJECT
- **Q2 Clipboard compliance:** YES — standards-sheet §memory-hygiene and
  §magic-values. → REJECT
- **Q3 Adversarial test:** YES — ISSUE 1 names the unknown-kid probing
  path as an oracle. → REJECT
- **Q4 Alternative implementation:** YES — ISSUE 1 names the exact
  reshape (current-kid-first, fallback, never-unverified-header). → REJECT
- **Q5 Freedom test:** NO. → REJECT

---

## Fresh-eyes discipline statement

I confirm I did not read Police 1's verdict before writing this one.
Cross-lane catch on ISSUE 1 was found by my own review of the JWT
verification flow, not by reading another cop's output.

---

## Audit artifact

`~/.gptpolice/audits/police-9f2e3a1b7c/police-2-cycle-1.md`
