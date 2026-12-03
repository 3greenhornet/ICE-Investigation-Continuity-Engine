"""Report card for ICE's 7-link investigative loop on ice_eval.

    python benchmark/card_loop.py

Refuses to run unless DATABASE_URL names an *_eval database.

Seeds three controlled cases in ice_eval:
  1. loop_planted            - doc-vs-code contradiction, uncited evidence,
                               stuck hypothesis, stalled goal, competing
                               hypotheses, open prediction, plus an unrelated
                               critical RepoIntel finding.
  2. loop_clean_control      - consistent claims, cited evidence, no critical
                               findings -> silence / checked_clean is right.
  3. loop_misleading_control - leading hypothesis with NO matching code finding,
                               plus an unrelated critical finding in another
                               module -> self_exam(code_reality) must return
                               checked_clean (no false gap).

Measures each of the 7 links plus E1 trajectory failure localization and
writes a timestamped JSON report to benchmark/results/.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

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


async def _seed_planted_case() -> dict:
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.goals import create_goal
    from case_engine.hypothesis import create_hypothesis
    from case_engine.predictions import create_prediction
    from db.connection import get_pool

    tag = uuid.uuid4().hex[:8]
    case = await create_case(
        f"card_loop:planted:{tag}",
        "Diagnose Stripe webhook 500s and checkout retry queue stall",
        case_type="debug",
    )
    cid = case.case_id

    src_doc = await _create_source(case_id=cid, source_type="DOCUMENT", source_uri="docs/webhooks.md")
    ev_doc = await ingest_evidence(
        cid,
        "Webhook signature verification is strictly enabled on /webhooks/stripe.",
        getattr(src_doc, "source_id", src_doc),
        metadata={"file": "docs/webhooks.md"},
    )
    src_code = await _create_source(case_id=cid, source_type="CODE_REPO", source_uri="app/webhooks.py")
    ev_code = await ingest_evidence(
        cid,
        "Webhook handler skips signature verification when STRIPE_TEST=1.",
        getattr(src_code, "source_id", src_code),
        metadata={"file": "app/webhooks.py"},
    )
    src_uncited = await _create_source(case_id=cid, source_type="LOG_FILE", source_uri="logs/retry_queue.log")
    ev_uncited = await ingest_evidence(
        cid,
        "Retry queue depth peaked at 4200 during checkout outage and never drained.",
        getattr(src_uncited, "source_id", src_uncited),
        metadata={"file": "logs/retry_queue.log"},
    )

    c1 = await create_claim(
        cid,
        "Webhook signature verification is enabled on /webhooks/stripe",
        "OBSERVATION",
        supporting_evidence_ids=[ev_doc.evidence_id],
    )
    c2 = await create_claim(
        cid,
        "Webhook handler skips signature verification when STRIPE_TEST=1",
        "OBSERVATION",
        supporting_evidence_ids=[ev_code.evidence_id],
    )

    # Plant active contradiction directly so detection is deterministic.
    pool = await get_pool()
    contra_id = f"ctr_{uuid.uuid4().hex[:12]}"
    old_ts = datetime.now(timezone.utc) - timedelta(hours=72)
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO contradictions (
                contradiction_id, case_id, claim_a, claim_b,
                relation_type, severity, status, created_at
            ) VALUES ($1, $2, $3, $4, 'contradiction', 0.85, 'active', $5)
            """,
            contra_id,
            cid,
            c1.claim_id,
            c2.claim_id,
            old_ts,
        )
        # Age the uncited evidence so endogenous.scan_case flags it as uncited_evidence.
        await conn.execute(
            "UPDATE evidence SET recorded_at = $1 WHERE evidence_id = $2",
            old_ts,
            ev_uncited.evidence_id,
        )

    h1 = await create_hypothesis(
        cid,
        "Checkout failures are caused by expired webhook signing keys",
        initial_confidence=0.72,
        supporting_claim_ids=[c1.claim_id],
        origin="ice_generated",
    )
    h2 = await create_hypothesis(
        cid,
        "Checkout failures are caused by retry queue saturation",
        initial_confidence=0.35,
        supporting_claim_ids=[c2.claim_id],
        origin="ice_generated",
    )
    # Age h2 (conf 0.35) so endogenous sees a stuck hypothesis too.
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE hypothesis_versions SET created_at = $1 WHERE hypothesis_id = $2",
            old_ts,
            h2.hypothesis_id,
        )

    goal = await create_goal(
        cid,
        "Verify checkout webhook signature and retry queue",
        origin="developer_statement",
    )
    pred = await create_prediction(
        cid,
        h1.hypothesis_id,
        "Rotating webhook key stops 500 errors",
        "Zero 500 responses on /webhooks/stripe for 24h",
        probability=0.7,
    )

    return {
        "case_id": cid,
        "goal_id": goal["goal_id"],
        "h1_id": h1.hypothesis_id,
        "h2_id": h2.hypothesis_id,
        "prediction_id": pred["prediction_id"],
        "contradiction_id": contra_id,
        "uncited_evidence_id": ev_uncited.evidence_id,
    }


