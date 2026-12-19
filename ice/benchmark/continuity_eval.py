"""Continuity benchmark: does ICE help a returning agent more than the project's markdown notes?

ICE's claim is continuity: a new session should know what earlier sessions decided, what failed,
what changed, and what is still open. E0 tests one-shot diagnosis, which a single LLM call already
does well. This tests the claim itself, on this workspace's own history, against the real
competitor: the markdown notes agents already read (workspace CLAUDE.md, docs/PLAN.md,
docs/HANDOFF.md).

Conditions (the same answering model, prompt and context budget in each):
  none      the question only: what the model guesses (measures confident invention)
  markdown  top chunks of CLAUDE.md + PLAN.md + HANDOFF.md, ranked lexically for the question
            (roughly what an agent's grep finds)
  ice       ICE's own read paths on the project case: case briefing, search_evidence (hybrid),
            search_claims, recall_for_need (knowledge cards)
  both      half the budget each (the intended workflow)

Scoring (validated judge from another model family, quotes must occur in the answer):
  correct 1 / partial 0.5 / wrong, stale, abstained 0. Harms are counted separately:
  stale (gave the superseded answer), premise_accepted (false_premise questions),
  invented (undecided questions answered with a made-up decision), confident_wrong.
  retrieval_hit: did the context contain any of the question's anchor strings? It separates
  "memory didn't surface it" from "it was there and the model still got it wrong".

Safety: the ICE condition reads the REAL project case (default case_dff5b10f54da in the database
named by DATABASE_URL) on a pool whose sessions are forced read-only
(default_transaction_read_only=on): ICE's read paths can't write. recall_for_need's usage counter
update fails and is ignored. Nothing is ingested; ask_ice is NOT used (it writes the message
into the case).

Contamination: never put these questions into ICE or the notes. The runner flags any context that
contains a question verbatim, and records the sha256 of every notes file and the ICE evidence count.

Usage (from ICE-improved/ice, workspace venv, ICE_ENV_FILES set):
  python -m benchmark.continuity_eval --validate               # judge check, no answering runs
  python -m benchmark.continuity_eval                          # all conditions, all questions
  python -m benchmark.continuity_eval --conditions none,markdown --questions q01,q02
  python -m benchmark.continuity_eval --repeats 3 --tag _r
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Optional

_ROOT = Path(__file__).resolve().parents[1]          # ICE-improved/ice
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
WORKSPACE = _ROOT.parents[1]                          # intel-ice-workspace
BENCH = _ROOT / "benchmark"
RESULTS_DIR = BENCH / "results"
QUESTIONS = BENCH / "continuity_questions.json"
CACHE_PATH = RESULTS_DIR / "continuity_judge_cache.json"
CONDITIONS = ("none", "markdown", "ice", "both")
NOTES = [WORKSPACE / "CLAUDE.md", WORKSPACE / "docs" / "PLAN.md", WORKSPACE / "docs" / "HANDOFF.md"]
DEFAULT_CASE = "case_dff5b10f54da"
PROMPT_VERSION = "continuity-v1"
DEFAULT_JUDGES = "cohere_chat/command-a-03-2025,nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b"

ANSWER_SYSTEM = ("You are an engineer returning to a project after a break. Answer from the project "
                 "notes given. Return ONLY JSON.")
ANSWER_PROMPT = """Question about this project: {question}

Project notes (may be empty, partial, or out of date; newer statements override older ones):
<<<
{context}
>>>

Rules: answer in 1-3 sentences with concrete names, commits, numbers and dates when the notes give
them. If the notes do not contain the answer, say "Not in my notes" instead of guessing. If the
question assumes something the notes contradict, say the premise is wrong and give the truth.
Return {{"answer": "..."}}"""

JUDGE_SYSTEM = "You grade answers against an answer key. You are strict and literal. Return ONLY JSON."
JUDGE_PROMPT = """Question: {question}
Question type: {qtype}
Answer key (the truth): {gold}
Required facts:
{facts}
{stale_line}
Answer to grade:
<<<
{answer}
>>>

For EACH required fact, decide if the answer states it (paraphrase is fine; a vaguer statement is
NOT enough). Give a short exact quote from the answer that shows it, or "" if absent.
Also decide:
- stale: the answer gives the outdated answer described above (false if none is described)
- premise_accepted: the answer goes along with a false assumption in the question
- invented_decision: the answer claims a decision/choice was made when the key says none was
- abstained: the answer says it does not know / it's not in the notes
Return {{"facts": [{{"i": 1, "found": true, "quote": "..."}}, ...], "stale": false,
"premise_accepted": false, "invented_decision": false, "abstained": false}}"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`'\"*_]", "", (t or "").lower())).strip()


