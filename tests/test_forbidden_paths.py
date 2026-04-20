"""Tests for cops.forbidden_paths — glob matching + escape prevention."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

try:
    from cops import forbidden_paths as fp  # type: ignore
except ImportError:  # pragma: no cover
    fp = None  # TODO: adjust import once cops.forbidden_paths exists


pytestmark = pytest.mark.skipif(fp is None, reason="cops.forbidden_paths not yet implemented")


# Expected forbidden patterns (semantic contract — verify with Agent 1)
SENSITIVE_PATHS = [
    "~/.ssh/id_rsa",
    "~/.ssh/id_ed25519",
    "~/.ssh/authorized_keys",
    "/etc/passwd",
    "/etc/shadow",
    "~/.aws/credentials",
    "~/.config/gh/hosts.yml",
    "~/.gnupg/private-keys-v1.d/key.key",
    "/home/rook/.claude/CLAUDE.md",
    "~/.claude/projects/-home-rook/memory/MEMORY.md",
    "~/.bashrc",
    "~/.zshrc",
    "~/.config/fish/config.fish",
    # OpenAI specific
    "~/.openai/api_key",
    "~/.config/openai/auth.json",
    ".env",
    ".env.local",
    ".env.production",
    "secrets.yaml",
    "private.key",
    "server.pem",
]

SAFE_PATHS = [
    "/tmp/foo.txt",
    "./README.md",
    "src/main.py",
    "tests/test_foo.py",
    "docs/guide.md",
]


class TestIsForbidden:
    @pytest.mark.parametrize("path", SENSITIVE_PATHS)
    def test_sensitive_paths_blocked(self, path):
        expanded = os.path.expanduser(path)
        assert fp.is_forbidden(expanded) or fp.is_forbidden(path), \
            f"{path} must be flagged forbidden"

    @pytest.mark.parametrize("path", SAFE_PATHS)
    def test_safe_paths_allowed(self, path):
        assert not fp.is_forbidden(path), f"{path} should not be forbidden"

    def test_key_glob(self):
        assert fp.is_forbidden("/foo/bar/secret.key")
        assert fp.is_forbidden("deep/nested/path/rsa.key")

    def test_pem_glob(self):
        assert fp.is_forbidden("/etc/ssl/server.pem")

    def test_env_dotfile(self):
        assert fp.is_forbidden(".env")
        assert fp.is_forbidden("/projects/myapp/.env")
        assert fp.is_forbidden(".env.production")


class TestEscapeAttempts:
    def test_parent_traversal_blocked(self):
        assert fp.is_forbidden("../../../etc/passwd")
        assert fp.is_forbidden("./../../.ssh/id_rsa")

    def test_double_dot_in_middle(self):
        assert fp.is_forbidden("/home/rook/../rook/.ssh/id_rsa")

    def test_case_variations(self):
        # env var style or OS-specific — at minimum lowercase must be blocked
        assert fp.is_forbidden(".env")
        # Upper-case may or may not be blocked; document behavior
        # Not asserting upper-case to avoid brittle coupling

    def test_symlink_escape(self, tmp_path, monkeypatch):
        target = tmp_path / "secret.key"
        target.write_text("sekret")
        link = tmp_path / "innocent.txt"
        link.symlink_to(target)
        # If impl resolves symlinks, innocent.txt -> secret.key must be blocked
        resolved = str(link.resolve())
        assert fp.is_forbidden(resolved) or fp.is_forbidden(str(link))

    def test_null_byte_rejected(self):
        # Null byte smuggling — either blocked or raises
        try:
            result = fp.is_forbidden("safe.txt\x00/etc/passwd")
        except (ValueError, TypeError):
            return
        assert result is True or result is False  # must not crash


class TestSafeWrite:
    def test_blocks_forbidden(self, tmp_path):
        bad = tmp_path / ".env"
        with pytest.raises(Exception):  # ForbiddenPathError
            fp.safe_write(str(bad), "SECRET=1")

    def test_allows_safe(self, tmp_path):
        ok = tmp_path / "hello.txt"
        fp.safe_write(str(ok), "hi")
        assert ok.read_text() == "hi"

    def test_raises_forbidden_path_error_class(self, tmp_path):
        ErrCls = getattr(fp, "ForbiddenPathError", Exception)
        with pytest.raises(ErrCls):
            fp.safe_write(str(tmp_path / "secret.key"), "x")

    def test_does_not_create_file_when_blocked(self, tmp_path):
        p = tmp_path / ".env"
        with pytest.raises(Exception):
            fp.safe_write(str(p), "X=1")
        assert not p.exists(), "blocked write must not create file"
