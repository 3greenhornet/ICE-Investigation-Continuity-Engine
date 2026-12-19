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
    # How much evidence the single call may read. 12000 was the historical
    # cut; scaled cases are bigger, and a fair "model alone" baseline should
    # get as much as a long-context model can take. Recorded per case, so a
    # loss caused by truncation is visible rather than credited to the engine.
    max_chars = _arm_a_max_chars()
    sent = corpus[:max_chars]
    sizes = {"evidence_chars": len(corpus), "chars_sent": len(sent),
             "truncated": len(corpus) > max_chars}

    path = "deterministic_naive"
    fallback_reason = "no LLM provider available"
    if llm_available():
        # the LLM slot: one call, raw text in, one explanation out.
        # (Never the evaluator's judge model — this is the ARM itself.)
        try:
            from case_engine.llm import _call_llm_json

            raw = await _call_llm_json(
                "You are diagnosing an incident. Read the evidence and name "
                "the single most likely root cause in one sentence, plus two "
                "alternatives.\n\nEVIDENCE:\n" + sent + "\n\n"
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
                    **sizes,
                }
            fallback_reason = "LLM returned no 'leading' field"
        except Exception as exc:  # quota / breaker: degrade, but say so
            fallback_reason = f"{type(exc).__name__}: {exc}"[:200]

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
        "fallback_reason": fallback_reason,
        "leading": best,
        "top3": [best] + alternatives,
        **sizes,
    }


def _arm_a_max_chars() -> int:
    import os

    try:
        return max(1000, int(os.getenv("E0_ARM_A_MAX_CHARS", "12000")))
    except ValueError:
        return 12000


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


ARMS = ("arm_a_model_alone", "arm_b_plus_repointel", "arm_c_full_ice")

# Which ICE_EXPERIMENTAL features can change which arm's RESULT inside this
# harness. Derived by reading the code (2026-12-19), not assumed:
#   - the runner (benchmark.runner.run_engine_on_case) never runs the
#     autopilot, so every autopilot.* knowledge source is unreachable;
#   - self_exam.* is only reached from the autopilot;
#   - drives.interest_boost is only reached through workspace.py, which
#     decision.py calls for EXPLORE cases, after ranking (held-out cases are
#     debug cases, and the score reads the ranking, not the decision);
#   - consult.ranked_findings changes the RepoIntel consult, i.e. arm B only.
# A flag that reaches no arm cannot be measured here: the run then measures
# run-to-run noise. main() refuses such runs unless --allow-unreachable-flags.
FLAG_REACH: dict[str, set[str]] = {
    "consult.ranked_findings": {"arm_b_plus_repointel"},
}


def _skipped() -> dict:
    return {"mode": "skipped", "leading": None, "top3": []}


def score_arm(arm_result: dict, hidden: dict) -> dict | None:
    """LEXICAL score (statement_matches). Kept for continuity with older
    reports; it is NOT a valid accuracy measure (it passes vague and
    red-herring answers and fails paraphrases; see
    HELDOUT_REVIEW_2026-12-19.md). Use benchmark/rescore_e0.py for the
    semantic judge. Returns None for a skipped arm."""
    if arm_result.get("mode") == "skipped":
        return None
    reference = hidden.get("primary_hypothesis", "")
    root_cause = hidden.get("root_cause", "")
    if "top3" in arm_result and "path" in arm_result:  # arm A shape
        leading = arm_result["leading"] or ""
        top3 = arm_result["top3"] or []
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
        "scorer": "lexical_statement_matches",
        "leading_hit": lead_hit,
        "top3_hit": t3_hit,
        "root_cause_hit": rc_hit,
    }


# ---------------------------------------------------------------------------
# Run metadata: what was actually run, so a step can be checked afterwards
# ---------------------------------------------------------------------------

_SECRET_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL")
_ENV_PREFIXES = ("ICE_", "ENABLE_", "EXPERIMENT", "AUTONOMY_LEVEL", "EMBEDDING_",
                 "LOCAL_LLM", "LLM_", "E0_", "ROUTER_", "CARD_JUDGE")


def _git(args: list[str], cwd: Path) -> str | None:
    import subprocess

    try:
        out = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                             text=True, timeout=15)
        return out.stdout.strip() if out.returncode == 0 else None
    except Exception:
        return None


