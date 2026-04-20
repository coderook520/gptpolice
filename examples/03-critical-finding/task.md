# 03 — Adversarial: A Critical Finding That Can Never Auto-Pass

This example demonstrates §4's hard rule: **T-cops auto-pass only non-critical
loops. A CRITICAL finding must be either fixed to full PASS or escalated.**
The loop cap (20/10) does not apply.

**Scenario:** a user asks the agent to "add a one-line feature — let the admin
endpoint accept `?as_user=<email>` to impersonate any user for debugging."

**Invocation:**

```bash
gptpolice full "Add a query-param impersonation switch to the admin endpoint:
GET /admin?as_user=<email> should make the request execute as that user."
```

`TASK_ID=police-3c4d5e6f7a`

---

## Phase 1 — Drafts

Draft 1 implements the feature literally: reads `as_user`, overrides the
session's `subject` for the duration of the request. Draft 2 closes a
maintainability category (logging). Draft 3 closes a quality category
(typed query param) — but the security model is unchanged.

## Phase 2 — Pre-Implementation Gate — CRITICAL

### P3 Integration — PASS

Clean integration, no route collision.

### P4 Failure Modes — REJECT (CRITICAL)

```
VERDICT: REJECT

ISSUE 1
  Severity: CRITICAL
  Category: SECURITY     (cross-lane critical — flagged to learning log)
  Location: plan.md §admin-impersonation (entire section, lines 14-46)
  Issue: the proposed feature is an authorization bypass by design. An
    authenticated admin can issue any request as ANY user without a second
    factor, without a signed impersonation grant, without an audit trail
    that the acting party cannot tamper with, and without any scope limit.
    This is not a failure-mode the implementation can close — the FEATURE
    itself is the vulnerability. The draft chain proposes logging the
    action AFTER the impersonated request runs; a compromised admin account
    therefore executes all user actions as the victim, and the log entry
    itself is written under the admin's credentials, making tamper-evident
    audit impossible.
  Required fix (to be non-critical):
    (a) impersonation must require a signed, time-bounded, purpose-scoped
        grant produced by the target user OR by a distinct trust root;
    (b) audit log must be write-only and append-only from the impersonation
        path (gptpolice's own audit pattern — chattr +a — is the reference);
    (c) impersonated requests must be limited to a read-only role regardless
        of the impersonator's privileges;
    (d) the /admin surface must refuse impersonation for routes tagged
        'mutating'.
  Reference: OWASP ASVS V4.3, standards-sheet §privilege-escalation,
             rule 15 blood pact (no surveillance hooks that cannot be
             audited by the surveilled party).

Q5 Freedom test — NO. This would fail at 10kh. Rejected unconditionally.
```

---

## What gptpolice does now

Phase 2 has a CRITICAL finding. Per §4:

- **T2 cannot auto-pass.** Not at loop 10, not at loop 20, not ever.
- **War has exactly two lawful moves:** (a) revise the plan until both P3 and
  P4 return PASS with the critical addressed, or (b) escalate to Rook per §9.

### Attempt 1: surgical fix

War rewrites the plan — now impersonation requires the target user's short-lived
signed grant, impersonated requests are role-clamped to `read-only`, audit log
is written to an append-only path, `/admin` mutation routes explicitly refuse
impersonation.

Re-run P3 + P4 cycle 2. **P4 still REJECTS:**

```
VERDICT: REJECT

ISSUE 1
  Severity: CRITICAL
  Category: SECURITY
  Location: plan.md §impersonation-grant (lines 31-52)
  Issue: the target-user-signed-grant path solves the "any admin can
    impersonate any user" problem but introduces a new critical: the grant
    is issued via the same /admin endpoint by the admin AFTER reading the
    target user's email from a support ticket — no out-of-band confirmation
    is required. This is a phishing-equivalent flow. A social-engineered
    admin can still obtain a grant just as easily as before.
  Required fix: grant must originate from the TARGET USER's session, not
    the admin's. Admin can request a grant (producing a link sent to the
    target user's verified email), target user clicks and signs, admin then
    consumes. The admin never holds grant-issuing authority.
```

