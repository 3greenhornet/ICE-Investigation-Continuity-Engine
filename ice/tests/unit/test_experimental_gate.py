"""The merge of 2026-12-09 keeps new, untested behaviour off by default."""
import pytest

pytestmark = pytest.mark.unit


def test_everything_off_by_default(monkeypatch):
    monkeypatch.delenv("ICE_EXPERIMENTAL", raising=False)
    import case_engine.autopilot as ap
    from case_engine.experimental import FEATURES, enabled

    assert not any(enabled(n) for n in FEATURES)
    blocked = {k.name for k in ap.KNOWLEDGE_SOURCES if not ap._experimental_ok(k.name)}
    assert blocked == {n.split(".", 1)[1] for n in FEATURES if n.startswith("autopilot.")}


def test_self_exam_keeps_tested_angles_by_default(monkeypatch):
    monkeypatch.delenv("ICE_EXPERIMENTAL", raising=False)
    from case_engine import self_exam

    assert "socratic_guide" not in self_exam._available_angles()


def test_all_and_comma_list(monkeypatch):
    from case_engine.experimental import enabled

    monkeypatch.setenv("ICE_EXPERIMENTAL", "all")
    assert enabled("autopilot.consolidate")
    monkeypatch.setenv("ICE_EXPERIMENTAL", "autopilot.consolidate, drives.interest_boost")
    assert enabled("autopilot.consolidate") and enabled("drives.interest_boost")
    assert not enabled("autopilot.problemogenesis")


def test_every_gated_mechanism_exists():
    import case_engine.autopilot as ap
    from case_engine.experimental import FEATURES

    names = {k.name for k in ap.KNOWLEDGE_SOURCES}
    for n in FEATURES:
        if n.startswith("autopilot."):
            assert n.split(".", 1)[1] in names, n