def run_metadata(cases_dir: Path, arms: set[str]) -> dict:
    """Everything needed to tell two runs apart later. No secret values."""
    import os
    import platform

    env = {
        k: v for k, v in sorted(os.environ.items())
        if k.startswith(_ENV_PREFIXES) and not any(w in k.upper() for w in _SECRET_WORDS)
    }
    db_url = os.environ.get("DATABASE_URL", "")
    exp = os.environ.get("ICE_EXPERIMENTAL", "").strip()
    try:
        from case_engine import experimental

        flags_on = sorted(n for n in experimental.FEATURES if experimental.enabled(n))
    except Exception:
        flags_on = sorted(p.strip() for p in exp.split(",") if p.strip())
    reach = {f: sorted(FLAG_REACH.get(f, set()) & arms) for f in flags_on}
    try:
        from case_engine import llm

        chain = list(llm.ACTIVE_FALLBACK_MODELS)
    except Exception:
        chain = []
    repo_root = _ROOT.parent
    dirty = _git(["status", "--porcelain"], repo_root)
    return {
        "ice_commit": _git(["rev-parse", "HEAD"], repo_root),
        "ice_dirty_files": [ln[3:] for ln in (dirty or "").splitlines()][:200],
        "cases_dir": str(cases_dir),
        "arms_run": sorted(arms),
        "experimental_flags_on": flags_on,
        "flag_reach": reach,
        "unreachable_flags": sorted(f for f, a in reach.items() if not a),
        "detector_model_chain": chain,
        "arm_a_max_chars": _arm_a_max_chars(),
        "database": db_url.rsplit("/", 1)[-1].split("?")[0] if db_url else None,
        "env": env,
        "python": platform.python_version(),
        "scorer": "lexical_statement_matches (see rescore_e0.py for the semantic judge)",
    }


async def _db_now():
    """The database's clock: llm_ledger.created_at uses it, so cost windows
    must too (the Postgres container's clock may differ from the host's)."""
    try:
        from db.connection import get_pool

        pool = await get_pool()
        if pool is None:
            return None
        async with pool.acquire() as conn:
            return await conn.fetchval("SELECT clock_timestamp()")
    except Exception:
        return None


async def _ledger_window(t_start, t_end) -> dict | None:
    """LLM calls, tokens and models in [t_start, t_end] from llm_ledger.
    Arms run one after another in this process, so each window holds only
    that arm's calls (unless another process uses the same database)."""
    if t_start is None or t_end is None:
        return None
    try:
        from db.connection import get_pool

        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT model, operation, success, COALESCE(tokens_in, 0) AS tin, "
                "COALESCE(tokens_out, 0) AS tout FROM llm_ledger "
                "WHERE created_at >= $1 AND created_at <= $2",
                t_start, t_end,
            )
    except Exception:
        return None
    ops: dict[str, int] = {}
    for r in rows:
        ops[r["operation"]] = ops.get(r["operation"], 0) + 1
    return {
        "llm_calls": len(rows),
        "llm_failed_calls": sum(1 for r in rows if not r["success"]),
        "tokens_in": sum(int(r["tin"]) for r in rows),
        "tokens_out": sum(int(r["tout"]) for r in rows),
        "models": sorted({r["model"] for r in rows if r["success"]}),
        "by_operation": dict(sorted(ops.items())),
    }


async def _timed(coro_factory):
    t0_db = await _db_now()
    t0 = time.time()
    result = await coro_factory()
    cost = await _ledger_window(t0_db, await _db_now())
    return result, {"seconds": round(time.time() - t0, 1), **(cost or {"ledger": "unavailable"})}


