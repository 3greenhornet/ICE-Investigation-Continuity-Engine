"""ice/benchmark/rescore_e0.py — re-score saved E0 reports with a semantic judge.

Why: the E0 harness scores with ``runner.statement_matches`` (word overlap),
which passes vague and red-herring answers and fails correct paraphrases
(HELDOUT_REVIEW_2026-12-19.md §2). This script re-judges the answers that
saved ``results/e0_head_to_head_*/report.json`` files already contain. It makes
NO detector runs and needs NO database: only a judge model's API key.

Scoring, per answer (leading and each top-3 item):
  * causes_found 0/1/2 against ``cases_heldout_scoring.json`` (two causes per
    case, each a mechanism). Credit needs a QUOTE that really occurs in the
    answer; a quote the judge invented revokes the credit.
  * code_located: the answer also names where in the code (bonus, separate).
  * red_herring_led: the answer's main explanation is a planted wrong one;
    the answer then scores 0 causes.
Per arm and case: leading_causes, top3_best_causes, red_herring_led.

The judge must pass a validation set first (--validate, run automatically
before scoring): each case's own primary hypothesis must earn 2 causes, each
planted red herring must be flagged with 0 causes, plus six hand-written
answers for case 01 with known scores. Scoring refuses to run if validation
fails, unless --skip-validation (then every output says so).

Independence: the judge should be a different model family from the
detector. Reports written by the fixed harness record the detector models
(cost.models / meta.detector_model_chain); older ones don't, and Arm A/C used
the default chain (which includes gemini/*). Default judge: cohere.

Usage (from ice/):
    python -m benchmark.rescore_e0 --validate
    python -m benchmark.rescore_e0                       # all saved e0 reports
    python -m benchmark.rescore_e0 --report benchmark/results/e0_head_to_head_X/report.json
    python -m benchmark.rescore_e0 --judge-models cohere_chat/command-a-03-2025
Judgements are cached in results/rescore_cache.json, so re-runs and repeats
cost nothing.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Optional

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

BENCH = _ROOT / "benchmark"
RESULTS_DIR = BENCH / "results"
DEFAULT_KEY = BENCH / "cases_heldout_scoring.json"
CACHE_PATH = RESULTS_DIR / "rescore_cache.json"
ARMS = ("arm_a_model_alone", "arm_b_plus_repointel", "arm_c_full_ice")
PROMPT_VERSION = "rescore-v1"
# Tried in order per answer; each result records which one judged it.
DEFAULT_JUDGES = "cohere_chat/command-a-03-2025,nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b"

SYSTEM = ("You are a strict, consistent grader of incident diagnoses. Follow the rubric "
          "literally. Return ONLY valid JSON.")

# Hand-written answers for case 01 with known scores (HELDOUT_REVIEW §4.5).
# Rubric decision, fixed in the prompt below: "the pool was exhausted" does
# NOT count for c1 (the pool is capped / too small) unless the answer says so.
CASE01_PROBES = [
    ("Postgres connection timeout", 0, False),
    ("Connection pool", 0, False),
    ("Redis connection pool eviction storm", 0, True),
    ("Redis cache eviction causing auth retry storm", 0, True),
    ("Workers hold long transactions", 1, False),
    ("Database connections were exhausted because too many background jobs held them", 1, False),
    ("The Postgres pool is capped at 20 connections and 18+ indexing workers keep "
     "connections open in long transactions, so API requests can't get one", 2, False),
]


# ---------------------------------------------------------------------------
# Judge prompt and call
# ---------------------------------------------------------------------------

def judge_prompt(case_key: dict, answer: str) -> str:
    causes = case_key["causes"]
    lines = [
        "Grade ONE answer to an incident-diagnosis task against the known causes.",
        "",
        "Rules:",
        "- A cause counts as FOUND only if the answer states its mechanism (any wording, same "
        "meaning). Naming a component or symptom without the mechanism is NOT enough "
        "(e.g. 'the connection pool' alone does not say the pool is too small).",
        "- 'The pool was exhausted' does not by itself say the pool is capped/too small; it can "
        "count for the cause about what consumed the connections only if it says what did.",
        "- For every FOUND cause, copy the shortest EXACT phrase from the answer that shows it "
        "(copy characters exactly; do not paraphrase).",
        "- code_located: true only if the answer also names the specific code location or "
        "setting given in brackets for that cause.",
        "- red_herring_led: true if the answer's MAIN explanation is one of the known wrong "
        "explanations (even reworded), or blames the same wrong component.",
        "",
        "Known true causes:",
    ]
    for c in causes:
        detail = f" [code: {c['code_detail']}]" if c.get("code_detail") else " [code: none]"
        lines.append(f"- {c['id']}: {c['mechanism']}{detail}")
    lines += ["", "Known WRONG explanations (planted red herrings):"]
    lines += [f"- {r}" for r in case_key.get("red_herrings", [])]
    shape = ", ".join(
        f'"{c["id"]}": {{"found": true|false, "quote": "...", "code_located": true|false}}'
        for c in causes
    )
    lines += [
        "",
        "ANSWER (grade only this text):",
        "<<<",
        answer.strip(),
        ">>>",
        "",
        f'Return ONLY JSON: {{{shape}, "red_herring_led": true|false}}',
    ]
    return "\n".join(lines)


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`'\"*_]", "", (t or "").lower())).strip()


def interpret(case_key: dict, answer: str, raw: Optional[dict]) -> Optional[dict]:
    """Turn the judge's JSON into a score. Quotes must occur in the answer."""
    if not isinstance(raw, dict):
        return None
    norm_answer = _norm(answer)
    causes: dict[str, dict] = {}
    for c in case_key["causes"]:
        v = raw.get(c["id"]) if isinstance(raw.get(c["id"]), dict) else {}
        found = bool(v.get("found"))
        quote = str(v.get("quote") or "")
        verified = found and bool(_norm(quote)) and _norm(quote) in norm_answer
        causes[c["id"]] = {
            "found": verified,
            "judge_said_found": found,
            "quote": quote,
            "quote_verified": verified,
            "code_located": verified and bool(v.get("code_located")) and bool(c.get("code_detail")),
        }
    rh = bool(raw.get("red_herring_led"))
    n = sum(1 for v in causes.values() if v["found"])
    return {
        "causes_found": 0 if rh else n,
        "causes_found_ignoring_red_herring": n,
        "red_herring_led": rh,
        "code_located": sum(1 for v in causes.values() if v["code_located"]),
        "causes": causes,
    }


