"""CI-2 offline tests: perspective DPP, the referee rule, the triage
ladder, silence-as-decision. The live credentialed pass is the dogfood."""
import pytest


def _fixture_observations():
    return {
        "observations": [
            {"kind": "defect", "observation": "The ledger writes are best-effort but never surfaced",
             "why_it_matters": "silent data loss risk", "evidence_hint": "record_outcome_pg best-effort",
             "check": "outcome_ledger record_outcome_pg"},
            {"kind": "missing_capability", "observation": "Nothing prunes stale standing interests",
             "why_it_matters": "attention bias rots", "evidence_hint": "open_interests",
             "check": "knowledge open_interests"},
            {"kind": "human_decision", "observation": "Whether interests decay is a product call",
             "why_it_matters": "governance", "evidence_hint": "consolidation laws",
             "check": "form_interests"},
        ]
    }


def test_perspective_sampling_is_varied_and_interest_steered():
    from case_engine.generative_observer import (
        PERSPECTIVES, select_perspective, _similarity,
    )

    picked = {select_perspective([]) for _ in range(12)}
    assert len(picked) > 1, "DPP sampling must vary across passes"
    assert all(p in PERSPECTIVES for p in picked)
    # interest steering: an attention-themed interest must be able to pull
    # the cognitive-architecture / product perspectives into relevance
    rel_picked = select_perspective([{"topic": "attention allocation curiosity"}])
    assert rel_picked in PERSPECTIVES
    # self-similarity 1.0; distinct perspectives < 1.0
    assert _similarity(PERSPECTIVES[0], PERSPECTIVES[0]) == 1.0
    assert _similarity(PERSPECTIVES[0], PERSPECTIVES[3]) < 1.0


async def test_observer_grounds_speculates_and_triages(case_id, db_pool, monkeypatch):
    import case_engine.llm as llm_mod
    import case_engine.generative_observer as go

    async def fake_json(prompt, **kw):
        return _fixture_observations()

    monkeypatch.setattr(llm_mod, "llm_available", lambda: True)
    monkeypatch.setattr(llm_mod, "_call_llm_json", fake_json)

    class FakeClient:
        def search_code(self, q, repo, limit):
            if "outcome_ledger" in q or "record_outcome_pg" in q:
                return [{"file_path": "case_engine/outcome_ledger.py", "line_start": 88}]
            return []

    def fake_client(repo):
        return FakeClient()

    import case_engine.collaboration as collab
    monkeypatch.setattr(collab, "_safe_repo_client", fake_client)

    rep = await go.observe_generatively(case_id, repo="ICE-improved")
    assert rep["status"] == "observed"
    assert rep["grounded"] == 1, "the defect with code evidence is grounded"
    assert rep["speculative"] == 2, "unrefereeable observations stay speculative"
    assert rep["perspective"] in go.PERSPECTIVES

    from case_engine.opportunity import open_opportunities
    opps = await open_opportunities(case_id)
    gen = [o for o in opps if o["origin"].startswith("generative:")]
    assert len(gen) == 3, "one row per noticing, deduped by the store"
    kinds = {o["classification"] for o in gen}
    assert "defect" in kinds and "missing_capability" in kinds
    # human_decision born as needs_human
    human = [o for o in gen if "product call" in o["observation"]]
    assert human and human[0]["outcome"] == "needs_human", (
        "a human_decision is born needing a human, never silently open"
    )
    # speculative rows carry their discriminating test
    spec = [o for o in gen if o.get("discriminating_test")]
    assert spec, "speculative noticings carry the test that would settle them"


async def test_observer_silence_is_recorded(case_id, db_pool, monkeypatch):
    import case_engine.llm as llm_mod
    import case_engine.generative_observer as go

    async def empty_json(prompt, **kw):
        return {"observations": []}

    monkeypatch.setattr(llm_mod, "llm_available", lambda: True)
    monkeypatch.setattr(llm_mod, "_call_llm_json", empty_json)

    rep = await go.observe_generatively(case_id)
    assert rep["status"] == "silent"
    assert rep["silence"] is True
    assert rep["observations"] == 0


async def test_observer_unavailable_without_llm(case_id, db_pool, monkeypatch):
    import case_engine.llm as llm_mod
    import case_engine.generative_observer as go

    monkeypatch.setattr(llm_mod, "llm_available", lambda: False)
    rep = await go.observe_generatively(case_id)
    assert rep["status"] == "unavailable"


def test_budget_cap_and_ladder_validation(case_id, db_pool, monkeypatch):
    import case_engine.llm as llm_mod
    import case_engine.generative_observer as go

    async def fat_json(prompt, **kw):
        return {"observations": [
            {"kind": "bogus_kind", "observation": f"padding observation {i}",
             "why": "volume", "evidence_hint": "x", "check": "x"}
            for i in range(9)
        ]}

    monkeypatch.setattr(llm_mod, "llm_available", lambda: True)
    monkeypatch.setattr(llm_mod, "_call_llm_json", fat_json)

    import asyncio

    rep = asyncio.get_event_loop().run_until_complete(
        go.observe_generatively(case_id, max_observations=5)
    )
    assert rep["observations"] == 5, "the cap is enforced, volume never rewarded"
    assert all(
        d["kind"] in go._LADDER for d in rep["details"]["speculative"]
    ), "unknown kinds collapse onto the ladder, never invent new ones"
