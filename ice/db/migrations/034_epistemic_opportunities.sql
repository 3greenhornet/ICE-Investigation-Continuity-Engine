-- 034_epistemic_opportunities.sql — CI-1A: the single noticing record.
--
-- The CI programme's law (COLLABORATIVE_INTELLIGENCE_PLAN §3 CI-1A): every
-- noticing lands in ONE store, where attention, self-exam, discovery and
-- the briefing can all see it. Before this table the Project Observer
-- built "workspace candidates" that no attention pass ever collected
-- (the consumed=0 defect the external review found 2026-12-09) — a
-- candidate dict returned to an API caller is not a consumed noticing.
--
-- Lifecycle: observation -> classification -> significance -> (assumptions,
-- alternatives, discriminating_test) -> outcome -> lesson_ref. Resolutions
-- graduate to knowledge cards (lesson_ref); items that need a human go to
-- the request queue; nothing here duplicates the question protocol (a
-- raised QUESTION is still a question — this record is what was NOTICED,
-- with its epistemic state).
--
-- Dedup contract: one OPEN (or needs_human) row per (case, observation
-- text). Re-noticing the same thing while it is open is a no-op at the
-- API layer, enforced by the partial unique index below.

CREATE TABLE IF NOT EXISTS epistemic_opportunities (
    opp_id        BIGSERIAL PRIMARY KEY,
    case_id       TEXT NOT NULL,
    origin        TEXT NOT NULL,
    observation   TEXT NOT NULL,
    obs_digest    TEXT NOT NULL,
    classification TEXT NOT NULL DEFAULT 'opportunity'
                  CHECK (classification IN
                    ('defect', 'missing_capability', 'risk', 'opportunity',
                     'contradiction', 'architectural_concern')),
    significance  REAL NOT NULL DEFAULT 0.3,
    evidence      JSONB,
    assumptions   JSONB,
    discriminating_test TEXT,
    outcome       TEXT NOT NULL DEFAULT 'open'
                  CHECK (outcome IN
                    ('open', 'confirmed', 'falsified', 'needs_human',
                     'dismissed')),
    outcome_at    TIMESTAMPTZ,
    outcome_note  TEXT,
    lesson_ref    TEXT,
    observed_seq  BIGINT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_epistemic_open_digest
    ON epistemic_opportunities (case_id, obs_digest)
    WHERE outcome IN ('open', 'needs_human');

CREATE INDEX IF NOT EXISTS ix_epistemic_case_outcome
    ON epistemic_opportunities (case_id, outcome);

CREATE INDEX IF NOT EXISTS ix_epistemic_case_origin
    ON epistemic_opportunities (case_id, origin);
