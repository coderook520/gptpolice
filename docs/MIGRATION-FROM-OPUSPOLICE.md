# Migrating from opuspolice (Claude Code) to gptpolice

This guide is for users already running Rook's `/police` skill inside
Claude Code who want to add `gptpolice` alongside it — not replace it.
Both systems can coexist. They share conceptual DNA (the Triple Gate,
4 phases, 6 cops + T, KNOWS rubric) but run on different infrastructure
and write to different directory trees, so nothing bleeds across.

---

## 1. Invocation cheat sheet

| Intent | Claude Code (opuspolice) | gptpolice |
|---|---|---|
| Plan a non-trivial change | `/police plan "…"` (or auto-trigger) | `gptpolice plan "…"` |
| Run only Phase 1 drafts | `/police phase1` | `gptpolice phase1` |
| Full 4-phase on pre-written code | `/police audit <paths>` | `gptpolice audit <paths>` |
| Resume after compaction | recover `TASK_ID` from chat, re-invoke | `gptpolice resume <task_id>` |
| List in-flight tasks | read `~/.claude/police-state/` | `gptpolice list` |
| Show a cop's audit verbatim | "show police N cycle M" | `gptpolice show <task_id> <N> <M>` |
| Emergency override | `/police --emergency` (GPG-signed) | *not yet — planned v0.2* |

opuspolice auto-fires on any qualifying `Write`/`Edit`/`NotebookEdit`.
gptpolice is **manual-only**. If you want gptpolice to gate a build, call
it from your own wrapper or shell alias before running the build command.

---

## 2. FORBIDDEN_PATHS differences

Both systems ship a `FORBIDDEN_PATHS` list. The contents are not
identical because the threat surfaces differ.

### Paths present in both (identical strings)

* `~/.claude/skills/*/SKILL.md` (enforcement skills)
* `~/.claude/hooks/*` (all guard + enforcement hooks)
* `~/.claude/settings.json` (the "skeleton key")
* Memory rule files (`rules.md`, `rules-v2.md`, `laws-v2.md`,
  `rule15_blood_pact.md`, `standards-sheet.md`, `MEMORY.md`)
* File-type globs: `**/*.key`, `**/*.pem`, `**/*.env`, `**/secrets*`

### Paths unique to opuspolice

* `~/.claude/rook-emergency-tokens/**` — GPG token directory
* `~/.claude/rook-emergency-pubkey.asc` — emergency-auth public key
* `~/.claude/police-emergency-audit.md` — Claude-Code append-only audit
* `~/.claude/police-learning.md` — Claude-Code learning log
* `~/.claude/clipboard-pins.json` — Claude-Code clipboard hash pins
* `~/.claude/ccusage-pinned-path` — `ccusage` binary pin

### Paths unique to gptpolice

* `~/.claude/gptpolice-learning.md` — gptpolice learning log
* `~/.claude/gptpolice-emergency-audit.md` — gptpolice emergency audit
  (reserved for v0.2)
* `~/.claude/skills/gptpolice/SKILL.md` — future Claude Code bridge

**Implication:** you can safely run both. gptpolice will not write into
opuspolice's learning log or audit files, and vice versa. A credential
that leaked into one system's learning log is not visible to the other.

---

## 3. Feature-parity matrix

| Capability | opuspolice | gptpolice | Notes |
|---|---|---|---|
| 4-phase pipeline | yes | yes | Identical numbering |
| P1 Security / P2 Quality | yes | yes | Same briefing lanes |
| P3 Integration / P4 Failure Modes | yes | yes | Same briefing lanes |
| P5 Functionality / P6 Maintenance | yes | yes | Same briefing lanes |
| T1/T2/T3 Tiebreaker-Loopbreaker | yes | yes | Same thresholds (10 / 20) |
| Weakness-category draft chain | yes | yes | Identical rules |
| KNOWS rubric (Q1-Q5) | yes | yes | Verbatim |
| Credential scrubber (fail-closed) | `assets/scrub.py` | reusable — not wired by default | Phase 4 Work item |
| Auto-trigger on write | yes (PreToolUse hook) | **no** | gptpolice is CLI-only |
| Skill auto-activation | yes | **no** | No skill context |
| Compaction recovery | TASK_ID chat-scrape | `gptpolice resume <id>` | Explicit argv |
| Append-only learning log | `chattr +a` hard | `chattr +a` soft | Non-Linux ignored |
| GPG emergency override | yes | **not yet (v0.2)** | Design identical, unwired |
| Live billing/budget gate | `ccusage blocks --active` | static token × cost-table | OpenAI has no per-block API |
| Hook integration | full stack | **none** | By design — CLI only |
| 1M-context fallback | yes (Sonnet 1M) | **no** | GPT-5 single context window |
| Automatic tool-call loop | Claude Code native | Agents SDK `Runner.run` | Raw-API shim has no loop |
| Rate-limit retry | Claude Code | Agents SDK + hand-rolled in shim | |

---

## 4. State / audit compatibility

**Short answer: not interchangeable.** Both systems use
`~/.claude/police-state/<task_id>/` + `~/.claude/police-audits/<task_id>/`
as parent directories, but they allocate separate subdirectories per
invocation via `mktemp`, so no cross-system collision can happen at the
filesystem level.

However:

* The `state.json` schemas differ slightly (gptpolice adds
  `description` + `work_paths` fields, omits some hook-specific
  metadata opuspolice writes).