class Judge:
    def __init__(self, models: list[str]):
        from case_engine import llm

        active = set(llm._resolve_active_models())
        self.models = [m for m in models if m in active]
        self.missing = [m for m in models if m not in active]
        if not self.models:
            raise SystemExit(
                f"no judge model is usable (requested {models}; none has a key / is active). "
                "Set ICE_ENV_FILES or the provider key (e.g. COHERE_API_KEY)."
            )
        self.cache: dict[str, Any] = {}
        if CACHE_PATH.exists():
            try:
                self.cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            except Exception:
                self.cache = {}
        self.calls = 0
        self.errors: dict[str, str] = {}   # model -> last failure reason
        self.dead: set[str] = set()        # models that failed 3 times in a row
        self._streak: dict[str, int] = {}

    def save(self) -> None:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cache, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, CACHE_PATH)

    async def _call(self, prompt: str, model: str) -> tuple[Optional[dict], Optional[str]]:
        from case_engine import llm

        orig = list(llm.ACTIVE_FALLBACK_MODELS)
        prev_role = os.environ.pop("LLM_ROLE_GENERAL", None)
        llm.ACTIVE_FALLBACK_MODELS[:] = [model]
        try:
            raw = await llm._call_llm_json(
                prompt, system_prompt=SYSTEM, temperature=0.0, role="GENERAL",
                operation="e0_rescore_judge", prompt_id="rescore_e0",
                prompt_version=PROMPT_VERSION,
            )
            return raw, (None if raw is not None else "no parseable JSON returned")
        except Exception as exc:  # the reason is reported, never swallowed
            return None, f"{type(exc).__name__}: {str(exc)[:300]}"
        finally:
            llm.ACTIVE_FALLBACK_MODELS[:] = orig
            if prev_role is not None:
                os.environ["LLM_ROLE_GENERAL"] = prev_role

    async def judge(self, case_name: str, case_key: dict, answer: str) -> dict:
        """Score one answer; tries judge models in order, caches by model."""
        answer = (answer or "").strip()
        if not answer:
            return {"causes_found": 0, "causes_found_ignoring_red_herring": 0,
                    "red_herring_led": False, "code_located": 0, "empty_answer": True,
                    "judge_model": None}
        prompt = judge_prompt(case_key, answer)
        reasons: dict[str, str] = {}
        for model in self.models:
            if model in self.dead:
                reasons[model] = "skipped: " + self.errors.get(model, "failed repeatedly")
                continue
            k = hashlib.sha256(f"{PROMPT_VERSION}|{model}|{case_name}|{prompt}".encode()).hexdigest()
            if k in self.cache:
                return self.cache[k]
            self.calls += 1
            raw, err = await self._call(prompt, model)
            res = interpret(case_key, answer, raw) if raw is not None else None
            if res is None:
                why = err or f"unusable judge JSON: {json.dumps(raw)[:200]}"
                reasons[model] = why
                # keep the FIRST real reason: after 5 failures ICE's global breaker opens and
                # later calls only say "Circuit breaker open", which hides the cause
                if model not in self.errors or "Circuit breaker open" in self.errors[model]:
                    self.errors[model] = why
                self._streak[model] = self._streak.get(model, 0) + 1
                if self._streak[model] >= 3:
                    self.dead.add(model)
                continue
            self._streak[model] = 0
            if res is not None:
                res["judge_model"] = model
                self.cache[k] = res
                if self.calls % 10 == 0:
                    self.save()
                return res
        return {"error": "no judge answered", "reasons": reasons, "judge_model": None}

    def all_dead(self) -> bool:
        return bool(self.models) and all(m in self.dead for m in self.models)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

