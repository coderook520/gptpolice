"""Atomic state.json read/write (port of SKILL.md §3, §3.5).

Writes: .tmp -> fsync -> os.replace. Never direct write.
Collision-safe per-task dirs via tempfile.mkdtemp (0o700 perms).
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


POLICE_ROOT = Path(os.path.expanduser("~/.claude/police-state"))
AUDIT_ROOT = Path(os.path.expanduser("~/.claude/police-audits"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class TaskState:
    task_id: str
    state_dir: str
    audit_dir: str
    phase: int = 1
    cycle: int = 1
    global_agent_count: int = 0
    last_verdicts: dict[str, str] = field(default_factory=dict)
    pending_launch: dict[str, Any] | None = None
    setup_complete: bool = False
    description: str = ""
    work_paths: list[str] = field(default_factory=list)
    timestamp: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "TaskState":
        known = {f: d.get(f) for f in cls.__dataclass_fields__ if f in d}
        # pull defaults for any missing
        for f in cls.__dataclass_fields__:
            if f not in known or known[f] is None:
                fdef = cls.__dataclass_fields__[f]
                if fdef.default_factory is not None and callable(fdef.default_factory):  # type: ignore[misc]
                    known[f] = fdef.default_factory()  # type: ignore[misc]
                elif fdef.default is not field:  # pragma: no cover
                    known[f] = fdef.default
        return cls(**known)  # type: ignore[arg-type]


def _ensure_roots() -> None:
    POLICE_ROOT.mkdir(parents=True, exist_ok=True)
    AUDIT_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(POLICE_ROOT, 0o700)
        os.chmod(AUDIT_ROOT, 0o700)
    except OSError:
        pass


def new_task(description: str, work_paths: list[str] | None = None) -> TaskState:
    """Create collision-safe state+audit dirs, return TaskState."""
    _ensure_roots()
    state_dir = tempfile.mkdtemp(prefix="police-", dir=str(POLICE_ROOT))
    os.chmod(state_dir, 0o700)
    task_id = os.path.basename(state_dir)
    # parallel audit dir with same suffix for easy pairing
    audit_dir = str(AUDIT_ROOT / task_id)
    os.makedirs(audit_dir, exist_ok=True)
    os.chmod(audit_dir, 0o700)
    ts = TaskState(
        task_id=task_id,
        state_dir=state_dir,
        audit_dir=audit_dir,
        description=description,
        work_paths=list(work_paths or []),
    )
    atomic_write(ts)
    return ts


def atomic_write(state: TaskState) -> None:
    """Write state.json atomically. .tmp -> fsync -> os.replace."""
    state.timestamp = _now_iso()
    path = Path(state.state_dir) / "state.json"
    tmp = path.with_suffix(".json.tmp")
    data = json.dumps(state.to_dict(), indent=2, sort_keys=True)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))
    # fsync parent dir to persist rename
    dfd = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(dfd)
    except OSError:
        pass
    finally:
        os.close(dfd)


def read_state(state_dir: str) -> TaskState:
    """Read and validate state.json. Raises on corruption or id mismatch."""
    path = Path(state_dir) / "state.json"
    if not path.exists():
        raise FileNotFoundError(f"state.json missing: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise RuntimeError(f"state.json corrupted (invalid JSON): {e}") from e
    expected = os.path.basename(os.path.normpath(state_dir))
    actual = data.get("task_id")
    if actual != expected:
        raise RuntimeError(f"task_id mismatch: dir={expected} state={actual}")
    return TaskState.from_dict(data)


def resume_task(task_id: str) -> TaskState:
    """Load task by id (§3.5 resume)."""
    state_dir = str(POLICE_ROOT / task_id)
    if not os.path.isdir(state_dir):
        raise FileNotFoundError(f"no task dir for {task_id}")
    return read_state(state_dir)


def list_tasks() -> list[TaskState]:
    """Return all known tasks (for `gptpolice list`)."""
    _ensure_roots()
    out: list[TaskState] = []
    for d in sorted(POLICE_ROOT.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        try:
            out.append(read_state(str(d)))
        except (FileNotFoundError, RuntimeError):
            continue
    return out


def set_pending_launch(state: TaskState, cop: str, cycle: int) -> None:
    state.pending_launch = {
        "police": cop,
        "cycle": cycle,
        "launched_at": _now_iso(),
    }
    atomic_write(state)


def clear_pending_launch(state: TaskState) -> None:
    state.pending_launch = None
    atomic_write(state)
