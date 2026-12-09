"""CI-PG offline tests: the persistent cognitive runtime — pressure from
the project's own condition, routing-as-reasoning, adaptive cadence, and
the hold decision. No LLM, no RepoIntel server."""
from datetime import datetime, timezone

import pytest


async def test_pressure_reads_project_condition(case_id, db_pool):
    from case_engine.cognitive_runtime import compute_cognitive_pressure
    from case_engine.opportunity import record_opportunity

    # empty-ish state: composite low, unknown-atlas counted as half a reason
    p0 = await compute_cognitive_pressure(case_id)
    assert 0.0 <= p0["composite"] <= 1.0
    assert p0["sources"]["stale_model"] == 0.5  # never observed yet

    # aging questions + risk backlog move the needle
    for i in range(3):
        await record_opportunity(
            case_id, f"pressure probe question {i} zzq", origin="pg:test",
            classification="risk", significance=0.5)
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE epistemic_opportunities SET created_at = now() - interval '10 days' "
            "WHERE case_id=$1", case_id)
    p1 = await compute_cognitive_pressure(case_id)
    assert p1["sources"]["question_aging"] == 1.0   # 10d > 7d cap
    assert p1["sources"]["risk_backlog"] >= 0.6
    assert p1["composite"] > p0["composite"]


def test_route_pressure_dominant_source_decides():
    from case_engine.cognitive_runtime import route_pressure

    kind, reason = route_pressure({"sources": {
        "question_aging": 0.9, "contradiction_backlog": 0.1,
        "neglected_goals": 0.0, "stale_model": 0.0,
        "feed_backlog": 0.0, "risk_backlog": 0.2}, "composite": 0.6})
    assert kind == "adjudicate"
    assert "question_aging=0.90" in reason

    kind2, _ = route_pressure({"sources": {
        "question_aging": 0.0, "contradiction_backlog": 0.0,
        "neglected_goals": 0.8, "stale_model": 0.0,
        "feed_backlog": 0.0, "risk_backlog": 0.0}, "composite": 0.5})
    assert kind2 == "goal_maturity"

    kind3, reason3 = route_pressure({"sources": {
        "question_aging": 0.0, "contradiction_backlog": 0.0,
        "neglected_goals": 0.0, "stale_model": 0.0,
        "feed_backlog": 0.0, "risk_backlog": 0.0}, "composite": 0.0})
    assert kind3 == "problemogenesis"   # all-zero defaults to generation
    assert "default to generation" in reason3


async def test_tick_holds_below_floor_and_backs_off(case_id, db_pool):
    from case_engine.cognitive_runtime import (
        CADENCE_DEFAULT_SECONDS, load_state, tick,
    )

    # a quiet case with no questions, no goals: pressure low -> hold
    rep = await tick(case_id, floor=0.99)
    assert rep["decision"] == "hold"
    assert "floor" in rep["reason"]
    assert rep["interval_seconds"] > CADENCE_DEFAULT_SECONDS  # backoff applied
    state = await load_state(case_id)
    assert state["last_decision"] == "hold"
    assert state["silence_streak"] >= 1


async def test_tick_routes_and_acts_on_pressure(case_id, db_pool):
    from case_engine.cognitive_runtime import tick
    from case_engine.opportunity import record_opportunity

    for i in range(2):
        await record_opportunity(case_id, f"tick probe {i} zzt",
                                 origin="pg:test", classification="risk")
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE epistemic_opportunities SET created_at = now() - interval '20 days' "
            "WHERE case_id=$1", case_id)

    rep = await tick(case_id, force=True)
    assert rep["decision"] in ("adjudicate", "problemogenesis")
    assert rep["result"].get("status") not in ("error", "no_actor")
    # activity snapped the cadence forward or kept it honest
    assert rep["interval_seconds"] >= 60


async def test_state_persists_across_ticks(case_id, db_pool):
    from case_engine.cognitive_runtime import load_state, tick

    await tick(case_id, force=True)
    s1 = await load_state(case_id)
    assert "last_tick_at" in s1 and "interval_seconds" in s1
    await tick(case_id, force=True)
    s2 = await load_state(case_id)
    assert s2["last_tick_at"] >= s1["last_tick_at"]


async def test_watch_loop_requires_opt_in():
    import asyncio

    from case_engine.cognitive_runtime import watch

    with pytest.raises(SystemExit) as ei:
        await watch("c-none", iterations=1)
    assert ei.value.code == 2  # disarmed without ICE_RUNTIME=1 — honest refusal


async def test_tick_surfaces_llm_cost_delta(case_id, db_pool, monkeypatch):
    """A thought that used the LLM must report what it spent — the
    operational-intelligence row made mechanical."""
    import case_engine.llm as llm_mod
    from case_engine.cognitive_runtime import tick

    state = {"n": 0}

    async def _fake_usage(case_id=None):
        state["n"] += 1
        # snapshot 1 (before): 3 calls; snapshot 2 (after): 5 calls
        n = 3 if state["n"] == 1 else 5
        return {"total_calls": n, "total_tokens_in": n * 900,
                "total_tokens_out": n * 120, "by_operation": {},
                "by_role": {}}

    monkeypatch.setattr(llm_mod, "get_llm_usage", _fake_usage)
    rep = await tick(case_id, force=True)
    assert rep["result"].get("llm_cost") == {
        "calls": 2, "tokens_in": 1800, "tokens_out": 240}

    # and zero-spend ticks do not claim a cost at all
    async def _fake_zero(case_id=None):
        return {"total_calls": 7, "total_tokens_in": 100,
                "total_tokens_out": 50, "by_operation": {}, "by_role": {}}

    monkeypatch.setattr(llm_mod, "get_llm_usage", _fake_zero)
    rep2 = await tick(case_id, force=True)
    assert "llm_cost" not in rep2["result"]
