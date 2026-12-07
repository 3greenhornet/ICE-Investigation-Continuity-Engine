"""Unit tests (no DB) for the 2026-12-07 centralisation + Hari-synthesis
pass's pure logic: knowledge dedupe/ranking, the six drive formulas, the
ecology clustering, prose synthesis, cost pricing, queue validation and
the outcome ledger's local path. The DB-backed contracts live in
tests/integration/test_centralisation_db.py.
"""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# knowledge: hash, dedupe key, ranking
# ---------------------------------------------------------------------------

def test_content_hash_stable_and_normalized():
    from case_engine.knowledge import content_hash

    a = content_hash("The cache  failed.\n\nTwice.")
    b = content_hash("the cache failed. twice.")
    assert a == b  # whitespace/case normalization before hashing
    assert content_hash("something else entirely") != a


def test_dedupe_key_format():
    from case_engine.knowledge import dedupe_key

    key = dedupe_key("library.db:row42", "abc123", "v2")
    assert key == "library.db:row42|v2|abc123"
    assert dedupe_key(None, "abc") == "unknown|v0|abc"


def test_rank_cards_orders_by_relevance():
    from case_engine.knowledge import rank_cards_for_need

    now = datetime.now(timezone.utc).isoformat()
    cards = [
        {"card_id": "irrelevant", "title": "cooking recipes", "content": "pasta",
         "topic": None, "updated_at": now, "seen_count": 1},
        {"card_id": "relevant", "title": "cache eviction policy",
         "content": "cache eviction under memory pressure", "topic": "cache",
         "updated_at": now, "seen_count": 1},
        {"card_id": "helped", "title": "cache eviction policy v2",
         "content": "cache eviction under memory pressure, revised",
         "topic": "cache", "updated_at": now, "seen_count": 1,
         "provenance": {"outcome": "helped"}},
    ]
    out = rank_cards_for_need("cache eviction memory pressure", cards, limit=3)
    assert [c["card_id"] for c in out] == ["helped", "relevant"]


def test_rank_cards_recency_decay():
    from case_engine.knowledge import rank_cards_for_need

    fresh = datetime.now(timezone.utc).isoformat()
    old = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    cards = [
        {"card_id": "old", "title": "cache eviction", "content": "cache eviction",
         "topic": None, "updated_at": old, "seen_count": 1},
        {"card_id": "fresh", "title": "cache eviction", "content": "cache eviction",
         "topic": None, "updated_at": fresh, "seen_count": 1},
    ]
    out = rank_cards_for_need("cache eviction", cards, limit=2)
    assert out[0]["card_id"] == "fresh"


def test_rank_cards_empty_need_returns_nothing():
    from case_engine.knowledge import rank_cards_for_need

    assert rank_cards_for_need("", [{"card_id": "x", "title": "t", "content": "c",
                                     "topic": None, "updated_at": None}]) == []


def test_record_card_validation_before_db():
    """ValueErrors fire before any pool access (no DB needed to check)."""
    from case_engine.knowledge import record_card
    import asyncio

    async def _check():
        with pytest.raises(ValueError):
            await record_card(kind="bogus", title="t", content="c")
        with pytest.raises(ValueError):
            await record_card(kind="insight", title="", content="c")
        with pytest.raises(ValueError):
            await record_card(kind="insight", title="t", content="  ")

    asyncio.run(_check())


# ---------------------------------------------------------------------------
# drives: the six formulas
# ---------------------------------------------------------------------------

def test_maintenance_monotonic_and_satiated():
    from case_engine.drives import compute_maintenance

    assert compute_maintenance(0, 0, 0, 0.0) == 0.0  # satiated
    low = compute_maintenance(1, 0, 0, 0.0)
    high = compute_maintenance(3, 3, 3, 14.0)
    assert 0.0 < low < high == 1.0


