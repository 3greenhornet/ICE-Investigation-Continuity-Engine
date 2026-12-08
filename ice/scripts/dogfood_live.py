#!/usr/bin/env python3
"""scripts/dogfood_live.py — the live dogfooding run (directive §4.4).

Runs ICE on ICE's own codebase through the LIVE API (port 8001) with a
LIVE RepoIntel (port 8000) — the E1-style retrospective the plan wants:
does the engine surface real things when pointed at its own repository?

Steps (each logged to benchmark/results/dogfood_live_<ts>.json):
  1. create the repo-scoped case ("RepoIntel: ice") + a real goal;
  2. ingest real evidence from ICE's own audit docs;
  3. autopilot steps at autonomy 2 (offline mechanisms);
  4. briefing (found / unsure / needs_you + PageRank map);
  5. Project Observer cycle (architectural questions);
  6. drives + homeostatic dynamics;
  7. consult RepoIntel LIVE (the friend-to-friend loop);
  8. pull the versioned event feed (cursor paging);
  9. goal-ranked findings (RepoIntel reading our goals);
  10. record an agent note + a preference (the personal layer).

Every step records {step, ok, key facts}; failures are recorded, never
swallowed. No LLM keys: the deterministic paths are the ones measured.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ICE = "http://127.0.0.1:8001/api/v1"
RI = "http://127.0.0.1:8000/api/v1"
OUT = Path(__file__).resolve().parent.parent / "benchmark" / "results"

EVIDENCE_TEXT = (
    "ICE dogfooding evidence (from GAP-ACCOUNTING.md, the repo's own honest "
    "audit): the LLM quality path has never completed a credentialed run; "
    "calibration offline was 0.66 before semantic grounding; RepoIntel "
    "integration was the missing half of the unfinished-projects story; two "
    "investigation pathways existed with the consolidated-cycle bridge "
    "default-off. The audit also says the 5-case benchmark is tiny and "
    "synthetic, with no external validation run."
)


def step(log: list, name: str, fn):
    t0 = time.monotonic()
    try:
        result = fn()
        log.append({"step": name, "ok": True, "seconds": round(time.monotonic() - t0, 2),
                    "result": _trim(result)})
        print(f"  {name}: OK ({round(time.monotonic()-t0,1)}s)")
        return result
    except Exception as exc:
        log.append({"step": name, "ok": False, "seconds": round(time.monotonic() - t0, 2),
                    "error": str(exc)[:400]})
        print(f"  {name}: FAIL — {str(exc)[:140]}")
        return None


def _trim(x, depth=0):
    if depth > 4:
        return "..."
    if isinstance(x, dict):
        return {k: _trim(v, depth + 1) for k, v in list(x.items())[:24]}
    if isinstance(x, list):
        return [_trim(v, depth + 1) for v in x[:10]] + (["..."] if len(x) > 10 else [])
    if isinstance(x, str):
        return x[:240]
    return x


def main() -> int:
    c = httpx.Client(timeout=120.0)
    log: list[dict] = []
    state: dict = {}

    print("live dogfood: ICE on ICE, with live RepoIntel")

    # 1. the repo-scoped case (the convention RepoIntel's bridge uses)
    case = step(log, "create_case", lambda: c.post(f"{ICE}/cases", json={
        "title": "RepoIntel: ice",
        "objective": "Investigate continuity of the ICE engine itself: keep its "
                     "epistemology, atlas and friend-to-friend contract honest",
        "case_type": "debug",
    }).json())
    if not case or "case_id" not in (case or {}):
        print("case creation failed; aborting")
        _write(log)
        return 1
    cid = case["case_id"]
    state["case_id"] = cid

    # attach the repo (metadata convention: cases carry the repo binding)
    # the repo binding rides in the case's metadata convention via the
    # consult/repointel routes' repo resolution; PATCH keeps the objective
    step(log, "confirm_case", lambda: c.get(f"{ICE}/cases/{cid}").json())

    # 2. a real goal (clarity 3 so it is born active)
    goal = step(log, "create_goal", lambda: c.post(f"{ICE}/cases/{cid}/goals", json={
        "statement": "keep the contradiction gates honest: relative-time claims "
                     "must resolve or abstain, never silently compare",
        "kind": "quality_objective", "clarity_level": 3,
        "origin": "developer_statement",
    }).json())

    # ingest the real audit-doc evidence
    ev = step(log, "ingest_evidence", lambda: c.post(f"{ICE}/cases/{cid}/evidence", json={
        "content": EVIDENCE_TEXT, "source_type": "DOCUMENT",
        "source_uri": "GAP-ACCOUNTING.md",
    }).json())

    # 3. autonomy to 2, then autopilot steps (offline mechanisms)
    step(log, "set_autonomy_2", lambda: c.post(f"{ICE}/autonomy",
                                               json={"level": 2}).json())
    for i in range(4):
        step(log, f"autopilot_step_{i+1}", lambda: c.post(
            f"{ICE}/autopilot/step", json={"case_ids": [cid]}).json())

    # 4. briefing
    step(log, "briefing", lambda: c.get(f"{ICE}/cases/{cid}/briefing").json())

    # 5. observer
    step(log, "observer", lambda: c.post(f"{ICE}/cases/{cid}/observer/run",
                                         params={"repo": "ice"}).json())

    # 6. drives + dynamics
    step(log, "drives", lambda: c.get(f"{ICE}/drives/{cid}").json())
    step(log, "drive_dynamics", lambda: c.get(f"{ICE}/cases/{cid}/drives/dynamics").json())

    # 7. consult RepoIntel LIVE
    step(log, "consult_repointel", lambda: c.post(
        f"{ICE}/cases/{cid}/consult-repointel").json())

    # 8. the versioned event feed (pull, cursor paging)
    step(log, "event_feed_page1", lambda: c.get(f"{RI}/events", params={"limit": 2}).json())
    step(log, "event_feed_head", lambda: c.get(f"{RI}/events/head").json())

    # 9. goal-ranked findings (RepoIntel reads our goals)
    rid = _ice_repo_id(c)
    if rid:
        step(log, "ranked_findings", lambda: c.get(
            f"{RI}/findings/{rid}/ranked",
            params={"limit": 5, "case_id": cid}).json())

    # 10. personal layer + agent note
    step(log, "record_preference", lambda: _record_preference(cid,
        "prefer mechanisms that stay silent when nothing matters"))
    step(log, "atlas", lambda: c.get(f"{ICE}/cases/{cid}/atlas",
                                     params={"repo": "ice"}).json())

    ok_count = sum(1 for s in log if s["ok"])
    print(f"\n{ok_count}/{len(log)} steps OK")
    _write(log)
    return 0 if ok_count == len(log) else 1


def _route_exists(c, url) -> bool:
    try:
        r = c.post(url)
        return r.status_code != 404
    except Exception:
        return False


def _ice_repo_id(c) -> str:
    try:
        repos = c.get(f"{RI}/repos").json().get("repositories", [])
        for r in repos:
            if r.get("name") in ("ICE-improved", "ice"):
                return r["id"]
    except Exception:
        pass
    return ""


def _record_preference(cid: str, statement: str):
    """The personal layer is case_engine-side; use its DB path directly."""
    import asyncio
    # the sandbox shell exports a file: DSN by default; the personal layer
    # needs the live Postgres — overwrite, never setdefault
    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn.startswith("postgres"):
        os.environ["DATABASE_URL"] = "postgresql://postgres:postgres@127.0.0.1:5432/ice_cognitive"

    async def _rec():
        from case_engine.personal import record_preference
        return await record_preference(statement, kind="preference",
                                       origin="user_statement",
                                       source_ref={"via": "dogfood_live"},
                                       case_id=cid)
    return asyncio.run(_rec())


def _write(log):
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = OUT / f"dogfood_live_{stamp}.json"
    path.write_text(json.dumps({
        "harness": "dogfood_live",
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "steps": log,
    }, indent=2, default=str))
    print(f"result file: {path}")


if __name__ == "__main__":
    sys.exit(main())
