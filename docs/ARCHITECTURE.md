# gptpolice — Architecture

Technical deep-dive for contributors. Goal: you read this once and know how
a task flows from `gptpolice plan "X"` through verdict-to-state to exit.

This document is the map. It does not restate rules already in
[`AGENT.md`](../AGENT.md); it explains how those rules are mechanically
enforced by the code in `cops/`.

---

## 1. Bird's-eye view

```
                               gptpolice CLI (Typer entry point)
                                        |
                                        v
                       +----------------------------------+
                       |        Phase Orchestrator        |
                       |  (drives Phase 1 -> 2 -> 3 -> 4) |
                       +------+-----------+---------------+
                              |           |
                    phase-setup           phase-advance
                              v           v
   +-------------+   +----------------------+      +---------------------+
   | TaskState   |<->|  Cop Runner          |----->| Parallel Agents     |
   | (state.json)|   |  (cops/runner.py)    |      | Agent + Runner.run  |
   +------+------+   +----------+-----------+      |  via asyncio.gather |
          ^                     |                  +----------+----------+
          |                     v                             |
          |          +---------------------+                  |
          |          | Verdict Aggregator  |<-----------------+
          |          | (cops/loop_engine)  |   CopResult[] per round
          |          +----------+----------+
          |                     |
          |          PASS / REJECT / SPLIT / CRITICAL / NO-PROGRESS
          |                     |
          |                     v
          |          +---------------------+
          +----------|  State Writer       |
                     |  (cops/state.py)    |
                     +----------+----------+
                                |
                                v
                     +---------------------+
                     |  Audit Log Writer   |
                     |  (cops/audit.py)    |
                     +---------------------+
                      writes per-cop files,
                      effort logs,
                      learning log,
                      emergency audit
```

Each arrow is a function call, not a message bus. The process is one Python
process; parallelism comes from `asyncio`. There is no daemon, no queue, no
RPC.

---

## 2. Data flow: `gptpolice plan "build a FastAPI auth endpoint"`

1. **CLI dispatch.** `typer` parses the verb (`plan`) and the free-form
   description. CLI creates a `TaskState` via `cops.state.new_task(...)`.

2. **State/audit dirs created.** `new_task` calls `tempfile.mkdtemp` with
   prefix `police-` under `~/.claude/police-state/`. A parallel
   `~/.claude/police-audits/<task_id>/` is created. Both are `chmod 700`.
   `task_id = basename(state_dir)` (e.g. `police-a1b2c3d4e5`).

3. **Announce TASK_ID.** The CLI prints `TASK_ID=<id>` so post-compaction
   resume (SKILL.md §3.5 equivalent — we resume by argv
   `gptpolice resume <id>`, not by chat scrape).

4. **Phase 1 (plan) begins.**
   * Draft 1 is generated via `cops.runner.run_draft_agent` (a single
     `Agent` run, not a cop).
   * Draft 2, Draft 3 follow; each writes to
     `<state_dir>/draft-N.md` and `<state_dir>/draft-N-closures.log`.
   * Cops P1 (Security) + P2 (Quality) are spawned in parallel via
     `cops.runner.run_cops_parallel`. Each returns a `CopResult`.

5. **Verdict aggregation.** `cops.loop_engine.should_fire_tcop(cops,
   loop_num, recent_diffs)` returns a `LoopStatus` with a `LoopDecision`:
   `PASS_PHASE` | `LOOP_AGAIN` | `FIRE_TCOP_AUTOPASS` |
   `FIRE_TCOP_NO_PROGRESS` | `ESCALATE_CRITICAL`.

6. **Loop or advance.** If `LOOP_AGAIN`: apply fix, regenerate diff, write
   effort log via `cops.audit.append_effort_log`, re-run P1+P2. If
   `FIRE_TCOP_*`: `run_tcop(...)` produces T1 verdict which is final. If
   `PASS_PHASE`: write `plan.md`, advance state to phase 2.

7. **Phase 2 (pre-build).** P3 (Integration) + P4 (Failure Modes) on the
   plan, same loop. Advance to phase 3 on pass.

8. **Phase 3 (implementation).** CLI implements the plan verbatim (or
   logs deviations to `<state_dir>/deviation.log`). All writes go through
   `cops.forbidden_paths.safe_write` / `safe_edit`.

