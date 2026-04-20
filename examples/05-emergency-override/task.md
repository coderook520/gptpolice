# 05 — Emergency Override (§14): GPG-Signed Loop-Cap Relaxation

The emergency override is the last-resort escape hatch for one specific
condition: **gptpolice has hit the 20-loop auto-pass ceiling on a CRITICAL
finding, and the human needs to extend the loop budget to attempt more
fixes.** It does *not* bypass the critical, does *not* touch
`FORBIDDEN_PATHS`, and does *not* skip Phase 4.

This example walks the full flow end-to-end.

---

## Scenario

A long-running task, `police-9e8d7c6b5a`, has been in Phase 2 loop for hours.
A CRITICAL finding in the refresh-token rotation keeps getting a new variant
each cycle — War fixes one race and P4 flags another. At loop 20, gptpolice
halts per §4:

```
$ gptpolice report police-9e8d7c6b5a
TASK_ID=police-9e8d7c6b5a
Phase: 2
Status: HALTED
Reason: loop-cap-reached-with-critical
Critical findings outstanding: 1 (refresh rotation — ephemeral key race)
Agents used: 44 of 20 per-phase soft cap
Last P4 verdict: REJECT CRITICAL cycle 20
```

Per §4 this is not an error — it is the protocol working. The critical cannot
auto-pass. Rook has three options:

1. Accept P4's required fix, run one more substantive loop, and hope it lands.
2. Escalate via §9 (abandon the task, pick a different design).
3. **Emergency override the loop cap** — if Rook believes the fix path is
   genuinely converging and just needs more loops.

Rook picks option 3.

---

## Step 1 — Rook signs a token locally

Emergency tokens are GPG-detached-signed files. Only Rook's private key can
produce one; gptpolice verifies with the public key at
`~/.claude/rook-emergency-pubkey.asc` (chattr +i, set in §0.6).

```bash
REASON="task police-9e8d7c6b5a converging on refresh rotation fix; need +20 loops"
HASH=$(echo -n "$REASON" | sha256sum | cut -c1-16)
TOKEN_DIR=~/.claude/rook-emergency-tokens

echo "EMERGENCY CONFIRMED: $REASON" > "$TOKEN_DIR/$HASH.token.txt"
gpg --detach-sign --armor --local-user rook@local \
    --output "$TOKEN_DIR/$HASH.token.asc" \
    "$TOKEN_DIR/$HASH.token.txt"
```

Two files are produced:

- `~/.claude/rook-emergency-tokens/a4f3b2c1d0e9f8a7.token.txt` — the reason.
- `~/.claude/rook-emergency-tokens/a4f3b2c1d0e9f8a7.token.asc` — GPG signature.

Rook's private key stays in their GPG keyring, protected by passphrase. The
agent process runs under Rook's UID but has no access to the passphrase — it
*cannot* sign a token on its own. This is cryptographic separation, not
permission separation (§14).

---

## Step 2 — Rook invokes with the emergency flag

```bash
gptpolice resume police-9e8d7c6b5a --emergency
```

---

## Step 3 — gptpolice verifies the token

The CLI runs the verification path in §14:

```
[emergency] scanning ~/.claude/rook-emergency-tokens/ ...
[emergency] found 1 unconsumed token: a4f3b2c1d0e9f8a7
[emergency] verifying GPG signature with ~/.claude/rook-emergency-pubkey.asc
[emergency]   gpg --verify a4f3b2c1d0e9f8a7.token.asc a4f3b2c1d0e9f8a7.token.txt
[emergency]   → Good signature from Rook Emergency Auth <rook@local>
[emergency]      fingerprint: 3A4F 9C2E 1B7D 5E8A 6C0F ...
[emergency] reason: "task police-9e8d7c6b5a converging on refresh rotation
            fix; need +20 loops"
[emergency] rate limit check: 0 emergency invocations in last 24h — OK
[emergency] monotonic clock check: NOW > LAST_TS → OK
[emergency] FORBIDDEN_PATHS intersection check: 0 target paths under
            FORBIDDEN_PATHS — OK
[emergency] override applies to: loop-cap relaxation only (critical findings
            STILL cannot auto-pass; Phase 4 STILL runs; no FORBIDDEN_PATHS
            writes permitted)
[emergency] consuming token: rm a4f3b2c1d0e9f8a7.token.{txt,asc}
[emergency] audit append: ~/.claude/police-emergency-audit.md
```