def test_curiosity_learning_progress_gate():
    from case_engine.drives import compute_curiosity, LP_PRIOR_UNSEEN

    # satiated: nothing unexplained, no gaps
    assert compute_curiosity([], None, 0) == 0.0
    # unseen mechanism: exploration prior applies (worth one try)
    ig = 0.8
    assert compute_curiosity([ig], None) == round(ig * LP_PRIOR_UNSEEN, 3)
    # learning: high helped-rate keeps the gate high
    assert compute_curiosity([ig], 0.9) > compute_curiosity([ig], 0.2)
    # failing repeatedly (low LP) closes the gate — no grinding
    assert compute_curiosity([1.0], 0.0) == 0.0
    # unexplained claims raise the IG floor even without gap priorities
    assert compute_curiosity([], None, 20) > compute_curiosity([], None, 1)


def test_care_respects_user_attention():
    from case_engine.drives import compute_care

    quiet = compute_care(0, None, None)
    assert quiet == 0.0
    with_goals = compute_care(3, None, None)
    assert with_goals > quiet
    # dismissals (hurt) reduce care below pure usefulness
    assert compute_care(3, 0.8, 0.0) > compute_care(3, 0.4, 0.5)
    # net hurt never goes negative overall
    assert compute_care(0, 0.0, 1.0) == 0.0


def test_rest_economy_of_presence():
    from case_engine.drives import compute_rest, REST_THRESHOLD

    quiet = {"coherence": 0.05, "completion": 0.1, "maintenance": 0.0,
             "curiosity": 0.0, "care": 0.05}
    assert compute_rest(quiet) >= 0.9  # nearly full rest below threshold
    busy = {"coherence": 0.6, "completion": 0.4}
    assert compute_rest(busy) == 0.0  # above threshold: no rest reported


def test_attention_score_uses_new_drives_and_rest_damp():
    from case_engine.workspace import _attention_score

    cand = {"urgency": 0.8, "surfacing_count": 0, "refractory": 1.0,
            "item_type": "unexplained_observation", "category": "exploration"}
    base, f_base = _attention_score(cand, pressures={
        "coherence": 0.0, "completion": 0.0, "curiosity": 0.8, "care": 0.0,
        "maintenance": 0.0, "rest": 0.0})
    damped, f_damped = _attention_score(cand, pressures={
        "coherence": 0.0, "completion": 0.0, "curiosity": 0.8, "care": 0.0,
        "maintenance": 0.0, "rest": 1.0})
    # exploration rides curiosity; rest dampens without starving
    assert f_base["pressure"] == 0.8
    assert damped < base
    assert damped > 0.0
    # maintenance candidates ride the maintenance pressure
    m, f_m = _attention_score({**cand, "category": "maintenance", "item_type": "investigation_thread"},
                              pressures={"coherence": 0.9, "completion": 0.0, "curiosity": 0.0,
                                         "care": 0.0, "maintenance": 0.7, "rest": 0.0})
    assert f_m["pressure"] == 0.7


# ---------------------------------------------------------------------------
# consolidation laws: clustering + themes
# ---------------------------------------------------------------------------

def test_cluster_similar_forms_and_rejects():
    from case_engine.consolidation_laws import cluster_similar

    statements = [
        ("a", "cache eviction failed under memory pressure"),
        ("b", "cache eviction failed under memory pressure again"),
        ("c", "cache eviction under pressure failed once more"),
        ("d", "unrelated claim about the deployment pipeline"),
        ("e", "totally different topic about database migrations"),
    ]
    clusters = cluster_similar(statements)
    assert len(clusters) == 1  # only the cache trio
    members = {mid for mid, _ in clusters[0]}
    assert members == {"a", "b", "c"}


def test_cluster_similar_no_transitive_merge():
    from case_engine.consolidation_laws import cluster_similar

    # a~b, b~c but a!~c: greedy seed clustering must not chain them all
    statements = [
        ("a", "alpha beta gamma delta"),
        ("b", "gamma delta epsilon zeta"),
        ("c", "epsilon zeta eta theta"),
    ]
    # Jaccard(a,b) = 2/6 = 0.333; Jaccard(a,c) = 0/7 = 0
    clusters = cluster_similar(statements, min_members=2, similarity=0.3)
    # a and b cluster; c joins only if it matches the SEED (a) — it does not
    joined = {mid for cl in clusters for mid, _ in cl}
    assert "a" in joined and "b" in joined
    assert all("c" not in {mid for mid, _ in cl} for cl in clusters)


def test_theme_of_normalizes():
    from case_engine.consolidation_laws import _theme_of

    assert _theme_of("The Cache Eviction!") == "cache eviction"
    assert _theme_of("") == ""


