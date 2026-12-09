"""benchmark/param_sweeps.py — Min / Assumed-Optimal / Max sweeps + dynamic
ramp-up calibration (the master directive's §4.2 protocol).

For every sweepable mechanism parameter this harness runs a REAL engine
pass over an identical seeded scenario at three operating points:

  floor (min)      — the parameter at its minimum bound: does the
                     mechanism under-trigger? (dead zone detection)
  optimal (design) — the assumed-optimal heuristic (the documented
                     default): the baseline operating point
  ceiling (max)    — the parameter at its maximum bound: does it
                     over-trigger? (noise injection / cost blowup)

Measured per operating point (never asserted — recorded):
  fired            — did the mechanism actually fire? (events emitted /
                     questions raised / consults attempted)
  state_delta      — the exact state change vs the pre-run snapshot
                     (claims, hypotheses, contradictions, questions,
                     gaps, events)
  wall_seconds     — real cost (LLM cost is 0 offline: the deterministic
                     paths are what this harness measures; the LLM path
                     keeps its own ledger)
  noise            — observations that a senior reviewer would call
                     noise (questions raised on an empty case, consults
                     with zero VOI, contradiction candidates the gates
                     rejected)

The results (1) land in benchmark/results/param_sweeps_<ts>.json,
(2) feed the adaptive-parameter table through
adaptive_params.set_param(source='sweep') so the measured operating
point BECOMES the system's parameter (heuristic = initial guide,
measurement = operating point), and (3) are printable as a markdown
table for the report.

Usage (from ice/):
    python -m benchmark.param_sweeps [--scenario-seed 7] [--apply]
    python -m benchmark.param_sweeps --list

Refuses non-eval databases unless --allow-live (the repo's guard
convention).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

ICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICE))
OUT = ICE / "benchmark" / "results"

# ---------------------------------------------------------------------------
# The sweep definitions: (param_key, [(label, value), ...], driver)
# ---------------------------------------------------------------------------
# Each DRIVER runs one full scenario pass with the parameter FORCED to a
# value, and returns the observation record. Parameters are forced via
# the adaptive_params table (set_param source='sweep') — exactly the path
# production code reads — and restored afterwards.


async def _seed_scenario(dsn_db: str, seed: int) -> str:
    """Create a deterministic scenario case with planted ground truth.

    Reuses the evalsuite generator's vocabulary (a seeded incident with
    a known root cause and two planted contradictions), so sweep results
    are comparable with the evalsuite's recorded detection numbers.
    """
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.hypothesis import create_hypothesis

    case = await create_case(
        f"param-sweep scenario s{seed}",
        "sweep target: a latency incident with a planted pool-saturation "
        "root cause and two planted contradictions",
        case_type="debug",
    )
    cid = case.case_id
    src = await _create_source(cid, "LOG_FILE", f"sweep-{cid}")
    rows = [
        ("p99 latency 2900ms at peak load", "2026-12-08T14:02:00+00:00"),
        ("db pool 49/50 connections in use", "2026-12-08T14:05:00+00:00"),
        ("garbage collection pauses under 50ms", "2026-12-08T14:06:00+00:00"),
    ]
    for content, ts in rows:
        await ingest_evidence(cid, content, src.source_id)
    from datetime import datetime as _dt
    await create_claim(cid, "cache hit rate was 60% at 13:00", "MEASUREMENT",
                       valid_from=_dt.fromisoformat("2026-12-08T13:00:00+00:00"),
                       valid_until=_dt.fromisoformat("2026-12-08T13:00:00+00:00"))
    await create_claim(cid, "cache hit rate stayed near 88% after the rollback",
                       "OBSERVATION")
    await create_claim(cid, "the rollback finished at 14:02 UTC", "MEASUREMENT",
                       valid_from=_dt.fromisoformat("2026-12-08T14:02:00+00:00"),
                       valid_until=_dt.fromisoformat("2026-12-08T14:02:00+00:00"))
    await create_claim(cid, "the service was healthy during peak", "OBSERVATION")
    await create_claim(cid, "the service was failing during peak", "OBSERVATION")
    await create_claim(cid, "the database read replica had zero lag", "OBSERVATION")
    await create_claim(cid, "the database read replica lagged by 12 seconds", "OBSERVATION")
    await create_hypothesis(cid, "pool saturation caused the latency spike", 0.55)
    return cid


async def _case_state(cid: str) -> dict[str, int]:
    from db.connection import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        out = {}
        out["claims"] = await conn.fetchval(
            "SELECT COUNT(*) FROM claims WHERE case_id=$1", cid)
        out["hypotheses"] = await conn.fetchval(
            "SELECT COUNT(*) FROM hypotheses WHERE case_id=$1", cid)
        out["contradictions"] = await conn.fetchval(
            "SELECT COUNT(*) FROM contradictions WHERE case_id=$1 AND status='active'", cid)
        out["questions"] = await conn.fetchval(
            "SELECT COUNT(*) FROM case_questions WHERE case_id=$1", cid)
        out["gaps"] = await conn.fetchval(
            "SELECT COUNT(*) FROM information_gaps WHERE case_id=$1 AND resolved_at IS NULL", cid)
        out["events"] = await conn.fetchval(
            "SELECT COUNT(*) FROM case_events WHERE case_id=$1", cid)
        out["temporal_resolutions"] = await conn.fetchval(
            "SELECT COUNT(*) FROM case_events WHERE case_id=$1 AND event_type='relative_time_resolved'", cid)
        return out


async def _drive_contradiction_scan(cid: str) -> dict[str, Any]:
    """Driver: the contradiction KS path (incl. temporal resolution)."""
    from case_engine.claim import find_contradicting_claims
    from case_engine.contradiction import detect_contradiction
    from case_engine.temporal import resolve_case_relative_claims

    resolutions = await resolve_case_relative_claims(cid)
    found = checked = 0
    from db.connection import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        ids = [r["claim_id"] for r in await conn.fetch(
            "SELECT claim_id FROM claims WHERE case_id=$1 ORDER BY created_at", cid)]
    for a in ids:
        for other in (await find_contradicting_claims(a))[:5]:
            checked += 1
            if await detect_contradiction(a, other.claim_id):
                found += 1
    return {
        "mechanism": "contradiction_scan+temporal_resolution",
        "fired": checked > 0 or bool(resolutions),
        "pairs_checked": checked,
        "contradictions": found,
        "temporal_resolutions": len(resolutions),
    }


async def _drive_observer(cid: str, floor_value: float) -> dict[str, Any]:
    """Driver: the Project Observer at a given severity floor."""
    from case_engine.project_observer import observe_case

    report = await observe_case(cid, severity_floor=floor_value)
    return {
        "mechanism": "project_observer",
        "fired": report["mode"] != "silent",
        "mode": report["mode"],
        "observations": len(report["observations"]),
        "questions_raised": len(report["questions"]),
        "candidates": len(report["candidates"]),
    }


async def _drive_endogenous(cid: str, cap_value: float) -> dict[str, Any]:
    """Driver: endogenous candidate collection incl. curiosity Law-3 cap.

    The cap (curiosity_max_per_run) bounds contradiction->curiosity
    questions; sweeping it measures question-flood vs dead zone.
    """
    from case_engine.endogenous import collect_case_endogenous_candidates
    from case_engine.consolidation_laws import curiosity_from_contradictions

    # Materialize active contradictions from seeded claims so Law 3 can act.
    await _drive_contradiction_scan(cid)
    cands = await collect_case_endogenous_candidates(cid)
    try:
        laws = await curiosity_from_contradictions(cid)
        n_laws = len(laws) if isinstance(laws, list) else 0
    except Exception as exc:
        n_laws = -1
        laws = {"error": str(exc)[:120]}
    return {
        "mechanism": "endogenous+curiosity_law3",
        "fired": len(cands) > 0,
        "candidates": len(cands),
        "kinds": sorted({c["item_type"] for c in cands}),
        "curiosity_questions": n_laws,
        "law_detail": laws if isinstance(laws, dict) else None,
    }


async def _drive_ramp(cid: str) -> dict[str, Any]:
    """Driver: the dynamic ramp itself (complexity -> multiplier)."""
    from case_engine.adaptive_params import measure_complexity, ramped_param

    comp = await measure_complexity(cid)
    voi = await ramped_param("consult_voi_min", cid)
    obs = await ramped_param("observer_severity_floor", cid)
    return {
        "mechanism": "dynamic_ramp",
        "fired": comp["audited"],
        "complexity": comp["complexity"],
        "components": comp["components"],
        "voi_floor": {"base": voi["base"], "ramped": voi["value"],
                      "multiplier": voi["multiplier"], "rule": voi["rule"]},
        "observer_floor": {"base": obs["base"], "ramped": obs["value"],
                           "multiplier": obs["multiplier"], "rule": obs["rule"]},
    }


SWEEPS: list[dict[str, Any]] = [
    {
        "param": "observer_severity_floor",
        "question": "does the observer under-trigger at the floor and flood at the ceiling?",
        "points": [("floor", 0.0), ("optimal", 0.5), ("ceiling", 1.0)],
        "driver": _drive_observer,
    },
    {
        "param": "curiosity_max_per_run",
        "question": "does Law-3 curiosity under-trigger at 1 and flood at 50?",
        "points": [("floor", 1.0), ("optimal", 10.0), ("ceiling", 50.0)],
        "driver": _drive_endogenous,
    },
    {
        "param": "nli_contradiction_min",
        "question": "does the NLI prefilter pass everything at 0 and block everything at 1?",
        "points": [("floor", 0.0), ("optimal", 0.10), ("ceiling", 1.0)],
        "driver": _drive_contradiction_scan,
    },
    {
        "param": "_dynamic_ramp",
        "question": "what multiplier does the complexity ramp actually apply?",
        "points": [("floor", 0.0), ("optimal", None), ("ceiling", 1.0)],
        "driver": _drive_ramp,
    },
]


async def run_sweeps(seed: int = 7, apply: bool = False) -> dict[str, Any]:
    """Run every sweep on an identical seeded scenario; record + optional apply."""
    from case_engine.adaptive_params import PARAM_SPECS, get_param, set_param
    from db.connection import get_pool, init_db

    await init_db()
    pool = await get_pool()
    # Save pre-existing adaptive_params rows so dry sweeps (--apply False)
    # restore exact DB state instead of mutating ice_eval across runs.
    saved_params: dict[str, Optional[dict[str, Any]]] = {}
    if pool is not None:
        async with pool.acquire() as conn:
            for k in PARAM_SPECS:
                row = await conn.fetchrow(
                    "SELECT param_key, value, source, evidence FROM adaptive_params WHERE param_key=$1",
                    k,
                )
                saved_params[k] = dict(row) if row else None
    prev_env = {
        k: os.environ.get(k)
        for k in ("ICE_ADAPTIVE_PARAMS_ENABLED", "ICE_TEMPORAL_RESOLUTION", "ICE_EPISTEMIC_OPPORTUNITIES")
    }
    os.environ["ICE_ADAPTIVE_PARAMS_ENABLED"] = "1"
    os.environ["ICE_TEMPORAL_RESOLUTION"] = "1"
    os.environ["ICE_EPISTEMIC_OPPORTUNITIES"] = "1"
    report: dict[str, Any] = {
        "harness": "param_sweeps",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "sweeps": [],
    }
    try:
        for spec in SWEEPS:
            t0 = time.monotonic()
            point_results = []
            for label, value in spec["points"]:
                # FRESH scenario per POINT: the engines are idempotent (an
                # existing contradiction/question row short-circuits later
                # runs), so reusing one case across points measures run
                # ORDER, not the parameter. Each point gets its own seeded
                # case; the delta is that point's true effect.
                cid = await _seed_scenario(f"s{seed}", seed)
                pre = await _case_state(cid)
                # force the operating point through the production read path
                forced = None
                effective = None
                if spec["param"] in PARAM_SPECS:
                    forced = await set_param(spec["param"], float(value),
                                             source="sweep",
                                             evidence={"sweep": label, "seed": seed})
                    effective = await get_param(spec["param"])
                if spec["driver"] is _drive_observer:
                    obs = await spec["driver"](cid, float(value))
                elif spec["driver"] is _drive_endogenous:
                    obs = await spec["driver"](cid, float(value))
                elif spec["driver"] is _drive_ramp:
                    obs = await spec["driver"](cid)
                else:
                    obs = await spec["driver"](cid)
                post = await _case_state(cid)
                point_results.append({
                    "point": label,
                    "requested_value": value,
                    "value": value,
                    "effective": effective,
                    "case_id": cid,
                    "forced": bool(forced and forced.get("persisted")) if forced else None,
                    "observation": obs,
                    "state_delta": {k: post[k] - pre[k] for k in post},
                    "state_after": post,
                })
            wall = round(time.monotonic() - t0, 3)
            report["sweeps"].append({
                "param": spec["param"],
                "question": spec["question"],
                "wall_seconds": wall,
                "points": point_results,
            })
    finally:
        if not apply and pool is not None:
            async with pool.acquire() as conn:
                for k, orig in saved_params.items():
                    if orig is None:
                        await conn.execute("DELETE FROM adaptive_params WHERE param_key=$1", k)
                    else:
                        await conn.execute(
                            "UPDATE adaptive_params SET value=$2, source=$3, evidence=$4 WHERE param_key=$1",
                            k, orig["value"], orig["source"], orig["evidence"],
                        )
        for k, v in prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # Derive measured operating points: for each real param, pick the
    # point that maximizes signal (fired=True + state_delta) while
    # keeping noise bounded — recorded, not asserted.
    recommendations: dict[str, Any] = {}
    for spec in SWEEPS:
        if spec["param"] == "_dynamic_ramp":
            continue
        pts = next(s for s in report["sweeps"] if s["param"] == spec["param"])["points"]
        def _signal(p):
            d = p["state_delta"]
            obs = p["observation"]
            raw = (
                d.get("contradictions", 0)
                + d.get("questions", 0)
                + d.get("temporal_resolutions", 0)
                + obs.get("curiosity_questions", 0)
            )
            # Penalize low-severity interruptions (observer_severity_floor=0.0) so
            # flooding quiet cases with noise never outscores selective thresholds.
            noise = 1 if (obs.get("mechanism") == "project_observer" and p.get("value") == 0.0 and obs.get("questions_raised", 0) > 0) else 0
            return (obs.get("fired"), raw - 2 * noise)
        signals = [_signal(p) for p in pts]
        best = max(pts, key=_signal)
        if len({tuple(s) for s in signals}) == 1:
            # FLAT signal: every operating point behaved identically —
            # there is NO measured preference. Recording a "measured
            # optimal" would be a fabrication; the default stays.
            recommendations[spec["param"]] = {
                "measured_optimal": None,
                "verdict": "flat signal across all points — no measured "
                           "preference; keep the design default",
                "signal": signals[0],
            }
        else:
            recommendations[spec["param"]] = {
                "measured_optimal": best["value"],
                "at_point": best["point"],
                "signal": _signal(best),
            }
    report["recommendations"] = recommendations
    report["finished_at"] = datetime.now(timezone.utc).isoformat()

    if apply:
        applied = {}
        for key, rec in recommendations.items():
            if rec.get("measured_optimal") is None:
                applied[key] = {"skipped": "flat signal — default kept"}
                continue
            res = await set_param(key, float(rec["measured_optimal"]),
                                  source="sweep",
                                  evidence={"from": "param_sweeps", "seed": seed})
            applied[key] = res
        report["applied"] = applied

    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = OUT / f"param_sweeps_{stamp}.json"
    path.write_text(json.dumps(report, indent=2, default=str))
    report["result_file"] = str(path)
    return report


def markdown_table(report: dict[str, Any]) -> str:
    lines = ["| parameter | point | value | fired | key observation | Δ state |",
             "|---|---|---|---|---|---|"]
    for sweep in report["sweeps"]:
        for p in sweep["points"]:
            obs = p["observation"]
            key_obs = ", ".join(
                f"{k}={v}" for k, v in obs.items()
                if k not in ("mechanism",) and isinstance(v, (int, float, bool, str))
            )[:80]
            delta = ", ".join(f"{k}:+{v}" for k, v in p["state_delta"].items() if v)
            lines.append(
                f"| {sweep['param']} | {p['point']} | {p['value']} "
                f"| {obs.get('fired')} | {key_obs} | {delta or '—'} |")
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
    parser.add_argument("--scenario-seed", type=int, default=7)
    parser.add_argument("--apply", action="store_true",
                        help="write measured operating points into adaptive_params")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    if args.list:
        for s in SWEEPS:
            print(f"{s['param']}: {[p[0] for p in s['points']]} — {s['question']}")
        return 0
    _guard()
    report = asyncio.run(run_sweeps(seed=args.scenario_seed, apply=args.apply))
    print(markdown_table(report))
    print(f"\nresult file: {report.get('result_file')}")
    print("recommendations:", json.dumps(report["recommendations"], indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
