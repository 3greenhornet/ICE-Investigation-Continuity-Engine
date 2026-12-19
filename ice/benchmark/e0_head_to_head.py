"""ice/benchmark/e0_head_to_head.py — the E0 head-to-head (PR-1 item 4).

The question E0 answers: **what does each layer of ICE actually add?**
Three arms race on the SAME benchmark cases, same ground truth:

    A. model_alone      one direct ask over the raw evidence text, no
                        engine state at all. LLM path when keys exist;
                        offline-deterministic twin (keyword-frequency
                        explanation guess) otherwise — shallow text
                        statistics, deliberately naive.
    B. plus_repointel   the full ICE pipeline PLUS the RepoIntel consult
                        step (code evidence enrichment). Offline the
                        provider is the empty mock, so this arm's delta
                        vs C is honestly recorded as 0-with-mock.
    C. full_ice         run_engine_on_case (honest induction mode).

Metrics per case: leading/root-cause hit, top-3 hit; per arm. The report
records which path each arm took (deterministic vs LLM) so the number is
never read as more than it is.

Usage:
    python -m benchmark.e0_head_to_head            # all cases, write report
    python -m benchmark.e0_head_to_head --case case_01_latency
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

CASES_DIR = _ROOT / "benchmark" / "cases"
RESULTS_DIR = _ROOT / "benchmark" / "results"

_STOP = {
    "the", "and", "for", "was", "were", "with", "that", "this", "from",
    "after", "before", "during", "about", "because", "which", "when",
    "has", "have", "had", "not", "but", "are", "its", "into", "over",
    "than", "then", "them", "they", "their", "there", "been", "being",
    "our", "out", "all", "any", "can", "did", "does", "due", "each",
    "how", "may", "might", "more", "most", "must", "new", "now", "one",
    "only", "per", "see", "she", "should", "some", "such", "very",
    "what", "will", "would", "you", "your",
}


def _tokens(text: str) -> list[str]:
    return [
        t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(t) > 2 and t not in _STOP
    ]


# ---------------------------------------------------------------------------
# Arm A — model alone (no engine)
# ---------------------------------------------------------------------------

async def arm_a_model_alone(case_dir: str) -> dict:
    """One direct ask over the raw evidence. Offline: the naive twin.

    The naive twin is a REAL baseline, not a stub: pick the explanation
    by token frequency — the sentence in the evidence whose tokens recur
    most across the whole case is the "obvious" story a shallow reader
    would tell. No claims, no graph, no induction, no confidence
    arithmetic. Whatever the pipeline beats THIS by is value the engine
    added; whatever it loses by is value the engine destroyed.
    """
    from case_engine.llm import llm_available

    case_def = json.loads(
        (Path(case_dir) / "case.json").read_text(encoding="utf-8")
    )
    evidence_files = sorted((Path(case_dir) / "evidence").glob("*"))
    corpus = "\n".join(
        p.read_text(encoding="utf-8", errors="replace") for p in evidence_files
    )

    path = "deterministic_naive"
    if llm_available():
        # the LLM slot: one call, raw text in, one explanation out.
        # (Never the evaluator's judge model — this is the ARM itself.)
        try:
            from case_engine.llm import _call_llm_json

            raw = await _call_llm_json(
                "You are diagnosing an incident. Read the evidence and name "
                "the single most likely root cause in one sentence, plus two "
                "alternatives.\n\nEVIDENCE:\n" + corpus[:12000] + "\n\n"
                'Return ONLY JSON: {"leading": "...", "alternatives": ["...", "..."]}',
                temperature=0.2,
                operation="e0_model_alone",
            )
            if raw and raw.get("leading"):
                return {
                    "path": "llm",
                    "leading": str(raw["leading"]),
                    "top3": [str(raw.get("leading", ""))]
                    + [str(a) for a in (raw.get("alternatives") or [])][:2],
                }
        except Exception:
            pass  # degrade cleanly to deterministic_naive when quota/breaker trips

    # deterministic naive twin: token-frequency sentence scoring
    all_tokens = _tokens(corpus)
    freq: dict[str, int] = {}
    for t in all_tokens:
        freq[t] = freq.get(t, 0) + 1

    sentences = [
        s.strip() for s in re.split(r"[.\n]+", corpus)
        if 40 <= len(s.strip()) <= 400
    ]
    best, best_score = "", -1.0
    for s in sentences:
        toks = _tokens(s)
        if not toks:
            continue
        score = sum(freq.get(t, 0) for t in toks) / (len(toks) ** 0.5)
        if score > best_score:
            best, best_score = s.strip(), score
    alternatives: list[str] = []
    for s in sentences:  # two more high-frequency sentences, different text
        if s.strip() != best and len(alternatives) < 2:
            toks = _tokens(s)
            if toks and sum(freq.get(t, 0) for t in toks) / (len(toks) ** 0.5) > best_score * 0.8:
                alternatives.append(s.strip())
    return {
        "path": path,
        "leading": best,
        "top3": [best] + alternatives,
    }


# ---------------------------------------------------------------------------
# Arm B — full pipeline + RepoIntel consult
# ---------------------------------------------------------------------------

async def arm_b_plus_repointel(case_dir: str, repo: str | None) -> dict:
    from benchmark.runner import run_engine_on_case
    from case_engine.repointel_client import RepoIntelClient

    # Run consult BEFORE induction inside run_engine_on_case when a repo is attached.
    result = await run_engine_on_case(case_dir, repointel_repo=repo)
    client = RepoIntelClient(repo=repo) if repo else None
    live = bool(client and client.is_available)
    consult_raw = result.get("repointel_consult")
    consult = {
        "consulted": bool(repo),
        "live_repointel": live,
        "code_evidence_added": (
            len(consult_raw) if isinstance(consult_raw, list) else (1 if consult_raw else 0)
        ),
        "detail": (
            f"pre-induction consult on repo={repo!r} (live={live})"
            if repo
            else "no repo attached to case.json — consult skipped"
        ),
    }
    result["_consult"] = consult
    return result


# ---------------------------------------------------------------------------
# Arm C — full ICE pipeline
# ---------------------------------------------------------------------------

async def arm_c_full_ice(case_dir: str) -> dict:
    from benchmark.runner import run_engine_on_case

    return await run_engine_on_case(case_dir)


# ---------------------------------------------------------------------------
# Scoring + report
# ---------------------------------------------------------------------------

def _matches(candidate: str, reference: str) -> bool:
    """The runner's own deterministic matcher (token coverage)."""
    from benchmark.runner import statement_matches

    return statement_matches(candidate, reference)