9. **Phase 4 (final audit).** P5 (Functionality) + P6 (Maintenance) on
   the scrubbed copies of implementation files. Advance to DONE on pass.

10. **Exit.** Task summary printed; audit dir path printed;
    `cops.audit.flush_learning_queue(state_dir)` drains any queued
    learning-log entries.

Each state mutation (`phase`, `cycle`, `last_verdicts`, `pending_launch`)
calls `cops.state.atomic_write(state)`. Never a direct JSON dump over the
file.

---

## 3. Cop-spawning internals (Agents SDK path)

`cops/runner.py` is the canonical path. Key shape:

```python
from agents import Agent, Runner

agent = Agent(name="PoliceP1", instructions=<§B.1 briefing>, model="gpt-5")
result = await Runner.run(starting_agent=agent,
                          input="Execute the review per instructions.",
                          max_turns=20)
raw_output = result.final_output
```

* **Parallelism.** `run_cops_parallel` builds one coroutine per cop and
  awaits them with `asyncio.gather`. A two-cop phase finishes in
  `max(P1_time, P2_time)`, not `P1_time + P2_time`.
* **Ghost-agent counting.** Before `await Runner.run(...)`,
  `set_pending_launch(state, cop_name, cycle)` writes the
  `pending_launch` field to state.json. On verdict capture (or on
  exception), `clear_pending_launch(state)` clears it. On resume, a
  non-null `pending_launch` with no matching audit file counts as a
  consumed agent — protects the 20-cap from silent crashes.
* **Max-turn safety.** `max_turns=20` caps the agents-SDK internal
  reasoning loop. An agent that spins past 20 turns without returning
  raises; we catch and emit a `VERDICT: REJECT [LAUNCH ERROR]` stub so
  downstream aggregation stays well-formed.
* **Verdict parsing.** `parse_verdict(text)` returns `(verdict,
  has_critical)`. No verdict line → fail-closed REJECT. Critical flag
  triggered by `Severity: CRITICAL` anywhere in the REJECT body.

### Fallback: raw OpenAI SDK

When `agents` import fails at `cops/runner.py` import time, or the user
explicitly passes `--no-agents-sdk` (CLI flag), the shim
`cops/raw_api_fallback.py` exposes `spawn_cops_raw(cops, briefing,
model="gpt-5")` with the same parallel semantics but no agents-SDK
features. Trade-offs:

| Feature | Agents SDK (`runner.py`) | Raw API shim (`raw_api_fallback.py`) |
|---|---|---|
| Multi-turn reasoning | yes (max_turns) | no (single turn) |
| Tool-call loop | automatic | no |
| Retries | SDK-managed | hand-rolled exp backoff |
| Tracing | yes | no |
| Context-length handling | truncate/compact | REJECT with note |
| Result object | `RunResult` | plain dict |

---

## 4. State management

### 4.1 TaskState (`cops/state.py`)

```python
@dataclass
class TaskState:
    task_id: str            # basename of state_dir
    state_dir: str          # ~/.claude/police-state/<task_id>
    audit_dir: str          # ~/.claude/police-audits/<task_id>
    phase: int              # 1..4
    cycle: int              # per-phase; reset on phase advance
    global_agent_count: int # total cops spawned this task
    last_verdicts: dict[str, str]       # {"P1": "REJECT", ...}
    pending_launch: dict | None         # ghost-agent tracking
    setup_complete: bool
    description: str
    work_paths: list[str]
    timestamp: str          # ISO UTC
```

### 4.2 Atomic write guarantee

`atomic_write(state)`:

1. `open(<state_dir>/state.json.tmp, O_WRONLY|O_CREAT|O_TRUNC, 0o600)`
2. Write JSON payload.
3. `os.fsync(fd)` on the file.
4. `os.replace(tmp, final)` — POSIX atomic rename.
5. `os.fsync(parent_dir_fd)` — persists the rename across crash.

No partial state.json ever visible to a concurrent reader.

### 4.3 Resume semantics

```
gptpolice resume police-a1b2c3d4e5
```

1. `POLICE_ROOT / task_id` must exist (else FileNotFoundError).
2. `read_state(state_dir)` loads state.json:
   * JSON decode failure → `RuntimeError("state.json corrupted")` (never
     silent fresh-start — corruption is an integrity event).
   * `data["task_id"] != basename(state_dir)` → `RuntimeError` (rejects
     hand-edited or swapped state files).
