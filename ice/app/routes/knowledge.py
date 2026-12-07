"""app/routes/knowledge.py — HTTP surface for the one knowledge index.

Owner: 2026-12-07 centralisation pass (PLAN.md §5.0 items 2, 3 + the
Hari ecology transformation chain).

    GET  /knowledge/recall?need=...          the memory read path (what
                                             ICE knows before any LLM)
    GET  /knowledge/cards                    list cards (?kind=, ?topic=,
                                             ?case_id=, ?limit=)
    GET  /knowledge/cards/{card_id}          fetch one
    POST /knowledge/cards                    record a card (dedupe applies)
    POST /knowledge/consolidation            run the transformation chain
                                             (patterns -> curiosity ->
                                             interests -> investigations ->
                                             lessons) for ?case_id=
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

router = APIRouter()


class CardCreateRequest(BaseModel):
    kind: str
    title: str
    content: str
    topic: Optional[str] = None
    source: Optional[str] = None
    extractor_version: str = "v0"
    home_store: Optional[dict] = None
    case_id: Optional[str] = None
    provenance: Optional[dict] = None


@router.get("/knowledge/recall")
async def recall_route(
    need: str = Query(..., min_length=3, description="the need text (what is about to be done)"),
    kinds: Optional[str] = Query(None, description="comma-separated card kinds"),
    case_id: Optional[str] = None,
    limit: int = Query(5, ge=1, le=20),
):
    from case_engine.knowledge import recall_for_need

    kind_list = [k.strip() for k in kinds.split(",") if k.strip()] if kinds else None
    cards = await recall_for_need(need, kinds=kind_list, case_id=case_id, limit=limit)
    return {"need": need, "recalled": cards}


@router.get("/knowledge/cards")
async def list_cards_route(
    kind: Optional[str] = None,
    topic: Optional[str] = None,
    case_id: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
):
    from case_engine.knowledge import list_cards

    return {"cards": await list_cards(kind=kind, topic=topic, case_id=case_id, limit=limit)}


@router.get("/knowledge/cards/{card_id}")
async def get_card_route(card_id: str):
    from case_engine.knowledge import get_card
    from case_engine.exceptions import CaseEngineError

    try:
        return await get_card(card_id)
    except CaseEngineError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/knowledge/cards")
async def create_card_route(payload: CardCreateRequest):
    from case_engine.knowledge import record_card
    from case_engine.exceptions import CaseEngineError
    from fastapi.responses import JSONResponse

    try:
        card = await record_card(
            kind=payload.kind,
            title=payload.title,
            content=payload.content,
            topic=payload.topic,
            source=payload.source,
            extractor_version=payload.extractor_version,
            home_store=payload.home_store,
            case_id=payload.case_id,
            provenance=payload.provenance,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except CaseEngineError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    # a coalesced duplicate is 200 (existing resource bumped), a new
    # card is 201 — the evidence-coalescing contract, HTTP-side
    return JSONResponse(
        content=card,
        status_code=200 if "duplicate_of" in card else 201,
    )


@router.post("/knowledge/consolidation")
async def consolidation_route(case_id: Optional[str] = None):
    """Run the Hari ecology transformation chain (idempotent)."""
    from case_engine.consolidation_laws import run_consolidation

    return await run_consolidation(case_id=case_id)
