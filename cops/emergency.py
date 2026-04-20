"""§14 emergency override — GPG verification of Rook's signed token.

GPG passphrase lives in Rook's keyring — War (the process) cannot sign tokens
even as same UID (cryptographic separation, not permission separation).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from .audit import EMERGENCY_AUDIT, ensure_learning_log
from .forbidden_paths import is_forbidden


TOKEN_DIR = Path(os.path.expanduser("~/.claude/rook-emergency-tokens"))
PUBKEY = Path(os.path.expanduser("~/.claude/rook-emergency-pubkey.asc"))
RATE_LIMIT_PER_24H = 2
RATE_LIMIT_WINDOW_HOURS = 24


class EmergencyRejection(Exception):
    """Raised when emergency override is not valid."""


def _gpg_available() -> bool:
    return shutil.which("gpg") is not None


def _monotonic_clock_ok() -> tuple[bool, str]:
    """§14 monotonic clock check — last audit ts must be <= now."""
    if not EMERGENCY_AUDIT.exists():
        return True, ""
    now = int(time.time())
    last_ts = 0
    try:
        for line in EMERGENCY_AUDIT.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^## (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)", line)
            if m:
                dt = datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%SZ").replace(
                    tzinfo=timezone.utc
                )
                last_ts = max(last_ts, int(dt.timestamp()))
    except (OSError, ValueError):
        return True, ""  # best-effort; don't block on parse failure
    if now < last_ts:
        return False, f"wall clock backward (now={now}, last_audit={last_ts})"
    return True, ""


def _rate_limit_ok() -> tuple[bool, int]:
    """Return (ok, count_in_last_24h)."""
    if not EMERGENCY_AUDIT.exists():
        return True, 0
    cutoff = datetime.now(timezone.utc) - timedelta(hours=RATE_LIMIT_WINDOW_HOURS)
    count = 0
    for line in EMERGENCY_AUDIT.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)", line)
        if m:
            try:
                dt = datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%SZ").replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                continue
            if dt >= cutoff:
                count += 1
    return count < RATE_LIMIT_PER_24H, count


def _verify_gpg(token_txt: Path, token_asc: Path) -> tuple[bool, str]:
    """Verify detached signature. Returns (ok, fingerprint_or_error)."""
    if not _gpg_available():
        return False, "gpg binary not available"
    if not token_txt.exists() or not token_asc.exists():
        return False, "token file pair incomplete"
    try:
        proc = subprocess.run(
            ["gpg", "--status-fd", "1", "--verify", str(token_asc), str(token_txt)],
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"gpg invocation failed: {e}"
    out = proc.stdout.decode("utf-8", errors="replace") + proc.stderr.decode(
        "utf-8", errors="replace"
    )
    if proc.returncode != 0 or "GOODSIG" not in out:
        return False, f"verify failed rc={proc.returncode}"
    fp_match = re.search(r"VALIDSIG ([A-F0-9]{40})", out)
    fp = fp_match.group(1) if fp_match else "unknown"
    return True, fp


def _append_audit(entry: str) -> None:
    ensure_learning_log()
    with open(EMERGENCY_AUDIT, "a", encoding="utf-8") as f:
        f.write(entry)
        f.flush()
        os.fsync(f.fileno())


def verify_emergency(token_hash: str, files_to_modify: Iterable[str]) -> dict:
    """Full §14 verification. Raises EmergencyRejection on any failure.

    Returns dict with keys: reason, fingerprint, token_txt, token_asc.
    """
    if not PUBKEY.exists():
        raise EmergencyRejection("rook-emergency-pubkey.asc missing — run §0 SETUP")
    if not TOKEN_DIR.is_dir():
        raise EmergencyRejection("rook-emergency-tokens/ missing — run §0 SETUP")

    # Forbidden paths block (§14 #2)
    for fp in files_to_modify:
        forbidden, pat = is_forbidden(fp)
        if forbidden:
            raise EmergencyRejection(
                f"emergency cannot touch FORBIDDEN_PATH (matched {pat}): {fp}"
            )

    # Monotonic clock sanity (§14)
    ok, err = _monotonic_clock_ok()
    if not ok:
        raise EmergencyRejection(f"clock sanity failed: {err}")

    # Rate limit (§14)
    ok, count = _rate_limit_ok()
    if not ok:
        raise EmergencyRejection(
            f"rate limit: {count} emergencies in last {RATE_LIMIT_WINDOW_HOURS}h (max {RATE_LIMIT_PER_24H})"
        )

    # Token pair
    token_txt = TOKEN_DIR / f"{token_hash}.token.txt"
    token_asc = TOKEN_DIR / f"{token_hash}.token.asc"
    ok, fp_or_err = _verify_gpg(token_txt, token_asc)
    if not ok:
        raise EmergencyRejection(f"GPG verify failed: {fp_or_err}")

    reason = token_txt.read_text(encoding="utf-8").strip()

    # One-shot consumption (§14 #3) — delete AFTER audit write to avoid lost-audit race
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = (
        f"\n## {now} — Emergency Override\n"
        f"- Token hash: {token_hash}\n"
        f"- GPG signer: {fp_or_err}\n"
        f"- Reason: {reason}\n"
        f"- Files modified: {list(files_to_modify)}\n"
        f"- Retroactive P4 verdict: PENDING\n"
    )
    _append_audit(entry)

    try:
        token_txt.unlink()
        token_asc.unlink()
    except OSError:
        pass  # already-audited; consumption failure is non-fatal

    return {
        "reason": reason,
        "fingerprint": fp_or_err,
        "token_hash": token_hash,
        "timestamp": now,
    }


def mark_retroactive_verdict(token_hash: str, verdict: str) -> None:
    """Append retroactive P4 verdict to emergency audit."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _append_audit(f"\n## {now} — Retroactive P4 for {token_hash}: {verdict}\n")