3. Orchestrator reads `state.phase`, `state.cycle`,
   `state.pending_launch`. Any `pending_launch` with no matching
   `<audit_dir>/police-<name>-cycle-<cycle>.md` counts as consumed.
4. Execution continues at the phase boundary. No cross-task state
   bleed: we always address the task by exact id, never by mtime.

---

## 5. Forbidden-paths enforcement

### 5.1 Interception

All file mutations route through:

* `safe_write(path, content, encoding="utf-8")` — used for draft, plan,
  effort log, implementation files.
* `safe_edit(path, old, new)` — used for in-place patches.
* `safe_delete(path)` — used rarely (temp cleanup).

Each function calls `is_forbidden(path)` first. A match raises
`ForbiddenPathError` (a `PermissionError` subclass) — the caller cannot
silently swallow it because the write never happened.

### 5.2 Glob matcher (`cops/forbidden_paths.py`)

`fnmatch` alone does not handle `**` recursion. We pre-compile each
forbidden pattern once into a regex:

```
**  ->  .*
*   ->  [^/]*
?   ->  [^/]
```

Paths are expanded (`~` → home) and resolved (`Path(p).resolve()`) before
matching, which neutralizes symlink-based bypass attempts. We *also* fall
back to `fnmatch` against the basename for patterns like `**/secrets*` so
a `/tmp/secrets.txt` gets caught.

### 5.3 Why `chattr` is defense-in-depth, not primary

SKILL.md §0 uses `chattr +i` on `~/.claude/skills/opuspolice/SKILL.md` and
friends. `chattr` does nothing for gptpolice on:

* macOS (no ext2/3/4 `chattr`).
* Any non-root user without `CAP_LINUX_IMMUTABLE`.
* Filesystems that ignore the flag (tmpfs with some configs, NFS).

Therefore: `FORBIDDEN_PATHS + safe_write/safe_edit` is the **primary**
gate. `chattr +i` is a second layer for Linux setups where the user runs
the setup helper. If `chattr` is missing the program continues; if
`safe_write` is bypassed the program cannot continue.

---

## 6. Loop engine state machine

```
                              +--------+
                              | ENTER  |
                              +---+----+
                                  |
                         run P_a + P_b in parallel
                                  |
                                  v
                       +--------------------+
                       |  classify_verdicts |
                       +---+------+------+--+
                           |      |      |
                 all PASS  |      |      | any CRITICAL
                           v      |      v
                    +-----------+ |  +-------------------+
                    | PASS_PHASE|-+  | ESCALATE_CRITICAL |
                    +-----+-----+    +---------+---------+
                          |                    |
                          v                    v
                   advance to next      write escalation.md,
                      phase             stop, await Rook
                          ^
                          |
                          |              +-----------+
                          |          +-->|LOOP_AGAIN |
                          |          |   +-----+-----+
                          |          |         |
                    should_fire_tcop |         | fix + re-run
                          |          |         v
                          |          |   (back to classify)
                          |          |
          +---------------+----------+
          |                          |
          |                no-progress (2 consec identical/empty diffs)
          |                          |
          v                          v
  +----------------+       +--------------------------+
  |  loop >=       |       |  FIRE_TCOP_NO_PROGRESS   |
  |  threshold     |       +--------------------------+
  |  (10 split /   |                  |
  |   20 both-rej) |                  |
  +--------+-------+                  |
           |                          |
           v                          v
  +----------------------+   +----------------------+
  | FIRE_TCOP_AUTOPASS   |   |  T-cop verdict       |
  +-----------+----------+   |  = PASS if non-crit, |
              |              |    REJECT if crit    |
              v              +----------+-----------+
       run T-cop (one shot)             |
              |                         |
              +------------+------------+
                           |
                           v
                      T-cop verdict FINAL
                    (no kickback, no retry)
```

Threshold constants live in `cops/loop_engine.py`:

```python
BOTH_REJECT_THRESHOLD = 20
SPLIT_THRESHOLD       = 10
NO_PROGRESS_THRESHOLD = 2
```

Override per-phase by subclassing `LoopStatus` logic; see §9 Extension
Points.

---

## 7. Cost model

