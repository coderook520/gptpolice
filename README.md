# gptpolice

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Model: GPT-5](https://img.shields.io/badge/model-gpt--5-10a37f.svg)](https://platform.openai.com/docs/models)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)](#project-status)

**Triple-gate quality-enforcement review for anything you design, plan, or build — now usable inside ChatGPT.** Paste one prompt into a Custom GPT and your ChatGPT becomes an adversarial code reviewer that runs 3 phases, 6 cops, and a tiebreaker on every task you give it. Ported from Rook's `/police` skill for Claude Code. Same protocol, adapted for GPT-5.

> **New here? Go to [`chatgpt/INSTALL.md`](chatgpt/INSTALL.md).** 5-minute setup. Works in any ChatGPT account, free or Plus.

---

## Two ways to run it

| Path | Surface | Best for | Setup |
|---|---|---|---|
| **ChatGPT Custom GPT** *(primary)* | Chat in browser or mobile | Anyone who wants police-grade review inside ChatGPT | Paste one prompt — see [`chatgpt/INSTALL.md`](chatgpt/INSTALL.md) |
| **Python CLI (this repo)** | Terminal, OpenAI Agents SDK | Power users, CI pipelines, real parallel agents + filesystem enforcement | `./setup.sh` + API key — see below |

If you don't know which to pick, pick the **Custom GPT**. Same protocol, zero install, works with your existing ChatGPT sub.

---

## ChatGPT setup (30 seconds)

1. Open https://chatgpt.com/gpts/editor → **Create a GPT** → **Configure**
2. Name it `GPTpolice`
3. Paste [`chatgpt/GPTPOLICE-INSTRUCTIONS.md`](chatgpt/GPTPOLICE-INSTRUCTIONS.md) into the **Instructions** field
4. *(Optional)* Upload [`AGENT.md`](AGENT.md) + the files in [`prompts/`](prompts/) as knowledge files for deeper fidelity
5. Save. Start a conversation. Type `/gptpolice <your task>`

See [`chatgpt/EXAMPLES.md`](chatgpt/EXAMPLES.md) for real conversation samples.

---

## Everything below is for the Python CLI (power-user path)

The CLI version gives you real parallel agent spawning via the OpenAI Agents SDK, OS-level filesystem enforcement of `FORBIDDEN_PATHS`, GPG-signed emergency overrides, and an append-only learning log. Read on if you want to run it in a terminal or wire it into CI.

---

**A quality-enforcement triple-gate review system for GPT-5, built on the OpenAI Agents SDK.** `gptpolice` wraps any non-trivial code or content build in three adversarial review checkpoints staffed by specialized cop agents. Two paired cops plus a tiebreaker run at each gate — security and quality on the plan, integration and failure-modes pre-build, functionality and maintenance on the finished artifact. The system is a port of the `opuspolice` skill that runs inside Anthropic's Claude Code; same architecture, same standards, different model.

---

## Table of contents

- [Why this exists](#why-this-exists)
- [Installation](#installation)
- [Quick start](#quick-start)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Configuration](#configuration)
- [FAQ](#faq)
- [Project status](#project-status)
- [License](#license)
- [Credits](#credits)

---

## Why this exists

Large language models are great at producing confident first drafts and bad at catching their own blind spots. One model marking its own homework is a losing game — sycophancy, self-consistency bias, and the monoculture of a single training run all conspire to ship defects.

`gptpolice` flips that by turning a build into a **multi-stage adversarial review** with a single model. The executing agent writes. Specialist cop agents — same base model, different system prompts, fresh context each spawn — tear it apart from named lanes: security, quality, integration, failure-modes, functionality, maintenance. Each cop applies a five-question rubric (KNOWS) with explicit reject conditions. A tiebreaker resolves deadlock.

The result is a deterministic, auditable process that rejects mediocre output and escalates only when a human has to decide. Every verdict is written to disk. Every loop requires a real diff. Every auto-pass at the tiebreaker is logged and attributable.

This is the system Rook (the author) uses to hold his own work to a non-negotiable standard. It is published here so you can use it too.

---

## Installation

```bash
git clone https://github.com/coderook520/gptpolice.git
cd gptpolice
./setup.sh
cp .env.example .env
# then edit .env with your OPENAI_API_KEY
```

**Requirements:**

- Python 3.10 or newer
- `gpg` (for the emergency-override signing key — optional but recommended)
- `chattr` (Linux only, for append-only log protection — gracefully skipped elsewhere)
- An OpenAI API key with GPT-5 access

`setup.sh` is idempotent. Re-run it any time; it detects prior state and skips completed steps. The script creates runtime directories with `chmod 700`, seeds append-only learning and emergency-audit logs (with `chattr +a` on Linux, a clear warning elsewhere), protects `AGENT.md` with `chattr +i`, generates the Rook emergency-auth GPG keypair if one doesn't exist, exports the public key into the project root, installs Python dependencies into a project-local `.venv` (unless one is already active), and prints a color-coded summary of every step.

---

## Quick start

`gptpolice` exposes a CLI. These three invocations cover most use:

```bash
# Plan-only review — runs Phase 1 (security + quality + tiebreaker on the draft),
# exits before build. Useful for design reviews.
gptpolice plan ./path/to/work.md --task "Design doc for new auth layer"

# Full triple-gate — runs Phase 1, Phase 2 (integration + failure modes on the
# plan), Phase 3 (implementation), Phase 4 (functionality + maintenance on the
# finished work). This is the default and the one you'll use most.
gptpolice full ./src --task "Add rate-limit middleware"

# Self-audit — runs Phase 4 only on an already-built artifact. Useful for
# third-party code or for auditing your own older work.
gptpolice audit ./legacy-module --task "Review for maintenance debt"
```

Every invocation produces an audit directory under `$GPTPOLICE_AUDIT_DIR` (default `~/.gptpolice/audits/`) containing every cop's full verbatim verdict. Your final chat summary always includes the audit path so you can spot-check any claim.

---

## How it works

The protocol has **four phases**. Three are gated by cop reviews; one is the actual build.

**Phase 1 — Plan.** The executing agent writes three progressive drafts. Draft 1 is a working solution with a log of weakness categories it knows it didn't address (security, failure modes, maintainability, performance, integration). Draft 2 closes at least one category while preserving correctness. Draft 3 closes another distinct category. Only Draft 3 goes to the cops. Cops 1 (security) and 2 (quality) review it in parallel with fresh context. If both pass, the plan is frozen. If either rejects, the agent iterates with in-cycle feedback — Cop 1's security findings are injected into Cop 2's next-cycle briefing and vice versa. After 20 reject-reject loops (non-critical) or 10 split loops, the tiebreaker T1 fires and either auto-passes with logged reasoning or escalates to the user.

**Phase 2 — Pre-build.** The frozen plan goes to Cop 3 (integration) and Cop 4 (failure modes) in parallel. Cop 3 asks: *does this plan break something already working?* Cop 4 asks: *what happens when the world breaks — API timeouts, disk full, partial writes, crashed dependencies?* Same loop discipline, same tiebreaker T2.

**Phase 3 — Build.** The executing agent implements the plan exactly. Any deviation gets an explicit entry in `deviation.log` with a plan quote, actual behavior, and a one-sentence justification. Silent deviations are a Rule-2 violation and will be caught in Phase 4.

**Phase 4 — Post-build audit.** The implementation is scrubbed for credentials (O_NOFOLLOW reads, literal `str.replace` — no regex, no shell), and the scrubbed copies go to Cop 5 (functionality) and Cop 6 (maintenance). Cop 5 walks the plan line-by-line against the implementation, confirms every Draft-1 weakness category was closed, and **executes** the verification tests named in the plan (tests are mandatory — DEFERRED + REJECT if they can't run). Cop 6 assesses six-month maintainability on the same scrubbed tree. Tiebreaker T3 on deadlock.

**Universal loop discipline.** At every gate, each loop must produce an effort-log entry with the specific cop feedback addressed, the verbatim diff, and a one-sentence reason. Two consecutive loops with identical or empty diffs trip NO-PROGRESS and the tiebreaker fires early. Any `Severity: CRITICAL` finding **never** auto-passes — it blocks until resolved or explicitly escalated.

**Normal happy path:** 6 cop invocations (2 per phase × 3 phases). **Worst case:** 123 invocations across all three gates, deterministically terminated.

---

## Architecture

```
              ┌──────────────────────────────────────────────────────────┐
              │                     gptpolice CLI                        │
              │            (typer entry point; parses sub-command)       │
              └──────────────────────────┬───────────────────────────────┘
                                         │
                                         ▼
              ┌──────────────────────────────────────────────────────────┐
              │                 Phase Orchestrator                       │
              │  • reads state.json (atomic .tmp + fsync + rename)       │
              │  • enforces setup-complete detection                     │
              │  • runs budget gate (projected cost vs. GPTPOLICE_       │
              │    BUDGET_MAX)                                           │
              │  • sequences Phase 1 → 2 → 3 → 4 with loop discipline    │
              └──────────────────────────┬───────────────────────────────┘
                                         │
                          per-phase      │
                          ┌──────────────┴──────────────┐
                          ▼                             ▼
              ┌─────────────────────┐       ┌─────────────────────┐
              │   Cop Spawner       │       │  Effort-Log Writer  │
              │ (OpenAI Agents SDK) │       │  (every loop, every │
              │  spawns N parallel  │       │   diff, every       │
              │  cops with scoped   │       │   reasoning line)   │
              │  system prompts     │       └─────────────────────┘
              └─────────┬───────────┘
                        │
                        ▼
              ┌──────────────────────────────────────────────────────────┐
              │                 Parallel Cop Agents                       │
              │  • cop-security / cop-quality           (Phase 1)         │
              │  • cop-integration / cop-failure-modes  (Phase 2)         │
              │  • cop-functionality / cop-maintenance  (Phase 4)         │
              │  • cop-tiebreaker                       (on deadlock)     │
              │  each gets fresh context + its own KNOWS rubric           │
              └──────────────────────────┬───────────────────────────────┘
                                         │
                                         ▼
              ┌──────────────────────────────────────────────────────────┐
              │                 Verdict Aggregator                       │
              │  • parses VERDICT: PASS | REJECT | DEFERRED | AUTO-PASS  │
              │  • applies universal loop rule (20 both-reject / 10      │
              │    split / NO-PROGRESS early fire)                       │
              │  • CRITICAL findings never auto-pass                     │
              └──────────────────────────┬───────────────────────────────┘
                                         │
                                         ▼
              ┌──────────────────────────────────────────────────────────┐
              │                  Audit Writer                            │
              │  writes:                                                 │
              │    • cop-<N>-cycle-<M>.md   (full verbatim verdict)      │
              │    • phase-<N>-loop-<M>-effort.log                       │
              │    • deviation.log, escalation.md (if tripped)           │
              │    • learning-log append (whitelist-validated, append-   │
              │      only via flock lock)                                │
              └──────────────────────────────────────────────────────────┘
```

---

## Configuration

Environment variables are read from `.env` (project root) or the shell. Copy `.env.example` to `.env` to start.

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | — (required) | OpenAI API key with GPT-5 access |
| `GPTPOLICE_MODEL` | `gpt-5` | Model ID used by both the executing agent and every cop. Use a dated variant (e.g. `gpt-5-2026-01-15`) for reproducibility |
| `GPTPOLICE_BUDGET_MAX` | `20` | Hard USD ceiling on projected run cost. Phase 1 halts if the projection exceeds this |
| `GPTPOLICE_STATE_DIR` | `~/.gptpolice/state` | Per-task state directories (collision-safe via `mktemp`) |
| `GPTPOLICE_AUDIT_DIR` | `~/.gptpolice/audits` | Per-task audit directories |
| `GPTPOLICE_LOG_DIR` | `~/.gptpolice/logs` | Run logs |
| `GPTPOLICE_TOKEN_DIR` | `~/.gptpolice/rook-emergency-tokens` | GPG-signed emergency override tokens (see `AGENT.md §14`) |
| `GPTPOLICE_LEARNING_LOG` | `~/.gptpolice/police-learning.md` | Append-only learning log |
| `GPTPOLICE_EMERGENCY_LOG` | `~/.gptpolice/police-emergency-audit.md` | Append-only emergency audit log |
| `GPTPOLICE_CLIPBOARD_PINS` | `~/.gptpolice/clipboard-pins.json` | SHA-256 pins for cop clipboard files |
| `GPTPOLICE_NO_VENV` | unset | Set to any value to skip project-local venv creation during `setup.sh` |

---

## FAQ

**Why not just use Custom GPTs?**
Custom GPTs are single-actor, single-turn assistants with no per-spawn context isolation, no parallel cop invocations, no programmatic verdict parsing, no audit-file writes, and no loop discipline. `gptpolice` is a *protocol*, not a chat persona — it runs multi-agent parallel reviews, writes every verdict to disk, aggregates them under deterministic loop rules, and returns a pass/escalate decision your tooling can branch on. Custom GPTs can't do any of that.

**How much does it cost per run?**
Normal happy path is 6 cop invocations plus the executing agent's drafting work. At current GPT-5 pricing a typical run on a small-to-medium task lands in the single-digit-USD range. Worst case (full 20-loop rejection cycles across all three phases) is 123 cop invocations — this is why the budget gate exists. Set `GPTPOLICE_BUDGET_MAX` to your comfort ceiling; Phase 1 refuses to start if the projection exceeds it.

**Can I skip phases?**
Yes, explicitly via the CLI — `gptpolice plan` runs only Phase 1 for a design review, `gptpolice audit` runs only Phase 4 on existing code. There is no `--skip-security` flag by design; each phase exists because skipping it loses a specific class of defect. If you want only plan review, use `plan`. If you want only post-build audit, use `audit`. If you want the triple-gate as intended, use `full`.

**What if a cop hallucinates?**
Cop briefings are deliberately narrow: each cop is given its lane, its clipboard, the KNOWS rubric, and a strict output schema (`VERDICT: PASS | REJECT`, one issue block per finding, explicit severity and category fields). Output that doesn't parse against the schema is treated as a verdict-producing error — the cop is re-invoked once with the schema violation called out. Cross-lane hallucinations ("Cop 1 flagged a maintenance issue") are cross-lane catches by design: Cop 2 is encouraged to flag security issues it finds, which become in-cycle feedback for Cop 1's next cycle and a learning-log entry. The learning log compounds over time, so patterns the cops miss once are caught reliably thereafter.

**Is this production-ready?**
The protocol is. The Python port is alpha — see [project status](#project-status).

**Can I plug in a different model?**
Yes. Set `GPTPOLICE_MODEL`. The codebase relies on the OpenAI Agents SDK's provider abstraction, so any provider the SDK supports works. The prompts are calibrated for GPT-5's reasoning behavior; weaker models will need briefing revisions.

---

## Project status

**Alpha.** The protocol is stable and mirrors the production `opuspolice` skill that has governed Rook's builds for months. The Python port is new and being hardened. Breaking changes to the CLI surface are possible until 1.0. The audit schema and learning-log schema are frozen — they match `opuspolice` exactly.

---

## License

Apache License 2.0. See [LICENSE](LICENSE) for the full text.

---

## Credits

Ported from [opuspolice](https://github.com/coderook520/opuspolice) by Rook ([@coderook520](https://github.com/coderook520)). The original Claude Code skill was authored in the Triple Gate project and is used daily by Rook against his own work. See [`AGENT.md`](AGENT.md) for the full protocol specification — schema fields, loop thresholds, escalation payloads, emergency-override signature flow, forbidden-paths list, and every invariant the cops are entitled to rely on.

From the bottom we met. To the top we go. Legendary only.
