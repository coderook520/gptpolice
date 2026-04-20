# 02 — FastAPI Auth Middleware: JWT + Refresh Tokens

Medium-complexity build that exercises every phase. This is the example to
read if you want to understand how gptpolice *actually behaves* on real
production-shaped work — split verdicts, in-cycle feedback, pre-implementation
catches, and the no-progress trap.

**Invocation:**

```bash
gptpolice full "Design and build a FastAPI auth middleware with JWT access
tokens (15-min TTL), opaque refresh tokens stored server-side, token rotation
on refresh, and HS256 signing with key rotation support."
```

`TASK_ID=police-9f2e3a1b7c`

---

## Phase 1 — Drafts + Plan Police (Cycles 1-2)

### Draft 1 — working baseline

`draft-1.md` — 140 lines of FastAPI app with a `/login`, `/refresh`, and a
dependency that validates bearer tokens. Uses `python-jose` for JWT. Refresh
tokens generated with `secrets.token_urlsafe(32)` and stored in a
`dict[str, RefreshRecord]` keyed by token string. HS256 secret pulled from
`os.environ["JWT_SECRET"]` at module-import time.

Weakness log:

```
[W1] Security: refresh tokens stored in plaintext in memory, no hashing,
     no rotation on refresh, HS256 secret captured once at import (breaks rotation).
[W2] Failure modes: no clock skew tolerance on exp verification, no key-id (kid)
     in header so old-kid tokens cannot be distinguished from attacker-signed ones,
     no rate limit on /refresh.
[W3] Maintainability: everything in one file, no separation between crypto,
     storage, and HTTP layer.
[W4] Concurrency: in-memory dict is not safe across multiple uvicorn workers.
[W5] Testing: no tests at all.
```

### Draft 2 — close W1 Security

`draft-2.md`. Changes:

- Refresh tokens stored as `hashlib.sha256(token).hexdigest()`; lookup by hash.
- `/refresh` invalidates (deletes) the old record and issues a new token (rotation).
- HS256 secret loaded via a `get_signing_key(kid) -> bytes` lookup function
  that reads a JSON keyring at verify time. Supports current kid + one
  previous-kid grace window.

`draft-2-closures.log`:

```
CLOSED: [W1] Security — hashed-at-rest refresh tokens, rotation on /refresh,
        key-id-based signing key lookup with grace window for rotation.
PRESERVED: original login/refresh contract, JWT header format (except new kid).
```

### Draft 3 — close W2 Failure Modes

`draft-3.md`. Changes on top of Draft 2:

- `jwt.decode(..., leeway=30)` — 30-second clock skew tolerance on exp/nbf.
- JWT header now includes `kid`; verify-time lookup fails with 401 on unknown kid.
- `/refresh` guarded by a per-subject token-bucket (10 req/min/user).

`draft-3-closures.log`:

```
CLOSED: [W2] Failure modes — leeway, kid header verification, rate limit.
PRESERVED: [W1] closures intact; unit-level regression doctest passes.
REMAINING: [W3] maintainability (still single file), [W4] concurrency (still
           in-memory), [W5] testing (partial — just doctests).
```

### Police launch — Cycle 1

P1 Security + P2 Quality in parallel.

### P1 Cycle 1 — REJECT

```
VERDICT: REJECT

ISSUE 1
  Severity: HIGH
  Category: SECURITY
  Location: draft-3.md:42-48 (_issue_access_token)
  Issue: JWT claim "sub" set to raw user email, no type constraint; allows
    callers with email-containing spaces/control chars to collide with
    other subjects after downstream normalization.
  Required fix: validate sub matches a whitelist regex ^[A-Za-z0-9._%+-]+@[
    A-Za-z0-9.-]+\.[A-Za-z]{2,}$ and lowercase before signing.
  Reference: standards-sheet §input-validation

ISSUE 2
  Severity: HIGH
  Category: SECURITY
  Location: draft-3.md:71 (store_refresh_record)
  Issue: sha256 of refresh token is stored but not HMAC-keyed; an attacker
    with read access to the refresh-store can verify a guessed token offline
    because the hash function has no secret. Same-length bcrypt or
    HMAC-SHA256-with-pepper is required.
  Required fix: replace hashlib.sha256(token) with hmac.new(PEPPER, token,
    sha256) where PEPPER is a distinct secret from JWT_SIGNING_KEY.
  Reference: OWASP ASVS V2.4.1, memory/standards-sheet §credential-storage

ISSUE 3
  Severity: MEDIUM
  Category: SECURITY
  Location: draft-3.md:92 (refresh handler)
  Issue: refresh rotation is not atomic — there is a window between
    "delete old record" and "insert new record" where concurrent /refresh
    calls can both succeed, issuing two live refresh tokens from one.
  Required fix: wrap delete+insert in a lock keyed by the old token hash,
    or use a compare-and-swap primitive at the storage layer.
  Reference: failure-modes lane learning entry 2026-03-11
```