def score_arm(arm_result: dict, hidden: dict) -> dict:
    reference = hidden.get("primary_hypothesis", "")
    root_cause = hidden.get("root_cause", "")
    if "top3" in arm_result and "path" in arm_result:  # arm A shape
        leading = arm_result["leading"]
        top3 = arm_result["top3"]
    else:  # arm B/C shape (runner result)
        leading = arm_result.get("leading_hypothesis_statement", "")
        top3 = arm_result.get("top3_hypothesis_statements", [])
    lead_hit = _matches(leading, reference) or (bool(root_cause) and _matches(leading, root_cause))
    t3_hit = any(
        _matches(t, reference) or (bool(root_cause) and _matches(t, root_cause))
        for t in top3
    )
    rc_hit = bool(root_cause) and _matches(leading, root_cause)
    return {
        "leading_hit": lead_hit,
        "top3_hit": t3_hit,
        "root_cause_hit": rc_hit,
    }


async def run_e0(
    case_names: list[str] | None = None,
    cases_dir: Path | None = None,
    arms: set[str] | None = None,
) -> dict:
    root_dir = cases_dir or CASES_DIR
    names = case_names or sorted(
        p.name for p in root_dir.iterdir() if (p / "case.json").exists()
    )
    selected_arms = arms or {"arm_a_model_alone", "arm_b_plus_repointel", "arm_c_full_ice"}
    per_case: dict[str, dict] = {}
    t0 = time.time()
    for name in names:
        case_dir = str(root_dir / name)
        hidden = json.loads(
            (Path(case_dir) / "hidden_resolution.json").read_text(encoding="utf-8")
        )
        repo = json.loads(
            (Path(case_dir) / "case.json").read_text(encoding="utf-8")
        ).get("repo") or json.loads(
            (Path(case_dir) / "case.json").read_text(encoding="utf-8")
        ).get("repo_id")

        a = await arm_a_model_alone(case_dir) if "arm_a_model_alone" in selected_arms else {"mode": "skipped", "leading": None, "top3": []}
        b = await arm_b_plus_repointel(case_dir, repo) if "arm_b_plus_repointel" in selected_arms else {"mode": "skipped", "leading": None, "top3": []}
        c = await arm_c_full_ice(case_dir) if "arm_c_full_ice" in selected_arms else {"mode": "skipped", "leading": None, "top3": []}

        per_case[name] = {
            "arm_a_model_alone": {**a, "score": score_arm(a, hidden)},
            "arm_b_plus_repointel": {
                "path": b.get("induction_path", "pipeline"),
                "leading": b.get("leading_hypothesis_statement", ""),
                "top3": b.get("top3_hypothesis_statements", []),
                "consult": b.get("_consult", {}),
                "score": score_arm(b, hidden),
            },
            "arm_c_full_ice": {
                "path": c.get("induction_path", "pipeline"),
                "leading": c.get("leading_hypothesis_statement", ""),
                "top3": c.get("top3_hypothesis_statements", []),
                "score": score_arm(c, hidden),
            },
        }

    def _rate(arm: str, key: str) -> float:
        hits = sum(
            1 for v in per_case.values() if v[arm]["score"][key]
        )
        return hits / len(per_case) if per_case else 0.0

    summary = {
        "cases": len(per_case),
        "arm_a_model_alone": {
            "leading_hit_rate": _rate("arm_a_model_alone", "leading_hit"),
            "top3_hit_rate": _rate("arm_a_model_alone", "top3_hit"),
        },
        "arm_b_plus_repointel": {
            "leading_hit_rate": _rate("arm_b_plus_repointel", "leading_hit"),
            "top3_hit_rate": _rate("arm_b_plus_repointel", "top3_hit"),
        },
        "arm_c_full_ice": {
            "leading_hit_rate": _rate("arm_c_full_ice", "leading_hit"),
            "top3_hit_rate": _rate("arm_c_full_ice", "top3_hit"),
        },
        "engine_added_value_vs_naive": {
            "leading_delta": _rate("arm_c_full_ice", "leading_hit")
            - _rate("arm_a_model_alone", "leading_hit"),
            "top3_delta": _rate("arm_c_full_ice", "top3_hit")
            - _rate("arm_a_model_alone", "top3_hit"),
        },
        "repointel_added_value_vs_ice": {
            "leading_delta": _rate("arm_b_plus_repointel", "leading_hit")
            - _rate("arm_c_full_ice", "leading_hit"),
            "top3_delta": _rate("arm_b_plus_repointel", "top3_hit")
            - _rate("arm_c_full_ice", "top3_hit"),
            "note": "offline the RepoIntel provider is the empty mock; a "
                    "non-zero delta needs the live port (recorded honestly)",
        },
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "duration_s": round(time.time() - t0, 1),
    }
    return {"summary": summary, "per_case": per_case}


