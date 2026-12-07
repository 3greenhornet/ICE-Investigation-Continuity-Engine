"""app/routes/questions.py — HTTP surface for the question protocol.

Owner:      proactive-inquiry pass (ECOSYSTEM_VISION §5.4 priority 3),
            2026-12-07.
Endpoints (the question delivery & response protocol — one queue per
case, §5.5's question record, attribution preserved end to end):

    POST /cases/{case_id}/questions             raise a question
    GET  /cases/{case_id}/questions             list (?status=, ?recipient=;
                                                 open + EV-ranked by default)
    GET  /questions/{question_id}               fetch one
    POST /questions/{question_id}/answer        record an answer (with its
                                                 own attribution + evidence)
    POST /questions/{question_id}/resolve       resolve / defer / dismiss
                                                 (with outcome learning)

These routes call case_engine directly (the established pattern from
app/routes/goals.py); response bodies are the engine's dict shapes.
"""

from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel

router = APIRouter()


class QuestionCreateRequest(BaseModel):
    question: str
    reason: Optional[str] = None
    scope: Optional[str] = None
    trigger: Optional[str] = None
    evidence: Optional[list[dict]] = None
    assumption: Optional[str] = None
    consequence: Optional[str] = None
    recipient: str = "user"
    answerability: str = "user"
    expected_value: Optional[float] = None
    urgency: str = "normal"
    created_by: str = "ice"
    source_goal_id: Optional[str] = None


class QuestionAnswerRequest(BaseModel):
    answer: str
    answered_by: str = "user"
    answer_evidence: Optional[list[dict]] = None
    evidence_id: Optional[str] = None


class QuestionResolveRequest(BaseModel):
    resolution: str = "resolved"
    outcome: Optional[str] = None  # helped | neutral | hurt
    outcome_note: Optional[str] = None
    decided_by: str = "user"


@router.post("/cases/{case_id}/questions", status_code=201)
async def create_question_route(case_id: str, payload: QuestionCreateRequest):
    from case_engine.questions import create_question

    return await create_question(
        case_id=case_id,
        question=payload.question,
        reason=payload.reason,
        scope=payload.scope,
        trigger=payload.trigger,
        evidence=payload.evidence,
        assumption=payload.assumption,
        consequence=payload.consequence,
        recipient=payload.recipient,
        answerability=payload.answerability,
        expected_value=payload.expected_value,
        urgency=payload.urgency,
        created_by=payload.created_by,
        source_goal_id=payload.source_goal_id,
    )


@router.get("/cases/{case_id}/questions")
async def list_questions_route(
    case_id: str,
    status: Optional[str] = Query(None),
    recipient: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
):
    from case_engine.questions import list_questions

    statuses = [s.strip() for s in status.split(",")] if status else None
    return await list_questions(
        case_id, statuses=statuses, recipient=recipient, limit=limit
    )


@router.get("/questions/{question_id}")
async def get_question_route(question_id: str):
    from case_engine.questions import get_question

    return await get_question(question_id)


@router.post("/questions/{question_id}/answer")
async def answer_question_route(question_id: str, payload: QuestionAnswerRequest):
    from case_engine.questions import answer_question

    return await answer_question(
        question_id,
        answer=payload.answer,
        answered_by=payload.answered_by,
        answer_evidence=payload.answer_evidence,
        evidence_id=payload.evidence_id,
    )


@router.post("/questions/{question_id}/resolve")
async def resolve_question_route(question_id: str, payload: QuestionResolveRequest):
    from case_engine.questions import resolve_question

    return await resolve_question(
        question_id,
        resolution=payload.resolution,
        outcome=payload.outcome,
        outcome_note=payload.outcome_note,
        decided_by=payload.decided_by,
    )


@router.post("/cases/{case_id}/proactive-inquiry")
async def proactive_inquiry_route(case_id: str, max_questions: int = Query(5, ge=1, le=20)):
    """The pre-repo project interviewer (ECOSYSTEM_VISION §5.3 gap 1).

    Interviews the case's intent profile — no repository, re-index or
    autonomy level required — and queues the questions worth asking.
    """
    from case_engine.collaboration import proactive_inquiry_probe

    return await proactive_inquiry_probe(case_id, max_questions=max_questions)
