"""app/routes/requests.py — HTTP surface for the ONE request queue.

Owner: 2026-12-07 centralisation pass (PLAN.md §5.0 item 4).

    GET   /requests                     list (?status=, ?kind=, ?case_id=;
                                        open + urgency/priority ordered)
    POST  /requests                     enqueue (or refresh an open row)
    GET   /requests/{request_id}        fetch one
    POST  /requests/{request_id}/decide approve / reject / done / expire
                                        (attribution recorded; approvals
                                        never auto-execute)
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

router = APIRouter()


class RequestEnqueueModel(BaseModel):
    kind: str
    title: str
    detail: Optional[str] = None
    case_id: Optional[str] = None
    source_type: Optional[str] = None
    source_id: Optional[str] = None
    priority: Optional[float] = None
    urgency: str = "normal"
    requested_by: str = "ice"


class RequestDecideModel(BaseModel):
    decision: str
    decided_by: str = "user"
    note: Optional[str] = None


@router.get("/requests")
async def list_requests_route(
    status: str = Query("open", pattern="^(open|approved|rejected|done|expired|all)$"),
    kind: Optional[str] = None,
    case_id: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
):
    from case_engine.request_queue import list_requests

    return {"requests": await list_requests(status=status, kind=kind, case_id=case_id, limit=limit)}


@router.post("/requests", status_code=201)
async def enqueue_request_route(payload: RequestEnqueueModel):
    from case_engine.request_queue import enqueue_request
    from case_engine.exceptions import CaseEngineError
    from fastapi.responses import JSONResponse

    try:
        req = await enqueue_request(
            kind=payload.kind,
            title=payload.title,
            detail=payload.detail,
            case_id=payload.case_id,
            source_type=payload.source_type,
            source_id=payload.source_id,
            priority=payload.priority,
            urgency=payload.urgency,
            requested_by=payload.requested_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except CaseEngineError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return JSONResponse(
        content=req,
        status_code=200 if "duplicate_of" in req else 201,
    )


@router.get("/requests/{request_id}")
async def get_request_route(request_id: str):
    from case_engine.request_queue import list_requests

    reqs = await list_requests(status="all", limit=500)
    for r in reqs:
        if r.get("request_id") == request_id:
            return r
    raise HTTPException(status_code=404, detail=f"request {request_id} not found")


@router.post("/requests/{request_id}/decide")
async def decide_request_route(request_id: str, payload: RequestDecideModel):
    from case_engine.request_queue import decide_request
    from case_engine.exceptions import CaseEngineError

    try:
        return await decide_request(
            request_id,
            decision=payload.decision,
            decided_by=payload.decided_by,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except CaseEngineError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
