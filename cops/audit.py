"""Audit file writer + append-only learning log (port of §10, §15).

Learning log: ~/.claude/gptpolice-learning.md (append-only, chattr +a soft preference).
Whitelist charset validation. Queue fallback on lock timeout.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator


LEARNING_LOG = Path(os.path.expanduser("~/.claude/gptpolice-learning.md"))
EMERGENCY_AUDIT = Path(os.path.expanduser("~/.claude/gptpolice-emergency-audit.md"))
LOCK_PATH = Path(os.path.expanduser("~/.claude/police-state/.gptpolice-learning.lock"))

CATEGORIES = frozenset(
    {"SECURITY", "QUALITY", "INTEGRATION", "FAILURE-MODE", "FUNCTIONALITY", "MAINTENANCE"}
)

# §10 whitelist: [A-Za-z0-9 .,;:'"\-/\(\)\[\]]
# explicit reject: backticks, $, ${, $(, <, >, |, &, \, newline-in-field, .., ://
_ALLOWED = re.compile(r"^[A-Za-z0-9 .,;:'\"\-/()\[\]]+$")
_FORBIDDEN_SUBSTR = ("`", "$", "${", "$(", "<", ">", "|", "&", "\\", "..", "://", "\n", "\r")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SchemaRejection(ValueError):
    """Raised when learning log entry fails whitelist validation."""


def _validate_field(name: str, value: str, max_len: int = 200) -> str:
    if not isinstance(value, str):
        raise SchemaRejection(f"{name}: must be str")
    if len(value) > max_len:
        raise SchemaRejection(f"{name}: exceeds {max_len} chars")
    for bad in _FORBIDDEN_SUBSTR:
        if bad in value:
            raise SchemaRejection(f"{name}: contains forbidden substring {bad!r}")
    if not _ALLOWED.match(value):
        raise SchemaRejection(f"{name}: contains non-whitelisted chars")
    # non-ASCII guard
    try:
        value.encode("ascii")
    except UnicodeEncodeError as e:
        raise SchemaRejection(f"{name}: non-ASCII") from e
    return value


def _try_chattr_append(path: Path) -> None:
    """Soft preference: chattr +a on Linux. Non-fatal elsewhere."""
    if sys.platform != "linux":
        return
    if shutil.which("chattr") is None:
        return
    try:
        subprocess.run(
            ["chattr", "+a", str(path)], check=False, capture_output=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def _try_chattr_immutable(path: Path) -> None:
    if sys.platform != "linux" or shutil.which("chattr") is None:
        return
    try:
        subprocess.run(
            ["chattr", "+i", str(path)], check=False, capture_output=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def ensure_learning_log() -> None:
    LEARNING_LOG.parent.mkdir(parents=True, exist_ok=True)
    if not LEARNING_LOG.exists():
        LEARNING_LOG.write_text("# gptpolice learning log — append-only\n\n")
        _try_chattr_append(LEARNING_LOG)
    EMERGENCY_AUDIT.parent.mkdir(parents=True, exist_ok=True)
    if not EMERGENCY_AUDIT.exists():
        EMERGENCY_AUDIT.write_text("# gptpolice emergency audit — append-only\n\n")
        _try_chattr_append(EMERGENCY_AUDIT)


@contextmanager
def _flock_exclusive(timeout: int = 5) -> Iterator[int]:
    """flock LOCK_EX with signal.alarm timeout. Raises TimeoutError."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    # O_NOFOLLOW — refuse symlinks
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW
    try:
        fd = os.open(str(LOCK_PATH), flags, 0o600)
    except OSError as e:
        raise RuntimeError(f"lockfile open failed: {e}") from e

    def _alarm(_sig, _frm):  # noqa: ANN001
        raise TimeoutError("flock timeout")

    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(timeout)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def append_learning(
    *,
    category: str,
    pattern: str,
    lesson: str,
    tighten: str,
    police_n: str,
    caught_agent: str,
    task_id: str,
    state_dir: str | None = None,
) -> int:
    """Append entry to learning log. Returns exit-code-analog int (§10)."""
    ensure_learning_log()

    if category not in CATEGORIES:
        return 2
    try:
        _validate_field("pattern", pattern)
        _validate_field("lesson", lesson)
        _validate_field("tighten", tighten)
        _validate_field("police_n", police_n, max_len=20)
        _validate_field("caught_agent", caught_agent, max_len=20)
        _validate_field("task_id", task_id, max_len=64)
    except SchemaRejection:
        return 2

    ts = _now_iso()
    entry = (
        f"\n## {ts} — Police {police_n} caught Police {caught_agent} miss — task {task_id}\n"
        f"- Category: {category}\n"
        f"- Pattern: {pattern}\n"
        f"- Lesson: {lesson}\n"
        f"- Tighten: {tighten}\n"
    )
    data = entry.encode("utf-8")
    if len(data) >= 4096:  # PIPE_BUF
        return 1

    try:
        with _flock_exclusive(timeout=5):
            # open with O_APPEND | O_NOFOLLOW for atomic append
            fd = os.open(
                str(LEARNING_LOG),
                os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW,
                0o600,
            )
            try:
                os.write(fd, data)
                os.fsync(fd)
            finally:
                os.close(fd)
        return 0
    except TimeoutError:
        # queue fallback
        if state_dir is None:
            return 3
        qpath = Path(state_dir) / "learning-queue.md"
        with open(qpath, "a", encoding="utf-8") as f:
            f.write(entry)
        return 4
    except OSError:
        return 1


def flush_learning_queue(state_dir: str) -> int:
    """Drain $STATE_DIR/learning-queue.md into main log. Returns entries flushed."""
    qpath = Path(state_dir) / "learning-queue.md"
    if not qpath.exists():
        return 0
    ensure_learning_log()
    text = qpath.read_text(encoding="utf-8")
    if not text.strip():
        qpath.unlink()
        return 0
    try:
        with _flock_exclusive(timeout=10):
            fd = os.open(
                str(LEARNING_LOG),
                os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW,
                0o600,
            )
            try:
                os.write(fd, text.encode("utf-8"))
                os.fsync(fd)
            finally:
                os.close(fd)
        qpath.unlink()
        # rough entry count by '## ' header
        return text.count("\n## ")
    except TimeoutError:
        return -1
    except OSError:
        return -1


# --- audit helpers (§15) --------------------------------------------------


def write_audit_file(audit_dir: str, name: str, content: str) -> Path:
    """Write a named audit file verbatim."""
    p = Path(audit_dir) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, p)
    return p


def append_effort_log(state_dir: str, phase: int, loop: int, entry: str) -> None:
    """Write phase-N-loop-M-effort.log (§4)."""
    p = Path(state_dir) / f"phase-{phase}-loop-{loop}-effort.log"
    with open(p, "a", encoding="utf-8") as f:
        f.write(f"\n---\n{_now_iso()}\n{entry}\n")


def summary_line(cop_name: str, verdict: str, cycle: int, path: str) -> str:
    """§15 summary format."""
    return f"Police {cop_name} {verdict} cycle {cycle}. Full report: {path}"
