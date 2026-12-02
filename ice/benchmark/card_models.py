"""Report card, per model: the same judging task for every model in the free pool.

    python benchmark/card_models.py [--n 10]

Uses the real case_engine.contradiction.llm_implication_check with the chain forced to ONE model, on
n MNLI contradiction pairs, n non-contradiction pairs and the 5 planted benchmark pairs. Refuses to
run unless DATABASE_URL names an *_eval database. The result decides the chain order by measured
quality (F1), with latency as the tie-break, instead of by advertised limits.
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

ICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICE))
sys.path.insert(0, str(ICE / "benchmark"))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--seed", type=int, default=11)
    a = ap.parse_args()
    from card_contradiction import _guard, mnli_pairs, planted_pairs

    _guard()
    import envfiles

    envfiles.load_env_files()
    from db.connection import close_db, init_db
    from case_engine import llm
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.contradiction import llm_implication_check

    await init_db()
    models = llm._resolve_active_models()
    models = [m for m in models if not m.startswith(("ollama", "ollama_chat"))]
    pairs = mnli_pairs(a.n, a.seed) + planted_pairs()
    case = await create_case("card: per-model judge", "report card", case_type="research")
    claims = [(await create_claim(case.case_id, p["a"], "OBSERVATION"),
               await create_claim(case.case_id, p["b"], "OBSERVATION"), p["gold"]) for p in pairs]
    results = []
    orig = list(llm.ACTIVE_FALLBACK_MODELS)
    try:
        for m in models:
            llm.ACTIVE_FALLBACK_MODELS[:] = [m]
            llm._model_breakers.clear()
            tp = fp = fn = tn = err = 0
            lat = []
            for ca, cb, gold in claims:
                t = time.monotonic()
                try:
                    rel, conf = await llm_implication_check(ca, cb)
                    det = rel == "contradiction" and conf >= 0.7
                except Exception:
                    err += 1
                    continue
                lat.append(time.monotonic() - t)
                tp += gold and det
                fp += (not gold) and det
                fn += gold and not det
                tn += (not gold) and not det
            p = tp / (tp + fp) if tp + fp else 0.0
            r = tp / (tp + fn) if tp + fn else 0.0
            f1 = 2 * p * r / (p + r) if p + r else 0.0
            row = {"model": m, "answered": len(lat), "errors": err, "precision": round(p, 2), "recall": round(r, 2),
                   "f1": round(f1, 2), "median_s": round(statistics.median(lat), 1) if lat else None}
            results.append(row)
            print(json.dumps(row), flush=True)
    finally:
        llm.ACTIVE_FALLBACK_MODELS[:] = orig
        await close_db()
    results.sort(key=lambda x: (-(x["f1"] if x["answered"] >= len(claims) * 0.8 else -1), x["median_s"] or 99))
    out = ICE / "benchmark" / "results" / f"card_models_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps({"pairs": len(claims), "ranked": results}, indent=1), encoding="utf-8")
    print("RANKED:")
    for x in results:
        print(f"  f1 {x['f1']:.2f}  p {x['precision']:.2f} r {x['recall']:.2f}  {x['median_s']}s  "
              f"answered {x['answered']}/{len(claims)}  {x['model']}")
    print("saved", out)


if __name__ == "__main__":
    asyncio.run(main())
