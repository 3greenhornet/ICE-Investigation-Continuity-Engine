#!/usr/bin/env python
"""scripts/ci2_live_observer.py — the CI-2 live pass (2026-12-09).

The first CREDENTIALED generative-observer run in the project's history:
ICE asks itself an open question about its own codebase through a
DPP-sampled perspective, with RepoIntel refereeing every observation
against code before it counts.

Needs in the environment:
  NVIDIA_NIM_API_KEY (or any provider key the llm.py chain honours)
  DATABASE_URL        (a migrated Postgres DB; the dogfood uses ice_cognitive)
  REPOINTEL_BACKEND   (path to Repo-Intel/backend; default ../Repo-Intel/backend)
  REPOINTEL_EVENT_LEDGER=1  (the versioned feed records the index events)

No key -> honest exit 2. Every step is timed and recorded to
benchmark/results/ci2_live_<ts>.json; failures are recorded, never swallowed.
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ICE_PKG = Path(__file__).resolve().parent.parent          # .../ice
REPO_ROOT = ICE_PKG.parent                                 # the ICE repo working tree
OUT = ICE_PKG / "benchmark" / "results"


def _p(msg: str) -> None:
    print(f"  {msg}", flush=True)


async def main() -> int:
    if not os.getenv("NVIDIA_NIM_API_KEY") and not any(
        os.getenv(k) for k in (
            "GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
            "COHERE_API_KEY", "MISTRAL_API_KEY", "CLOUDFLARE_API_KEY",
        )
    ):
        print("ci2_live: no LLM credentials in the environment; honest exit")
        return 2

    backend = Path(os.getenv("REPOINTEL_BACKEND",
                             str(REPO_ROOT.parent / "Repo-Intel" / "backend")))
    if not backend.exists():
        print(f"ci2_live: RepoIntel backend not found at {backend}")
        return 2
    sys.path.insert(0, str(ICE_PKG))
    sys.path.insert(0, str(backend))

    log: dict = {"started_at": datetime.now(timezone.utc).isoformat(),
                 "steps": []}

    # ---- 1. index ICE's own repo into RepoIntel (the ledger records it) ----
    t0 = time.monotonic()
    from app.main import get_pipelines

    phase1, _ = get_pipelines()
    db_path = str(getattr(phase1.db, "db_path", ""))
    os.environ.setdefault("REPOINTEL_DB", db_path)
    report = await asyncio.to_thread(
        phase1.build_knowledge, str(REPO_ROOT), "main", None, None, False,
    )
    rid = (report.get("repo_id") or "") or str(
        report.get("repo_url", "").rstrip("/").split("/")[-1]
    )
    log["steps"].append({
        "step": "index_ice_repo", "ok": True,
        "seconds": round(time.monotonic() - t0, 1),
        "repo_id": rid, "db_path": db_path,
        "findings": (report.get("phases", {}).get("analysis", {}) or {}).get("findings"),
    })
    _p(f"indexed ICE's own repo as {rid!r} in {time.monotonic()-t0:.1f}s")

    # ---- 2. the repo-scoped case + real goals + real evidence ----
    from case_engine.case import create_case
    from case_engine.goals import create_goal
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.claim import create_claim

    case = await create_case(
        title=f"RepoIntel: {rid}",
        objective="Make the observer notice what nobody asked about, and make "
                  "every noticing change what happens next",
        case_type="debug",
    )
    cid = case.case_id
    for stmt, kind in (
        ("close the information-flow loop: one mechanism's output must change "
         "another's input, measurably", "quality_objective"),
        ("make unprompted noticings compound: interests from patterns, "
         "briefings from interests", "quality_objective"),
        ("keep one reward signal: no private learners", "quality_objective"),
        ("broaden common sense beyond operational concerns", "quality_objective"),
    ):
        await create_goal(cid, stmt, kind=kind, clarity_level=3)
    src = await _create_source(cid, "CODE_REPO", rid)
    ev = await ingest_evidence(
        cid,
        "COLLABORATIVE_INTELLIGENCE_PLAN.md excerpt: CI-2 is the generative "
        "observer — the knowledge source the system has never had. On its own "
        "trigger, with the whole project in view, ask the LLM an open question "
        "no template contains, through a DPP-sampled perspective; every "
        "observation must bind to evidence or stay speculative with its "
        "discriminating test. Silence is a valid, recorded outcome.",
        src.source_id,
    )
    for i, s in enumerate((
        "the observer builds candidates that the attention pass never collected",
        "the commonsense probe verified questions against a broken call for three passes",
        "learners kept private state until the shared ledger became the only reward",
    )):
        await create_claim(cid, s, "OBSERVATION", supporting_evidence_ids=[ev.evidence_id])
    log["steps"].append({"step": "case_setup", "ok": True, "case_id": cid,
                         "repo": rid})
    _p(f"case {cid} ready (repo {rid!r})")

    # ---- 3. three generative passes (perspectives vary; dedup proves itself) ----
    from case_engine.generative_observer import observe_generatively

    passes, latencies = [], []
    for i in range(3):
        t0 = time.monotonic()
        rep = await observe_generatively(cid, repo=rid, max_observations=5)
        dt = time.monotonic() - t0
        latencies.append(dt)
        passes.append(rep)
        _p(
            f"pass {i+1}: {rep['status']} via {str(rep.get('perspective',''))[:44]}… "
            f"({dt:.1f}s; obs={rep.get('observations',0)}, grounded={rep.get('grounded',0)}, "
            f"speculative={rep.get('speculative',0)}, human={rep.get('human_decisions',0)}, "
            f"admitted_new={rep.get('admitted_new',0)})"
        )
        await asyncio.sleep(1.0)  # be polite to the free tier

    lat_sorted = sorted(latencies)
    stats = {
        "n": len(lat_sorted),
        "min_s": round(lat_sorted[0], 2),
        "p50_s": round(statistics.median(lat_sorted), 2),
        "max_s": round(lat_sorted[-1], 2),
    }
    log["steps"].append({"step": "generative_passes", "ok": True,
                         "latency": stats, "passes": [
        {k: v for k, v in p.items() if k != "details"} for p in passes
    ]})

    # ---- 4. what landed in the record (the consumer side) ----
    from case_engine.opportunity import open_opportunities, opportunities_snapshot
    from case_engine.workspace import collect_workspace_candidates

    opps = await open_opportunities(cid, limit=20)
    snap = await opportunities_snapshot(cid)
    cand = await collect_workspace_candidates(cid)
    log["steps"].append({
        "step": "record_state", "ok": True,
        "opportunities": len(opps), "snapshot": snap,
        "attention_candidates": sum(
            1 for c in cand if str(c.get("id", "")).startswith("opportunity_")
        ),
        "sample": [
            {"classification": o["classification"], "origin": o["origin"],
             "observation": o["observation"][:140],
             "discriminating_test": (o.get("discriminating_test") or "")[:100]}
            for o in opps[:8]
        ],
    })

    # ---- 5. the f2f feed we produced while indexing (cursor paging) ----
    feed = None
    try:
        from case_engine.repointel_client import RepoIntelClient

        cl = RepoIntelClient(repo=rid)
        if cl.is_available:
            feed = cl.get_events_since(since=0, limit=10)
    except Exception as exc:
        feed = {"error": str(exc)[:200]}
    log["steps"].append({"step": "f2f_feed", "ok": feed is not None, "feed": feed})

    OUT.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = OUT / f"ci2_live_{ts}.json"
    path.write_text(json.dumps(log, indent=2, default=str))
    print(f"ci2_live: wrote {path}")
    print(
        f"SUMMARY: {len(opps)} noticings recorded, "
        f"{stats['p50_s']}s p50 per pass, "
        f"attention sees {sum(1 for c in cand if str(c.get('id','')).startswith('opportunity_'))} of them"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
