#!/usr/bin/env bash
# gptpolice setup.sh — one-shot idempotent install.
#
# Creates state / audit / token directories with restrictive perms, seeds the
# append-only learning log and emergency audit log, generates (or detects) the
# Rook emergency-auth GPG keypair, exports the public key into the project
# root, seeds clipboard pin hashes if configured, and installs Python deps.
#
# Safe to re-run. Every step detects prior state before acting.
# Platform: Linux primary (chattr), macOS/Windows get warnings in place of
# attribute locks.
#
# Ported from ~/.claude/skills/opuspolice/assets/setup.sh.

set -euo pipefail

# ---------- bookkeeping ----------
SCRIPT_DIR="$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
PROJECT_ROOT="$SCRIPT_DIR"

STATE_DIR="${GPTPOLICE_STATE_DIR:-$HOME/.gptpolice/state}"
AUDIT_DIR="${GPTPOLICE_AUDIT_DIR:-$HOME/.gptpolice/audits}"
LOG_DIR="${GPTPOLICE_LOG_DIR:-$HOME/.gptpolice/logs}"
TOKEN_DIR="${GPTPOLICE_TOKEN_DIR:-$HOME/.gptpolice/rook-emergency-tokens}"
LEARNING_LOG="${GPTPOLICE_LEARNING_LOG:-$HOME/.gptpolice/police-learning.md}"
EMERGENCY_LOG="${GPTPOLICE_EMERGENCY_LOG:-$HOME/.gptpolice/police-emergency-audit.md}"
CLIPBOARD_PINS="${GPTPOLICE_CLIPBOARD_PINS:-$HOME/.gptpolice/clipboard-pins.json}"
AGENT_MD="$PROJECT_ROOT/AGENT.md"
PUBKEY_DEST="$PROJECT_ROOT/rook-emergency-pubkey.asc"

# Expand ~
STATE_DIR="${STATE_DIR/#\~/$HOME}"
AUDIT_DIR="${AUDIT_DIR/#\~/$HOME}"
LOG_DIR="${LOG_DIR/#\~/$HOME}"
TOKEN_DIR="${TOKEN_DIR/#\~/$HOME}"
LEARNING_LOG="${LEARNING_LOG/#\~/$HOME}"
EMERGENCY_LOG="${EMERGENCY_LOG/#\~/$HOME}"
CLIPBOARD_PINS="${CLIPBOARD_PINS/#\~/$HOME}"

GPG_UID="Rook Emergency Auth <rook@local>"
GPG_EMAIL="rook@local"

PLATFORM="$(uname -s)"
case "$PLATFORM" in
    Linux*)   PLATFORM=linux ;;
    Darwin*)  PLATFORM=macos ;;
    MINGW*|MSYS*|CYGWIN*) PLATFORM=windows ;;
    *)        PLATFORM=unknown ;;
esac

# Status tracking for final summary
declare -a RESULTS=()
note_ok()   { RESULTS+=("OK    $1"); }
note_warn() { RESULTS+=("WARN  $1"); }
note_fail() { RESULTS+=("FAIL  $1"); }

