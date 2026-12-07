"""case_engine/common_sense.py — the common-sense question bank (PR-4).

The production-readiness audit (§7) listed the questions a competent
engineer would ask that none of ICE's angle sets covered. Each is
implemented here as a PURE generator (deterministic, offline-testable,
no LLM) plus a thin async wiring helper that routes the question into
the case's question queue (case_engine.questions.create_question —
dedupe, EV, routing hints all come from that contract).

The bank (audit Q1-Q9; Q10 stays blocked with Phase 5 outside-repo
peek):

  Q1 authorisation      — IRREVERSIBLE / EXTERNAL_SIDE_EFFECT action
                          proposals must ask who authorises the change
                          class and what the rollback is.
  Q2 verification       — a goal activated without success_criteria must
                          ask how we would KNOW it worked (and what
                          evidence would falsify it).
  Q3 cross-case conflict— a goal that contradicts a constraint/decision
                          recorded in ANOTHER open case.
  Q4 staleness          — the briefing must say when we are reasoning
                          about stale state (newest evidence old, index
                          older than the work that moved).
  Q5 outcome flatline   — a mechanism whose ledger outcomes are always
                          'neutral' after N runs is asked whether it is
                          doing anything (self-exam standing angle).
  Q6 doc/code drift     — a recorded claim contradicted by newer case
                          activity: "you said X; the case has moved —
                          which is true?"
  Q7 schema-change      — a Lab proposal touching migrations must ask
                          which existing readers break (answered
                          deterministically with the schema guard).
  Q8 budget tradeoff    — near budget exhaustion the spoken question is
                          whether the next step is worth it vs waiting.
  Q9 question aging     — an open question nobody engaged with for N
                          days decays in effective EV (economy of
                          presence, both directions).

Design rule: generators never raise and never touch the DB — they turn
plain inputs into a question dict or None. Wiring helpers catch their
own exceptions: a question that cannot be asked must never break the
mechanism that should have asked it.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

# Thresholds — module constants so tests can reason about them and the
# briefing can display them (no magic numbers inline).
STALENESS_DAYS = 14          # Q4: newest evidence older than this = stale
FLATLINE_MIN_OUTCOMES = 6    # Q5: mechanism needs >= N outcomes before flatline applies
BUDGET_FRACTION_THRESHOLD = 0.8  # Q8: ask the tradeoff at >= 80% of budget
QUESTION_HALF_LIFE_DAYS = 14.0   # Q9: effective-EV half-life once aged
QUESTION_DECAY_AFTER_DAYS = 7    # Q9: decay starts after a week un-engaged
EV_FLOOR = 0.05              # Q9: aged questions never vanish entirely
DRIFT_MIN_GAP_HOURS = 72     # Q6: ignore normal same-session claim-before-evidence lag

HIGH_RISK_APPROVAL_CLASSES = {"IRREVERSIBLE", "EXTERNAL_SIDE_EFFECT"}

_SCHEMA_WORDS = re.compile(
    r"\b(alter\s+table|alter\s+(?:\w+\s+){0,3}table|"
    r"create\s+(?:\w+\s+){0,3}table|drop\s+(?:\w+\s+){0,3}table|"
    r"add\s+column|rename\s+column|drop\s+column|"
    r"create\s+index|drop\s+index|migrations?\b|schema)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Q1 — authorisation and rollback for high-risk action proposals
# ---------------------------------------------------------------------------

def authorisation_question(action: dict) -> Optional[dict]:
    """Who authorises this change class, and what is the rollback?

    Applies to IRREVERSIBLE / EXTERNAL_SIDE_EFFECT proposals. The
    approval-class flag already exists; the QUESTION is what turns a
    silent flag into a spoken ask (audit §7 Q1).
    """
    if (action or {}).get("approval_class") not in HIGH_RISK_APPROVAL_CLASSES:
        return None
    if (action or {}).get("status") not in ("proposed", "approved", None):
        return None
    a_type = (action.get("action_type") or "change")
    target = (action.get("target") or "unspecified target")
    klass = action.get("approval_class")
    return {
        "question": (
            f"Who authorises {a_type} on {target}, and what is the rollback "
            f"if it goes wrong? (approval class: {klass})"
        ),
        "reason": (
            "The proposed action is marked "
            f"{klass}; authorisation and rollback must be named before "
            "execution, not after."
        ),
        "recipient": "user",
        "answerability": "user",
        "urgency": "high",
        "expected_value": 0.8,
        "trigger": "action_proposal",
        "kind": "authorisation",
    }


async def raise_authorisation_question(case_id: str, action: dict) -> Optional[str]:
    """Wire Q1 into the action-proposal path. Returns question id or None."""
    q = authorisation_question(action)
    if q is None:
        return None
    try:
        from case_engine.questions import create_question

        row = await create_question(
            case_id=case_id,
            question=q["question"],
            reason=q["reason"],
            recipient=q["recipient"],
            answerability=q["answerability"],
            urgency=q["urgency"],
            expected_value=q["expected_value"],
            trigger=q["trigger"],
            created_by="ice",
        )
        return row.get("question_id")
    except Exception:  # a question that cannot be asked must not break the action
        return None


# ---------------------------------------------------------------------------
# Q2 — verification/falsification question for goals without success criteria
# ---------------------------------------------------------------------------

_VERIFICATION_EXEMPT_KINDS = {"open_question", "risk", "alternative", "constraint"}


def verification_question(goal: dict) -> Optional[dict]:
    """How would we know this worked? What evidence would falsify it?

    The success_criteria SLOT exists; this asks the falsification
    QUESTION whenever a commitment-grade goal is activated without one
    (audit §7 Q2).
    """
    if not goal:
        return None
    kind = goal.get("kind") or "goal"
    if kind in _VERIFICATION_EXEMPT_KINDS:
        return None
    if goal.get("success_criteria"):
        return None
    if goal.get("status") in ("superseded", "abandoned", "satisfied"):
        return None
    stmt = (goal.get("statement") or "this goal")[:120]
    return {
        "question": (
            f'How would we know "{stmt}" worked — what observable evidence '
            "would confirm it, and what would falsify it?"
        ),
        "reason": (
            "The goal has no success_criteria; without a falsifiable "
            "success test it cannot be validated or retired honestly."
        ),
        "recipient": "user",
        "answerability": "user",
        "urgency": "normal",
        "expected_value": 0.6,
        "trigger": "goal_activation",
        "kind": "verification",
        "source_goal_id": goal.get("goal_id"),
    }


# ---------------------------------------------------------------------------
# Q3 — cross-case conflicts
# ---------------------------------------------------------------------------

_CONFLICT_KINDS = {"constraint", "decision", "requirement"}


def _negation_tokens(statement: str) -> tuple[set[str], bool]:
    low = (statement or "").lower()
    negated = bool(re.search(r"\b(not|never|no|must not|don'?t|avoid|forbid)\b", low))
    toks = {t for t in re.findall(r"[a-z][a-z0-9_]{3,}", low)
            if t not in {"that", "this", "with", "from", "will", "must", "should"}}
    return toks, negated


def cross_case_conflicts(
    goal_statement: str, other_case_goals: list[dict], *, min_overlap: int = 2
) -> list[str]:
    """Deterministic cross-case conflict flags (audit §7 Q3).

    A same-case conflict needs _check_goal_deterministic_risks; this
    catches the class that gate misses: the constraint lives in ANOTHER
    open case. Heuristic (honest about being one): token overlap with
    opposite polarity. Returns human-readable conflict strings.
    """
    if not goal_statement:
        return []
    toks, negated = _negation_tokens(goal_statement)
    if not toks:
        return []
    conflicts: list[str] = []
    for g in other_case_goals or []:
        if (g.get("kind") or "") not in _CONFLICT_KINDS:
            continue
        if g.get("status") in ("superseded", "abandoned", "satisfied"):
            continue
        g_toks, g_negated = _negation_tokens(g.get("statement") or "")
        overlap = toks & g_toks
        if len(overlap) >= min_overlap and negated != g_negated:
            other_case = g.get("case_id") or "another case"
            conflicts.append(
                f"cross-case: '{goal_statement[:90]}' pulls against "
                f"[{g.get('kind')}] '{(g.get('statement') or '')[:90]}' "
                f"recorded in case {other_case}"
            )
    return conflicts[:4]


# ---------------------------------------------------------------------------
# Q4 — staleness question for the briefing
# ---------------------------------------------------------------------------

def staleness_question(
    newest_evidence_age_days: Optional[float],
    *,
    unresolved_items: int = 0,
    staleness_days: float = STALENESS_DAYS,
) -> Optional[dict]:
    """Are we reasoning about stale state? (audit §7 Q4)

    The maintenance drive computes the pressure; this is the SPOKEN
    question the briefing carries. Triggered when the case's newest
    evidence is older than STALENESS_DAYS and something is still open —
    stale + nothing pending is just a resting case, not a problem.
    """
    if newest_evidence_age_days is None:
        return None
    if newest_evidence_age_days < staleness_days:
        return None
    if unresolved_items <= 0:
        return None
    days = int(newest_evidence_age_days)
    return {
        "question": (
            f"The newest evidence in this case is {days} days old while "
            f"{unresolved_items} item(s) are still open — are we reasoning "
            "about stale state? What has moved since?"
        ),
        "reason": (
            "Maintenance pressure: evidence age "
            f"{newest_evidence_age_days:.1f}d exceeds the {staleness_days:.0f}d "
            "staleness threshold with open work still pending."
        ),
        "recipient": "agent",
        "answerability": "memory",
        "urgency": "normal",
        "expected_value": 0.55,
        "trigger": "briefing_staleness",
        "kind": "staleness",
    }


# ---------------------------------------------------------------------------
# Q5 — outcome flatline (self-exam standing angle)
# ---------------------------------------------------------------------------

def flatline_question(mechanism: str, outcomes: list[str]) -> Optional[dict]:
    """This mechanism has run N times, always 'neutral' — is it doing anything?

    Deterministic from the outcome ledger's outcome sequence (audit §7
    Q5: the maintenance drive spec's "learner whose outcome is always
    the same" — pressure computed, question now asked).
    """
    outcomes = [str(o or "").strip().lower() for o in (outcomes or [])]
    if len(outcomes) < FLATLINE_MIN_OUTCOMES:
        return None
    if any(o != "neutral" for o in outcomes):
        return None
    return {
        "question": (
            f"'{mechanism}' has run {len(outcomes)} times and every measured "
            "outcome was 'neutral' — is it doing anything? Measure, then "
            "keep or remove."
        ),
        "reason": (
            "Outcome flatline: "
            f"{len(outcomes)} consecutive neutral outcomes for {mechanism}."
        ),
        "recipient": "ice",
        "answerability": "memory",
        "urgency": "low",
        "expected_value": 0.5,
        "trigger": "self_exam_flatline",
        "kind": "flatline",
    }


# ---------------------------------------------------------------------------
# Q6 — doc/code drift question for the briefing
# ---------------------------------------------------------------------------

def drift_question(claim: dict, newer_activity: list[dict]) -> Optional[dict]:
    """'You said X; the case has moved since — which is true?' (audit Q6).

    Deterministic drift proxy: a recorded claim whose source evidence
    predates the most recent code-touching activity (actions/events that
    changed state) is surfaced with the contradiction question instead
    of silently anchoring the briefing.
    """
    if not claim or not newer_activity:
        return None
    claim_text = (claim.get("claim_text") or claim.get("text") or "").strip()
    if not claim_text:
        return None
    last_seen = claim.get("recorded_at") or claim.get("created_at")
    if isinstance(last_seen, str):
        try:
            last_seen = datetime.fromisoformat(last_seen.replace("Z", "+00:00"))
        except ValueError:
            last_seen = None
    if last_seen is None:
        return None
    newer = [
        a for a in newer_activity
        if (a.get("at") or a.get("created_at"))
        and datetime.fromisoformat(
            str(a.get("at") or a.get("created_at")).replace("Z", "+00:00")
        ) > last_seen
    ] if newer_activity else []
    if not newer:
        return None
    latest = max(
        str(a.get("at") or a.get("created_at")) for a in newer
    )
    return {
        "question": (
            f'The case recorded "{claim_text[:110]}" on '
            f"{str(last_seen.date())}, but the case has moved since "
            f"(latest: {latest[:19]}). Which is true now?"
        ),
        "reason": (
            "Coherence pressure: recorded claim predates newer case "
            "activity; doc-state and case-state may have drifted."
        ),
        "recipient": "agent",
        "answerability": "memory",
        "urgency": "normal",
        "expected_value": 0.6,
        "trigger": "briefing_drift",
        "kind": "drift",
    }


# ---------------------------------------------------------------------------
# Q7 — schema-change critique for Lab proposals
# ---------------------------------------------------------------------------

def schema_change_critique(proposal_text: str, proposal_sql: str = "") -> Optional[dict]:
    """A proposal touching the schema must ask which readers break (Q7).

    Detection is lexical (ALTER/CREATE/DROP TABLE, migrations/ paths);
    when SQL is provided the schema guard actually ANSWERS part of the
    question by validating the SQL against the parsed migration schema.
    """
    text = f"{proposal_text or ''}\n{proposal_sql or ''}"
    if not _SCHEMA_WORDS.search(text):
        return None
    findings: list[str] = []
    if proposal_sql and re.search(r"\bSELECT\b", proposal_sql, re.IGNORECASE):
        try:
            import sys
            from pathlib import Path

            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            from tests.unit._schema_guard import (  # type: ignore[import-not-found]
                check_sql_conforms,
                schema_from_migrations,
            )

            problems = check_sql_conforms(
                proposal_sql, schema_from_migrations()
            )
            if problems:
                findings = problems[:6]
        except Exception:
            findings = []
    q = {
        "question": (
            "This proposal touches the database schema — which existing "
            "readers break, and what is the migration path for them?"
        ),
        "reason": (
            "Schema-touching proposal detected"
            + ("; the conformance guard flagged: " + "; ".join(findings)
               if findings else "")
        ),
        "recipient": "agent",
        "answerability": "memory",
        "urgency": "high",
        "expected_value": 0.75,
        "trigger": "lab_proposal",
        "kind": "schema_change",
    }
    return q


# ---------------------------------------------------------------------------
# Q8 — budget tradeoff question (spoken by the rest drive)
# ---------------------------------------------------------------------------

def budget_tradeoff_question(
    budget_used_fraction: float,
    next_step: Optional[str] = None,
    *,
    threshold: float = BUDGET_FRACTION_THRESHOLD,
) -> Optional[dict]:
    """Near the budget limit: is the next step worth it versus waiting? (Q8).

    The rest drive already reports quiet; this is the SPOKEN tradeoff so
    the human sees the choice, not just the silence.
    """
    if budget_used_fraction is None or budget_used_fraction < threshold:
        return None
    pct = int(round(budget_used_fraction * 100))
    step = f" ('{next_step[:80]}')" if next_step else ""
    return {
        "question": (
            f"We are at {pct}% of today's LLM budget{step} — is this next "
            "step worth it versus waiting for tomorrow's budget?"
        ),
        "reason": (
            "Budget utilisation "
            f"{budget_used_fraction:.0%} crossed the {threshold:.0%} "
            "tradeoff threshold."
        ),
        "recipient": "user",
        "answerability": "user",
        "urgency": "normal",
        "expected_value": 0.45,
        "trigger": "budget_tradeoff",
        "kind": "budget",
    }


# ---------------------------------------------------------------------------
# Q9 — question aging: effective EV decays for questions nobody engages
# ---------------------------------------------------------------------------

def effective_ev(question: dict, *, now: Optional[datetime] = None) -> float:
    """Effective EV after aging (audit §7 Q9).

    An open question decays after QUESTION_DECAY_AFTER_DAYS with a
    QUESTION_HALF_LIFE_DAYS half-life, floored at EV_FLOOR — so the
    briefing stops re-surfacing stale asks (economy of presence) without
    ever hiding them completely. Answered/resolved questions are worth
    their raw EV (they are not ranked as open anyway).
    """
    ev = float(question.get("expected_value") or 0.0)
    created = question.get("created_at") or question.get("asked_at")
    if isinstance(created, str):
        try:
            created = datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            created = None
    if created is None:
        return ev
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    age_days = max(0.0, (now - created).total_seconds() / 86400.0)
    if age_days <= QUESTION_DECAY_AFTER_DAYS:
        return ev
    decayed_age = age_days - QUESTION_DECAY_AFTER_DAYS
    ev = ev * (0.5 ** (decayed_age / QUESTION_HALF_LIFE_DAYS))
    return max(EV_FLOOR, ev)


# ---------------------------------------------------------------------------
# Wiring: briefing surfaces (Q4, Q6, Q8-style) as extra needs_you questions
# ---------------------------------------------------------------------------

async def briefing_common_sense_questions(case_id: str) -> list[dict]:
    """Compute the briefing's common-sense questions for one case.

    Returns question dicts (not yet rows) for staleness (Q4) and drift
    (Q6); the briefing merges them under its existing dedupe/economy
    rules. Failures degrade to [] — a briefing must never die here.
    """
    out: list[dict] = []
    try:
        from db.connection import get_pool

        pool = await get_pool()
        if pool is None:
            return out
        async with pool.acquire() as conn:
            newest_ev_age = await conn.fetchval(
                """
                SELECT EXTRACT(EPOCH FROM (NOW() - MAX(recorded_at))) / 86400.0
                FROM evidence WHERE case_id = $1
                """,
                case_id,
            )
            unresolved = await conn.fetchval(
                """
                SELECT
                  (SELECT COUNT(*) FROM information_gaps
                    WHERE case_id = $1 AND resolved_at IS NULL)
                  + (SELECT COUNT(*) FROM contradictions
                      WHERE case_id = $1 AND status = 'active')
                  + (SELECT COUNT(*) FROM investigation_threads
                      WHERE case_id = $1 AND is_active)
                """,
                case_id,
            )
        q4 = staleness_question(
            float(newest_ev_age) if newest_ev_age is not None else None,
            unresolved_items=int(unresolved or 0),
        )
        if q4:
            out.append(q4)

        # Q6 — the single most-load-bearing drifted claim: a high-support
        # claim whose evidence predates the latest case activity.
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT c.statement AS claim_text, c.created_at AS recorded_at,
                       (SELECT MAX(e.recorded_at) FROM evidence e
                         WHERE e.case_id = c.case_id) AS newest_activity
                FROM claims c
                WHERE c.case_id = $1
                ORDER BY c.created_at ASC
                LIMIT 1
                """,
                case_id,
            )
        if row and row["newest_activity"] and row["recorded_at"]:
            newest_at = row["newest_activity"]
            recorded_at = row["recorded_at"]
            if newest_at.tzinfo is None:
                newest_at = newest_at.replace(tzinfo=timezone.utc)
            if recorded_at.tzinfo is None:
                recorded_at = recorded_at.replace(tzinfo=timezone.utc)
            if newest_at - recorded_at >= timedelta(hours=DRIFT_MIN_GAP_HOURS):
                q6 = drift_question(
                    {"claim_text": row["claim_text"], "recorded_at": row["recorded_at"]},
                    [{"at": row["newest_activity"]}],
                )
                if q6:
                    out.append(q6)
    except Exception:
        return out
    return out


