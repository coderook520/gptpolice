# Approved Plan — FastAPI Auth Middleware

**Task ID:** police-9f2e3a1b7c
**Phase approval:** Phase 1 complete (P1 PASS, P2 PASS cycle 2)
**Produced by:** `gptpolice plan`
**Timestamp:** 2026-04-20T14:22:08Z
**Source draft:** `~/.gptpolice/state/police-9f2e3a1b7c/draft-3.md` (post
fix-cycle for Phase 1 cycle-1 rejections)

> This file is the **authoritative plan**. Phase 3 implementation must match
> it verbatim, or each deviation must be logged to `deviation.log` with a
> one-sentence reason (§7). Silent deviations are a Rule 2 violation.

---

## Scope

A FastAPI auth middleware providing:

1. `POST /auth/login` — password login → issues `access_token` (JWT, 15-min
   TTL) and `refresh_token` (opaque 32-byte URL-safe random, HMAC-peppered
   at rest).
2. `POST /auth/refresh` — consumes a refresh token, rotates it (new refresh
   issued, old invalidated atomically), issues a new access token.
3. `Depends(bearer_token)` — dependency that validates the access token and
   resolves the subject.
4. HS256 signing with key-id (kid)-based rotation; current-kid + one-cycle
   previous-kid grace.

## Non-goals

- OAuth2 authorization code flow (out of scope).
- Multi-factor authentication (separate future work).
- Horizontal-scale refresh store (single-process Redis is the stated target;
  multi-worker deployment requires a backend swap documented in §4.3).

---

## 1. Module layout

```
auth/
├── __init__.py          public exports: create_auth_router, bearer_token
├── crypto.py            HMAC pepper, JWT sign/verify, kid keyring
├── storage.py           refresh-token store interface + Redis backend
├── routes.py            /login, /refresh FastAPI router
├── dependencies.py      bearer_token dependency
├── ratelimit.py         per-subject TokenBucket (wraps cachetools.TTLCache)
├── models.py            Pydantic request/response + Literal types
└── tests/
    ├── conftest.py
    ├── test_crypto.py        sign/verify round-trip, kid rotation
    ├── test_storage.py       insert/rotate/expire semantics
    ├── test_ratelimit.py     bucket refill + concurrent consume
    └── test_routes.py        end-to-end login/refresh flow
```

## 2. Crypto (`crypto.py`)

### 2.1 JWT signing

- Algorithm: HS256 (single-alg allowlist, explicit `algorithms=["HS256"]`
  at decode).
- Header includes `kid` (key id) of the signing key.
- `exp` is `now + 15*60`; `iat` is `now`; `nbf` is `now - 30` (30-sec leeway
  on the receiving side).
- `sub` is validated against `^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$`,
  lowercased, truncated at 254 bytes before signing (RFC 5321 limit).

### 2.2 Verify

```
def verify_access_token(token: str) -> VerifiedClaims:
    # Try current kid first, then previous kid (one-cycle grace).
    for key_id in (CURRENT_KID, PREVIOUS_KID):
        try:
            claims = jwt.decode(
                token,
                keyring[key_id],
                algorithms=["HS256"],    # explicit single-alg allowlist
                leeway=30,
            )
            if claims.get("kid") != key_id:
                raise InvalidTokenError("kid mismatch")
            return VerifiedClaims(**claims)
        except InvalidSignatureError:
            continue
    raise InvalidTokenError("bad signature")
```

**Critical invariant:** `kid` is read from the verified claims only, never
from `jwt.get_unverified_header`. (Closes Phase-1 Police-2 ISSUE 1, the
algorithm-confusion oracle.)

### 2.3 Refresh-token pepper

```python
PEPPER = os.environb[b"REFRESH_PEPPER"]  # required, 32 bytes min

def fingerprint(refresh_token: str) -> str:
    return hmac.new(PEPPER, refresh_token.encode(), sha256).hexdigest()
```

`PEPPER` must be distinct from `JWT_SIGNING_KEY`. Rotation procedure
documented in the module docstring.

## 3. Storage (`storage.py`)

### 3.1 Interface

```python
class RefreshStore(Protocol):
    async def insert(self, fingerprint: str, subject: str, pending: bool) -> None: ...
    async def confirm(self, fingerprint: str) -> None: ...
    async def rotate(self, old_fp: str, new_fp: str, subject: str) -> bool: ...
    async def get(self, fingerprint: str) -> RefreshRecord | None: ...
    async def delete(self, fingerprint: str) -> bool: ...
```

### 3.2 Rotation semantic

**Insert-new-first with pending flag** (closes Phase-2 Police-4 critical):

