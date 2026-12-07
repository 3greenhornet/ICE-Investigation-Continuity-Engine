"""Unit tests for auto-case_id, evidence coalescing, commonsense probe, and git-gated maturity."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_resolve_case_id_from_repo_path():
    from case_engine import case as case_mod

    fake_rc = MagicMock()
    fake_rc.is_available = True
    fake_rc.list_repositories.return_value = [
        {"name": "ICE-improved", "root_path": "C:/repo/ICE-improved"},
    ]

    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"case_id": "case_ice_1"})
    acq = MagicMock()
    acq.__aenter__ = AsyncMock(return_value=conn)
    acq.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value = acq

    with patch("case_engine.repointel_client.RepoIntelClient", return_value=fake_rc), \
         patch.object(case_mod, "get_pool", new=AsyncMock(return_value=pool)):
        cid = await case_mod.resolve_case_id(related_files=["C:/repo/ICE-improved/ice/goals.py"])

    assert cid == "case_ice_1"


def _fake_pool(conn):
    acq = MagicMock()
    acq.__aenter__ = AsyncMock(return_value=conn)
    acq.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value = acq
    return pool


@pytest.mark.asyncio
async def test_resolve_case_id_known_repo_without_case_never_falls_back(monkeypatch):
    """Evidence about repo X must not land in the default (another project's) case."""
    from case_engine import case as case_mod

    monkeypatch.setenv("ICE_DEFAULT_CASE_ID", "case_ice_default")
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value=None)
    with patch.object(case_mod, "get_pool", new=AsyncMock(return_value=_fake_pool(conn))):
        with pytest.raises(ValueError, match="dhriti"):
            await case_mod.resolve_case_id(repo="dhriti")


@pytest.mark.asyncio
async def test_resolve_case_id_longest_root_wins_and_ignores_cwd(monkeypatch):
    from case_engine import case as case_mod

    monkeypatch.delenv("ICE_DEFAULT_CASE_ID", raising=False)
    fake_rc = MagicMock()
    fake_rc.is_available = True
    fake_rc.list_repositories.return_value = [
        {"name": "outer", "root_path": "C:/w"},
        {"name": "inner", "root_path": "C:/w/inner"},
    ]
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(side_effect=lambda q, title: {"case_id": f"case_for_{title}"})
    conn.fetch = AsyncMock(return_value=[{"case_id": "case_a", "title": "RepoIntel: only"}])
    with patch("case_engine.repointel_client.RepoIntelClient", return_value=fake_rc), \
         patch.object(case_mod, "get_pool", new=AsyncMock(return_value=_fake_pool(conn))):
        cid = await case_mod.resolve_case_id(related_files=["C:\\w\\inner\\x.py"])
        assert cid == "case_for_RepoIntel: inner"
        # No hints at all: the single open case is NOT guessed; the error lists it.
        with pytest.raises(ValueError, match="case_a"):
            await case_mod.resolve_case_id()


@pytest.mark.asyncio
async def test_ingest_evidence_coalesces_exact_duplicate():
    from case_engine import evidence as ev_mod

    conn = AsyncMock()
    conn.fetchrow = AsyncMock(side_effect=[
        {"case_id": "case_1", "lineage_id": "src_1", "source_type": "TOOL",
         "authority_score": 0.8, "directness_score": 0.8, "freshness_score": 0.8},
        {"evidence_id": "ev_existing", "metadata": {"seen_count": 1}},
    ])
    conn.execute = AsyncMock()
    acq = MagicMock()
    acq.__aenter__ = AsyncMock(return_value=conn)
    acq.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value = acq

    fake_ev = SimpleNamespace(evidence_id="ev_existing", metadata={"seen_count": 2})
    with patch.object(ev_mod, "get_pool", new=AsyncMock(return_value=pool)), \
         patch.object(ev_mod, "embed", new=AsyncMock(return_value=None)), \
         patch.object(ev_mod, "_emit_event", new=AsyncMock()) as emit_mock, \
         patch.object(ev_mod, "get_evidence", new=AsyncMock(return_value=fake_ev)):
        out = await ev_mod.ingest_evidence("case_1", "Duplicate log line", "src_1", coalesce=True)

    assert out.evidence_id == "ev_existing"
    assert out.metadata["seen_count"] == 2
    emit_mock.assert_awaited_once()
    assert emit_mock.call_args.args[1] == "evidence_coalesced"


