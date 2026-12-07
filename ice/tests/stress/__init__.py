"""tests/stress — the PR-2 chaos harness (audit §6, ST1-ST8).

Each file is one audit scenario with the audit's own pass criterion as
its assertions. The whole suite is SKIPPED by default; run with:

    ICE_STRESS=1 DATABASE_URL=... bash scripts/run_stress.sh
"""