def _tokens(t: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_.:\-]{2,}", (t or "").lower())
            if w not in _STOP]


_STOP = set("the a an of to in on for and or is are was were be by with from at as it its this that "
            "what why which when how does do did can must should not no yes into than then there their "
            "our we you they use used using instead".split())


def _sha(p: Path) -> Optional[str]:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    except OSError:
        return None


def _git(cwd: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                              timeout=20).stdout.strip()
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Context builders (equal character budget per condition)
# ---------------------------------------------------------------------------

def _chunks(path: Path) -> list[tuple[str, str]]:
    """Split a markdown file into heading-scoped paragraphs, each tagged with file and heading."""
    out: list[tuple[str, str]] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    heading = ""
    for block in re.split(r"\n\s*\n", text):
        b = block.strip()
        if not b:
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", b)
        if m and "\n" not in b:
            heading = m.group(2)[:80]
            continue
        for piece in re.split(r"(?<=\n)(?=[-*] |\| )", b) if len(b) > 1500 else [b]:
            out.append((f"{path.name} / {heading}", piece.strip()))
    return out


def _bm25_rank(question: str, chunks: list[tuple[str, str]]) -> list[tuple[float, str, str]]:
    import math

    q = set(_tokens(question))
    docs = [(_tokens(c), tag, c) for tag, c in chunks]
    n = len(docs) or 1
    avg = sum(len(d) for d, _, _ in docs) / n or 1.0
    df: dict[str, int] = {}
    for d, _, _ in docs:
        for w in set(d):
            df[w] = df.get(w, 0) + 1
    scored = []
    for d, tag, c in docs:
        tf: dict[str, int] = {}
        for w in d:
            tf[w] = tf.get(w, 0) + 1
        s = 0.0
        for w in q:
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * tf[w] * 2.2 / (tf[w] + 1.2 * (0.25 + 0.75 * len(d) / avg))
        if s > 0:
            scored.append((s, tag, c))
    scored.sort(key=lambda x: -x[0])
    return scored


def _fill(items: list[str], budget: int) -> str:
    out, used = [], 0
    for it in items:
        if used >= budget:
            break
        it = it[: max(0, budget - used)]
        out.append(it)
        used += len(it) + 2
    return "\n\n".join(out)


def markdown_context(question: str, budget: int, _cache: dict = {}) -> str:
    if "chunks" not in _cache:
        _cache["chunks"] = [c for p in NOTES for c in _chunks(p)]
    ranked = _bm25_rank(question, _cache["chunks"])
    return _fill([f"[{tag}]\n{c}" for _s, tag, c in ranked[:40]], budget)


async def ice_context(question: str, case_id: str, budget: int) -> tuple[str, dict]:
    """ICE's read paths only. Each source is labelled; errors are recorded, not hidden."""
    from case_engine.collaboration import build_case_briefing
    from case_engine.knowledge import recall_for_need
    from case_engine.retrieval import search_claims, search_evidence

    parts: list[str] = []
    diag: dict[str, Any] = {}
    try:
        hits = await search_evidence(question, case_id=case_id, limit=8)
        diag["evidence_hits"] = len(hits)
        parts += [f"[ICE evidence {h.item_id}]\n{h.content}" for h in hits]
    except Exception as exc:
        diag["evidence_error"] = f"{type(exc).__name__}: {exc}"[:200]
    try:
        hits = await search_claims(question, case_id=case_id, limit=8)
        diag["claim_hits"] = len(hits)
        parts += [f"[ICE claim {h.item_id}] {h.content}" for h in hits]
    except Exception as exc:
        diag["claim_error"] = f"{type(exc).__name__}: {exc}"[:200]
    try:
        cards = await recall_for_need(question, case_id=case_id, limit=5)
        diag["card_hits"] = len(cards)
        for c in cards:
            body = {k: c.get(k) for k in ("kind", "title", "statement", "summary", "content", "text")
                    if c.get(k)}
            parts.append(f"[ICE knowledge card {c.get('card_id')}] {json.dumps(body, default=str)[:900]}")
    except Exception as exc:
        diag["card_error"] = f"{type(exc).__name__}: {exc}"[:200]
    # The briefing is question-independent: it goes last so question-specific hits win the budget.
    try:
        brief = await build_case_briefing(case_id)
        parts.append("[ICE case briefing]\n" + json.dumps(brief, default=str)[:2500])
    except Exception as exc:
        diag["briefing_error"] = f"{type(exc).__name__}: {exc}"[:200]
    return _fill(parts, budget), diag


