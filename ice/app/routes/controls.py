"""app/routes/controls.py — Live Controls & Beta-Tester Note API."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from case_engine.runtime_controls import get_controls_state, update_controls

router = APIRouter()


class ControlsUpdateRequest(BaseModel):
    experimental: Optional[dict[str, bool]] = None
    phase_toggles: Optional[dict[str, bool]] = None
    autonomy_level: Optional[int] = Field(None, ge=0, le=3)
    params: Optional[dict[str, float]] = None


class ControlsNoteRequest(BaseModel):
    case_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    kind: str = Field("note", description="'note', 'observation', 'decision', 'dead_end', 'help_request', or 'goal'")
    title: Optional[str] = None
    priority: int = Field(3, ge=1, le=5)


@router.get("/controls")
async def read_controls() -> dict:
    """Return live experimental flags, phase toggles, autonomy dial, and adaptive parameters."""
    return await get_controls_state()


@router.post("/controls")
async def write_controls(payload: ControlsUpdateRequest) -> dict:
    """Update toggles, autonomy dial, or adaptive parameters live and persist to disk."""
    return await update_controls(
        experimental_map=payload.experimental,
        phase_map=payload.phase_toggles,
        autonomy_level=payload.autonomy_level,
        params_map=payload.params,
    )


@router.post("/controls/note")
async def save_controls_note(payload: ControlsNoteRequest) -> dict:
    """Save a beta-tester note or vague idea directly into an ICE case."""
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="text must not be empty")

    if payload.kind == "goal":
        from case_engine.goals import create_goal

        statement = (payload.title or text).strip()
        rationale = text if payload.title and payload.title.strip() != text else "Added from Workbench Controls UI"
        goal = await create_goal(
            case_id=payload.case_id,
            statement=statement,
            origin="user",
            creator="user",
            priority=payload.priority,
            rationale=rationale,
        )
        return {"saved_as": "goal", "result": goal}

    from case_engine.collaboration import record_agent_note

    note_kind = payload.kind if payload.kind in ("decision", "dead_end", "help_request", "observation", "note") else "note"
    res = await record_agent_note(
        case_id=payload.case_id,
        kind=note_kind,
        summary=text,
        rationale=payload.title or "Recorded from Workbench Controls UI",
        author="user_ui",
    )
    return {"saved_as": "note", "kind": note_kind, "result": res}
