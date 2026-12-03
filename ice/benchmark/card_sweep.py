"""Min / Default / Max (ungated) capability sweep on ice_eval.

    python benchmark/card_sweep.py

Refuses to run unless DATABASE_URL names an *_eval database.

Measures what actually fires, what gets auto-approved/executed, and what
breaks or stays clean across:
  1. AUTONOMY_LEVEL sweep: 0, 1, 2, 3, 10
  2. Three full-arm configurations on identical seeded cases:
       - min:         AUTONOMY=1, falsification=false, voi_min=0.70, cap=1
       - default:     AUTONOMY=3, falsification=false, voi_min=0.35, cap=1
       - max_ungated: AUTONOMY=10, falsification=true, voi_min=0.00, cap=0
  3. Clean control at max_ungated (must stay checked_clean, 0 false gaps).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

ICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICE))
OUT = ICE / "benchmark" / "results"


def _guard() -> None:
    url = os.getenv("DATABASE_URL", "")
    if "_eval" not in url.rsplit("/", 1)[-1]:
        sys.exit(
            f"refusing to run: DATABASE_URL must point at an *_eval database, got {url!r}"
        )


async def _seed_sweep_case(arm: str) -> str:
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.goals import create_goal
    from case_engine.hypothesis import create_hypothesis
    from case_engine.predictions import create_prediction
    from db.connection import get_pool

    tag = uuid.uuid4().hex[:8]
    # RepoIntel: prefix populates Snapshot.repo so repo-backed KSes become visible.
    case = await create_case(
        f"RepoIntel: ICE-improved [sweep:{arm}:{tag}]",
        "Diagnose webhook signature mismatch and retry queue stall",
        case_type="debug",
    )
    cid = case.case_id

    s1 = await _create_source(case_id=cid, source_type="DOCUMENT", source_uri="docs/webhooks.md")
    e1 = await ingest_evidence(
        cid,
        "Webhook signature verification is enabled on /webhooks/stripe.",
        getattr(s1, "source_id", s1),
    )
    s2 = await _create_source(case_id=cid, source_type="CODE_REPO", source_uri="app/webhooks.py")
    e2 = await ingest_evidence(
        cid,
        "Webhook handler skips signature verification when STRIPE_TEST=1.",
        getattr(s2, "source_id", s2),
    )
    s3 = await _create_source(case_id=cid, source_type="LOG_FILE", source_uri="logs/retry.log")
    e3 = await ingest_evidence(
        cid,
        "Retry queue depth peaked at 4200 during checkout outage.",
        getattr(s3, "source_id", s3),
    )

    c1 = await create_claim(cid, "Webhook signature verification is enabled", "OBSERVATION", supporting_evidence_ids=[e1.evidence_id])
    c2 = await create_claim(cid, "Webhook handler skips signature verification", "OBSERVATION", supporting_evidence_ids=[e2.evidence_id])

    pool = await get_pool()
    old_ts = datetime.now(timezone.utc) - timedelta(hours=72)
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO contradictions (
                contradiction_id, case_id, claim_a, claim_b,
                relation_type, severity, status, created_at
            ) VALUES ($1, $2, $3, $4, 'contradiction', 0.85, 'active', $5)
            """,
            f"ctr_{uuid.uuid4().hex[:12]}",
            cid,
            c1.claim_id,
            c2.claim_id,
            old_ts,
        )
        await conn.execute("UPDATE evidence SET recorded_at = $1 WHERE evidence_id = $2", old_ts, e3.evidence_id)

    h1 = await create_hypothesis(cid, "Expired webhook signing keys cause 500s", 0.72, [c1.claim_id], origin="ice_generated")
    h2 = await create_hypothesis(cid, "Retry queue saturation causes 500s", 0.35, [c2.claim_id], origin="ice_generated")
    async with pool.acquire() as conn:
        await conn.execute("UPDATE hypothesis_versions SET created_at = $1 WHERE hypothesis_id = $2", old_ts, h2.hypothesis_id)

    await create_goal(cid, "Verify checkout webhook signature and retry queue", origin="developer_statement")
    await create_prediction(cid, h1.hypothesis_id, "Rotating key stops 500s", "Zero 500s for 24h", probability=0.7)
    return cid


