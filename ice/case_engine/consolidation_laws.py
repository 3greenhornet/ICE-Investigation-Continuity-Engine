"""case_engine/consolidation_laws.py — the Hari ecology, mapped to ICE.

Donor: HARI_COGNITIVE_ECOLOGY.md's transformation laws (no subsystem
may bypass them). Memory: PLAN.md §5 G item 3. Own mapping: the chain
over ICE's real objects —

  Law 1  >=3 similar supported claims            -> Pattern (knowledge card)
  Law 2  pattern members already contested       -> the pattern is flagged
          (an active contradiction exists)          'contested'; its
          curiosity rides Law 3
  Law 3  every active contradiction without an   -> Curiosity (a question
          open question referencing it               through the 027 protocol)
  Law 4  >=5 open questions on one theme         -> Interest (a standing
          across >=3 cases                          research topic card)
  Law 5  an urgent interest                      -> Investigation (a goal
                                                    proposal, origin=
                                                    ice_proposal — born
                                                    'exploring' at the
                                                    enforced critique
                                                    boundary, scope-bound)
  Law 6  a resolved investigation whose ledger   -> Lesson (a knowledge
          outcome was helped                        card with the full
                                                    provenance chain)

Honesty notes (the repo's rules):
- Similarity is token-overlap Jaccard (deterministic). The embedding
  version is the documented upgrade path — the same precedent as
  induction.unexplained_observations.
- No law bypasses the existing contracts: questions go through
  questions.create_question (dedupe + attribution + events); goals go
  through goals.create_goal (mandatory critique for machine proposals,
  born 'exploring'); cards go through knowledge.record_card (dedupe).
- The scope rule (§5 G item 5): a Law-5 goal proposal is bound to ONE
  case; targets outside it are rejected.
"""
from __future__ import annotations

import logging
import os
import re
from collections import defaultdict
from typing import Any, Optional

from case_engine import _emit_event

logger = logging.getLogger("ice.consolidation_laws")

# Hari's ecology says >=3 memories with cosine >0.8 form a pattern. The
# deterministic floor uses Jaccard >= 0.45 against the cluster seed
# (tuned to the same token style as induction; the embedding upgrade
# path raises this to cosine).
PATTERN_MIN_MEMBERS = 3
PATTERN_SIMILARITY = 0.45
# ">=5 CuriosityNodes across >=3 sessions" (Hari) -> >=5 open questions
# on one theme across >=3 cases.
INTEREST_MIN_QUESTIONS = 5
INTEREST_MIN_CASES = 3

_STOP = "a an the and or of to in on for with by from at is are was were be this that it as".split()
_STOPWORDS = frozenset(_STOP)


def _tokens(text: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9_\-]{2,}", (text or "").lower())
        if t not in _STOPWORDS
    }


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def cluster_similar(
    statements: list[tuple[str, str]],  # (id, statement)
    min_members: int = PATTERN_MIN_MEMBERS,
    similarity: float = PATTERN_SIMILARITY,
) -> list[list[tuple[str, str]]]:
    """Greedy seed clustering (deterministic, order-stable).

    Each unclustered statement seeds a cluster; every following
    statement with Jaccard >= similarity to the SEED joins it. Simple,
    auditable, and never merges two dissimilar chains transitively —
    the failure mode of naive single-linkage.
    """
    toks = {sid: _tokens(s) for sid, s in statements}
    assigned: set[str] = set()
    clusters: list[list[tuple[str, str]]] = []
    for sid, s in statements:
        if sid in assigned or not toks[sid]:
            continue
        members = [(sid, s)]
        assigned.add(sid)
        for oid, os_ in statements:
            if oid in assigned:
                continue
            if _jaccard(toks[sid], toks[oid]) >= similarity:
                members.append((oid, os_))
                assigned.add(oid)
        if len(members) >= min_members:
            clusters.append(members)
    return clusters


