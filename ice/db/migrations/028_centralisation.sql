-- =====================================================================
-- 028_centralisation.sql — PLAN.md §5.0: one memory, one outcome
-- signal, one queue. "Centralise the signal and the index, not the
-- code": learners stay separate algorithms; they share the outcome
-- signal, the knowledge index and the request queue.
--
--   Part A: outcome_ledger (Postgres) — the shared append-only outcome
--           record with the full §5.0 provenance chain
--           (need -> source (+version) -> result -> insight -> action
--           -> outcome helped/neutral/hurt, who judged). The JSONL
--           file (case_engine/outcome_ledger.py, 2026-12-03) becomes
--           the no-DB degraded-mode fallback; Postgres is primary.
--           This fixes the exact failure mode §5.0 names for JSON
--           state: per-process, multi-worker unsafe.
--   Part B: knowledge_cards — the one knowledge index. Paper cards,
--           code cards, insights, lessons, patterns and interests in
--           ONE card format, each pointing at its home store
--           (library.db row, repointel file:line, ICE claim/question
--           id). The index references; it does not copy. Dedupe key =
--           (source, content hash, extractor version) — §5.0 item 5.
--   Part C: request_queue — ONE queue for everything that needs a yes
--           or help: question delivery, paper download, repo clone,
--           run code, Lab change, help-wanted for an agent,
--           needs-you for the user. Rows REFERENCE their source object
--           (source_type + source_id) rather than duplicating content;
--           the question protocol (027) keeps its own lifecycle table
--           and this queue is its delivery surface.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Part A — outcome_ledger (the shared outcome signal)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS outcome_ledger (
    ledger_id       TEXT PRIMARY KEY,
    ts              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    mechanism       TEXT NOT NULL,
    case_id         TEXT REFERENCES cases(case_id) ON DELETE CASCADE,
    target_key      TEXT NOT NULL,
    outcome         TEXT NOT NULL CHECK (outcome IN ('helped', 'neutral', 'hurt')),
    delta           DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    cost            INTEGER NOT NULL DEFAULT 0,
    judged_by       TEXT NOT NULL DEFAULT 'system',
    -- §5.0 provenance chain: need -> source -> result -> insight -> action -> outcome
    need            TEXT,
    source          TEXT,
    source_version  TEXT,
    result_ref      TEXT,
    insight_ref     TEXT,
    action_ref      TEXT,
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS idx_outcome_ledger_mechanism
    ON outcome_ledger(mechanism, ts DESC);
CREATE INDEX IF NOT EXISTS idx_outcome_ledger_case
    ON outcome_ledger(case_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_outcome_ledger_target
    ON outcome_ledger(target_key, ts DESC);

-- ---------------------------------------------------------------------
-- Part B — knowledge_cards (the one knowledge index; §5.0 item 2)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS knowledge_cards (
    card_id          TEXT PRIMARY KEY,
    kind             TEXT NOT NULL CHECK (kind IN
                       ('insight', 'lesson', 'pattern', 'interest',
                        'paper_card', 'code_card')),
    title            TEXT NOT NULL,
    content          TEXT NOT NULL,
    topic            TEXT,
    -- §5.0 item 5: dedupe before work. Key = (source, content hash,
    -- extractor version); record_card() upserts on this key and bumps
    -- seen_count instead of duplicating (the evidence-coalescing
    -- contract applied to knowledge).
    dedupe_key       TEXT NOT NULL UNIQUE,
    source           TEXT,
    extractor_version TEXT NOT NULL DEFAULT 'v0',
    content_hash     TEXT NOT NULL,
    seen_count       INTEGER NOT NULL DEFAULT 1,
    -- The index references; it does not copy. home_store points at the
    -- row's home ({"store": "library.db", "ref": "..."} etc.).
    home_store       JSONB NOT NULL DEFAULT '{}'::jsonb,
    case_id          TEXT REFERENCES cases(case_id) ON DELETE CASCADE,
    status           TEXT NOT NULL DEFAULT 'active'
                       CHECK (status IN ('active', 'superseded')),
    -- provenance: the §5.0 chain that produced this card
    provenance       JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_knowledge_cards_kind
    ON knowledge_cards(kind, status);
CREATE INDEX IF NOT EXISTS idx_knowledge_cards_topic
    ON knowledge_cards(topic, status);
CREATE INDEX IF NOT EXISTS idx_knowledge_cards_case
    ON knowledge_cards(case_id, kind);

-- ---------------------------------------------------------------------
-- Part C — request_queue (one queue; §5.0 item 4)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS request_queue (
    request_id      TEXT PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN
                       ('question', 'paper_download', 'repo_clone',
                        'run_code', 'lab_change', 'help_wanted',
                        'needs_user')),
    case_id         TEXT REFERENCES cases(case_id) ON DELETE CASCADE,
    -- The queue references its source object; it does not copy content.
    source_type     TEXT,
    source_id       TEXT,
    title           TEXT NOT NULL,
    detail          TEXT,
    priority        DOUBLE PRECISION CHECK (priority IS NULL OR (priority >= 0 AND priority <= 1)),
    urgency         TEXT NOT NULL DEFAULT 'normal'
                      CHECK (urgency IN ('low', 'normal', 'high')),
    status          TEXT NOT NULL DEFAULT 'open'
                      CHECK (status IN ('open', 'approved', 'rejected',
                                        'done', 'expired')),
    requested_by    TEXT NOT NULL DEFAULT 'ice',
    decided_by      TEXT,
    decided_at      TIMESTAMPTZ,
    decision_note   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_request_queue_open
    ON request_queue(status, urgency DESC, priority DESC);
CREATE INDEX IF NOT EXISTS idx_request_queue_case
    ON request_queue(case_id, status);
CREATE INDEX IF NOT EXISTS idx_request_queue_source
    ON request_queue(source_type, source_id);
