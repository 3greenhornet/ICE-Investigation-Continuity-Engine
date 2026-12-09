"""case_engine/problemogenesis.py — CI-PG: endogenous question generation.

The user's challenge (2026-12-09): *"the main problem itself is bringing
up or creating unresolved things, not continuing ones written manually."*
Continuing an existing question list — however well — is still borrowed
initiative. This module is where ICE creates its own intellectual
material: questions nobody wrote down for it.

Seven generators, one per source class (plan CI-PG §1):

    G1 model_discrepancy   intention vs implementation (mechanism map,
                           stalled goals)
    G2 learning_progress   our own worst-calibrated predictions
    G3 property_questions  RepoIntel findings: missing tests, unreachables
    G4 counterfactuals     scenario templates filled from live state
    G5 external_opportunities  unused donor mechanisms in the lab
    G6 open_exploration    mechanism pairs with no recorded interaction
    G7 open_perspective    the CI-2 generative observer (LLM arm)

Every output is a CANDIDATE, never a fact — it enters the ONE noticing
store (opportunity.py) and must survive the enforced lifecycle
Generate → Ground → Challenge → Test → Decide → Learn.

Three guardrails against the hallucinated-problem failure mode (Heuresis:
3222 runs, zero rated original, 40 fabrications — the plan's §6 caution):

    * originality gate   a resolved question's digest suppresses
                         regeneration for a cooldown (default 30d) — ICE
                         cannot parrot its own settled questions;
    * question-debt bankruptcy  an open speculative item whose
                         discriminating test never ran within
                         PG_BANKRUPT_DAYS is auto-dismissed WITH a lesson
                         — question volume is debt, not progress;
    * generator bandit   UCB sampling over generators by adjudication
                         yield — worthwhile questions earn runtime, noise
                         starves. Volume is never rewarded.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional

from case_engine.opportunity import (
    attach_challenge,
    open_opportunities,
    record_opportunity,
    reinforce_opportunity,
    resolve_opportunity,
    terminal_digests,
    _digest,
)

logger = logging.getLogger(__name__)

PG_SUPPRESS_DAYS = int(os.getenv("PG_SUPPRESS_DAYS", "30"))
PG_BANKRUPT_DAYS = int(os.getenv("PG_BANKRUPT_DAYS", "14"))
PG_MAX_CANDIDATES = int(os.getenv("PG_MAX_CANDIDATES", "12"))

# The bandit's reward table (plan CI-PG §1): adjudication yield per
# terminal outcome. confirmed is the goal; needs_human is worth something
# (it stopped bad work); falsified is progress but the question was wrong;
# dismissed is noise. There is no reward for GENERATING — only for being
# worth adjudicating.
YIELD_WEIGHTS = {"confirmed": 1.0, "needs_human": 0.7,
                 "falsified": 0.4, "dismissed": 0.0}


async def _async_empty_list() -> list:
    return []


# ---------------------------------------------------------------------------
# The generator context: everything a generator may look at, injected so
# tests can fake the world without faking the logic.
# ---------------------------------------------------------------------------

@dataclass
class GenContext:
    case_id: str
    repo: Optional[str] = None
    client: Any = None                 # RepoIntelClient or None
    now: Optional[datetime] = None
    pressure: Optional[float] = None
    facts: dict[str, Any] = field(default_factory=dict)
    # injectable data fetchers (tests replace these; production defaults
    # query the live stores). Each returns the raw material a generator
    # reasons over — the generator itself never touches SQL.
    fetch_audit_static: Callable[[], dict] = lambda: {}
    fetch_predictions: Callable[[], Awaitable[list[dict]]] = _async_empty_list
    fetch_stalled_goals: Callable[[], Awaitable[list[dict]]] = _async_empty_list
    fetch_lab_mechanisms: Callable[[], Awaitable[list[dict]]] = _async_empty_list
    fetch_knowledge_titles: Callable[[], Awaitable[list[str]]] = _async_empty_list
    fetch_mechanism_names: Callable[[], list[tuple[str, set, set]]] = lambda: []

    def __post_init__(self) -> None:
        if self.now is None:
            self.now = datetime.now(timezone.utc)


@dataclass
class Candidate:
    question: str
    classification: str = "opportunity"
    significance: float = 0.3
    evidence: list[dict[str, Any]] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    discriminating_test: str = ""
    generator: str = ""

    def as_row(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "classification": self.classification,
            "significance": self.significance,
            "evidence": self.evidence,
            "assumptions": self.assumptions,
            "discriminating_test": self.discriminating_test or None,
            "generator": self.generator,
        }


# ---------------------------------------------------------------------------
# G1 — model-based discrepancy: intention vs implementation
# ---------------------------------------------------------------------------

async def _g_model_discrepancy(ctx: GenContext) -> list[Candidate]:
    """Backward reasoning made concrete: the mechanism map declares what
    every mechanism produces and consumes; an orphan producer is a place
    where intention (a declaration) and implementation (no consumer)
    disagree. A stalled goal is the same disagreement one level up."""
    out: list[Candidate] = []
    try:
        audit = ctx.fetch_audit_static() or {}
    except Exception:
        audit = {}
    for item in (audit.get("orphan_producers") or [])[:3]:
        out.append(Candidate(
            question=(
                f"Mechanism flow '{item}' produces a type nothing consumes — "
                "is the consumer missing (defect) or the producer dead "
                "(cleanup we owe)?"
            ),
            classification="architectural_concern",
            significance=0.45,
            evidence=[{"kind": "mechanism_map", "item": item}],
            discriminating_test=(
                "Trace one concrete output of the producing mechanism: "
                "name the code location that reads it, or confirm none "
                "exists within the map's scope."
            ),
            generator="G1_model_discrepancy",
        ))
    for goal in (await ctx.fetch_stalled_goals())[:2]:
        out.append(Candidate(
            question=(
                f"Goal '{str(goal.get('title') or goal.get('goal_id'))[:80]}' "
                "has had no mechanism activity for 14+ days — is it blocked, "
                "stale, or wrongly modeled?"
            ),
            classification="risk",
            significance=0.4,
            evidence=[{"kind": "project_goals", "goal_id": goal.get("goal_id")}],
            discriminating_test=(
                "Run the goal's own maturity sync; a goal neither "
                "progressing nor blocked is wrongly modeled."
            ),
            generator="G1_model_discrepancy",
        ))
    return out


# ---------------------------------------------------------------------------
# G2 — learning progress: where our own model of the project is most wrong
# ---------------------------------------------------------------------------

async def _g_learning_progress(ctx: GenContext) -> list[Candidate]:
    """The Oudeyer/Kaplan move (plan §6): investigate where learning
    progress is possible — operationalised as our worst-calibrated
    predictions. Not 'what is novel' but 'where are we systematically
    wrong and could be less wrong'."""
    try:
        preds = [p for p in (await ctx.fetch_predictions())
                 if p.get("score") is not None
                 and p.get("status") in ("CONFIRMED", "REFUTED")]
    except Exception:
        preds = []
    if not preds:
        return []
    by_topic: dict[str, list[float]] = {}
    for p in preds:
        words = [w for w in str(p.get("statement") or "").split()
                 if not w.isdigit()][:8]
        topic = " ".join(words)[:60]
        by_topic.setdefault(topic, []).append(1.0 - float(p["score"]))  # brier
    ranked = sorted(
        ((t, sum(b) / len(b), len(b)) for t, b in by_topic.items() if len(b) >= 2),
        key=lambda t: -t[1],
    )
    out: list[Candidate] = []
    for topic, mean_brier, n in ranked[:2]:
        out.append(Candidate(
            question=(
                f"Our predictions about '{topic}…' are the worst calibrated "
                f"on the books (mean Brier {mean_brier:.2f}, n={n}) — what "
                "are we systematically wrong about there?"
            ),
            classification="risk",
            significance=0.5,
            evidence=[{"kind": "predictions", "topic": topic, "n": n,
                       "mean_brier": round(mean_brier, 3)}],
            discriminating_test=(
                "Re-predict three resolved items of that topic with the "
                "current model; if calibration does not improve, the "
                "mis-model is structural, not noise."
            ),
            generator="G2_learning_progress",
        ))
    return out