async def form_patterns(case_id: str) -> list[dict[str, Any]]:
    """Law 1 (+2): >=3 similar active claims -> Pattern cards.

    A pattern whose member claims participate in ACTIVE contradictions
    is flagged ``contested`` (Law 2 — in ICE the contradiction already
    exists between claims; the pattern surfaces the THEME, and Law 3
    turns it into curiosity). New patterns emit ``pattern_formed``.
    """
    from case_engine.claim import get_claims_for_case
    from case_engine.contradiction import get_active_contradictions
    from case_engine.knowledge import record_card, content_hash

    claims = [
        c for c in await get_claims_for_case(case_id)
        if c.status == "ACTIVE"
    ]
    if len(claims) < PATTERN_MIN_MEMBERS:
        return []

    active_contras = await get_active_contradictions(case_id)
    contested_claim_ids: set[str] = set()
    for ct in active_contras:
        contested_claim_ids.update({ct.claim_a, ct.claim_b})

    statements = [(c.claim_id, c.statement) for c in claims]
    clusters = cluster_similar(statements)
    by_id = {c.claim_id: c for c in claims}

    out: list[dict[str, Any]] = []
    for members in clusters:
        member_ids = [mid for mid, _ in members]
        toks = _tokens(" ".join(s for _, s in members))
        theme_words = sorted(toks, key=lambda w: (-len(w), w))[:6]
        title = "Pattern: " + ", ".join(theme_words[:4])
        contested = sorted(set(member_ids) & contested_claim_ids)
        mean_conf = sum(float(by_id[m].confidence or 0.5) for m in member_ids) / len(member_ids)
        content = (
            "Recurring pattern across "
            f"{len(member_ids)} supported claims ({', '.join(theme_words)}): "
            + " | ".join(s[:120] for _, s in members[:5])
        )
        card = await record_card(
            kind="pattern",
            title=title,
            content=content,
            topic=theme_words[0] if theme_words else None,
            source=f"case:{case_id}",
            extractor_version="laws-v1",
            case_id=case_id,
            provenance={
                "law": "memory_to_pattern",
                "member_claim_ids": member_ids,
                "mean_confidence": round(mean_conf, 3),
                "contested": bool(contested),
                "contested_claim_ids": contested,
            },
        )
        if "duplicate_of" not in card:
            from db.connection import get_pool

            pool = await get_pool()
            if pool is not None:
                async with pool.acquire() as conn:
                    async with conn.transaction():
                        await _emit_event(
                            case_id, "pattern_formed",
                            {
                                "card_id": card["card_id"],
                                "title": title[:200],
                                "member_claim_ids": member_ids,
                                "mean_confidence": round(mean_conf, 3),
                                "contested": bool(contested),
                            },
                            conn=conn,
                        )
        out.append({**card, "contested": bool(contested)})
    return out


async def curiosity_from_contradictions(case_id: str) -> list[dict[str, Any]]:
    """Law 3: every active contradiction without an open question -> one.

    Idempotent: contradictions already referenced by an OPEN question's
    evidence are skipped (the curiosity is already competing). Questions
    are raised through the 027 protocol — dedupe, attribution
    (created_by='ice'), routing hints and EV all apply.
    """
    from case_engine.contradiction import get_active_contradictions
    from case_engine.questions import create_question, list_questions
    from case_engine.claim import get_claim

    contras = await get_active_contradictions(case_id)
    if not contras:
        return []

    # any non-terminal question counts as "already competing" for its
    # referenced contradiction (dedupe contract: one curiosity per open
    # contradiction, not one per tick). 'answered' is included: an
    # answer that arrived but is not yet resolved still delivered the
    # curiosity.
    open_qs = await list_questions(
        case_id,
        statuses=["proposed", "investigating", "awaiting_answer", "answered"],
        limit=200,
    )
    referenced: set[str] = set()
    for q in open_qs:
        if q.get("status") in ("resolved", "dismissed", "deferred"):
            continue
        for e in q.get("evidence") or []:
            if isinstance(e, dict) and e.get("type") == "contradiction":
                referenced.add(str(e.get("id")))

    # Cap per run, most severe first (merge review 2026-12-07): a case with
    # many unresolved contradictions must not flood the question queue in
    # one call — economy of presence. The rest are picked up on later runs.
    if os.getenv("ICE_ADAPTIVE_PARAMS_ENABLED", "0").strip().lower() in ("1", "true", "yes", "on"):
        try:
            from case_engine.adaptive_params import get_param
            cap = max(0, int(round(float((await get_param("curiosity_max_per_run"))["value"]))))
        except Exception:
            cap = 10
    else:
        try:
            cap = max(0, int(os.getenv("ICE_CURIOSITY_MAX_PER_RUN", "10")))
        except ValueError:
            cap = 10
    pending = sorted(
        (ct for ct in contras if ct.contradiction_id not in referenced),
        key=lambda ct: float(ct.severity or 0.0),
        reverse=True,
    )[:cap]

    raised: list[dict[str, Any]] = []
    for ct in pending:
        try:
            a = await get_claim(ct.claim_a)
            b = await get_claim(ct.claim_b)
            q = await create_question(
                case_id=case_id,
                question=(
                    "Two supported claims disagree — which is wrong? "
                    f"(A) {a.statement[:140]} vs (B) {b.statement[:140]}"
                ),
                reason=(
                    "An active contradiction is unresolved; resolving it "
                    "changes which hypothesis the evidence supports."
                ),
                scope=ct.case_id,
                trigger=f"contradiction {ct.contradiction_id}",
                evidence=[
                    {"type": "contradiction", "id": ct.contradiction_id},
                    {"type": "claim", "id": ct.claim_a},
                    {"type": "claim", "id": ct.claim_b},
                ],
                assumption="both claims cannot be simultaneously true in scope",
                consequence="the winning claim's hypothesis gains support; the loser is superseded",
                recipient="ice",
                answerability="memory",
                expected_value=0.6,
                urgency="high" if ct.severity and float(ct.severity) >= 0.7 else "normal",
                created_by="ice",
            )
            raised.append(q)
        except Exception as exc:
            logger.debug("curiosity question failed for %s: %s", ct.contradiction_id, exc)
    return raised


