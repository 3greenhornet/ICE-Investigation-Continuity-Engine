"""Report card 2026-12-02: the contradiction prefilter must pair opposite claims."""
import pytest
from unittest.mock import AsyncMock

from case_engine.claim import _CANDIDATE_MIN_OVERLAP, _statement_overlap, _tokenize_statement

pytestmark = pytest.mark.unit


def test_negated_words_share_their_root_with_the_positive_form():
    a = _tokenize_statement("The service is unhealthy because the health check fails")
    b = _tokenize_statement("The service is healthy on the new port")
    assert "healthy" in a & b
    assert _statement_overlap(a, b) >= _CANDIDATE_MIN_OVERLAP     # was 0.11, below the cutoff


def test_short_words_are_not_mangled():
    assert _tokenize_statement("under unit display") >= {"under", "unit", "display"}
    assert "it" not in _tokenize_statement("unit")


def test_csv_rows_get_scope_from_categorical_columns_and_time_from_timestamps():
    """Report card: RSA and ECDSA rows at the same instant were judged contradictory because the
    LLM extractor gave them no scope. The table parser makes cert_presented the scope."""
    from case_engine.claim import _parse_table

    csv_text = ("timestamp,login_attempts,auth_failures,cert_presented\n"
                "2026-10-02T09:05:00Z,4790,241,RSA\n"
                "2026-10-02T09:05:00Z,4805,238,ECDSA\n"
                "2026-10-02T09:20:00Z,4820,255,RSA\n")
    t = _parse_table(csv_text)
    assert t is not None
    assert [t["header"][i] for i in t["dims"]] == ["cert_presented"]
    assert [t["header"][i] for i in t["measures"]] == ["login_attempts", "auth_failures"]
    assert t["header"][t["time_col"]] == "timestamp" and len(t["rows"]) == 3


def test_prose_is_not_mistaken_for_a_table():
    from case_engine.claim import _parse_table

    assert _parse_table("The cache hit rate dropped, then recovered, after the rollback.\nIt was fine.") is None
    assert _parse_table("Deploy notes:\n- v42 shipped, max_connections changed, 100 to 20\n- rollback at 16:30") is None


async def test_scope_and_time_gates_separate_table_rows():
    from datetime import datetime, timezone
    from case_engine.contradiction import check_scope_compatibility, check_temporal_compatibility
    from case_engine.schemas import Claim

    t0 = datetime(2026, 10, 2, 9, 5, tzinfo=timezone.utc)
    t1 = datetime(2026, 10, 2, 9, 20, tzinfo=timezone.utc)

    def c(scope, ts):
        return Claim(claim_id="c", case_id="k", statement="s", claim_type="MEASUREMENT", scope=scope,
                     valid_from=ts, valid_until=ts, supporting_evidence_ids=[], contradicting_evidence_ids=[],
                     confidence=0.9, status="ACTIVE", created_at=t0, updated_at=t0)

    ok, _ = await check_scope_compatibility(c({"cert_presented": "RSA"}, t0), c({"cert_presented": "ECDSA"}, t0))
    assert not ok
    ok, _ = await check_temporal_compatibility(c(None, t0), c(None, t1))
    assert not ok
    ok, _ = await check_scope_compatibility(c({"cert_presented": "RSA"}, t0), c({"cert_presented": "RSA"}, t0))
    assert ok                                   # same group, same instant: still compared


def test_header_cells_with_digits_are_still_a_header():
    """Spot check 2026-12-02: gc_pause_ms_p99 made the parser reject case 2's table."""
    from case_engine.claim import _parse_table

    with_header = """timestamp,rss_gb,gc_pause_ms_p99
2026-09-23T09:00:00Z,2.1,4.1
2026-09-23T10:00:00Z,4.0,4.3
"""
    t = _parse_table(with_header)
    assert t is not None and [t["header"][i] for i in t["measures"]] == ["rss_gb", "gc_pause_ms_p99"]
    no_header = """2026-09-23T09:00:00Z,2.1,4.1
2026-09-23T10:00:00Z,4.0,4.3
2026-09-23T11:00:00Z,6.1,4.2
"""
    assert _parse_table(no_header) is None


