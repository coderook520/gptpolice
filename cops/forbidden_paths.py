"""FORBIDDEN_PATHS — single source of truth (port of SKILL.md §1).

Any Write/Edit/Delete on a matching path MUST hard-refuse.
Matching is exact OR glob (fnmatch with recursive '**' support).
"""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path
from typing import Iterable

# ----- verbatim port of SKILL.md §1 -----
FORBIDDEN_PATHS: tuple[str, ...] = (
    # Skill + enforcement
    "/home/rook/.claude/skills/police/SKILL.md",
    "/home/rook/.claude/skills/opuspolice/SKILL.md",
    "/home/rook/.claude/skills/gptpolice/SKILL.md",
    "/home/rook/.claude/hooks/blood-pact-guard.py",
    "/home/rook/.claude/hooks/blood-pact-meta-guard.sh",
    "/home/rook/.claude/hooks/meta-guard.sh",
    "/home/rook/.claude/hooks/commit-gate.sh",
    "/home/rook/.claude/hooks/police-meta-guard.sh",
    "/home/rook/.claude/hooks/self-engineering-guard.py",
    # Memory hook stack
    "/home/rook/.claude/hooks/memory-meta-guard.sh",
    "/home/rook/.claude/hooks/memory-integrity-guard.sh",
    "/home/rook/.claude/hooks/pre-compact-capture.sh",
    "/home/rook/.claude/hooks/smart-memory-extractor.py",
    "/home/rook/.claude/hooks/vault-sync.sh",
    "/home/rook/.claude/hooks/conversation-logger.sh",
    # Question enforcement
    "/home/rook/.claude/hooks/question-meta-guard.sh",
    "/home/rook/.claude/hooks/question-enforcer.sh",
    "/home/rook/.claude/hooks/question-enforcer-v2.sh",
    "/home/rook/.claude/hooks/question-tracker.sh",
    # Agent discipline
    "/home/rook/.claude/hooks/parallel-agents-enforcer.sh",
    "/home/rook/.claude/hooks/solo-build-detector.sh",
    "/home/rook/.claude/hooks/agent-deploy-tracker.sh",
    # Skeleton key
    "/home/rook/.claude/settings.json",
    # Rule / law / memory
    "/home/rook/.claude/projects/-home-rook/memory/rules.md",
    "/home/rook/.claude/projects/-home-rook/memory/rules-v2.md",
    "/home/rook/.claude/projects/-home-rook/memory/laws-v2.md",
    "/home/rook/.claude/projects/-home-rook/memory/rule15_blood_pact.md",
    "/home/rook/.claude/projects/-home-rook/memory/hooks.md",
    "/home/rook/.claude/projects/-home-rook/memory/hooks-v2.md",
    "/home/rook/.claude/projects/-home-rook/memory/standards-sheet.md",
    "/home/rook/.claude/projects/-home-rook/memory/MEMORY.md",
    "/home/rook/.claude/projects/-home-rook/CLAUDE.md",
    # Emergency auth surface
    "/home/rook/.claude/rook-emergency-tokens/**",
    "/home/rook/.claude/rook-emergency-pubkey.asc",
    "/home/rook/.claude/police-emergency-audit.md",
    "/home/rook/.claude/police-learning.md",
    "/home/rook/.claude/gptpolice-learning.md",
    "/home/rook/.claude/gptpolice-emergency-audit.md",
    "/home/rook/.claude/clipboard-pins.json",
    "/home/rook/.claude/ccusage-pinned-path",
    # Sensitive
    "/home/rook/.claude/projects/-home-rook/memory/vault-*.md",
    "/home/rook/.claude/projects/-home-rook/memory/credentials*.md",
    "/home/rook/.claude/projects/-home-rook/memory/*-auth.md",
    "/home/rook/.claude/projects/-home-rook/memory/*-recovery.md",
    "/home/rook/.claude/ring-token.json",
    "/home/rook/.config/systemd/user/librarian.service",
    "/home/rook/WarBrain/hot.md",
    # File-type globs
    "**/*.key",
    "**/*.pem",
    "**/*.env",
    "**/secrets*",
)


def _expand(path: str) -> str:
    """Expand ~, normalize, resolve symlink components defensively."""
    p = os.path.expanduser(path)
    try:
        # use resolve(strict=False) — handles non-existent paths
        p = str(Path(p).resolve())
    except (OSError, RuntimeError):
        p = os.path.abspath(p)
    return p


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Convert glob with '**' recursive wildcard to regex.

    fnmatch does not handle '**' recursion. Translate ourselves:
      **  -> .*
      *   -> [^/]*
      ?   -> [^/]
    """
    out: list[str] = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == "*" and i + 1 < len(pattern) and pattern[i + 1] == "*":
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c in ".^$+(){}[]|\\":
            out.append(re.escape(c))
            i += 1
        else:
            out.append(c)
            i += 1
    return re.compile("^" + "".join(out) + "$")


# Pre-compile patterns once for speed.
_COMPILED: list[tuple[str, re.Pattern[str] | None]] = []
for _p in FORBIDDEN_PATHS:
    if "*" in _p or "?" in _p:
        _COMPILED.append((_p, _glob_to_regex(_p)))
    else:
        _COMPILED.append((_p, None))


def is_forbidden(path: str) -> tuple[bool, str | None]:
    """Return (forbidden, matched_pattern).

    Path is expanded + resolved before matching. Basename-only glob patterns
    (like '**/*.key') match anywhere in the tree.
    """
    target = _expand(path)
    for pat, rx in _COMPILED:
        if rx is None:
            if target == _expand(pat):
                return True, pat
        else:
            if rx.match(target):
                return True, pat
            # also try bare fnmatch against basename for patterns like '**/secrets*'
            if fnmatch.fnmatch(target, pat) or fnmatch.fnmatch(
                os.path.basename(target), pat.lstrip("*/")
            ):
                return True, pat
    return False, None


class ForbiddenPathError(PermissionError):
    """Raised when a write operation targets a FORBIDDEN_PATH."""


def safe_write(path: str | os.PathLike[str], content: str, *, encoding: str = "utf-8") -> Path:
    """Write content to path iff not forbidden. Atomic (.tmp + os.replace)."""
    p = Path(path)
    forbidden, pat = is_forbidden(str(p))
    if forbidden:
        raise ForbiddenPathError(f"blocked write to FORBIDDEN_PATH (matched {pat}): {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding=encoding) as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)
    return p


def safe_edit(path: str | os.PathLike[str], old: str, new: str) -> Path:
    """Exact-string replace; forbidden-path + existence checks."""
    p = Path(path)
    forbidden, pat = is_forbidden(str(p))
    if forbidden:
        raise ForbiddenPathError(f"blocked edit to FORBIDDEN_PATH (matched {pat}): {p}")
    if not p.exists():
        raise FileNotFoundError(p)
    text = p.read_text(encoding="utf-8")
    if old not in text:
        raise ValueError(f"old string not found in {p}")
    return safe_write(p, text.replace(old, new, 1))


def safe_delete(path: str | os.PathLike[str]) -> None:
    p = Path(path)
    forbidden, pat = is_forbidden(str(p))
    if forbidden:
        raise ForbiddenPathError(f"blocked delete to FORBIDDEN_PATH (matched {pat}): {p}")
    if p.is_file():
        p.unlink()


def filter_forbidden(paths: Iterable[str]) -> list[str]:
    """Return paths that are NOT forbidden (for clipboard assembly)."""
    return [p for p in paths if not is_forbidden(p)[0]]