### 7.1 Per-phase token estimate (rough, GPT-5 pricing assumed)

| Phase | Typical tokens (happy path) | Worst case (loop-to-threshold) |
|---|---|---|
| Phase 1 (3 drafts + P1+P2) | 25k in / 8k out | 300k in / 80k out (20 loops) |
| Phase 2 (P3+P4) | 15k in / 5k out | 250k in / 60k out |
| Phase 3 (implement) | 30k in / 15k out | 30k in / 15k out (no loops) |
| Phase 4 (P5+P6, scrubbed) | 20k in / 7k out | 280k in / 70k out |
| **Happy-path total** | **~90k in / ~35k out** | — |
| **Worst-case total** | — | **~860k in / ~225k out** |

These are ballpark. Actual numbers depend on `work_paths` size + clipboard
cardinality. Use `tiktoken` (already in `requirements.txt`) to pre-size
before the budget gate.

### 7.2 Budget gate mechanics

Before Phase 1 the CLI calls a local `budget-gate` equivalent:

1. `tiktoken.encoding_for_model(model).encode(briefing)` to count
   pre-flight input tokens.
2. Multiply by `2 * n_cops * expected_loops` for upper-bound.
3. Multiply by the model's per-1k cost (from a pinned
   `cost-table.json` — update when pricing changes).
4. Compare to thresholds:
   * `< $3` → proceed silently.
   * `$3–8` → proceed with warning.
   * `$8–15` → halt, prompt Rook for ack.
   * `> $15` → REJECT the task (not the model, the task — Rook must
     re-submit with `--budget-override` or shrink clipboard).

The Claude Code `opuspolice` skill uses the live `ccusage` billing-block
API. gptpolice has no equivalent OpenAI-side API, so we go static +
pessimistic.

---

## 8. Comparison: opuspolice (Claude Code) vs gptpolice

| Concern | opuspolice (Claude Code) | gptpolice (Agents SDK) |
|---|---|---|
| Model | Opus 4.7 / 4.6 / Haiku 4.5 / Sonnet 4.6 (four variants) | GPT-5 (configurable via env) |
| Agent framework | Claude Code `Task` tool | `openai-agents` `Agent` + `Runner.run` |
| Parallelism | Task tool multi-agent spawns | `asyncio.gather` |
| Auto-trigger | SKILL + PreToolUse hook in `settings.json` | Manual CLI invocation only |
| FORBIDDEN_PATHS constant | SKILL.md §1 (bash-interpreted) | `cops/forbidden_paths.py` (regex + safe_write) |
| State write | `state-writer.py` asset | `cops.state.atomic_write` |
| Budget gate | live `ccusage blocks --active --json` | static token estimate × cost table |
| Credential scrubber | `assets/scrub.py` (gitleaks fail-closed) | reused verbatim (Python, no shell) |
| Learning log | `~/.claude/police-learning.md` + `chattr +a` | `~/.claude/gptpolice-learning.md` + `chattr +a` (soft) |
| Emergency override | GPG-signed token, detached signature | (not yet wired — v0.2) |
| Compaction resume | TASK_ID chat-message scrape | explicit `gptpolice resume <task_id>` |
| Hook integration | full PreToolUse stack | none (by design — CLI only) |
| Skill auto-activation | yes | no |
| 1M-context fallback | yes (Claude Sonnet 1M) | no |

**Identical by design:** cop lane definitions (P1-P6 + T), loop threshold
numbers (10 split / 20 both-reject), KNOWS rubric, verdict output format,
append-only learning log schema, weakness-category draft chain.

**Adapted:** state writer (Python dataclass instead of bash +
state-writer.py asset), auto-trigger (absent), parallelism primitive
(asyncio vs Claude Code Task tool).

**New:** `raw_api_fallback.py` shim for users without `openai-agents`,
explicit resume-by-argv, static budget gate, soft `chattr +a` (won't fail
setup on non-Linux).

---

## 9. Extension points

### 9.1 Add a new cop lane (example: Performance cop)

1. Define a briefing template in `cops/briefings.py` (mirror §B.1-§B.6
   structure — lane, clipboard, work paths, in-cycle feedback slot).
2. Register the cop in the phase where it should fire. Example to add
   "P7 Performance" to Phase 4:
   ```python
   # cops/runner.py or a new phases.py
   PHASE4_COPS = [("P5", brief_p5), ("P6", brief_p6), ("P7", brief_p7)]
   ```