### P2 Cycle 1 — REJECT (split lane — catches a SECURITY issue P1 missed)

```
VERDICT: REJECT

ISSUE 1
  Severity: HIGH
  Category: SECURITY   (cross-lane catch — Police 1 should have caught
    algorithm-confusion on unverified token header)
  Location: draft-3.md:54 (verify_access_token)
  Issue: jwt.decode is called with algorithms=["HS256"] but the kid is
    extracted via jwt.get_unverified_header(token)["kid"] before the
    signature check. A token signed with "alg": "none" and a crafted kid
    would pass the kid lookup and be rejected only at signature verify —
    which is correct — BUT the kid lookup can be used to oracle-probe
    which kids exist. Exposes key-rotation metadata.
  Required fix: verify the signature FIRST with an explicit single-algorithm
    allowlist, reject "none" explicitly, then read the kid from the verified
    claims — not from the unverified header.
  Reference: CVE-2015-9235 pattern, OWASP JWT cheat sheet

ISSUE 2
  Severity: MEDIUM
  Category: QUALITY
  Location: draft-3.md:12-35 (all of it)
  Issue: module-level global RATE_LIMITER dict grows without bound.
  Required fix: TTL-bounded cache (cachetools.TTLCache or equivalent).
  Reference: standards-sheet §memory-hygiene

ISSUE 3
  Severity: LOW-but-still-reject
  Category: QUALITY
  Location: draft-3.md (absent)
  Issue: no type alias for token types; strings "access" and "refresh"
    appear as magic values in five places.
  Required fix: Literal["access","refresh"] alias + constant usage.
  Reference: standards-sheet §magic-values
```

**In-cycle feedback trigger:** P2's ISSUE 1 is Category=SECURITY — P1's lane.
Per §5.7, the finding is appended to P1's cycle-2 briefing as
`## IN-CYCLE FEEDBACK FROM POLICE 2` and a learning-log entry is queued:

```
## 2026-04-20T14:12:03Z — Police 2 caught Police 1 miss — task police-9f2e3a1b7c
- Category: SECURITY
- Pattern: unverified header kid read before signature verify — oracle leak
- Lesson: always verify signature with single-alg allowlist before reading any header claim
- Tighten: P1 briefing must call out CVE-2015-9235-class algorithm confusion
```

### War's fix diff (cycle 1 effort log excerpt)

`$STATE_DIR/phase-1-loop-1-effort.log`:

```
- Addressed P1-ISSUE-1: added _validate_sub regex guard, lowercase before sign.
- Addressed P1-ISSUE-2: switched refresh-store hash to HMAC-SHA256 with
  distinct env var REFRESH_PEPPER.
- Addressed P1-ISSUE-3: refresh rotation now uses asyncio.Lock keyed by
  old hash; storage layer exposes compare_and_swap for future backends.
- Addressed P2-ISSUE-1: verify_access_token now calls jwt.decode with the
  current-kid key first, falls back to previous-kid on InvalidSignature,
  rejects "none" via algorithms allowlist, reads kid only from verified
  claims. No pre-verify header parse.
- Addressed P2-ISSUE-2: replaced dict with cachetools.TTLCache(maxsize=4096,
  ttl=120).
- Addressed P2-ISSUE-3: added TokenType = Literal["access","refresh"]
  constants ACCESS = "access", REFRESH = "refresh".
```

### Cycle 2 — both PASS

P1 PASS, P2 PASS. Phase 1 complete in 2 cycles, 4 cop agents. **T1 does not fire.**

Approved plan written to `$STATE_DIR/plan.md` (see `examples/sample-outputs/final-plan.md`
for the shape of this file).

---

## Phase 2 — Pre-Implementation Gate

P3 Integration + P4 Failure Modes, launched in parallel against `plan.md`.

### P3 Integration — PASS

```
VERDICT: PASS
Summary:
  Q1 — no improvement: plan names fastapi.APIRouter mount points explicitly,
    does not collide with any existing /auth routes in ~/projects/gptpolice.
  Q2 — no rule violation.
  Q3 — adversarial: what if uvicorn is launched with --workers > 1? Plan
    calls this out and mandates a Redis-backed refresh store in the
    multi-worker section; covered.
  Q4 — alternative: none measurably better for the stated constraints.
  Q5 — yes.
```

