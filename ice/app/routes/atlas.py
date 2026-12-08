"""app/routes/atlas.py — HTTP surface for the Living Project Model.

ECOSYSTEM_VISION §7 (Project Atlas + Project Observer):
    GET  /cases/{case_id}/atlas             the built Living Project Model
                                            (a derived view: project /
                                            subsystem / module levels,
                                            links, staleness vs the repo)
    GET  /cases/{case_id}/atlas/questions   the §7.4 architectural
                                            question rules over the Atlas
    POST /cases/{case_id}/observer/run      one Project Observer cycle
                                            (understand → question →
                                            maybe raise; deterministic)
    GET  /cases/{case_id}/briefing-map      goal-biased Personalized
                                            PageRank map (~1k tokens)
All read-only or explicitly operator-driven; the projection plane never
writes state (the observer's question writes go through case_engine's
question protocol, as every other mechanism's do).

Homeostasis + adaptive parameters (Hari synthesis + the ramp-up
calibration contract):
    GET  /cases/{case_id}/drives/dynamics   smoothed pressures, velocity,
                                            setpoints, viability reward
    GET  /adaptive-params                   every registered param + its
                                            resolution (env > measured >
                                            default) + bounds
    GET  /adaptive-params/{key}/ramped?case_id=   the ramped resolution
                                            with its full audit chain
    POST /adaptive-params/{key}             set a measured/user value
                                            (bounded; user rows outrank
                                            sweeps)
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

router = APIRouter()


@router.get("/cases/{case_id}/atlas")
async def get_atlas(case_id: str, repo: Optional[str] = Query(None)):
    """Build and return the Living Project Model for the case (derived)."""
    try:
        from case_engine.atlas import build_atlas
        return await build_atlas(case_id, repo=repo)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"atlas build failed: {exc}") from exc


@router.get("/cases/{case_id}/atlas/questions")
async def get_atlas_questions(case_id: str, repo: Optional[str] = Query(None)):
    """The architectural question rules (§7.4) over the current Atlas."""
    try:
        from case_engine.atlas import atlas_questions, build_atlas
        atlas = await build_atlas(case_id, repo=repo)
        return {"case_id": case_id, "questions": atlas_questions(atlas)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"atlas questions failed: {exc}") from exc


@router.post("/cases/{case_id}/observer/run")
async def run_observer(
    case_id: str,
    repo: Optional[str] = Query(None),
    severity_floor: float = Query(0.5, ge=0.0, le=1.0),
    raise_questions: bool = Query(True),
):
    """One Project Observer cycle (deterministic; silence is valid)."""
    try:
        from case_engine.project_observer import observe_case
        report = await observe_case(
            case_id, repo=repo, severity_floor=severity_floor,
            raise_questions=raise_questions,
        )
        # the full Atlas is heavy for a route response; return its stats
        atlas = report.pop("atlas")
        report["atlas_stats"] = atlas.get("stats")
        report["atlas_project"] = atlas.get("project", {}).get("label")
        return report
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"observer run failed: {exc}") from exc


@router.get("/cases/{case_id}/briefing-map")
async def get_briefing_map(case_id: str, top_k: int = Query(12, ge=1, le=50)):
    """Goal-biased Personalized PageRank map of the case graph."""
    try:
        from case_engine.briefing_map import personalized_pagerank_map
        return await personalized_pagerank_map(case_id, top_k=top_k)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"briefing map failed: {exc}") from exc


@router.get("/cases/{case_id}/drives/dynamics")
async def get_drive_dynamics_route(case_id: str):
    """The case's homeostatic drive dynamics (None when never computed)."""
    try:
        from case_engine.homeostasis import get_drive_dynamics
        out = await get_drive_dynamics(case_id)
        if out is None:
            return {"case_id": case_id, "dynamics": None}
        return {"case_id": case_id, "dynamics": out}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"dynamics read failed: {exc}") from exc


@router.get("/adaptive-params")
async def list_adaptive_params():
    """All registered parameters + current resolution (ops view)."""
    try:
        from case_engine.adaptive_params import PARAM_SPECS, snapshot_params
        params = await snapshot_params()
        return {
            "params": params,
            "specs": {
                k: {"default": s.default, "min": s.lo, "max": s.hi,
                    "env": s.env, "kind": s.kind}
                for k, s in PARAM_SPECS.items()
            },
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"params read failed: {exc}") from exc


@router.get("/adaptive-params/{key}/ramped")
async def get_ramped_param(key: str, case_id: str = Query(...)):
    """One parameter's ramped resolution with its audit chain."""
    try:
        from case_engine.adaptive_params import ramped_param
        return await ramped_param(key, case_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ramped read failed: {exc}") from exc


@router.post("/adaptive-params/{key}")
async def set_adaptive_param(
    key: str,
    value: float = Query(...),
    source: str = Query("user", pattern="^(user|sweep|system)$"),
    case_id: Optional[str] = Query(None),
):
    """Set a parameter value (bounded, provenance-carrying)."""
    try:
        from case_engine.adaptive_params import set_param
        return await set_param(
            key, value, source=source,
            evidence={"via": "rest", "case_id": case_id or None},
            case_id=case_id or "",
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"param set failed: {exc}") from exc