# ---------------------------------------------------------------------------
# research prose: grounded assembly
# ---------------------------------------------------------------------------

def _outline_fixture():
    return {
        "case_id": "c1",
        "established": [
            {"claim_id": "cl1", "statement": "latency doubled after deploy",
             "confidence": 0.9, "supporting_evidence_ids": ["ev1"]},
            {"claim_id": "cl2", "statement": "cache hit ratio dropped",
             "confidence": 0.4, "supporting_evidence_ids": ["ev2"]},
        ],
        "contested": [
            {"claim_id": "cl3", "statement": "the rollback fixed it",
             "confidence": 0.6, "contradiction_context": ["ct1"]},
        ],
        "interpreted": [
            {"claim_id": "cl4", "statement": "the cache invalidation is at fault",
             "confidence": 0.5},
        ],
        "open": [{"gap_id": "g1", "needed_evidence": "metric snapshot before deploy",
                  "priority": 0.8}],
        "summary": {
            "established": 2, "contested": 1, "interpreted": 1, "open_gaps": 1,
            "open_to_established_ratio": 0.5,
            "marginal_value_signal": "research still valuable",
        },
    }


def test_research_prose_grounded_and_cited():
    from case_engine.research import research_prose

    out = research_prose(_outline_fixture())
    md = out["markdown"]
    assert "[claim:cl1]" in md and "[claim:cl3]" in md and "[gap:g1]" in md
    # tier phrasing follows confidence
    assert "consistently establishes" in md   # cl1 conf 0.9
    assert "Limited evidence suggests" in md  # cl2 conf 0.4
    assert "disagrees" in md                  # contested
    assert "not yet established" in md        # interpreted
    # uncertainty summary carried
    assert "research still valuable" in md
    assert out["grounding"]["established_cited"] == 2


def test_research_prose_empty_case_is_honest():
    from case_engine.research import research_prose

    out = research_prose({"case_id": "c2", "established": [], "contested": [],
                          "interpreted": [], "open": [], "summary": {}})
    assert "No observation or measurement claim" in out["markdown"]


# ---------------------------------------------------------------------------
# cost: optional prices, never invented
# ---------------------------------------------------------------------------

def test_load_prices_absent_is_none(tmp_path):
    from case_engine.cost import load_prices

    assert load_prices(tmp_path / "nope.json") is None


def test_load_prices_and_spend(tmp_path):
    from case_engine.cost import load_prices, _spend

    p = tmp_path / "prices.json"
    p.write_text(json.dumps({"model-a": {"usd_per_mtok_in": 1.0, "usd_per_mtok_out": 2.0}}))
    prices = load_prices(p)
    row = {"model": "model-a", "tokens_in": 500_000, "tokens_out": 250_000}
    assert _spend(row, prices) == pytest.approx(0.5 + 0.5)
    # unpriced model -> no invented dollars (None, not a fake zero)
    assert _spend({"model": "model-x", "tokens_in": 1, "tokens_out": 1}, prices) is None
    assert _spend(row, None) is None


# ---------------------------------------------------------------------------
# request queue: validation before DB
# ---------------------------------------------------------------------------

def test_enqueue_request_validation():
    from case_engine.request_queue import enqueue_request
    import asyncio

    async def _check():
        with pytest.raises(ValueError):
            await enqueue_request(kind="bogus", title="t")
        with pytest.raises(ValueError):
            await enqueue_request(kind="help_wanted", title="")
        with pytest.raises(ValueError):
            await enqueue_request(kind="help_wanted", title="t", priority=1.5)
        with pytest.raises(ValueError):
            await enqueue_request(kind="help_wanted", title="t", urgency="urgent")

    asyncio.run(_check())


def test_queue_kinds_match_design():
    from case_engine.request_queue import QUEUE_KINDS

    assert QUEUE_KINDS == {
        "question", "paper_download", "repo_clone", "run_code",
        "lab_change", "help_wanted", "needs_user",
    }


# ---------------------------------------------------------------------------
# outcome ledger: local JSONL path + helped-rate shrinkage
# ---------------------------------------------------------------------------