1. Insert `new_fp` with `pending=True` and `created_at=now`.
2. Verify `old_fp` still exists and matches subject — if not, delete new and
   fail.
3. Delete `old_fp`.
4. Mark `new_fp` as `pending=False` (confirmed).

A janitor task (`asyncio.create_task` on app startup) sweeps any `pending`
records older than 60 seconds — they represent crashed rotations.

### 3.3 Redis backend

- Keys: `refresh:{fingerprint}` → hash with fields `subject`, `pending`,
  `created_at`.
- Rotation implemented with `MULTI ... EXEC` for atomicity.
- TTL on each record: 30 days.

## 4. Routes (`routes.py`)

### 4.1 POST /auth/login

Request: `{"email": str, "password": str}`.
Response: `{"access_token": str, "refresh_token": str, "token_type": "bearer"}`.

Rate limit: 5/min/IP via `TokenBucket`. On failure, return 401 with a fixed
latency to reduce user-enumeration oracle.

### 4.2 POST /auth/refresh

Request: `{"refresh_token": str}`.
Response: same shape as /login response.

Flow:
1. `fp = fingerprint(refresh_token)`
2. Look up `fp` — if missing, 401.
3. Generate new `refresh_token_new`; `new_fp = fingerprint(new)`.
4. Call `store.rotate(fp, new_fp, subject)` — atomic.
5. Sign new access token.
6. Return both.

Rate limit: 10/min/subject via `TokenBucket`.

### 4.3 Multi-worker deployment note

Under `uvicorn --workers N>1`, the in-process `asyncio.Lock` in the
reference rotate is NOT cross-worker atomic. Deployments MUST use the Redis
backend which provides cross-worker atomicity via `MULTI/EXEC`. The
in-memory backend is tests-only.

## 5. Dependencies (`dependencies.py`)

```python
async def bearer_token(
    authorization: Annotated[str | None, Header()] = None,
) -> VerifiedClaims:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    token = authorization.removeprefix("Bearer ")
    try:
        return verify_access_token(token)
    except InvalidTokenError:
        raise HTTPException(401, "invalid token")  # uniform 401 — no oracle
```

## 6. Rate-limiting (`ratelimit.py`)

`TokenBucket` wraps `cachetools.TTLCache(maxsize=4096, ttl=120)` with an
`asyncio.Lock` per-subject. Public surface: `async def consume(subject: str)
-> bool`. Exposed as a dependency so tests can inject a fast bucket.

## 7. Types (`models.py`)

```python
TokenType = Literal["access", "refresh"]
ACCESS: TokenType = "access"
REFRESH: TokenType = "refresh"
```

All stringly-typed token kinds replaced with the `TokenType` alias.

## 8. Tests

Target: 90%+ line coverage on `auth/*.py` (excluding `__init__.py` re-exports).

Cases (non-exhaustive):
- sign→verify round trip
- bad signature → `InvalidTokenError`
- expired token → `InvalidTokenError`
- rotation deletes old, issues new, both atomic
- concurrent rotate on same old token → exactly one succeeds
- crash mid-rotate → janitor cleans pending
- rate-limit returns 429 after budget exhausted
- mixed-case email in login → canonical lowercase in JWT sub

## 9. Dependencies

```
fastapi>=0.110
python-jose[cryptography]>=3.3
cachetools>=5.3
redis>=5.0
pydantic>=2.5
```

## 10. Security properties summary

| Property | Mechanism |
|---|---|
| Token secrecy | HS256 with per-kid key, HMAC-peppered refresh fingerprint |
| Forward secrecy on rotation | old refresh atomically invalidated on use |
| Algorithm confusion resistance | explicit `algorithms=["HS256"]`, no unverified-header reads |
| Oracle resistance | uniform 401 on all verify failures, fixed latency on login failures |
| Key rotation | kid-based, one-cycle grace window, documented procedure |
| Rate limiting | per-IP on login, per-subject on refresh |
| Crash safety on rotation | insert-new-first + pending flag + janitor |

---

## Cops passing this plan

- Phase 1: P1 (cycle 2) PASS, P2 (cycle 2) PASS.
- Phase 2: P3 PASS cycle 1, P4 PASS cycle 2 (after rotation-race fix).

## Outstanding open items for Phase 3 implementer

- Generate and commit an `AUTH_KEY_ROTATION.md` operator doc. (Required by
  P3's "rotation procedure must be documented" feedback.)
- Wire the `janitor` task into FastAPI lifespan startup, not module import.
- Add a `pre-commit` hook enforcing that `PEPPER` and `JWT_SIGNING_KEY` are
  never hardcoded in test fixtures.
