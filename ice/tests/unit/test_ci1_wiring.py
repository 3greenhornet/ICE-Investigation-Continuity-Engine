"""CI-1B/C wiring tests: interest read-paths, the two new KS, the
diagnose inputs, the socratic angle (fake LLM), map closure."""
import pytest


# ---------------------------------------------------------------------------
# CI-1B: interest read-paths
# ---------------------------------------------------------------------------

def test_rank_boost_for_standing_interests():
    from case_engine.knowledge import rank_cards_for_need

    plain = {
        "title": "notes on attention", "content": "attention notes",
        "topic": "attention", "kind": "insight",
        "updated_at": "2026-12-09T00:00:00+00:00", "provenance": {},
        "seen_count": 1,
    }
    interest = {
        "title": "Interest: attention allocation", "content": "standing topic",
        "topic": "attention allocation", "kind": "interest",
        "updated_at": "2026-12-09T00:00:00+00:00", "provenance": {},
        "seen_count": 1,
    }
    ranked = rank_cards_for_need("attention allocation", [plain, interest], limit=2)
    assert ranked[0]["kind"] == "interest", "same-topic interest must outrank a plain card"


async def test_briefing_carries_standing_interests(case_id, db_pool):
    from case_engine.knowledge import record_card
    from case_engine.collaboration import build_case_briefing

    await record_card(
        kind="interest", title="Interest: test interest theme",
        content="standing topic", topic="test interest theme",
        source="test", extractor_version="t", case_id=None,
    )
    b = await build_case_briefing(case_id)
    assert any("test interest theme" in (i.get("topic") or "")
               for i in b.get("standing_interests") or []), (
        "the briefing must show the system's standing cares"
    )


async def test_drives_curiosity_multiplier_bounded(case_id, db_pool):
    from case_engine.knowledge import record_card, open_interests
    from case_engine.drives import compute_case_drives

    base = await compute_case_drives(case_id)
    assert base["curiosity"] >= 0
    for i in range(4):
        await record_card(
            kind="interest", title=f"Interest: multiplier probe {i}",
            content="standing topic", topic=f"multiplier probe {i}",
            source="test", extractor_version="t", case_id=None,
        )
    boosted = await compute_case_drives(case_id)
    n = len(await open_interests(limit=8))
    if base["curiosity"] > 0 and n:
        assert boosted["curiosity"] > base["curiosity"]
        assert boosted["curiosity"] <= base["curiosity"] * 1.4 + 1e-9, (
            "the interest multiplier is bounded at 1.4x"
        )


# ---------------------------------------------------------------------------
# CI-1C: the two new knowledge sources
# ---------------------------------------------------------------------------

async def test_consolidate_ks_is_idempotent(case_id, db_pool):
    from case_engine.autopilot import _ks_consolidate
    from case_engine.knowledge import record_card

    for i in range(3):
        await record_card(
            kind="insight", title=f"pattern seed {i}",
            content=f"similar insight {i} about attention allocation",
            topic="attention", source="test", extractor_version="t",
            case_id=case_id,
        )
    Snap = type("Snap", (), {"case_id": case_id, "event_seq": 10})
    mem: dict = {}
    first = await _ks_consolidate(Snap(), mem)
    assert mem["consolidated_at_seq"] == 10
    assert set(first) >= {"patterns", "interests", "lessons"}
    mem2: dict = {}
    second = await _ks_consolidate(Snap(), mem2)
    assert second["patterns"] <= first["patterns"], (
        "re-running the laws is a dedup no-op, never duplicates"
    )


async def test_verify_integrity_records_tamper_as_opportunity(case_id, db_pool):
    from case_engine.autopilot import _ks_verify_integrity
    from case_engine.opportunity import open_opportunities
    from db.connection import get_pool

    Snap = type("Snap", (), {"case_id": case_id, "event_seq": 5})
    ok = await _ks_verify_integrity(Snap(), {})
    assert ok["valid"] is True

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE case_events SET hash = 'tampered' WHERE ctid IN ("
            "SELECT ctid FROM case_events WHERE case_id = $1 AND hash IS NOT NULL LIMIT 1)",
            case_id,
        )
    broken = await _ks_verify_integrity(Snap(), {})
    assert broken["valid"] is False
    opps = await open_opportunities(case_id)
    assert any(o["origin"] == "verify_event_chain" and o["classification"] == "defect"
               for o in opps), "a broken chain must land as a defect noticing"


