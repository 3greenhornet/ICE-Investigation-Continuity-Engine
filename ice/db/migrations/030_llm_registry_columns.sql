-- 030_llm_registry_columns.sql — model registry visibility in the ledger
-- (PR-5, backlog §2.1-3).
--
-- source `model` stays a free string (it is the audit trail of what the
-- provider actually reported). Two new columns carry the registry's
-- canonical view so calibration can group correctly and version drift
-- becomes VISIBLE instead of silently mixing models:
--   canonical_model — registry canonical name (case_engine.model_registry)
--   model_registered — FALSE for strings the registry has never seen
--                     (drift signal, never a rejection)

ALTER TABLE llm_ledger ADD COLUMN IF NOT EXISTS canonical_model TEXT;
ALTER TABLE llm_ledger ADD COLUMN IF NOT EXISTS model_registered BOOLEAN;

CREATE INDEX IF NOT EXISTS idx_llm_ledger_canonical
    ON llm_ledger(canonical_model);