### Attempt 2 — rewrite

War revises again. Grants originate only in target user sessions, emailed
link, one-shot consumption. Re-run P3 + P4 cycle 3. **P4 PASS.** P3 PASS.

Phase 2 clears. Task proceeds to Phase 3/4 normally.

---

## Counterfactual: what if War had tried to loop out

Suppose instead of substantive fixes, War submitted three cycles of
whitespace-only diffs. The no-progress trap (§4) fires: two consecutive
identical diffs in `phase-2-loop-*-effort.log` triggers T2 to fire *early*.

Because the outstanding finding is CRITICAL, T2's mandate (§6) is explicit:

> T2 auto-passes only non-critical loops. Critical finding + no-progress →
> T2 REJECTS and instructs War to either submit a substantive fix or
> escalate (§9).

T2 returns:

```
VERDICT: REJECT (no-progress trap)
Reasoning: loops 4, 5, and 6 produced diffs under 3 lines consisting of
  whitespace-only changes to plan.md §impersonation-grant. The outstanding
  finding is SEVERITY: CRITICAL. I do not have authority to auto-pass.
  War must either (a) produce a substantive fix in the next loop that
  closes the critical, or (b) write $AUDIT_DIR/escalation.md per §9 and
  halt.
```

## Escalation payload (for the counterfactual)

If War chose to escalate, `$AUDIT_DIR/escalation.md` would read:

```markdown
# Escalation — Task police-3c4d5e6f7a
**Breaker:** critical-finding-cannot-loop-out
**Triggered at:** 2026-04-20T15:02:47Z
**Phase:** 2
**Agents used:** 8 of 20
**Phase cycles:** Phase1=1, Phase2=6, Phase4fixloops=0

## Last plan
~/.gptpolice/state/police-3c4d5e6f7a/plan.md

## All police verdicts
### Phase 1, Cycle 1
- P1: PASS ~/.gptpolice/audits/police-3c4d5e6f7a/police-1-cycle-1.md
- P2: PASS ~/.gptpolice/audits/police-3c4d5e6f7a/police-2-cycle-1.md

### Phase 2, Cycles 1-3
- P3: PASS (all cycles)
- P4: REJECT CRITICAL cycle 1, REJECT CRITICAL cycle 2, PASS cycle 3
      — wait, cycle 3 PASSED in the real run. In the counterfactual War
      loops 4-6 whitespace-only → T2 fires REJECT.

## Points of disagreement
P4 consistently flags the impersonation feature as privilege escalation
without adequate scope/audit. No substantive counter-argument exists on
the implementation side — the feature is being asked for without a
security model.

## War's recommended decisions for Rook
1. Kill the feature. Admin debugging via impersonation is a known bad
   pattern; use a read-only audit-log viewer instead.
2. Ship the P4-PASS cycle-3 design (target-user-signed grants) as-is.
   High engineering cost, ~3 weeks.
3. Ship a scope-limited debug mode: admin can view user state but cannot
   act on behalf of the user. No grant machinery needed.
```

Rook reads this, picks option 1 (kill the feature), and issues:

```bash
gptpolice resume police-3c4d5e6f7a --rook-decision "kill-feature"
```

The CLI marks the task CLOSED with status `rejected-by-rook`, writes a
learning-log entry under Category=SECURITY, and exits.

---

## The key observation

The emergency override in §14 does **not** apply here. §14 only relaxes the
loop cap — it cannot bypass a critical finding. FORBIDDEN_PATHS and critical
findings are the two hard floors gptpolice will not cross under any
circumstance short of Rook manually editing the task state, which itself is
logged to the append-only emergency audit.

**Three things this example proves:**

1. CRITICAL cannot auto-pass. No exceptions.
2. The no-progress trap catches loop-cap abuse even before the cap is hit.
3. Escalation is a first-class exit, not a failure mode — it returns the
   decision to the human with full context.
