"""case_engine/questions.py — the question delivery & response protocol.

ECOSYSTEM_VISION.md §5.4 priority 3: "a reliable protocol that exchanges
questions, answers, evidence and decisions without losing attribution."
§5.3 gap 2: questions were being generated (commonsense probe, research
mode, decomposition) but nothing guaranteed they reached the user or an
agent during work — they evaporated as goal rows nobody reads.

One queue per case (``case_questions``, migration 027). The record schema
is §5.5's question record, verbatim: scope, trigger, question, reason,
evidence, assumption, consequence, recipient, answerability,
expected_value, urgency, status, outcome. Every row carries who created
it (``created_by``) and, once answered, who answered (``answered_by``) —
attribution survives the whole exchange.

Design rules (from the vision doc, enforced here):
  * Never reward question count: expected_value is recorded, and
    dismissal feeds the shared outcome ledger (§5.0 — no new learner,
    no new JSONL file) so the existing Thompson learners can learn not
    to repeat unhelpful questions.
  * Routing: recipient says whom to ask — 'user' (intent, preference,
    authority), 'agent' (code inspection / technical investigation),
    'repointel' (what the code implements — never ask the user what
    RepoIntel can answer), 'ice' (what our own memory implies),
    'external' (research).
  * Duplicate suppression: a normalized-text match against open
    questions in the same case bumps ``seen_count`` instead of creating
    a copy (same contract as evidence coalescing and goal dedup).
  * Silence is legitimate: a clean queue with nothing worth asking is a
    correct state, never padded.

Every mutation emits exactly one allow-listed event
(question_raised / question_answered / question_resolved).
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from case_engine import _emit_event
from db.connection import get_pool
from case_engine.exceptions import CaseNotFoundError, DatabaseUnavailableError

QUESTION_RECIPIENTS = ("user", "agent", "ice", "repointel", "external")
ANSWERABILITY = ("tool", "memory", "user")
QUESTION_STATUSES = (
    "proposed", "investigating", "awaiting_answer",
    "answered", "resolved", "deferred", "dismissed",
)
URGENCIES = ("low", "normal", "high")
# statuses that still owe the case an answer
OPEN_STATUSES = ("proposed", "investigating", "awaiting_answer")

TERMINAL_STATUSES = ("resolved", "deferred", "dismissed")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _row_to_question(row) -> dict:
    def _j(v):
        if v is None:
            return []
        if isinstance(v, list):
            return v
        try:
            return json.loads(v)
        except (TypeError, ValueError):
            return []

    ev = _j(row["evidence"])
    sightings = next(
        (e for e in ev if isinstance(e, dict) and e.get("marker") == "sightings"),
        None,
    )
    return {
        "question_id": row["question_id"],
        "case_id": row["case_id"],
        "scope": row["scope"],
        "trigger": row["trigger"],
        "question": row["question"],
        "reason": row["reason"],
        "evidence": [e for e in ev if not (isinstance(e, dict) and e.get("marker") == "sightings")],
        "assumption": row["assumption"],
        "consequence": row["consequence"],
        "recipient": row["recipient"],
        "answerability": row["answerability"],
        "expected_value": row["expected_value"],
        "urgency": row["urgency"],
        "status": row["status"],
        "created_by": row["created_by"],
        "answer": row["answer"],
        "answer_evidence": _j(row["answer_evidence"]),
        "answered_by": row["answered_by"],
        "outcome": row["outcome"],
        "outcome_note": row["outcome_note"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "seen_count": int(sightings.get("seen_count") or 1) if sightings else 1,
    }


async def create_question(
    case_id: str,
    question: str,
    reason: Optional[str] = None,
    scope: Optional[str] = None,
    trigger: Optional[str] = None,
    evidence: Optional[list[dict]] = None,
    assumption: Optional[str] = None,
    consequence: Optional[str] = None,
    recipient: str = "user",
    answerability: str = "user",
    expected_value: Optional[float] = None,
    urgency: str = "normal",
    created_by: str = "ice",
    source_goal_id: Optional[str] = None,
) -> dict:
    """Raise one question in the case's queue (or bump an existing one).

    Postconditions: case_questions row + question_raised event. A
    normalized-text duplicate among OPEN questions bumps seen_count in
    metadata (evidence column's ``seen`` field) instead of creating a
    copy — question dedup follows the evidence-coalescing contract.
    """
    if recipient not in QUESTION_RECIPIENTS:
        raise ValueError(f"Invalid recipient: {recipient}")
    if answerability not in ANSWERABILITY:
        raise ValueError(f"Invalid answerability: {answerability}")
    if urgency not in URGENCIES:
        raise ValueError(f"Invalid urgency: {urgency}")
    if expected_value is not None and not (0.0 <= float(expected_value) <= 1.0):
        raise ValueError("expected_value must be 0..1")
    if not question or not question.strip():
        raise ValueError("question must be non-empty")

    from case_engine.case import get_case

    await get_case(case_id)  # raises CaseNotFoundError

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    q_id = f"q_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)
    norm_q = _norm(question)

    async with pool.acquire() as conn:
        async with conn.transaction():
            # duplicate suppression among open questions (same case)
            open_rows = await conn.fetch(
                "SELECT question_id, question, evidence FROM case_questions "
                "WHERE case_id = $1 AND status = ANY($2::text[])",
                case_id, list(OPEN_STATUSES),
            )
            for ex in open_rows:
                if _norm(ex["question"]) == norm_q:
                    ev = ex["evidence"]
                    if isinstance(ev, str):
                        try:
                            ev = json.loads(ev)
                        except (TypeError, ValueError):
                            ev = []
                    ev = list(ev or [])
                    seen = 1 + max(
                        (int(e.get("seen_count") or 1) for e in ev if isinstance(e, dict) and "seen_count" in e),
                        default=0,
                    ) if any(isinstance(e, dict) for e in ev) else 2
                    # keep it simple: track sightings in a dedicated marker object
                    ev = [e for e in ev if not (isinstance(e, dict) and e.get("marker") == "sightings")]
                    ev.append({"marker": "sightings", "seen_count": seen})
                    await conn.execute(
                        "UPDATE case_questions SET evidence = $1::jsonb, updated_at = $2, "
                        "urgency = CASE WHEN $3 > urgency THEN $3 ELSE urgency END "
                        "WHERE question_id = $4",
                        json.dumps(ev), now, urgency, ex["question_id"],
                    )
                    row = await conn.fetchrow(
                        "SELECT * FROM case_questions WHERE question_id = $1",
                        ex["question_id"],
                    )
                    out = _row_to_question(row)
                    out["duplicate_of"] = ex["question_id"]
                    return out

            ev_list = list(evidence or [])
            if source_goal_id:
                ev_list.append({"type": "goal", "id": source_goal_id,
                                "note": "raised from an open_question goal"})
            await conn.execute(
                """
                INSERT INTO case_questions (
                    question_id, case_id, scope, trigger, question, reason,
                    evidence, assumption, consequence, recipient, answerability,
                    expected_value, urgency, status, created_by, created_at, updated_at
                ) VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9, $10, $11,
                          $12, $13, 'proposed', $14, $15, $15)
                """,
                q_id, case_id, scope, trigger, question.strip(), reason,
                json.dumps(ev_list), assumption, consequence, recipient,
                answerability,
                float(expected_value) if expected_value is not None else None,
                urgency, created_by, now,
            )
            await _emit_event(
                case_id, "question_raised",
                {
                    "question_id": q_id,
                    "question": question.strip()[:300],
                    "recipient": recipient,
                    "answerability": answerability,
                    "expected_value": float(expected_value) if expected_value is not None else None,
                    "urgency": urgency,
                    "created_by": created_by,
                    "reason": (reason or "")[:200] or None,
                    "consequence": (consequence or "")[:200] or None,
                },
                conn=conn,
            )

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM case_questions WHERE question_id = $1", q_id
        )
    # §5.0 item 4: every raised question is also visible in the ONE
    # request queue (best-effort — a queue failure must never lose the
    # question itself).
    try:
        from case_engine.request_queue import mirror_question

        await mirror_question(
            case_id, q_id, question.strip(),
            urgency=urgency,
            expected_value=(float(expected_value) if expected_value is not None else None),
            recipient=recipient,
        )
    except Exception:
        pass
    return _row_to_question(row)


async def get_question(question_id: str) -> dict:
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM case_questions WHERE question_id = $1", question_id
        )
    if row is None:
        raise ValueError(f"Unknown question: {question_id}")
    return _row_to_question(row)


async def list_questions(
    case_id: str,
    statuses: Optional[list[str]] = None,
    recipient: Optional[str] = None,
    limit: int = 50,
) -> list[dict]:
    """List a case's questions, most valuable open ones first.

    Ordering: open questions by expected_value DESC then urgency then
    recency; terminal questions after them, newest first.
    """
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    wanted = [s for s in (statuses or list(OPEN_STATUSES)) if s in QUESTION_STATUSES]
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT * FROM case_questions
            WHERE case_id = $1
              AND ($2::text[] IS NULL OR status = ANY($2::text[]))
              AND ($3::text IS NULL OR recipient = $3)
            ORDER BY (status = ANY($4::text[])) DESC,
                     (expected_value IS NULL) ASC,
                     expected_value DESC,
                     CASE urgency WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END,
                     created_at DESC
            LIMIT $5
            """,
            case_id, wanted or None, recipient, list(OPEN_STATUSES), int(limit),
        )
    return [_row_to_question(r) for r in rows]


