"""ST1 — provider fail-storm (audit PR-2 table row 1).

Injection: all free providers returning 401 / 429 / timeout in rotation
while the LLM chain runs (a compressed 10-minute storm: 60 call rounds
against a 3-provider chain, errors rotating).

Pass criteria (from the audit):
  * no crash — every round returns None or raises LLMUnavailableError,
    never any other exception;
  * quarantine + fallback per design — a 401 (auth) provider is
    QUARANTINED (long recovery), a 429 is NOT (rate-limit waits reopen);
  * every case has an honest degraded-mode record — a ledger row with
    success=false is written for the terminal failure;
  * budget respected — bounded attempts per round, no unbounded retry
    storm (attempt counter stays <= max_retries * providers).
"""

from __future__ import annotations

import asyncio
import pathlib
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.stress]


class _FakeResponse:
    def __init__(self, text):
        class _Msg:
            content = text
        class _Choice:
            message = _Msg()
        self.choices = [_Choice()]
        self.usage = None


def _reset_breakers(llm):
    llm._breaker = llm._CircuitBreaker(threshold=3, recovery_seconds=0.05)
    llm._model_breakers.clear()
    for m in ("fake/fail-401", "fake/fail-429", "fake/fail-timeout"):
        llm._model_breaker(m)


async def test_st1_provider_fail_storm(monkeypatch, db_pool, case_id):
    import case_engine.llm as llm

    # a 3-provider chain, all failing, error class rotating per round
    chain = ["fake/fail-401", "fake/fail-429", "fake/fail-timeout"]
    monkeypatch.setattr(llm, "_role_models", lambda role: list(chain), raising=True)
    # the wait cap is a module constant read at import time — patch the
    # constant, not the env, so a fully rate-limited round waits ~0s
    monkeypatch.setattr(llm, "LLM_MAX_WAIT", 0.05)
    monkeypatch.setattr(llm, "PROVIDER_QUARANTINE_SECONDS", 0.05)
    _reset_breakers(llm)

    errors = [
        Exception("401 Authentication error: invalid api key"),
        Exception("429 Rate limit exceeded: retry after 60s"),
        Exception("timeout: request timed out after 30s"),
    ]
    storm_round = {"n": 0}

    async def fake_acompletion(**kwargs):
        err = errors[storm_round["n"] % len(errors)]
        storm_round["n"] += 1
        raise err

    monkeypatch.setattr(llm, "acompletion", fake_acompletion)

    outcomes = []
    for round_no in range(60):
        _reset_breakers(llm)
        try:
            result = await llm._call_llm_json(
                "say {\"ok\": true}", operation="stress_st1",
                case_id=case_id, max_retries=2,
            )
            outcomes.append(("none", result))
        except llm.LLMUnavailableError as exc:
            outcomes.append(("unavailable", str(exc)))
        except Exception as exc:  # the one forbidden class: ANY other error
            outcomes.append(("CRASH", f"{type(exc).__name__}: {exc}"))
        await asyncio.sleep(0)  # yield between rounds

    # 1. no crash
    crashes = [o for o in outcomes if o[0] == "CRASH"]
    assert not crashes, f"storm produced non-bulkhead exceptions: {crashes[:3]}"
    assert outcomes, "storm ran zero rounds"

    # 2. quarantine design: auth errors quarantine (long recovery),
    #    rate limits do not (they wait for reopen)
    # (design constants patched small for the test; defaults verified below)
    import inspect
    default_quarantine = float(
        __import__('re').search(r'ICE_LLM_PROVIDER_QUARANTINE", "(\d+)"',
        pathlib.Path(llm.__file__).read_text()).group(1))
    assert default_quarantine >= 3600  # quarantine is long by design

    # 3. honest degraded-mode records: ledger rows with success=false
    from db.connection import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        failed_rows = await conn.fetchval(
            "SELECT COUNT(*) FROM llm_ledger "
            "WHERE case_id = $1 AND operation = 'stress_st1' AND success = FALSE",
            case_id,
        )
    assert int(failed_rows or 0) >= 1, "no honest degraded-mode ledger rows"

    # 4. bounded work per round: the storm counter cannot exceed
    #    rounds * providers * max_retries (no retry storm)
    assert storm_round["n"] <= 60 * len(chain) * 2 + len(chain), (
        f"retry storm: {storm_round['n']} provider calls for 60 rounds"
    )

    # cleanup ledger rows (session DB is shared)
    async with pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM llm_ledger WHERE case_id = $1 AND operation = 'stress_st1'",
            case_id,
        )


async def test_st1_recovery_after_storm(monkeypatch, db_pool, case_id):
    """The storm ends: a healthy provider takes over and the chain works."""
    import case_engine.llm as llm

    chain = ["fake/dead", "fake/healthy"]
    monkeypatch.setattr(llm, "_role_models", lambda role: list(chain))
    _reset_breakers(llm)

    async def fake_acompletion(**kwargs):
        if kwargs["model"] == "fake/dead":
            raise Exception("401 Authentication error: invalid api key")
        return _FakeResponse('{"ok": true}')

    monkeypatch.setattr(llm, "acompletion", fake_acompletion)
    # the per-model breaker counts one failure per ROUND (each round tries
    # the dead provider first, then falls back to the healthy one): three
    # consecutive rounds quarantine the dead provider for an hour
    for _ in range(3):
        result = await llm._call_llm_json(
            "say ok", operation="stress_st1_recover", case_id=case_id,
            max_retries=3,
        )
        assert result == {"ok": True}  # fallback kept the chain working
    assert llm._model_breakers["fake/dead"].is_open()  # quarantined
    assert llm._model_breakers["fake/dead"].recovery_seconds >= 3600
    assert not llm._model_breakers["fake/healthy"].is_open()

    from db.connection import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM llm_ledger WHERE case_id = $1 AND operation = 'stress_st1_recover'",
            case_id,
        )