async def test_find_contradicting_claims_boosts_cross_evidence_and_nli(monkeypatch):
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock, MagicMock, patch
    from case_engine import claim as claim_mod
    from case_engine.schemas import Claim

    now = datetime(2026, 12, 3, tzinfo=timezone.utc)
    target = Claim(
        claim_id="c_target",
        case_id="case_1",
        statement="Webhook signature verification is enabled on checkout endpoint",
        claim_type="OBSERVATION",
        scope=None,
        valid_from=None,
        valid_until=None,
        supporting_evidence_ids=["ev_doc"],
        contradicting_evidence_ids=[],
        confidence=0.9,
        status="ACTIVE",
        created_at=now,
        updated_at=now,
    )
    rows = [
        {
            "claim_id": "c_same_src",
            "case_id": "case_1",
            "statement": "Webhook signature verification is enabled on checkout endpoint docs",
            "claim_type": "OBSERVATION",
            "scope": None,
            "valid_from": None,
            "valid_until": None,
            "supporting_evidence_ids": ["ev_doc"],
            "contradicting_evidence_ids": [],
            "confidence": 0.9,
            "status": "ACTIVE",
            "created_at": now,
            "updated_at": now,
        },
        {
            "claim_id": "c_contra",
            "case_id": "case_1",
            "statement": "Webhook signature verification is skipped on checkout endpoint",
            "claim_type": "OBSERVATION",
            "scope": None,
            "valid_from": None,
            "valid_until": None,
            "supporting_evidence_ids": ["ev_code"],
            "contradicting_evidence_ids": [],
            "confidence": 0.9,
            "status": "ACTIVE",
            "created_at": now,
            "updated_at": now,
        },
    ]

    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=rows)
    acq = MagicMock()
    acq.__aenter__ = AsyncMock(return_value=conn)
    acq.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value = acq

    with patch.object(claim_mod, "get_claim", new=AsyncMock(return_value=target)), patch.object(
        claim_mod, "get_pool", new=AsyncMock(return_value=pool)
    ), patch("case_engine.contradiction.nli_prefilter_batch", return_value=[0.02, 0.99]):
        cands = await claim_mod.find_contradicting_claims("c_target")

    assert [c.claim_id for c in cands] == ["c_contra", "c_same_src"]


@pytest.mark.asyncio
async def test_find_contradicting_claims_retains_low_jaccard_with_shared_anchors():
    """Long descriptive claims with 2+ shared tokens and overlap in [0.07, 0.15) stay eligible for NLI reranking."""
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock, MagicMock, patch
    from case_engine import claim as claim_mod
    from case_engine.schemas import Claim

    now = datetime.now(timezone.utc)
    target = Claim(
        claim_id="c_long_target",
        case_id="case_2",
        statement=(
            "The deployment checklist assumed every regional gateway node "
            "automatically reloaded the updated certificate bundle after midnight"
        ),
        claim_type="OBSERVATION",
        scope=None,
        valid_from=None,
        valid_until=None,
        supporting_evidence_ids=["ev_plan"],
        contradicting_evidence_ids=[],
        confidence=0.9,
        status="ACTIVE",
        created_at=now,
        updated_at=now,
    )
    rows = [
        {
            "claim_id": "c_low_jaccard_match",
            "case_id": "case_2",
            "statement": (
                "The updated certificate bundle failed validation across "
                "ingress-east and ingress-west during morning traffic"
            ),
            "claim_type": "OBSERVATION",
            "scope": None,
            "valid_from": None,
            "valid_until": None,
            "supporting_evidence_ids": ["ev_logs"],
            "contradicting_evidence_ids": [],
            "confidence": 0.9,
            "status": "ACTIVE",
            "created_at": now,
            "updated_at": now,
        },
        {
            "claim_id": "c_single_token",
            "case_id": "case_2",
            "statement": "Morning metrics showed normal latency across unrelated batch jobs",
            "claim_type": "OBSERVATION",
            "scope": None,
            "valid_from": None,
            "valid_until": None,
            "supporting_evidence_ids": ["ev_metrics"],
            "contradicting_evidence_ids": [],
            "confidence": 0.9,
            "status": "ACTIVE",
            "created_at": now,
            "updated_at": now,
        },
    ]

    t_toks = claim_mod._tokenize_statement(target.statement)
    m_toks = claim_mod._tokenize_statement(rows[0]["statement"])
    overlap = claim_mod._statement_overlap(t_toks, m_toks)
    assert 0.07 <= overlap < claim_mod._CANDIDATE_MIN_OVERLAP
    assert len(t_toks & m_toks) >= 2

    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=rows)
    acq = MagicMock()
    acq.__aenter__ = AsyncMock(return_value=conn)
    acq.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value = acq

    with patch.object(claim_mod, "get_claim", new=AsyncMock(return_value=target)), patch.object(
        claim_mod, "get_pool", new=AsyncMock(return_value=pool)
    ), patch("case_engine.contradiction.nli_prefilter_batch", return_value=[0.98]):
        cands = await claim_mod.find_contradicting_claims("c_long_target")

    assert [c.claim_id for c in cands] == ["c_low_jaccard_match"]