def write_report(report: dict) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RESULTS_DIR / f"e0_head_to_head_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(
        json.dumps(report, indent=2, default=str), encoding="utf-8"
    )
    s = report["summary"]
    lines = [
        "# E0 head-to-head — what each layer adds (PR-1 item 4)",
        "",
        f"Ran at {s['ran_at']} · {s['cases']} cases · {s['duration_s']}s",
        "",
        "| Arm | Leading hit | Top-3 hit |",
        "|---|---|---|",
        f"| A · model alone (naive/LLM) | {s['arm_a_model_alone']['leading_hit_rate']:.2f} | {s['arm_a_model_alone']['top3_hit_rate']:.2f} |",
        f"| B · +RepoIntel (mock offline) | {s['arm_b_plus_repointel']['leading_hit_rate']:.2f} | {s['arm_b_plus_repointel']['top3_hit_rate']:.2f} |",
        f"| C · full ICE | {s['arm_c_full_ice']['leading_hit_rate']:.2f} | {s['arm_c_full_ice']['top3_hit_rate']:.2f} |",
        "",
        f"**Engine added value vs naive**: leading {s['engine_added_value_vs_naive']['leading_delta']:+.2f}, "
        f"top-3 {s['engine_added_value_vs_naive']['top3_delta']:+.2f}.",
        "",
        f"**RepoIntel added value vs ICE** (offline mock — expected 0): "
        f"leading {s['repointel_added_value_vs_ice']['leading_delta']:+.2f}, "
        f"top-3 {s['repointel_added_value_vs_ice']['top3_delta']:+.2f}. "
        f"{s['repointel_added_value_vs_ice']['note']}",
        "",
        "Per-case detail in report.json. Arm A's path per case is recorded "
        "(`deterministic_naive` vs `llm`) — an LLM-armed run needs provider "
        "keys and is the live version of this harness.",
    ]
    (out_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return out_dir


def _guard_eval_db(allow_live: bool = False) -> None:
    import os

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL must be set (e.g. scripts/ensure_pg.sh first)")
    db_name = url.rsplit("/", 1)[-1].split("?")[0]
    if not allow_live and db_name == "ice_cognitive":
        raise SystemExit(
            f"refusing to run E0 head-to-head against live DB {db_name!r}; "
            "point DATABASE_URL at ice_eval/ice_test or pass --allow-live"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", help="case dir name (repeatable)")
    parser.add_argument("--cases-dir", type=Path, default=None, help="override benchmark/cases directory")
    parser.add_argument("--arms", default=None, help="comma-separated arms (e.g. arm_a_model_alone)")
    parser.add_argument("--repeats", type=int, default=1, help="number of repeat runs per configuration")
    parser.add_argument("--allow-live", action="store_true")
    args = parser.parse_args(argv)

    try:
        from envfiles import load_env_files
        load_env_files()
    except Exception:
        pass

    import asyncio

    _guard_eval_db(allow_live=args.allow_live)

    arms_set = {a.strip() for a in args.arms.split(",") if a.strip()} if args.arms else None
    runs = max(1, int(args.repeats))
    for i in range(runs):
        report = asyncio.run(run_e0(args.case, cases_dir=args.cases_dir, arms=arms_set))
        out_dir = write_report(report)
        s = report["summary"]
        a_paths = {v["arm_a_model_alone"].get("path", "?") for v in report["per_case"].values()}
        prefix = f"[run {i+1}/{runs}] " if runs > 1 else ""
        print(f"{prefix}arm_a_model_alone (paths={sorted(a_paths)}):", json.dumps(s["arm_a_model_alone"]))
        print(f"{prefix}arm_b_plus_repointel:", json.dumps(s["arm_b_plus_repointel"]))
        print(f"{prefix}arm_c_full_ice:", json.dumps(s["arm_c_full_ice"]))
        print(f"{prefix}engine vs naive: {s['engine_added_value_vs_naive']}")
        print(f"{prefix}report: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
