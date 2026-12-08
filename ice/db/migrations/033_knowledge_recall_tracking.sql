-- 033: knowledge recall usage tracking (Collaborative Intelligence pass CI-0).
--
-- The §5.0 memory read path (knowledge.recall_for_need) is the shared read
-- path for consult / self-exam / synthesis / discovery. Until now recalls
-- were INVISIBLE: a card could be stored and never retrieved with no way
-- to tell — the exact 'stored but never retrieved' fragmentation the
-- mechanism-map audit exists to catch. Two columns, no new table.
ALTER TABLE knowledge_cards
    ADD COLUMN IF NOT EXISTS recall_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE knowledge_cards
    ADD COLUMN IF NOT EXISTS last_recalled_at TIMESTAMPTZ;