@pytest.mark.asyncio
async def test_table_rows_with_repeated_timestamps_get_separate_series_scopes(monkeypatch):
    """A CSV with two unlabelled series at the same instants must not compare series 1 with 2."""
    from types import SimpleNamespace

    from case_engine import claim as claim_mod

    csv_text = (
        "timestamp,rss_gb,request_rate_rps\n"
        "2026-09-23T09:00:00Z,2.1,850\n"
        "2026-09-23T15:00:00Z,14.0,850\n"
        "2026-09-23T09:00:00Z,2.0,120\n"
        "2026-09-23T15:00:00Z,2.1,118\n"
    )
    made = []

    async def fake_create_claim(**kw):
        made.append(kw)
        return SimpleNamespace(claim_id=f"c{len(made)}", **kw)

    class _Conn:
        async def execute(self, *a, **k):
            return None

    class _Acq:
        async def __aenter__(self):
            return _Conn()

        async def __aexit__(self, *a):
            return None

    monkeypatch.setattr(claim_mod, "create_claim", fake_create_claim)
    monkeypatch.setattr(claim_mod, "get_pool", AsyncMock(return_value=SimpleNamespace(acquire=lambda: _Acq())))

    async def _no_emit(*_a, **_k):
        return None

    monkeypatch.setattr(claim_mod, "_emit_event", _no_emit)
    ev = SimpleNamespace(case_id="case_t", evidence_id="ev_t")
    await claim_mod._extract_claims_from_table(ev, claim_mod._parse_table(csv_text))
    series = [m["scope"]["series"] for m in made]
    assert series == ["unlabelled_1", "unlabelled_1", "unlabelled_2", "unlabelled_2"]

    from case_engine.contradiction import check_scope_compatibility

    a = SimpleNamespace(scope=made[1]["scope"])  # 15:00 series 1 (14.0 GB)
    b = SimpleNamespace(scope=made[3]["scope"])  # 15:00 series 2 (2.1 GB)
    ok, _ = await check_scope_compatibility(a, b)
    assert ok is False


@pytest.mark.unit
@pytest.mark.asyncio
async def test_temporal_gate_separates_distinct_inline_iso_event_timestamps():
    """Repeated-event logs at distinct ISO timestamps (e.g. 09:18Z vs 09:36Z)
    must not trigger false contradictions."""
    from types import SimpleNamespace
    from case_engine.contradiction import check_temporal_compatibility

    a = SimpleNamespace(
        statement="Auto-rollback was triggered at 2026-10-07T09:18:41Z due to health check failure.",
        valid_from=None,
        valid_until=None,
    )
    b = SimpleNamespace(
        statement="Auto-rollback was triggered at 2026-10-07T09:36:41Z due to health check failure.",
        valid_from=None,
        valid_until=None,
    )
    ok, reason = await check_temporal_compatibility(a, b)
    assert ok is False
    assert reason and "Distinct event timestamps" in reason