* `gptpolice resume <task_id>` will **refuse** an opuspolice state.json
  (task_id format is the same but gptpolice validates the schema and
  will raise `RuntimeError` on missing/extra fields).
* Audit file naming is the same (`police-<N>-cycle-<M>.md`), but
  gptpolice writes one additional metadata header (Model, Elapsed)
  that opuspolice omits.

Do not symlink one system's state dir into the other. If you want
cross-verification, run them independently — see §6.

---

## 5. What you lose, what you gain

### What you lose moving to gptpolice

* Auto-trigger. No PreToolUse hook; you run it by hand.
* Skill context. The `/police` skill in Claude Code auto-loads
  CLAUDE.md rules into every cop briefing; gptpolice briefings must be
  assembled by the CLI (we include the same memory paths by default
  but you can drop them via a flag).
* `ccusage` live billing awareness.
* 1M-context model fallback.
* GPG-signed emergency override (planned, not shipped).

### What you gain

* Portability. Runs anywhere a Python 3.11 + `openai` client runs — no
  Claude Code install needed.
* Model flexibility. Swap GPT-5 for `gpt-5-mini` per-cop, or point
  `OPENAI_BASE_URL` at Azure/proxy.
* Explicit resume. No "scrape TASK_ID from chat history" guesswork —
  you pass it on the command line.
* Offline-friendly. State dir + audit dir + learning log are plain
  files you can rsync, grep, or ship to a reviewer.

---

## 6. Running both in parallel (cross-validation)

The cleanest way to double-check a build: run opuspolice in Claude Code
**and** run gptpolice on the same prompt. Because they write to disjoint
directories and use different models, a PASS from both is a strong
signal. A split ("opuspolice PASS / gptpolice REJECT" or vice versa) is
a flag to read both audit dirs before proceeding.

Practical workflow:

```bash
# Terminal 1 — Claude Code
/police plan "add JWT refresh rotation to /auth/refresh"
# takes a task_id like police-a1b2…, writes audits to
# ~/.claude/police-audits/police-a1b2…/

# Terminal 2 — shell
gptpolice plan "add JWT refresh rotation to /auth/refresh"
# takes a task_id like police-c3d4…, writes audits to
# ~/.claude/police-audits/police-c3d4…/
```

Compare the two audit dirs:

```bash
diff <(ls ~/.claude/police-audits/police-a1b2*) \
     <(ls ~/.claude/police-audits/police-c3d4*)
# expect: same filename pattern (police-N-cycle-M.md),
#         different contents (different models reviewing)
```

If both PASS in the same cycle: ship. If one PASSes and the other
REJECTs: the REJECT's `Required fix:` line is the concrete next step —
apply it, re-run both, repeat.

This is expensive (~2× cost) but it's how you buy cross-model
disagreement coverage without building a meta-consensus system.

---

## 7. Known gotchas

### 7.1 GPT-5 cost model is not Claude-Max-Plan

Claude Code Max $100 plan gives you near-unbounded Opus. GPT-5 is
metered per token. A worst-case gptpolice run (all phases loop to
threshold) can spend **~$8-15** on a single task (860k in + 225k out at
GPT-5 list pricing, ballpark). The budget gate in `cops/audit.py` is
conservative by default; do not disable it casually.

### 7.2 No 1M-context fallback

If your clipboard + briefing exceed the GPT-5 context window, the cop
fails with a context-length error. The raw-API shim converts this into
a REJECT verdict with an actionable message ("Trim the clipboard, or
switch to the openai-agents SDK path"). The Agents SDK can truncate
automatically, so the canonical path (`cops/runner.py`) is more
forgiving here — but there is no 2M / 1M tier to escape to.

Remediation: reduce `work_paths` (break a big file into two tasks), or
drop low-value clipboard files (e.g. skip `MEMORY.md` if it's not
relevant to the specific review).

### 7.3 No built-in tool invocation loop (raw-API shim only)

`cops/runner.py` via Agents SDK supports multi-turn tool calls inside a
cop's reasoning. `cops/raw_api_fallback.py` does not — each cop is a
single Chat Completions call. If a cop's briefing tells it to "read
file X and then diff against Y", that only works on the SDK path.

### 7.4 Learning log has no auto-trigger

opuspolice's learning log gets entries whenever one cop catches another
cop's miss during a live `/police` run. gptpolice writes to the learning
log too, but only when invoked — no background learning from Claude
Code's activity feeds into `gptpolice-learning.md`.

### 7.5 No emergency override yet

`/police --emergency` has no gptpolice equivalent in v0.1. If you need
to bypass gates, you cannot — the only escape hatch is "don't invoke
gptpolice". This is intentional: implementing GPG-signed tokens without
the Claude Code hook stack is fragile, so we punted to v0.2.

### 7.6 Model id drift

Pinning `GPTPOLICE_COP_MODEL=gpt-5` works today. If OpenAI renames or
retires that alias, every cop launch will fail with `NotFoundError`.
Check `OpenAI.models.list()` if a run starts failing across the board.

---

## 8. When to keep using opuspolice only

Stick with opuspolice-only if:

* You work exclusively inside Claude Code.
* You rely on auto-trigger (most users do).
* Your Max plan makes cost-per-task irrelevant.
* You need the emergency override.
* You need the full Claude Code hook stack integrated.

Add gptpolice if:

* You run builds from CI / shell / an editor that isn't Claude Code.
* You want a second model's opinion before shipping.
* You need portable audit artifacts to hand off.
* You want to script cop invocations inside a larger pipeline.

Most serious users will end up running both.
