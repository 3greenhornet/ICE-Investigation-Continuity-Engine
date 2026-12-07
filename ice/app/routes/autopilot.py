"""app/routes/autopilot.py — see and nudge ICE's autonomous investigator (case_engine.autopilot).

Projection only: it calls control (case_engine.autopilot.step / status) and writes nothing itself.
"""
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter()


class StepRequest(BaseModel):
    case_ids: Optional[list[str]] = None


class RunRequest(BaseModel):
    case_ids: Optional[list[str]] = None
    focus: Optional[str] = Field(None, max_length=60, description="run only this mechanism")
    explore: bool = Field(False, description="pick at random among the five best (\"Surprise me\")")
    discover_problem: Optional[str] = Field(None, min_length=8, max_length=4000,
                                            description="run cross-domain discovery for this problem instead")
    repo: Optional[str] = Field(None, max_length=200)


class AutonomyRequest(BaseModel):
    level: int = Field(..., ge=0, le=10)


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


@router.post("/autopilot/run")
async def autopilot_run(payload: RunRequest) -> dict:
    """Start one run in the background and return at once. GET /autopilot shows its live log
    (``live.trace``): which case and mechanism ICE chose and why, every RepoIntel mechanism and
    language-model call it made, and what changed."""
    from case_engine.action import get_autonomy_level
    from case_engine.autopilot import start_run

    if not payload.discover_problem and get_autonomy_level() < 1:
        return {"started": False, "reason": "autonomy is 0: ICE only answers when asked. Raise it to 1 or more."}
    return start_run(case_ids=payload.case_ids, focus=payload.focus, explore=payload.explore,
                     discover_problem=payload.discover_problem, repo=payload.repo)


@router.post("/autonomy")
async def set_autonomy(payload: AutonomyRequest) -> dict:
    """Change the autonomy dial for this process (until restart; AUTONOMY_LEVEL sets the start value)."""
    from case_engine.action import set_autonomy_level

    return {"autonomy_level": set_autonomy_level(payload.level), "until": "restart"}
