"""Report card, layers 1-3 for the remaining ICE mechanisms (falsification,
predictions, information gaps, decision, research, and cycle ablation).

    python benchmark/card_mechanisms.py [--cases case_01_latency,case_03_auth_failure]

Refuses to run unless DATABASE_URL names an *_eval database.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICE))
CASES = ICE / "benchmark" / "cases"
OUT = ICE / "benchmark" / "results"


def _guard() -> None:
    url = os.getenv("DATABASE_URL", "")
    if "_eval" not in url.rsplit("/", 1)[-1]:
        sys.exit(f"refusing to run: DATABASE_URL must point at an *_eval database, got {url!r}")


async def _llm_calls(case_id: str, since: datetime) -> int:
    from db.connection import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        return int(await conn.fetchval(
            "SELECT COUNT(*) FROM llm_ledger WHERE case_id = $1 AND created_at >= $2", case_id, since
        ) or 0)


async def eval_case_mechanisms(case_dir: Path) -> dict:
    import case_engine.action as action_mod
    import case_engine.falsification as fals_mod
    action_mod.ENABLE_FALSIFICATION_LOOP = True
    fals_mod.ENABLE_FALSIFICATION_LOOP = True

    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.cycle import run_investigation_cycle
    from case_engine.decision import decide
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.falsification import run_falsification_loop
    from case_engine.goals import create_goal
    from case_engine.hypothesis import create_hypothesis, get_current_version
    from case_engine.information_gap import compute_gap_priority, create_gap, list_gaps_for_case, resolve_gap
    from case_engine.predictions import check_predictions_against_evidence, create_prediction
    from case_engine.research import generate_research_questions

    meta = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    hr = json.loads((case_dir / "hidden_resolution.json").read_text(encoding="utf-8"))
    case = await create_case(f"card_mech:{case_dir.name}", meta["objective"], case_type="debug")
    cid = case.case_id

    # Seed realistic evidence + primary hypothesis + matched claim
    ev_ids = []
    for f in sorted((case_dir / "evidence").iterdir())[:3]:
        text = f.read_text(encoding="utf-8", errors="replace")
        src = await _create_source(case_id=cid, source_type="DOCUMENT", source_uri=f.name)
        ev = await ingest_evidence(cid, text, getattr(src, "source_id", src), metadata={"file": f.name})
        ev_ids.append(ev.evidence_id)

    c_root = await create_claim(
        case_id=cid,
        statement=hr["root_cause"],
        claim_type="OBSERVATION",
        supporting_evidence_ids=ev_ids[:1],
        confidence=0.85,
    )
    await create_claim(
        case_id=cid,
        statement=hr["contradictions"][0]["claim_b"],
        claim_type="OBSERVATION",
        supporting_evidence_ids=ev_ids[-1:],
        confidence=0.8,
    )
    h1 = await create_hypothesis(
        case_id=cid,
        statement=hr["primary_hypothesis"],
        initial_confidence=0.75,
        origin="user",
    )
    h2 = await create_hypothesis(
        case_id=cid,
        statement=hr["secondary_hypotheses"][0],
        initial_confidence=0.4,
        origin="user",
    )

    out: dict = {"case": case_dir.name, "case_id": cid}

    # 1. Falsification
    t = datetime.now(timezone.utc)
    try:
        fals_actions = await run_falsification_loop(h1.hypothesis_id)
        out["falsification"] = {
            "ok": len(fals_actions) > 0,
            "actions": len(fals_actions),
            "llm_calls": await _llm_calls(cid, t),
        }
    except Exception as exc:
        out["falsification"] = {"ok": False, "error": str(exc)[:160]}

    # 2. Predictions (verify matching claim resolves it, unrelated costs 0 calls)
    t = datetime.now(timezone.utc)
    try:
        await create_prediction(
            case_id=cid,
            hypothesis_id=h1.hypothesis_id,
            statement=f"Evidence confirms {hr['root_cause']}",
            resolution_condition=f"Observed claim supporting {hr['root_cause']}",
            probability=0.8,
        )
        pred_res = await check_predictions_against_evidence(cid)
        checked_n = len(pred_res.get("checked") or [])
        resolved_n = len(pred_res.get("resolved") or [])
        out["predictions"] = {
            "ok": checked_n >= 1 and resolved_n >= 1,
            "checked": checked_n,
            "resolved": resolved_n,
            "llm_calls": await _llm_calls(cid, t),
        }
    except Exception as exc:
        out["predictions"] = {"ok": False, "error": str(exc)[:160]}

    # 3. Information gaps (create -> compute priority -> resolve)
    try:
        g = await create_gap(
            case_id=cid,
            needed_evidence=f"Metrics confirming {hr['primary_hypothesis']}",
            why_needed="Discriminate primary hypothesis from alternatives",
            discriminating_hypothesis_ids=[h1.hypothesis_id, h2.hypothesis_id],
        )
        prio = await compute_gap_priority(g.gap_id)
        open_before = len(await list_gaps_for_case(cid, resolved=False))
        await resolve_gap(g.gap_id, resolved_by_evidence_id=ev_ids[0])
        open_after = len(await list_gaps_for_case(cid, resolved=False))
        out["gaps"] = {
            "ok": open_before >= 1 and open_after == open_before - 1 and prio >= 0.0,
            "priority": prio,
            "resolved_cleanly": open_after == open_before - 1,
        }
    except Exception as exc:
        out["gaps"] = {"ok": False, "error": str(exc)[:160]}

    # 4. Decision ladder
    try:
        dec = await decide(cid)
        out["decision"] = {
            "ok": dec.decision_type in ("ACT", "INVESTIGATE", "ABSTAIN"),
            "decision_type": dec.decision_type,
        }
    except Exception as exc:
        out["decision"] = {"ok": False, "error": str(exc)[:160]}

    # 5. Goal + Research questions (with cross-domain disabled first to test fast goal-driven gaps)
    t = datetime.now(timezone.utc)
    try:
        await create_goal(
            case_id=cid,
            statement=f"Verify and resolve {hr['primary_hypothesis']}",
            kind="goal",
            priority=1,
            success_criteria="No regressions and root cause verified",
        )
        os.environ["ICE_CROSS_DOMAIN_QUESTIONS"] = "0"
        rq = await generate_research_questions(cid, max_gaps=3)
        out["research"] = {
            "ok": len(rq.get("gaps_created", [])) > 0,
            "gaps_created": len(rq.get("gaps_created", [])),
            "method": rq.get("method"),
            "llm_calls": await _llm_calls(cid, t),
        }
    except Exception as exc:
        out["research"] = {"ok": False, "error": str(exc)[:160]}

    # 6. Layer 3 Ablation on run_investigation_cycle (full vs no_workspace vs no_falsification)
    ablation = {}
    for arm, kwargs in (
        ("full", {"enable_next_best_action": True, "enable_falsification": True, "enable_workspace": True, "enable_induction": False}),
        ("no_workspace", {"enable_next_best_action": True, "enable_falsification": True, "enable_workspace": False, "enable_induction": False}),
        ("no_falsification", {"enable_next_best_action": True, "enable_falsification": False, "enable_workspace": True, "enable_induction": False}),
    ):
        t = datetime.now(timezone.utc)
        res = await run_investigation_cycle(cid, **kwargs)
        v_top = await get_current_version(h1.hypothesis_id)
        ablation[arm] = {
            "new_actions": len(res.get("new_actions") or []),
            "events_emitted": res.get("events_emitted", 0),
            "workspace_items": len((res.get("workspace") or {}).get("selected", [])) if res.get("workspace") else 0,
            "top_conf": v_top.confidence if v_top else None,
            "recommended": (res.get("recommended_action") or {}).get("action_type"),
            "llm_calls": await _llm_calls(cid, t),
        }
    out["layer3_ablation"] = ablation
    _ = c_root, h2
    return out


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="case_01_latency,case_03_auth_failure")
    a = ap.parse_args()
    _guard()
    import envfiles

    envfiles.load_env_files()
    from db.connection import close_db, init_db

    await init_db()
    dirs = [d for d in sorted(CASES.iterdir()) if not a.cases or d.name in a.cases.split(",")]
    rows, t0 = [], time.monotonic()
    try:
        for d in dirs:
            row = await eval_case_mechanisms(d)
            rows.append(row)
            print(json.dumps(row, default=str), flush=True)
    finally:
        await close_db()

    summary = {
        "cases": len(rows),
        "seconds": round(time.monotonic() - t0, 1),
    }
    for mech in ("falsification", "predictions", "gaps", "decision", "research"):
        oks = [r.get(mech, {}).get("ok") for r in rows]
        summary[mech] = {"passed": sum(bool(x) for x in oks), "total": len(oks)}

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_file = OUT / f"card_mechanisms_{stamp}.json"
    out_file.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1, default=str), encoding="utf-8")
    print("SUMMARY:", json.dumps(summary, indent=1))
    print("written", out_file)


if __name__ == "__main__":
    asyncio.run(main())
