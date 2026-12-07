"""app/routes/drives.py — HTTP surface for the six drives + cost report.

Owner: 2026-12-07 centralisation pass (PLAN.md §5 G; CONSOLIDATION
§2.5 gap 1).

    GET /drives/{case_id}          the six drive pressures with their
                                   inputs (coherence, completion,
                                   maintenance, curiosity, care, rest)
    GET /cases/{case_id}/cost-report   measured LLM spend per case +
                                   per-mechanism cost-utility join
"""

from fastapi import APIRouter, HTTPException

router = APIRouter()


@router.get("/drives/{case_id}")
async def drives_route(case_id: str):
    from case_engine.drives import compute_case_drives
    from case_engine.case import get_case
    from case_engine.exceptions import CaseNotFoundError

    try:
        await get_case(case_id)
    except CaseNotFoundError:
        raise HTTPException(status_code=404, detail=f"case {case_id} not found")
    return await compute_case_drives(case_id)


@router.get("/cases/{case_id}/cost-report")
async def cost_report_route(case_id: str):
    from case_engine.cost import cost_report

    return await cost_report(case_id)
