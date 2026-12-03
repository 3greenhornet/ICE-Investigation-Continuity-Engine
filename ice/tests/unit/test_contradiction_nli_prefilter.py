"""Unit tests for the NLI contradiction pre-filter and prose scope inference."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ICE_ROOT = Path(__file__).resolve().parents[2]
if str(ICE_ROOT) not in sys.path:
    sys.path.insert(0, str(ICE_ROOT))


@pytest.mark.unit
def test_infer_prose_scope_extracts_numbered_entities():
    from case_engine.claim import infer_prose_scope

    assert infer_prose_scope("db-replica-3 latency spiked to 900ms") == {"entity": "db-replica-3"}
    assert infer_prose_scope("node-1 and node-2 lost quorum") == {"entity": ["node-1", "node-2"]}
    assert infer_prose_scope("All services use the new certificate") is None


@pytest.mark.unit
def test_nli_prefilter_respects_id2label_and_env_toggle(monkeypatch):
    from case_engine import contradiction as c

    class FakeModel:
        model = SimpleNamespace(config=SimpleNamespace(id2label={0: "entailment", 1: "contradiction", 2: "neutral"}))

        def predict(self, pairs):
            return [[0.0, 5.0, 0.0]]

    monkeypatch.setenv("ICE_NLI_CONTRADICTION_PREFILTER", "1")
    monkeypatch.setattr(c, "_nli_cross_encoder", FakeModel())
    prob = c.nli_prefilter_pair("a", "b")
    assert prob is not None and prob > 0.98

    monkeypatch.setenv("ICE_NLI_CONTRADICTION_PREFILTER", "0")
    assert c.nli_prefilter_pair("a", "b") is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_contradiction_skips_llm_when_nli_below_threshold(monkeypatch):
    from case_engine import contradiction as c
    from case_engine.schemas import Claim

    now = datetime.now(timezone.utc)
    ca = Claim(claim_id="c1", case_id="case_1", statement="API served 900 requests", claim_type="OBSERVATION", confidence=0.8, created_at=now, updated_at=now)
    cb = Claim(claim_id="c2", case_id="case_1", statement="API logged request latency", claim_type="OBSERVATION", confidence=0.8, created_at=now, updated_at=now)

    async def fake_get_claim(cid):
        return ca if cid == "c1" else cb

    class FakeConn:
        async def fetchrow(self, *a, **k):
            return None

    class FakePool:
        def acquire(self):
            class Ctx:
                async def __aenter__(self_inner):
                    return FakeConn()
                async def __aexit__(self_inner, *args):
                    return False
            return Ctx()

    async def fake_get_pool():
        return FakePool()

    llm_called = {"n": 0}

    async def fake_llm(*a, **k):
        llm_called["n"] += 1
        return "contradiction", 0.9

    monkeypatch.setattr(c, "get_claim", fake_get_claim)
    monkeypatch.setattr(c, "get_pool", fake_get_pool)
    monkeypatch.setattr(c, "nli_prefilter_pair", lambda a, b: 0.01)
    monkeypatch.setattr(c, "llm_implication_check", fake_llm)
    monkeypatch.setenv("ICE_NLI_CONTRADICTION_MIN", "0.10")

    res = await c.detect_contradiction("c1", "c2")
    assert res is None
    assert llm_called["n"] == 0