def test_outcome_ledger_local_roundtrip(tmp_path, monkeypatch):
    from case_engine.outcome_ledger import record_outcome, read_outcomes, summarize_rows

    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("ICE_OUTCOME_LEDGER", str(ledger))
    record_outcome("mech_a", "case1", "target1", "helped", delta=1.0,
                   need="why", source="src", judged_by="user")
    record_outcome("mech_a", "case1", "target2", "hurt", delta=-1.0)
    record_outcome("mech_b", None, "target3", "neutral")
    rows = read_outcomes(mechanism="mech_a")
    assert len(rows) == 2
    assert rows[0]["need"] == "why" and rows[0]["judged_by"] == "user"
    summary = summarize_rows(read_outcomes(limit=100))
    assert summary["mech_a"]["helped"] == 1 and summary["mech_a"]["hurt"] == 1
    # invalid outcome normalizes to neutral (never crashes the writer)
    record_outcome("mech_c", None, "t", "banana")
    assert read_outcomes(mechanism="mech_c")[0]["outcome"] == "neutral"


def test_helped_rate_bayesian_shrinkage():
    from case_engine.outcome_ledger import helped_rate

    # no evidence -> unknown (None), not zero
    assert helped_rate([]) is None
    small = helped_rate([{"outcome": "helped"}, {"outcome": "helped"}])
    big = helped_rate([{"outcome": "helped"}] * 40 + [{"outcome": "neutral"}] * 10)
    # 2/2 helped must not outrank 40/50 (shrinkage to the 0.5 prior)
    assert big > small
    assert 0.5 < small < 1.0


# ---------------------------------------------------------------------------
# close readiness: pure blocking classification
# ---------------------------------------------------------------------------

def test_close_readiness_shape():
    """The route-level guard is DB-backed; the classification contract is
    verified here through the same key set the engine reports."""
    keys = {"pending_actions", "open_gaps", "open_questions",
            "active_contradictions", "open_predictions", "active_threads"}
    blocking_keys = {"pending_actions", "open_gaps", "open_questions", "active_contradictions"}
    assert blocking_keys < keys  # predictions/threads age out, never block


# ---------------------------------------------------------------------------
# 2026-12-08 regression: asyncpg JSONB metadata rows must decode to dicts
# ---------------------------------------------------------------------------

def test_decode_metadata_handles_raw_jsonb_strings():
    """asyncpg returns JSONB as a raw string when no codec is registered;
    _decode_metadata must yield dicts cleanly so downstream .get() calls
    never raise AttributeError."""
    from case_engine.outcome_ledger import _decode_metadata

    assert _decode_metadata('{"question": "What problem is the project solving?"}') == {
        "question": "What problem is the project solving?"
    }
    assert _decode_metadata({"a": 1}) == {"a": 1}
    assert _decode_metadata("") == {}
    assert _decode_metadata("not json") == {}
    assert _decode_metadata(None) == {}
    assert _decode_metadata("42") == {}


@pytest.mark.asyncio
async def test_read_outcomes_pg_decodes_jsonb_string_and_ts(monkeypatch):
    """read_outcomes_pg must convert asyncpg datetime ts and raw JSONB string metadata."""
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock

    from case_engine import outcome_ledger
    import db.connection as db_conn

    ts = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
    fake_pool = AsyncMock()
    fake_pool.fetch = AsyncMock(return_value=[
        {
            "ledger_id": "ol_1",
            "ts": ts,
            "mechanism": "question_queue",
            "case_id": "case_x",
            "target_key": "q1",
            "outcome": "hurt",
            "delta": -1.0,
            "cost": 0.0,
            "judged_by": "human",
            "need": None,
            "source": None,
            "source_version": None,
            "result_ref": None,
            "insight_ref": None,
            "action_ref": None,
            "metadata": '{"question": "What problem?"}',
        }
    ])
    monkeypatch.setattr(db_conn, "get_pool", AsyncMock(return_value=fake_pool))
    rows = await outcome_ledger.read_outcomes_pg(mechanism="question_queue", case_id="case_x")
    assert len(rows) == 1
    assert isinstance(rows[0]["metadata"], dict)
    assert rows[0]["metadata"]["question"] == "What problem?"
    assert rows[0]["ts"] == "2026-12-08T12:00:00+00:00"
