"""check_predictions_against_evidence: resolve only from cited evidence; spend nothing without it."""
from types import SimpleNamespace

import pytest

from case_engine import predictions as pr

pytestmark = pytest.mark.unit


def _claim(cid, text):
    return SimpleNamespace(claim_id=cid, statement=text, status="ACTIVE")


@pytest.fixture
def env(monkeypatch):
    calls, resolved = [], []
    preds = [
        {"prediction_id": "p1", "statement": "First query after service start takes more than 15 seconds",
         "resolution_condition": "first query latency after start > 15 s"},
        {"prediction_id": "p2", "statement": "The billing export uses a nightly cron job",
         "resolution_condition": "cron job exists for billing export"},
    ]
    claims = [_claim("c1", "The first query after service start took 22 seconds"),
              _claim("c2", "Warm queries complete in 3 seconds")]

    async def list_predictions(case_id=None, hypothesis_id=None, status=None):
        return preds

    async def get_claims_for_case(case_id):
        return claims

    async def resolve_prediction(pid, status, observed):
        resolved.append((pid, status))
        return {}

    import case_engine.claim as claim_mod
    import case_engine.llm as llm_mod
    monkeypatch.setattr(pr, "list_predictions", list_predictions)
    monkeypatch.setattr(pr, "resolve_prediction", resolve_prediction)
    monkeypatch.setattr(claim_mod, "get_claims_for_case", get_claims_for_case)
    state = SimpleNamespace(calls=calls, resolved=resolved, answer={})

    async def fake_llm(prompt, **kw):
        calls.append(prompt)
        return state.answer

    monkeypatch.setattr(llm_mod, "_call_llm_json", fake_llm)
    return state


async def test_confirms_with_cited_evidence_and_skips_unrelated_prediction(env):
    env.answer = {"status": "CONFIRMED", "confidence": 0.9, "claim_ids": ["c1"], "observed": "took 22 s"}
    out = await pr.check_predictions_against_evidence("k")
    assert env.resolved == [("p1", "CONFIRMED")]
    assert out["no_evidence"] == ["p2"] and len(env.calls) == 1     # no LLM call for p2


async def test_invented_claim_ids_or_low_confidence_do_not_resolve(env):
    env.answer = {"status": "REFUTED", "confidence": 0.95, "claim_ids": ["c99"]}
    await pr.check_predictions_against_evidence("k")
    env.answer = {"status": "CONFIRMED", "confidence": 0.5, "claim_ids": ["c1"]}
    await pr.check_predictions_against_evidence("k")
    assert env.resolved == []