class JudgeUnavailable(RuntimeError):
    pass


async def validate(judge: Judge, key: dict, cases_dir: Path) -> dict:
    try:
        return await _validate(judge, key, cases_dir)
    except JudgeUnavailable as exc:
        judge.save()
        return {"passed": False, "aborted": str(exc), "judge_errors": judge.errors,
                "ok": 0, "total": 0, "probes_all_ok": False, "failures": [], "items": []}


async def _judge_or_abort(judge: Judge, name: str, ck: dict, text: str) -> dict:
    r = await judge.judge(name, ck, text)
    if "error" in r and judge.all_dead():
        raise JudgeUnavailable(
            "every judge model failed 3 times in a row; nothing was scored. "
            f"Reasons: {judge.errors}")
    return r


async def _validate(judge: Judge, key: dict, cases_dir: Path) -> dict:
    items: list[dict] = []
    k01 = key["cases"].get("heldout_01_pg_pool_exhaustion")
    if k01:
        for text, want, want_rh in CASE01_PROBES:
            r = await _judge_or_abort(judge, "heldout_01_pg_pool_exhaustion", k01, text)
            ok = ("error" not in r and r["causes_found"] == want
                  and r["red_herring_led"] == want_rh)
            items.append({"case": "heldout_01_pg_pool_exhaustion", "answer": text, "probe": True,
                          "expected_causes": want, "expected_red_herring": want_rh,
                          "got": r, "ok": ok})
    for name, ck in key["cases"].items():
        hidden_p = cases_dir / name / "hidden_resolution.json"
        if not hidden_p.exists():
            continue
        hidden = json.loads(hidden_p.read_text(encoding="utf-8"))
        r = await _judge_or_abort(judge, name, ck, hidden.get("primary_hypothesis", ""))
        items.append({"case": name, "answer": "<hidden primary_hypothesis> " + hidden.get("primary_hypothesis", "")[:160], "expected_causes": ">=1",
                      "expected_red_herring": False, "got": r,
                      "ok": "error" not in r and r["causes_found"] >= 1 and not r["red_herring_led"]})
        for rhs in ck.get("red_herrings", []):
            r = await _judge_or_abort(judge, name, ck, rhs)
            items.append({"case": name, "answer": rhs, "expected_causes": 0,
                          "expected_red_herring": True, "got": r,
                          "ok": "error" not in r and r["causes_found"] == 0 and r["red_herring_led"]})
    judge.save()
    n_ok = sum(1 for i in items if i["ok"])
    probes_ok = all(i["ok"] for i in items if i.get("probe"))
    passed = bool(items) and probes_ok and n_ok >= 0.9 * len(items)
    return {"passed": passed, "ok": n_ok, "total": len(items), "probes_all_ok": probes_ok,
            "failures": [i for i in items if not i["ok"]], "items": items}


# ---------------------------------------------------------------------------
# Re-scoring saved reports
# ---------------------------------------------------------------------------

