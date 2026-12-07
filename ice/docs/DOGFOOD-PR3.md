# PR-3 dogfooding — ICE used on itself

Ran at 2026-12-07T18:22:19.072034+00:00 · self-case `case_d4cbfe0d06da`

## 1. The self-case has real content
6 goals (the finishing programme, provenance-recorded), 7 audit findings as evidence.

## 2. The probes on ICE's own objective
The pre-repo interviewer asked:
- How would we know "PR-5 hardening backlog" worked — what observable evidence would confirm it, and what would falsify it?
- How would we know "PR-4 common-sense question bank Q1-Q9" worked — what observable evidence would confirm it, and what would falsify it?
- How would we know "PR-3 dogfooding: the project used on itself" worked — what observable evidence would confirm it, and what would falsify it?
- How would we know "PR-2 stress testing ST1-ST8" worked — what observable evidence would confirm it, and what would falsify it?
- How would we know "PR-1 measurement completion: the 9 Unknowns + layer-3 ablations" worked — what observable evidence would confirm it, and what would falsify it?

The commonsense probe asked:
- The case recorded "Reconciliation/goal-evidence matching is keyword-plus-semantic coverage;" on 2026-12-07, but the case has moved since (latest: 2026-12-07 18:21:39). Which is true now?

## 3. Self-exam with a known answer
Known answer: the two fresh-DB defects are fixed (e5ed27f) — and the defects being FIXED means current code is clean. 
Run status: `checked_clean`, angle `outcome_flatline`, referee verdict `external_state_consistent` (the scoped referee checked the case's own claims/contradictions state — no repo was passed, and the offline RepoIntel mock is unavailable by design, so no repo confirmation is claimed). The referee's word is final here — never a fake confirmation. (The mechanism-level referee check ran in E1: 6/6 defects detected, 0 false positives.)

## 4. The ecology laws on ICE's own claims
Active claims: 20 (extracted this run: 0). Patterns formed: 0 (none yet — needs 3+ similar claims). Curiosities: 0. Zero patterns is the CORRECT verdict here: the audit's findings are distinct topics and the law refuses to cluster dissimilar claims (the positive path — 3+ similar claims DO form a Pattern — is unit-tested in test_centralisation.py::test_cluster_similar_forms_and_rejects).

## 5. The briefing as the session gate
Briefing: 434 words vs the 439-word full dump — context saved 0.011. needs_you items: 3.

## 6. The real user decisions in the ONE queue
- [ ] Merge and push timing
- [ ] The two orphaned modules (S5)
- [ ] dhriti's 5 commits (PLAN §10 Q2)
- [ ] Untracked benchmark JSONs (PLAN §10 Q4)
- [ ] DEC6 PDF deletion (PLAN §10 Q8)

Raw record: benchmark/results/dogfood_pr3_20261207T182219Z/report.json

What this measures (intention 9): tokens/context saved per session, defects the system found in itself (2 by the harness; E1 now proves the detection layer catches that class — 6/6), briefings that changed a decision.