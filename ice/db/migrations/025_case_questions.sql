-- 025_case_questions.sql — the question delivery & response protocol.
--
-- ECOSYSTEM_VISION.md §5.3 gap 2 ("Generating ≠ asking: questions are
-- stored but nothing guarantees they reach the user or Claude during
-- work") + §5.4 priority 3 ("a reliable protocol that exchanges
-- questions, answers, evidence and decisions without losing
-- attribution") + §5.5's question record (persistent, traceable,
-- learnable).
--
-- One queue per case. Columns follow §5.5's question record schema:
--   scope          what part of the project the question is about
--   trigger        what made it relevant now
--   question       the question itself (plain language)
--   reason         why it matters
--   evidence       jsonb array of supporting {type, id, note} refs
--   assumption     the assumption it tests
--   consequence    what changes depending on the answer
--   recipient      'user' | 'agent' | 'ice' | 'repointel' | 'external'
--                  (whom to ask — §5.5 "whom to ask" table)
--   answerability  'tool' (a tool can resolve it) | 'memory' (ICE's own
--                  state answers it) | 'user' (intent/preference/authority)
--   expected_value 0-1 — could this change a decision? (never reward
--                  question count — §5.5 measuring rules)
--   urgency        'low' | 'normal' | 'high'
--   status         proposed -> investigating -> awaiting_answer ->
--                  answered -> resolved | deferred | dismissed
--   created_by     'user' | 'ice' | agent identity ('claude', ...) — the
--                  attribution that must never be lost
--   answer / answer_evidence / answered_by — the response side, with its
--                  own attribution; answers may reference evidence ids
--                  (externally attributed evidence per §5.4 exchange)
--   outcome        'helped' | 'neutral' | 'hurt' + outcome_note — the §5.5
--                  stage 8 "resolve and learn" record. Feeding the shared
--                  outcome ledger happens in case_engine (questions.py),
--                  not here — no second learner.

CREATE TABLE IF NOT EXISTS case_questions (
    question_id     TEXT PRIMARY KEY,
    case_id         TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    scope           TEXT,
    trigger         TEXT,
    question        TEXT NOT NULL,
    reason          TEXT,
    evidence        JSONB NOT NULL DEFAULT '[]'::jsonb,
    assumption      TEXT,
    consequence     TEXT,
    recipient       TEXT NOT NULL DEFAULT 'user'
                    CHECK (recipient IN ('user', 'agent', 'ice', 'repointel', 'external')),
    answerability   TEXT NOT NULL DEFAULT 'user'
                    CHECK (answerability IN ('tool', 'memory', 'user')),
    expected_value  REAL CHECK (expected_value IS NULL OR (expected_value >= 0 AND expected_value <= 1)),
    urgency         TEXT NOT NULL DEFAULT 'normal'
                    CHECK (urgency IN ('low', 'normal', 'high')),
    status          TEXT NOT NULL DEFAULT 'proposed'
                    CHECK (status IN (
                        'proposed', 'investigating', 'awaiting_answer',
                        'answered', 'resolved', 'deferred', 'dismissed'
                    )),
    created_by      TEXT NOT NULL DEFAULT 'ice',
    answer          TEXT,
    answer_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    answered_by     TEXT,
    outcome         TEXT CHECK (outcome IS NULL OR outcome IN ('helped', 'neutral', 'hurt')),
    outcome_note    TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_case_questions_open
    ON case_questions(case_id, status);
CREATE INDEX IF NOT EXISTS idx_case_questions_recipient
    ON case_questions(case_id, recipient, status);
CREATE INDEX IF NOT EXISTS idx_case_questions_ev
    ON case_questions(case_id, status, expected_value DESC);
