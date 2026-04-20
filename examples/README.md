# gptpolice — Examples

This folder is the public face of gptpolice. If you just want to see what the
Triple Gate quality-enforcement system actually *does* before wiring it into
your own agents, start here.

Every example below is a self-contained walkthrough. The `task.md` inside each
directory narrates one realistic run — draft inputs, cop reviews, verdicts,
loop behavior, final plan — using GPT-5 cop outputs in the exact format the
live CLI emits.

## What gptpolice is (in one paragraph)

gptpolice is an OpenAI Agents SDK + GPT-5 port of Claude Code's `opuspolice`
skill. It wraps any non-trivial code/config build in a four-phase review
pipeline: three escalating self-drafts (each closing a new weakness category),
then six specialized GPT-5 cops across three checkpoints (Phase 1 plan-mode,
Phase 2 pre-implementation, Phase 4 post-implementation), plus three
Tiebreaker-Loopbreaker cops that fire only when a review loop exceeds the
threshold. Critical findings can never auto-pass — they must be fixed or
escalated to the human.

## Directory layout

```
examples/
├── README.md                           (this file)
├── demo.sh                             runnable end-to-end demo
├── 01-hello-world/task.md              simplest possible run
├── 02-fastapi-auth/task.md             medium-complexity build, full 4-phase flow
├── 03-critical-finding/task.md         adversarial: CRITICAL cannot auto-pass
├── 04-self-audit/task.md               `gptpolice self-audit` on a skills dir
├── 05-emergency-override/task.md       §14 GPG-signed loop-cap override
└── sample-outputs/
    ├── phase-1-draft-1.md              first self-draft (correctness baseline)
    ├── phase-1-draft-2.md              closes Security weakness category
    ├── phase-1-draft-3.md              closes Failure-Modes weakness category
    ├── cop-security-report.md          verbatim P1 verdict + findings + fixes
    ├── cop-quality-report.md           verbatim P2 verdict
    ├── cop-tiebreaker-report.md        verbatim T1 auto-pass report
    ├── final-plan.md                   approved plan handed to Phase 3
    ├── state.json                      mid-run state snapshot
    └── learning-log.md                 append-only learning log (3 entries)
```

## Recommended reading order

1. **`01-hello-world/task.md`** — smallest working example. Read this first to
   see the draft → cop → plan loop.
2. **`sample-outputs/`** — look at what a real cop report, draft, and plan
   look like on disk. `state.json` shows the per-task state-machine.
3. **`02-fastapi-auth/task.md`** — full four-phase flow end to end. **This is
   the one that best showcases the Triple Gate.**
4. **`03-critical-finding/task.md`** — what happens when a cop flags something
   the loop cap can never auto-pass over.
5. **`04-self-audit/task.md`** — pointing gptpolice at your own agent skills.
6. **`05-emergency-override/task.md`** — the GPG-signed escape hatch and
   exactly what it does *not* let you do.

## Running the demo

```bash
# one-time setup (creates dirs, GPG key, state files)
./setup.sh

# end-to-end walk (hello-world task, plan → build → audit)
./examples/demo.sh
```

`demo.sh` checks `OPENAI_API_KEY`, verifies the `gptpolice` CLI is installed,
runs `gptpolice plan`, pauses for your confirmation, then `build`, then
`audit`. Safe to run repeatedly — every task gets a collision-safe per-task
state dir under `~/.gptpolice/state/`.

## CLI surface used in these examples

All examples stick to the documented CLI:

| Command | What it does |
|---|---|
| `gptpolice plan "<task>"` | Phase 1 — drafts + P1 + P2 (+ T1 if loop cap) |
| `gptpolice build --plan <task-id>` | Phase 2 + Phase 3 (P3 + P4 + implementation) |
| `gptpolice audit <task-id>` | Phase 4 — P5 + P6 + T3 |
| `gptpolice full "<task>"` | all four phases in one shot |
| `gptpolice resume <task-id>` | continue after compaction |
| `gptpolice list` | show active and recent task ids |
| `gptpolice report <task-id>` | print the final audit summary |
| `gptpolice self-audit` | review `~/.project-skills/` (example 04) |

No flags outside this set are referenced in any example.

## The quality bar

Every sample output was written as if produced by a real GPT-5 cop:
line-and-column citations, real code snippets, concrete severity ratings,
specific remediation steps. If a cop report looks vague ("this could be
better"), it would have been rejected by its own KNOWS rubric (Q1 Specificity
fail). The examples are intentionally at that bar.