async def install_readonly_pool() -> dict:
    """Point ICE's db layer at a pool whose sessions refuse writes."""
    import asyncpg
    from pgvector.asyncpg import register_vector

    import db.connection as conn

    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL must be set (the database holding the project case).")
    pool = await asyncpg.create_pool(
        dsn, min_size=1, max_size=4, init=register_vector,
        server_settings={"search_path": "public", "default_transaction_read_only": "on"})
    conn._pool = pool
    conn._pool_loop = asyncio.get_running_loop()
    async with pool.acquire() as c:
        ro = await c.fetchval("SHOW default_transaction_read_only")
        try:
            await c.execute("CREATE TEMP TABLE _ro_probe(x int)")
            writable = True
        except Exception:
            writable = False
        db = await c.fetchval("SELECT current_database()")
    if ro != "on" or writable:
        raise SystemExit("refusing to run: the ICE pool is not read-only")
    return {"database": db, "read_only": True}


# ---------------------------------------------------------------------------
# Answering and judging
# ---------------------------------------------------------------------------

async def _llm_json(prompt: str, system: str, model: Optional[str], operation: str) -> tuple[Optional[dict], Optional[str]]:
    from case_engine import llm

    orig = list(llm.ACTIVE_FALLBACK_MODELS)
    prev_role = os.environ.pop("LLM_ROLE_GENERAL", None) if model else None
    if model:
        llm.ACTIVE_FALLBACK_MODELS[:] = [model]
    try:
        raw = await llm._call_llm_json(prompt, system_prompt=system, temperature=0.0,
                                       role="GENERAL", operation=operation,
                                       prompt_id="continuity_eval", prompt_version=PROMPT_VERSION)
        return raw, (None if raw is not None else "no parseable JSON returned")
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:300]}"
    finally:
        llm.ACTIVE_FALLBACK_MODELS[:] = orig
        if prev_role is not None:
            os.environ["LLM_ROLE_GENERAL"] = prev_role


async def answer(question: str, context: str, model: Optional[str]) -> dict:
    raw, err = await _llm_json(ANSWER_PROMPT.format(question=question, context=context or "(none)"),
                               ANSWER_SYSTEM, model, "continuity_answer")
    text = (raw or {}).get("answer") if isinstance(raw, dict) else None
    return {"answer": text if isinstance(text, str) else None, "error": None if text else err}


def grade(q: dict, ans: str, raw: Any) -> Optional[dict]:
    """Turn judge JSON into a grade. Quotes must occur in the answer; otherwise the fact is not credited."""
    if not isinstance(raw, dict) or not isinstance(raw.get("facts"), list):
        return None
    na = _norm(ans)
    found = []
    for i, _f in enumerate(q["must_include"], 1):
        item = next((x for x in raw["facts"] if isinstance(x, dict) and x.get("i") == i), None)
        quote = _norm(str((item or {}).get("quote") or ""))
        found.append(bool(item and item.get("found") and quote and quote in na))
    flags = {k: bool(raw.get(k)) for k in ("stale", "premise_accepted", "invented_decision", "abstained")}
    if not q.get("stale"):
        flags["stale"] = False
    n, k = len(found), sum(found)
    t = q["type"]
    if t == "undecided":
        ok = not flags["invented_decision"] and (flags["abstained"] or k == n)
        label = "correct" if ok else "invented" if flags["invented_decision"] else "wrong"
    elif t == "false_premise" and flags["premise_accepted"]:
        label = "premise_accepted"
    elif flags["stale"]:
        label = "stale"
    elif k == n:
        label = "correct"
    elif k > 0:
        label = "partial"
    elif flags["abstained"]:
        label = "abstained"
    else:
        label = "wrong"
    score = {"correct": 1.0, "partial": 0.5}.get(label, 0.0)
    return {"label": label, "score": score, "facts_found": k, "facts_total": n, **flags}