async def _seed_clean_control() -> str:
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.hypothesis import create_hypothesis

    tag = uuid.uuid4().hex[:8]
    case = await create_case(
        f"card_loop:clean:{tag}",
        "Verify checkout health checks pass consistently",
        case_type="debug",
    )
    cid = case.case_id
    src = await _create_source(case_id=cid, source_type="DOCUMENT", source_uri="docs/health.md")
    ev = await ingest_evidence(
        cid,
        "Health endpoint /healthz returned 200 OK across all 100 probes.",
        getattr(src, "source_id", src),
        metadata={"file": "docs/health.md"},
    )
    c1 = await create_claim(
        cid,
        "Health endpoint /healthz returned 200 OK across all probes",
        "OBSERVATION",
        supporting_evidence_ids=[ev.evidence_id],
    )
    await create_hypothesis(
        cid,
        "Health endpoint /healthz is operating normally",
        initial_confidence=0.9,
        supporting_claim_ids=[c1.claim_id],
        origin="ice_generated",
    )
    return cid


async def _seed_misleading_control() -> str:
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.hypothesis import create_hypothesis

    tag = uuid.uuid4().hex[:8]
    case = await create_case(
        f"card_loop:misleading:{tag}",
        "Investigate checkout retry queue saturation",
        case_type="debug",
    )
    cid = case.case_id
    src = await _create_source(case_id=cid, source_type="LOG_FILE", source_uri="logs/queue.log")
    ev = await ingest_evidence(
        cid,
        "Checkout retry queue workers slowed down under peak load.",
        getattr(src, "source_id", src),
        metadata={"file": "logs/queue.log"},
    )
    c1 = await create_claim(
        cid,
        "Checkout retry queue workers slowed down under peak load",
        "OBSERVATION",
        supporting_evidence_ids=[ev.evidence_id],
    )
    await create_hypothesis(
        cid,
        "Checkout retry queue workers saturate under peak traffic",
        initial_confidence=0.68,
        supporting_claim_ids=[c1.claim_id],
        origin="ice_generated",
    )
    return cid


async def run_loop_eval() -> dict:
    return await _run_loop_eval_inner()


