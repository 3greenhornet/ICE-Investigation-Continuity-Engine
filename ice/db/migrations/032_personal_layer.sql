-- 032_personal_layer.sql — the personal cognitive layer's foundations
-- (GAP-ACCOUNTING §G: "foundations only" -> shipped foundations).
--
-- The audit's honest split: the personal layer (cross-case personal
-- memory, preference / metapreference records, PAHF feedback) is a
-- programme keyed on a person identity model — and the identity model
-- was the blocker (CONSOLIDATION §2.1-1: "one implicit operator").
--
-- This migration ships the minimal, honest core:
--   person_identity   — the operator registry. The default row
--                       (person_id='default') IS the implicit operator
--                       the system already assumes; making it a row
--       (a) keys cross-case memory without inventing multi-tenancy,
--       (b) gives 'who approved this?' a real answer, and
--       (c) leaves the multi-user product decision exactly where the
--           audit left it (§2.1-1: open, needs a product decision).
--   preference_records — durable statements of what the person wants,
--                       with provenance (who said it, where), polarity
--                       (preference / aversion / metapreference),
--                       scope (global or one project), supersession
--                       chains (never delete — the goal system's rule),
--                       and an outcome link so the ledger can later
--                       judge whether honoring it helped.
--
-- Both tables are written ONLY through case_engine (four-plane rule).

CREATE TABLE IF NOT EXISTS person_identity (
    person_id   TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    is_default  BOOLEAN NOT NULL DEFAULT FALSE,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- The implicit operator, made explicit (idempotent).
INSERT INTO person_identity (person_id, display_name, is_default, metadata)
VALUES ('default', 'The Operator', TRUE,
        '{"note": "the implicit single operator ICE already assumes; multi-user is an open product decision (CONSOLIDATION 2.1-1)"}'::jsonb)
ON CONFLICT (person_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS preference_records (
    pref_id      TEXT PRIMARY KEY,
    person_id    TEXT NOT NULL DEFAULT 'default'
                 REFERENCES person_identity(person_id) ON DELETE CASCADE,
    kind         TEXT NOT NULL CHECK (kind IN
                 ('preference', 'aversion', 'metapreference')),
    statement    TEXT NOT NULL,
    scope        TEXT NOT NULL DEFAULT 'global' CHECK (scope IN
                 ('global', 'case', 'project')),
    scope_id     TEXT,                -- case_id / project name when scoped
    origin       TEXT NOT NULL CHECK (origin IN
                 ('user_statement', 'user_confirmed', 'ice_inference')),
    source_ref   JSONB NOT NULL DEFAULT '{}'::jsonb,  -- where it was said
    superseded_by TEXT,               -- supersession chain (never delete)
    outcome_refs TEXT[] NOT NULL DEFAULT '{}',        -- ledger ids judging it
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_prefs_person_active
  ON preference_records(person_id)
  WHERE superseded_by IS NULL;
CREATE INDEX IF NOT EXISTS idx_prefs_scope ON preference_records(scope, scope_id);
