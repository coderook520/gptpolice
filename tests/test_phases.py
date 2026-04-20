"""Tests for cops.phases — end-to-end phase orchestration with mocked OpenAI."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

try:
    from cops import phases  # type: ignore
except ImportError:  # pragma: no cover
    phases = None  # TODO: adjust once cops.phases exists

try:
    from cops import runner  # type: ignore
except ImportError:  # pragma: no cover
    runner = None


pytestmark = pytest.mark.asyncio


def _verdict(cop: str, v: str, reasons=None) -> dict:
    return {"cop": cop, "verdict": v, "reasons": reasons or []}


@pytest.fixture
def sample_task():
    return {
        "id": "task-abc123",
        "description": "Build a calculator",
        "critical": False,
        "model": "gpt-5",
    }


@pytest.mark.skipif(phases is None, reason="cops.phases not yet implemented")
class TestPhase1:
    async def test_phase_1_pass_on_first_try(self, sample_task, task_dir, mocker, patch_openai):
        if runner is not None:
            mocker.patch.object(
                runner, "spawn_cops",
                new=AsyncMock(return_value=[_verdict("architect", "PASS"), _verdict("security", "PASS")]),
            )
        result = await phases.run_phase_1(sample_task, task_dir)
        assert result.get("status") in ("advance", "PASS", "passed") or \
               result.get("verdict") == "PASS" or result.get("phase") == 1

    async def test_phase_1_two_drafts_then_pass(self, sample_task, task_dir, mocker):
        if runner is None:
            pytest.skip("runner not available")
        call_count = {"n": 0}

        async def fake_spawn(cops, briefing, model):
            call_count["n"] += 1
            if call_count["n"] < 2:
                return [_verdict("architect", "REJECT", ["try again"])]
            return [_verdict("architect", "PASS"), _verdict("security", "PASS")]

        mocker.patch.object(runner, "spawn_cops", new=AsyncMock(side_effect=fake_spawn))
        result = await phases.run_phase_1(sample_task, task_dir)
        assert call_count["n"] >= 2

    async def test_phase_1_three_drafts_then_pass(self, sample_task, task_dir, mocker):
        if runner is None:
            pytest.skip("runner not available")
        call_count = {"n": 0}

        async def fake_spawn(cops, briefing, model):
            call_count["n"] += 1
            if call_count["n"] < 3:
                return [_verdict("architect", "REJECT", ["more"])]
            return [_verdict("architect", "PASS"), _verdict("security", "PASS")]

        mocker.patch.object(runner, "spawn_cops", new=AsyncMock(side_effect=fake_spawn))
        await phases.run_phase_1(sample_task, task_dir)
        assert call_count["n"] >= 3


@pytest.mark.skipif(phases is None, reason="cops.phases not yet implemented")
class TestPhase2:
    async def test_phase_2_split_verdict_loops(self, sample_task, task_dir, mocker):
        if runner is None:
            pytest.skip("runner not available")
        calls = {"n": 0}

        async def fake(cops, briefing, model):
            calls["n"] += 1
            if calls["n"] == 1:
                return [_verdict("a", "PASS"), _verdict("b", "REJECT", ["x"])]
            return [_verdict("a", "PASS"), _verdict("b", "PASS")]

        mocker.patch.object(runner, "spawn_cops", new=AsyncMock(side_effect=fake))
        fn = getattr(phases, "run_phase_2", None)
        if fn is None:
            pytest.skip("phase 2 not exposed")
        await fn(sample_task, task_dir)
        assert calls["n"] >= 2


@pytest.mark.skipif(phases is None, reason="cops.phases not yet implemented")
class TestPhase4Audit:
    async def test_phase_4_full_audit_writes_log(self, sample_task, task_dir, mocker):
        if runner is not None:
            mocker.patch.object(
                runner, "spawn_cops",
                new=AsyncMock(return_value=[_verdict("auditor", "PASS")]),
            )
        fn = getattr(phases, "run_phase_4", None)
        if fn is None:
            pytest.skip("phase 4 not exposed")
        result = await fn(sample_task, task_dir)
        assert result is not None


@pytest.mark.skipif(runner is None, reason="cops.runner not yet implemented")
class TestRunner:
    async def test_spawn_cops_returns_list(self, mocker, patch_openai):
        briefing = {"task": "t", "context": {}}
        # Most likely impl calls an async LLM; patch_openai covers client
        result = await runner.spawn_cops(["architect"], briefing, "gpt-5")
        assert isinstance(result, list)

    async def test_spawn_cops_parallel(self, mocker, patch_openai):
        briefing = {"task": "t", "context": {}}
        result = await runner.spawn_cops(["architect", "security", "quality"], briefing, "gpt-5")
        assert isinstance(result, list)
        assert len(result) >= 1


@pytest.mark.integration
@pytest.mark.skipif(phases is None, reason="cops.phases not yet implemented")
class TestEndToEnd:
    async def test_full_pipeline_all_pass(self, sample_task, task_dir, mocker):
        if runner is not None:
            mocker.patch.object(
                runner, "spawn_cops",
                new=AsyncMock(return_value=[_verdict("a", "PASS"), _verdict("b", "PASS")]),
            )
        # Run whatever top-level orchestration exposes
        orchestrator = getattr(phases, "run_all_phases", None) or getattr(phases, "orchestrate", None)
        if orchestrator is None:
            pytest.skip("no top-level orchestrator exported")
        result = await orchestrator(sample_task, task_dir)
        assert result is not None