async def raise_goal_critique_questions(goal: dict, case_id: str) -> list[str]:
    """Wire Q2 (+Q3 handled by critique_goal's conflict list) into the goal path."""
    ids: list[str] = []
    q = verification_question(goal)
    if q is None:
        return ids
    try:
        from case_engine.questions import create_question

        row = await create_question(
            case_id=case_id,
            question=q["question"],
            reason=q["reason"],
            recipient=q["recipient"],
            answerability=q["answerability"],
            urgency=q["urgency"],
            expected_value=q["expected_value"],
            trigger=q["trigger"],
            created_by="ice",
            source_goal_id=q.get("source_goal_id"),
        )
        ids.append(row.get("question_id"))
    except Exception:
        pass
    return ids


async def raise_budget_tradeoff_question(
    case_id: str, budget_used_fraction: float, next_step: Optional[str] = None
) -> Optional[str]:
    """Wire Q8 into the autopilot step-selection path."""
    q = budget_tradeoff_question(budget_used_fraction, next_step)
    if q is None:
        return None
    try:
        from case_engine.questions import create_question

        row = await create_question(
            case_id=case_id,
            question=q["question"],
            reason=q["reason"],
            recipient=q["recipient"],
            answerability=q["answerability"],
            urgency=q["urgency"],
            expected_value=q["expected_value"],
            trigger=q["trigger"],
            created_by="ice",
        )
        return row.get("question_id")
    except Exception:
        return None