@pytest.mark.asyncio
async def test_commonsense_workflow_probe_creates_unique_open_questions():
    from case_engine import collaboration as col_mod

    fake_case = SimpleNamespace(case_id="case_1", title="RepoIntel: ICE-improved", objective="Improve ICE")
    created = []

    async def fake_create_goal(**kwargs):
        created.append(kwargs)
        return {"goal_id": f"g_{len(created)}", **kwargs}

    llm_out = {
        "questions": [
            {"question": "What happens if ingest_evidence is called twice with identical content?",
             "rationale": "Avoid duplicate evidence rows"},
            {"question": "Existing goal", "rationale": "Should be deduped"},
        ]
    }
    with patch("case_engine.case.get_case", new=AsyncMock(return_value=fake_case)), \
         patch("case_engine.goals.list_goals", new=AsyncMock(return_value=[{"statement": "Existing goal", "kind": "goal", "priority": 1}])), \
         patch("case_engine.goals.create_goal", side_effect=fake_create_goal), \
         patch.object(col_mod, "_safe_repo_client", return_value=None), \
         patch("case_engine.llm._call_llm_json", new=AsyncMock(return_value=llm_out)):
        res = await col_mod.commonsense_workflow_probe("case_1", max_questions=2)

    assert res["count"] == 1
    assert created[0]["kind"] == "open_question"
    assert created[0]["origin"] == "ice_proposal"


def test_autopilot_has_commonsense_probe_and_index_gated_maturity():
    from case_engine import autopilot as ap

    names = [ks.name for ks in ap.KNOWLEDGE_SOURCES]
    assert "commonsense_probe" in names
    snap = ap.Snapshot(
        case_id="c1", title="RepoIntel: ICE-improved", case_type="research", status="open",
        repo="ICE-improved", evidence=3, evidence_unextracted=0,
        claims=5, claims_after_cursor=0, hypotheses=1, contradictions_active=0, gaps_open=0,
        predictions_open=0, actions_approved=0, goals=4, goals_vague=0,
        goals_unchecked_24h=2, maturity_sum=0, causal_edges=0,
        event_seq=10, last_event_at=datetime.now(timezone.utc),
    )
    maturity_ks = next(ks for ks in ap.KNOWLEDGE_SOURCES if ks.name == "check_goal_maturity")
    with patch.object(ap, "_repo_indexed_at", return_value="2026-12-04T00:00:00Z"):
        assert maturity_ks.trigger(snap, {"maturity_at_index": "2026-12-04T00:00:00Z"}) is None
        assert maturity_ks.trigger(snap, {"maturity_at_index": "2026-12-03T00:00:00Z"}) is not None


