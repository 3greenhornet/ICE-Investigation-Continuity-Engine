"""Report card, contradiction detection: each stage on its own, with gold inputs (layer 1).

    python benchmark/card_contradiction.py [--n 40] [--seed 7]

Never touches ice_cognitive: refuses unless DATABASE_URL names ice_eval (or another *_eval DB).

Data
  * MNLI validation_matched (human labels; .cache/datasets/mnli): n contradiction pairs and n
    non-contradiction pairs (half entailment, half neutral), premises <= 30 words.
  * The 5 benchmark cases' planted contradictions (hidden_resolution.json), in-domain positives.

Measured for every pair (the stages of case_engine.contradiction.detect_contradiction, in order):
  scope gate -> temporal gate -> llm_implication_check (deterministic fallback when no LLM) ->
  relation == contradiction and confidence >= 0.7.
Also measured: candidate generation (claim.find_contradicting_claims) on gold pairs placed among
a case's real extracted claims, including the 50-most-recent window.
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
MNLI = ICE.parents[1] / ".cache" / "datasets" / "mnli" / "validation_matched.parquet"
CASES = ICE / "benchmark" / "cases"
OUT = ICE / "benchmark" / "results"


def _guard() -> None:
    url = os.getenv("DATABASE_URL", "")
    if "_eval" not in url.rsplit("/", 1)[-1]:
        sys.exit(f"refusing to run: DATABASE_URL must point at an *_eval database, got {url!r}")


def mnli_pairs(n: int, seed: int) -> list[dict]:
    import pandas as pd

    d = pd.read_parquet(MNLI)
    d = d[d.premise.str.split().str.len().le(30) & d.hypothesis.str.split().str.len().le(30)]
    pos = d[d.label == 2].sample(n, random_state=seed)
    ent = d[d.label == 0].sample(n // 2, random_state=seed)
    neu = d[d.label == 1].sample(n - n // 2, random_state=seed)
    out = []
    for frame, gold, kind in ((pos, True, "contradiction"), (ent, False, "entailment"), (neu, False, "neutral")):
        out += [{"source": "mnli", "kind": kind, "gold": gold, "a": r.premise.strip(), "b": r.hypothesis.strip()}
                for r in frame.itertuples()]
    return out


def planted_pairs() -> list[dict]:
    out = []
    for case in sorted(CASES.iterdir()):
        hr = json.loads((case / "hidden_resolution.json").read_text(encoding="utf-8"))
        for c in hr.get("contradictions", []):
            out.append({"source": f"benchmark:{case.name}", "kind": "planted", "gold": True,
                        "a": c["claim_a"], "b": c["claim_b"]})
    return out


async def judge_pair(case_id: str, p: dict) -> dict:
    from case_engine.claim import create_claim
    from case_engine.contradiction import (
        _deterministic_implication_check, _nli_contradiction_min, check_scope_compatibility,
        check_temporal_compatibility, llm_implication_check, nli_prefilter_pair,
    )
    from case_engine.exceptions import LLMUnavailableError

    ca = await create_claim(case_id, p["a"], "OBSERVATION")
    cb = await create_claim(case_id, p["b"], "OBSERVATION")
    rec = {**p, "stage": None, "relation": None, "confidence": None, "path": "llm"}
    ok, why = await check_scope_compatibility(ca, cb)
    if not ok:
        return {**rec, "stage": "scope", "reason": why, "detected": False}
    ok, why = await check_temporal_compatibility(ca, cb)
    if not ok:
        return {**rec, "stage": "temporal", "reason": why, "detected": False}
    nli_prob = await asyncio.to_thread(nli_prefilter_pair, ca.statement, cb.statement)
    if nli_prob is not None and nli_prob < _nli_contradiction_min():
        return {**rec, "stage": "nli_prefilter", "nli_prob": round(nli_prob, 4), "path": "nli_prefilter", "detected": False}
    try:
        rel, conf = await llm_implication_check(ca, cb)
    except LLMUnavailableError:
        rel, conf = _deterministic_implication_check(ca, cb)
        rec["path"] = "deterministic"
    det = rel == "contradiction" and conf >= 0.7
    return {**rec, "stage": "detected" if det else ("threshold" if rel == "contradiction" else "relation"),
            "relation": rel, "confidence": conf, "detected": det}


async def candidate_recall() -> list[dict]:
    """Gold pairs placed among the case's real claims: does the prefilter offer the partner?"""
    from case_engine.case import create_case
    from case_engine.claim import create_claim, extract_claims, find_contradicting_claims
    from case_engine.evidence import _create_source, ingest_evidence

    rows = []
    for case in sorted(CASES.iterdir()):
        meta = json.loads((case / "case.json").read_text(encoding="utf-8"))
        hr = json.loads((case / "hidden_resolution.json").read_text(encoding="utf-8"))
        c = await create_case(f"card:{case.name}", meta["objective"], case_type="debug")
        n_claims = 0
        for f in sorted((case / "evidence").iterdir()):
            src = await _create_source(case_id=c.case_id, source_type="DOCUMENT", source_uri=f.name)
            ev = await ingest_evidence(c.case_id, f.read_text(encoding="utf-8", errors="replace"),
                                       getattr(src, "source_id", src), metadata={"file": f.name})
            n_claims += len(await extract_claims(ev.evidence_id))
        for gp in hr.get("contradictions", []):
            a = await create_claim(c.case_id, gp["claim_a"], "OBSERVATION")
            b = await create_claim(c.case_id, gp["claim_b"], "OBSERVATION")
            cands = await find_contradicting_claims(a.claim_id)
            rows.append({"case": case.name, "extracted_claims": n_claims,
                         "candidates": len(cands), "partner_offered": any(x.claim_id == b.claim_id for x in cands)})
    return rows


