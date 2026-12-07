-- 024_agent_provenance.sql — agent goal provenance + acceptance trail (idempotent).
--
-- ECOSYSTEM_VISION.md §5.3 gap 4 (verified 2026-12-07): "Goal provenance
-- lacks an agent origin … A Claude-suggested goal can be stored as if the
-- user said it. Need to separate: who created it, where the information
-- came from, inferred / proposed / confirmed, and whether the user
-- accepted it."
--
-- This migration adds that separation to project_goals:
--   origin gains 'agent_proposal' — a goal created by an external agent
--     (Claude, Copilot, Antigravity, …). 'ice_proposal' stays ICE's own;
--     'agent_proposal' names a DIFFERENT machine author, so attribution
--     survives even when several agents propose in the same case.
--   creator        who authored the row: 'user' by default, or the agent
--     identity ('claude', 'copilot', 'antigravity', 'ice', …). The
--     epistemic category (origin) and the author (creator) are orthogonal:
--     the user can record an agent's idea as their own statement, and an
--     agent can record the user's words verbatim — both stay traceable.
--   info_source    where the information came from (free text: 'user
--     message 2026-12-07', 'RepoIntel finding crit-12', 'chat with
--     Claude', …). Optional.
--   user_accepted_at  NULL until the user explicitly accepts an
--     agent/ICE-proposed goal (the only promotion path to a confirmed,
--     active commitment — set by set_goal_status with decided_by='user').
--
-- Additive columns only; existing rows keep their meaning:
--   creator defaults to 'user' (every pre-existing row was written from
--   user-facing paths), info_source/user_accepted_at stay NULL.

ALTER TABLE project_goals ADD COLUMN IF NOT EXISTS creator TEXT NOT NULL DEFAULT 'user';
ALTER TABLE project_goals ADD COLUMN IF NOT EXISTS info_source TEXT;
ALTER TABLE project_goals ADD COLUMN IF NOT EXISTS user_accepted_at TIMESTAMPTZ;

-- origin vocabulary gains 'agent_proposal'. The CHECK constraint from 021
-- is replaced (same name, new domain). Old origins keep their meaning.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'project_goals_origin_check'
    ) THEN
        ALTER TABLE project_goals DROP CONSTRAINT project_goals_origin_check;
    END IF;
    ALTER TABLE project_goals
        ADD CONSTRAINT project_goals_origin_check
        CHECK (origin IN (
            'developer_statement', 'developer_confirmed', 'ice_inference',
            'ice_proposal', 'repo_observation', 'agent_proposal'
        ));
EXCEPTION
    WHEN duplicate_object THEN NULL;  -- already migrated
END $$;

-- A goal that claims user acceptance must have been accepted by someone:
-- user_accepted_at can only be set on rows whose origin was promoted to
-- developer_confirmed, or on agent/ICE proposals explicitly accepted.
-- (Enforced in case_engine (set_goal_status) — the DB keeps the trail, the
-- engine owns the policy, so supersession flows keep working.)

CREATE INDEX IF NOT EXISTS idx_project_goals_creator
    ON project_goals(case_id, creator);
CREATE INDEX IF NOT EXISTS idx_project_goals_unaccepted_proposals
    ON project_goals(case_id)
    WHERE user_accepted_at IS NULL
      AND origin IN ('agent_proposal', 'ice_proposal', 'ice_inference');