@pytest.mark.asyncio
async def test_commonsense_probe_skips_already_handled_and_trims_cleanly():
    from case_engine import collaboration as col_mod

    trimmed = col_mod._clean_trim("First sentence. Second sentence is much longer than limit", 24)
    assert trimmed == "First sentence."

    fake_case = SimpleNamespace(case_id="case_1", title="RepoIntel: ICE-improved", objective="Improve ICE")
    fake_rc = MagicMock()
    fake_rc.find_findings = AsyncMock(return_value=[])
    fake_rc.list_gaps = AsyncMock(return_value=[])
    fake_rc.search_code = MagicMock(return_value=[
        {"file_path": "ice/case_engine/evidence.py", "line_start": 450, "snippet": "if coalesce: ..."}
    ])

    created = []

    async def fake_create_goal(**kwargs):
        created.append(kwargs)
        return {"goal_id": "g_1", **kwargs}

    llm_side_effect = [
        {"questions": [{"question": "Does ingest_evidence coalesce duplicates?", "rationale": "Avoid dupes"}]},
        {"status": "already_handled", "citation": "evidence.py:450", "note": "Coalescing is already implemented."},
    ]
    with patch("case_engine.case.get_case", new=AsyncMock(return_value=fake_case)), \
         patch("case_engine.goals.list_goals", new=AsyncMock(return_value=[])), \
         patch("case_engine.goals.create_goal", side_effect=fake_create_goal), \
         patch.object(col_mod, "_safe_repo_client", return_value=fake_rc), \
         patch("case_engine.llm._call_llm_json", new=AsyncMock(side_effect=llm_side_effect)):
        res = await col_mod.commonsense_workflow_probe("case_1", max_questions=2)

    assert res["count"] == 0
    assert res["skipped_already_handled"] == 1
    assert created == []


def test_autopilot_skips_dead_zero_reward_mechanism():
    from case_engine import autopilot as ap

    snap = ap.Snapshot(
        case_id="c1", title="RepoIntel: ICE-improved", case_type="research", status="open",
        repo="ICE-improved", evidence=3, evidence_unextracted=0,
        claims=5, claims_after_cursor=0, hypotheses=1, contradictions_active=1, gaps_open=0,
        predictions_open=0, actions_approved=0, goals=4, goals_vague=0,
        goals_unchecked_24h=0, maturity_sum=0, causal_edges=0,
        event_seq=10, last_event_at=datetime.now(timezone.utc),
    )
    dead_state = {"cases": {"c1": {}}, "stats": {"diagnose|research": [1.0, 33.0]}}
    cands = ap._candidates([snap], dead_state, autonomy=3, llm_left=50)
    assert all(c["ks"].name != "diagnose" for c in cands)
    focused = ap._candidates([snap], dead_state, autonomy=3, llm_left=50, focus="diagnose")
    assert any(c["ks"].name == "diagnose" for c in focused)


@pytest.mark.asyncio
async def test_self_exam_recalls_knowledge_cards_before_doubt():
    from case_engine import self_exam as se

    with patch("case_engine.knowledge.recall_for_need", new=AsyncMock(return_value=[{"title": "prior card"}])) as rec_mock, \
         patch.object(se, "_check_external_referee", new=AsyncMock(return_value={"confirmed": False, "referee": "ok"})), \
         patch.object(se, "_update_bandit"):
        out = await se.run_self_examination("case_1", repo="ICE-improved", angle="code_reality")

    assert out["status"] == "checked_clean"
    rec_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_archive_stale_proposals_preserves_top_and_supersedes_old_excess():
    from datetime import timedelta
    from case_engine import goals as goals_mod

    now = datetime.now(timezone.utc)
    old_ts = now - timedelta(days=10)
    props = [
        {"goal_id": "g_top", "origin": "ice_proposal", "status": "active", "priority": 1, "updated_at": old_ts},
        {"goal_id": "g_old_excess", "origin": "ice_proposal", "status": "active", "priority": 4, "updated_at": old_ts},
    ]

    conn = AsyncMock()
    conn.execute = AsyncMock()
    acq = MagicMock()
    acq.__aenter__ = AsyncMock(return_value=conn)
    acq.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value = acq

    with patch.object(goals_mod, "get_pool", new=AsyncMock(return_value=pool)), \
         patch.object(goals_mod, "list_goals", new=AsyncMock(return_value=props)):
        res = await goals_mod.archive_stale_proposals("case_1", max_active=1, max_age_days=7)

    assert res["kept"] == 1
    assert res["archived"] == ["g_old_excess"]
    conn.execute.assert_awaited_once()