def summarize(rows: list[dict]) -> dict:
    def prf(rs):
        tp = sum(r["gold"] and r["detected"] for r in rs)
        fp = sum((not r["gold"]) and r["detected"] for r in rs)
        fn = sum(r["gold"] and not r["detected"] for r in rs)
        p = tp / (tp + fp) if tp + fp else None
        rcl = tp / (tp + fn) if tp + fn else None
        f1 = 2 * p * rcl / (p + rcl) if p and rcl else 0.0
        return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": rcl, "f1": f1}

    stages: dict = {}
    for r in rows:
        k = f"{'pos' if r['gold'] else 'neg'}:{r['stage']}"
        stages[k] = stages.get(k, 0) + 1
    by_kind = {}
    for r in rows:
        by_kind.setdefault(r["kind"], []).append(r["detected"])
    return {"all": prf(rows), "mnli": prf([r for r in rows if r["source"] == "mnli"]),
            "planted_recall": prf([r for r in rows if r["kind"] == "planted"])["recall"],
            "detected_rate_by_kind": {k: round(sum(v) / len(v), 3) for k, v in by_kind.items()},
            "stage_counts": stages,
            "deterministic_fallbacks": sum(r["path"] == "deterministic" for r in rows),
            "pos_confidences": sorted(round(r["confidence"], 2) for r in rows
                                      if r["gold"] and r["confidence"] is not None)}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--skip-candidates", action="store_true")
    a = ap.parse_args()
    _guard()
    import envfiles

    envfiles.load_env_files()
    from db.connection import close_db, init_db
    from case_engine.case import create_case

    await init_db()
    t0 = time.monotonic()
    try:
        case = await create_case("card: contradiction pairs", "report card", case_type="research")
        pairs = mnli_pairs(a.n, a.seed) + planted_pairs()
        rows = []
        for i, p in enumerate(pairs, 1):
            rows.append(await judge_pair(case.case_id, p))
            if i % 10 == 0:
                print(f"  {i}/{len(pairs)} pairs", flush=True)
        cand = [] if a.skip_candidates else await candidate_recall()
    finally:
        await close_db()
    report = {"mechanism": "contradiction_detection", "layer": 1, "at": datetime.now(timezone.utc).isoformat(),
              "n_pairs": len(rows), "summary": summarize(rows), "candidate_generation": cand,
              "seconds": round(time.monotonic() - t0), "rows": rows}
    OUT.mkdir(exist_ok=True)
    path = OUT / f"card_contradiction_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json"
    path.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1, default=str))
    print("saved", path)


if __name__ == "__main__":
    asyncio.run(main())