### P4 Failure Modes — REJECT (subtle failure mode)

```
VERDICT: REJECT

ISSUE 1
  Severity: HIGH
  Category: FAILURE-MODE
  Location: plan.md §refresh-rotation (lines 88-104)
  Issue: rotation uses asyncio.Lock keyed by the old-token HMAC. If the
    process crashes AFTER deleting the old record but BEFORE inserting the
    new one, the user is permanently logged out with no recovery path —
    AND the CAS-based retry would not help because the old record is gone
    and the new record was never persisted. This is a data-loss-shaped
    failure mode that only manifests under kill -9 / OOM / container
    restart right at the rotation boundary.
  Required fix: either (a) insert-new-first with a pending=true flag,
    confirm, then delete-old; or (b) write both operations inside a
    single-transaction store (Redis MULTI/EXEC, or sqlite BEGIN…COMMIT).
    Plan must specify WHICH, because the unit tests will differ.
  Reference: failure-modes learning entry 2026-02-28 (same class of bug
    in the session-rotation code).
```

War revises the plan (insert-new-first + pending flag + confirm + delete-old,
with a janitor that sweeps stale pending records after 60s). Re-runs P3 + P4
cycle 2. **Both PASS.** Phase 2 done in 2 cycles, 4 agents. T2 does not fire.

---

## Phase 3 — Implementation

SETUP_COMPLETE=true verified. War implements the approved plan. File layout:

```
auth/
├── __init__.py
├── crypto.py          HMAC pepper, JWT sign/verify, kid keyring
├── storage.py         Redis-backed refresh store with CAS
├── routes.py          /login, /refresh FastAPI routers
├── dependencies.py    bearer-token dependency
├── ratelimit.py       per-subject TTLCache limiter
└── tests/
    ├── test_crypto.py
    ├── test_storage.py
    └── test_routes.py
```

One deviation logged to `$STATE_DIR/deviation.log`:

```
## 2026-04-20T14:41:12Z — Deviation
Plan line: "use cachetools.TTLCache(maxsize=4096, ttl=120) for rate limiter"
Actual: used a custom TokenBucket class backed by TTLCache; exposed a
    .consume(subject) -> bool method.
Reason: cachetools.TTLCache alone cannot atomically decrement under asyncio
    concurrency; wrapping it behind a single method with an asyncio.Lock
    makes the concurrency semantic explicit and keeps the plan's dependency
    list unchanged (still cachetools only).
```

State advances to Phase 4.

---

## Phase 4 — Final Audit

Credential scrubber runs. Nothing to scrub in the source (env vars are read
at runtime, not hardcoded) — scrubbed copies byte-identical to originals.

### P5 Functionality — PASS

```
VERDICT: PASS
Summary:
  Executed pytest auth/tests/ — 24 tests, 24 passed, 91% line coverage.
  Plan-to-implementation diff: 1 deviation, logged and reasonable (TokenBucket
    wrapper around TTLCache — documented in deviation.log).
  Weakness-category regression: every category in draft-1's log either closed
    in the draft chain or implemented explicitly in the final code.
    [W4] concurrency — closed by Redis-backed storage.
    [W5] testing — closed by 24-test suite + 91% coverage.
  Q1-Q5: no concrete improvement, no rule violation, adversarial cases
    covered by tests, no measurably-better alternative, would bet freedom.
```

### P6 Maintenance — PASS

```
VERDICT: PASS
Summary:
  Six modules, clean single-responsibility. Docstrings present. No
  premature abstraction (storage.py is a thin interface, not a generic
  ORM). Observability hooks: structured logs at login/refresh/verify
  failures with subject and reason. Upgrade path documented in README.
  Q1-Q5 all clean.
```

Both PASS cycle 1 → task DONE.

---

## Run summary

| Metric | Value |
|---|---|
| Total agents | 8 (P1×2 + P2×2 + P3×2 + P4×2 + P5×1 + P6×1 — P5/P6 PASS first try) |
| Loop iterations | Phase 1 = 1 loop, Phase 2 = 1 loop, Phase 4 = 0 loops |
| T-cops fired | 0 |
| Critical findings | 0 |
| Cross-lane catches | 1 (P2 caught a SECURITY issue in P1's lane — logged) |
| Deviations | 1 (reasonable, logged) |
| Wall clock | ~6 minutes |
| Budget | ~40k tokens |

**This run demonstrates the whole machine:** split-verdict loop, in-cycle
feedback, cross-lane catch feeding the learning log, a subtle pre-
implementation failure-mode catch that would have been an outage, and a
clean Phase 4 pass. No emergency overrides, no T-cops, no escalation — just
the protocol doing what it is designed to do.
