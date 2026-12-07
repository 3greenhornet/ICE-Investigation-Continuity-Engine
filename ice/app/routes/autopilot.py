"""app/routes/autopilot.py — see and nudge ICE's autonomous investigator (case_engine.autopilot).

Projection only: it calls control (case_engine.autopilot.step / status) and writes nothing itself.
"""
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class StepRequest(BaseModel):
    case_ids: Optional[list[str]] = None


@router.get("/autopilot")
async def autopilot_status() -> dict:
    """What the autopilot learned per mechanism (mean reward per run) and its recent steps, with why."""
    from case_engine.action import get_autonomy_level
    from case_engine.autopilot import status

    return {"autonomy_level": get_autonomy_level(), **status()}


@router.post("/autopilot/pause")
async def autopilot_pause() -> dict:
    """Pause the background loop. A step already running finishes; manual steps still work."""
    from case_engine.autopilot import set_paused

    return set_paused(True)


@router.post("/autopilot/resume")
async def autopilot_resume() -> dict:
    """Resume the background loop (the next step starts within about 5 seconds)."""
    from case_engine.autopilot import set_paused

    return set_paused(False)


@router.post("/autopilot/step")
async def autopilot_step(payload: Optional[StepRequest] = None) -> dict:
    """Run one autopilot step now (it also runs on its own in the background)."""
    from case_engine.autopilot import step

    return await step(payload.case_ids if payload else None)