def _theme_of(text: str) -> str:
    toks = sorted(_tokens(text))
    return " ".join(toks[:5]) if toks else ""


async def form_interests() -> list[dict[str, Any]]:
    """Law 4: >=5 open questions on one theme across >=3 cases -> Interest.

    A standing research topic of ICE's own (e.g. 'free-tier LLM
    reliability'). Global cards (case_id None); deduped by the
    knowledge index. Emits ``interest_formed`` per new interest (no
    case to bind the event to — the card's provenance is the audit
    trail, mirroring global knowledge cards).
    """
    from db.connection import get_pool
    from case_engine.knowledge import record_card

    pool = await get_pool()
    if pool is None:
        return []
    rows = await pool.fetch(
        """
        SELECT question_id, case_id, question FROM case_questions
        WHERE status IN ('proposed', 'investigating', 'awaiting_answer', 'answered')
        """
    )
    by_theme: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        theme = _theme_of(r["question"] or "")
        if theme:
            by_theme[theme].append(dict(r))
    if not by_theme:
        return []

    interests: list[dict[str, Any]] = []
    for theme, items in sorted(by_theme.items()):
        cases = {i["case_id"] for i in items}
        if len(items) < INTEREST_MIN_QUESTIONS or len(cases) < INTEREST_MIN_CASES:
            continue
        title = f"Interest: {theme}"
        content = (
            f"A recurring question theme across {len(cases)} cases "
            f"({len(items)} open questions): '{theme}'. This is a standing "
            "research topic; the next step is a dedicated investigation."
        )
        card = await record_card(
            kind="interest",
            title=title,
            content=content,
            topic=theme,
            source="consolidation_laws",
            extractor_version="laws-v1",
            case_id=None,  # interests are global by design
            provenance={
                "law": "curiosity_to_interest",
                "question_ids": [i["question_id"] for i in items[:20]],
                "case_ids": sorted(cases),
            },
        )
        if "duplicate_of" not in card:
            interests.append(card)
    return interests


