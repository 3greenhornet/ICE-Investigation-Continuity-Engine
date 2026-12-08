-- 031_adaptive_state.sql — homeostatic drive dynamics + adaptive parameters.
--
-- CONSOLIDATION §2.1/§2.5 + PLAN §5.0 ("move learner state into Postgres
-- over time") + the master directive's dynamic ramp-up calibration.
--
-- Two tables, both written ONLY through case_engine:
--
-- drive_dynamics: per-case homeostatic state for the six drives. Hari's
--   psyche/state.py keeps setpoints + per-drive baselines; ICE computes
--   pressures from case state (drives.py) but had no memory of their
--   TRAJECTORY — satiation was implicit (resolve the contradiction and
--   coherence drops) and there was no velocity (a pressure rising fast
--   armed nothing more than one sitting still). This table stores the
--   exponentially-smoothed pressure, its velocity (current − EMA) and
--   the per-case setpoints, updated by homeostasis.update_drive_dynamics.
--
-- adaptive_params: the system's named tunable parameters WITH measured
--   evidence. Today every threshold is an env var or a module constant
--   (ICE_CONSULT_VOI_MIN=0.35, observer floor 0.5, ...). The empirical
--   sweep harness (benchmarks/param_sweeps.py) derives data-backed
--   operating points; this table is where they land so the running
--   system reads them — env vars become the initial guide, the measured
--   value the operating point (the directive's ramp-up contract).
--   Precedence: user/env override > measured value > default. Bounded:
--   every param carries min/max bounds enforced on write.

CREATE TABLE IF NOT EXISTS drive_dynamics (
    case_id     TEXT PRIMARY KEY REFERENCES cases(case_id) ON DELETE CASCADE,
    pressures   JSONB NOT NULL DEFAULT '{}'::jsonb,   -- smoothed, asymptotic-updated
    velocity    JSONB NOT NULL DEFAULT '{}'::jsonb,   -- current - EMA per drive
    setpoints   JSONB NOT NULL DEFAULT '{}'::jsonb,   -- per-drive homeostatic targets
    history     JSONB NOT NULL DEFAULT '[]'::jsonb,   -- bounded ring of (t, pressures)
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS adaptive_params (
    param_key   TEXT PRIMARY KEY,          -- e.g. 'consult_voi_min'
    value       DOUBLE PRECISION NOT NULL,
    bounds      JSONB NOT NULL,            -- {"min": x, "max": y}
    source      TEXT NOT NULL DEFAULT 'system'
                CHECK (source IN ('default','env','sweep','system','user')),
    evidence    JSONB NOT NULL DEFAULT '{}'::jsonb,  -- the measurement that set it
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_drive_dynamics_updated ON drive_dynamics(updated_at);
