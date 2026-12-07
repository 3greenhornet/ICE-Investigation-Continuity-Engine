"""The API's event loop must stay responsive while the autopilot routes SEARCH actions.

Found live on 2026-12-07: GET /api/v1/health (a constant response) took 0.4-1.9 s and once
timed out at 60 s while the autopilot ran, because the semantic SEARCH router embedded text
with the local model on the event loop (and waited there for the model to finish loading).
"""
import asyncio
import time
from datetime import datetime, timezone

import pytest

pytestmark = pytest.mark.unit


def _action(target, kind="SEARCH"):
    from case_engine.schemas import Action

    return Action(action_id="act_1", case_id="case_x", action_type=kind, target=target,
                  result_payload={}, created_at=datetime.now(timezone.utc))


async def _max_tick_gap(stop: asyncio.Event) -> float:
    gap, last = 0.0, time.perf_counter()
    while not stop.is_set():
        await asyncio.sleep(0.02)
        now = time.perf_counter()
        gap, last = max(gap, now - last), now
    return gap


async def test_search_routing_does_not_block_the_loop(monkeypatch):
    import case_engine.action as act

    def slow_scope(target, params=None):
        time.sleep(0.5)  # stands in for a local-model embed or a model load
        return "web"

    monkeypatch.setattr(act, "search_scope", slow_scope)
    stop = asyncio.Event()
    ticker = asyncio.create_task(_max_tick_gap(stop))
    await asyncio.sleep(0.05)  # let the ticker start, or a blocking call would go unmeasured
    scope = await act._search_scope_off_loop(_action("best rerankers for CPU"))
    stop.set()
    gap = await ticker
    assert scope == "web"
    assert gap < 0.3, f"event loop was blocked for {gap:.2f}s"


async def test_routing_skipped_for_urls_and_other_types(monkeypatch):
    import case_engine.action as act

    def boom(*a, **k):
        raise AssertionError("search_scope must not run")

    monkeypatch.setattr(act, "search_scope", boom)
    assert await act._search_scope_off_loop(_action("https://example.com/x")) is None
    assert await act._search_scope_off_loop(_action("anything", kind="COMPARE")) is None


def test_precomputed_scope_is_used_without_routing(monkeypatch):
    import case_engine.action as act

    def boom(*a, **k):
        raise AssertionError("search_scope must not run when scope is given")

    monkeypatch.setattr(act, "search_scope", boom)
    assert isinstance(act.default_executor_for(_action("who calls login"), scope="code"), act.RepoIntelExecutor)
    assert isinstance(act.default_executor_for(_action("best BM25 libraries"), scope="web"), act.WebSearchExecutor)