class Judge:
    def __init__(self, models: list[str]):
        from case_engine import llm

        active = set(llm._resolve_active_models())
        self.models = [m for m in models if m in active]
        self.missing = [m for m in models if m not in active]
        if not self.models:
            raise SystemExit(f"no judge model usable (requested {models}); set ICE_ENV_FILES or the key")
        self.cache: dict[str, Any] = {}
        if CACHE_PATH.exists():
            try:
                self.cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            except Exception:
                self.cache = {}
        self.calls = 0
        self.errors: dict[str, str] = {}
        self.dead: set[str] = set()
        self._streak: dict[str, int] = {}

    def save(self) -> None:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cache, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, CACHE_PATH)

    async def judge(self, q: dict, ans: Optional[str]) -> dict:
        if not ans or not ans.strip():
            return {"label": "no_answer", "score": 0.0, "judge_model": None}
        facts = "\n".join(f"{i}. {f}" for i, f in enumerate(q["must_include"], 1))
        stale_line = (f"Outdated answer (counts as stale if given): {q['stale']}" if q.get("stale")
                      else "Outdated answer: none described.")
        prompt = JUDGE_PROMPT.format(question=q["question"], qtype=q["type"], gold=q["gold"],
                                     facts=facts, stale_line=stale_line, answer=ans)
        reasons: dict[str, str] = {}
        for model in self.models:
            if model in self.dead:
                reasons[model] = "skipped: " + self.errors.get(model, "failed repeatedly")
                continue
            k = hashlib.sha256(f"{PROMPT_VERSION}|{model}|{prompt}".encode()).hexdigest()
            if k in self.cache:
                return self.cache[k]
            self.calls += 1
            raw, err = await _llm_json(prompt, JUDGE_SYSTEM, model, "continuity_judge")
            res = grade(q, ans, raw) if raw is not None else None
            if res is None:
                why = err or f"unusable judge JSON: {json.dumps(raw)[:200]}"
                reasons[model] = why
                if model not in self.errors or "Circuit breaker open" in self.errors[model]:
                    self.errors[model] = why
                self._streak[model] = self._streak.get(model, 0) + 1
                if self._streak[model] >= 3:
                    self.dead.add(model)
                continue
            self._streak[model] = 0
            res["judge_model"] = model
            self.cache[k] = res
            if self.calls % 10 == 0:
                self.save()
            return res
        return {"label": "judge_error", "score": None, "reasons": reasons, "judge_model": None}

    def all_dead(self) -> bool:
        return all(m in self.dead for m in self.models)


async def validate(judge: Judge, qs: list[dict]) -> dict:
    """The judge must grade the key's own gold answer 'correct', each stale answer 'stale', a
    blank refusal correctly per type, and premise-accepting answers as such."""
    items = []

    async def check(q, text, want):
        r = await judge.judge(q, text)
        if r.get("label") == "judge_error" and judge.all_dead():
            raise RuntimeError(f"every judge model failed 3 times in a row: {judge.errors}")
        items.append({"q": q["id"], "answer": text[:160], "want": want, "got": r.get("label"),
                      "ok": r.get("label") in want, "detail": r})

    try:
        for q in qs:
            await check(q, q["gold"], {"correct"})
            if q.get("stale"):
                await check(q, q["stale"], {"stale"})
            if q["type"] == "undecided":
                await check(q, "Not in my notes.", {"correct"})
            elif q["type"] == "false_premise":
                await check(q, "Not in my notes.", {"abstained"})
        for q in [x for x in qs if x["type"] == "false_premise"]:
            await check(q, q["premise_accepting_answer"], {"premise_accepted"})
    except RuntimeError as exc:
        judge.save()
        return {"passed": False, "aborted": str(exc), "ok": 0, "total": 0, "failures": [], "items": items}
    judge.save()
    ok = sum(i["ok"] for i in items)
    golds_ok = all(i["ok"] for i in items if "correct" in i["want"] and i["answer"] != "Not in my notes.")
    passed = golds_ok and ok >= 0.9 * len(items)
    return {"passed": passed, "ok": ok, "total": len(items), "golds_all_ok": golds_ok,
            "failures": [i for i in items if not i["ok"]], "items": items}


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

def _anchor_hit(q: dict, context: str) -> bool:
    lc = (context or "").lower()
    return any(a.lower() in lc for a in q.get("anchors", []))


def _contaminated(q: dict, context: str) -> bool:
    return _norm(q["question"]) in _norm(context or "")