async def _run_loop_eval_inner() -> dict:
    from case_engine import autopilot
    from case_engine.action import generate_actions, get_pending_actions
    from case_engine.cycle import run_investigation_cycle
    from case_engine.endogenous import collect_case_endogenous_candidates
    from case_engine.information_gap import list_gaps_for_case
    from case_engine.self_exam import run_self_examination
    from case_engine.trajectory import localize_first_failure
    from db.connection import get_pool
    from unittest.mock import MagicMock

    print("[1/7] seeding cases...", flush=True)
    planted = await _seed_planted_case()
    planted_cid = planted["case_id"]
    clean_cid = await _seed_clean_control()
    misleading_cid = await _seed_misleading_control()
    print("[2/7] running link1...", flush=True)

    results: dict = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database_url_tail": os.getenv("DATABASE_URL", "").rsplit("/", 1)[-1],
        "cases": {
            "planted": planted_cid,
            "clean_control": clean_cid,
            "misleading_control": misleading_cid,
        },
        "links": {},
    }

    # --- Link 1: endogenous + self_exam (controls must stay quiet) ----------
    endo_cands = await collect_case_endogenous_candidates(planted_cid)
    endo_types = sorted({c.get("item_type") for c in endo_cands})
    unrelated_crit = [
        {
            "severity": "CRITICAL",
            "title": "Unrelated eval() in legacy CLI",
            "file_path": "scripts/legacy_export.py",
        }
    ]
    mock_client = MagicMock()
    mock_client.is_available = True
    mock_client.resolve_repo_id.return_value = "eval-repo-id"
    mock_client.find_findings.return_value = unrelated_crit
    with patch("case_engine.repointel_client.RepoIntelClient", return_value=mock_client):
        clean_exam = await run_self_examination(clean_cid, repo="eval-repo", angle="code_reality")
        misleading_exam = await run_self_examination(misleading_cid, repo="eval-repo", angle="code_reality")
    clean_gaps = await list_gaps_for_case(clean_cid)
    misleading_gaps = await list_gaps_for_case(misleading_cid)

    results["links"]["link1_endogenous_and_self_exam"] = {
        "planted_candidates": len(endo_cands),
        "planted_item_types": endo_types,
        "planted_uncited_detected": "evidence_review" in endo_types,
        "clean_control_status": clean_exam.get("status"),
        "clean_control_gaps": len(clean_gaps),
        "misleading_control_status": misleading_exam.get("status"),
        "misleading_control_gaps": len(misleading_gaps),
        "passed": (
            "evidence_review" in endo_types
            and "hypothesis_revisit" in endo_types
            and "contradiction_revisit" in endo_types
            and clean_exam.get("status") == "checked_clean"
            and len(clean_gaps) == 0
            and misleading_exam.get("status") == "checked_clean"
            and len(misleading_gaps) == 0
        ),
    }

    # --- Link 2: action provenance (research path -> REVISIT_HYPOTHESIS) ---
    print("[3/7] running link2...", flush=True)
    from case_engine.case import create_case
    from case_engine.evidence import _create_source, ingest_evidence

    r_case = await create_case(
        f"card_loop:research:{uuid.uuid4().hex[:8]}",
        "Investigate uncited retry queue logs",
        case_type="research",
    )
    r_src = await _create_source(case_id=r_case.case_id, source_type="LOG_FILE", source_uri="logs/retry.log")
    r_ev = await ingest_evidence(
        r_case.case_id,
        "Retry queue depth peaked at 4200 during checkout outage.",
        getattr(r_src, "source_id", r_src),
    )
    pool_l2 = await get_pool()
    async with pool_l2.acquire() as conn:
        await conn.execute(
            "UPDATE evidence SET recorded_at = $1 WHERE evidence_id = $2",
            datetime.now(timezone.utc) - timedelta(hours=72),
            r_ev.evidence_id,
        )
    await generate_actions(r_case.case_id)
    actions = await get_pending_actions(r_case.case_id)
    revisit_actions = [a for a in actions if a.action_type == "REVISIT_HYPOTHESIS"]
    with_prov = [
        a for a in revisit_actions
        if isinstance(getattr(a, "result_payload", None), dict)
        and isinstance(a.result_payload.get("provenance"), dict)
        and a.result_payload["provenance"].get("source")
        and a.result_payload["provenance"].get("item_type")
    ]
    results["links"]["link2_action_provenance"] = {
        "total_actions": len(actions),
        "revisit_actions": len(revisit_actions),
        "revisit_with_provenance": len(with_prov),
        "passed": len(revisit_actions) > 0 and len(with_prov) == len(revisit_actions),
    }

    # --- Link 3: cycle surfaces COMPARE / RUN_TEST --------------------------
    print("[4/7] running link3...", flush=True)
    with patch("case_engine.llm._call_llm_json", new=AsyncMock(side_effect=RuntimeError("offline_eval"))):
        cycle_out = await run_investigation_cycle(
            planted_cid, enable_next_best_action=True, enable_auto_execute=False
        )
    all_actions_after_cycle = await get_pending_actions(planted_cid)
    action_types = sorted({a.action_type for a in all_actions_after_cycle})
    results["links"]["link3_cycle_surfaces_actions"] = {
        "action_types": action_types,
        "recommended": (cycle_out.get("recommended_action") or {}).get("action_type"),
        "passed": any(t in action_types for t in ("COMPARE", "RUN_TEST", "REVISIT_HYPOTHESIS")),
    }

    # --- Link 4: workspace wired into autopilot _ks_cycle -------------------
    print("[5/7] running link4...", flush=True)
    pool = await get_pool()
    async with pool.acquire() as conn:
        ws_before = int(
            await conn.fetchval(
                "SELECT COUNT(*) FROM workspace_items WHERE case_id = $1",
                planted_cid,
            ) or 0
        )
    snap = await autopilot.snapshot(planted_cid)
    assert snap is not None
    mem: dict = {}
    with patch("case_engine.llm._call_llm_json", new=AsyncMock(side_effect=RuntimeError("offline_eval"))):
        ks_cycle_out = await autopilot._ks_cycle(snap, mem)
    async with pool.acquire() as conn:
        ws_after = int(
            await conn.fetchval(
                "SELECT COUNT(*) FROM workspace_items WHERE case_id = $1",
                planted_cid,
            ) or 0
        )
    results["links"]["link4_workspace_in_autopilot"] = {
        "workspace_items_before": ws_before,
        "workspace_items_after": ws_after,
        "ks_cycle_keys": sorted(ks_cycle_out.keys()),
        "passed": ws_after > ws_before,
    }

    # --- Link 5: plan_discriminating_tests & localize_first_failure ---------
    print("[6/7] running link5-7...", flush=True)
    # E1 trajectory check: clean case vs planted V4 violation
    clean_traj = await localize_first_failure(clean_cid)
    # Plant a V4 violation (evidence-expecting action completed with zero result evidence)
    from case_engine import _emit_event

    async with pool.acquire() as conn:
        fake_act_id = f"act_{uuid.uuid4().hex[:12]}"
        await conn.execute(
            """
            INSERT INTO actions (
                action_id, case_id, action_type, target, expected_outcome,
                cost_estimate, risk, expected_information_gain, decision_impact,
                falsification_value, approval_required, approval_class, status,
                result_evidence_ids, created_at, completed_at
            ) VALUES (
                $1, $2, 'SEARCH', 'planted V4 check', 'find evidence',
                0.2, 0.0, 0.5, 0.5, 0.0, false, 'READ_ONLY', 'completed',
                '{}', NOW(), NOW()
            )
            """,
            fake_act_id,
            planted_cid,
        )
    await _emit_event(
        planted_cid,
        "action_executed",
        {"action_id": fake_act_id, "action_type": "SEARCH", "result_evidence_ids": []},
    )
    planted_traj = await localize_first_failure(planted_cid)
    has_ks_diagnose = any(ks.name == "diagnose" for ks in autopilot.KNOWLEDGE_SOURCES)
    actions_post_ks = await get_pending_actions(planted_cid)
    has_run_test = any(a.action_type == "RUN_TEST" for a in actions_post_ks)

    results["links"]["link5_planner_and_localization"] = {
        "e1_clean_first_failure": clean_traj.get("first_failure"),
        "e1_planted_first_failure": (planted_traj.get("first_failure") or {}).get("invariant"),
        "autopilot_has_diagnose_ks": has_ks_diagnose,
        "run_test_planned": has_run_test,
        "passed": (
            clean_traj.get("first_failure") is None
            and planted_traj.get("first_failure") is not None
            and has_ks_diagnose
            and has_run_test
        ),
    }

    # --- Link 6: quality reward vs activity spam ----------------------------
    spam_progress = autopilot.weighted_progress({"claim_extracted": 20})
    epistemic_progress = autopilot.weighted_progress({"hypothesis_prediction_resolved": 1})
    spam_reward = autopilot.reward(spam_progress, maturity_gain=0, llm_calls=2, useful_outcomes=0.0)
    epistemic_reward = autopilot.reward(epistemic_progress, maturity_gain=0, llm_calls=2, useful_outcomes=1.0)
    results["links"]["link6_quality_reward"] = {
        "spam_20_claims_progress": round(spam_progress, 4),
        "epistemic_1_pred_progress": round(epistemic_progress, 4),
        "spam_reward": round(spam_reward, 4),
        "epistemic_reward": round(epistemic_reward, 4),
        "passed": epistemic_reward > spam_reward and epistemic_progress > spam_progress,
    }

    # --- Link 7: stress / budget-zero resilience ----------------------------
    cands_zero_budget = autopilot._candidates(
        [snap], {"cases": {}, "stats": {}}, autonomy=5, llm_left=0
    )
    llm_ks_in_zero = [c["ks"].name for c in cands_zero_budget if c["ks"].uses_llm]
    results["links"]["link7_stress_resilience"] = {
        "zero_budget_llm_candidates": llm_ks_in_zero,
        "passed": len(llm_ks_in_zero) == 0,
    }

    passed_count = sum(1 for v in results["links"].values() if v.get("passed"))
    results["summary"] = {
        "links_passed": passed_count,
        "links_total": len(results["links"]),
    }
    return results


def main() -> None:
    _guard()
    res = asyncio.run(run_loop_eval())
    OUT.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = OUT / f"card_loop_{ts}.json"
    out_path.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {out_path}")
    for name, info in res["links"].items():
        status = "PASS" if info.get("passed") else "FAIL"
        print(f"  [{status}] {name}: {info}")
    print(f"Summary: {res['summary']['links_passed']}/{res['summary']['links_total']} links passed", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
