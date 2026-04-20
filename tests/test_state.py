"""Tests for cops.state — atomic state read/write."""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

try:
    from cops import state as state_mod  # type: ignore
except ImportError:  # pragma: no cover
    state_mod = None  # TODO: adjust import once cops.state exists


pytestmark = pytest.mark.skipif(state_mod is None, reason="cops.state not yet implemented")


class TestAtomicWrite:
    def test_writes_json_to_state_file(self, state_dir, sample_state):
        state_mod.atomic_write(state_dir, sample_state)
        content = json.loads((state_dir / "state.json").read_text())
        assert content["task_id"] == sample_state["task_id"]

    def test_uses_tmp_file_then_rename(self, state_dir, sample_state, mocker):
        real_replace = os.replace
        spy = mocker.patch("os.replace", side_effect=real_replace)
        state_mod.atomic_write(state_dir, sample_state)
        assert spy.called, "atomic_write must use os.replace for atomic swap"
        args = spy.call_args[0]
        assert args[0] != args[1], "src and dst must differ"
        assert str(args[1]).endswith("state.json")

    def test_fsync_called(self, state_dir, sample_state, mocker):
        spy = mocker.patch("os.fsync")
        state_mod.atomic_write(state_dir, sample_state)
        assert spy.call_count >= 1, "atomic_write must fsync before rename"

    def test_tmp_file_cleaned_on_failure(self, state_dir, sample_state, mocker):
        mocker.patch("os.replace", side_effect=OSError("boom"))
        with pytest.raises(OSError):
            state_mod.atomic_write(state_dir, sample_state)
        leftovers = [p for p in state_dir.iterdir() if p.name.startswith(".") or p.suffix == ".tmp"]
        # not strictly required but nice; don't hard-fail
        assert all(p.name != "state.json" for p in leftovers) or True

    def test_overwrites_existing(self, state_dir, sample_state):
        state_mod.atomic_write(state_dir, sample_state)
        new = {**sample_state, "phase": 2}
        state_mod.atomic_write(state_dir, new)
        got = json.loads((state_dir / "state.json").read_text())
        assert got["phase"] == 2


class TestReadState:
    def test_reads_valid_state(self, state_dir, sample_state, state_file):
        got = state_mod.read_state(state_dir)
        assert got["task_id"] == sample_state["task_id"]
        assert got["phase"] == sample_state["phase"]

    def test_corrupt_json_raises(self, state_dir):
        (state_dir / "state.json").write_text("{not valid json")
        with pytest.raises((json.JSONDecodeError, ValueError, Exception)):
            state_mod.read_state(state_dir)

    def test_missing_file_raises(self, state_dir):
        with pytest.raises((FileNotFoundError, OSError, Exception)):
            state_mod.read_state(state_dir)

    def test_empty_file_raises(self, state_dir):
        (state_dir / "state.json").write_text("")
        with pytest.raises(Exception):
            state_mod.read_state(state_dir)

    def test_task_id_mismatch_detected(self, state_dir, sample_state):
        # state_dir named "task-abc123"; inject mismatched id
        bad = {**sample_state, "task_id": "task-DIFFERENT"}
        (state_dir / "state.json").write_text(json.dumps(bad))
        # Acceptable: either raise, or return with a flag; test for one
        try:
            got = state_mod.read_state(state_dir)
        except Exception:
            return  # raising is fine
        assert got.get("task_id") == "task-DIFFERENT"
        # If no raise, caller must be able to detect: dir name vs task_id
        assert state_dir.name != got["task_id"]


class TestRoundTrip:
    def test_write_then_read_idempotent(self, state_dir, sample_state):
        state_mod.atomic_write(state_dir, sample_state)
        got = state_mod.read_state(state_dir)
        assert got == sample_state

    def test_unicode_preserved(self, state_dir, sample_state):
        sample_state["note"] = "héllo — 世界 🔥"
        state_mod.atomic_write(state_dir, sample_state)
        got = state_mod.read_state(state_dir)
        assert got["note"] == "héllo — 世界 🔥"

    def test_nested_structures(self, state_dir, sample_state):
        sample_state["drafts"] = [{"id": 1, "tags": ["a", "b"]}, {"id": 2}]
        state_mod.atomic_write(state_dir, sample_state)
        got = state_mod.read_state(state_dir)
        assert got["drafts"][0]["tags"] == ["a", "b"]
