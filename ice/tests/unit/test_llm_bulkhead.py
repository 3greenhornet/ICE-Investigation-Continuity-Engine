"""Per-provider circuit breakers (report card 2026-12-02): one dead or flaky provider must not take
ICE's whole LLM chain down."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from case_engine import llm
from case_engine.exceptions import LLMUnavailableError

pytestmark = pytest.mark.unit

CHAIN = ["groq/x", "mistral/y", "openrouter/z"]


def _resp(text: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))], usage=None)


@pytest.fixture
def fake(monkeypatch):
    calls: list[str] = []
    behaviour = {"groq/x": "badjson", "mistral/y": "billing", "openrouter/z": "ok"}

    async def acompletion(**kw):
        m = kw["model"]
        calls.append(m)
        b = behaviour[m]
        if b == "billing":
            raise RuntimeError("APIError: You need a subscription to access this API. billing_no_api_budget")
        if b == "ratelimit":
            raise RuntimeError("RateLimitError: Rate limit reached in organization org_01k403 tokens 7401")
        return _resp("not json at all" if b == "badjson" else '{"ok": true}')

    async def no_ledger(**kw):
        return None

    monkeypatch.setattr(llm, "acompletion", acompletion)
    monkeypatch.setattr(llm, "record_llm_call", no_ledger)
    monkeypatch.setattr(llm, "ACTIVE_FALLBACK_MODELS", list(CHAIN))
    monkeypatch.setattr(llm, "_role_models", lambda role: None)
    monkeypatch.setattr(llm, "_breaker", llm._CircuitBreaker())
    monkeypatch.setattr(llm, "_model_breakers", {})
    return SimpleNamespace(calls=calls, behaviour=behaviour)


async def test_dead_provider_is_quarantined_and_healthy_one_still_answers(fake):
    assert await llm._call_llm_json("q") == {"ok": True}
    assert llm.provider_status()["mistral/y"] == "paused"
    assert not llm._breaker.is_open()
    fake.calls.clear()
    assert await llm._call_llm_json("q") == {"ok": True}
    assert "mistral/y" not in fake.calls                  # not called again while quarantined
    assert llm._model_breakers["mistral/y"].recovery_seconds == llm.PROVIDER_QUARANTINE_SECONDS


async def test_many_calls_with_flaky_providers_never_open_the_global_breaker(fake):
    for _ in range(10):
        assert await llm._call_llm_json("q") == {"ok": True}
    assert not llm._breaker.is_open()


async def test_transient_errors_pause_briefly_not_for_an_hour(fake):
    fake.behaviour["groq/x"] = "ratelimit"
    for _ in range(3):
        await llm._call_llm_json("q")
    br = llm._model_breakers["groq/x"]
    assert br.is_open() and br.recovery_seconds == 60.0


async def test_unavailable_only_when_every_provider_is_paused(fake):
    for m in CHAIN:
        fake.behaviour[m] = "billing"
    assert await llm._call_llm_json("q") is None          # this call tried all three and failed
    with pytest.raises(LLMUnavailableError):
        await llm._call_llm_json("q")                      # now all are quarantined


async def test_text_path_uses_the_same_bulkheads(fake):
    fake.behaviour["groq/x"] = "billing"
    assert await llm._call_llm_text("q") == '{"ok": true}'      # groq and mistral dead, openrouter answers
    assert llm.provider_status() == {"groq/x": "paused", "mistral/y": "paused", "openrouter/z": "ok"}


async def test_rate_limited_chain_waits_for_capacity_instead_of_degrading(fake, monkeypatch):
    """Slower and right beats fast and degraded: wait for the hinted reset, then answer."""
    hits = {"n": 0}

    async def acompletion(**kw):
        hits["n"] += 1
        if hits["n"] <= 3:            # every provider rate-limited on the first pass
            raise RuntimeError("RateLimitError: Rate limit reached. Please try again in 0.2s.")
        return _resp('{"ok": true}')

    monkeypatch.setattr(llm, "acompletion", acompletion)
    assert await llm._call_llm_json("q") == {"ok": True}
    assert not llm._breaker.is_open()


async def test_does_not_wait_longer_than_the_cap(fake, monkeypatch):
    monkeypatch.setattr(llm, "LLM_MAX_WAIT", 0.5)

    async def acompletion(**kw):
        raise RuntimeError("RateLimitError: Rate limit reached. Please try again in 50s.")

    monkeypatch.setattr(llm, "acompletion", acompletion)
    assert await llm._call_llm_json("q") is None
    with pytest.raises(LLMUnavailableError):
        await llm._call_llm_json("q")


async def test_json_validation_error_never_quarantines_provider(fake, monkeypatch):
    """Groq BadRequestError quoting failed_generation ('does not exist') must not trigger 1h quarantine."""

    class FakeBadRequest(RuntimeError):
        status_code = 400

    async def acompletion(**kw):
        if kw["model"] == "groq/x":
            raise FakeBadRequest(
                'GroqException - {"error":{"message":"Failed to generate JSON.","failed_generation":"does not exist"}}'
            )
        return _resp('{"ok": true}')

    monkeypatch.setattr(llm, "acompletion", acompletion)
    assert await llm._call_llm_json("q") == {"ok": True}
    br = llm._model_breakers["groq/x"]
    assert not br.is_open()
    assert br.recovery_seconds != llm.PROVIDER_QUARANTINE_SECONDS