async def answer_question(
    question_id: str,
    answer: str,
    answered_by: str = "user",
    answer_evidence: Optional[list[dict]] = None,
    evidence_id: Optional[str] = None,
) -> dict:
    """Record an answer with its own attribution (the §5.4 exchange).

    ``answered_by`` keeps who answered ('user' | 'ice' | agent identity);
    the answer may cite evidence (ids) — findings an agent or RepoIntel
    returned are recorded as externally attributed evidence, never as
    ICE's own conclusion. Postconditions: answer + question_answered
    event; status moves to 'answered'.
    """
    if not answer or not answer.strip():
        raise ValueError("answer must be non-empty")
    current = await get_question(question_id)
    if current["status"] in TERMINAL_STATUSES:
        raise ValueError(
            f"question {question_id} is already {current['status']} — "
            "raise a new question instead"
        )
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    now = datetime.now(timezone.utc)
    ev = list(answer_evidence or [])
    if evidence_id:
        ev.append({"type": "evidence", "id": evidence_id})
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                UPDATE case_questions
                SET answer = $1, answer_evidence = $2::jsonb, answered_by = $3,
                    status = 'answered', updated_at = $4
                WHERE question_id = $5
                """,
                answer.strip(), json.dumps(ev), answered_by, now, question_id,
            )
            await _emit_event(
                current["case_id"], "question_answered",
                {
                    "question_id": question_id,
                    "answered_by": answered_by,
                    "answer": answer.strip()[:300],
                    "evidence_ids": [e.get("id") for e in ev if isinstance(e, dict)][:5],
                },
                conn=conn,
            )
    return await get_question(question_id)


async def resolve_question(
    question_id: str,
    resolution: str = "resolved",
    outcome: Optional[str] = None,
    outcome_note: Optional[str] = None,
    decided_by: str = "user",
) -> dict:
    """Close a question: resolved / deferred / dismissed, with learning.

    The §5.5 stage-8 record: outcome (helped/neutral/hurt) + note. A
    dismissal feeds the shared outcome ledger (mechanism
    'question_queue') so existing learners can stop repeating it —
    outcomes, not question counts.
    """
    if resolution not in TERMINAL_STATUSES:
        raise ValueError(f"resolution must be one of {TERMINAL_STATUSES}")
    if outcome is not None and outcome not in ("helped", "neutral", "hurt"):
        raise ValueError("outcome must be helped|neutral|hurt")
    current = await get_question(question_id)
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    now = datetime.now(timezone.utc)
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                UPDATE case_questions
                SET status = $1, outcome = $2, outcome_note = $3, updated_at = $4
                WHERE question_id = $5
                """,
                resolution, outcome, (outcome_note or "")[:400] or None,
                now, question_id,
            )
            await _emit_event(
                current["case_id"], "question_resolved",
                {
                    "question_id": question_id,
                    "resolution": resolution,
                    "outcome": outcome,
                    "decided_by": decided_by,
                },
                conn=conn,
            )

    # close the ONE-queue mirror row for this question (§5.0 item 4)
    try:
        from case_engine.request_queue import close_question_mirror

        await close_question_mirror(question_id, resolution)
    except Exception:
        pass

    if outcome is not None:
        try:
            from case_engine.outcome_ledger import record_outcome_pg

            await record_outcome_pg(
                mechanism="question_queue",
                case_id=current["case_id"],
                target_key=question_id,
                outcome=outcome,
                delta=1.0 if outcome == "helped" else (-1.0 if outcome == "hurt" else 0.0),
                metadata={
                    "recipient": current["recipient"],
                    "created_by": current["created_by"],
                    "question": (current["question"] or "")[:140],
                    "resolution": resolution,
                },
                judged_by=decided_by,
                need=current.get("trigger") or current.get("reason"),
                source=f"question:{question_id}",
                result_ref=f"case_questions:{question_id}",
            )
        except Exception:
            pass  # the ledger is best-effort; resolution itself already committed
    return await get_question(question_id)