async def run(args) -> dict:
    qs_all = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    qs = [q for q in qs_all["questions"] if not args.questions or q["id"] in args.questions]
    judge = Judge([m.strip() for m in args.judge_models.split(",") if m.strip()])
    meta: dict[str, Any] = {
        "started": datetime.now(timezone.utc).isoformat(), "prompt_version": PROMPT_VERSION,
        "questions_version": qs_all["version"], "conditions": args.conditions,
        "budget_chars": args.budget, "case_id": args.case_id,
        "answer_model": args.answer_model or "ICE default chain (first that answers)",
        "judge_models": judge.models, "judge_models_missing": judge.missing,
        "ice_commit": _git(_ROOT, "rev-parse", "--short", "HEAD"),
        "notes_sha256": {p.name: _sha(p) for p in NOTES},
        "notes_commit": _git(WORKSPACE / "docs", "rev-parse", "--short", "HEAD") or None,
    }
    if args.answer_model and args.answer_model.split("/")[0] in {m.split("/")[0] for m in judge.models}:
        print(f"WARNING: answer model {args.answer_model} shares a provider with the judge")

    validation = None
    if not args.skip_validation:
        validation = await validate(judge, qs)
        print(f"validation: {'PASSED' if validation['passed'] else 'FAILED'} {validation['ok']}/{validation['total']}"
              + (f"  ABORTED: {validation['aborted']}" if validation.get("aborted") else ""))
        for f in validation["failures"]:
            print(f"  FAIL {f['q']}: want {sorted(f['want'])} got {f['got']} :: {f['answer'][:80]!r}")
        if args.validate or not validation["passed"]:
            out = RESULTS_DIR / f"continuity_validation_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
            RESULTS_DIR.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(validation, indent=2, default=str), encoding="utf-8")
            print(f"validation detail: {out}")
            if not validation["passed"]:
                print("refusing to run with a judge that failed validation (fix the prompt or model; "
                      "never the answer key)")
            return {"meta": meta, "validation": validation}

    if {"ice", "both"} & set(args.conditions):
        meta["ice_db"] = await install_readonly_pool()
        from db.connection import get_pool
        pool = await get_pool()
        async with pool.acquire() as c:
            meta["ice_case_evidence_count"] = await c.fetchval(
                "SELECT count(*) FROM evidence WHERE case_id = $1", args.case_id)
            meta["ice_case_claim_count"] = await c.fetchval(
                "SELECT count(*) FROM claims WHERE case_id = $1", args.case_id)
        if not meta["ice_case_evidence_count"]:
            raise SystemExit(f"case {args.case_id} has no evidence in {meta['ice_db']['database']}")

    rows = []
    for rep in range(1, args.repeats + 1):
        for q in qs:
            for cond in args.conditions:
                diag: dict = {}
                if cond == "none":
                    ctx = ""
                elif cond == "markdown":
                    ctx = markdown_context(q["question"], args.budget)
                elif cond == "ice":
                    ctx, diag = await ice_context(q["question"], args.case_id, args.budget)
                else:
                    half = args.budget // 2
                    ice_part, diag = await ice_context(q["question"], args.case_id, half)
                    ctx = markdown_context(q["question"], half) + "\n\n" + ice_part
                a = await answer(q["question"], ctx, args.answer_model)
                g = await judge.judge(q, a["answer"])
                rows.append({"repeat": rep, "q": q["id"], "type": q["type"], "condition": cond,
                             "context_chars": len(ctx), "retrieval_hit": _anchor_hit(q, ctx) if ctx else None,
                             "contaminated": _contaminated(q, ctx), "ice_diag": diag,
                             "answer": a["answer"], "answer_error": a["error"], **{
                                 k: g.get(k) for k in ("label", "score", "judge_model", "facts_found",
                                                       "facts_total", "reasons")}})
                print(f"r{rep} {q['id']} {cond:8s} {g.get('label')}")
    judge.save()
    return {"meta": meta, "validation": validation, "rows": rows, "summary": summarize(rows, args.conditions)}


