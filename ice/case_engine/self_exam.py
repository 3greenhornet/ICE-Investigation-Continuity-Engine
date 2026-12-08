"""case_engine/self_exam.py — Step 2: Guide-turned-inward self-examination with an external referee.

Generates diverse probe doubts (via Thompson sampling over probe angles) about ICE's leading
hypothesis, code assumptions, or goal state, then settles EVERY doubt against an external
referee (Postgres evidence/claims/contradictions or RepoIntel code graph/findings).
Unconfirmed doubts are discarded cleanly; confirmed discrepancies become tracked gaps.
"""
from __future__ import annotations

import asyncio
import logging
import os
import random
from pathlib import Path
from typing import Any, Optional

from case_engine.atomic_file import write_json

logger = logging.getLogger(__name__)

ANGLES: tuple[str, ...] = (
    "assumption_check",
    "counter_prediction",
    "code_reality",
    "stale_or_gap",
    "outcome_flatline",
)

BANDIT_PATH = Path(
    os.getenv(
        "ICE_SELF_EXAM_STATE",
        str(Path(__file__).resolve().parent.parent / "data" / "self_exam.json"),
    )
)


def build_probe_doubt(
    angle: str,
    leading_statement: Optional[str] = None,
    open_gaps: Optional[list] = None,
    recent_doubts: Optional[list[str]] = None,
) -> str:
    """Formulate a specific, non-repeating doubt grounded in current case state."""
    target = (leading_statement or "the current leading assumption").strip()[:140]
    gap_hint = ""
    if open_gaps:
        g0 = open_gaps[0]
        gap_txt = getattr(g0, "needed_evidence", None) or (g0.get("needed_evidence") if isinstance(g0, dict) else "")
        if gap_txt:
            gap_hint = f" (open gap: {str(gap_txt)[:80]})"
    templates = {
        "assumption_check": f"Does '{target}' actually rest on direct observations rather than model inference?{gap_hint}",
        "counter_prediction": f"If '{target}' is false, what active contradiction or counter-prediction remains untested?{gap_hint}",
        "code_reality": f"Does the indexed codebase actually match '{target}', or are there scoped critical findings against it?{gap_hint}",
        "stale_or_gap": f"Has the codebase moved past the commit where '{target}' was grounded?{gap_hint}",
        "outcome_flatline": (
            "Which mechanism has run most often lately with every measured "
            "outcome 'neutral' — and is it doing anything? (measure, then "
            "keep or remove)"
        ),
    }
    doubt = templates.get(angle, f"Verify '{target}' against external state.{gap_hint}")
    if recent_doubts and doubt in recent_doubts:
        doubt = f"[re-verify] {doubt}"
    return doubt
def self_exam_enabled() -> bool:
    return os.getenv("ICE_SELF_EXAM", "1").strip().lower() not in ("0", "false", "no", "off")