3. Update `cops/loop_engine.should_fire_tcop` if the lane should
   participate in the loop threshold; otherwise leave it out of
   `classify_verdicts` and treat it as advisory.
4. Extend `docs/COPS-REFERENCE.md` with the P7 entry.

No other change needed. Verdict parsing is lane-agnostic.

### 9.2 Customize loop thresholds

Per-phase override via environment:

```bash
export GPTPOLICE_PHASE1_BOTH_REJECT_THRESHOLD=15
export GPTPOLICE_PHASE4_SPLIT_THRESHOLD=5
```

Thread these through `cops/loop_engine.py` by reading
`os.environ.get("GPTPOLICE_PHASE{N}_*", str(default))` in
`should_fire_tcop`. The current code hard-codes them; swap to an env
lookup is ~6 LoC.

### 9.3 Swap model per-cop

`run_cops_parallel` takes a single `model` arg. To vary by cop, expand
the tuple to `(name, briefing, model)` and thread `model` into
`_run_one_cop`. Useful for: cheap Haiku-equivalent for P3 integration
checks, GPT-5 full for P1 security.

```python
cops = [
    ("P1", brief_p1, "gpt-5"),
    ("P2", brief_p2, "gpt-5-mini"),  # quality lane can run cheaper
]
```

The Agents SDK already allows per-`Agent` model overrides; only the
runner tuple shape needs adjusting.

### 9.4 Swap the transport layer

* Stay on OpenAI but skip Agents SDK → use `raw_api_fallback.py` as
  the transport. Same function signature, same verdict dict shape.
* Use Azure OpenAI → set `OPENAI_BASE_URL` + `OPENAI_API_KEY`; the
  `AsyncOpenAI` client respects both. No code change.
* Add a second provider (e.g. Anthropic via OpenAI-compat proxy) →
  write a sibling `claude_api_fallback.py` that exports
  `spawn_cops_raw` with the same signature. The orchestrator does not
  need to know.

---

## 10. Files and their responsibilities

| Path | Responsibility |
|---|---|
| `cops/state.py` | `TaskState`, atomic JSON write, new/read/resume |
| `cops/runner.py` | Agents SDK spawn, parse_verdict, parallel gather |
| `cops/raw_api_fallback.py` | Raw OpenAI shim with same interface |
| `cops/loop_engine.py` | classify_verdicts, should_fire_tcop, thresholds |
| `cops/forbidden_paths.py` | FORBIDDEN_PATHS tuple, is_forbidden, safe_write |
| `cops/audit.py` | Learning log, emergency audit, effort log, summary line |
| `cops/__init__.py` | Package shim; re-exports the public surface |
| `docs/ARCHITECTURE.md` | This file |
| `docs/COPS-REFERENCE.md` | One-page per cop, sourced from SKILL.md §B |
| `docs/MIGRATION-FROM-OPUSPOLICE.md` | Side-by-side migration cheat sheet |
| `docs/SECURITY.md` | Threat model, disclosure, supported versions |
| `tests/test_state.py` | State atomic-write + resume tests |
| `tests/test_forbidden_paths.py` | Glob matcher + safe_write coverage |
| `tests/test_loop_engine.py` | Threshold + no-progress detection |
| `examples/*/` | Runnable demo tasks |

---

## 11. Invariants (read this before you refactor)

1. **state.json writes are atomic.** Never `open(..., "w")` on it
   directly. Use `atomic_write`.
2. **FORBIDDEN_PATHS is a single tuple.** No per-phase lists, no
   dynamic extension at runtime (extend it at module level only, with
   a code review).
3. **Verdicts are PASS/REJECT only at the API.** Internal
   PRE-FLIGHT-FAILED is treated as REJECT for aggregation.
4. **T-cop verdict is final.** No cross-phase re-run on T-cop PASS.
5. **Cop briefings are DATA, not code.** We never `eval` or format
   anything user-controlled into a Python expression; all briefing
   assembly is string concatenation.
6. **A task_id is a basename, not a path.** Treat it like a tag, not
   like a filesystem location. `resume_task(task_id)` is the only
   approved reader.

Break any of these and the safety properties in SECURITY.md no longer
hold.
