"""Report card, layer 2: the mechanisms on real upstream output, on the 5 benchmark cases.

    python benchmark/card_pipeline.py [--cases case_01_latency,...] [--arms raw,extracted]

Refuses to run unless DATABASE_URL names an *_eval database.

Two arms per case, so the extractor's cost to everything downstream is visible:
  raw        claims = the evidence split into sentences (no LLM extraction): upstream-free input
  extracted  claims = case_engine.claim.extract_claims on every evidence item (what ICE really does)

Per arm, measured against hidden_resolution.json (never shown to the engine):
  extraction     the planted contradiction's two facts and the root cause are each matched by some claim
  contradiction  the autopilot's scan (each claim's candidates, top 3, through detect_contradiction):
                 planted pair found?, how many detected, how many LLM calls
  induction      induce_hypotheses: primary hypothesis / root cause at rank 1 / in top 3?
Matching uses benchmark.runner.statement_matches and benchmark.metrics._match_pair (the evaluator's
own rules).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICE))
CASES = ICE / "benchmark" / "cases"
OUT = ICE / "benchmark" / "results"


def _guard() -> None:
    url = os.getenv("DATABASE_URL", "")
    if "_eval" not in url.rsplit("/", 1)[-1]:
        sys.exit(f"refusing to run: DATABASE_URL must point at an *_eval database, got {url!r}")


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip(" -*#\t") for p in parts if len(p.split()) >= 4][:60]


async def _llm_calls(case_id: str, since: datetime) -> int:
    from db.connection import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        return int(await conn.fetchval(
            "SELECT COUNT(*) FROM llm_ledger WHERE case_id = $1 AND created_at >= $2", case_id, since) or 0)


async def _models_used(case_id: str, since: datetime) -> tuple[list[str], list[str]]:
    """Return sorted distinct (detector_models, judge_models) recorded as successful in llm_ledger."""
    from db.connection import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT operation, model FROM llm_ledger "
            "WHERE case_id = $1 AND created_at >= $2 AND success = true",
            case_id, since,
        )
    det = sorted({r["model"] for r in rows if r["operation"] != "card_judge" and r["model"]})
    jdg = sorted({r["model"] for r in rows if r["operation"] == "card_judge" and r["model"]})
    return det, jdg


JUDGE_MODELS = [m.strip() for m in os.getenv(
    "CARD_JUDGE_MODELS",
    # Disjoint model providers from the detector (detector uses cloudflare/groq/nvidia_nim/openrouter;
    # judge uses cohere_chat/gemini) so detector fallback can never overlap the judge.
    "cohere_chat/command-a-03-2025,gemini/gemini-2.5-flash,gemini/gemini-3.5-flash-lite,gemini/gemini-3.1-flash-lite",
).split(",") if m.strip()]


async def semantic_judge(question: str, case_id: Optional[str] = None) -> Optional[bool]:
    """Ask a judge from a different model family than the detector, with a rubric whose examples
    come from no benchmark case (examples copied from the answer key leak it). None = no answer."""
    return await _semantic_judge_field(question, "same", case_id)


async def semantic_judge_fields(
    question: str, fields: tuple, case_id: Optional[str] = None
) -> Optional[dict]:
    """Judge returning several boolean fields at once (report card
    2026-12-07: the 'real but not planted' third class needs real AND
    gold-matching from one call). None = no answer; missing fields are
    returned as None."""
    fields_json = ", ".join(f'"{f}": true|false' for f in fields)
    answer = await _semantic_judge_raw(
        question + f'\nReturn ONLY JSON {{{fields_json}}}', case_id
    )
    if not isinstance(answer, dict):
        return None
    return {f: (bool(answer[f]) if f in answer else None) for f in fields}


async def _semantic_judge_field(
    question: str, field: str, case_id: Optional[str]
) -> Optional[bool]:
    answer = await _semantic_judge_raw(
        question + f'\nReturn ONLY JSON {{"{field}": true|false}}', case_id
    )
    if isinstance(answer, dict) and field in answer:
        return bool(answer[field])
    return None


async def _semantic_judge_raw(question: str, case_id: Optional[str]):
    from case_engine import llm

    orig = list(llm.ACTIVE_FALLBACK_MODELS)
    active = set(llm._resolve_active_models())
    judge_chain = [m for m in JUDGE_MODELS if m in active]
    if not judge_chain:
        return None
    prev_role_env = os.environ.pop("LLM_ROLE_GENERAL", None)
    llm.ACTIVE_FALLBACK_MODELS[:] = judge_chain
    try:
        raw = await llm._call_llm_json(
            question,
            system_prompt="You are a strict, consistent technical evaluator. Follow the rubric literally.",
            temperature=0.0,
            role="GENERAL",
            operation="card_judge",
            case_id=case_id,
        )
    except Exception:
        raw = None
    finally:
        llm.ACTIVE_FALLBACK_MODELS[:] = orig
        if prev_role_env is not None:
            os.environ["LLM_ROLE_GENERAL"] = prev_role_env
    return raw


async def run_arm(case_dir: Path, arm: str) -> dict:
    from benchmark.metrics import _match_pair
    from benchmark.runner import statement_matches
    from case_engine.case import create_case
    from case_engine.claim import create_claim, extract_claims, find_contradicting_claims, get_claims_for_case
    from case_engine.contradiction import detect_contradiction, get_active_contradictions
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.hypothesis import get_current_version, list_hypotheses_for_case
    from case_engine.induction import induce_hypotheses

    meta = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    hr = json.loads((case_dir / "hidden_resolution.json").read_text(encoding="utf-8"))
    case = await create_case(f"card2:{arm}:{case_dir.name}", meta["objective"], case_type="debug")
    cid = case.case_id
    out: dict = {"case": case_dir.name, "arm": arm}

    # -- claims / detection / induction (strictly disjoint providers from JUDGE_MODELS)
    from case_engine import llm

    judge_providers = {m.split("/", 1)[0] for m in JUDGE_MODELS}
    orig_models = list(llm.ACTIVE_FALLBACK_MODELS)
    detector_chain = [m for m in orig_models if m.split("/", 1)[0] not in judge_providers]
    run_started = datetime.now(timezone.utc)
    t = run_started
    if detector_chain:
        llm.ACTIVE_FALLBACK_MODELS[:] = detector_chain
    try:
        for f in sorted((case_dir / "evidence").iterdir()):
            text = f.read_text(encoding="utf-8", errors="replace")
            src = await _create_source(case_id=cid, source_type="DOCUMENT", source_uri=f.name)
            ev = await ingest_evidence(cid, text, getattr(src, "source_id", src), metadata={"file": f.name})
            if arm == "extracted":
                await extract_claims(ev.evidence_id)
            else:
                for s in sentences(text):
                    await create_claim(cid, s, "OBSERVATION", supporting_evidence_ids=[ev.evidence_id])
        claims = [c for c in await get_claims_for_case(cid) if c.status == "ACTIVE"]
        gold = hr["contradictions"][0]
        out["claims"] = len(claims)
        out["extraction_llm_calls"] = await _llm_calls(cid, t)
        out["fact_a_present"] = any(statement_matches(c.statement, gold["claim_a"]) for c in claims)
        out["fact_b_present"] = any(statement_matches(c.statement, gold["claim_b"]) for c in claims)
        out["root_cause_present"] = any(statement_matches(c.statement, hr["root_cause"]) for c in claims)

        # -- contradictions, scanned the way the autopilot does it (NLI-prioritized to avoid 429 burst drops)
        t = datetime.now(timezone.utc)
        seen: set[frozenset] = set()
        candidate_pairs: list[tuple[str, str]] = []
        by_id = {c.claim_id: c.statement for c in claims}
        for c in claims:
            for other in (await find_contradicting_claims(c.claim_id))[:3]:
                key = frozenset((c.claim_id, other.claim_id))
                if key in seen:
                    continue
                seen.add(key)
                candidate_pairs.append((c.claim_id, other.claim_id))
        if candidate_pairs:
            from case_engine.contradiction import nli_prefilter_batch
            nli_scores = await asyncio.to_thread(
                nli_prefilter_batch,
                [(by_id[a], by_id[b]) for a, b in candidate_pairs],
            )
            ranked_pairs = sorted(
                zip(nli_scores, candidate_pairs),
                key=lambda x: x[0] if x[0] is not None else -1.0,
                reverse=True,
            )
            # No top-N cap: the autopilot (_ks_check_contradictions) sends every candidate pair to
            # detect_contradiction, which applies its own NLI gate. A [:24] cap here (2026-12-04)
            # cut the planted case_03 pair (NLI 0.98, rank 26 of 85; the small NLI model scores
            # many unrelated pairs ~1.0), so the card measured the cap, not ICE. Ordering + pacing
            # stay: they only change the order and rate of calls.
            for idx, (score, (a_id, b_id)) in enumerate(ranked_pairs):
                if idx > 0:
                    await asyncio.sleep(0.15)
                await detect_contradiction(a_id, b_id)
        found = await get_active_contradictions(cid)
        pairs = [{"claim_a": by_id.get(x.claim_a, ""), "claim_b": by_id.get(x.claim_b, "")} for x in found]
        out["pairs_checked"] = len(seen)
        out["contradictions_detected"] = len(found)
        out["planted_found"] = any(_match_pair(p, gold) for p in pairs)
        out["contradiction_llm_calls"] = await _llm_calls(cid, t)
        out["detected_examples"] = pairs[:4]

        # -- induction
        t = datetime.now(timezone.utc)
        ind = await induce_hypotheses(cid, create=True)
        ranked = []
        for h in await list_hypotheses_for_case(cid):
            v = await get_current_version(h.hypothesis_id)
            ranked.append((v.confidence if v else 0.0, h.statement))
        cands = [c.get("statement", "") for c in ind.get("candidates") or []]
        order = cands or [s for _, s in sorted(ranked, reverse=True)]
        out["induction_llm_calls"] = await _llm_calls(cid, t)
    finally:
        llm.ACTIVE_FALLBACK_MODELS[:] = orig_models

    # -- independent semantic evaluation (uses JUDGE_MODELS only).
    # Report card 2026-12-07: ONE judge call per detected pair returns a
    # THREE-class verdict — the open item "the judge rubric needs a
    # 'real but not planted' class" (case_04 'job is stable' vs 'job
    # aborted' was a real tension counted as a false positive because it
    # was not the single planted pair). Classes per pair:
    #   gold=True                  -> the planted pair (found)
    #   gold=False, real=True      -> real_unplanted (a genuine tension
    #                                 the answer key does not contain)
    #   real=False                 -> false positive
    sem = None
    fp = 0
    real_unplanted = 0
    for pr in pairs[:12]:
        verdict = await semantic_judge_fields(
            f'Gold contradiction: A="{gold["claim_a"]}" vs B="{gold["claim_b"]}".\n'
            f'Detected pair: "{pr["claim_a"]}" vs "{pr["claim_b"]}".\n'
            "Rubric: gold=true ONLY if the detected pair describes the SAME core "
            "conflict as the gold pair (any wording). real=true if the two detected "
            "claims genuinely conflict — complete propositions about the SAME "
            "component/metric at the SAME time (NOT two different hosts, different "
            "metrics, one symptom describing another, or two statements that are "
            "both true together like 'the API served 900 requests' and 'the API "
            "returned 12 errors'). A pair can be real=true, gold=false: a genuine "
            "conflict the gold pair does not mention.",
            ("gold", "real"),
            case_id=cid,
        )
        if verdict is None:
            continue
        if verdict.get("gold"):
            sem = True
        elif verdict.get("real"):
            real_unplanted += 1
            if sem is not True:
                sem = False if sem is False else sem
        else:
            fp += 1
    out["planted_found_semantic"] = sem
    out["false_positives_semantic"] = fp
    out["real_unplanted_semantic"] = real_unplanted

    def hit(s: str) -> bool:
        return statement_matches(s, hr["primary_hypothesis"]) or statement_matches(s, hr["root_cause"])

    out["induction_path"] = ind.get("generation_path")
    out["hypotheses"] = len(order)
    out["primary_rank"] = next((i + 1 for i, s in enumerate(order) if hit(s)), None)
    out["primary_rank_semantic"] = None
    for i, stmt in enumerate(order[:5]):
        if await semantic_judge(
                f'True root cause: "{hr["root_cause"]}".\n'
                f'Candidate hypothesis: "{stmt}".\n'
                "Rubric: Answer true if the candidate identifies the SAME failing component/mechanism "
                "as the true root cause (even if slightly broader or worded differently). "
                "Answer false if it blames a different component, or only restates a symptom.",
                case_id=cid):
            out["primary_rank_semantic"] = i + 1
            break
    det_models, jdg_models = await _models_used(cid, run_started)
    out["detector_models"] = det_models
    out["judge_models"] = jdg_models
    out["judge_independent"] = bool(jdg_models) and not (set(jdg_models) & set(det_models))
    out["top3"] = order[:3]
    return out


def summarize(rows: list[dict]) -> dict:
    s = {}
    for arm in sorted({r["arm"] for r in rows}):
        rs = [r for r in rows if r["arm"] == arm]
        n = len(rs)
        s[arm] = {
            "cases": n,
            "claims_mean": round(sum(r["claims"] for r in rs) / n, 1),
            "fact_recall": round(sum(r["fact_a_present"] + r["fact_b_present"] for r in rs) / (2 * n), 2),
            "root_cause_in_claims": sum(r["root_cause_present"] for r in rs),
            "planted_contradiction_found": sum(r["planted_found"] for r in rs),
            "planted_found_semantic": sum(bool(r.get("planted_found_semantic")) for r in rs),
            "false_positives_semantic": sum(r.get("false_positives_semantic", 0) for r in rs),
            "real_unplanted_semantic": sum(r.get("real_unplanted_semantic", 0) for r in rs),
            "induction_top1_semantic": sum(r.get("primary_rank_semantic") == 1 for r in rs),
            "induction_top3_semantic": sum(bool(r.get("primary_rank_semantic")) and r["primary_rank_semantic"] <= 3 for r in rs),
            "contradictions_detected_mean": round(sum(r["contradictions_detected"] for r in rs) / n, 1),
            "pairs_checked_mean": round(sum(r["pairs_checked"] for r in rs) / n, 1),
            "induction_top1": sum(r["primary_rank"] == 1 for r in rs),
            "induction_top3": sum(bool(r["primary_rank"]) and r["primary_rank"] <= 3 for r in rs),
            "llm_calls_mean": {k: round(sum(r[k] for r in rs) / n, 1) for k in
                               ("extraction_llm_calls", "contradiction_llm_calls", "induction_llm_calls")},
            "detector_models": sorted({m for r in rs for m in r.get("detector_models", [])}),
            "judge_models": sorted({m for r in rs for m in r.get("judge_models", [])}),
            "judge_independent_all": all(r.get("judge_independent", False) for r in rs),
        }
    return s


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="")
    ap.add_argument("--arms", default="raw,extracted")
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
            for arm in a.arms.split(","):
                r = await run_arm(d, arm)
                rows.append(r)
                print(json.dumps({k: v for k, v in r.items() if k not in ("detected_examples", "top3")}), flush=True)
    finally:
        await close_db()
    report = {"layer": 2, "at": datetime.now(timezone.utc).isoformat(), "summary": summarize(rows),
              "seconds": round(time.monotonic() - t0), "rows": rows}
    OUT.mkdir(exist_ok=True)
    path = OUT / f"card_pipeline_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json"
    path.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report["summary"], indent=1))
    print("saved", path)


if __name__ == "__main__":
    asyncio.run(main())