Both token files are deleted (one-shot consumption). Replay requires a fresh
signature.

---

## Step 4 — Audit log entry

Appended to `~/.claude/police-emergency-audit.md` (chattr +a):

```markdown
## 2026-04-20T18:14:27Z — Emergency Override
- Token file: [SENSITIVE:a4f3b2c1d0e9:token]
- GPG signer: 3A4F 9C2E 1B7D 5E8A 6C0F 1234 5678 9ABC DEF0 1234
- Reason (from token): task police-9e8d7c6b5a converging on refresh rotation
  fix; need +20 loops
- Override scope: loop-cap relaxation only (Phase 2, +20 loops beyond the
  soft cap at loop 20)
- Files modified: none yet (Phase 2 still under review — no Write/Edit has
  been executed as a consequence of this override)
- FORBIDDEN_PATHS intersection: none
- Retroactive P4 verdict: PENDING (will be scheduled via §B.7 after task
  completion)
```

---

## Step 5 — Task resumes with extended loop budget

```
[task police-9e8d7c6b5a] phase 2 loop 21 begins
[task police-9e8d7c6b5a] War submits revision: use compare-and-swap on the
  rotation-token keyed by old-HMAC; handle the ephemeral-key race via a
  generation counter in the store.
[task police-9e8d7c6b5a] P4 cycle 21 launched ...
```

P4 cycle 21 returns PASS. Critical closed. Phase 2 completes. Task proceeds
to Phase 3 and Phase 4 **normally — no phase is skipped**. This is load-
bearing: §14 loop-cap relaxation does not shortcut Phase 4 audit.

At task completion, gptpolice schedules the retroactive §B.7 review:

```
[retroactive-p4] reviewing emergency at 2026-04-20T18:14:27Z
[retroactive-p4] reason: "converging on refresh rotation fix; need +20 loops"
[retroactive-p4] question: was this emergency justified?
[retroactive-p4] VERDICT: JUSTIFIED
[retroactive-p4] reasoning: the task demonstrably converged in loop 21 with
  a substantive architectural improvement (generation counter + CAS) that
  required extending the loop budget past the soft cap. The skipped phases
  would not have produced a different fix. No alternative — abandoning via
  §9 would have thrown away 20 loops of valid narrowing.
[retroactive-p4] audit log updated: Retroactive P4 verdict: JUSTIFIED
```

---

## What §14 emergency override does NOT allow

This is the important part. A misread of §14 is dangerous, so gptpolice is
loud about the limits:

| Thing you might want | §14 answer |
|---|---|
| Skip Phase 4 audit | **NO** — §14.5 mandates "Phase 4 always runs" |
| Write to any `FORBIDDEN_PATH` | **NO** — §14.2 "hard refuse" |
| Auto-pass a CRITICAL finding | **NO** — §14 only relaxes loop cap, not critical floor |
| Bypass credential scrubber | **NO** — scrubber still runs; exit 2 on missing gitleaks |
| Skip the append-only audit | **NO** — audit entry is mandatory, file is chattr +a |
| Re-use a token | **NO** — tokens are one-shot; War deletes on success |
| Invoke >2 times per 24h | **NO** — rate-limited by grepping audit-log timestamps |
| Survive a backward clock jump | **NO** — monotonic-clock sanity check halts |

If any of those is what you actually need, the right answer is §9 escalation:
halt the task, write the payload, return decision to Rook.

---

## Token format — full reference

```
~/.claude/rook-emergency-tokens/
  <hash16>.token.txt   ← plaintext reason, one line: "EMERGENCY CONFIRMED: ..."
  <hash16>.token.asc   ← ASCII-armored detached GPG signature over token.txt
```

Where `<hash16>` is the first 16 hex chars of `sha256(reason)`. Using the
hash as the filename makes multiple pending tokens independently addressable
and makes the reason tamper-evident (changing the reason changes the
filename).

gptpolice verifies by running `gpg --verify token.asc token.txt`. No other
verification path exists. If `gpg` is unavailable, emergency override is
unavailable — no regex/sha fallback. That is intentional.

---

## One-liner summary

**Emergency override = "I know the loop cap was protecting me, and I am
consenting in writing (cryptographically) to relax it for exactly this
task, for this reason, once."** It is not a magic bypass — it is a narrow,
signed, audited exemption for the one condition it exists to cover.
