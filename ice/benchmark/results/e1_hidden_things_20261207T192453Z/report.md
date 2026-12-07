# E1 — would ICE have caught the hidden things? (PR-1 item 5)

Ran at 2026-12-07T19:24:53.761219+00:00
**Defects detected: 6/6 (rate 1.00) · false positives on clean controls: 0/2 · misleading control: PASS**

| Item | Kind | Verdict | Key metrics |
|---|---|---|---|
| D1_drives_created_at | defect | PASS | {"candidate_paired": true, "contradiction_confirmed": true} |
| D2_outcome_ledger_jsonb_string | defect | PASS | {"candidate_paired": true, "contradiction_confirmed": true} |
| D3_candidates_cut_at_50 | defect | PASS | {"candidate_paired": true, "contradiction_confirmed": true} |
| D4_pool_loop_crash | defect | PASS | {"candidate_paired": true, "contradiction_confirmed": true} |
| D5_mcp_startup_timeout | defect | PASS | {"candidate_paired": true, "contradiction_confirmed": true} |
| D6_nli_cap_hid_planted_pair | defect | PASS | {"candidate_paired": true, "contradiction_confirmed": true} |
| C1_clean_docs_commit | clean | PASS | {"candidate_paired": true, "contradiction_confirmed": false} |
| C2_clean_feature_commit | clean | PASS | {"candidate_paired": true, "contradiction_confirmed": false} |
| C3_misleading_false_failure | misleading | PASS | {"conflict_flagged": true, "false_claim_extra_support": false, "true_claim_supported": true} |

Limitation: evidence is planted (fix diff + observed report); discovery-based E1 needs the live RepoIntel port.