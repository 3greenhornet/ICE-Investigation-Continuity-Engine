-- 029_event_hash_chain.sql — tamper-evident case events (PR-5, backlog §2.3-4).
--
-- case_events is the audit trail everything reconstructs from (replay,
-- counterfactuals, the outcome ledger's provenance chain). It was
-- append-only but MUTABLE by anyone with DB access: a tampered payload
-- was indistinguishable from an honest one.
--
-- Design: each event row carries
--   prev_hash — hash of the previous event in the same case (NULL for the
--               first event: the genesis row), and
--   hash       — sha256(prev_hash || case_id || event_type || event_seq
--               || payload), hex-encoded.
-- Any later edit of a payload or seq breaks every hash after it —
-- verify_event_chain(case_id) walks the chain and reports the first
-- broken link. Rows written before this migration keep NULL hashes and
-- are reported by the verifier as 'unhashed prefix' (never a failure:
-- the chain starts where it starts; retrofitting hashes onto historical
-- rows would itself be forging history).
--
-- Idempotent: safe on warm schemas and fresh databases alike.

ALTER TABLE case_events ADD COLUMN IF NOT EXISTS prev_hash TEXT;
ALTER TABLE case_events ADD COLUMN IF NOT EXISTS hash TEXT;

CREATE INDEX IF NOT EXISTS idx_case_events_hash
    ON case_events(case_id, event_seq) WHERE hash IS NOT NULL;