# ---------------------------------------------------------------------------
# G3 — property questions from RepoIntel findings
# ---------------------------------------------------------------------------

_PROPERTY_HINTS = ("test", "coverage", "unreachable", "todo", "complexity")


async def _g_property_questions(ctx: GenContext) -> list[Candidate]:
    """The Agentic-PBT move (plan §6): a finding is not just a defect to
    fix — it is a PROPERTY nobody tested. Each becomes 'what should hold
    that doesn't?' — a question, not a ticket."""
    if ctx.client is None:
        return []
    out: list[Candidate] = []
    try:
        rid = ctx.client.resolve_repo_id(ctx.repo) if hasattr(ctx.client, "resolve_repo_id") else None
        if ctx.repo and hasattr(ctx.client, "resolve_repo_id") and not rid:
            findings = []
        elif rid is not None:
            findings = list(ctx.client.get_findings(repo_id=rid, limit=10) or [])
        else:
            findings = list(ctx.client.get_findings(limit=10) or [])
    except Exception:
        return []
    for f in findings:
        ftype = str(f.get("finding_type") or f.get("rule_id") or "").lower()
        if not any(h in ftype for h in _PROPERTY_HINTS):
            continue
        out.append(Candidate(
            question=(
                f"RepoIntel flags '{f.get('message', '')[:100]}' at "
                f"{f.get('file_path')}:{f.get('line_start')} — what property "
                "SHOULD hold there, and is it testable?"
            ),
            classification="missing_capability" if "test" in ftype else "risk",
            significance=0.35,
            evidence=[{"kind": "repointel_finding", "id": f.get("id"),
                       "path": f.get("file_path"), "line": f.get("line_start")}],
            discriminating_test=(
                "State the invariant in one sentence; if it is checkable, "
                "write the test that pins it; if not, the finding is "
                "advisory and should be re-tiered."
            ),
            generator="G3_property_questions",
        ))
        if len(out) >= 2:
            break
    return out


