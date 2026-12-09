"""case_engine/capability_map.py — the capability-completeness map.

The collaborator review's central Atlas ask (2026-12-09 consolidation):
"for every important project capability, Atlas should be able to
understand: Intended / Implemented / Connected / Tested / Verified /
Runtime-observed / Missing." A conventional code index says a function
exists; this map says whether the CAPABILITY is real — whether anything
consumes it, whether a test pins it, whether it has ever demonstrably
run and helped. It is a DERIVED VIEW, not another store: every row
cites the mechanism_map declaration, the module file, the test files,
or the outcome-ledger rows it was computed from. Nothing here invents
facts; where evidence is absent the dimension is simply False with its
source named.

The distinction this map makes that a file listing cannot:

    implemented    the module file the declaration cites exists
    connected      something consumes what it produces (or it is a
                   legitimate root/leaf); an orphan producer is
                   intention-vs-implementation disagreement
    tested         at least one test file's name carries the module's
                   stem — a coarse, honest heuristic, stated as such
    runtime_observed  outcome-ledger rows exist for the mechanism:
                   it has RUN, whatever the verdict was
    verified       the shrunk helped-rate clears 0.5: running made
                   things better more often than not
    missing        declared but no implementation file found — the
                   declaration drifted (the defect class audit_static
                   only sees from the type side)

``run_capability_audit()`` turns gaps into candidates through the ONE
noticing store (origin ``capability_map``): the map is not a report that
waits to be read — it is a perception that feeds the noticing economy
like any other sense.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

from case_engine.mechanism_map import MECHANISMS, Mech

# The package root (…/ice/) — module citations are written relative to it.
_ROOT = Path(__file__).resolve().parent.parent

DIMENSIONS = (
    "implemented", "connected", "tested", "runtime_observed", "verified",
)

# Mechanisms allowed to be leaves (produce something only the external
# participant consumes) or roots (consume only external input) without
# being "disconnected": perception roots and delivery leaves are legitimate
# endpoints of the flow, not orphans.
_LEAF_OK = {"case_briefing", "user_and_agents", "request_queue"}
_ROOT_OK = {"repointel_client", "user_and_agents"}


def _first_module_file(module: str) -> Optional[Path]:
    """The declaration's module string may carry annotations
    ('case_engine/cycle.py (workspace)'); the first .py token is the
    citation we can actually check."""
    for token in (module or "").split():
        if token.endswith(".py"):
            return _ROOT / token
    return None


def _module_stem(module: str) -> str:
    f = _first_module_file(module)
    return f.stem if f is not None else ""


def _find_tests(stem: str, tests_root: Optional[Path] = None) -> list[str]:
    """Test files whose NAME carries the module stem. Deliberately
    filename-based (no AST): fast, transparent, and honest about being a
    heuristic — 'no matching test file' is a prompt to look closer, not
    proof of an untested mechanism."""
    if not stem:
        return []
    root = tests_root or (_ROOT / "tests")
    hits: list[str] = []
    for sub in ("unit", "integration", "stress"):
        d = root / sub
        if not d.is_dir():
            continue
        for p in sorted(d.glob(f"test_*{stem}*.py")):
            hits.append(str(p.relative_to(_ROOT)))
    return hits[:4]


def _flow_edges(mechanisms: list[Mech]) -> tuple[set[str], set[str]]:
    """Mechanisms whose EVERY produced type is unconsumed (full orphans)
    and whose EVERY consumed type is unproduced (full starved)."""
    produced: dict[str, int] = {}
    consumed: dict[str, int] = {}
    for m in mechanisms:
        if m.role == "compat":
            continue
        for t in m.produces:
            produced[t] = produced.get(t, 0) + 1
        for t in m.consumes:
            consumed[t] = consumed.get(t, 0) + 1
    orphans = {
        m.name for m in mechanisms
        if m.role != "compat" and m.produces and m.name not in _LEAF_OK
        and all(consumed.get(t, 0) == 0 for t in m.produces)
    }
    starved = {
        m.name for m in mechanisms
        if m.role != "compat" and m.consumes and m.name not in _ROOT_OK
        and all(produced.get(t, 0) == 0 for t in m.consumes)
    }
    return orphans, starved


def build_capability_map(
    *,
    mechanisms: Optional[list[Mech]] = None,
    ledger_rows: Optional[list[dict[str, Any]]] = None,
    tests_root: Optional[Path] = None,
) -> dict[str, Any]:
    """The derived completeness view. Pure: pass ``ledger_rows`` /
    ``mechanisms`` to fake the world in tests; production reads the
    local outcome ledger (the PG ledger is canonical for live audits —
    callers may pass those rows here instead)."""
    mechs = [m for m in (mechanisms if mechanisms is not None else MECHANISMS)
             if m.role != "compat"]
    if ledger_rows is None:
        try:
            from case_engine.outcome_ledger import read_outcomes

            ledger_rows = read_outcomes(limit=2000)
        except Exception:
            ledger_rows = []
    by_mech_rows: dict[str, list[dict[str, Any]]] = {}
    for r in ledger_rows or []:
        name = str(r.get("mechanism") or "")
        if name:
            by_mech_rows.setdefault(name, []).append(r)

    orphans, starved = _flow_edges(mechs)

    out: list[dict[str, Any]] = []
    for m in mechs:
        stem = _module_stem(m.module)
        mod_file = _first_module_file(m.module)
        implemented = mod_file is not None and mod_file.exists()
        tests = _find_tests(stem, tests_root)
        rows = by_mech_rows.get(m.name, [])
        observed = len(rows)
        # shrunk helped-rate, same philosophy as the curiosity gate: a
        # 1/1 helped mechanism must not outrank a 40/50 one
        valid = [r for r in rows if r.get("outcome") in ("helped", "neutral", "hurt")]
        helped = sum(1 for r in valid if r.get("outcome") == "helped")
        rate = ((helped + 1.0) / (len(valid) + 2.0)) if valid else None
        verified = bool(rate is not None and rate > 0.5 and len(valid) >= 2)
        connected = m.name not in orphans and m.name not in starved

        entry: dict[str, Any] = {
            "mechanism": m.name,
            "role": m.role,
            "dimensions": {
                "intended": True,          # declared — that is what intended means here
                "implemented": implemented,
                "connected": connected,
                "tested": bool(tests),
                "runtime_observed": observed > 0,
                "verified": verified,
                "missing": not implemented,
            },
            "citations": {
                "declaration": f"mechanism_map.MECHANISMS[{m.name}] "
                               f"(role={m.role})",
                "implementation": (str(mod_file.relative_to(_ROOT))
                                   if implemented and mod_file else
                                   (str(mod_file) + " (NOT FOUND)"
                                    if mod_file else "no .py in declaration")),
                "tests": tests,
                "outcome_rows": observed,
                "helped_rate": round(rate, 3) if rate is not None else None,
            },
        }
        if m.name in orphans:
            entry["citations"]["disconnected_because"] = (
                "every produced type has no consumer: "
                + ", ".join(m.produces))
        if m.name in starved:
            entry["citations"]["disconnected_because"] = (
                (entry["citations"].get("disconnected_because", "") + "; ")
                .lstrip("; ") + "every consumed type has no producer: "
                + ", ".join(m.consumes))
        entry["completeness"] = round(
            sum(1 for d in DIMENSIONS
                if entry["dimensions"].get(d)) / len(DIMENSIONS), 2)
        out.append(entry)

    summary = {d: sum(1 for e in out if e["dimensions"].get(d))
               for d in list(DIMENSIONS) + ["intended", "missing"]}
    summary["mechanisms"] = len(out)
    weakest = sorted(out, key=lambda e: e["completeness"])[:10]
    return {"mechanisms": out, "summary": summary, "weakest": weakest}


async def run_capability_audit(
    case_id: str, *, max_candidates: int = 5,
    built: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Perceive the project's capability gaps and file them as candidates
    in the ONE noticing store. Capped per run (the anti-spam ladder:
    a map of 55 mechanisms could otherwise flood the economy)."""
    from case_engine.opportunity import record_opportunity

    cap = built or build_capability_map()
    candidates: list[dict[str, Any]] = []

    for e in cap["mechanisms"]:
        d, c = e["dimensions"], e["citations"]
        if d["missing"]:
            candidates.append({
                "observation": (
                    f"Capability '{e['mechanism']}' is declared in the "
                    f"mechanism map but its module {c['implementation']} "
                    "was not found — intention and implementation have "
                    "drifted apart."),
                "classification": "defect", "significance": 0.6,
                "evidence": [{"kind": "capability_map",
                              "mechanism": e["mechanism"],
                              "source": c["declaration"]}],
                "discriminating_test": (
                    "Resolve the declaration's module path against the "
                    "working tree; either the file moved or the map "
                    "declares a mechanism that was never built."),
            })
        elif not d["connected"]:
            candidates.append({
                "observation": (
                    f"Mechanism '{e['mechanism']}' is implemented but "
                    "disconnected from the flow: "
                    + str(c.get("disconnected_because", "no consuming edge"))),
                "classification": "architectural_concern", "significance": 0.5,
                "evidence": [{"kind": "capability_map",
                              "mechanism": e["mechanism"],
                              "module": c["implementation"]}],
                "discriminating_test": (
                    "Trace one concrete output of the mechanism and name "
                    "the code that reads it, or confirm the consumer is "
                    "missing and decide: build it or remove the producer."),
            })
        elif not d["tested"]:
            candidates.append({
                "observation": (
                    f"Mechanism '{e['mechanism']}' "
                    f"({c['implementation']}) has no test file matching "
                    "its module stem — its behaviour is unpinned."),
                "classification": "improvement_opportunity", "significance": 0.4,
                "evidence": [{"kind": "capability_map",
                              "mechanism": e["mechanism"],
                              "note": "filename-stem heuristic — verify "
                                      "before acting"}],
                "discriminating_test": (
                    "Search the suite for the mechanism's symbols; if "
                    "truly untested, write one test pinning its core "
                    "contract."),
            })
        elif not d["runtime_observed"]:
            candidates.append({
                "observation": (
                    f"Mechanism '{e['mechanism']}' is implemented, connected "
                    "and tested, but has ZERO outcome-ledger rows — it has "
                    "never been observed running to a verdict. A bench "
                    "engine, not a living capability."),
                "classification": "opportunity", "significance": 0.35,
                "evidence": [{"kind": "outcome_ledger",
                              "mechanism": e["mechanism"],
                              "rows": 0}],
                "discriminating_test": (
                    "Run the mechanism once on a real case and record its "
                    "outcome; if nothing calls it in production paths, "
                    "that is the real finding."),
            })
        # verified=False with runtime_observed=True is left to adjudication:
        # the rows exist, the verdicts were judged — not a map-level gap.

    # weakest-first so the audit spends its budget where the map is thinnest
    candidates.sort(key=lambda x: -x["significance"])
    admitted = 0
    for cand in candidates[:max_candidates]:
        row = await record_opportunity(
            case_id, cand["observation"],
            origin="capability_map",
            classification=cand["classification"],
            significance=cand["significance"],
            evidence=cand["evidence"],
            discriminating_test=cand["discriminating_test"],
            generator="capability_map",
        )
        if row is not None:
            admitted += 1
    return {
        "case_id": case_id,
        "mechanisms": cap["summary"]["mechanisms"],
        "gap_candidates": len(candidates),
        "admitted": admitted,
        "summary": cap["summary"],
    }
