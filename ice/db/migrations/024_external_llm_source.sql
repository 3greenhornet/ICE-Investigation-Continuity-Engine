-- 024_external_llm_source.sql — EXTERNAL_LLM as its own source type
-- (Part 4 polish, 2026-12-07; closes the honest note "doc Part 2 §12
-- shortcut #8": the source row for an ingested external-LLM analysis was
-- source_type='HUMAN' because adding 'EXTERNAL_LLM' was deferred).
--
-- Idempotent: drops and re-adds the CHECK only when the new value is not
-- yet permitted. Sources created before this migration keep their rows
-- untouched (HUMAN + source_llm on the evidence); only NEW ingests use
-- EXTERNAL_LLM. PROV mapping: the EXTERNAL_LLM source row is the
-- prov:Agent that produced the analysis; metadata.filed_by records the
-- human who brought it in (previously conflated in one HUMAN row).

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'sources_source_type_check'
          AND pg_get_constraintdef(oid) LIKE '%EXTERNAL_LLM%'
    ) THEN
        ALTER TABLE sources DROP CONSTRAINT IF EXISTS sources_source_type_check;
        ALTER TABLE sources
            ADD CONSTRAINT sources_source_type_check
            CHECK (source_type IN
            ('DOCUMENT','TOOL','HUMAN','URL','DATABASE','LOG_FILE',
             'CODE_REPO','EXTERNAL_LLM'));
    END IF;
END $$;
