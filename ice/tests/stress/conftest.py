"""Stress-suite gate: opt-in only (ICE_STRESS=1) — like the eval suite's
key gate, a stress run is deliberate, not ambient."""

import os

import pytest

if os.getenv("ICE_STRESS", "0") != "1":
    pytest.skip(
        "stress suite opt-in only — set ICE_STRESS=1 (needs a live DB; "
        "see scripts/run_stress.sh)",
        allow_module_level=True,
    )