# ---------------------------------------------------------------------------
# G4 — counterfactual imagination
# ---------------------------------------------------------------------------

def _is_self_repo(repo: Optional[str]) -> bool:
    """True when the case targets ICE itself (or has no external repo attached)."""
    if not repo:
        return True
    norm = repo.strip().lower()
    return "ice" in norm


def _counterfactual_templates(ctx: GenContext) -> list[tuple[str, str, float]]:
    """(question, test, significance) — filled from live state facts."""
    if not _is_self_repo(ctx.repo):
        repo_name = ctx.repo
        return [
            (f"If a key external dependency or database in {repo_name} fails mid-operation, "
             "which code paths fail loudly vs fail silently?",
             "Inject a dependency/connection error in a sandbox test and verify explicit error propagation.", 0.45),
            (f"If core assumptions or inputs in {repo_name} drift from tests, "
             "which modules lack assertions or integration guards?",
             "Audit high-centrality modules against existing test assertions and record missing invariants.", 0.4),
        ]
    facts = ctx.facts
    prov = facts.get("providers")
    prov_txt = f" ({prov} in the chain)" if prov else ""
    n_opp = facts.get("open_noticings")
    opp_txt = f" ({n_opp} → {2 * max(1, n_opp)})" if isinstance(n_opp, int) else ""
    return [
        (f"If the primary LLM provider goes down mid-case{prov_txt}, "
         "which mechanisms degrade visibly and which fail silently?",
         "Disable the primary provider for one autopilot step; every LLM "
         "consumer must record an explicit unavailable state, never a "
         "default-value success.", 0.5),
        ("If a collaborator returns a confident answer built on the same "
         "mistaken assumption as ours, what in the architecture catches it?",
         "Feed two same-family models one poisoned premise; the referee "
         "must reject grounding that cites only the shared assumption.", 0.45),
        (f"If open noticings double{opp_txt}, does attention "
         "still surface the significant ones or drown them?",
         "Seed 2× synthetic noticings with known significance; measure "
         "recall@briefing before/after.", 0.35),
        ("If the project's own index is a week stale, which decisions were "
         "made against a world that no longer exists?",
         "Compare three recent grounded verdicts against a fresh re-index; "
         "any flip means staleness pressure is underweighted.", 0.4),
    ]