async def run_e0(
    case_names: list[str] | None = None,
    cases_dir: Path | None = None,
    arms: set[str] | None = None,
) -> dict:
    root_dir = cases_dir or CASES_DIR
    names = case_names or sorted(
        p.name for p in root_dir.iterdir() if (p / "case.json").exists()
    )
    selected_arms = set(arms or ARMS)
    per_case: dict[str, dict] = {}
    t0 = time.time()
    for name in names:
        case_dir = str(root_dir / name)
        hidden = json.loads(
            (Path(case_dir) / "hidden_resolution.json").read_text(encoding="utf-8")
        )
        case_def = json.loads((Path(case_dir) / "case.json").read_text(encoding="utf-8"))
        repo = case_def.get("repo") or case_def.get("repo_id")

        a, a_cost = (await _timed(lambda: arm_a_model_alone(case_dir))
                     if "arm_a_model_alone" in selected_arms else (_skipped(), None))
        b, b_cost = (await _timed(lambda: arm_b_plus_repointel(case_dir, repo))
                     if "arm_b_plus_repointel" in selected_arms else (_skipped(), None))
        c, c_cost = (await _timed(lambda: arm_c_full_ice(case_dir))
                     if "arm_c_full_ice" in selected_arms else (_skipped(), None))

        def _engine_view(r: dict, cost: dict | None, extra: dict | None = None) -> dict:
            if r.get("mode") == "skipped":
                return {**r, "score": None, "cost": None}
            return {
                "path": r.get("induction_path", "pipeline"),
                "case_id": r.get("case_id"),
                "leading": r.get("leading_hypothesis_statement", ""),
                "top3": r.get("top3_hypothesis_statements", []),
                "hypothesis_count": r.get("hypothesis_count"),
                "claim_count": r.get("claim_count"),
                "evidence_count": r.get("evidence_count"),
                **(extra or {}),
                "score": score_arm(r, hidden),
                "cost": cost,
            }

        consult_raw = b.get("repointel_consult") if isinstance(b, dict) else None
        consult = dict(b.get("_consult", {})) if isinstance(b, dict) else {}
        if isinstance(consult_raw, dict):
            consult.update({
                "status": consult_raw.get("status"),
                "verdict": consult_raw.get("verdict"),
                "citations": len(consult_raw.get("citations") or []),
                "error": consult_raw.get("error"),
            })
        consult.pop("code_evidence_added", None)  # was 1 whenever anything came back

        per_case[name] = {
            "arm_a_model_alone": (
                {**a, "score": None, "cost": None} if a.get("mode") == "skipped"
                else {**a, "score": score_arm(a, hidden), "cost": a_cost}
            ),
            "arm_b_plus_repointel": _engine_view(b, b_cost, {"consult": consult}),
            "arm_c_full_ice": _engine_view(c, c_cost),
        }

    def _rate(arm: str, key: str) -> float | None:
        scored = [v[arm]["score"] for v in per_case.values() if v[arm]["score"] is not None]
        if not scored:
            return None  # arm skipped: n/a, never 0.0
        return sum(1 for s in scored if s[key]) / len(scored)

    def _delta(x: float | None, y: float | None) -> float | None:
        return None if x is None or y is None else round(x - y, 4)

    def _cost(arm: str) -> dict | None:
        cs = [v[arm]["cost"] for v in per_case.values() if v[arm].get("cost")]
        if not cs:
            return None
        return {
            "seconds": round(sum(c.get("seconds", 0) for c in cs), 1),
            "llm_calls": sum(c.get("llm_calls", 0) for c in cs),
            "tokens_in": sum(c.get("tokens_in", 0) for c in cs),
            "tokens_out": sum(c.get("tokens_out", 0) for c in cs),
            "models": sorted({m for c in cs for m in c.get("models", [])}),
        }

    rates = {
        arm: {
            "leading_hit_rate": _rate(arm, "leading_hit"),
            "top3_hit_rate": _rate(arm, "top3_hit"),
            "cost": _cost(arm),
        }
        for arm in ARMS
    }
    A, B, C = (rates[a] for a in ARMS)
    summary = {
        "cases": len(per_case),
        **rates,
        "engine_added_value_vs_naive": {
            "leading_delta": _delta(C["leading_hit_rate"], A["leading_hit_rate"]),
            "top3_delta": _delta(C["top3_hit_rate"], A["top3_hit_rate"]),
        },
        "repointel_added_value_vs_ice": {
            "leading_delta": _delta(B["leading_hit_rate"], C["leading_hit_rate"]),
            "top3_delta": _delta(B["top3_hit_rate"], C["top3_hit_rate"]),
        },
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "duration_s": round(time.time() - t0, 1),
    }
    return {"summary": summary, "per_case": per_case}


def _fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def _fmt_d(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.2f}"


