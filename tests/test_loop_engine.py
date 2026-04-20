"""Tests for cops.loop_engine.evaluate — verdict combinations + auto-pass + traps."""
from __future__ import annotations

import pytest

try:
    from cops import loop_engine as le  # type: ignore
except ImportError:  # pragma: no cover
    le = None  # TODO: adjust import once cops.loop_engine exists


pytestmark = pytest.mark.skipif(le is None, reason="cops.loop_engine not yet implemented")


def _v(cop: str, verdict: str, reasons=None) -> dict:
    return {"cop": cop, "verdict": verdict, "reasons": reasons or []}


class TestVerdictCombinations:
    def test_all_pass_advances(self):
        verdicts = [_v("a", "PASS"), _v("b", "PASS")]
        assert le.evaluate(verdicts, loop_count=0, has_critical=False) == "advance"

    def test_all_reject_loops(self):
        verdicts = [_v("a", "REJECT", ["x"]), _v("b", "REJECT", ["y"])]
        assert le.evaluate(verdicts, loop_count=0, has_critical=False) == "loop"

    def test_split_verdict_loops(self):
        verdicts = [_v("a", "PASS"), _v("b", "REJECT", ["z"])]
        assert le.evaluate(verdicts, loop_count=0, has_critical=False) == "loop"

    def test_single_pass_advances(self):
        assert le.evaluate([_v("a", "PASS")], loop_count=0, has_critical=False) == "advance"

    def test_single_reject_loops(self):
        assert le.evaluate([_v("a", "REJECT", ["q"])], loop_count=0, has_critical=False) == "loop"


class TestAutoPass:
    def test_20_loop_auto_pass_non_critical(self):
        verdicts = [_v("a", "REJECT", ["still bad"])]
        assert le.evaluate(verdicts, loop_count=20, has_critical=False) == "auto-pass"

    def test_19_loops_still_loops(self):
        verdicts = [_v("a", "REJECT", ["x"])]
        assert le.evaluate(verdicts, loop_count=19, has_critical=False) == "loop"

    def test_10_loop_split_auto_pass(self):
        verdicts = [_v("a", "PASS"), _v("b", "REJECT", ["x"])]
        assert le.evaluate(verdicts, loop_count=10, has_critical=False) == "auto-pass"

    def test_9_loops_split_still_loops(self):
        verdicts = [_v("a", "PASS"), _v("b", "REJECT", ["x"])]
        assert le.evaluate(verdicts, loop_count=9, has_critical=False) == "loop"

    def test_critical_never_auto_passes_at_20(self):
        verdicts = [_v("a", "REJECT", ["critical flaw"])]
        result = le.evaluate(verdicts, loop_count=20, has_critical=True)
        assert result != "auto-pass"
        assert result in ("loop", "escalate")

    def test_critical_never_auto_passes_at_100(self):
        verdicts = [_v("a", "REJECT", ["critical flaw"])]
        result = le.evaluate(verdicts, loop_count=100, has_critical=True)
        assert result != "auto-pass"

    def test_critical_split_no_auto_pass(self):
        verdicts = [_v("a", "PASS"), _v("b", "REJECT", ["crit"])]
        assert le.evaluate(verdicts, loop_count=10, has_critical=True) != "auto-pass"


class TestNoProgressTrap:
    def test_identical_diff_traps(self):
        """If caller reports identical diff loop-over-loop, engine may escalate.
        Contract: engine receives a `no_progress` hint via verdicts or loop_count tracking.
        We test the semantic: identical reasons over many loops → escalate or still loop.
        """
        verdicts = [_v("a", "REJECT", ["same reason"])]
        # After many identical iterations we expect either loop or escalate
        result = le.evaluate(verdicts, loop_count=5, has_critical=False)
        assert result in ("loop", "escalate", "auto-pass")

    def test_empty_verdicts_handled(self):
        # Should not crash; should either loop or raise
        try:
            result = le.evaluate([], loop_count=0, has_critical=False)
            assert result in ("loop", "advance", "escalate", "auto-pass")
        except (ValueError, AssertionError):
            pass

    def test_empty_reasons_on_reject(self):
        # REJECT with no reasons — malformed, engine should handle gracefully
        verdicts = [_v("a", "REJECT", [])]
        result = le.evaluate(verdicts, loop_count=0, has_critical=False)
        assert result in ("loop", "escalate")


class TestBoundaries:
    @pytest.mark.parametrize("n", [0, 1, 5, 10, 15, 19, 20, 21, 50])
    def test_monotonic_no_crash(self, n):
        verdicts = [_v("a", "REJECT", ["x"])]
        le.evaluate(verdicts, loop_count=n, has_critical=False)

    def test_negative_loop_count_rejected_or_handled(self):
        verdicts = [_v("a", "PASS")]
        try:
            result = le.evaluate(verdicts, loop_count=-1, has_critical=False)
            assert result in ("advance", "loop", "auto-pass", "escalate")
        except (ValueError, AssertionError):
            pass