async def _g_counterfactuals(ctx: GenContext) -> list[Candidate]:
    """What could happen — generated without any existing bug. Rotates by
    tick so every pass does not ask the same two scenarios."""
    templates = _counterfactual_templates(ctx)
    if not templates:
        return []
    seed = hashlib.sha1(
        f"{ctx.case_id}:{ctx.now.strftime('%Y%m%d%H')}".encode()
    ).digest()
    start = seed[0] % len(templates)
    picks = [templates[(start + i) % len(templates)] for i in range(2)]
    return [
        Candidate(
            question=q, classification="risk", significance=s,
            assumptions=["the scenario has not already been mitigated"],
            discriminating_test=t,
            generator="G4_counterfactuals",
        )
        for q, t, s in picks
    ]


# ---------------------------------------------------------------------------
# G5 — external opportunities: unused donor mechanisms
# ---------------------------------------------------------------------------

async def _g_external_opportunities(ctx: GenContext) -> list[Candidate]:
    """The premature-collapse probe (plan CI-PG §1 G5): a donor mechanism
    sitting unused in the lab is a borrowed idea we evaluated as
    inapplicable — or never evaluated at all. The question separates the
    two; it never assumes the mechanism is good."""
    try:
        mechs = await ctx.fetch_lab_mechanisms()
        titles = {t.lower() for t in (await ctx.fetch_knowledge_titles())}
    except Exception:
        return []
    out: list[Candidate] = []
    for m in mechs:
        name = str(m.get("name") or "")[:60]
        if not name or m.get("decision") in ("adopted", "rejected"):
            continue
        if any(name.lower() in t for t in titles):
            continue  # already discussed in a knowledge card
        out.append(Candidate(
            question=(
                f"Donor mechanism '{name}' (from {m.get('field', '?')}) sits "
                "unused in the lab — would it prevent the failure class it "
                "was donated for, or is it genuinely inapplicable here?"
            ),
            classification="opportunity",
            significance=0.3,
            evidence=[{"kind": "mechanism_lab", "name": name}],
            discriminating_test=(
                "Name the concrete failure class and the ICE mechanism "
                "that owns it today; only if none owns it may the donor "
                "be proposed (lab_change request, user approval)."
            ),
            generator="G5_external_opportunities",
        ))
        if len(out) >= 2:
            break
    return out


# ---------------------------------------------------------------------------
# G6 — open exploration: mechanism pairs with no recorded interaction
# ---------------------------------------------------------------------------

async def _g_open_exploration(ctx: GenContext) -> list[Candidate]:
    """Diverse exploration, not failure-driven: two mechanisms with no
    shared type and no recorded interaction are the cheapest unit of
    'what if'. Rotates by tick; significance stays low on purpose —
    exploration must never outrank evidence."""
    if not _is_self_repo(ctx.repo):
        return []  # ICE mechanism_map pairs apply to ICE itself, not external repos
    try:
        mechs = ctx.fetch_mechanism_names() or []
    except Exception:
        return []
    if len(mechs) < 2:
        return []
    seed = hashlib.sha1(
        f"{ctx.case_id}:g6:{ctx.now.strftime('%Y%m%d%H')}".encode()
    ).digest()
    a = seed[0] % len(mechs)
    b = seed[1] % len(mechs)
    if a == b:
        b = (b + 1) % len(mechs)
    (na, pa, ca), (nb, pb, cb) = mechs[a], mechs[b]
    if pa & cb or ca & pb:
        return []  # they already interact — not an exploration candidate
    return [Candidate(
        question=(
            f"What would {na} × {nb} make possible that neither does "
            "alone? No interaction path is recorded between them."
        ),
        classification="opportunity",
        significance=0.25,
        evidence=[{"kind": "mechanism_map", "pair": [na, nb]}],
        discriminating_test=(
            "State the composite capability in one sentence with the "
            "type it would produce; if no consumer would want that type, "
            "the pair is not worth proposing."
        ),
        generator="G6_open_exploration",
    )]


# ---------------------------------------------------------------------------
# G7 — the open perspective (CI-2 observer; LLM arm, unchanged)
# ---------------------------------------------------------------------------

