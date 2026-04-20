#!/usr/bin/env bash
#
# gptpolice end-to-end demo
# =========================
# Runs the hello-world task through the full plan / build / audit pipeline
# against GPT-5 via the OpenAI Agents SDK.
#
# Prerequisites:
#   - OPENAI_API_KEY exported in the environment
#   - `gptpolice` CLI installed (run `./setup.sh` from project root first)
#   - `python` and `openai` pip package available
#
# Safe to run repeatedly. Each invocation produces a new TASK_ID scoped to a
# collision-safe per-task state dir under ~/.gptpolice/state/.
#
# Usage:
#   ./examples/demo.sh
#

set -euo pipefail

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

c_red()   { printf '\033[1;31m%s\033[0m' "$1"; }
c_grn()   { printf '\033[1;32m%s\033[0m' "$1"; }
c_yel()   { printf '\033[1;33m%s\033[0m' "$1"; }
c_blu()   { printf '\033[1;34m%s\033[0m' "$1"; }
c_dim()   { printf '\033[2m%s\033[0m' "$1"; }

say()  { printf '%s %s\n' "$(c_blu '[demo]')" "$*"; }
warn() { printf '%s %s\n' "$(c_yel '[demo]')" "$*" >&2; }
die()  { printf '%s %s\n' "$(c_red '[demo]')" "$*" >&2; exit 1; }

banner() {
    printf '\n'
    printf '%s\n' "$(c_blu '================================================================')"
    printf '%s %s\n' "$(c_blu '==')" "$*"
    printf '%s\n' "$(c_blu '================================================================')"
}

confirm() {
    local prompt="$1"
    local reply
    printf '%s %s [y/N] ' "$(c_yel '[demo]')" "$prompt"
    read -r reply
    case "$reply" in
        y|Y|yes|YES) return 0 ;;
        *)           return 1 ;;
    esac
}

# ---------------------------------------------------------------------------
# Pre-flight
# ---------------------------------------------------------------------------

banner "Pre-flight"

# OPENAI_API_KEY presence (do not print it).
if [ -z "${OPENAI_API_KEY:-}" ]; then
    die "OPENAI_API_KEY is not set. Export it before running this demo."
fi
say "OPENAI_API_KEY ... $(c_grn 'set')"

# Required commands.
missing=()
for cmd in python gptpolice; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        missing+=("$cmd")
    fi
done

if [ ${#missing[@]} -gt 0 ]; then
    warn "Missing commands: ${missing[*]}"
    if [[ " ${missing[*]} " == *" gptpolice "* ]]; then
        warn "The 'gptpolice' CLI is not on PATH. Run ./setup.sh from the project"
        warn "root first — that script installs the CLI into your venv and"
        warn "creates ~/.gptpolice/state and ~/.gptpolice/audits."
    fi
    die "Cannot continue until the missing commands above are available."
fi
say "python         ... $(c_grn "$(command -v python)")"
say "gptpolice      ... $(c_grn "$(command -v gptpolice)")"

# Check the openai package is importable (Agents SDK dependency).
if ! python -c 'import openai' >/dev/null 2>&1; then
    die "Python package 'openai' is not importable. Activate your venv and run: pip install -r requirements.txt"
fi
say "openai package ... $(c_grn 'importable')"

# State / audits dirs — setup.sh should have made these; verify.
for d in "$HOME/.gptpolice/state" "$HOME/.gptpolice/audits"; do
    if [ ! -d "$d" ]; then
        warn "Expected directory $d does not exist."
        warn "Run ./setup.sh from the project root to create it."
        die "Setup incomplete."
    fi
done
say "state/audits   ... $(c_grn 'present')"

# ---------------------------------------------------------------------------
# Phase 1 — plan
# ---------------------------------------------------------------------------

TASK_PROMPT='Write a Python function that counts words in a string'

banner "Phase 1 — gptpolice plan"
say "Task: $(c_dim "$TASK_PROMPT")"
say "This runs three self-drafts and the P1 + P2 cops in parallel."
say "Expected runtime: ~60-90 seconds. Expected agents: 2 (happy path)."

# Capture plan output. The CLI prints TASK_ID=police-... on stdout; we
# parse it out for the later phases. --plain disables spinners so the
# output parses cleanly in the here-doc below.
PLAN_OUT="$(mktemp)"
trap 'rm -f "$PLAN_OUT"' EXIT

say "running: gptpolice plan \"$TASK_PROMPT\""
gptpolice plan "$TASK_PROMPT" | tee "$PLAN_OUT"

TASK_ID="$(grep -oE 'TASK_ID=police-[A-Za-z0-9_-]+' "$PLAN_OUT" | head -n1 | cut -d= -f2 || true)"
if [ -z "$TASK_ID" ]; then
    die "Could not parse TASK_ID from plan output."
fi
say "parsed TASK_ID=$(c_grn "$TASK_ID")"

# ---------------------------------------------------------------------------
# Confirmation gate
# ---------------------------------------------------------------------------

banner "Confirmation gate"
say "Plan phase complete. Next: Phase 2 + Phase 3 (build)."
say "Phase 3 executes Write/Edit operations. Review the plan at:"
say "  $HOME/.gptpolice/state/$TASK_ID/plan.md"
echo
if ! confirm "Proceed with build phase?"; then
    say "Aborted by user. Plan preserved; you can resume later with:"
    say "  gptpolice resume $TASK_ID"
    exit 0
fi

# ---------------------------------------------------------------------------
# Phase 2 + 3 — build
# ---------------------------------------------------------------------------

banner "Phase 2 + 3 — gptpolice build"
say "running: gptpolice build --plan $TASK_ID"
gptpolice build --plan "$TASK_ID"

# ---------------------------------------------------------------------------
# Phase 4 — audit
# ---------------------------------------------------------------------------

banner "Phase 4 — gptpolice audit"
say "running: gptpolice audit $TASK_ID"
gptpolice audit "$TASK_ID"

# ---------------------------------------------------------------------------
# Final report
# ---------------------------------------------------------------------------

banner "Final report"
say "running: gptpolice report $TASK_ID"
gptpolice report "$TASK_ID"

say "All phases complete. Per-task artifacts:"
say "  state  : $HOME/.gptpolice/state/$TASK_ID/"
say "  audits : $HOME/.gptpolice/audits/$TASK_ID/"
say "Review the cop verdicts under audits/ to spot-check any decision."