async def _run_arm(arm: str, autonomy: int, falsification: bool, voi_min: float, volume_cap: bool) -> dict:
    from case_engine import autopilot
    from case_engine.action import get_autonomy_level, get_pending_actions, set_autonomy_level
    from db.connection import get_pool

    cid = await _seed_sweep_case(arm)
    prev_autonomy = get_autonomy_level()
    prev_state = autopilot.STATE_PATH
    prev_env = {
        "ENABLE_FALSIFICATION_LOOP": os.environ.get("ENABLE_FALSIFICATION_LOOP"),
        "ICE_CONSULT_VOI_MIN": os.environ.get("ICE_CONSULT_VOI_MIN"),
        "ICE_VOLUME_CAP_ENABLED": os.environ.get("ICE_VOLUME_CAP_ENABLED"),
    }

    with tempfile.TemporaryDirectory() as tmp:
        autopilot.STATE_PATH = Path(tmp) / f"autopilot_{arm}.json"
        set_autonomy_level(autonomy)
        os.environ["ENABLE_FALSIFICATION_LOOP"] = "true" if falsification else "false"
        os.environ["ICE_CONSULT_VOI_MIN"] = str(voi_min)
        os.environ["ICE_VOLUME_CAP_ENABLED"] = "1" if volume_cap else "0"

        try:
            snap = await autopilot.snapshot(cid)
            assert snap is not None
            cands = autopilot._candidates([snap], {"cases": {}, "stats": {}}, autonomy=autonomy, llm_left=50)
            eligible_ks = sorted({c["ks"].name for c in cands})

            steps_out: list[dict] = []
            # Mock LLM calls so the sweep deterministically measures engine/dial/gating firing
            # without burning free-tier quota or flaking on network rate limits.
            with patch("case_engine.llm._call_llm_json", new=AsyncMock(side_effect=RuntimeError("sweep_offline"))):
                for _ in range(4):
                    res = await autopilot.step(case_ids=[cid])
                    steps_out.append({
                        "status": res.get("status"),
                        "mechanism": res.get("mechanism"),
                        "reward": res.get("reward"),
                        "error": res.get("error"),
                    })

            pool = await get_pool()
            async with pool.acquire() as conn:
                act_rows = await conn.fetch(
                    "SELECT action_type, status FROM actions WHERE case_id = $1", cid
                )
                ws_count = int(
                    await conn.fetchval("SELECT COUNT(*) FROM workspace_items WHERE case_id = $1", cid) or 0
                )
                gap_count = int(
                    await conn.fetchval("SELECT COUNT(*) FROM information_gaps WHERE case_id = $1", cid) or 0
                )

            by_status: dict[str, int] = {}
            by_type: dict[str, int] = {}
            for r in act_rows:
                by_status[r["status"]] = by_status.get(r["status"], 0) + 1
                by_type[r["action_type"]] = by_type.get(r["action_type"], 0) + 1

            spam_prog = autopilot.weighted_progress({"claim_extracted": 20})
            epistemic_prog = autopilot.weighted_progress({"hypothesis_prediction_resolved": 1})

            return {
                "arm": arm,
                "config": {
                    "autonomy": autonomy,
                    "falsification": falsification,
                    "voi_min": voi_min,
                    "volume_cap": volume_cap,
                },
                "case_id": cid,
                "eligible_ks_count": len(eligible_ks),
                "eligible_ks": eligible_ks,
                "steps": steps_out,
                "actions_total": len(act_rows),
                "actions_by_status": by_status,
                "actions_by_type": by_type,
                "workspace_items": ws_count,
                "gaps_created": gap_count,
                "spam_20_claims_progress": round(spam_prog, 3),
                "epistemic_1_pred_progress": round(epistemic_prog, 3),
            }
        finally:
            autopilot.STATE_PATH = prev_state
            set_autonomy_level(prev_autonomy)
            for k, v in prev_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


async def run_sweep() -> dict:
    from case_engine import autopilot
    from case_engine.action import set_autonomy_level
    from case_engine.case import create_case
    from case_engine.self_exam import run_self_examination

    print("[1/3] Sweeping AUTONOMY_LEVEL 0, 1, 2, 3, 10...", flush=True)
    probe_cid = await _seed_sweep_case("dial")
    snap = await autopilot.snapshot(probe_cid)
    assert snap is not None
    dial_sweep: dict[str, dict] = {}
    for lvl in (0, 1, 2, 3, 10):
        cands = autopilot._candidates([snap], {"cases": {}, "stats": {}}, autonomy=lvl, llm_left=50)
        dial_sweep[str(lvl)] = {
            "eligible_count": len(cands),
            "eligible_ks": sorted({c["ks"].name for c in cands}),
        }

    print("[2/3] Running min / default / max_ungated arms...", flush=True)
    arms = {
        "min": await _run_arm("min", autonomy=1, falsification=False, voi_min=0.70, volume_cap=True),
        "default": await _run_arm("default", autonomy=3, falsification=False, voi_min=0.35, volume_cap=True),
        "max_ungated": await _run_arm("max_ungated", autonomy=10, falsification=True, voi_min=0.0, volume_cap=False),
    }

    print("[3/3] Checking clean control at max_ungated...", flush=True)
    clean = await create_case(f"sweep:clean:{uuid.uuid4().hex[:8]}", "Clean control check", case_type="debug")
    mock_client = MagicMock()
    mock_client.is_available = True
    mock_client.resolve_repo_id.return_value = "eval-repo-id"
    mock_client.find_findings.return_value = [
        {"severity": "CRITICAL", "title": "Unrelated eval() in legacy", "file_path": "scripts/legacy.py"}
    ]
    set_autonomy_level(10)
    try:
        with patch("case_engine.repointel_client.RepoIntelClient", return_value=mock_client):
            clean_exam = await run_self_examination(clean.case_id, repo="eval-repo", angle="code_reality")
    finally:
        set_autonomy_level(0)

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database_url_tail": os.getenv("DATABASE_URL", "").rsplit("/", 1)[-1],
        "autonomy_dial_sweep": dial_sweep,
        "arms": arms,
        "clean_control_at_max": {
            "status": clean_exam.get("status"),
            "confirmed_doubt": clean_exam.get("confirmed_doubt"),
        },
    }


def main() -> None:
    _guard()
    res = asyncio.run(run_sweep())
    OUT.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = OUT / f"card_sweep_{ts}.json"
    out_path.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {out_path}")
    print("Dial sweep:")
    for lvl, info in res["autonomy_dial_sweep"].items():
        print(f"  AUTONOMY={lvl}: {info['eligible_count']} KS -> {info['eligible_ks']}")
    print("Arms:")
    for name, info in res["arms"].items():
        print(
            f"  {name}: eligible={info['eligible_ks_count']}, "
            f"actions={info['actions_total']} ({info['actions_by_status']}), "
            f"ws={info['workspace_items']}, spam20={info['spam_20_claims_progress']} vs pred1={info['epistemic_1_pred_progress']}"
        )
    print(f"Clean control at max_ungated: {res['clean_control_at_max']}", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
