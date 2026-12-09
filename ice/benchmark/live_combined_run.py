"""benchmark/live_combined_run.py — CI-PG pass 2: the combined live
validation the user asked for (2026-12-09): run each new capability
INDEPENDENTLY, then COMBINED through the cognitive runtime, and report
effectiveness AND efficiency (latency, LLM spend) for both.

Phases
------
A  need_analysis        one real question, live forensic (RepoIntel sqlite)
                        + live reasoning arm (NVIDIA NIM chain) — the
                        declared CI-3 gap, closed this pass
B  problemogenesis      one deterministic generation pass (G1–G6, UCB,
                        originality gate, CONVERGENCE — new this pass)
C  generative observer  one live LLM observation pass (DPP perspective)
D  combined             N forced ticks through cognitive_runtime.tick() —
                        the whole mind deciding what to think, paying for
                        it, and recording the cost

Output: benchmark/results/live_combined_<ts>.json + a one-line-per-phase
console summary. Honest by construction: every degraded arm says so.

Usage (needs DATABASE_URL + NVIDIA_NIM_API_KEY in env):
    python -m benchmark.live_combined_run --case <case_id> --repo <alias> \
        --ticks 4 --question "..."
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parent / "results"

DEFAULT_QUESTION = (
    "Why does the cognitive runtime route dominant question pressure to "
    "adjudicate before generating new questions — where is that priority "
    "implemented and what evidence supports it?"
)


async def _phase_need_analysis(case_id: str, repo: str, question: str) -> dict:
    from case_engine.need_analysis import investigate_technical_question

    t0 = time.perf_counter()
    bundle = await investigate_technical_question(
        question, case_id=case_id, repo=repo)
    r = bundle.get("reasoning") or {}
    return {
        "latency_s": round(time.perf_counter() - t0, 2),
        "verdict": bundle["verdict"],
        "confidence": bundle["confidence"],
        "evidence_rows": len(bundle.get("evidence") or []),
        "absence_scope": bool(bundle.get("absence_scope")),
        "routing": [(t.get("id"), t.get("kind"), t.get("health"))
                    for t in bundle.get("routing_trace") or []],
        "reasoning": {
            "degraded": r.get("degraded", True),
            "agrees_with_deterministic": r.get("agrees_with_deterministic"),
            "assessment": (r.get("assessment") or r.get("reason") or "")[:300],
            "decisive_next_check": r.get("decisive_next_check"),
        },
    }


async def _phase_problemogenesis(case_id: str, repo: str) -> dict:
    from case_engine.problemogenesis import run_problemogenesis

    t0 = time.perf_counter()
    rep = await run_problemogenesis(case_id, repo, llm=False)
    return {
        "latency_s": round(time.perf_counter() - t0, 2),
        "admitted": rep["admitted"],
        "suppressed": rep["suppressed"],
        "converged": rep.get("converged", 0),
        "by_generator": rep["by_generator"],
    }


async def _phase_observer(case_id: str, repo: str) -> dict:
    from case_engine.generative_observer import observe_generatively

    t0 = time.perf_counter()
    rep = await observe_generatively(case_id, repo=repo, max_observations=5)
    return {
        "latency_s": round(time.perf_counter() - t0, 2),
        "status": rep.get("status"),
        "perspective": rep.get("perspective"),
        "observations": rep.get("observations"),
        "grounded": rep.get("grounded"),
        "speculative": rep.get("speculative"),
        "human_decisions": rep.get("human_decisions"),
        "admitted_new": rep.get("admitted_new"),
    }


async def _phase_combined(case_id: str, repo: str, ticks: int) -> dict:
    from case_engine.cognitive_runtime import tick

    out = []
    for _ in range(ticks):
        t0 = time.perf_counter()
        rep = await tick(case_id, repo, force=True)
        res = rep.get("result") or {}
        out.append({
            "latency_s": round(time.perf_counter() - t0, 2),
            "decision": rep["decision"],
            "reason": rep.get("reason"),
            "pressure_composite": rep.get("pressure", {}).get("composite"),
            "pressure_sources": rep.get("pressure", {}).get("sources"),
            "actor_result": {k: res.get(k) for k in (
                "admitted", "suppressed", "converged", "challenged",
                "bankrupt", "lessons_graduated", "capability_gaps",
                "capability_admitted", "observations", "events",
                "status", "error") if k in res},
            "llm_cost": res.get("llm_cost"),
            "interval_seconds": rep.get("interval_seconds"),
        })
    return {"ticks": out}


async def _llm_spend(case_id: str) -> dict:
    try:
        from case_engine.llm import get_llm_usage

        u = await get_llm_usage(case_id=case_id)
        return {
            "total_calls": u.get("total_calls", 0),
            "total_tokens_in": u.get("total_tokens_in", 0),
            "total_tokens_out": u.get("total_tokens_out", 0),
            "by_operation": u.get("by_operation", {}),
        }
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("--repo", default=None)
    parser.add_argument("--ticks", type=int, default=4)
    parser.add_argument("--question", default=DEFAULT_QUESTION)
    parser.add_argument("--skip", default="", help="comma list: a,b,c,d")
    args = parser.parse_args()
    skip = {s.strip().lower() for s in args.skip.split(",") if s.strip()}

    from db.connection import init_db, close_db

    await init_db()
    report: dict = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "case_id": args.case,
        "repo": args.repo,
        "phases": {},
    }
    try:
        if "a" not in skip:
            report["phases"]["A_need_analysis"] = await _phase_need_analysis(
                args.case, args.repo, args.question)
            _summarize("A need_analysis (forensic+reasoning, live)",
                       report["phases"]["A_need_analysis"])
        if "b" not in skip:
            report["phases"]["B_problemogenesis"] = await _phase_problemogenesis(
                args.case, args.repo)
            _summarize("B problemogenesis (deterministic)",
                       report["phases"]["B_problemogenesis"])
        if "c" not in skip:
            report["phases"]["C_observer"] = await _phase_observer(
                args.case, args.repo)
            _summarize("C generative observer (LLM)",
                       report["phases"]["C_observer"])
        if "d" not in skip:
            report["phases"]["D_combined_ticks"] = await _phase_combined(
                args.case, args.repo, args.ticks)
            for t in report["phases"]["D_combined_ticks"]["ticks"]:
                print(f"  [tick] {t['decision']:<18} "
                      f"{t['latency_s']:>6.2f}s  {t['reason']}  "
                      f"llm={t['llm_cost'] or '-'}")
        report["llm_spend_total"] = await _llm_spend(args.case)
        print(f"  [spend] calls={report['llm_spend_total'].get('total_calls')} "
              f"in={report['llm_spend_total'].get('total_tokens_in')} "
              f"out={report['llm_spend_total'].get('total_tokens_out')}")
    finally:
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        out = RESULTS_DIR / (
            "live_combined_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
        out.write_text(json.dumps(report, indent=2, default=str))
        print(f"  [saved] {out}")
        await close_db()
    return 0


def _summarize(name: str, phase: dict) -> None:
    bits = [f"{k}={phase[k]}" for k in phase if k != "routing"]
    print(f"  [{name}] " + " ".join(str(b) for b in bits[:8]))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