async def test_diagnose_records_localization_as_opportunity(case_id, db_pool):
    from case_engine.autopilot import _ks_diagnose
    from case_engine.opportunity import open_opportunities

    Snap = type("Snap", (), {"case_id": case_id, "event_seq": 5})
    out = await _ks_diagnose(Snap(), {})
    assert "first_failure" in out
    opps = await open_opportunities(case_id)
    if out["first_failure"]:
        assert any(o["origin"] == "diagnose:trajectory" for o in opps), (
            "a localization re-enters the loop as a noticing"
        )


# ---------------------------------------------------------------------------
# CI-1C: the socratic angle (fake LLM; the live path is CI-2's dogfood)
# ---------------------------------------------------------------------------

async def test_socratic_angle_grounds_and_speculates(case_id, db_pool, monkeypatch):
    import case_engine.self_exam as se

    fixture = {
        "doubts": [
            {"aspect": "workspace->drives", "doubt": "The workspace never sees observer candidates",
             "why_it_matters": "attention starves", "check": "workspace collect_workspace_candidates"},
            {"aspect": "ledger", "doubt": "Learners keep private state",
             "why_it_matters": "one-signal violated", "check": "self_exam ledger_bandit_stats"},
        ]
    }
    async def fake_json(prompt, **kw):
        return fixture
    monkeypatch.setattr(se, "_available_angles", lambda: se.ANGLES + ("socratic_guide",))
    import case_engine.llm as llm_mod
    monkeypatch.setattr(llm_mod, "llm_available", lambda: True)
    monkeypatch.setattr(llm_mod, "_call_llm_json", fake_json)

    # no repo client -> everything stays speculative with its test
    out = await se.run_self_examination(case_id, angle="socratic_guide")
    assert out["status"] == "socratic_guide"
    assert out["referee"] == "llm_critic+repointel_code"
    assert len(out["doubts"]["speculative"]) == 2
    assert all(d.get("discriminating_test") for d in out["doubts"]["speculative"])

    from case_engine.opportunity import open_opportunities
    opps = await open_opportunities(case_id)
    assert any(o["origin"] == "self_exam:socratic" and o["classification"] == "risk"
               for o in opps), "speculative doubts land with their discriminating test"


# ---------------------------------------------------------------------------
# CI-3: the feed consumer (fake client; the f2f contract test covers the
# transport itself)
# ---------------------------------------------------------------------------

async def test_consume_feed_persists_cursor(case_id, db_pool, monkeypatch):
    import case_engine.collaboration as collab
    import case_engine.autopilot as ap

    calls = {"since": []}

    class FakeFeedClient:
        def get_events_since(self, since=0, limit=100):
            calls["since"].append(since)
            if since == 0:
                return {"events": [
                    {"event_type": "IndexCompleted", "seq": 3, "repo_id": "r1"},
                    {"event_type": "FindingDetected", "seq": 4, "repo_id": "r1",
                     "severity": "CRITICAL"},
                ], "next_cursor": 4}
            return {"events": [], "next_cursor": 4}

    def fake_client(repo):
        return FakeFeedClient()

    monkeypatch.setattr(collab, "_safe_repo_client", fake_client)
    Snap = type("Snap", (), {"case_id": case_id, "event_seq": 30, "repo": "r1"})
    mem: dict = {}
    out = await ap._ks_consume_feed(Snap(), mem)
    assert out["status"] == "consumed"
    assert out["events"] == 2
    assert out["admitted"] == 2
    assert mem["repointel_feed_cursor"] == 4

    # second call: cursor persisted, nothing new, no duplicate rows
    out2 = await ap._ks_consume_feed(Snap(), mem)
    assert out2["events"] == 0
    from case_engine.opportunity import open_opportunities
    feed_opps = [o for o in await open_opportunities(case_id)
                  if o["origin"].startswith("repointel_feed:")]
    assert len(feed_opps) == 2, "replayed events are deduped, never re-recorded"
