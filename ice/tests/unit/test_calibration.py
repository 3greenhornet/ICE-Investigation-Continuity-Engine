"""Unit tests for case_engine/calibration.py (Part 4 polish, 2026-12-07).

The data-driven external-LLM evidence weight: Bayesian shrinkage toward
the 0.4 placeholder, replaced only with enough resolved-outcome samples.
No database here — the weight-decision layer is exercised against a
seeded in-process cache; the DB scan itself is integration-tested.
"""

import pytest

import case_engine.calibration as cal
from case_engine.calibration import (
    PLACEHOLDER_WEIGHT,
    PRIOR_MEAN,
    PRIOR_STRENGTH,
    _shrunk_weight,
    external_llm_weight,
    reset_calibration_cache,
)


@pytest.fixture(autouse=True)
def _clean_cache():
    reset_calibration_cache()
    yield
    reset_calibration_cache()


class TestShrunkWeight:
    @pytest.mark.unit
    def test_no_data_is_exactly_placeholder(self):
        assert _shrunk_weight(0, 0) == PLACEHOLDER_WEIGHT

    @pytest.mark.unit
    def test_thin_data_stays_close_to_placeholder(self):
        # 1 sample, 0 hits: (0 + 4) / (1 + 10) = 0.3636 — barely moves
        assert abs(_shrunk_weight(1, 0) - PLACEHOLDER_WEIGHT) < 0.05

    @pytest.mark.unit
    def test_consistent_wrongness_pulls_weight_down(self):
        # 100 samples, 0 hits: 4/110 = 0.036
        assert _shrunk_weight(100, 0) < 0.05

    @pytest.mark.unit
    def test_consistent_rightness_pulls_weight_up(self):
        # 100 samples, 100 hits: 104/110 = 0.945
        assert _shrunk_weight(100, 100) > 0.9

    @pytest.mark.unit
    def test_weight_always_in_unit_interval(self):
        for n in (0, 1, 5, 20, 1000):
            for hits in (0, n // 2, n):
                w = _shrunk_weight(n, hits)
                assert 0.0 <= w <= 1.0

    @pytest.mark.unit
    def test_shrinkage_target_is_the_placeholder(self):
        assert PRIOR_MEAN == PLACEHOLDER_WEIGHT
        assert PRIOR_STRENGTH == 10.0


class TestExternalLLMWeight:
    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_mode_off_returns_placeholder(self, monkeypatch):
        monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "off")
        w, factors = await external_llm_weight("claude-3.5-sonnet")
        assert w == PLACEHOLDER_WEIGHT
        assert factors["method"] == "placeholder_mode_off"

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_no_llm_returns_placeholder(self):
        w, factors = await external_llm_weight("")
        assert w == PLACEHOLDER_WEIGHT
        assert factors["method"] == "placeholder_no_llm"

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_calibrated_entry_capped_at_placeholder_by_default(self, monkeypatch):
        monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "auto")
        monkeypatch.delenv("ICE_LLM_WEIGHT_MAX", raising=False)
        cal._cache["computed"] = True
        cal._cache["computed_at"] = cal.time.monotonic()
        cal._cache["table"] = {
            "gpt-4o": {"n": 50, "hits": 45, "weight": 0.8182, "method": "calibrated"}
        }
        w, factors = await external_llm_weight("gpt-4o")
        assert w == PLACEHOLDER_WEIGHT
        assert factors["capped"] is True
        assert factors["uncapped_weight"] == pytest.approx(0.8182, abs=1e-3)

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_calibrated_entry_may_lower_the_weight(self, monkeypatch):
        monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "auto")
        monkeypatch.delenv("ICE_LLM_WEIGHT_MAX", raising=False)
        cal._cache["computed"] = True
        cal._cache["computed_at"] = cal.time.monotonic()
        cal._cache["table"] = {
            "weak-llm": {"n": 50, "hits": 2, "weight": 0.0667, "method": "calibrated"}
        }
        w, factors = await external_llm_weight("weak-llm")
        assert w == pytest.approx(0.0667, abs=1e-3)
        assert factors["capped"] is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_calibrated_entry_used_when_cached(self, monkeypatch):
        monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "auto")
        monkeypatch.setenv("ICE_LLM_WEIGHT_MAX", "1.0")  # explicit opt-in to raising
        cal._cache["computed"] = True
        cal._cache["computed_at"] = cal.time.monotonic()
        cal._cache["table"] = {
            "gpt-4o": {"n": 50, "hits": 45, "weight": 0.8182, "method": "calibrated"}
        }
        w, factors = await external_llm_weight("gpt-4o")
        assert w == pytest.approx(0.8182, abs=1e-3)
        assert factors["method"] == "calibrated"
        assert factors["n"] == 50

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_insufficient_samples_stay_placeholder(self, monkeypatch):
        monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "auto")
        cal._cache["computed"] = True
        cal._cache["computed_at"] = cal.time.monotonic()
        cal._cache["table"] = {
            "mistral-small": {
                "n": 3, "hits": 3, "weight": PLACEHOLDER_WEIGHT,
                "method": "placeholder_insufficient_samples",
            }
        }
        w, factors = await external_llm_weight("mistral-small")
        assert w == PLACEHOLDER_WEIGHT
        assert factors["method"] == "placeholder_insufficient_samples"
        assert factors["n"] == 3

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_unknown_llm_is_placeholder(self, monkeypatch):
        monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "auto")
        cal._cache["computed"] = True
        cal._cache["computed_at"] = cal.time.monotonic()
        cal._cache["table"] = {}
        w, factors = await external_llm_weight("never-seen-llm")
        assert w == PLACEHOLDER_WEIGHT
        assert factors["method"] == "placeholder_no_data"

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_scan_failure_is_placeholder_not_error(self, monkeypatch):
        async def boom():
            raise RuntimeError("db down")

        monkeypatch.setattr(cal, "compute_external_llm_reliability", boom)
        monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "auto")
        w, factors = await external_llm_weight("claude-3.5-sonnet")
        assert w == PLACEHOLDER_WEIGHT
        assert factors["method"] == "placeholder_scan_failed"

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_stale_cache_triggers_rescan(self, monkeypatch):
        calls = {"n": 0}

        async def fake_compute():
            calls["n"] += 1
            cal._cache["computed"] = True
            cal._cache["computed_at"] = cal.time.monotonic()
            cal._cache["table"] = {}
            return {"per_llm": {}}

        monkeypatch.setattr(cal, "compute_external_llm_reliability", fake_compute)
        monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "auto")
        monkeypatch.setenv("ICE_LLM_WEIGHT_CACHE_TTL", "0")
        await external_llm_weight("llm-a")
        await external_llm_weight("llm-a")
        assert calls["n"] == 2  # TTL 0 -> every call rescans
