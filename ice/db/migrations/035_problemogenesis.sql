-- 035_problemogenesis.sql — CI-PG: problemogenesis lifecycle + the
-- endogenous runtime's own memory (2026-12-09).
--
-- Extends epistemic_opportunities (034) from a noticing record into the
-- full Generate -> Ground -> Challenge -> Test -> Decide -> Learn
-- lifecycle the collaborator-spirit layer enforces:
--   * generator    — which problemogenesis source produced the row
--                    (G1..G7, 'observer', 'atlas_rule', ...), so the
--                    generator bandit can learn yield per source;
--   * pressure     — the pressure snapshot at generation time (context,
--                    never a ranking input — significance stays the only
--                    ranking weight);
--   * competing    — the challenge step's competing explanations
--                    (no single-explanation collapse; may be NULL while
--                    unchallenged);
--   * challenged_at — when the challenge step ran.
--
-- pg_generator_stats: the bandit's arms. One row per generator; yield is
-- computed from terminal outcomes (confirmed 1.0, needs_human 0.7,
-- falsified 0.4, dismissed 0.0) — volume is never rewarded, so there is
-- no "generated" column to game; suppressed counts are kept separately
-- because a suppression is the originality gate working, not a failure.
--
-- pg_runtime_state: the cognitive runtime's ONLY owned state (key/value).
-- Cursor, cadence, silence streak, last tick decision. The runtime owns
-- nothing else on purpose — attention, noticings and requests stay in
-- their single existing stores.

ALTER TABLE epistemic_opportunities
    ADD COLUMN IF NOT EXISTS generator TEXT,
    ADD COLUMN IF NOT EXISTS pressure   REAL,
    ADD COLUMN IF NOT EXISTS competing  JSONB,
    ADD COLUMN IF NOT EXISTS challenged_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS ix_epistemic_generator
    ON epistemic_opportunities (generator);

CREATE TABLE IF NOT EXISTS pg_generator_stats (
    generator    TEXT PRIMARY KEY,
    confirmed    INTEGER NOT NULL DEFAULT 0,
    needs_human  INTEGER NOT NULL DEFAULT 0,
    falsified    INTEGER NOT NULL DEFAULT 0,
    dismissed    INTEGER NOT NULL DEFAULT 0,
    suppressed   INTEGER NOT NULL DEFAULT 0,
    open_now     INTEGER NOT NULL DEFAULT 0,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pg_runtime_state (
    key        TEXT PRIMARY KEY,
    value      JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