async def _g_open_perspective(ctx: GenContext) -> list[Candidate]:
    """Thin adapter: the CI-2 generative observer IS a problem generator —
    it admits its own noticings directly. This arm exists so the runtime
    can schedule it under the same budget/gating discipline as G1–G6
    instead of a special case. The observer's own report is stashed on
    ctx.facts["g7_report"] so the pass report stays honest about what
    the perspective arm contributed."""
    from case_engine.generative_observer import observe_generatively

    rep = await observe_generatively(ctx.case_id, repo=ctx.repo, max_observations=5)
    ctx.facts["g7_report"] = {
        k: rep.get(k) for k in (
            "status", "perspective", "observations", "grounded",
            "speculative", "human_decisions", "admitted_new")
    }
    return []  # noticings already recorded by the observer itself


GENERATORS: dict[str, Callable[[GenContext], Any]] = {
    "G1_model_discrepancy": _g_model_discrepancy,
    "G2_learning_progress": _g_learning_progress,
    "G3_property_questions": _g_property_questions,
    "G4_counterfactuals": _g_counterfactuals,
    "G5_external_opportunities": _g_external_opportunities,
    "G6_open_exploration": _g_open_exploration,
    "G7_open_perspective": _g_open_perspective,
}
DETERMINISTIC_GENERATORS = tuple(
    k for k in GENERATORS if k != "G7_open_perspective"
)


# ---------------------------------------------------------------------------
# Convergence: two independent generators, one noticing (2026-12-09)
# ---------------------------------------------------------------------------

_CONVERGENCE_STOP = {
    "is", "are", "there", "does", "do", "the", "a", "an", "what", "which",
    "who", "where", "how", "why", "when", "in", "on", "of", "to", "for",
    "with", "and", "or", "it", "its", "this", "that", "we", "our", "should",
    "would", "could", "can", "be", "been", "was", "were", "any", "have",
    "has", "had", "not", "no", "if", "but", "than", "then", "so",
}
CONVERGENCE_JACCARD = float(os.getenv("PG_CONVERGENCE_JACCARD", "0.6"))


def _content_tokens(text: str) -> set[str]:
    """Alphanumeric content tokens, lightly stemmed so paraphrases match:
    'swallowing'/'swallows'/'swallowed' all reduce to a common stem. The
    crude suffix rules are deliberate — deterministic, transparent, and
    good enough for a 0.6 Jaccard gate (a real embedder would be overkill
    here; this runs on every candidate of every pass)."""
    out: set[str] = set()
    for w in re.findall(r"[a-zA-Z0-9_]+", (text or "").lower()):
        if not w or w in _CONVERGENCE_STOP:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > 5 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.add(w)
    return out


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def find_convergence(
    question: str,
    generator: str,
    open_rows: list[dict[str, Any]],
) -> tuple[Optional[dict[str, Any]], str]:
    """Does an OPEN noticing from a DIFFERENT generator already cover this
    question? Two match modes, strongest first:

    "digest"  — same normalized question text (the store's own key)
    "lexical" — content-token Jaccard >= CONVERGENCE_JACCARD

    Same-generator rows are deliberately ignored: re-noticing your own
    open item is the echo chamber, not convergence, and stays suppressed.
    Returns (row, mode) or (None, "").
    """
    if not open_rows:
        return None, ""
    q_digest = _digest(question)
    q_tokens = _content_tokens(question)
    for row in open_rows:
        row_gen = str(row.get("generator") or "")
        if not row_gen or row_gen == generator:
            continue
        if row.get("obs_digest") == q_digest:
            return row, "digest"
        row_tokens = _content_tokens(str(row.get("observation") or ""))
        if _jaccard(q_tokens, row_tokens) >= CONVERGENCE_JACCARD:
            return row, "lexical"
    return None, ""


# ---------------------------------------------------------------------------
# The bandit: UCB over generators on adjudication yield
# ---------------------------------------------------------------------------

def generator_yield(stats: dict[str, int]) -> float:
    """Mean adjudication yield of one generator's terminal outcomes."""
    total = sum(stats.get(k, 0) for k in YIELD_WEIGHTS)
    if total == 0:
        return 0.0
    return sum(stats.get(k, 0) * w for k, w in YIELD_WEIGHTS.items()) / total