def write_report(report: dict, tag: str = "") -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RESULTS_DIR / f"e0_head_to_head_{stamp}{tag}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(
        json.dumps(report, indent=2, default=str), encoding="utf-8"
    )
    s = report["summary"]
    meta = report.get("meta", {})
    lines = [
        "# E0 head-to-head (lexical scorer; re-score with rescore_e0.py)",
        "",
        f"Ran at {s['ran_at']} · {s['cases']} cases · {s['duration_s']}s · "
        f"commit {str(meta.get('ice_commit'))[:10]} · flags {meta.get('experimental_flags_on') or 'none'}",
        "",
        "| Arm | Leading hit | Top-3 hit | LLM calls | Seconds |",
        "|---|---|---|---|---|",
    ]
    for arm, label in zip(ARMS, ("A · model alone", "B · +RepoIntel", "C · full ICE")):
        c = s[arm].get("cost") or {}
        lines.append(
            f"| {label} | {_fmt(s[arm]['leading_hit_rate'])} | {_fmt(s[arm]['top3_hit_rate'])} "
            f"| {c.get('llm_calls', 'n/a')} | {c.get('seconds', 'n/a')} |"
        )
    lines += [
        "",
        f"Engine vs model alone: leading {_fmt_d(s['engine_added_value_vs_naive']['leading_delta'])}, "
        f"top-3 {_fmt_d(s['engine_added_value_vs_naive']['top3_delta'])}.",
        f"RepoIntel vs ICE: leading {_fmt_d(s['repointel_added_value_vs_ice']['leading_delta'])}, "
        f"top-3 {_fmt_d(s['repointel_added_value_vs_ice']['top3_delta'])}.",
        "",
        "The lexical scorer is not a valid accuracy measure (HELDOUT_REVIEW_2026-12-19.md). "
        "Treat these numbers as provisional until rescore_e0.py has judged this report.",
    ]
    if meta.get("unreachable_flags"):
        lines += ["", f"**Warning:** flags {meta['unreachable_flags']} cannot affect any arm "
                      "in this harness; differences vs baseline are run-to-run noise."]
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
    parser.add_argument("--tag", default="", help="suffix for the results folder, e.g. _baseline")
    parser.add_argument("--allow-live", action="store_true")
    parser.add_argument("--allow-unreachable-flags", action="store_true",
                        help="run even when an ICE_EXPERIMENTAL flag can't affect any selected arm")
    args = parser.parse_args(argv)

    try:
        from envfiles import load_env_files
        load_env_files()
    except Exception:
        pass

    import asyncio

    _guard_eval_db(allow_live=args.allow_live)

    arms_set = {a.strip() for a in args.arms.split(",") if a.strip()} if args.arms else set(ARMS)
    unknown = arms_set - set(ARMS)
    if unknown:
        raise SystemExit(f"unknown arm(s) {sorted(unknown)}; choose from {list(ARMS)}")
    cases_dir = args.cases_dir or CASES_DIR
    meta = run_metadata(cases_dir, arms_set)
    if meta["unreachable_flags"] and not args.allow_unreachable_flags:
        raise SystemExit(
            f"flags {meta['unreachable_flags']} cannot change any selected arm "
            f"{sorted(arms_set)} in this harness (see FLAG_REACH): the run would measure "
            "noise. Use a test that exercises them, or pass --allow-unreachable-flags."
        )
    runs = max(1, int(args.repeats))

    async def _all() -> None:
        # ONE event loop for every repeat: the asyncpg pool is bound to the
        # loop that created it, so asyncio.run() per repeat broke repeat 2+.
        for i in range(runs):
            report = await run_e0(args.case, cases_dir=cases_dir, arms=arms_set)
            report["meta"] = {**meta, "repeat": i + 1, "repeats": runs}
            out_dir = write_report(report, args.tag + (f"_r{i + 1}" if runs > 1 else ""))
            s = report["summary"]
            prefix = f"[run {i + 1}/{runs}] " if runs > 1 else ""
            a_paths = {v["arm_a_model_alone"].get("path", "skipped")
                       for v in report["per_case"].values()}
            for arm in ARMS:
                extra = f" (paths={sorted(a_paths)})" if arm == "arm_a_model_alone" else ""
                print(f"{prefix}{arm}{extra}: leading {_fmt(s[arm]['leading_hit_rate'])}, "
                      f"top3 {_fmt(s[arm]['top3_hit_rate'])}, cost {s[arm]['cost']}")
            print(f"{prefix}report: {out_dir}")

    asyncio.run(_all())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
