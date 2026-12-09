"""case_engine/drives.py — the six Hari drives as pressures (PLAN.md §5 G).

Donor: Hari (PRIMITIVES.md, HARI_COGNITIVE_ECOLOGY.md, the oct4doc
learning-progress curiosity). Memory: PLAN §5 G's own critique (the
"wire before add" rows). Own mapping: a project companion's pressures
over ICE's case state.

The rules this module obeys (§5 G, all verifiable):
1. Drives are PRESSURES COMPUTED FROM STATE — no LLM, no thresholds
   pulled from thin air; each formula states its inputs.
2. Drives feed the workspace as pressures; they DO NOT generate tasks
   (the "wire before add" correction — the workspace's competition
   stays the only selector).
3. Learning-progress-gated curiosity: ``curiosity_k = IG_k x g_LP(k)``
   (Hari's formula, first version: IG x learning-progress). ICE pursues
   areas where it is PARTLY right and improving — never where it
   already knows everything (help rate saturates -> gate falls) and
   never where it keeps failing (no progress -> gate falls).
4. Rest / economy of presence ("LLMs try too hard"): when no pressure
   clears its threshold, rest is high and the briefing says so instead
   of inventing work.
5. The scope rule and the no-heuristic-bypass prohibition are enforced
   in consolidation_laws (goal side) and workspace (hierarchy filter).

Satiation (2026-12-03 design) is preserved: a drive whose tension is
resolved returns 0.0 — pressure falls when its tension is resolved.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Optional

logger = logging.getLogger("ice.drives")

# Rest threshold: below this, every other drive counts as quiet. Named,
# not magic — tuning belongs to the outcome ledger once it has volume.
REST_THRESHOLD = 0.20
# Exploration prior for learning progress when a mechanism has NO
# evidence yet (Bayesian honesty: unknown != bad; worth one try).
LP_PRIOR_UNSEEN = 0.3
# An unexplained-claim mass coefficient for curiosity's IG term.
IG_UNEXPLAINED_WEIGHT = 0.10


def compute_maintenance(
    aged_threads: int,
    pending_actions: int,
    stale_goals: int,
    unchanged_evidence_days: float,
) -> float:
    """Integrity pressure (§5 G drive 3: maintenance).

    Rises with investigation threads whose debt aged, actions proposed
    but not decided, active goals not touched in a long time, and a
    case whose evidence stopped changing (nothing new learned). Satiates
    to 0.0 when the case is maintained.
    """
    pressure = (
        0.30 * min(3, aged_threads) / 3.0
        + 0.30 * min(3, pending_actions) / 3.0
        + 0.20 * min(3, stale_goals) / 3.0
        + 0.20 * min(14.0, max(0.0, unchanged_evidence_days)) / 14.0
    )
    return round(min(1.0, pressure), 3)


def compute_curiosity(
    gap_priorities: list[float],
    learning_progress: Optional[float],
    unexplained_claims: int = 0,
) -> float:
    """Learning-progress-gated curiosity (§5 G drive 4).

    ``curiosity_k = IG_k x g_LP(k)`` — Hari's oct4doc formula, first
    version per the plan ("IG x g_LP"). IG comes from the case's open
    gap priorities (each gap was priority-scored at creation) plus the
    unexplained-claim mass. g_LP is the helped-rate of the mechanisms
    that would investigate those gaps (from the shared outcome ledger,
    Bayesian-shrunk); with no evidence yet it falls back to the
    exploration prior (worth one try, not a blank cheque).
    """
    if not gap_priorities and unexplained_claims == 0:
        return 0.0  # satiated: nothing unexplained, no open gaps
    lp = LP_PRIOR_UNSEEN if learning_progress is None else max(0.0, min(1.0, learning_progress))
    ig = max(gap_priorities or [0.0])
    ig = max(ig, min(1.0, IG_UNEXPLAINED_WEIGHT * unexplained_claims))
    return round(min(1.0, ig * lp), 3)


def compute_care(
    user_goal_count: int,
    question_helped_rate: Optional[float],
    question_hurt_rate: Optional[float],
) -> float:
    """Weight from what the user cares about (§5 G drive 5: care).

    Rises with the number of the user's OWN unsatisfied goals (their
    words, not ICE's inference) and with question interactions the user
    found useful; falls when the user dismisses what ICE raises (hurt
    outcomes). The user's attention is the scarce resource being
    respected here, not spent.
    """
    helped = question_helped_rate or 0.0
    hurt = question_hurt_rate or 0.0
    goal_mass = min(1.0, 0.15 * user_goal_count)
    usefulness = max(0.0, helped - hurt)  # net usefulness, never negative
    return round(min(1.0, 0.55 * goal_mass + 0.45 * usefulness), 3)


def compute_rest(pressures: dict[str, float]) -> float:
    """Economy of presence (§5 G drive 6: rest / "LLMs try too hard").

    High rest = every other drive is quiet. The briefing reports rest
    instead of manufacturing urgency; the autopilot's refractory logic
    already knows how to wait.
    """
    others = [v for k, v in pressures.items() if k != "rest"]
    peak = max(others) if others else 0.0
    if peak < REST_THRESHOLD:
        return round(1.0 - peak, 3)
    return 0.0


async def compute_case_drives(case_id: str) -> dict[str, float]:
    """All six drives for one case, computed from state (no LLM).

    coherence + completion keep their existing formulas (workspace.py,
    2026-12-03) — this function calls them rather than duplicating —
    and adds maintenance, curiosity (ledger-gated), care and rest.
    """
    from case_engine.workspace import compute_case_pressures as _legacy

    pressures = dict(await _legacy(case_id))  # coherence, completion
    pressures.setdefault("coherence", 0.0)
    pressures.setdefault("completion", 0.0)

    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        pressures.update({
            "maintenance": 0.0, "curiosity": 0.0, "care": 0.0,
        })
        pressures["rest"] = compute_rest(pressures)
        return pressures

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT
              (SELECT COUNT(*) FROM investigation_threads
                WHERE case_id = $1 AND is_active
                  AND last_progress_at < NOW() - INTERVAL '7 days') AS aged_threads,
              (SELECT COUNT(*) FROM actions
                WHERE case_id = $1 AND status = 'proposed'
                  AND created_at < NOW() - INTERVAL '2 days') AS pending_actions,
              (SELECT COUNT(*) FROM project_goals
                WHERE case_id = $1 AND status = 'active'
                  AND updated_at < NOW() - INTERVAL '14 days') AS stale_goals,
              -- days since the NEWEST evidence (evidence has recorded_at,
              -- not created_at); the oldest item's age would grow forever
              -- even on an active case
              (SELECT COALESCE(extract(EPOCH FROM (NOW() - MAX(recorded_at))) / 86400.0, 0.0)
                 FROM evidence WHERE case_id = $1) AS evidence_age_days,
              (SELECT COALESCE(MAX(priority), 0.0) FROM information_gaps
                WHERE case_id = $1 AND resolved_at IS NULL) AS max_gap_priority,
              (SELECT COUNT(*) FROM project_goals
                WHERE case_id = $1 AND status = 'active'
                  AND origin IN ('developer_statement', 'developer_confirmed')) AS user_goals
            """,
            case_id,
        )

    pressures["maintenance"] = compute_maintenance(
        aged_threads=int(row["aged_threads"] or 0),
        pending_actions=int(row["pending_actions"] or 0),
        stale_goals=int(row["stale_goals"] or 0),
        unchanged_evidence_days=float(row["evidence_age_days"] or 0.0),
    )

    # unexplained claims: the existing deterministic curiosity input
    # (induction.unexplained_observations — claims no active hypothesis
    # covers), not a re-invented SQL approximation.
    try:
        from case_engine.induction import unexplained_observations

        unexplained = await unexplained_observations(case_id)
        unexplained_count = len(unexplained)
    except Exception as exc:
        logger.debug("unexplained scan failed: %s", exc)
        unexplained_count = 0

    # learning progress: the helped-rate of ICE's own investigation
    # mechanisms, from the shared outcome ledger (Bayesian-shrunk).
    lp: Optional[float] = None
    try:
        from case_engine.outcome_ledger import read_outcomes_pg, helped_rate

        rows = await read_outcomes_pg(limit=300)
        lp = helped_rate(
            [r for r in rows if r.get("mechanism") not in ("question_queue",)]
        )
    except Exception as exc:
        logger.debug("curiosity LP read failed: %s", exc)

    pressures["curiosity"] = compute_curiosity(
        gap_priorities=[float(row["max_gap_priority"] or 0.0)],
        learning_progress=lp,
        unexplained_claims=unexplained_count,
    )

    # CI-1B: standing interests amplify curiosity (a promise to keep
    # caring). Bounded (<=1.4x) so a burst of interest cards cannot
    # hijack the drive.
    # Merge 2026-12-09: off until ICE_EXPERIMENTAL enables
    # ``drives.interest_boost`` (case_engine/experimental.py).
    try:
        from case_engine.experimental import enabled
        from case_engine.knowledge import open_interests

        n_interests = len(await open_interests(limit=8)) if enabled("drives.interest_boost") else 0
        if n_interests:
            pressures["curiosity"] = pressures["curiosity"] * min(
                1.4, 1.0 + 0.05 * n_interests
            )
    except Exception as exc:
        logger.debug("interest multiplier skipped: %s", exc)

    q_helped: Optional[float] = None
    q_hurt: Optional[float] = None
    try:
        from case_engine.outcome_ledger import read_outcomes_pg

        q_rows = await read_outcomes_pg(mechanism="question_queue", limit=100)
        if q_rows:
            n = len(q_rows)
            q_helped = sum(1 for r in q_rows if r.get("outcome") == "helped") / n
            q_hurt = sum(1 for r in q_rows if r.get("outcome") == "hurt") / n
    except Exception as exc:
        logger.debug("care question-rate read failed: %s", exc)

    pressures["care"] = compute_care(
        user_goal_count=int(row["user_goals"] or 0),
        question_helped_rate=q_helped,
        question_hurt_rate=q_hurt,
    )

    pressures["rest"] = compute_rest(pressures)

    # Homeostatic write-through (Hari synthesis, 2026-12-08): the
    # pressures are also pushed through the asymptotic update + velocity
    # computation and persisted (migration 031), so a pressure's
    # TRAJECTORY exists — rising tensions outrank stable ones
    # (desire_tension) and the case carries a viability signal
    # (homeostatic_reward). Best-effort: a missing table never breaks
    # the drives.
    if os.getenv("ICE_HOMEOSTASIS_ENABLED", "0").strip().lower() in ("1", "true", "yes", "on"):
        try:
            from case_engine.homeostasis import update_drive_dynamics
            await update_drive_dynamics(case_id, pressures)
        except Exception as exc:
            logger.debug("drive dynamics write-through failed: %s", exc)

    return pressures
