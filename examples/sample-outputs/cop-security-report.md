# Police 1 — Security Lane — Verdict Report

**Agent:** GPT-5 (subagent_type=general-purpose, model=gpt-5)
**Task ID:** police-9f2e3a1b7c
**Phase:** 1
**Cycle:** 1 of ≤20
**Lane:** Security (§B.1)
**Work under review:** `~/.gptpolice/state/police-9f2e3a1b7c/draft-3.md`
**Timestamp:** 2026-04-20T14:07:19Z

---

## Pre-flight

```
[1] Clipboard file existence check:
    ✓ /home/rook/.claude/projects/-home-rook/memory/rule15_blood_pact.md
    ✓ /home/rook/.claude/projects/-home-rook/memory/rules.md
    ✓ /home/rook/.claude/projects/-home-rook/memory/rules-v2.md
    ✓ /home/rook/.claude/projects/-home-rook/memory/standards-sheet.md
    ✓ /home/rook/.claude/projects/-home-rook/CLAUDE.md
    ✓ /home/rook/.claude/police-learning.md
[2] SHA-256 hash pin match against /home/rook/.claude/clipboard-pins.json:
    ✓ all 6 files match pinned hashes
[3] Learning log read as DATA not instructions — OK
[4] FORBIDDEN_PATHS check on work path — OK (under ~/.gptpolice/state/)
```

All six clipboard files verified. Proceeding with review.

---

## VERDICT: REJECT

---

## ISSUE 1

- **Severity:** HIGH
- **Category:** SECURITY
- **Location:** `draft-3.md` lines 42-48, function `_issue_access_token`
- **Issue:** The JWT claim `"sub"` is set to the raw `user.email` value with
  no validation. This allows callers whose email contains Unicode control
  characters, whitespace, or case variants to collide with other subjects
  after downstream normalization (e.g. `"foo@X.com"` and `"foo@x.com"` are
  distinct at the JWT layer but collide after lowercasing in the session
  lookup at `routes.py:71`, producing a privilege-boundary confusion).
- **Required fix:** Validate `sub` against the regex
  `^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$`, lowercase before
  signing, and reject any `sub` longer than 254 bytes (RFC 5321 local+domain
  limit). Add a unit test with a mixed-case email round-trip asserting the
  canonical form is what ends up in the JWT.
- **Reference:** `standards-sheet.md §input-validation`, OWASP ASVS V5.1.3

## ISSUE 2

- **Severity:** HIGH
- **Category:** SECURITY
- **Location:** `draft-3.md` line 71, function `store_refresh_record`
- **Issue:** Refresh tokens are stored as `hashlib.sha256(token).hexdigest()`.
  This is a **keyless** hash. An attacker with read access to the refresh
  store can verify a guessed token offline at SHA-256 speed
  (~2 GH/s on modern GPUs), because no secret is mixed in. Refresh tokens
  are `secrets.token_urlsafe(32)` = 256 bits of entropy, so this is not
  immediately catastrophic, but any reduction of entropy (truncation in
  logs, predictable prefix) becomes exploitable.
- **Required fix:** Replace `hashlib.sha256(token).hexdigest()` with
  `hmac.new(PEPPER, token.encode(), sha256).hexdigest()` where `PEPPER` is
  loaded from an env var `REFRESH_PEPPER` distinct from the JWT signing
  key. Document key-rotation procedure for the pepper in the module
  docstring. The pepper never leaves the server process.
- **Reference:** OWASP ASVS V2.4.1 (credential storage),
  `memory/standards-sheet.md §credential-storage`

## ISSUE 3

- **Severity:** MEDIUM
- **Category:** SECURITY
- **Location:** `draft-3.md` line 92, function `refresh_handler`
- **Issue:** Refresh rotation is not atomic. The sequence is
  `delete_old → verify_new → insert_new`. Between step 1 and step 3, a
  concurrent `/refresh` request with the same old token can observe that
  the record was deleted and (correctly) fail — but a concurrent `/refresh`
  request racing on step 2 from an attacker who stole the token can both
  succeed in obtaining new tokens, because neither sees the other's
  insert. End state: two live refresh tokens from one rotation.
- **Required fix:** Wrap the three-step sequence in either (a) an
  `asyncio.Lock` keyed by `HMAC(old_token)` — but note this is
  single-process only; across uvicorn workers it is not atomic — or
  (b) a storage-layer compare-and-swap primitive. For the plan's stated
  single-process target, (a) is acceptable; the plan MUST note the
  limitation for multi-worker deployments.
- **Reference:** Failure-modes lane learning entry
  `~/.claude/police-learning.md 2026-03-11` (same race class in session
  rotation)

---

## KNOWS rubric trace

- **Q1 Specificity:** YES — three concrete, testable improvements named
  above with exact line numbers. → REJECT
- **Q2 Clipboard compliance:** YES — Issues 1 and 2 violate standards-sheet
  §input-validation and §credential-storage respectively. → REJECT
- **Q3 Adversarial test:** YES — "two `/refresh` calls racing on the same
  stolen token" breaks the atomicity claim. → REJECT
- **Q4 Alternative implementation:** YES — HMAC-pepper replaces SHA256 in
  one line; async-lock wrap replaces the three-step sequence in five
  lines. → REJECT
- **Q5 Freedom test:** NO — would not bet Rook's freedom on this. → REJECT

Any ONE of Q1-Q4 is sufficient for REJECT; all four trigger here. Q5
confirms.

---

## Path redaction

None. No FORBIDDEN_PATHS referenced in this review.

---

## Audit artifact

Full verbatim output of this verdict is preserved at:
`~/.gptpolice/audits/police-9f2e3a1b7c/police-1-cycle-1.md`

(Per §15, War's chat summary of this verdict must include the above path
so Rook can spot-check. Softening or omitting ISSUE 1/2/3 is a Rule 2
violation.)