async def propose_investigation(
    theme: str,
    case_id: Optional[str] = None,
) -> dict[str, Any]:
    """Law 5: an urgent interest -> an investigation goal proposal.

    The scope rule (§5 G item 5): the goal is bound to ONE case (the
    case with the most open questions on the theme when case_id is not
    given); a target outside it is rejected by construction — the
    statement names the case, and origin=ice_proposal means the goal is
    born 'exploring' at the enforced critique boundary (create_goal's
    mandatory critique for machine-proposed commitments).
    """
    from db.connection import get_pool
    from case_engine.goals import create_goal

    pool = await get_pool()
    if pool is None:
        raise ValueError("no DB pool")
    if case_id is None:
        row = await pool.fetchrow(
            """
            SELECT case_id, COUNT(*) AS n FROM case_questions
            WHERE status IN ('proposed', 'investigating', 'awaiting_answer')
              AND ($1 = '' OR question ILIKE '%' || $1 || '%')
            GROUP BY case_id ORDER BY n DESC LIMIT 1
            """,
            theme.split()[0] if theme else "",
        )
        if row is None:
            raise ValueError(f"no open questions found for theme '{theme}'")
        case_id = row["case_id"]

    statement = (
        f"Investigate the recurring theme '{theme}' on case {case_id}: "
        "collect discriminating evidence for the competing claims and "
        "resolve the standing questions."
    )
    goal = await create_goal(
        case_id=case_id,
        statement=statement,
        kind="goal",
        clarity_level=2,
        origin="ice_proposal",
        rationale=(
            "Consolidation law 5 (curiosity -> interest -> investigation): "
            "the theme recurs across questions; a dedicated investigation "
            "is the next step."
        ),
        creator="ice",
        info_source="consolidation_laws",
        metadata={"law": "interest_to_investigation", "theme": theme},
    )
    return goal


async def harvest_lessons(case_id: str) -> list[dict[str, Any]]:
    """Law 6: a resolved investigation with a helped outcome -> a Lesson.

    The cross-project memory: what the resolution taught, with the full
    provenance chain (the question, the answer, the outcome-ledger
    entry). Lessons are global cards — the point is that the NEXT case
    starts knowing them (the §5.0 memory read path).
    """
    from case_engine.questions import list_questions, QUESTION_STATUSES
    from case_engine.knowledge import record_card

    qs = await list_questions(case_id, statuses=list(QUESTION_STATUSES), limit=200)
    lessons: list[dict[str, Any]] = []
    for q in qs:
        if q.get("status") != "resolved" or q.get("outcome") != "helped":
            continue
        answer = (q.get("answer") or "").strip()
        if not answer:
            continue
        title = f"Lesson: {(q.get('question') or '')[:110]}"
        content = (
            f"Q: {q.get('question', '')[:300]}\n"
            f"A: {answer[:600]}\n"
            f"Outcome: helped (resolved on case {case_id})."
        )
        card = await record_card(
            kind="lesson",
            title=title,
            content=content,
            topic=_theme_of(q.get("question") or ""),
            source=f"case:{case_id}",
            extractor_version="laws-v1",
            case_id=None,  # lessons are global: the next case recalls them
            home_store={"store": "case_questions", "ref": q.get("question_id")},
            provenance={
                "law": "investigation_to_lesson",
                "case_id": case_id,
                "question_id": q.get("question_id"),
                "answer_evidence": q.get("answer_evidence"),
                "outcome": "helped",
            },
        )
        if "duplicate_of" not in card:
            from db.connection import get_pool

            pool = await get_pool()
            if pool is not None:
                async with pool.acquire() as conn:
                    async with conn.transaction():
                        await _emit_event(
                            case_id, "lesson_formed",
                            {
                                "card_id": card["card_id"],
                                "question_id": q.get("question_id"),
                                "title": title[:200],
                            },
                            conn=conn,
                        )
            lessons.append(card)
    return lessons


async def run_consolidation(case_id: Optional[str] = None) -> dict[str, Any]:
    """Run the full transformation chain in law order.

    Laws 1-3 + 6 are case-scoped (case_id required); Law 4 is global
    and always runs; Law 5 runs only when Law 4 formed a new interest.
    Every step is individually idempotent (dedupe at every boundary),
    so this is safe to call from the autopilot tick or a route.
    """
    result: dict[str, Any] = {
        "patterns": [], "curiosity": [], "interests": [],
        "investigations": [], "lessons": [],
    }
    if case_id:
        result["patterns"] = await form_patterns(case_id)
        result["curiosity"] = await curiosity_from_contradictions(case_id)
        result["lessons"] = await harvest_lessons(case_id)
    result["interests"] = await form_interests()
    for card in result["interests"]:
        theme = card.get("topic") or ""
        if not theme:
            continue
        try:
            result["investigations"].append(await propose_investigation(theme))
        except Exception as exc:
            logger.debug("investigation proposal skipped for '%s': %s", theme, exc)
    return result
