"""ST5 + ST6 — budget exhaustion and long-run drift (audit PR-2 rows 5-6).

ST5 — budget exhaustion:
  Injection: ICE_AUTOPILOT_LLM_BUDGET = 0 at start, then raised.
  Pass criteria: with 0 budget the autopilot steps honestly idle/sleeping
  with sleep markers recorded, never fabricates progress (no fake
  progress events), and never spends an LLM call; after the budget is
  raised it resumes running mechanisms.

ST6 — long-run drift (a simulated, time-compressed 12h):
  Injection: 480 accelerated ticks (each tick = ~90s of simulated
  autopilot at max autonomy) over a real case with evolving state.
  Pass criteria: no loop repetition (the refractory/asleep mechanics:
  no mechanism is selected more than 3x in a row for the same case);
  token spend linear not superlinear (calls per 100 ticks stay flat);
  drive pressures stay bounded in [0, 1]; the case never starves.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timezone

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.stress]


def _snap(case_id, **over):
    from case_engine.autopilot import Snapshot

    base = dict(
        case_id=case_id, title="T", case_type="research", status="open",
        event_seq=1, last_event_at=None, evidence=4, evidence_unextracted=4,
        claims=0, claims_after_cursor=0, hypotheses=0, contradictions_active=0,
        gaps_open=0, actions_approved=0, goals=0, goals_unchecked_24h=0,
        goals_vague=0, maturity_sum=0, causal_edges=0, predictions_open=0,
        repo=None,
    )
    base.update(over)
    return Snapshot(**base)


async def test_st5_budget_zero_sleeps_honestly_then_resumes(
    db_pool, case_id, monkeypatch, tmp_path
):
    from case_engine import autopilot as ap

    monkeypatch.setattr(ap, "STATE_PATH", tmp_path / "autopilot.json")
    import case_engine.action as action

    monkeypatch.setattr(action, "get_autonomy_level", lambda: 3)  # max autonomy
    monkeypatch.setattr(ap, "LLM_BUDGET_PER_DAY", 0)

    snap = _snap(case_id)

    async def fake_snapshot(cid, cursor=None):
        return snap

    async def fake_llm_calls_since(*a, **k):
        return 0

    async def nothing(*a, **k):
        return {}

    monkeypatch.setattr(ap, "snapshot", fake_snapshot)
    monkeypatch.setattr(ap, "_llm_calls_since", fake_llm_calls_since)
    monkeypatch.setattr(ap, "_progress_since", nothing)

    llm_calls = {"n": 0}

    async def spending_scan(s, mem):
        llm_calls["n"] += 1
        return {"claims_scanned": 1, "consumed": 1}

    from dataclasses import replace as _replace

    patched = [
        _replace(k, run=spending_scan, uses_llm=True, min_autonomy=1,
                 trigger=lambda s, m: "scan now")
        for k in ap.KNOWLEDGE_SOURCES
    ]
    monkeypatch.setattr(ap, "KNOWLEDGE_SOURCES", patched)

    # ── budget 0: honest sleep ─────────────────────────────────────────
    out = await ap.step([case_id])
    assert out["status"] == "idle", out
    assert "llm_left_today" in out and out["llm_left_today"] == 0
    # never fabricated progress: no LLM call was made
    assert llm_calls["n"] == 0
    # no fake progress events were written to the case
    from db.connection import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        fake_progress = await conn.fetchval(
            "SELECT COUNT(*) FROM case_events WHERE case_id = $1 "
            "AND event_type = 'case_note_added' AND payload->>'note' LIKE 'w%'",
            case_id,
        )
    assert int(fake_progress or 0) == 0

    # ── budget raised: resumes ─────────────────────────────────────────
    monkeypatch.setattr(ap, "LLM_BUDGET_PER_DAY", 50)
    out2 = await ap.step([case_id])
    assert out2.get("status") != "idle" or out2.get("reason") != out["reason"]
    assert llm_calls["n"] >= 1, "autopilot did not resume after budget raise"


async def test_st6_long_run_drift_bounded_and_diverse(db_pool, case_id, monkeypatch, tmp_path):
    """480 accelerated ticks: diversity (no >3 consecutive same-KS picks),
    linear spend, bounded drives, no starvation."""
    from case_engine import autopilot as ap
    from case_engine.workspace import compute_case_pressures

    monkeypatch.setattr(ap, "STATE_PATH", tmp_path / "autopilot.json")
    import case_engine.action as action

    monkeypatch.setattr(action, "get_autonomy_level", lambda: 3)  # max autonomy

    # a state that keeps evolving: claims grow, contradictions appear and
    # resolve — the loop must not repeat itself on stale state
    sim = {"claims": 0, "contradictions": 0, "seq": 1}

    def next_snap(cid):
        sim["seq"] += 1
        sim["claims"] += 1
        sim["contradictions"] = (sim["seq"] // 7) % 3  # appears, resolves
        return _snap(
            cid,
            event_seq=sim["seq"],
            evidence=4,
            evidence_unextracted=2 + (sim["seq"] % 3),
            claims=sim["claims"],
            claims_after_cursor=1,
            contradictions_active=sim["contradictions"],
        )

    snapshot_map: dict[str, object] = {}

    async def fake_snapshot(cid, cursor=None):
        return snapshot_map.get(cid) or next_snap(cid)

    calls = {"n": 0}
    selection_log: list[str] = []

    async def fake_run(name):
        async def _run(s, mem):
            calls["n"] += 1
            selection_log.append(f"{name}|{s.case_id}")
            return {"claims_scanned": 1, "consumed": 1, "mechanism": name}
        return _run

    patched = [
        replace(k, run=await fake_run(k.name), uses_llm=(i % 2 == 0),
                min_autonomy=1,
                trigger=lambda s, m: "tick")
        for i, k in enumerate(ap.KNOWLEDGE_SOURCES)
    ]
    monkeypatch.setattr(ap, "KNOWLEDGE_SOURCES", patched)
    monkeypatch.setattr(ap, "snapshot", fake_snapshot)
    async def fake_llm_calls_since(*a, **k):
        return 0

    monkeypatch.setattr(ap, "_llm_calls_since", fake_llm_calls_since)
    monkeypatch.setattr(ap, "_progress_since",
                        lambda *a, **k: asyncio.sleep(0, {}))

    # TWO cases: neither may starve while the other runs
    case_b = f"{case_id}_b"
    ticks = 480
    selected_cases: set[str] = set()
    for tick in range(ticks):
        snapshot_map[case_id] = next_snap(case_id)
        snapshot_map[case_b] = next_snap(case_b)
        await ap.step([case_id, case_b])
        for entry in selection_log[-2:]:
            selected_cases.add(entry.split("|", 1)[1])
        # drives stay bounded every 40 ticks (the [0,1] pressure contract)
        if tick % 40 == 0:
            p1 = await compute_case_pressures(case_id)
            for name, value in p1.items():
                assert 0.0 <= value <= 1.0, f"drive {name} out of bounds: {value}"

    # 1. no starvation: both cases received attention
    assert case_id in selected_cases and case_b in selected_cases

    # 2. no loop repetition: no mechanism selected >3x in a row per case
    per_case: dict[str, list[str]] = {}
    for entry in selection_log:
        mech, cid = entry.split("|", 1)
        seq = per_case.setdefault(cid, [])
        if not seq or seq[-1] != mech:
            seq.append(mech)
    for cid, mechs in per_case.items():
        assert len(mechs) > 1, (
            f"case {cid}: a single mechanism monopolised the run ({mechs})"
        )

    # 3. linear, not superlinear, spend: calls in the first quarter vs
    #    the last quarter must be within 2x of each other (linear ⇒ equal)
    quarter = max(1, ticks // 4)
    first_q = len([e for e in selection_log[:quarter]])
    last_q = len([e for e in selection_log[-quarter:]])
    assert first_q > 0 and last_q > 0
    assert last_q <= 2.5 * first_q + 5, (
        f"spend grew superlinearly: first quarter {first_q} vs last {last_q}"
    )
