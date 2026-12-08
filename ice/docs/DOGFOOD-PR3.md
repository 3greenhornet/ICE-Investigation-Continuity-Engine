# PR-3 dogfooding — ICE used on itself

Ran at 2026-12-07T19:46:24.463175+00:00 · self-case `case_a288ea6d7cad`

## 1. The self-case has real content
6 goals (the finishing programme, provenance-recorded), 7 audit findings as evidence.

## 2. The probes on ICE's own objective
The pre-repo interviewer asked:
- What problem is the project actually solving (why is it being built)?
- Which decisions are still open? Which alternatives were considered?
- What outcome does the developer want — what would make the first version genuinely useful?
- Who are the intended users and what should they be able to achieve?
- What hard constraints exist (tech, time, resources, environment)?

## 3. Self-exam with a known answer
Known answer: the two fresh-DB defects are fixed (e5ed27f) — and the defects being FIXED means current code is clean. 
Run status: `checked_clean`, angle `code_reality`, referee verdict `external_state_consistent` (the scoped referee checked the case's own claims/contradictions state — no repo was passed, and the offline RepoIntel mock is unavailable by design, so no repo confirmation is claimed). The referee's word is final here — never a fake confirmation. (The mechanism-level referee check ran in E1: 6/6 defects detected, 0 false positives.)

## 4. The ecology laws on ICE's own claims
Active claims: 26 (extracted this run: 7). Patterns formed: 0 (none yet — needs 3+ similar claims). Curiosities: 0. Zero patterns is the CORRECT verdict here: the audit's findings are distinct topics and the law refuses to cluster dissimilar claims (the positive path — 3+ similar claims DO form a Pattern — is unit-tested in test_centralisation.py::test_cluster_similar_forms_and_rejects).

## 5. The briefing as the session gate
Briefing: 434 words vs the 493-word full dump — context saved 0.12. needs_you items: 3.

## 6. The real user decisions in the ONE queue
- [ ] Merge and push timing
- [ ] The two orphaned modules (S5)
- [ ] dhriti's 5 commits (PLAN §10 Q2)
- [ ] Untracked benchmark JSONs (PLAN §10 Q4)
- [ ] DEC6 PDF deletion (PLAN §10 Q8)

Raw record: benchmark/results/dogfood_pr3_20261207T194624Z/report.json

What this measures (intention 9): tokens/context saved per session, defects the system found in itself (2 by the harness; E1 now proves the detection layer catches that class — 6/6), briefings that changed a decision.