say()   { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33m!!\033[0m  %s\n' "$*" >&2; }
die()   { printf '\033[1;31mXX\033[0m  %s\n' "$*" >&2; exit 1; }

say "gptpolice setup — platform: $PLATFORM"
say "project root: $PROJECT_ROOT"

# ---------- Step 1: directories ----------
say "[1/8] creating runtime directories (chmod 700)"
for d in "$STATE_DIR" "$AUDIT_DIR" "$LOG_DIR" "$TOKEN_DIR"; do
    if mkdir -p -- "$d"; then
        chmod 700 -- "$d"
        note_ok "dir $d"
    else
        note_fail "dir $d"
    fi
done

# ---------- Step 2: append-only logs ----------
say "[2/8] creating append-only logs"

seed_append_only() {
    local path="$1"
    local label="$2"
    local dir
    dir="$(dirname -- "$path")"
    mkdir -p -- "$dir"
    if [ ! -f "$path" ]; then
        touch -- "$path"
        chmod 600 -- "$path"
    fi
    if [ "$PLATFORM" = linux ] && command -v chattr >/dev/null 2>&1; then
        # Need root-level priv for chattr +a on most distros. Try non-sudo first
        # (works on some tmpfs / user-owned ext4 configs), then sudo.
        if lsattr -- "$path" 2>/dev/null | awk '{print $1}' | grep -q 'a'; then
            note_ok "$label already append-only"
            return 0
        fi
        if chattr +a -- "$path" 2>/dev/null; then
            note_ok "$label chattr +a"
        elif sudo -n chattr +a -- "$path" 2>/dev/null; then
            note_ok "$label chattr +a (sudo)"
        else
            warn "could not set chattr +a on $path (need sudo). Log will still work, but is NOT append-only protected."
            note_warn "$label chattr +a skipped (no sudo)"
        fi
    else
        warn "chattr unavailable on $PLATFORM — $label will NOT be append-only-protected. Delete-protection must be enforced at the filesystem level."
        note_warn "$label append-only skipped (non-linux)"
    fi
}

seed_append_only "$LEARNING_LOG"   "learning log"
seed_append_only "$EMERGENCY_LOG"  "emergency audit log"

# ---------- Step 3: protect AGENT.md ----------
say "[3/8] protecting AGENT.md (chattr +i)"
if [ -f "$AGENT_MD" ]; then
    if [ "$PLATFORM" = linux ] && command -v chattr >/dev/null 2>&1; then
        if lsattr -- "$AGENT_MD" 2>/dev/null | awk '{print $1}' | grep -q 'i'; then
            note_ok "AGENT.md already immutable"
        elif sudo -n chattr +i -- "$AGENT_MD" 2>/dev/null || chattr +i -- "$AGENT_MD" 2>/dev/null; then
            note_ok "AGENT.md chattr +i"
        else
            warn "could not set chattr +i on AGENT.md (need sudo). Protocol doc is editable."
            note_warn "AGENT.md chattr +i skipped (no sudo)"
        fi
    else
        warn "chattr unavailable on $PLATFORM — AGENT.md is editable. Rely on git review + file permissions."
        note_warn "AGENT.md immutability skipped (non-linux)"
    fi
else
    warn "AGENT.md not found at $AGENT_MD — skipping. (Other agent still authoring it.)"
    note_warn "AGENT.md missing (skipped)"
fi

# ---------- Step 4: GPG emergency keypair ----------
say "[4/8] GPG emergency-auth keypair"
if ! command -v gpg >/dev/null 2>&1; then
    warn "gpg not installed — emergency override will be unavailable until you install GnuPG."
    note_fail "gpg missing"
else
    if gpg --list-secret-keys --with-colons "$GPG_EMAIL" 2>/dev/null | grep -q '^sec'; then
        note_ok "GPG keypair already present for $GPG_EMAIL"
    else
        say "generating new GPG keypair (ed25519, non-expiring)"
        # --quick-generate-key with expiry 0 == never
        if gpg --quick-generate-key "$GPG_UID" ed25519 sign 0; then
            note_ok "GPG keypair generated"
        else
            warn "GPG keypair generation failed"
            note_fail "GPG keypair generation"
        fi
    fi

    # Export public key to project root
    if gpg --list-keys "$GPG_EMAIL" >/dev/null 2>&1; then
        if gpg --export --armor "$GPG_EMAIL" > "$PUBKEY_DEST.tmp" && \
           [ -s "$PUBKEY_DEST.tmp" ]; then
            mv -f -- "$PUBKEY_DEST.tmp" "$PUBKEY_DEST"
            chmod 644 -- "$PUBKEY_DEST"
            note_ok "pubkey exported to rook-emergency-pubkey.asc"
            if [ "$PLATFORM" = linux ] && command -v chattr >/dev/null 2>&1; then
                if lsattr -- "$PUBKEY_DEST" 2>/dev/null | awk '{print $1}' | grep -q 'i'; then
                    note_ok "pubkey already immutable"
                elif sudo -n chattr +i -- "$PUBKEY_DEST" 2>/dev/null || chattr +i -- "$PUBKEY_DEST" 2>/dev/null; then
                    note_ok "pubkey chattr +i"
                else
                    warn "could not set chattr +i on pubkey (need sudo)."
                    note_warn "pubkey chattr +i skipped"
                fi
            else
                warn "chattr unavailable on $PLATFORM — pubkey is editable."
                note_warn "pubkey immutability skipped (non-linux)"
            fi
        else
            rm -f -- "$PUBKEY_DEST.tmp"
            warn "pubkey export failed"
            note_fail "pubkey export"
        fi
    fi
fi

# ---------- Step 5: clipboard pins ----------
say "[5/8] clipboard pin hashes"
# Config file (project-local) lists files that cops should verify by sha256.
# Format: one absolute path per line, blank lines and lines starting with '#'
# are ignored. If absent, we seed an empty JSON document so runner.py doesn't
# trip on a missing file.
CLIPBOARD_CONFIG="$PROJECT_ROOT/clipboard-files.txt"
mkdir -p -- "$(dirname -- "$CLIPBOARD_PINS")"

if [ -f "$CLIPBOARD_CONFIG" ]; then
    say "found $CLIPBOARD_CONFIG — computing pins"
    python3 - "$CLIPBOARD_CONFIG" "$CLIPBOARD_PINS" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

cfg = Path(sys.argv[1])
out = Path(sys.argv[2])
pins = {}
missing = []
for raw in cfg.read_text().splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    p = Path(line).expanduser()
    if not p.exists():
        missing.append(str(p))
        continue
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    pins[str(p)] = h.hexdigest()

tmp = out.with_suffix(out.suffix + ".tmp")
tmp.write_text(json.dumps(pins, indent=2, sort_keys=True) + "\n")
tmp.replace(out)
if missing:
    print(f"WARN: {len(missing)} clipboard file(s) missing: {missing}", file=sys.stderr)
print(f"pinned {len(pins)} clipboard file(s) to {out}")
PY
    chmod 600 -- "$CLIPBOARD_PINS"
    note_ok "clipboard-pins.json generated"
else
    if [ ! -f "$CLIPBOARD_PINS" ]; then
        printf '{}\n' > "$CLIPBOARD_PINS.tmp"
        mv -f -- "$CLIPBOARD_PINS.tmp" "$CLIPBOARD_PINS"
        chmod 600 -- "$CLIPBOARD_PINS"
    fi
    note_warn "no clipboard-files.txt — empty pins seeded"
fi

# ---------- Step 6: Python dependencies ----------
say "[6/8] installing Python dependencies"
REQ_FILE="$PROJECT_ROOT/requirements.txt"
if [ ! -f "$REQ_FILE" ]; then
    warn "requirements.txt missing — skipping pip install"
    note_fail "requirements.txt missing"
else
    PY_BIN="${PYTHON:-python3}"
    if ! command -v "$PY_BIN" >/dev/null 2>&1; then
        warn "python3 not found — install Python 3.10+ and re-run."
        note_fail "python3 missing"
    else
        PY_VER="$("$PY_BIN" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
        say "using $PY_BIN ($PY_VER)"

        # Prefer a project-local venv unless caller already activated one.
        if [ -z "${VIRTUAL_ENV:-}" ] && [ -z "${GPTPOLICE_NO_VENV:-}" ]; then
            VENV_DIR="$PROJECT_ROOT/.venv"
            if [ ! -d "$VENV_DIR" ]; then
                say "creating venv at $VENV_DIR"
                "$PY_BIN" -m venv "$VENV_DIR"
            fi
            # shellcheck disable=SC1091
            source "$VENV_DIR/bin/activate"
            PY_BIN="$VENV_DIR/bin/python"
        fi

        "$PY_BIN" -m pip install --upgrade pip >/dev/null 2>&1 || true
        if "$PY_BIN" -m pip install -r "$REQ_FILE"; then
            note_ok "pip install -r requirements.txt"
        else
            warn "pip install failed"
            note_fail "pip install"
        fi
    fi
fi

# ---------- Step 7: sanity check imports ----------
say "[7/8] sanity-checking key imports"
if command -v python3 >/dev/null 2>&1; then
    if python3 - <<'PY' 2>/dev/null
import importlib, sys
mods = ["openai", "agents", "pydantic", "rich", "typer", "tiktoken", "dotenv"]
missing = [m for m in mods if importlib.util.find_spec(m) is None]
sys.exit(1 if missing else 0)
PY
    then
        note_ok "imports resolve"
    else
        note_warn "some imports missing — pip install may have partially failed"
    fi
fi

# ---------- Step 8: detect OPENAI_API_KEY ----------
say "[8/8] checking OPENAI_API_KEY"
if [ -n "${OPENAI_API_KEY:-}" ]; then
    note_ok "OPENAI_API_KEY is set"
elif [ -f "$PROJECT_ROOT/.env" ] && grep -q '^OPENAI_API_KEY=' "$PROJECT_ROOT/.env"; then
    note_ok "OPENAI_API_KEY present in .env"
else
    warn "OPENAI_API_KEY not detected. Copy .env.example to .env and fill in your key, or export OPENAI_API_KEY in your shell."
    note_warn "OPENAI_API_KEY unset"
fi

# ---------- summary ----------
echo
printf '\033[1;36m============================================================\033[0m\n'
printf '\033[1;36m gptpolice setup summary\033[0m\n'
printf '\033[1;36m============================================================\033[0m\n'

ok_count=0
warn_count=0
fail_count=0
for line in "${RESULTS[@]}"; do
    case "$line" in
        OK*)   printf '  \033[1;32m[PASS]\033[0m %s\n' "${line#OK    }";    ok_count=$((ok_count+1)) ;;
        WARN*) printf '  \033[1;33m[WARN]\033[0m %s\n' "${line#WARN  }";   warn_count=$((warn_count+1)) ;;
        FAIL*) printf '  \033[1;31m[FAIL]\033[0m %s\n' "${line#FAIL  }";   fail_count=$((fail_count+1)) ;;
    esac
done
echo
printf '  %d passed, %d warnings, %d failed\n' "$ok_count" "$warn_count" "$fail_count"
echo

if [ "$fail_count" -gt 0 ]; then
    printf '\033[1;31mSetup completed with failures.\033[0m Review [FAIL] lines above.\n'
    exit 1
fi
if [ "$warn_count" -gt 0 ]; then
    printf '\033[1;33mSetup completed with warnings.\033[0m Review [WARN] lines — some protections may be degraded.\n'
    exit 0
fi
printf '\033[1;32mSetup complete.\033[0m Next: export OPENAI_API_KEY and run `python -m gptpolice --help`.\n'