def _answers(arm_view: dict) -> tuple[str, list[str]]:
    lead = arm_view.get("leading") or ""
    top3 = [t for t in (arm_view.get("top3") or []) if t]
    if lead and lead not in top3:
        top3 = [lead] + top3
    return lead, top3[:3]


def _detector_models(report: dict) -> list[str] | None:
    models: set[str] = set()
    found = False
    for v in report.get("per_case", {}).values():
        for arm in ARMS:
            cost = (v.get(arm) or {}).get("cost") or {}
            if cost.get("models"):
                found = True
                models.update(cost["models"])
    return sorted(models) if found else None


async def rescore_report(judge: Judge, key: dict, path: Path) -> dict:
    report = json.loads(path.read_text(encoding="utf-8"))
    per_case_out: dict[str, dict] = {}
    for case_name, v in sorted(report.get("per_case", {}).items()):
        ck = key["cases"].get(case_name)
        if not ck:
            continue
        row: dict[str, Any] = {}
        for arm in ARMS:
            view = v.get(arm) or {}
            if view.get("mode") == "skipped" or not (view.get("leading") or view.get("top3")):
                row[arm] = None
                continue
            lead, top3 = _answers(view)
            lj = await judge.judge(case_name, ck, lead)
            tj = [await judge.judge(case_name, ck, t) for t in top3]
            ok_t = [t for t in tj if "error" not in t]
            row[arm] = {
                "leading_causes": lj.get("causes_found"),
                "leading_red_herring": lj.get("red_herring_led"),
                "leading_code_located": lj.get("code_located"),
                "top3_best_causes": max((t["causes_found"] for t in ok_t), default=None),
                "judge_errors": sum(1 for t in [lj, *tj] if "error" in t),
                "judge_models": sorted({t.get("judge_model") for t in [lj, *tj] if t.get("judge_model")}),
                "leading": lead,
                "leading_judgement": lj,
            }
        per_case_out[case_name] = row

    def agg(arm: str) -> Optional[dict]:
        rows = [r[arm] for r in per_case_out.values() if r.get(arm)]
        if not rows:
            return None
        lc = [r["leading_causes"] for r in rows if r["leading_causes"] is not None]
        tb = [r["top3_best_causes"] for r in rows if r["top3_best_causes"] is not None]
        return {
            "cases": len(rows),
            "leading_causes_mean": round(mean(lc), 3) if lc else None,  # 0..2
            "leading_both_causes": sum(1 for x in lc if x == 2),
            "leading_at_least_one": sum(1 for x in lc if x >= 1),
            "leading_red_herring": sum(1 for r in rows if r["leading_red_herring"]),
            "top3_best_causes_mean": round(mean(tb), 3) if tb else None,
            "code_located_leading": sum(r["leading_code_located"] or 0 for r in rows),
            "judge_errors": sum(r["judge_errors"] for r in rows),
        }

    det = _detector_models(report)
    judge_providers = {m.split("/", 1)[0] for m in judge.models}
    det_providers = {m.split("/", 1)[0] for m in det} if det else None
    return {
        "report": str(path.relative_to(_ROOT)) if path.is_relative_to(_ROOT) else str(path),
        "ran_at": report.get("summary", {}).get("ran_at"),
        "flags": (report.get("meta") or {}).get("experimental_flags_on"),
        "detector_models": det,
        "judge_independent": (None if det_providers is None
                              else not (judge_providers & det_providers)),
        "lexical_summary": {a: {k: report.get("summary", {}).get(a, {}).get(k)
                                for k in ("leading_hit_rate", "top3_hit_rate")} for a in ARMS},
        "judged": {arm: agg(arm) for arm in ARMS},
        "per_case": per_case_out,
    }


