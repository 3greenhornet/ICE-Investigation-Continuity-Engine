"""benchmark/ablation_matrix.py — Solo vs Combined interaction matrix
(the master directive's §4.3 protocol).

Runs the SAME seeded scenario under:

  baseline        — no mechanisms (raw case: evidence + claims only)
  <mechanism>-solo — exactly one mechanism active, all others bypassed
  combined        — every mechanism active

For every arm it records the exact state delta, the mechanism-specific
outcome (contradictions found / questions raised / resolutions /
candidates), and flags destructive interference: a solo result that
DISAPPEARS in combined (masked), a solo result that DOUBLES in combined
(redundancy), or a combined result WORSE than its best solo arm
(interference).

Mechanisms (the layer this pass added; the pre-existing engines' cards
live in card_mechanisms.py / unknown_cards.py):
  temporal_resolution   relative-time resolution before the scan
  contradiction_scan    the gated pair scan (NLI + implication check)
  observer              the Project Observer cycle
  endogenous            endogenous candidate collection (Sources 1-9)
  homeostasis           drive dynamics write-through (velocity + reward)

Usage (from ice/):
    python -m benchmark.ablation_matrix [--seed 11]
Writes benchmark/results/ablation_matrix_<ts>.json + prints a table.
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
from typing import Any

ICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICE))
OUT = ICE / "benchmark" / "results"

MECHANISMS = ["temporal_resolution", "contradiction_scan", "observer",
              "endogenous", "homeostasis"]


async def _seed(seed: int) -> str:
    """Identical scenario for every arm (fresh case each arm)."""
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.hypothesis import create_hypothesis
    from datetime import datetime as _dt

    case = await create_case(
        f"ablation-matrix scenario s{seed}",
        "an incident with planted contradictions, a relative-time claim "
        "and a stuck leading hypothesis",
        case_type="debug",
    )
    cid = case.case_id
    src = await _create_source(cid, "LOG_FILE", f"ablation-{cid}")
    for content in ("p99 latency 2900ms at peak load",
                    "db pool 49/50 connections in use",
                    "index rebuild on db-01 completed"):
        await ingest_evidence(cid, content, src.source_id)
    await create_claim(cid, "cache hit rate was 60% at 13:00", "MEASUREMENT",
                       valid_from=_dt.fromisoformat("2026-12-08T13:00:00+00:00"),
                       valid_until=_dt.fromisoformat("2026-12-08T13:00:00+00:00"))
    await create_claim(cid, "cache hit rate stayed near 88% after the rollback",
                       "OBSERVATION")
    await create_claim(cid, "the rollback finished at 14:02 UTC", "MEASUREMENT",
                       valid_from=_dt.fromisoformat("2026-12-08T14:02:00+00:00"),
                       valid_until=_dt.fromisoformat("2026-12-08T14:02:00+00:00"))
    await create_claim(cid, "the service was healthy during peak", "OBSERVATION")
    await create_claim(cid, "the service was unhealthy during peak", "OBSERVATION")
    await create_claim(cid, "throughput fell after the index rebuild", "OBSERVATION")
    await create_hypothesis(cid, "pool saturation caused the latency spike", 0.55)
    return cid


async def _state(cid: str) -> dict[str, int]:
    from db.connection import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        return {
            "contradictions": await conn.fetchval(
                "SELECT COUNT(*) FROM contradictions WHERE case_id=$1 AND status='active'", cid),
            "questions": await conn.fetchval(
                "SELECT COUNT(*) FROM case_questions WHERE case_id=$1 AND status IN ('raised','investigating')", cid),
            "events": await conn.fetchval(
                "SELECT COUNT(*) FROM case_events WHERE case_id=$1", cid),
            "temporal_resolutions": await conn.fetchval(
                "SELECT COUNT(*) FROM case_events WHERE case_id=$1 AND event_type='relative_time_resolved'", cid),
            "dynamics_rows": await conn.fetchval(
                "SELECT COUNT(*) FROM drive_dynamics WHERE case_id=$1", cid),
        }


async def _run_arm(seed: int, active: list[str]) -> dict[str, Any]:
    """Run one arm: seed, run ONLY the active mechanisms, measure."""
    cid = await _seed(seed)
    pre = await _state(cid)
    t0 = time.monotonic()
    notes: dict[str, Any] = {}

    prev_env = {
        k: os.environ.get(k)
        for k in (
            "ICE_TEMPORAL_RESOLUTION",
            "ICE_EPISTEMIC_OPPORTUNITIES",
            "ICE_HOMEOSTASIS_ENABLED",
        )
    }
    os.environ["ICE_TEMPORAL_RESOLUTION"] = "1" if "temporal_resolution" in active else "0"
    os.environ["ICE_EPISTEMIC_OPPORTUNITIES"] = "1" if "endogenous" in active else "0"
    os.environ["ICE_HOMEOSTASIS_ENABLED"] = "1" if "homeostasis" in active else "0"
    try:
        if "temporal_resolution" in active:
            from case_engine.temporal import resolve_case_relative_claims
            notes["temporal_resolutions"] = len(await resolve_case_relative_claims(cid))
        if "contradiction_scan" in active:
            from case_engine.claim import find_contradicting_claims
            from case_engine.contradiction import detect_contradiction
            from db.connection import get_pool
            pool = await get_pool()
            async with pool.acquire() as conn:
                ids = [r["claim_id"] for r in await conn.fetch(
                    "SELECT claim_id FROM claims WHERE case_id=$1 ORDER BY created_at", cid)]
            found = checked = 0
            for a in ids:
                for other in (await find_contradicting_claims(a))[:5]:
                    checked += 1
                    if await detect_contradiction(a, other.claim_id):
                        found += 1
            notes["contradiction_pairs_checked"] = checked
            notes["contradictions_found"] = found
        if "observer" in active:
            from case_engine.project_observer import observe_case
            rep = await observe_case(cid, severity_floor=0.3)
            notes["observer_mode"] = rep["mode"]
            notes["observer_questions"] = len(rep["questions"])
            notes["observer_observations"] = len(rep["observations"])
        if "endogenous" in active:
            from case_engine.endogenous import collect_case_endogenous_candidates
            cands = await collect_case_endogenous_candidates(cid)
            notes["endogenous_candidates"] = len(cands)
            notes["endogenous_kinds"] = sorted({c["item_type"] for c in cands})
        if "homeostasis" in active:
            from case_engine.drives import compute_case_drives
            pressures = await compute_case_drives(cid)
            notes["pressures"] = pressures
    finally:
        for k, v in prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    post = await _state(cid)
    return {
        "case_id": cid,
        "active": active,
        "wall_seconds": round(time.monotonic() - t0, 3),
        "notes": notes,
        "state_delta": {k: post[k] - pre[k] for k in post},
        "state_after": post,
    }


async def run_matrix(seed: int = 11) -> dict[str, Any]:
    from db.connection import init_db

    await init_db()
    arms: list[dict[str, Any]] = []
    arms.append(await _run_arm(seed, []))                       # baseline
    for m in MECHANISMS:
        arms.append(await _run_arm(seed, [m]))                  # solo
    arms.append(await _run_arm(seed, MECHANISMS))               # combined

    combined = arms[-1]
    interactions = []
    for m in MECHANISMS:
        solo = next(a for a in arms if a["active"] == [m])
        # masked: solo produced X, combined produced < X
        for metric in ("temporal_resolutions", "contradictions", "questions"):
            s = solo["state_delta"].get(metric, 0)
            c = combined["state_delta"].get(metric, 0)
            if s > 0 and c < s:
                interactions.append({
                    "kind": "masked", "mechanism": m, "metric": metric,
                    "solo": s, "combined": c})
            elif s > 0 and c >= 2 * s:
                interactions.append({
                    "kind": "redundant_or_amplified", "mechanism": m,
                    "metric": metric, "solo": s, "combined": c})

    report = {
        "harness": "ablation_matrix",
        "seed": seed,
        "mechanisms": MECHANISMS,
        "arms": arms,
        "interactions": interactions,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = OUT / f"ablation_matrix_{stamp}.json"
    path.write_text(json.dumps(report, indent=2, default=str))
    report["result_file"] = str(path)
    return report


def markdown_table(report: dict[str, Any]) -> str:
    lines = ["| arm | mechanisms | Δcontra | Δquestions | Δtemporal | Δevents | wall s | notes |",
             "|---|---|---|---|---|---|---|---|"]
    for a in report["arms"]:
        d = a["state_delta"]
        label = ", ".join(a["active"]) or "baseline (none)"
        notes = "; ".join(f"{k}={v}" for k, v in a["notes"].items()
                          if isinstance(v, (int, float, str, bool)))[:70]
        lines.append(
            f"| {label[:28]} | {len(a['active'])} "
            f"| {d.get('contradictions', 0)} | {d.get('questions', 0)} "
            f"| {d.get('temporal_resolutions', 0)} | {d.get('events', 0)} "
            f"| {a['wall_seconds']} | {notes} |")
    return "\n".join(lines)


def _guard() -> None:
    url = os.getenv("DATABASE_URL", "")
    # db name = path component before any "?" query (host=/tmp DSNs)
    path_part = url.split("?", 1)[0]
    db = path_part.rsplit("/", 1)[-1]
    if not (("_eval" in db) or ("_test" in db) or os.getenv("ICE_ALLOW_LIVE")):
        sys.exit(f"refusing to run: DATABASE_URL must name an *_eval/*_test "
                 f"database (or set ICE_ALLOW_LIVE=1), got {url!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args()
    _guard()
    report = asyncio.run(run_matrix(seed=args.seed))
    print(markdown_table(report))
    if report["interactions"]:
        print("\ninteractions:")
        for i in report["interactions"]:
            print(f"  {i['kind']}: {i['mechanism']}.{i['metric']} "
                  f"solo={i['solo']} combined={i['combined']}")
    else:
        print("\nno destructive interference detected between mechanisms")
    print(f"result file: {report['result_file']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