def ucb_order(stats_by_gen: dict[str, dict[str, int]], ids: list[str],
              c: float = 1.0) -> list[str]:
    """UCB-ordered generator ids — untried generators explore first
    (infinite-optimism arm pull), tried ones exploit proven yield."""
    totals = {
        g: sum(stats_by_gen.get(g, {}).get(k, 0) for k in YIELD_WEIGHTS)
        for g in ids
    }
    grand = sum(totals.values())
    out: list[tuple[float, str]] = []
    for g in ids:
        n = totals[g]
        if n == 0:
            out.append((float("inf"), g))
            continue
        mean = generator_yield(stats_by_gen[g])
        bonus = c * math.sqrt(math.log(max(grand, 2)) / n)
        out.append((mean + bonus, g))
    out.sort(key=lambda t: (-t[0], t[1]))
    return [g for _, g in out]


async def generator_stats() -> dict[str, dict[str, int]]:
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return {}
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT generator, confirmed, needs_human, falsified, "
                "dismissed, suppressed, open_now FROM pg_generator_stats"
            )
    except Exception:
        return {}
    return {
        r["generator"]: {
            "confirmed": r["confirmed"], "needs_human": r["needs_human"],
            "falsified": r["falsified"], "dismissed": r["dismissed"],
            "suppressed": r["suppressed"], "open_now": r["open_now"],
        }
        for r in rows
    }


async def _bump_suppressed(generator: str) -> None:
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO pg_generator_stats (generator, suppressed) "
                "VALUES ($1, 1) ON CONFLICT (generator) DO UPDATE "
                "SET suppressed = pg_generator_stats.suppressed + 1, "
                "updated_at = now()", generator,
            )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# The pass: run selected generators through the originality gate
# ---------------------------------------------------------------------------

def _production_context(case_id: str, repo: Optional[str],
                        client: Any) -> GenContext:
    """A GenContext wired to the live stores (the default fetchers).
    Fetchers are async (the stores are async); every one degrades to
    empty on failure — a generator never crashes the pass."""
    from case_engine.knowledge import list_cards
    from case_engine.mechanism_lab import list_mechanisms
    from case_engine.mechanism_map import MECHANISMS, audit_static
    from case_engine.predictions import list_predictions
    from db.connection import get_pool

    async def _stalled_goals() -> list[dict]:
        try:
            pool = await get_pool()
            if pool is None:
                return []
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT goal_id, title FROM project_goals "
                    "WHERE case_id=$1 AND status='active' "
                    "AND updated_at < now() - interval '14 days' LIMIT 3",
                    case_id,
                )
            return [dict(r) for r in rows]
        except Exception:
            return []

    async def _predictions() -> list[dict]:
        try:
            return list(await list_predictions(case_id=case_id))
        except Exception:
            return []

    async def _lab() -> list[dict]:
        try:
            return list(await list_mechanisms())
        except Exception:
            return []

    async def _titles() -> list[str]:
        try:
            cards = await list_cards(limit=200)
            return [str(c.get("title") or "") for c in cards]
        except Exception:
            return []

    def _mechs() -> list[tuple[str, set, set]]:
        return [(m.name, set(m.produces), set(m.consumes)) for m in MECHANISMS]

    ctx = GenContext(case_id=case_id, repo=repo, client=client)
    ctx.fetch_audit_static = audit_static
    ctx.fetch_predictions = _predictions
    ctx.fetch_stalled_goals = _stalled_goals
    ctx.fetch_lab_mechanisms = _lab
    ctx.fetch_knowledge_titles = _titles
    ctx.fetch_mechanism_names = _mechs
    return ctx