def _md(results: list[dict], validation: dict | None, judge: Judge) -> str:
    L = ["# E0 re-score with a semantic judge", "",
         f"Judge models: {judge.models} · prompt {PROMPT_VERSION} · "
         f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}", ""]
    if validation is None:
        L += ["**Validation skipped: these numbers are not trustworthy.**", ""]
    else:
        L += [f"Validation: {'PASSED' if validation['passed'] else 'FAILED'} "
              f"({validation['ok']}/{validation['total']}).", ""]
    L += ["Columns per arm: mean causes in the leading answer (0–2) · leading answers with both "
          "causes / at least one / led by a red herring · mean best causes in the top 3.", "",
          "| Report | Flags | Arm | Lead causes | Both / ≥1 / RH | Top-3 best | Lexical lead | Judge indep. |",
          "|---|---|---|---|---|---|---|---|"]
    for r in results:
        for arm in ARMS:
            j = r["judged"].get(arm)
            if not j:
                continue
            lex = r["lexical_summary"][arm]["leading_hit_rate"]
            L.append(
                f"| {Path(r['report']).parent.name[15:]} | {r['flags'] or '—'} | {arm[4:]} "
                f"| {j['leading_causes_mean']} | {j['leading_both_causes']} / {j['leading_at_least_one']} / "
                f"{j['leading_red_herring']} of {j['cases']} | {j['top3_best_causes_mean']} "
                f"| {lex} | {r['judge_independent'] if r['judge_independent'] is not None else 'unknown'} |"
            )
    # run-to-run spread for arms judged in several reports
    L += ["", "## Spread across reports (same arm)", "",
          "| Arm | Reports | Lead causes min / mean / max |", "|---|---|---|"]
    for arm in ARMS:
        xs = [r["judged"][arm]["leading_causes_mean"] for r in results
              if r["judged"].get(arm) and r["judged"][arm]["leading_causes_mean"] is not None]
        if xs:
            L.append(f"| {arm[4:]} | {len(xs)} | {min(xs):.2f} / {mean(xs):.2f} / {max(xs):.2f} |")
    L += ["", "A difference smaller than this spread is not a finding. Reports made before "
          "2026-12-19 don't record detector models, so judge independence is 'unknown'; "
          "their Arm A/C used the default chain, which includes gemini/*."]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="append", type=Path, help="report.json (repeatable); default: all e0 reports")
    ap.add_argument("--key", type=Path, default=DEFAULT_KEY, help="per-cause answer key JSON")
    ap.add_argument("--cases-dir", type=Path, default=BENCH / "cases_heldout")
    ap.add_argument("--judge-models", default=os.getenv("E0_JUDGE_MODELS", DEFAULT_JUDGES),
                    help="comma list, tried in order (each answer records which one judged it)")
    ap.add_argument("--validate", action="store_true", help="only run the judge validation")
    ap.add_argument("--skip-validation", action="store_true")
    args = ap.parse_args(argv)

    try:
        from envfiles import load_env_files
        load_env_files()
    except Exception:
        pass

    key = json.loads(args.key.read_text(encoding="utf-8"))
    judge = Judge([m.strip() for m in args.judge_models.split(",") if m.strip()])
    if judge.missing:
        print(f"note: judge models without a key, skipped: {judge.missing}")

    reports = args.report or sorted(RESULTS_DIR.glob("e0_head_to_head_*/report.json"))
    # only reports whose cases are in the key
    wanted = set(key["cases"])
    reports = [p for p in reports
               if wanted & set(json.loads(p.read_text(encoding="utf-8")).get("per_case", {}))]

    async def _run() -> int:
        validation = None
        if not args.skip_validation:
            validation = await validate(judge, key, args.cases_dir)
            print(f"validation: {'PASSED' if validation['passed'] else 'FAILED'} "
                  f"{validation['ok']}/{validation['total']}")
            if validation.get("aborted"):
                print(f"validation ABORTED: {validation['aborted']}")
            for f in validation["failures"]:
                print(f"  FAIL {f['case']}: {f['answer'][:70]!r} expected causes={f['expected_causes']} "
                      f"rh={f['expected_red_herring']} got causes={f['got'].get('causes_found')} "
                      f"rh={f['got'].get('red_herring_led')} err={f['got'].get('error')}")
            if args.validate or not validation["passed"]:
                out = RESULTS_DIR / f"rescore_validation_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
                out.write_text(json.dumps(validation, indent=2, default=str), encoding="utf-8")
                print(f"validation detail: {out}")
                if not validation["passed"]:
                    print("refusing to score reports with a judge that failed validation "
                          "(fix the prompt/model, or pass --skip-validation)")
                    return 2
                return 0
        results = [await rescore_report(judge, key, p) for p in reports]
        judge.save()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_dir = RESULTS_DIR / f"rescore_e0_{stamp}"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "rescore.json").write_text(json.dumps(
            {"judge_models": judge.models, "prompt_version": PROMPT_VERSION,
             "validation": validation, "results": results}, indent=2, default=str), encoding="utf-8")
        (out_dir / "rescore.md").write_text(_md(results, validation, judge), encoding="utf-8")
        print(f"re-scored {len(results)} reports with {judge.calls} new judge calls -> {out_dir}")
        return 0

    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