def route_question(recipient: str, answerability: str) -> str:
    """§5.5 'whom to ask' routing hint, as a single label for the briefing.

    user      -> 'ask the developer (intent, preference, authority)'
    agent     -> 'ask an agent to investigate the code'
    repointel -> 'ask RepoIntel (what the code implements)'
    ice       -> 'answerable from ICE memory — investigate before asking'
    external  -> 'research (library / web)'
    """
    hints = {
        "user": "ask the developer (intent, preference, authority)",
        "agent": "ask an agent to investigate the code",
        "repointel": "ask RepoIntel (what the code implements)",
        "ice": "answerable from ICE memory — investigate before asking",
        "external": "research (library / web)",
    }
    hint = hints.get(recipient, hints["user"])
    if answerability == "memory":
        return f"{hint} (should be answered from memory first)"
    return hint


def next_questions_for_briefing(questions: list[dict], limit: int = 5) -> list[dict]:
    """Pick the questions a briefing should show.

    Open questions only, EV-ranked, deduped, routed; a 'high' urgency
    question always outranks. Respects §5.5's economy of presence: the
    briefing is a digest, not the whole queue.

    Common-sense bank Q9 (PR-4): age-decayed effective EV.
    """
    from case_engine.common_sense import effective_ev

    open_qs = [q for q in questions if q.get("status") in OPEN_STATUSES]
    ranked = sorted(
        open_qs,
        key=lambda q: (
            q.get("urgency") == "high",
            -(q.get("expected_value") or 0.0),
            q.get("created_at") or datetime.min.replace(tzinfo=timezone.utc),
        ),
        reverse=False,
    )
    # urgency-first, then effective EV: sort by (urgency rank asc, ev desc)
    urg_rank = {"high": 0, "normal": 1, "low": 2}
    ranked = sorted(
        ranked,
        key=lambda q: (urg_rank.get(q.get("urgency"), 1), -effective_ev(q)),
    )
    out = []
    for q in ranked[: int(limit)]:
        out.append({
            "question_id": q["question_id"],
            "question": (q.get("question") or "")[:240],
            "why": (q.get("reason") or "")[:200] or None,
            "recipient": q.get("recipient"),
            "routing_hint": route_question(q.get("recipient") or "user",
                                           q.get("answerability") or "user"),
            "expected_value": q.get("expected_value"),
            "effective_ev": round(effective_ev(q), 4),
            "urgency": q.get("urgency"),
            "status": q.get("status"),
            "created_by": q.get("created_by"),
            "asked_at": q.get("created_at"),
        })
    return out
