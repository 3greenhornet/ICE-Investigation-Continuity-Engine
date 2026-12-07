"""case_engine/request_queue.py — ONE request queue (PLAN.md §5.0 item 4).

"One queue for everything that needs a yes or help: paper download,
repo clone, run code, Lab change, help-wanted for an agent, needs-you
for the user. One place to look; the briefing and digest read it."

Design decisions (kept honest to §5.0):
- The queue REFERENCES its source object (source_type + source_id); it
  does not copy content. The question protocol (027) keeps its own
  lifecycle table; ``mirror_question`` opens/closes queue rows as the
  question lifecycle moves, so there is exactly one place to look
  without duplicating state.
- Decisions (approve/reject/done/expire) are recorded with attribution
  (decided_by) and emit ``request_decided`` events; approvals never
  auto-execute anything — the autonomy model stays where it is.
- Priority is 0..1 expected value; urgency is low/normal/high. Open
  reads are ordered urgency DESC, priority DESC, created_at (FIFO
  within equal rank) — the same economy-of-presence ordering the
  briefing uses for questions.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Optional

from case_engine import _emit_event
from case_engine.exceptions import DatabaseUnavailableError
from db.connection import get_pool

QUEUE_KINDS = frozenset(
    {
        "question",        # a question awaiting an answer (source: case_questions)
        "paper_download",  # research-library paper needs a yes
        "repo_clone",      # outside-repo peek -> clone approval (PLAN §5 C)
        "run_code",        # executing code needs a yes
        "lab_change",      # mechanism-lab proposal awaiting approval
        "help_wanted",     # ask Claude / Antigravity / the user for help
        "needs_user",      # needs-you: only the user can decide
    }
)
QUEUE_STATUSES = frozenset({"open", "approved", "rejected", "done", "expired"})
# Kinds only the USER may approve (merge review 2026-12-07). Workspace
# rules: nothing is downloaded, cloned, run or changed in code without the
# user's yes, and needs-you items are the user's by definition. Agents and
# ICE may still reject them or mark them done/expired; questions and
# help-wanted items may be approved by whoever handles them.
USER_APPROVAL_KINDS = frozenset(
    {"paper_download", "repo_clone", "run_code", "lab_change", "needs_user"}
)
_URGENCIES = frozenset({"low", "normal", "high"})


# explicit columns (contract: no SELECT * feeding _row_to_*)
_REQUEST_COLUMNS = (
    "request_id, kind, case_id, source_type, source_id, title, detail, "
    "priority, urgency, status, requested_by, decided_by, decided_at, "
    "decision_note, created_at, updated_at"
)


def _row_to_request(row) -> dict[str, Any]:
    d = dict(row)
    for k in ("decided_at", "created_at", "updated_at"):
        if hasattr(d.get(k), "isoformat"):
            d[k] = d[k].isoformat()
    return d


async def enqueue_request(
    kind: str,
    title: str,
    detail: Optional[str] = None,
    case_id: Optional[str] = None,
    source_type: Optional[str] = None,
    source_id: Optional[str] = None,
    priority: Optional[float] = None,
    urgency: str = "normal",
    requested_by: str = "ice",
) -> dict[str, Any]:
    """Open one request (or bump the existing row for the same source).

    Postconditions: request_queue row + request_enqueued event (case-
    bound rows only — case_events.case_id is FK-bound to cases).
    Re-enqueuing the same (source_type, source_id, kind) while open
    refreshes urgency/priority instead of duplicating.
    """
    if kind not in QUEUE_KINDS:
        raise ValueError(f"Invalid request kind: {kind}")
    if urgency not in _URGENCIES:
        raise ValueError(f"Invalid urgency: {urgency}")
    if priority is not None and not (0.0 <= float(priority) <= 1.0):
        raise ValueError("priority must be 0..1")
    if not title or not title.strip():
        raise ValueError("title must be non-empty")

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    now = datetime.now(timezone.utc)

    async with pool.acquire() as conn:
        async with conn.transaction():
            if source_type and source_id:
                existing = await conn.fetchrow(
                    "SELECT request_id FROM request_queue WHERE "
                    "source_type = $1 AND source_id = $2 AND kind = $3 "
                    "AND status = 'open'",
                    source_type, source_id, kind,
                )
                if existing:
                    await conn.execute(
                        "UPDATE request_queue SET urgency = $2, priority = $3, "
                        "title = $4, detail = $5, updated_at = $6, requested_by = $7 "
                        "WHERE request_id = $1",
                        existing["request_id"],
                        urgency,
                        float(priority) if priority is not None else None,
                        title.strip(), detail, now, requested_by,
                    )
                    row = await conn.fetchrow(
                        "SELECT " + _REQUEST_COLUMNS + " FROM request_queue WHERE request_id = $1",
                        existing["request_id"],
                    )
                    out = _row_to_request(row)
                    out["duplicate_of"] = existing["request_id"]
                    return out

            request_id = f"rq_{hashlib.sha1(f'{now.isoformat()}|{kind}|{source_id or title}'.encode()).hexdigest()[:14]}"
            await conn.execute(
                """
                INSERT INTO request_queue (
                    request_id, kind, case_id, source_type, source_id,
                    title, detail, priority, urgency, status, requested_by,
                    created_at, updated_at
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'open',$10,$11,$11)
                """,
                request_id, kind, case_id, source_type, source_id,
                title.strip(), detail,
                float(priority) if priority is not None else None,
                urgency, requested_by, now,
            )
            if case_id:
                await _emit_event(
                    case_id, "request_enqueued",
                    {
                        "request_id": request_id,
                        "kind": kind,
                        "title": title.strip()[:200],
                        "source_type": source_type,
                        "source_id": source_id,
                        "urgency": urgency,
                        "priority": float(priority) if priority is not None else None,
                        "requested_by": requested_by,
                    },
                    conn=conn,
                )

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT " + _REQUEST_COLUMNS + " FROM request_queue WHERE request_id = $1", request_id
        )
    return _row_to_request(row)


async def list_requests(
    status: str = "open",
    kind: Optional[str] = None,
    case_id: Optional[str] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    pool = await get_pool()
    if pool is None:
        return []
    clauses, args = ["1=1"], []
    if status and status != "all":
        args.append(status)
        clauses.append(f"status = ${len(args)}")
    if kind:
        args.append(kind)
        clauses.append(f"kind = ${len(args)}")
    if case_id:
        args.append(case_id)
        clauses.append(f"case_id = ${len(args)}")
    args.append(int(limit))
    urgency_rank = "CASE urgency WHEN 'high' THEN 2 WHEN 'normal' THEN 1 ELSE 0 END"
    rows = await pool.fetch(
        "SELECT " + _REQUEST_COLUMNS + " FROM request_queue WHERE " + " AND ".join(clauses)
        + f" ORDER BY {urgency_rank} DESC, priority DESC NULLS LAST, created_at ASC"
        + f" LIMIT ${len(args)}",
        *args,
    )
    return [_row_to_request(r) for r in rows]


async def decide_request(
    request_id: str,
    decision: str,
    decided_by: str = "user",
    note: Optional[str] = None,
) -> dict[str, Any]:
    """Record a decision on an open request: approved / rejected / done / expired.

    Approvals never auto-execute — the autonomy model (dial, approval
    classes) stays exactly where it is; this records the yes/no and its
    attribution. Feeding the outcome ledger happens at the point the
    approved work actually runs (the executor's mechanism), not here —
    no second learner.
    """
    if decision not in ("approved", "rejected", "done", "expired"):
        raise ValueError(f"Invalid decision: {decision}")
    decided_by = (decided_by or "user").strip().lower() or "user"
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    now = datetime.now(timezone.utc)

    async with pool.acquire() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT " + _REQUEST_COLUMNS + " FROM request_queue WHERE request_id = $1", request_id
            )
            if current is None:
                raise ValueError(f"request {request_id} not found")
            if current["status"] != "open":
                raise ValueError(
                    f"request {request_id} is already {current['status']} — "
                    "decisions are recorded once (the event log keeps history)"
                )
            if (
                decision == "approved"
                and current["kind"] in USER_APPROVAL_KINDS
                and decided_by != "user"
            ):
                raise ValueError(
                    f"a {current['kind']} request needs a user decision to be "
                    f"approved (decided_by='user'); {decided_by!r} may reject "
                    "it or mark it done/expired, never approve it"
                )
            await conn.execute(
                "UPDATE request_queue SET status = $2, decided_by = $3, "
                "decided_at = $4, decision_note = $5, updated_at = $4 "
                "WHERE request_id = $1",
                request_id, decision, decided_by, now, note,
            )
            if current["case_id"]:
                await _emit_event(
                    current["case_id"], "request_decided",
                    {
                        "request_id": request_id,
                        "kind": current["kind"],
                        "decision": decision,
                        "decided_by": decided_by,
                        "note": (note or "")[:200] or None,
                    },
                    conn=conn,
                )
            row = await conn.fetchrow(
                "SELECT " + _REQUEST_COLUMNS + " FROM request_queue WHERE request_id = $1", request_id
            )
    return _row_to_request(row)


async def mirror_question(
    case_id: str,
    question_id: str,
    question: str,
    urgency: str = "normal",
    expected_value: Optional[float] = None,
    recipient: str = "user",
) -> Optional[dict[str, Any]]:
    """Open the queue row for a raised question (§5.0 item 4 wiring).

    Called by questions.create_question so every raised question is
    also visible in the ONE queue. Resolving the question closes its
    row via close_question_mirror. Best-effort by design: a queue
    failure must never lose the question itself.
    """
    try:
        # whom the question is for decides the queue kind: the user's
        # yes (needs_user), an agent's help (help_wanted), or ICE's own
        # state (question — no external yes needed, visibility only)
        kind = "question"
        if recipient == "user":
            kind = "needs_user"
        elif recipient == "agent":
            kind = "help_wanted"
        return await enqueue_request(
            kind=kind,
            title=question[:200],
            detail=f"question:{question_id}",
            case_id=case_id,
            source_type="question",
            source_id=question_id,
            priority=expected_value,
            urgency=urgency,
            requested_by="questions",
        )
    except Exception:
        return None


async def close_question_mirror(question_id: str, resolution: str) -> None:
    """Close the queue row when its question resolves (best-effort)."""
    try:
        pool = await get_pool()
        if pool is None:
            return
        now = datetime.now(timezone.utc)
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT request_id FROM request_queue WHERE source_type = 'question' "
                "AND source_id = $1 AND status = 'open'",
                question_id,
            )
            for r in rows:
                status = "done" if resolution == "resolved" else (
                    "rejected" if resolution == "dismissed" else "expired"
                )
                await conn.execute(
                    "UPDATE request_queue SET status = $2, decided_by = 'questions', "
                    "decided_at = $3, decision_note = $4, updated_at = $3 "
                    "WHERE request_id = $1",
                    r["request_id"], status, now, f"question {resolution}",
                )
    except Exception:
        return
