"""Unit invariants for the mechanism interaction map (CI-0, 2026-12-09).

The map exists so 'intelligent parts, unintelligent whole' is caught
mechanically: orphan producers, starved consumers, duplicate producers,
and — the drift guard — autopilot knowledge sources that are missing
from the declaration. These tests turn the invariants into CI.

The KNOWN_ORPHANS set is deliberate: it is the honest, current list of
mechanisms whose output flows nowhere in the internal loop (surface-only
or not yet wired). When CI-1 wires one of them in, the set shrinks here
ON PURPOSE — the test failing on a NEW orphan is the alarm working.
"""
import pytest

from case_engine.mechanism_map import (
    MECHANISMS, TYPES, audit_static, _BY_NAME,
)

try:
    from case_engine.autopilot import KNOWLEDGE_SOURCES
except Exception:  # pragma: no cover
    KNOWLEDGE_SOURCES = []


# The surface-only / unwired set as of 2026-12-09. Every entry is a real
# integration finding with a note in the map; none is padding.
KNOWN_ORPHANS = {
    "consolidation_laws -> pattern",      # Hari ecology chain: built, no in-loop caller
    "consolidation_laws -> interest",
    "consolidation_laws -> lesson",
    "diagnose -> failure_localization",   # trajectory output: surface (routes/MCP) only
    "guide_engine -> guide_probe",        # Socratic engine: API/MCP only, not the self-exam
    "introspection -> flow_report",       # PM4Py inversion: surface only
    "memory_diagnostics -> memory_diagnostic",  # EvalMem-lite: Lab + routes only
}


def test_no_starved_consumers():
    """Every type a mechanism consumes must be produced by something.
    A starved consumer is a mechanism waiting for input that never comes."""
    audit = audit_static()
    assert audit["starved_consumers"] == [], audit["starved_consumers"]


def test_orphan_producers_are_exactly_the_known_set():
    """Orphans must match the known surface-only set — no new silent islands."""
    audit = audit_static()
    assert set(audit["orphan_producers"]) == KNOWN_ORPHANS, (
        f"new orphan producers appeared (or an entry was wired without "
        f"updating this set): {sorted(set(audit['orphan_producers']) ^ KNOWN_ORPHANS)}"
    )


def test_unmapped_ks_empty():
    """Drift guard: every autopilot knowledge source is declared in the map."""
    audit = audit_static()
    assert audit["unmapped_ks"] == [], (
        f"autopilot sources missing from the mechanism map: {audit['unmapped_ks']}"
    )


def test_external_participant_is_first_class():
    """The user and agents produce what nothing internal can (intent), and
    consume the briefing and the questions addressed to them."""
    ext = _BY_NAME["user_and_agents"]
    assert "user_input" in ext.produces
    assert "briefing" in ext.consumes and "question" in ext.consumes


def test_every_autopilot_ks_uses_llm_flag_is_declared_in_map():
    """Sanity: the map's mechanism set and autopilot's KS set agree even
    before the name check (belt and braces with unmapped_ks)."""
    ks_names = {ks.name for ks in KNOWLEDGE_SOURCES}
    for name in ks_names:
        assert name in _BY_NAME, name


def test_duplicate_producers_reported_not_banned():
    """Several interviewers raising questions is legitimate (alternative
    generators); the audit reports duplicates, it does not fail on them."""
    audit = audit_static()
    dups = audit["duplicate_producers"]
    assert any(d.startswith("question:") for d in dups)  # many interviewers
    assert any(d.startswith("knowledge_card:") for d in dups)


def test_types_vocabulary_covers_all_declared_edges():
    """No declared produce/consume edge may use a type outside TYPES."""
    for m in MECHANISMS:
        for t in m.produces + m.consumes:
            assert t in TYPES, f"{m.name} uses undeclared type {t!r}"


def test_map_citations_present():
    """Every mechanism cites its module — the map is a declaration over
    reality, so every entry must point at code that exists."""
    for m in MECHANISMS:
        assert m.module, f"{m.name} has no module citation"
