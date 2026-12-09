"""case_engine/collaboration.py — Cross-project collaboration, digest, and agent notes.

Implements the vertical slice connecting ICE and RepoIntel:
1. compute_case_needs(case_id, repo)      — zero-LLM structural needs check
2. consult_repointel_for_need(...)       — query RepoIntel, interpret "what does this mean for my goal?",
                                           record a cited INTERPRETATION claim, and update ICE's next step
3. build_case_briefing(case_id)          — shared 3-section digest ("found / unsure / needs_you")
4. record_agent_note(case_id, kind, ...) — persist agent decisions, dead ends, and help requests
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import os
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

_VALID_VERDICTS = frozenset({
    "explains_blocker",
    "supports_hypothesis",
    "weakens_hypothesis",
    "closes_gap",
    "revises_goal",
    "insufficient_code_evidence",
})
_VALID_NOTE_KINDS = frozenset({"decision", "dead_end", "help_request"})


def _safe_repo_client(repo: Optional[str] = None):
    from case_engine.repointel_client import RepoIntelClient

    client = RepoIntelClient(repo=repo)
    return client if client.is_available else None


def _repo_freshness(client, repo_id: Optional[str]) -> dict[str, Any]:
    """Read current commit_hash and last_indexed_at for a repo from RepoIntel SQLite."""
    if not client or not repo_id or not hasattr(client, "list_repositories"):
        return {"commit_hash": None, "last_indexed_at": None}
    try:
        for r in client.list_repositories() or []:
            if r.get("repo_id") == repo_id:
                return {
                    "commit_hash": r.get("commit_hash") or r.get("last_commit"),
                    "last_indexed_at": r.get("last_indexed_at"),
                }
    except Exception as exc:
        logger.debug("repo freshness lookup skipped: %s", exc)
    return {"commit_hash": None, "last_indexed_at": None}


async def compute_case_needs(case_id: str, repo: Optional[str] = None) -> list[dict[str, Any]]:
    """Compute what code knowledge this case is missing, with zero LLM calls."""
    from case_engine.goals import latest_maturity, list_goals
    from case_engine.hypothesis import list_hypotheses_for_case
    from case_engine.information_gap import list_gaps_for_case

    needs: list[dict[str, Any]] = []
    goals = await list_goals(case_id, include_superseded=False)
    for g in goals:
        if g.get("status") != "active":
            continue
        lat = await latest_maturity(g["goal_id"])
        mat = (lat or {}).get("maturity") or "unchecked"
        if mat in ("unchecked", "no_candidate", "scaffolded", "partial"):
            needs.append({
                "need_type": "stuck_or_low_maturity_goal",
                "priority": 1 if mat in ("unchecked", "no_candidate") else 2,
                "goal_id": g["goal_id"],
                "statement": g.get("statement", ""),
                "maturity": mat,
                "repo": repo,
                "query": f"{g.get('statement', '')} {g.get('success_criteria') or ''}".strip()[:300],
            })

    gaps = await list_gaps_for_case(case_id, resolved=False)
    for gp in gaps[:5]:
        needs.append({
            "need_type": "open_gap",
            "priority": 2,
            "gap_id": gp.gap_id,
            "statement": gp.needed_evidence,
            "why_needed": gp.why_needed,
            "repo": repo,
            "query": gp.needed_evidence[:300],
        })

    hyps = await list_hypotheses_for_case(case_id)
    if hyps and not needs:
        top = hyps[0]
        needs.append({
            "need_type": "ungrounded_hypothesis",
            "priority": 3,
            "hypothesis_id": top.hypothesis_id,
            "statement": top.statement,
            "repo": repo,
            "query": top.statement[:300],
        })

    needs.sort(key=lambda n: n["priority"])
    return needs


def _deterministic_interpretation(
    need: dict[str, Any],
    hits: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    maturity_assessment: Optional[Any],
) -> dict[str, Any]:
    """Fallback interpretation when LLMs are unavailable (strictly grounded in RepoIntel rows)."""
    citations: list[dict[str, Any]] = []
    for f in findings[:3]:
        citations.append({
            "file_path": f.get("file_path"),
            "line": f.get("line"),
            "symbol": f.get("rule_id"),
            "detail": f.get("message", "")[:140],
        })
    for h in hits[:3]:
        fp = h.get("file_path") or h.get("path")
        if fp:
            citations.append({
                "file_path": fp,
                "line": h.get("line") or h.get("start_line"),
                "symbol": h.get("symbol") or h.get("name"),
                "detail": str(h.get("snippet") or h.get("summary") or "")[:140],
            })

    if findings:
        top_f = findings[0]
        target = f"{top_f.get('file_path')}:{top_f.get('line') or 1}"
        return {
            "verdict": "explains_blocker",
            "insight": (
                f"RepoIntel found [{top_f.get('severity', 'issue')}] {top_f.get('rule_id')} "
                f"in {target}: {top_f.get('message', '')[:160]}. "
                f"This directly affects '{need.get('statement', '')[:120]}'."
            ),
            "citations": citations,
            "recommended_action_target": target,
            "recommended_action_rationale": f"Inspect and address {top_f.get('rule_id')} at {target}",
        }

    if maturity_assessment and getattr(maturity_assessment, "candidate_symbols", None):
        syms = ", ".join(maturity_assessment.candidate_symbols[:3])
        return {
            "verdict": "supports_hypothesis" if need.get("hypothesis_id") else "revises_goal",
            "insight": (
                f"RepoIntel matched candidate symbols ({syms}) at maturity "
                f"'{maturity_assessment.suggested_maturity}' for '{need.get('statement', '')[:120]}'."
            ),
            "citations": citations,
            "recommended_action_target": maturity_assessment.candidate_symbols[0],
            "recommended_action_rationale": "Verify candidate implementation and missing checks",
        }

    if hits:
        fp = hits[0].get("file_path") or hits[0].get("path") or "codebase"
        return {
            "verdict": "supports_hypothesis" if need.get("hypothesis_id") else "revises_goal",
            "insight": f"RepoIntel located relevant code in {fp} related to '{need.get('statement', '')[:120]}'.",
            "citations": citations,
            "recommended_action_target": str(fp),
            "recommended_action_rationale": f"Inspect {fp} against goal criteria",
        }

    return {
        "verdict": "insufficient_code_evidence",
        "insight": f"RepoIntel found no direct code matches for '{need.get('statement', '')[:120]}'.",
        "citations": [],
        "recommended_action_target": None,
        "recommended_action_rationale": None,
    }


async def consult_repointel_for_need(
    case_id: str,
    goal_id: Optional[str] = None,
    repo: Optional[str] = None,
) -> dict[str, Any]:
    """Ask RepoIntel about a stuck goal / open gap, interpret what it means for ICE, and update next steps."""
    from case_engine.action import create_action
    from case_engine.claim import create_claim
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.goals import get_goal
    from case_engine.information_gap import create_gap, resolve_gap
    from case_engine.llm import _call_llm_json, llm_available

    if goal_id:
        g = await get_goal(goal_id)
        need: dict[str, Any] = {
            "need_type": "explicit_goal",
            "priority": 1,
            "goal_id": g["goal_id"],
            "statement": g.get("statement", ""),
            "success_criteria": g.get("success_criteria"),
            "repo": repo,
            "query": f"{g.get('statement', '')} {g.get('success_criteria') or ''}".strip()[:300],
        }
    else:
        needs = await compute_case_needs(case_id, repo=repo)
        if not needs:
            if not repo:
                return {"status": "no_needs", "case_id": case_id}
            from case_engine.case import get_case
            from case_engine.evidence import get_active_evidence

            cobj = await get_case(case_id)
            evs = await get_active_evidence(case_id)
            obj_txt = (getattr(cobj, "objective", "") or "").strip()
            ev_txt = (evs[0].content[:160] if evs else "").strip()
            q = f"{obj_txt} {ev_txt}".strip()[:300]
            if not q:
                return {"status": "no_needs", "case_id": case_id}
            needs = [{
                "need_type": "case_objective",
                "priority": 3,
                "statement": obj_txt or ev_txt,
                "repo": repo,
                "query": q,
            }]
        need = needs[0]

    client = _safe_repo_client(repo=repo)
    if client is None:
        return {"status": "repointel_unavailable", "case_id": case_id, "need": need}

    query = need["query"] or need["statement"]

    def _read_repointel():
        # Synchronous SQLite reads plus local-model semantic search: run in a worker thread so
        # the API's event loop stays responsive (it froze for up to 205 s, 2026-12-07).
        rid = client.resolve_repo_id()
        freshness = _repo_freshness(client, rid)
        hits = client.search_code(query, repo_id=rid, limit=5) or []

        # Pull findings scoped to matched files FIRST so unrelated repo criticals do not skew every insight.
        matched_files = [str(h.get("file_path") or h.get("path")) for h in hits if (h.get("file_path") or h.get("path"))]
        findings: list[dict[str, Any]] = []

        # CI-3: the goal-ranked findings are the FIRST choice — RepoIntel
        # reads ICE's active goals and ranks its findings by them (the f2f
        # contract's other half). Degrades to the matched-files cascade
        # below whenever the ranked endpoint is unreachable (in-process
        # dogfood, offline runs) — never to silence.
        # Merge 2026-12-09: off until ICE_EXPERIMENTAL enables
        # ``consult.ranked_findings`` — the RepoIntel side of this contract
        # is not merged yet, so the call would only cost a timeout.
        from case_engine.experimental import enabled as _exp_enabled

        try:
            # Ranked against THIS case's goals (merge review 2026-12-09: the
            # call passed no case_id, so RepoIntel ranked against its default
            # case). Already off the event loop: _read_repointel runs in a
            # worker thread, so ICE stays free to answer RepoIntel's
            # call-back for the goals.
            ranked = (
                (client.get_ranked_findings(rid, case_id=case_id) or {})
                if _exp_enabled("consult.ranked_findings") else {}
            )
            if isinstance(ranked, dict) and ranked and not ranked.get("unavailable"):
                findings = [f for f in (ranked.get("findings") or [])[:6]
                            if isinstance(f, dict)]
        except Exception as exc:
            logger.debug("ranked findings unavailable during consultation: %s", exc)

        for fp in (matched_files[:4] if not findings else []):
            for f in client.get_findings(repo_id=rid, file_path=fp, limit=5) or []:
                if f not in findings:
                    findings.append(f)
        if not findings and not matched_files:
            findings.extend(client.get_findings(repo_id=rid, severity="critical", limit=5) or [])
        if not findings and not matched_files:
            findings = client.get_findings(repo_id=rid, severity="major", limit=5) or []

        maturity_assessment = None
        if need.get("goal_id"):
            try:
                maturity_assessment = client.check_goal_code_maturity(
                    need["goal_id"],
                    need["statement"],
                    "goal",
                    success_criteria=need.get("success_criteria"),
                )
            except Exception as exc:
                logger.debug("maturity check skipped during consultation: %s", exc)
        return rid, freshness, hits, matched_files, findings, maturity_assessment

    try:
        rid, freshness, hits, matched_files, findings, maturity_assessment = await asyncio.to_thread(_read_repointel)
    except Exception as exc:
        logger.warning(
            "RepoIntel unreachable mid-consult for case %s: %s",
            case_id, str(exc)[:160],
        )
        try:
            from case_engine.request_queue import enqueue_request

            await enqueue_request(
                kind="help_wanted",
                title=f"Retry RepoIntel consult: {need.get('statement', '')[:120]}",
                detail=(
                    "RepoIntel became unreachable mid-consult "
                    f"({type(exc).__name__}: {str(exc)[:140]}). The ask "
                    "failed honestly; retry when the service is back."
                ),
                case_id=case_id,
                urgency="normal",
                requested_by="ice",
            )
        except Exception:
            logger.debug("request-queue record of failed consult skipped", exc_info=True)
        return {
            "status": "repointel_unreachable",
            "verdict": "insufficient_code_evidence",
            "case_id": case_id,
            "need": need,
            "reason": f"RepoIntel unreachable mid-consult: {type(exc).__name__}",
        }

    snip_lines = [
        f"{h.get('file_path') or h.get('path')} ({h.get('symbol') or h.get('name') or ''}): "
        f"{str(h.get('snippet') or h.get('summary') or '')[:200]}"
        for h in hits[:4]
        if (h.get("file_path") or h.get("path"))
    ]
    raw_summary = (
        f"[RepoIntel consultation] need={need['need_type']} | target={need['statement'][:200]}\n"
        f"repo_id={rid}\n"
        f"code_hits={[(h.get('file_path') or h.get('path'), h.get('symbol') or h.get('name')) for h in hits[:5]]}\n"
        f"findings={[(f.get('severity'), f.get('rule_id'), f.get('file_path'), f.get('line'), f.get('message', '')[:120]) for f in findings[:5]]}"
    )
    src = await _create_source(
        case_id,
        "TOOL",
        f"repointel://{rid or 'all'}/consult/{need.get('goal_id') or need.get('gap_id') or case_id}",
        metadata={"tool": "repointel", "repo_id": rid, "need_type": need["need_type"]},
    )
    ev = await ingest_evidence(
        case_id=case_id,
        content=raw_summary,
        source_id=src.source_id,
        evidence_type="TOOL_RESULT",
        metadata={
            "origin": "repointel_consultation",
            "repo_id": rid,
            "repo_commit": freshness["commit_hash"],
            "repo_indexed_at": freshness["last_indexed_at"],
            "goal_id": need.get("goal_id"),
            "gap_id": need.get("gap_id"),
            "hits_count": len(hits),
            "findings_count": len(findings),
        },
    )

    interp = None
    if llm_available():
        from case_engine.claim import get_claims_for_case
        from case_engine.hypothesis import list_hypotheses_for_case

        hyps = await list_hypotheses_for_case(case_id)
        active_claims = [c for c in await get_claims_for_case(case_id) if getattr(c, "status", "ACTIVE") == "ACTIVE"]
        hyp_summary = [h.statement[:160] for h in hyps[:4]]
        note_summary = [c.statement[:160] for c in active_claims if str(c.statement).startswith("[agent_")][:4]
        prior_insights = [c.statement[:160] for c in active_claims if "[ICE-RepoIntel insight" in str(c.statement)][:3]
        recent_claims = [
            c.statement[:150] for c in active_claims
            if not str(c.statement).startswith("[agent_") and "[ICE-RepoIntel insight" not in str(c.statement)
        ][:5]

        prior_outcomes: list[str] = []
        try:
            from case_engine.outcome_ledger import read_outcomes_pg

            prior_outcomes = [
                f"{r.get('mechanism')}:{r.get('outcome')}(d={r.get('delta')})"
                for r in await read_outcomes_pg(case_id=case_id, limit=5)
            ]
        except Exception:
            pass

        allowed_paths = {str(p) for p in matched_files if p}
        allowed_paths.update(str(f.get("file_path")) for f in findings if f.get("file_path"))

        prompt = (
            "You are synthesizing RepoIntel code-intelligence results with ICE's own case memory.\n"
            f"ICE need ({need['need_type']}): {need['statement']}\n"
            f"ICE hypotheses: {hyp_summary or ['(none)']}\n"
            f"ICE recent claims: {recent_claims or ['(none)']}\n"
            f"ICE prior RepoIntel insights: {prior_insights or ['(none)']}\n"
            f"Agent notes: {note_summary or ['(none)']}\n"
            f"Recent mechanism outcomes: {prior_outcomes or ['(none)']}\n"
            f"RepoIntel code hits: {hits[:4]}\n"
            f"RepoIntel findings: {findings[:5]}\n"
            f"RepoIntel maturity: {getattr(maturity_assessment, 'suggested_maturity', None)} | "
            f"symbols={getattr(maturity_assessment, 'candidate_symbols', [])[:5]}\n\n"
            "Synthesize in 1-3 concrete sentences what RepoIntel's code evidence means given what ICE already knows, "
            "citing ONLY file paths and symbols present in the RepoIntel hits/findings above.\n"
            "Return ONLY JSON:\n"
            '{"verdict": "explains_blocker|supports_hypothesis|weakens_hypothesis|closes_gap|revises_goal|insufficient_code_evidence", '
            '"insight": "...", '
            '"citations": [{"file_path": "...", "line": 1, "symbol": "..."}], '
            '"recommended_action_target": "file:line or symbol or null", '
            '"recommended_action_rationale": "why inspect/fix this or null"}'
        )
        try:
            raw = await _call_llm_json(
                prompt,
                system_prompt="Be concise, synthesize with ICE memory, and cite only files/symbols present in the input.",
                temperature=0.1,
                role="GENERATOR",
                operation="repointel_interpret",
                case_id=case_id,
                max_retries=1,
                timeout=30.0,
            )
            if isinstance(raw, dict) and raw.get("insight"):
                verdict = str(raw.get("verdict") or "").strip()
                if verdict not in _VALID_VERDICTS:
                    verdict = "insufficient_code_evidence"
                raw_cites = raw.get("citations") if isinstance(raw.get("citations"), list) else []
                verified_cites = [
                    c for c in raw_cites
                    if isinstance(c, dict) and (not allowed_paths or str(c.get("file_path") or "") in allowed_paths)
                ]
                interp = {
                    "verdict": verdict,
                    "insight": str(raw["insight"]).strip(),
                    "citations": verified_cites,
                    "recommended_action_target": raw.get("recommended_action_target"),
                    "recommended_action_rationale": raw.get("recommended_action_rationale"),
                }
        except Exception as exc:
            logger.debug("repointel_interpret LLM fallback: %s", exc)

    if interp is None:
        interp = _deterministic_interpretation(need, hits, findings, maturity_assessment)

    claim = await create_claim(
        case_id=case_id,
        statement=f"[ICE-RepoIntel insight | {interp['verdict']}] {interp['insight']}",
        claim_type="INTERPRETATION",
        scope={
            "source": "repointel_consultation",
            "repo_id": rid,
            "commit_hash": freshness["commit_hash"],
            "last_indexed_at": freshness["last_indexed_at"],
            "goal_id": need.get("goal_id"),
        },
        supporting_evidence_ids=[ev.evidence_id],
        confidence=0.65 if interp["verdict"] != "insufficient_code_evidence" else 0.35,
    )

    state_changes: dict[str, Any] = {"claim_id": claim.claim_id, "evidence_id": ev.evidence_id}
    if snip_lines:
        await create_claim(
            case_id=case_id,
            statement=f"[RepoIntel code evidence] {' | '.join(snip_lines[:4])}"[:900],
            claim_type="OBSERVATION",
            scope={"source": "repointel_consultation", "repo_id": rid},
            supporting_evidence_ids=[ev.evidence_id],
            confidence=0.8,
        )
    if interp["verdict"] == "closes_gap" and need.get("gap_id"):
        resolved = await resolve_gap(need["gap_id"], ev.evidence_id)
        state_changes["resolved_gap_id"] = resolved.gap_id
    elif interp["verdict"] in ("explains_blocker", "revises_goal", "weakens_hypothesis"):
        if interp.get("recommended_action_target"):
            act = await create_action(
                case_id=case_id,
                action_type="INSPECT",
                target=str(interp["recommended_action_target"])[:300],
                expected_outcome=str(interp.get("recommended_action_rationale") or interp["insight"])[:400],
                cost_estimate=0.2,
                risk=0.0,
                expected_information_gain=0.8,
                decision_impact=0.75,
                approval_class="READ_ONLY",
            )
            state_changes["action_id"] = act.action_id
        if interp["verdict"] == "explains_blocker":
            gp = await create_gap(
                case_id=case_id,
                needed_evidence=f"Verify/remediate {interp.get('recommended_action_target') or 'code blocker'}: {interp['insight'][:220]}",
                why_needed=f"RepoIntel consultation for goal {need.get('goal_id') or need['need_type']}",
                discriminating_hypothesis_ids=[need["hypothesis_id"]] if need.get("hypothesis_id") else [],
                priority=0.8,
            )
            state_changes["gap_id"] = gp.gap_id

    try:
        from case_engine.knowledge import record_card

        if interp.get("verdict") != "insufficient_code_evidence" and interp.get("insight"):
            await record_card(
                kind="insight",
                title=f"RepoIntel consult ({interp['verdict']})",
                content=interp["insight"],
                topic=str(need.get("statement") or need.get("need_type") or "")[:120],
                source="repointel:consult",
                home_store={"claim_id": claim.claim_id, "evidence_id": ev.evidence_id, "repo_id": str(rid or "")},
                case_id=case_id,
            )
    except Exception:
        pass

    try:
        from case_engine.outcome_ledger import record_outcome_pg

        await record_outcome_pg(
            mechanism="consult_repointel",
            case_id=case_id,
            target_key=need.get("need_type") or "need",
            outcome="helped" if state_changes else "neutral",
            delta=1.0 if state_changes else 0.0,
            cost=1 if interp.get("insight") else 0,
            metadata={"verdict": interp.get("verdict"), "citations": len(interp.get("citations") or [])},
            need=need.get("statement") or need.get("need_type"),
            source="repointel:consult",
            result_ref=(interp.get("insight") or "")[:120] or None,
        )
    except Exception:
        pass

    return {
        "status": "consulted",
        "case_id": case_id,
        "repo_id": rid,
        "freshness": freshness,
        "need": need,
        "verdict": interp["verdict"],
        "insight": interp["insight"],
        "citations": interp["citations"],
        "state_changes": state_changes,
    }


async def record_agent_note(
    case_id: str,
    kind: str,
    summary: str,
    rationale: str = "",
    related_files: Optional[list[str]] = None,
    author: str = "agent",
) -> dict[str, Any]:
    """Record a decision, dead end, or help request into ICE so future sessions see it."""
    from case_engine.claim import create_claim
    from case_engine.evidence import _get_or_create_source, ingest_evidence
    from case_engine.information_gap import create_gap

    norm_kind = (kind or "").strip().lower()
    if norm_kind not in _VALID_NOTE_KINDS:
        raise ValueError(f"kind must be one of {sorted(_VALID_NOTE_KINDS)}, got {kind!r}")
    text = (summary or "").strip()
    if not text:
        raise ValueError("summary must be non-empty")

    files_part = f" | files: {', '.join(related_files)}" if related_files else ""
    rat_part = f" | rationale: {rationale.strip()}" if rationale and rationale.strip() else ""
    content = f"[agent_{norm_kind} | {author}] {text}{rat_part}{files_part}"

    src = await _get_or_create_source(
        case_id,
        "HUMAN",
        f"agent://{author}/{norm_kind}",
        metadata={"origin": "agent_note", "kind": norm_kind, "author": author, "external_ref": f"agent:{author}:{norm_kind}"},
    )
    ev = await ingest_evidence(
        case_id=case_id,
        content=content,
        source_id=src.source_id,
        evidence_type="OBSERVATION",
        metadata={"origin": "agent_note", "kind": norm_kind, "author": author, "files": related_files or []},
        coalesce=True,
    )
    cl = await create_claim(
        case_id=case_id,
        statement=content,
        claim_type="OBSERVATION",
        scope={"origin": "agent_note", "kind": norm_kind, "author": author},
        supporting_evidence_ids=[ev.evidence_id],
        confidence=0.9,
    )
    gap_id = None
    if norm_kind == "help_request":
        gp = await create_gap(
            case_id=case_id,
            needed_evidence=text[:300],
            why_needed=rationale.strip()[:300] or f"Help requested by {author}",
            discriminating_hypothesis_ids=[],
            priority=0.85,
        )
        gap_id = gp.gap_id

    return {
        "status": "recorded",
        "kind": norm_kind,
        "case_id": case_id,
        "evidence_id": ev.evidence_id,
        "claim_id": cl.claim_id,
        "gap_id": gap_id,
    }


async def build_case_briefing(case_id: str) -> dict[str, Any]:
    """Build a concise 3-part digest ('found / unsure / needs_you') for humans and session-start agents."""
    from case_engine.action import get_pending_actions
    from case_engine.case import get_case_summary
    from case_engine.claim import get_claims_for_case
    from case_engine.contradiction import get_active_contradictions
    from case_engine.goals import list_goals
    from case_engine.information_gap import list_gaps_for_case

    summary = await get_case_summary(case_id)
    claims = [c for c in await get_claims_for_case(case_id) if c.status == "ACTIVE"]
    insights = [c.statement for c in claims if "[ICE-RepoIntel insight" in c.statement][-5:]
    stale_insights: list[dict[str, Any]] = []
    client = _safe_repo_client()
    for c in claims:
        if "[ICE-RepoIntel insight" not in c.statement:
            continue
        sc = getattr(c, "scope", None) or {}
        old_sha, rid = sc.get("commit_hash"), sc.get("repo_id")
        if old_sha and rid and client:
            cur_sha = _repo_freshness(client, rid).get("commit_hash")
            if cur_sha and cur_sha != old_sha:
                stale_insights.append({
                    "claim_id": c.claim_id,
                    "repo_id": rid,
                    "indexed_commit": old_sha[:12],
                    "current_commit": cur_sha[:12],
                    "statement": c.statement[:140],
                })
    agent_notes = [c.statement for c in claims if c.statement.startswith("[agent_")][-5:]
    gaps = await list_gaps_for_case(case_id, resolved=False)
    contradictions = await get_active_contradictions(case_id)
    goals = await list_goals(case_id, include_superseded=False)
    pending_actions = await get_pending_actions(case_id)

    found = {
        "leading_hypothesis": summary.get("leading_hypothesis"),
        "claims_count": len(claims),
        "repointel_insights": insights,
        "active_goals": [
            {"goal_id": g["goal_id"], "kind": g.get("kind"), "statement": g.get("statement", "")[:140]}
            for g in goals if g.get("status") == "active"
        ][:6],
        "agent_notes": agent_notes,
    }
    unsure = {
        "active_contradictions": len(contradictions),
        "stale_insights": stale_insights[-5:],
        "open_gaps": [
            {"gap_id": g.gap_id, "priority": g.priority, "needed_evidence": g.needed_evidence[:160]}
            for g in sorted(gaps, key=lambda x: -(x.priority or 0))[:5]
        ],
    }
    needs_you = {
        "proposed_actions": [
            {"action_id": a.action_id, "action_type": a.action_type, "target": a.target}
            for a in pending_actions[:5]
        ],
        "next_recommended_action": summary.get("next_action"),
        "help_requests": [n for n in agent_notes if n.startswith("[agent_help_request")],
    }

    # §5.3 gap 2 — "Generating ≠ asking": the briefing carries the case's
    # open questions (queue first, legacy open_question goals as fallback),
    # EV-ranked, deduped, with routing hints so the reader knows whom each
    # question is for. Questions the ledger already marked as hurt
    # (dismissed angles) are suppressed — economy of presence.
    open_questions: list[dict[str, Any]] = []
    try:
        from case_engine.questions import list_questions, next_questions_for_briefing

        queued = await list_questions(case_id, limit=50)
        open_questions = next_questions_for_briefing(queued, limit=5)
        try:
            from case_engine.common_sense import briefing_common_sense_questions

            def _norm_q(t: str) -> str:
                return re.sub(r"\s+", " ", (t or "").strip().lower())

            already = {_norm_q(q.get("question")) for q in open_questions}
            for extra in await briefing_common_sense_questions(case_id):
                if _norm_q(extra["question"]) in already:
                    continue
                already.add(_norm_q(extra["question"]))
                open_questions.append({
                    "question_id": None,
                    "question": extra["question"][:240],
                    "why": extra["reason"][:200],
                    "recipient": extra["recipient"],
                    "routing_hint": "ask an agent to investigate the code",
                    "expected_value": extra.get("expected_value"),
                    "urgency": extra.get("urgency"),
                    "status": "raised_by_briefing",
                    "created_by": "ice",
                    "asked_at": None,
                    "common_sense_kind": extra.get("kind"),
                })
            open_questions = open_questions[:5]
        except Exception:
            pass
    except Exception:
        queued = []
    queued_norm = {
        re.sub(r"\s+", " ", (q.get("question") or "").strip().lower())
        for q in open_questions
    }
    dismissed_norm: set[str] = set()
    try:
        from case_engine.outcome_ledger import read_outcomes_pg

        for row in await read_outcomes_pg(mechanism="question_queue", case_id=case_id, limit=30):
            if row.get("outcome") == "hurt":
                st = str((row.get("metadata") or {}).get("question") or "")
                if st:
                    dismissed_norm.add(re.sub(r"\s+", " ", st.strip().lower()))
    except Exception:
        pass
    if len(open_questions) < 5:
        # legacy open_question goals (created before the queue, or by
        # paths that bypass it) still reach the briefing
        for g in goals:
            if len(open_questions) >= 5:
                break
            if g.get("kind") != "open_question" or g.get("status") in ("satisfied", "abandoned", "superseded"):
                continue
            stmt = g.get("statement", "")
            norm = re.sub(r"\s+", " ", stmt.strip().lower())
            if norm in queued_norm or norm in dismissed_norm:
                continue
            queued_norm.add(norm)
            open_questions.append({
                "question_id": g["goal_id"],
                "question": stmt[:240],
                "why": (g.get("rationale") or "")[:200] or None,
                "recipient": "user",
                "routing_hint": "ask the developer (intent, preference, authority)",
                "expected_value": None,
                "urgency": "normal",
                "created_by": g.get("origin"),
                "asked_at": g.get("created_at"),
                "legacy_goal": True,
            })

    # §5.0 item 3 (memory read path): the briefing carries what ICE
    # already knows about this case's objective — past lessons and
    # insights recalled from the knowledge index, cross-case by design.
    recalled_lessons: list[dict[str, Any]] = []
    try:
        from case_engine.knowledge import recall_for_need

        need_text = " ".join(filter(None, [
            str(summary.get("title") or ""),
            str(summary.get("objective") or ""),
        ]))[:400]
        if need_text.strip():
            recalled_lessons = await recall_for_need(
                need_text, kinds=["lesson", "insight", "pattern"], case_id=case_id, limit=3
            )
    except Exception:
        recalled_lessons = []

    # Personalized PageRank briefing map (PLAN §6, 2026-12-02): the
    # case's own graph, goal-biased, packed into ~1k tokens so a session
    # agent sees which nodes matter without reading the whole case.
    briefing_map: dict[str, Any] = {}
    try:
        from case_engine.briefing_map import personalized_pagerank_map
        if os.getenv("ICE_BRIEFING_MAP", "0").strip().lower() in ("1", "true", "yes", "on"):
            briefing_map = await personalized_pagerank_map(case_id)
    except Exception:
        briefing_map = {}

    preferences: Optional[list[dict[str, Any]]] = None
    if os.getenv("ICE_PERSONAL_LAYER", "0").strip().lower() in ("1", "true", "yes", "on"):
        try:
            from case_engine.personal import active_preferences, recall_preferences_for
            recalled = await recall_preferences_for(need_text, limit=5) if need_text.strip() else []
            raw_prefs = recalled or await active_preferences(scope="case", scope_id=case_id, limit=5)
            preferences = [
                {
                    "pref_id": p.get("pref_id"),
                    "kind": p.get("kind"),
                    "statement": (p.get("statement") or "")[:200],
                    "origin": p.get("origin"),
                    "scope": p.get("scope"),
                }
                for p in raw_prefs
            ]
        except Exception:
            preferences = []

    # CI-1B: one line of standing interests — the system's persistent
    # cares, visible to every session that starts here.
    standing_interests: list[dict[str, Any]] = []
    try:
        from case_engine.knowledge import open_interests

        for c in await open_interests(limit=3):
            standing_interests.append({
                "topic": (c.get("topic") or "")[:80],
                "title": (c.get("title") or "")[:120],
            })
    except Exception:
        standing_interests = []

    return {
        "case_id": case_id,
        "title": summary.get("title"),
        "status": summary.get("status"),
        "found": found,
        "unsure": unsure,
        "needs_you": needs_you,
        "open_questions": open_questions,
        "map": briefing_map.get("map") or None,
        "map_stats": {
            k: briefing_map.get(k)
            for k in ("node_count", "edge_count", "personalization_mass")
            if briefing_map
        } or None,
        "preferences": preferences,
        "standing_interests": standing_interests,
        "known": [
            {
                "card_id": c.get("card_id"),
                "kind": c.get("kind"),
                "title": c.get("title"),
                "content": (c.get("content") or "")[:240],
                "home_store": c.get("home_store"),
            }
            for c in recalled_lessons
        ],
    }


# ---------------------------------------------------------------------------
# Proactive inquiry — the general project interviewer (§5.3 gap 1).
# Works BEFORE any repository exists: driven by the intent profile, the
# case objective and the goal graph — not gated on a repo, a re-index or
# an autonomy level. §5.5's rule holds: templates generate candidates,
# contextual triage decides which matter, and silence is legitimate.
# ---------------------------------------------------------------------------

_INQUIRY_SLOT_RECIPIENTS = {
    # intent slots are questions for the developer (only they can answer
    # intent/preference/authority questions — §5.5 'whom to ask')
    "problem": "user",
    "users": "user",
    "outcomes": "user",
    "scenarios": "user",
    "quality_objectives": "user",
    "constraints": "user",
    "assumptions": "ice",       # an assumption can be checked against memory
    "open_decisions": "user",
}

_INQUIRY_SLOT_EV = {
    # could the answer change what gets built? (§5.5 expected value)
    "problem": 0.9,
    "users": 0.8,
    "outcomes": 0.85,
    "scenarios": 0.6,
    "quality_objectives": 0.6,
    "constraints": 0.7,
    "assumptions": 0.5,
    "open_decisions": 0.75,
}


def _objective_overlap(question: str, objective: str) -> float:
    """How much a candidate question touches the case's stated objective.

    Contextual triage signal (deterministic): a question about words the
    developer actually used ranks above a generic one. 0.5 baseline,
    +0.5 max bonus for token overlap.
    """
    stop = {
        "the", "a", "an", "of", "to", "for", "and", "or", "is", "are", "be",
        "what", "which", "who", "how", "why", "when", "should", "would",
        "project", "system", "build", "building", "make", "do", "does",
    }
    q_tokens = {t for t in re.split(r"\W+", (question or "").lower()) if len(t) > 3 and t not in stop}
    o_tokens = {t for t in re.split(r"\W+", (objective or "").lower()) if len(t) > 3 and t not in stop}
    if not q_tokens or not o_tokens:
        return 0.5
    return 0.5 + 0.5 * (len(q_tokens & o_tokens) / min(len(q_tokens), len(o_tokens)))


async def proactive_inquiry_probe(
    case_id: str,
    max_questions: int = 5,
) -> dict[str, Any]:
    """Interview the project's intent: ask what a competent engineer would ask.

    The pre-repo interviewer ECOSYSTEM_VISION §5.3 gap 1 asks for: not the
    repo-gated workflow probe, but a general interviewer for a vague idea
    before code exists. Cycle (§5.4, lite): observe (intent profile,
    objective, goals) -> understand (which slots are open, which goals
    conflict) -> question (candidates from the profile + GORE-style
    doubts) -> triage (dedup, dismissal memory, EV scoring, routing) ->
    queue for delivery. Deterministic offline; an LLM pass may rephrase
    when available but never invents questions from nothing.
    """
    from case_engine.case import get_case
    from case_engine.goals import intent_profile, list_goals
    from case_engine.questions import create_question, list_questions

    case_obj = await get_case(case_id)
    objective = getattr(case_obj, "objective", "") or ""
    profile = await intent_profile(case_id)
    goals = await list_goals(case_id, include_superseded=False)

    # --- 1. candidate generation (templates; triage decides) -----------
    candidates: list[dict[str, Any]] = []
    for slot in profile.get("slots", []):
        if slot.get("filled"):
            continue  # already answered by a recorded goal — never ask what we know
        question = slot.get("question")
        if not question:
            continue
        candidates.append({
            "question": question,
            "reason": f"the '{slot['slot']}' dimension of the project's intent is unknown",
            "scope": f"intent/{slot['slot']}",
            "trigger": "intent profile has an open slot",
            "recipient": _INQUIRY_SLOT_RECIPIENTS.get(slot["slot"], "user"),
            "answerability": "user" if _INQUIRY_SLOT_RECIPIENTS.get(slot["slot"]) == "user" else "memory",
            "ev": _INQUIRY_SLOT_EV.get(slot["slot"], 0.5),
            "assumption": "the project's intent can still be shaped by the answer",
            "consequence": "what gets built first, and for whom, depends on this",
        })

    # commitment goals at low clarity deserve the GORE-lite doubts too
    for g in goals:
        if g.get("kind") in ("goal", "need", "milestone") and int(g.get("clarity_level") or 1) <= 2:
            stmt = (g.get("statement") or "")[:160]
            candidates.append({
                "question": f"What would count as evidence that this is met: {stmt}?",
                "reason": f"a clarity-{g.get('clarity_level')} {g.get('kind')} has no success criteria yet",
                "scope": "intent/success_criteria",
                "trigger": f"vague {g.get('kind')} in the goal graph",
                "recipient": "user",
                "answerability": "user",
                "ev": 0.65,
                "assumption": "the goal is verifiable once specified",
                "consequence": "without a success criterion the goal cannot be tested or satisfied",
            })

    # --- 2. triage: dedup against open queue + goal statements ----------
    existing_norm = {
        re.sub(r"\s+", " ", (q.get("question") or "").strip().lower())
        for q in await list_questions(case_id, limit=100)
    }
    goal_norm = {
        re.sub(r"\s+", " ", (g.get("statement") or "").strip().lower())
        for g in goals
    }
    dismissed_norm: set[str] = set()
    try:
        from case_engine.outcome_ledger import read_outcomes_pg

        for row in await read_outcomes_pg(mechanism="question_queue", case_id=case_id, limit=30):
            if row.get("outcome") == "hurt":
                st = str((row.get("metadata") or {}).get("question") or "")
                if st:
                    dismissed_norm.add(re.sub(r"\s+", " ", st.strip().lower()))
    except Exception:
        pass

    scored: list[dict[str, Any]] = []
    for cand in candidates:
        norm = re.sub(r"\s+", " ", cand["question"].strip().lower())
        if norm in existing_norm or norm in goal_norm or norm in dismissed_norm:
            continue
        ev = cand["ev"] * _objective_overlap(cand["question"], objective)
        scored.append({**cand, "score": round(ev, 4)})
    scored.sort(key=lambda c: -c["score"])

    # --- 3. queue the best for delivery (silence is legitimate) ---------
    raised: list[dict[str, Any]] = []
    for cand in scored[: max(0, int(max_questions))]:
        try:
            q = await create_question(
                case_id=case_id,
                question=cand["question"],
                reason=cand["reason"],
                scope=cand["scope"],
                trigger=cand["trigger"],
                assumption=cand["assumption"],
                consequence=cand["consequence"],
                recipient=cand["recipient"],
                answerability=cand["answerability"],
                expected_value=round(min(cand["score"], 1.0), 3),
                urgency="high" if cand["score"] >= 0.6 else "normal",
                created_by="ice",
            )
            raised.append(q)
        except Exception as exc:
            logger.debug("proactive_inquiry_probe queue write skipped: %s", exc)

    return {
        "case_id": case_id,
        "intent_slots_filled": profile.get("summary", {}).get("slots_filled"),
        "candidates_considered": len(candidates),
        "candidates_suppressed": len(candidates) - len(scored),
        "raised": [
            {
                "question_id": q["question_id"],
                "question": q["question"],
                "recipient": q["recipient"],
                "expected_value": q["expected_value"],
                "urgency": q["urgency"],
            }
            for q in raised
        ],
        "note": (
            "Questions enter the case's delivery queue; the briefing and "
            "ice_list_open_questions surface them. Works before any "
            "repository exists."
        ),
    }


def _clean_trim(text: str, limit: int) -> str:
    """Trim text cleanly at a sentence or word boundary without cutting mid-word."""
    s = re.sub(r"\s+", " ", (text or "").strip())
    if len(s) <= limit:
        return s
    cut = s[:limit]
    for sep in (". ", "? ", "! "):
        idx = cut.rfind(sep)
        if idx >= limit // 2:
            return cut[: idx + 1].strip()
    sp = cut.rfind(" ")
    if sp >= limit // 2:
        return cut[:sp].rstrip(" ,;:-") + "..."
    return cut.rstrip()


async def commonsense_workflow_probe(
    case_id: str,
    repo: Optional[str] = None,
    max_questions: int = 2,
) -> dict[str, Any]:
    """Ask practical 'what happens when...' workflow/operational questions from project context.

    Uses developer-authored Charter goals (filtering out proposal noise), reads past
    dismissed (`hurt`) outcomes from outcome_ledger, and verifies candidate questions against
    RepoIntel code snippets before surfacing them as `open_question` (`ice_proposal`) nodes.
    """
    from case_engine.case import get_case
    from case_engine.goals import create_goal, list_goals
    from case_engine.llm import _call_llm_json
    from case_engine.exceptions import LLMUnavailableError

    case_obj = await get_case(case_id)
    if not repo and getattr(case_obj, "title", "").startswith("RepoIntel: "):
        repo = case_obj.title.split("RepoIntel: ", 1)[1].strip()

    existing_goals = await list_goals(case_id, include_superseded=False)
    existing_norm = {
        re.sub(r"\s+", " ", (g.get("statement") or "").strip().lower())
        for g in existing_goals
    }
    charter_goals = [
        g for g in existing_goals
        if g.get("origin") in ("developer_statement", "developer_confirmed")
        and ((g.get("priority") or 3) <= 2 or g.get("kind") in ("constraint", "decision", "goal"))
    ] or [
        g for g in existing_goals
        if (g.get("priority") or 3) <= 2 or g.get("kind") in ("constraint", "decision", "goal")
    ]
    charter_lines = [
        f"- [{g.get('kind')}] {g.get('statement', '')[:160]}"
        for g in charter_goals[:8]
    ]

    dismissed_lines: list[str] = []
    try:
        from case_engine.outcome_ledger import read_outcomes_pg
        for row in await read_outcomes_pg(mechanism="commonsense_probe", case_id=case_id, limit=20):
            if row.get("outcome") == "hurt":
                st = str((row.get("metadata") or {}).get("statement") or "")
                if st:
                    dismissed_lines.append(st[:100])
    except Exception:
        pass

    repo_summary = ""
    client = _safe_repo_client(repo=repo)
    if client:
        try:
            findings = await client.find_findings(repo or client.repo, severity="critical")
            gaps = await client.list_gaps(repo or client.repo) if hasattr(client, "list_gaps") else []
            f_txt = "; ".join(str(f.get("message") or "")[:80] for f in (findings or [])[:4])
            g_txt = "; ".join(str(g.get("message") or "")[:80] for g in (gaps or [])[:4])
            repo_summary = f"Critical findings: {f_txt or 'none'}. Gaps: {g_txt or 'none'}."
        except Exception:
            pass

    prompt = (
        "You are a practical, skeptical engineer reviewing this project from a real user's perspective.\n"
        f"Project case: {getattr(case_obj, 'title', case_id)} — {getattr(case_obj, 'objective', '')[:220]}\n"
        "Charter & developer goals:\n" + ("\n".join(charter_lines) or "(none)") + "\n"
        + (f"Codebase signals: {repo_summary}\n" if repo_summary else "")
        + (f"Avoid repeating dismissed angles: {'; '.join(dismissed_lines[:4])}\n" if dismissed_lines else "")
        + "Ask up to 3 concise (<= 220 chars each), commonsense 'what happens when...' questions that "
        "reveal missing automation, duplicate/coalescing bugs, manual ID friction, silent failures, "
        "crash/reboot issues, or risky blind spots (NOT generic SaaS boilerplate).\n"
        'Return JSON ONLY: {"questions": [{"question": "...", "rationale": "... (<= 200 chars)"}]}'
    )

    created: list[dict[str, Any]] = []
    skipped_already_handled = 0
    verify_attempted = 0
    verify_unavailable = 0
    try:
        data = await _call_llm_json(
            prompt,
            case_id=case_id,
            operation="commonsense_workflow_probe",
            temperature=0.2,
        )
        for item in (data or {}).get("questions") or []:
            if len(created) >= max_questions:
                break
            q = _clean_trim(str(item.get("question") or ""), 240)
            if not q:
                continue
            q_norm = re.sub(r"\s+", " ", q.lower())
            if q_norm in existing_norm:
                continue

            rat = _clean_trim(str(item.get("rationale") or "commonsense workflow probe"), 220)
            # 2-step Answer-Before-You-Ask via RepoIntel code search.
            # Integration repair 2026-12-09 (found by the collaborator review):
            # the call passed top_k=, but the client contract is limit= — so
            # verification ALWAYS raised TypeError and the bare except swallowed
            # it: every question surfaced unverified while looking checked.
            # Now: the right contract, the sync client off the event loop, and
            # failures VISIBLE (counted + annotated) — never presented as
            # verified, never silently skipped.
            if client and hasattr(client, "search_code"):
                try:
                    _sc = client.search_code
                    if inspect.iscoroutinefunction(_sc):
                        hits = await _sc(q[:120], repo_id=repo, limit=2)
                    else:
                        hits = await asyncio.to_thread(_sc, q[:120], repo, 2)
                    verify_attempted += 1
                    snippets = [
                        f"{h.get('file_path', '?')}:{h.get('line_start', '?')} — {str(h.get('snippet') or h.get('content') or '')[:180]}"
                        for h in (hits or [])[:2]
                    ]
                    if snippets:
                        ver = await _call_llm_json(
                            f"Question: {q}\nCode snippets:\n" + "\n".join(snippets)
                            + '\nIs this already handled in the code or a confirmed gap? Return JSON ONLY: '
                            '{"status": "already_handled"|"confirmed_gap"|"needs_user", "citation": "file:line", "note": "<=160 chars"}',
                            case_id=case_id,
                            operation="commonsense_verify_code",
                            temperature=0.1,
                        )
                        if isinstance(ver, dict):
                            st = str(ver.get("status") or "").lower()
                            if st == "already_handled":
                                skipped_already_handled += 1
                                continue
                            if st == "confirmed_gap" and ver.get("citation"):
                                cit = str(ver["citation"])[:60]
                                note = _clean_trim(str(ver.get("note") or rat), 160)
                                rat = _clean_trim(f"[verified in {cit}] {note}", 220)
                            else:
                                verify_unavailable += 1
                                rat = _clean_trim(f"[unverified: judge inconclusive] {rat}", 240)
                        else:
                            verify_unavailable += 1
                            rat = _clean_trim(f"[unverified: judge unavailable] {rat}", 240)
                    else:
                        verify_unavailable += 1
                        rat = _clean_trim(f"[unverified: no code hits] {rat}", 240)
                except Exception as exc:
                    verify_unavailable += 1
                    logger.warning(
                        "commonsense code-verify unavailable (case %s, repo %r): %s", case_id, repo, exc,
                    )
                    rat = _clean_trim(f"[unverified: code search failed] {rat}", 240)

            existing_norm.add(q_norm)
            g = await create_goal(
                case_id=case_id,
                statement=q,
                kind="open_question",
                clarity_level=2,
                origin="ice_proposal",
                rationale=rat,
                metadata={"source": "commonsense_probe"},
            )
            if "[verified in " in rat:
                try:
                    from case_engine.knowledge import record_card
                    await record_card(
                        kind="insight",
                        title=f"Commonsense workflow gap: {q[:80]}",
                        content=f"{q} — {rat}",
                        topic=str(repo or case_id)[:120],
                        source="commonsense_probe",
                        home_store={"goal_id": g["goal_id"]},
                        case_id=case_id,
                    )
                except Exception:
                    pass
            created.append(g)
            # §5.4 priority 3 — generating is not asking: every surfaced
            # question also enters the case's delivery queue with its
            # reason and routing, so the briefing (and any agent reading
            # it) is guaranteed to see it.
            try:
                from case_engine.questions import create_question

                await create_question(
                    case_id=case_id,
                    question=q,
                    reason=rat,
                    scope="workflow/operations",
                    trigger="commonsense workflow probe",
                    recipient="agent" if client else "user",
                    answerability="tool" if client else "user",
                    expected_value=0.5,
                    urgency="normal",
                    created_by="ice",
                    source_goal_id=g["goal_id"],
                )
            except Exception:
                pass  # the goal node remains; the queue is delivery, not truth
    except LLMUnavailableError:
        pass
    except Exception as exc:
        logger.debug("commonsense_workflow_probe skipped: %s", exc)

    return {
        "case_id": case_id,
        "repo": repo,
        "created": created,
        "count": len(created),
        "skipped_already_handled": skipped_already_handled,
        "verify_attempted": verify_attempted,
        "verify_unavailable": verify_unavailable,
    }