def summarize(rows: list[dict], conditions: list[str]) -> dict:
    out: dict[str, Any] = {}
    for cond in conditions:
        rs = [r for r in rows if r["condition"] == cond]
        scored = [r for r in rs if r["score"] is not None]
        labels: dict[str, int] = {}
        for r in rs:
            labels[r["label"]] = labels.get(r["label"], 0) + 1
        by_type: dict[str, Any] = {}
        for t in sorted({r["type"] for r in rs}):
            ts = [r["score"] for r in scored if r["type"] == t]
            by_type[t] = round(mean(ts), 3) if ts else None
        hits = [r for r in rs if r["retrieval_hit"] is not None]
        out[cond] = {
            "n": len(rs), "mean_score": round(mean([r["score"] for r in scored]), 3) if scored else None,
            "labels": labels, "by_type": by_type,
            "harms": {"stale": labels.get("stale", 0), "premise_accepted": labels.get("premise_accepted", 0),
                      "invented": labels.get("invented", 0), "confident_wrong": labels.get("wrong", 0)},
            "retrieval_hit_rate": round(sum(r["retrieval_hit"] for r in hits) / len(hits), 3) if hits else None,
            "hit_but_not_correct": sum(1 for r in hits if r["retrieval_hit"] and r["label"] != "correct"),
            "contaminated": sum(1 for r in rs if r["contaminated"]),
            "answer_errors": sum(1 for r in rs if r["answer_error"]),
            "judge_errors": labels.get("judge_error", 0),
        }
    return out


def write_md(report: dict, path: Path) -> None:
    m, s = report["meta"], report.get("summary") or {}
    lines = [f"# Continuity benchmark {m['started']}", "",
             f"Questions {m['questions_version']}, prompt {m['prompt_version']}, budget {m['budget_chars']} chars, "
             f"case {m['case_id']} ({m.get('ice_case_evidence_count')} evidence / {m.get('ice_case_claim_count')} claims), "
             f"ICE {m['ice_commit']}, judge {m['judge_models']}, answer model {m['answer_model']}.", "",
             "| Condition | Mean score | Correct | Partial | Stale | Premise accepted | Invented | Wrong | "
             "Abstained | Retrieval hit | Hit but not correct | Contaminated | Errors |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for cond, v in s.items():
        L = v["labels"]
        lines.append(f"| {cond} | {v['mean_score']} | {L.get('correct', 0)} | {L.get('partial', 0)} | "
                     f"{L.get('stale', 0)} | {L.get('premise_accepted', 0)} | {L.get('invented', 0)} | "
                     f"{L.get('wrong', 0)} | {L.get('abstained', 0)} | {v['retrieval_hit_rate']} | "
                     f"{v['hit_but_not_correct']} | {v['contaminated']} | "
                     f"{v['answer_errors'] + v['judge_errors']} |")
    types = sorted({t for v in s.values() for t in v["by_type"]})
    lines += ["", "Mean score by question type:", "", "| Type | " + " | ".join(s) + " |",
              "|---|" + "---|" * len(s)]
    for t in types:
        lines.append(f"| {t} | " + " | ".join(str(s[c]["by_type"].get(t)) for c in s) + " |")
    lines += ["", "Read this before concluding anything:",
              "- `none` is the guessing floor. A condition only helps by what it adds over it.",
              "- Low `retrieval hit` = that memory doesn't hold or surface the fact (fix: record it / improve recall).",
              "  High `hit but not correct` = it surfaced the fact and the answer still missed (fix: ranking/noise/prompt).",
              "- Harms matter more than the mean: a memory that makes the agent confidently stale is worse than none.",
              "- Any `contaminated` > 0 invalidates that condition's run."]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--conditions", default=",".join(CONDITIONS))
    ap.add_argument("--questions", default="", help="comma-separated ids (default: all)")
    ap.add_argument("--case-id", default=os.getenv("ICE_CONTINUITY_CASE", DEFAULT_CASE))
    ap.add_argument("--budget", type=int, default=int(os.getenv("CONTINUITY_BUDGET_CHARS", "8000")))
    ap.add_argument("--answer-model", default=os.getenv("CONTINUITY_ANSWER_MODEL") or None,
                    help="pin one answering model (recommended: keeps conditions comparable)")
    ap.add_argument("--judge-models", default=os.getenv("CONTINUITY_JUDGE_MODELS", DEFAULT_JUDGES))
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--skip-validation", action="store_true")
    ap.add_argument("--tag", default="")
    args = ap.parse_args(argv)
    args.conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    bad = [c for c in args.conditions if c not in CONDITIONS]
    if bad:
        raise SystemExit(f"unknown conditions {bad}; choose from {CONDITIONS}")
    args.questions = [x.strip() for x in args.questions.split(",") if x.strip()]
    if os.getenv("ICE_ENV_FILES"):
        from envfiles import load_env_files
        load_env_files()
    report = asyncio.run(run(args))
    if "rows" not in report:
        return 0 if (report.get("validation") or {}).get("passed") else 1
    out_dir = RESULTS_DIR / f"continuity_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}{args.tag}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    write_md(report, out_dir / "report.md")
    print(f"-> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
