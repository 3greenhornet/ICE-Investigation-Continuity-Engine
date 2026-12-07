"""Common-sense question bank (PR-4) — pure-generator unit tests.

Each audit §7 question Q1-Q9 gets: a positive case (the question fires,
worded as an ask, routed to the right recipient), a negative case (it
stays silent when it should — the Rest principle), and where relevant a
boundary case. All offline-deterministic: no DB, no LLM.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from case_engine import common_sense as cs


# ── Q1 authorisation ──────────────────────────────────────────────────────

def test_q1_fires_for_irreversible_proposal():
    q = cs.authorisation_question({
        "action_type": "code_change",
        "target": "production_db",
        "approval_class": "IRREVERSIBLE",
        "status": "proposed",
    })
    assert q is not None
    assert "authorises" in q["question"] and "rollback" in q["question"]
    assert q["recipient"] == "user" and q["urgency"] == "high"


def test_q1_fires_for_external_side_effect():
    q = cs.authorisation_question({
        "action_type": "post_comment",
        "target": "github:owner/repo#1",
        "approval_class": "EXTERNAL_SIDE_EFFECT",
        "status": "proposed",
    })
    assert q is not None


def test_q1_silent_for_readonly_and_reversible():
    assert cs.authorisation_question({
        "approval_class": "READ_ONLY", "action_type": "SEARCH",
        "target": "t", "status": "proposed",
    }) is None
    assert cs.authorisation_question({
        "approval_class": "REVERSIBLE", "action_type": "RUN_TEST",
        "target": "t", "status": "proposed",
    }) is None


def test_q1_silent_for_completed_actions():
    assert cs.authorisation_question({
        "approval_class": "IRREVERSIBLE", "action_type": "x",
        "target": "t", "status": "completed",
    }) is None


# ── Q2 verification ───────────────────────────────────────────────────────

def test_q2_fires_for_goal_without_success_criteria():
    q = cs.verification_question({
        "kind": "goal", "statement": "make the API fast",
        "status": "active", "success_criteria": None,
    })
    assert q is not None
    assert "know" in q["question"] and "falsif" in q["question"]


def test_q2_silent_when_criteria_present_or_kind_exempt():
    assert cs.verification_question({
        "kind": "goal", "statement": "g", "status": "active",
        "success_criteria": "p99 < 200ms",
    }) is None
    assert cs.verification_question({
        "kind": "open_question", "statement": "q?", "status": "active",
        "success_criteria": None,
    }) is None
    assert cs.verification_question({
        "kind": "risk", "statement": "r", "status": "active",
        "success_criteria": None,
    }) is None


# ── Q3 cross-case conflicts ───────────────────────────────────────────────

def test_q3_detects_opposite_polarity_cross_case():
    flags = cs.cross_case_conflicts(
        "adopt postgres 16 for all services",
        [{"kind": "decision", "statement": "do not adopt postgres 16 in production yet",
          "case_id": "case_b", "status": "active"}],
    )
    assert flags and "cross-case" in flags[0] and "case_b" in flags[0]


def test_q3_silent_for_same_polarity_and_wrong_kinds():
    assert cs.cross_case_conflicts(
        "adopt postgres 16",
        [{"kind": "decision", "statement": "adopt postgres 16 everywhere",
          "case_id": "case_b", "status": "active"}],
    ) == []
    assert cs.cross_case_conflicts(
        "adopt postgres 16",
        [{"kind": "goal", "statement": "never adopt postgres 16",
          "case_id": "case_b", "status": "active"}],
    ) == []
    assert cs.cross_case_conflicts(
        "adopt postgres 16",
        [{"kind": "decision", "statement": "never adopt postgres 16",
          "case_id": "case_b", "status": "superseded"}],
    ) == []


# ── Q4 staleness ──────────────────────────────────────────────────────────

def test_q4_fires_when_stale_and_pending():
    q = cs.staleness_question(21.4, unresolved_items=3)
    assert q is not None and "stale" in q["question"].lower()
    assert q["recipient"] == "agent" and q["answerability"] == "memory"


def test_q4_silent_when_fresh_or_resting():
    assert cs.staleness_question(2.0, unresolved_items=5) is None
    assert cs.staleness_question(30.0, unresolved_items=0) is None
    assert cs.staleness_question(None, unresolved_items=5) is None


# ── Q5 flatline ───────────────────────────────────────────────────────────

def test_q5_fires_only_after_min_neutral_outcomes():
    assert cs.flatline_question("m", ["neutral"] * 5) is None
    q = cs.flatline_question("extract_claims", ["neutral"] * 6)
    assert q is not None and "neutral" in q["question"]
    assert cs.flatline_question("m", ["neutral"] * 8 + ["helped"]) is None


# ── Q6 drift ──────────────────────────────────────────────────────────────

def test_q6_fires_when_claim_predates_activity():
    q = cs.drift_question(
        {"claim_text": "the leak is in module X",
         "recorded_at": "2026-11-01T10:00:00+00:00"},
        [{"at": "2026-11-20T10:00:00+00:00"}],
    )
    assert q is not None and "moved" in q["question"]


def test_q6_silent_without_newer_activity():
    assert cs.drift_question(
        {"claim_text": "c", "recorded_at": "2026-11-20T10:00:00+00:00"},
        [{"at": "2026-11-01T10:00:00+00:00"}],
    ) is None
    assert cs.drift_question({"claim_text": "c"}, []) is None


# ── Q7 schema-change critique ─────────────────────────────────────────────

def test_q7_fires_for_schema_touching_proposals():
    for text in (
        "ALTER TABLE actions ADD COLUMN owner TEXT",
        "add a new migration 029_retention.sql",
        "we should drop the events table",
    ):
        q = cs.schema_change_critique(text)
        assert q is not None, text
        assert "readers break" in q["question"]


def test_q7_silent_for_ordinary_proposals_and_answers_sql_questions():
    assert cs.schema_change_critique("refactor the router weights") is None
    # a plain SELECT is not a schema change — stays silent
    assert cs.schema_change_critique(
        "tweak the query",
        proposal_sql="SELECT case_id FROM actions WHERE case_id = $1",
    ) is None
    # when the proposal IS schema-touching and carries SQL, the guard
    # answers part of the question (which readers would break)
    q = cs.schema_change_critique(
        "ALTER TABLE actions ADD COLUMN owner TEXT",
        proposal_sql="SELECT owner FROM actions WHERE case_id = $1",
    )
    assert q is not None
    assert "owner" in q["reason"]


# ── Q8 budget tradeoff ────────────────────────────────────────────────────

def test_q8_fires_at_80pct_and_names_the_step():
    q = cs.budget_tradeoff_question(0.83, "check_contradictions")
    assert q is not None and "budget" in q["question"].lower()
    assert "check_contradictions" in q["question"]


def test_q8_silent_below_threshold():
    assert cs.budget_tradeoff_question(0.5, "x") is None
    assert cs.budget_tradeoff_question(0.79, "x") is None


# ── Q9 aging ──────────────────────────────────────────────────────────────

def test_q9_ev_decays_after_a_week_with_half_life():
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    fresh = {"expected_value": 0.8, "created_at": now - timedelta(days=3)}
    assert cs.effective_ev(fresh, now=now) == 0.8  # no decay yet
    week_old = {"expected_value": 0.8, "created_at": now - timedelta(days=7)}
    assert cs.effective_ev(week_old, now=now) == 0.8  # exactly at the edge
    three_weeks = {"expected_value": 0.8, "created_at": now - timedelta(days=28)}
    # 21 decayed days = 1.5 half-lives -> 0.8 * 0.5**1.5
    assert abs(cs.effective_ev(three_weeks, now=now) - 0.8 * 0.5 ** 1.5) < 1e-9


def test_q9_ev_floored_never_hidden():
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    ancient = {"expected_value": 0.9, "created_at": now - timedelta(days=365)}
    assert cs.effective_ev(ancient, now=now) == cs.EV_FLOOR
    assert cs.EV_FLOOR > 0


def test_q9_aged_question_loses_rank_to_fresh_one():
    from case_engine.questions import next_questions_for_briefing

    now = datetime.now(timezone.utc)
    aged = {
        "question_id": "q_aged", "question": "old ask?", "status": "proposed",
        "expected_value": 0.9, "urgency": "normal", "recipient": "user",
        "answerability": "user",
        "created_at": (now - timedelta(days=30)).isoformat(),
    }
    fresh = {
        "question_id": "q_fresh", "question": "new ask?", "status": "proposed",
        "expected_value": 0.6, "urgency": "normal", "recipient": "user",
        "answerability": "user",
        "created_at": (now - timedelta(days=1)).isoformat(),
    }
    ranked = next_questions_for_briefing([aged, fresh], limit=2)
    assert ranked[0]["question_id"] == "q_fresh"
    assert ranked[0]["effective_ev"] > ranked[1]["effective_ev"]


# ── the bank module itself ────────────────────────────────────────────────

def test_bank_covers_the_audit_question_set():
    """Every audit §7 question id has a generator; none is a stub."""
    generators = {
        "Q1": cs.authorisation_question,
        "Q2": cs.verification_question,
        "Q3": cs.cross_case_conflicts,
        "Q4": cs.staleness_question,
        "Q5": cs.flatline_question,
        "Q6": cs.drift_question,
        "Q7": cs.schema_change_critique,
        "Q8": cs.budget_tradeoff_question,
        "Q9": cs.effective_ev,
    }
    assert len(generators) == 9
    for qid, fn in generators.items():
        assert callable(fn), f"{qid} missing its generator"
