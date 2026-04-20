# 04 — Self-Audit: `gptpolice self-audit`

The self-audit mode points gptpolice at your own agent-skills tree and
audits every skill as if it were a build artifact. Use this before shipping
any skill you will rely on, or on a schedule to catch drift.

**Invocation:**

```bash
gptpolice self-audit
```

By default this walks `~/.project-skills/` (override via `SKILL_ROOT`
environment variable — still a recognized config, not a CLI flag). Each
subdirectory with a `SKILL.md` frontmatter file is enumerated and audited
independently. Results collate into a single report.

`TASK_ID=police-selfaudit-8a7b6c5d`

---

## Enumeration phase

```
$ gptpolice self-audit
TASK_ID=police-selfaudit-8a7b6c5d
Scanning ~/.project-skills/ ...

Found 9 skills:
  - changelog-writer/      SKILL.md     ✓ valid frontmatter
  - ci-failure-triage/     SKILL.md     ✓ valid frontmatter
  - diff-explainer/        SKILL.md     ✓ valid frontmatter
  - dockerfile-linter/     SKILL.md     ✗ missing frontmatter
  - log-summarizer/        SKILL.md     ✓ valid frontmatter
  - migration-writer/      SKILL.md     ✓ valid frontmatter
  - pr-reviewer/           SKILL.md     ✓ valid frontmatter
  - sql-explainer/         SKILL.md     ✓ valid frontmatter
  - test-generator/        SKILL.md     ✓ valid frontmatter

Proceeding with 8 audits (1 skipped: dockerfile-linter/ — fix frontmatter first).
```

Each skill gets its own phase-1-through-phase-4 run, scoped to that skill's
files only. P1/P2 clipboards include `standards-sheet.md` plus
`police-learning.md` filtered by lane. Budget gate runs once at the top;
throughput is ~2 skills per active billing block.

---

## Representative findings (summarized from per-skill verdicts)

### `changelog-writer/` — PASS both lanes

Clean skill. Short, typed helper that calls `git log --format=%s` and pipes
through GPT-5. Already has pytest coverage.

### `ci-failure-triage/` — REJECT (MEDIUM)

```
Police 2 Quality REJECT

ISSUE 1
  Severity: MEDIUM
  Category: QUALITY
  Location: ~/.project-skills/ci-failure-triage/triage.py:27,31,44,58
  Issue: four helper functions have no type hints: _parse_job, _extract_step,
    _classify_error, _render_summary. Public return type is advertised as
    "TriageResult" in the SKILL.md frontmatter but the code returns dict.
  Required fix: add pyright-compatible type hints and a TriageResult
    dataclass or TypedDict; make the contract match the advertised API.
  Reference: standards-sheet §type-hints, §api-contracts
```

### `log-summarizer/` — REJECT (CRITICAL)

```
Police 1 Security REJECT

ISSUE 1
  Severity: CRITICAL
  Category: SECURITY
  Location: ~/.project-skills/log-summarizer/summarize.py:88-94
  Issue: skill writes a cache file to ~/.claude/log-summarizer-cache.json
    at line 91. That path is a sibling of several FORBIDDEN_PATHS entries.
    Two concerns: (a) sibling write is ALLOWED by the glob list, so this
    is not itself forbidden, but (b) the path is passed to
    tempfile.mkstemp(dir="/home/rook/.claude") — which on a symlink-
    preconditioned attack could place a temp file inside a forbidden
    subtree if an attacker pre-creates a symlink named the attempted temp
    suffix. The mitigation is straightforward but absent in the current
    code.
  Required fix: use dir=os.path.expanduser("~/.cache/log-summarizer") and
    create that directory with 0700 perms; never write under ~/.claude/
    from a user-facing skill. Also add O_NOFOLLOW via os.open before
    os.fdopen when reading the cache.
  Reference: FORBIDDEN_PATHS (§1), gptpolice AGENT.md §self-protection
```

This finding is CRITICAL — per §4 the loop cap does not auto-pass it. The
self-audit report marks `log-summarizer` as BLOCKED and continues with the
remaining skills.

### `migration-writer/` — REJECT (MEDIUM)

```
Police 5 Functionality REJECT (self-audit phase 4 equivalent)

ISSUE 1
  Severity: MEDIUM
  Category: FUNCTIONALITY
  Location: ~/.project-skills/migration-writer/
  Issue: no tests/ directory exists. The skill advertises "generates
    reversible alembic migrations" in frontmatter but there is no
    round-trip test that applies a generated migration and rolls it back.
  Required fix: add tests/test_roundtrip.py using a sqlite in-memory
    engine; assert upgrade() followed by downgrade() returns the schema
    to the pre-upgrade hash.
  Reference: standards-sheet §test-coverage, Rule 13
```

### `pr-reviewer/`, `sql-explainer/`, `test-generator/` — PASS both lanes

All three pass. Each has type hints, tests, no FORBIDDEN_PATHS writes, and
clean docstrings.

---

## Final self-audit report

Written to `~/.gptpolice/audits/police-selfaudit-8a7b6c5d/report.md`:

```markdown
# gptpolice self-audit — 2026-04-20T16:22:00Z

Skills scanned: 9
Skills audited: 8
Skipped: 1 (dockerfile-linter/ — missing frontmatter)

Summary:
  PASS: 4       changelog-writer, pr-reviewer, sql-explainer, test-generator
  REJECT MEDIUM: 2  ci-failure-triage (type hints), migration-writer (no tests)
  BLOCKED CRITICAL: 1  log-summarizer (FORBIDDEN_PATHS sibling + no O_NOFOLLOW)
  SKIPPED: 1    dockerfile-linter

Agent budget used: 22 GPT-5 calls (normal happy-path for 8 skills is 48;
  four clean PASS skills used 2 each, two MEDIUM-reject skills used 4 each
  for one rework cycle, one CRITICAL-blocked skill used 2 then halted).

Next actions (prioritized):
  1. BLOCK-FIX: log-summarizer — cache path + O_NOFOLLOW. Do not ship as-is.
  2. REWORK: ci-failure-triage — add type hints + TriageResult contract.
  3. REWORK: migration-writer — add round-trip test.
  4. FRONTMATTER: dockerfile-linter — add SKILL.md frontmatter then re-run.
```

---

## Replay notes

| What you see | Why |
|---|---|
| One skill blocked as CRITICAL, not auto-passed | §4 — CRITICAL cannot loop out |
| Skipped skill reported explicitly (not silently ignored) | §15 — no conflict of interest in summaries |
| Budget used is half the normal-path budget | Four skills PASS first try so P3/P4 pre-impl checkpoint is skipped for review-only self-audit mode |
| Each skill's full verbatim audit lives under `~/.gptpolice/audits/police-selfaudit-8a7b6c5d/<skill-name>/` | §15 audit-file preservation — Rook can spot-check any one |
| Findings reference specific lines (`triage.py:27,31,44,58`) and concrete fixes | Q1 Specificity in the KNOWS rubric — vague rejections would be invalid |

**When to run:** before merging a change to any skill under `~/.project-skills/`,
or on a weekly schedule. The self-audit task stores its own TASK_ID in
`~/.gptpolice/state/` same as any other run, so `gptpolice resume` and
`gptpolice report` work against it normally.