async def run_problemogenesis(
    case_id: str,
    repo: Optional[str] = None,
    *,
    llm: bool = False,
    client: Any = None,
    ctx: Optional[GenContext] = None,
    max_candidates: int = PG_MAX_CANDIDATES,
) -> dict[str, Any]:
    """One generation pass. Candidates are recorded through the ONE
    noticing store with their generator named; suppressed duplicates are
    counted, never admitted; the report is honest about what ran."""
    if client is None and repo:
        try:
            from case_engine.collaboration import _safe_repo_client

            client = _safe_repo_client(repo)
        except Exception:
            client = None
    context = ctx or _production_context(case_id, repo, client)

    stats = await generator_stats()
    ids = list(DETERMINISTIC_GENERATORS)
    if llm:
        ids.append("G7_open_perspective")
    ordered = ucb_order(stats, ids)

    # the originality gate's list — resolved questions are cooldown-suppressed
    suppressed_digests = await terminal_digests(case_id, PG_SUPPRESS_DAYS)
    # the convergence pool: OPEN rows, kept fresh as this pass admits new
    # ones, so later generators in the SAME pass can converge with earlier
    # ones instead of re-recording the same noticing.
    open_pool: list[dict[str, Any]] = await open_opportunities(case_id, limit=100)

    admitted = 0
    suppressed = 0
    converged = 0
    by_generator: dict[str, int] = {}
    for gen_id in ordered:
        if admitted >= max_candidates:
            break
        try:
            candidates = await GENERATORS[gen_id](context)
        except Exception as exc:
            logger.warning("problemogenesis %s failed: %s", gen_id, exc)
            by_generator[gen_id] = 0
            continue
        n = 0
        for cand in candidates:
            if admitted >= max_candidates:
                break
            if not cand.question or not cand.question.strip():
                continue
            if _digest(cand.question) in suppressed_digests:
                suppressed += 1
                await _bump_suppressed(gen_id)
                continue
            # convergence check: an OPEN row from a DIFFERENT generator
            # already covering this question. Reinforce, never re-record.
            conv_row, conv_mode = find_convergence(
                cand.question, gen_id, open_pool)
            if conv_row is not None:
                reinforced = await reinforce_opportunity(
                    case_id, conv_row["opp_id"],
                    via=conv_mode, generator=gen_id,
                    question=cand.question,
                )
                if reinforced is not None:
                    converged += 1
                    # refresh the pool entry so a third generator sees
                    # the bumped significance, not the stale row
                    open_pool = [
                        reinforced if r["opp_id"] == reinforced["opp_id"]
                        else r for r in open_pool]
                continue
            row = await record_opportunity(
                case_id,
                cand.question,
                origin=f"pg:{gen_id}",
                classification=cand.classification,
                significance=cand.significance,
                evidence=cand.evidence,
                assumptions=cand.assumptions,
                discriminating_test=cand.discriminating_test,
                generator=gen_id,
                pressure=context.pressure,
            )
            if row is not None:
                admitted += 1
                n += 1
                open_pool.append(row)
        by_generator[gen_id] = n

    # G7 records its own noticings internally; surface its numbers so the
    # report is honest about every generator's contribution.
    g7 = context.facts.get("g7_report")
    if g7:
        by_generator["G7_open_perspective"] = int(g7.get("admitted_new") or 0)

    return {
        "case_id": case_id,
        "ran": ordered,
        "admitted": admitted,
        "suppressed": suppressed,
        "converged": converged,
        "by_generator": by_generator,
        "originality_window_days": PG_SUPPRESS_DAYS,
    }


# ---------------------------------------------------------------------------
# Adjudication: challenge → bankruptcy → lesson graduation
# ---------------------------------------------------------------------------

_COMPETING_TEMPLATES = {
    "risk": [
        "The risk is real but already mitigated elsewhere — find the "
        "mitigation before escalating.",
        "The signal is a stale-model artifact — the code changed after "
        "the observation was grounded.",
    ],
    "missing_capability": [
        "The capability exists but under a different name — search the "
        "project's own vocabulary first.",
        "The capability is deliberately absent (a documented trade-off) — "
        "check the decision log before proposing to build it.",
    ],
    "architectural_concern": [
        "The concern is scoped to legacy code scheduled for removal — "
        "verify the removal plan before investing.",
        "The pattern is intentional (an alternative generator, not an "
        "orphan) — several producers of one type can be legitimate.",
    ],
    "opportunity": [
        "The opportunity is already captured as a standing interest — "
        "reinforce it instead of duplicating it.",
        "The opportunity conflicts with a consolidation law — check the "
        "ecology chain before proposing a new mechanism.",
    ],
}
_COMPETING_TEMPLATES.setdefault("defect", [
    "Not a defect but a deliberate degradation path — check the error "
    "handling contract.",
    "A test-fixture artifact, not production behavior — reproduce "
    "outside the suite first.",
])
_COMPETING_TEMPLATES.setdefault("contradiction", [
    "A scope mismatch, not a contradiction — the claims may hold in "
    "different scopes.",
    "A temporal mismatch — one claim predates a change the other "
    "postdates.",
])
_COMPETING_TEMPLATES.setdefault("opportunity", _COMPETING_TEMPLATES["opportunity"])