def _load_bandit() -> dict[str, list[float]]:
    import json

    try:
        data = json.loads(BANDIT_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {k: list(v) for k, v in data.items() if isinstance(v, list) and len(v) == 2}
    except (OSError, ValueError):
        pass
    return {a: [1.0, 1.0] for a in ANGLES}


def _save_bandit(stats: dict[str, list[float]]) -> None:
    BANDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    write_json(BANDIT_PATH, stats, indent=1)


def select_probe_angle(
    explicit: Optional[str] = None,
    stats: Optional[dict[str, list[float]]] = None,
) -> str:
    """Pick a diverse probe angle via Thompson sampling unless explicitly requested.

    ``stats`` lets the async caller pass LEDGER-derived Beta statistics
    (§5.0: one reward signal). Without it, the JSON file remains the
    fallback cache — environments without a reachable ledger keep working.
    """
    if explicit and explicit in ANGLES:
        return explicit
    bandit = stats if stats is not None else _load_bandit()
    best_angle = ANGLES[0]
    best_draw = -1.0
    for angle in ANGLES:
        a, b = bandit.get(angle, [1.0, 1.0])
        draw = random.betavariate(max(0.1, a), max(0.1, b))
        if draw > best_draw:
            best_draw = draw
            best_angle = angle
    return best_angle


async def ledger_bandit_stats() -> Optional[dict[str, list[float]]]:
    """§5.0 repair (2026-12-09): the angle-selection reward now comes from
    the shared outcome ledger instead of a private file. Each self_exam
    ledger row (helped / neutral / hurt) becomes one Beta observation for
    its target_key angle; cross-case by design (which angle FINDS issues
    in general). Returns None when the ledger is empty or unreachable —
    the caller then falls back to the file cache."""
    try:
        from case_engine.outcome_ledger import read_outcomes_pg
        rows = await read_outcomes_pg(mechanism="self_exam", limit=200)
    except Exception:
        return None
    if not rows:
        return None
    out: dict[str, list[float]] = {}
    for r in rows:
        key = str(r.get("target_key") or "").strip()
        if not key or key not in ANGLES:
            continue
        a, b = out.get(key, [1.0, 1.0])
        if str(r.get("outcome") or "") == "helped":
            out[key] = [a + 1.0, b]
        else:  # neutral / hurt: the angle did not surface a real issue
            out[key] = [a, b + 1.0]
    return out or None


def _update_bandit(angle: str, found_issue: bool) -> dict[str, list[float]]:
    # The file is only the FALLBACK cache now; the ledger read
    # (ledger_bandit_stats) is the primary reward path. Keeping both in
    # sync costs one write per cycle and preserves offline operation.
    stats = _load_bandit()
    a, b = stats.get(angle, [1.0, 1.0])
    stats[angle] = [a + (1.0 if found_issue else 0.0), b + (0.0 if found_issue else 1.0)]
    _save_bandit(stats)
    return stats


async def _check_external_referee(
    case_id: str,
    angle: str,
    repo: Optional[str] = None,
) -> dict[str, Any]:
    """Check case claims/contradictions/predictions and RepoIntel for real discrepancies."""
    from case_engine.claim import get_claims_for_case
    from case_engine.contradiction import get_active_contradictions
    from case_engine.hypothesis import get_current_version, list_hypotheses_for_case
    from case_engine.information_gap import list_gaps_for_case

    claims = [c for c in await get_claims_for_case(case_id) if c.status == "ACTIVE"]
    hyps = await list_hypotheses_for_case(case_id)
    contradictions = await get_active_contradictions(case_id)
    open_gaps = await list_gaps_for_case(case_id, resolved=False)

    leading = None
    leading_conf = 0.0
    if hyps:
        scored = []
        for h in hyps:
            v = await get_current_version(h.hypothesis_id)
            scored.append((v.confidence if v else 0.0, h))
        leading_conf, leading = max(scored, key=lambda x: x[0])

    # Referee 1: RepoIntel code ground truth (must relate to the doubt / leading claim / active goals)
    if angle == "code_reality" and repo:
        try:
            from case_engine.goals import list_goals
            from case_engine.repointel_client import RepoIntelClient

            client = RepoIntelClient(repo=repo)
            if client.is_available:
                active_goals = []
                try:
                    active_goals = [g for g in await list_goals(case_id, include_superseded=False) if g.get("status") == "active"]
                except Exception:
                    pass
                scope_texts = [leading.statement] if leading is not None else []
                scope_texts.extend(g.get("statement", "") for g in active_goals[:5])
                scope_texts.extend(c.statement for c in claims[:5])
                scope_blob = " ".join(scope_texts).lower()

                query = (leading.statement if leading is not None else (scope_texts[0] if scope_texts else "")).strip()[:240]

                def _query_repointel_sync():
                    if not client.is_available:
                        return [], []
                    rid = client.resolve_repo_id()
                    m_files: list[str] = []
                    if query and hasattr(client, "search_code"):
                        for h in client.search_code(query, repo_id=rid, limit=4) or []:
                            fp = str(h.get("file_path") or h.get("path") or "").strip()
                            if fp and fp not in m_files:
                                m_files.append(fp)
                    cands: list[dict[str, Any]] = []
                    for fp in m_files[:4]:
                        cands.extend(client.get_findings(repo_id=rid, file_path=fp, limit=5) or [])
                    for f in client.get_findings(repo_id=rid, severity="critical", limit=10) or []:
                        fp = str(f.get("file_path") or "")
                        if fp and (fp.lower() in scope_blob or fp in m_files) and f not in cands:
                            cands.append(f)
                    return m_files, cands

                matched_files, candidates = await asyncio.to_thread(_query_repointel_sync)

                tracked_blob = " ".join(gp.needed_evidence for gp in open_gaps).lower()
                relevant = [
                    f for f in candidates
                    if f.get("file_path")
                    and f"{f.get('file_path')}:{f.get('line') or 1}".lower() not in tracked_blob
                    and (
                        f.get("file_path") in matched_files
                        or str(f.get("file_path", "")).lower() in scope_blob
                        or any(tok in scope_blob for tok in str(f.get("message", "")).lower().split() if len(tok) >= 5)
                    )
                ]
                if relevant:
                    f = max(relevant, key=lambda x: 1 if str(x.get("severity", "")).lower() == "critical" else 0)
                    target = f"{f.get('file_path')}:{f.get('line') or 1}"
                    return {
                        "confirmed": True,
                        "referee": "repointel_findings",
                        "target": target,
                        "finding": f"{str(f.get('severity', 'issue')).title()} {f.get('rule_id')} in {target}: {f.get('message', '')[:160]}",
                        "hypothesis_id": leading.hypothesis_id if leading else None,
                    }
        except Exception as exc:
            logger.debug("self_exam RepoIntel referee skipped: %s", exc)

    # Referee 2: Ungrounded or contradicted leading hypothesis
    if leading is not None:
        inferred_only = [
            c for c in claims
            if (getattr(c, "claim_type", "") == "INTERPRETATION" or "[ICE-RepoIntel insight" in c.statement)
        ]
        direct_obs = [
            c for c in claims
            if c not in inferred_only and not c.statement.startswith("[agent_")
        ]
        if angle == "assumption_check" and leading_conf >= 0.7 and len(direct_obs) == 0:
            return {
                "confirmed": True,
                "referee": "evidence_ledger",
                "target": leading.hypothesis_id,
                "finding": (
                    f"Leading hypothesis (conf={leading_conf:.2f}) has {len(direct_obs)} direct observation claims "
                    f"and relies on {len(inferred_only)} model inference(s)."
                ),
                "hypothesis_id": leading.hypothesis_id,
            }
        if angle == "counter_prediction" and contradictions and not open_gaps:
            c0 = contradictions[0]
            return {
                "confirmed": True,
                "referee": "contradictions_table",
                "target": getattr(c0, "contradiction_id", leading.hypothesis_id),
                "finding": (
                    f"{len(contradictions)} active contradiction(s) exist while zero follow-up information gaps "
                    f"are queued to discriminate '{leading.statement[:120]}'."
                ),
                "hypothesis_id": leading.hypothesis_id,
            }

    # Referee 3: Stale commit insights against RepoIntel
    if angle == "stale_or_gap" and repo:
        try:
            from case_engine.collaboration import _repo_freshness, _safe_repo_client

            client = _safe_repo_client(repo=repo)
            if client:
                rid = client.resolve_repo_id()
                cur_sha = _repo_freshness(client, rid).get("commit_hash")
                for c in claims:
                    sc = getattr(c, "scope", None) or {}
                    old_sha = sc.get("commit_hash")
                    if old_sha and cur_sha and old_sha != cur_sha:
                        return {
                            "confirmed": True,
                            "referee": "repointel_commit_head",
                            "target": c.claim_id,
                            "finding": (
                                f"Insight claim {c.claim_id} was grounded at commit {old_sha[:12]}, "
                                f"but repo HEAD is now {cur_sha[:12]}."
                            ),
                            "hypothesis_id": leading.hypothesis_id if leading else None,
                        }
        except Exception as exc:
            logger.debug("self_exam freshness referee skipped: %s", exc)

    return {"confirmed": False, "referee": "external_state_consistent"}


async def run_self_examination(
    case_id: str,
    repo: Optional[str] = None,
    angle: Optional[str] = None,
) -> dict[str, Any]:
    """Run one bounded self-examination cycle settled strictly by external referees."""
    if not self_exam_enabled():
        return {"status": "disabled", "case_id": case_id}

    chosen = select_probe_angle(
        explicit=angle,
        stats=await ledger_bandit_stats(),
    )
    recalled_known: list[dict[str, Any]] = []
    try:
        from case_engine.knowledge import recall_for_need

        recalled_known = await recall_for_need(
            f"self_exam {chosen} {repo or ''}",
            case_id=case_id,
            limit=3,
        )
    except Exception:
        pass

    verdict = await _check_external_referee(case_id, chosen, repo=repo)
    _update_bandit(chosen, bool(verdict.get("confirmed")))

    # Formulate the grounded doubt (avoiding verbatim repeats from outcome ledger + recalled cards).
    recent_doubts: list[str] = [
        str(c.get("title") or c.get("content") or "")[:140]
        for c in recalled_known
        if c.get("title") or c.get("content")
    ]
    try:
        from case_engine.outcome_ledger import read_outcomes_pg

        recent_doubts.extend([
            str((r.get("metadata") or {}).get("doubt") or "")
            for r in await read_outcomes_pg(mechanism="self_exam", case_id=case_id, limit=10)
        ])
    except Exception:
        pass
    doubt = build_probe_doubt(
        chosen,
        leading_statement=verdict.get("target"),
        recent_doubts=recent_doubts,
    )
    try:
        from case_engine.outcome_ledger import record_outcome_pg

        await record_outcome_pg(
            mechanism="self_exam",
            case_id=case_id,
            target_key=chosen,
            outcome="helped" if verdict.get("confirmed") else "neutral",
            delta=1.0 if verdict.get("confirmed") else 0.0,
            cost=0,
            metadata={"referee": verdict.get("referee"), "doubt": doubt},
            need=f"self-examination angle {chosen}",
            source="self_exam",
        )
    except Exception:
        pass

    if not verdict.get("confirmed"):
        return {
            "status": "checked_clean",
            "case_id": case_id,
            "angle": chosen,
            "doubt": doubt,
            "referee": verdict.get("referee"),
            "confirmed_doubt": False,
        }

    from case_engine.information_gap import create_gap

    hids = [verdict["hypothesis_id"]] if verdict.get("hypothesis_id") else []
    gap = await create_gap(
        case_id=case_id,
        needed_evidence=f"[self_exam:{chosen}] {verdict['finding'][:260]}",
        why_needed=f"External referee ({verdict['referee']}) flagged a discrepancy on {verdict.get('target')}",
        discriminating_hypothesis_ids=hids,
        priority=0.78,
    )
    return {
        "status": "doubt_confirmed",
        "case_id": case_id,
        "angle": chosen,
        "doubt": doubt,
        "referee": verdict["referee"],
        "finding": verdict["finding"],
        "gap_id": gap.gap_id,
        "confirmed_doubt": True,
    }