async def _competing_explanations(row: dict[str, Any]) -> list[str]:
    """Deterministic challenge step (offline). Live arm: the reasoning
    collaborator; this template set is the floor that always runs."""
    return list(_COMPETING_TEMPLATES.get(row.get("classification"), []))[:2]


def _age_days(row: dict[str, Any], now: datetime) -> float:
    created = row.get("created_at")
    if isinstance(created, str):
        try:
            created = datetime.fromisoformat(created)
        except ValueError:
            return 0.0
    if created is None:
        return 0.0
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return (now - created).total_seconds() / 86400.0


async def adjudicate_open(
    case_id: str,
    *,
    max_n: int = 3,
    now: Optional[datetime] = None,
    bankrupt_days: Optional[int] = None,
) -> dict[str, Any]:
    """Pay the question debt, oldest first.

    * CHALLENGE every unchallenged open row (competing explanations
      attached — no single-explanation collapse);
    * BANKRUPT rows older than PG_BANKRUPT_DAYS whose discriminating test
      never ran: dismissed WITH a recorded lesson (volume is debt);
    * GRADUATE lessons of confirmed/falsified rows to knowledge cards
      (the Learn step) — done by callers that resolve rows; bankruptcy
      graduates its own lesson here.
    """
    now = now or datetime.now(timezone.utc)
    bankrupt_days = PG_BANKRUPT_DAYS if bankrupt_days is None else bankrupt_days
    rows = await open_opportunities(case_id, limit=50, order="oldest")
    challenged = 0
    bankrupt = 0
    lessons = 0
    for row in rows:
        if challenged + bankrupt >= max_n:
            break
        if row.get("outcome") != "open":
            continue
        age = _age_days(row, now)
        if age >= bankrupt_days and not row.get("competing"):
            # bankruptcy: the question sat, unchallenged and untested, past
            # its term — dismiss with the lesson named
            ok = await resolve_opportunity(
                case_id, row["opp_id"], "dismissed",
                note=f"question-debt bankruptcy: open {age:.0f}d without its "
                     "discriminating test ever running",
            )
            if ok:
                bankrupt += 1
                card = await _graduate_lesson(
                    case_id, row,
                    "Question debt must be paid or cancelled — an untested "
                    "question past its term is noise, not backlog.",
                )
                lessons += 1 if card else 0
            continue
        if not row.get("competing"):
            competing = await _competing_explanations(row)
            if competing:
                await attach_challenge(case_id, row["opp_id"], competing)
                challenged += 1
    return {
        "case_id": case_id, "examined": len(rows),
        "challenged": challenged, "bankrupt": bankrupt,
        "lessons_graduated": lessons, "bankrupt_days": bankrupt_days,
    }


async def _graduate_lesson(
    case_id: str, row: dict[str, Any], lesson: str
) -> Optional[dict[str, Any]]:
    """The Learn step: a resolved question's lesson becomes a knowledge
    card, so the lesson outlives the row and future generations see it."""
    try:
        from case_engine.knowledge import record_card

        return await record_card(
            kind="lesson",
            title=f"pg-lesson: {str(row.get('observation'))[:100]}",
            content=lesson,
            topic=f"problemogenesis/{row.get('generator') or 'unknown'}",
            source=f"pg:{row.get('generator') or 'unknown'}",
            case_id=case_id,
            provenance={"opp_id": row.get("opp_id"),
                        "outcome": row.get("outcome")},
        )
    except Exception as exc:
        logger.warning("lesson graduation failed: %s", exc)
        return None
