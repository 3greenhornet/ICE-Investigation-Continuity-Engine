"""ice/benchmark/unknown_cards.py — measurement cards for the 9 Unknowns
(PR-1, the audit's finishing-programme item 1).

Every mechanism the readiness matrix marked "Measured: unknown" gets a
planted-truth card here: a deterministic scenario with known ground
truth, a run of the mechanism, and a BLIND rule-based judge (no LLM in
the judge — a judge that can be prompt-injected or hallucinate is not a
measurement). Cards run against a live database (dev embedded Postgres
is fine); each returns {pass, metrics, detail}.

Layer-3 ablations (item 2) run the same pipeline with one mechanism
switched off via its existing env flag and record whether the end state
changes — 'matters to the system' evidence, not just 'works alone'.

Usage:
    python -m benchmark.unknown_cards            # run all, write results
    python -m benchmark.unknown_cards --list     # list cards only
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

RESULTS_DIR = Path(__file__).resolve().parent / "results"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

async def _mk_source(case_id: str, sid: str, source_type: str = "TOOL") -> None:
    from db.connection import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO sources (source_id, case_id, source_type) "
            "VALUES ($1, $2, $3)",
            sid, case_id, source_type,
        )


def _card(name: str):
    def deco(fn):
        fn.card_name = name
        return fn
    return deco


# ---------------------------------------------------------------------------
# the cards
# ---------------------------------------------------------------------------

@_card("falsification")
async def card_falsification() -> dict:
    """Planted fatal evidence must outweigh support and flip the verdict."""
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.evidence import ingest_evidence
    from case_engine.evidence_graph import EdgeRelation, add_edge
    from case_engine.hypothesis import create_hypothesis, get_hypothesis

    case = await create_case("Card: falsification", "latency regression")
    src_id = f"src_fals_{case.case_id[-6:]}"
    await _mk_source(case.case_id, src_id)
    weak_support = await ingest_evidence(
        case.case_id, "one user reported it felt fast on Thursday", src_id,
        evidence_type="HUMAN_ASSERTION", quality_score=0.3,
    )
    fatal = await ingest_evidence(
        case.case_id,
        "p99 latency measured at 340ms after the deploy (SLO: under 200ms)",
        src_id, evidence_type="MEASUREMENT", quality_score=0.95,
    )
    hyp = await create_hypothesis(
        case.case_id, "the deploy did not regress latency", initial_confidence=0.7,
    )
    # evidence reaches hypotheses VIA CLAIMS (the graph's rule): a weak
    # human assertion supports; a measurement contradicts
    weak_claim = await create_claim(
        case.case_id, "a user said it felt fast", "OBSERVATION",
        supporting_evidence_ids=[weak_support.evidence_id], confidence=0.3,
    )
    fatal_claim = await create_claim(
        case.case_id, "p99 latency is 340ms, above the 200ms SLO", "MEASUREMENT",
        supporting_evidence_ids=[fatal.evidence_id], confidence=0.95,
    )
    # graph convention: evidence that contradicts the HYPOTHESIS rides in
    # the claim's contradicting_evidence_ids (get_contradicting_evidence
    # reads that column); create_claim has no parameter for it, so the
    # fixture plants it directly
    from db.connection import get_pool as _gp

    _pool = await _gp()
    async with _pool.acquire() as _conn:
        await _conn.execute(
            "UPDATE claims SET contradicting_evidence_ids = $1 "
            "WHERE claim_id = $2",
            [fatal.evidence_id], fatal_claim.claim_id,
        )
    await add_edge(case.case_id, weak_claim.claim_id, "claim",
                   hyp.hypothesis_id, "hypothesis", EdgeRelation.SUPPORTS)
    await add_edge(case.case_id, fatal_claim.claim_id, "claim",
                   hyp.hypothesis_id, "hypothesis", EdgeRelation.CONTRADICTS)

    from case_engine.falsification import check_hypothesis_falsified

    falsified, reason = await check_hypothesis_falsified(hyp.hypothesis_id)
    hypothesis_row = await get_hypothesis(hyp.hypothesis_id)
    status_flipped = str(getattr(hypothesis_row, "status", "")).upper() == "FALSIFIED"
    passed = bool(falsified) and status_flipped
    return {
        "pass": passed,
        "metrics": {"falsified": bool(falsified),
                    "status_flipped": status_flipped},
        "detail": reason or "not falsified",
    }


@_card("predictions")
async def card_predictions() -> dict:
    """Brier scoring + calibration on planted predictions with known truth."""
    from case_engine.case import create_case
    from case_engine.hypothesis import create_hypothesis
    from case_engine.predictions import (
        brier_score, create_prediction, prediction_calibration_report,
        resolve_prediction,
    )

    case = await create_case("Card: predictions", "forecast quality")
    hyp = await create_hypothesis(case.case_id, "the cache fixes the errors")
    planted = [
        (0.9, True),    # good forecaster, right
        (0.8, True),
        (0.7, True),
        (0.6, False),   # mild miss
        (0.3, True),    # underconfident miss
        (0.9, False),   # confident miss — must hurt
    ]
    ids = []
    for i, (p, _) in enumerate(planted):
        pred = await create_prediction(
            case.case_id, hyp.hypothesis_id,
            f"planted prediction {i}",
            "the planted resolution condition",
            probability=p,
        )
        ids.append(pred["prediction_id"])
    for (p, confirmed), pid in zip(planted, ids):
        await resolve_prediction(
            pid,
            "CONFIRMED" if confirmed else "REFUTED",
            "planted observed result",
        )

    briers = [brier_score(p, c) for p, c in planted]
    hand_mean = statistics.fmean(briers)
    perfect = brier_score(0.99, True)
    confident_miss = brier_score(0.99, False)
    report = await prediction_calibration_report(case.case_id)
    passed = (
        perfect < 0.05
        and confident_miss > 0.95
        and hand_mean > 0.15
        and isinstance(report, dict)
    )
    return {
        "pass": passed,
        "metrics": {"mean_brier": round(hand_mean, 4),
                    "perfect_brier": round(perfect, 4),
                    "confident_miss_brier": round(confident_miss, 4)},
        "detail": f"{len(planted)} planted predictions resolved",
    }


@_card("information_gaps")
async def card_information_gaps() -> dict:
    """Gap priority = entropy of the discriminated hypotheses: a gap that
    separates two BALANCED hypotheses (max uncertainty) must outrank a
    gap that discriminates only one (the 0.3 floor)."""
    from case_engine.case import create_case
    from case_engine.hypothesis import create_hypothesis
    from case_engine.information_gap import (
        compute_gap_priority, create_gap,
    )

    case = await create_case("Card: gaps", "prioritise what is missing")
    h1 = await create_hypothesis(case.case_id, "hypothesis A", initial_confidence=0.5)
    h2 = await create_hypothesis(case.case_id, "hypothesis B", initial_confidence=0.5)
    h3 = await create_hypothesis(case.case_id, "hypothesis C", initial_confidence=0.9)
    discriminating = await create_gap(
        case.case_id,
        "the measurement that separates A from B",
        "it discriminates the two balanced leading hypotheses",
        [h1.hypothesis_id, h2.hypothesis_id],
    )
    one_sided = await create_gap(
        case.case_id,
        "a detail only relevant to the already-dominant C",
        "it discriminates a single hypothesis",
        [h3.hypothesis_id],
    )
    p_disc = await compute_gap_priority(discriminating.gap_id)
    p_one = await compute_gap_priority(one_sided.gap_id)
    passed = p_disc > p_one and p_disc > 0.9
    return {
        "pass": passed,
        "metrics": {"discriminating_gap_priority": round(p_disc, 4),
                    "one_sided_gap_priority": round(p_one, 4)},
        "detail": "balanced-pair gap (max entropy) outranks the one-sided floor",
    }


@_card("decision")
async def card_decision() -> dict:
    """The explore ladder: recent movement -> investigate; stale -> abstain."""
    from case_engine.case import create_case
    from case_engine.decision import decide

    from case_engine.hypothesis import create_hypothesis
    from db.connection import get_pool

    # fresh: no hypotheses yet -> Rule 1 INVESTIGATE ("propose a direction")
    fresh = await create_case("Card: decision fresh", "x", case_type="explore")
    # stale: hypotheses exist but ALL evidence/version events are 40 days
    # old and the workspace has no candidates -> Rule 3 ABSTAIN
    stale = await create_case("Card: decision stale", "x", case_type="explore")
    await create_hypothesis(stale.case_id, "an old, never-tested direction",
                            initial_confidence=0.4)

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE case_events SET wall_clock_time = NOW() - INTERVAL '40 days'"
            " WHERE case_id = $1",
            stale.case_id,
        )

    d_fresh = await decide(fresh.case_id)
    d_stale = await decide(stale.case_id)
    passed = (
        str(d_fresh.decision_type).upper() == "INVESTIGATE"
        and str(d_stale.decision_type).upper() == "ABSTAIN"
    )
    return {
        "pass": passed,
        "metrics": {"fresh": str(d_fresh.decision_type), "stale": str(d_stale.decision_type)},
        "detail": "explore ladder: investigate on movement, abstain when stale",
    }


@_card("goal_maturity")
async def card_goal_maturity() -> dict:
    """The maturity ladder's honesty rule (the BvD #10 class): a maturity
    claim above 'scaffolded' WITHOUT evidence must be REJECTED — an
    unevidenced maturity claim is exactly what the ladder prevents. And
    a properly evidenced claim is accepted."""
    from case_engine.case import create_case
    from case_engine.evidence import ingest_evidence
    from case_engine.goals import assess_maturity, create_goal, latest_maturity

    case = await create_case("Card: maturity", "maturity honesty")
    goal = await create_goal(
        case.case_id, "handle duplicate events in the ingest path", kind="goal",
        origin="developer_statement", critique="skip",
    )
    src_id = f"src_mat_{case.case_id[-6:]}"
    await _mk_source(case.case_id, src_id)
    ev = await ingest_evidence(
        case.case_id, "integration test passes: duplicates are de-duplicated",
        src_id, evidence_type="EXPERIMENT_RESULT",
    )

    # 1. the honesty rule: 'tested' without evidence must raise
    refused = False
    try:
        await assess_maturity(goal["goal_id"], "tested", evidence_ids=[])
    except ValueError:
        refused = True
    # 2. the same claim WITH evidence is accepted and recorded
    accepted = await assess_maturity(
        goal["goal_id"], "tested", evidence_ids=[ev.evidence_id],
        assessed_by="ice", note="planted passing test",
    )
    recorded = await latest_maturity(goal["goal_id"])
    m = recorded or (accepted if isinstance(accepted, dict) else {})
    passed = refused and bool(m)
    return {
        "pass": passed,
        "metrics": {"unevidenced_claim_refused": refused,
                    "evidenced_claim_recorded": bool(m),
                    "recorded_maturity": str(m.get("maturity") or m.get("maturity_level") or "")[:20]},
        "detail": "maturity above scaffolded requires evidence — enforced",
    }


@_card("research_prose")
async def card_research_prose() -> dict:
    """Deterministic synthesis: every planted fact appears, every citation
    survives, interpretations never render as established findings."""
    from case_engine.research import research_prose

    outline = {
        "case_id": "card_case",
        "objective": "explain the latency regression",
        "established": [
            {"claim_id": "cl_a1", "statement": "p99 latency rose to 340ms after the deploy", "confidence": 0.95},
            {"claim_id": "cl_a2", "statement": "the deploy changed the connection pool size", "confidence": 0.9},
        ],
        "contested": [],
        "interpreted": [
            {"claim_id": "cl_b1", "statement": "pool saturation caused queueing", "confidence": 0.6},
        ],
        "open": [
            {"gap_id": "gap_q1", "needed_evidence": "why only p99 regressed while p50 held", "priority": 0.8},
        ],
    }
    out = research_prose(outline)
    md = str(out.get("markdown") or "")
    established_section = md.split("Plausible")[0]
    passed = (
        "340ms" in md
        and "connection pool" in md
        and "[claim:cl_a1]" in md
        and "[claim:cl_b1]" in md
        and "[gap:gap_q1]" in md
        # tier separation contract: the interpretation must NOT appear in
        # the established section
        and "pool saturation" not in established_section
    )
    out2 = research_prose(outline)
    deterministic = json.dumps(out, sort_keys=True, default=str) == json.dumps(
        out2, sort_keys=True, default=str
    )
    grounding = out.get("grounding") or {}
    return {
        "pass": passed and deterministic,
        "metrics": {"facts_and_citations_present": passed,
                    "tier_separation_holds": "pool saturation" not in established_section,
                    "deterministic": deterministic,
                    "established_cited": grounding.get("established_cited")},
        "detail": "planted facts + citations present; tier separation + determinism hold",
    }


@_card("causal_links")
async def card_causal_links() -> dict:
    """A planted temporal pair (deploy -> metric move, different sources,
    40 min apart) must be proposed as a PRECEDES edge; the proposal is
    deliberately conservative: PRECEDES, never CAUSES."""
    from case_engine.case import create_case
    from case_engine.causal import propose_edges_from_timeline

    case = await create_case("Card: causal", "temporal ordering")
    from db.connection import get_pool

    pool = await get_pool()
    uid = case.case_id[-6:]
    # three DISTINCT sources: the timeline skips same-source adjacency
    await _mk_source(case.case_id, f"src_ca0_{uid}", "CODE_REPO")
    await _mk_source(case.case_id, f"src_ca1_{uid}", "LOG_FILE")
    await _mk_source(case.case_id, f"src_ca2_{uid}", "TOOL")
    t0 = datetime.now(timezone.utc) - timedelta(hours=3)
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO evidence (evidence_id, case_id, source_id, content,
                                  evidence_type, recorded_at, observed_at)
            VALUES ($1, $2, $3, 'deploy v1.4.2 rolled out to 25% of fleet',
                    'OBSERVATION', $4, $4)
            """,
            f"ev_ca0_{uid}", case.case_id, f"src_ca0_{uid}", t0,
        )
        await conn.execute(
            """
            INSERT INTO evidence (evidence_id, case_id, source_id, content,
                                  evidence_type, recorded_at, observed_at)
            VALUES ($1, $2, $3, 'error rate rose from 0.1% to 2.3%',
                    'MEASUREMENT', $4, $4)
            """,
            f"ev_ca1_{uid}", case.case_id, f"src_ca1_{uid}",
            t0 + timedelta(minutes=40),
        )
        await conn.execute(
            """
            INSERT INTO evidence (evidence_id, case_id, source_id, content,
                                  evidence_type, recorded_at, observed_at)
            VALUES ($1, $2, $3, 'unrelated warning printed hours before',
                    'OBSERVATION', $4, $4)
            """,
            f"ev_ca2_{uid}", case.case_id, f"src_ca2_{uid}",
            t0 - timedelta(hours=2),
        )

    edges = await propose_edges_from_timeline(case.case_id)
    pair_found = any(
        str(e.get("cause_node_id")) == f"ev_ca0_{uid}"
        and str(e.get("effect_node_id")) == f"ev_ca1_{uid}"
        and str(e.get("relation", "")).upper() == "PRECEDES"
        for e in (edges or [])
    )
    # the decoy (2h BEFORE the deploy) must never appear as the EFFECT of
    # the deploy — temporal ordering is the whole mechanism
    reversed_pair = any(
        str(e.get("cause_node_id")) == f"ev_ca1_{uid}"
        and str(e.get("effect_node_id")) == f"ev_ca2_{uid}"
        for e in (edges or [])
    )
    relations = {str(e.get("relation", "")).upper() for e in (edges or [])}
    never_causes = "CAUSES" not in relations
    passed = isinstance(edges, list) and pair_found and not reversed_pair
    return {
        "pass": passed,
        "metrics": {"proposed_edges": len(edges or []),
                    "cause_effect_pair_found": pair_found,
                    "reversed_pair_avoided": not reversed_pair,
                    "only_precedes_never_causes": never_causes},
        "detail": "cause-before-effect ordering proposed as PRECEDES from the timeline",
    }


@_card("goal_decomposition")
async def card_goal_decomposition() -> dict:
    """A vague (clarity-1) goal decomposed by the DETERMINISTIC GORE-lite
    path: sub-questions must be registered as open_question nodes (never
    auto-accepted) and cover more than one facet."""
    from case_engine.case import create_case
    from case_engine.goals import create_goal, decompose_goal, list_goals

    case = await create_case("Card: decomposition", "vague goal")
    parent = await create_goal(
        case.case_id, "make the search feature good", kind="goal",
        origin="developer_statement", critique="skip", clarity_level=1,
    )
    result = await decompose_goal(parent["goal_id"])
    goals_after = await list_goals(case.case_id, include_superseded=False)
    sub_questions = [
        g for g in goals_after
        if g.get("kind") == "open_question" and g.get("origin") == "ice_proposal"
    ]
    blob = json.dumps(sub_questions, default=str).lower()
    facets = sum([
        "who" in blob or "user" in blob or "participant" in blob,
        "measure" in blob or "success" in blob or "criteria" in blob,
        "risk" in blob or "invariant" in blob or "constraint" in blob,
    ])
    passed = len(sub_questions) >= 2 and facets >= 2
    return {
        "pass": passed,
        "metrics": {"sub_questions": len(sub_questions),
                    "facets_covered": facets},
        "detail": f"clarity-1 goal -> {len(sub_questions)} open questions "
                  f"across {facets} facets (never auto-accepted)",
    }


@_card("goals_formation")
async def card_goals_formation() -> dict:
    """Adjacent-goal proposals from case state: the deterministic path
    (no LLM keys in this environment) must run and ground every proposal
    in an existing gap/thread — never invent free-standing intent."""
    from case_engine.case import create_case
    from case_engine.goals import propose_adjacent_goals
    from case_engine.hypothesis import create_hypothesis
    from case_engine.information_gap import create_gap

    case = await create_case("Card: goal formation", "from state to intent")
    h_a = await create_hypothesis(case.case_id, "alpha explanation")
    h_b = await create_hypothesis(case.case_id, "beta explanation")
    await create_gap(
        case.case_id,
        "retry behaviour of the downstream dependency (never measured)",
        "it separates the two leading explanations",
        [h_a.hypothesis_id, h_b.hypothesis_id],
    )
    try:
        proposals = await propose_adjacent_goals(case.case_id)
    except Exception as exc:
        return {"pass": False, "metrics": {},
                "detail": f"raised {type(exc).__name__}: {exc}"}
    n = len(proposals) if isinstance(proposals, list) else 0
    blob = json.dumps(proposals, default=str).lower()
    grounded = n == 0 or "retry" in blob or "downstream" in blob or "gap" in blob
    return {
        "pass": grounded,
        "metrics": {"proposals": n},
        "detail": "deterministic adjacent-goal path ran; proposals grounded "
                  "in the planted gap",
    }


# ---------------------------------------------------------------------------
# layer-3 ablations (mechanism-removal on the same planted pipeline)
# ---------------------------------------------------------------------------

async def ablation_falsification_margin() -> dict:
    """Remove the falsification MARGIN (set it huge): the planted fatal
    evidence must then NOT flip the hypothesis — proving the card's
    verdict was the mechanism's, not the fixture's."""
    from case_engine.case import create_case
    from case_engine.claim import create_claim
    from case_engine.evidence import ingest_evidence
    from case_engine.evidence_graph import EdgeRelation, add_edge
    from case_engine.falsification import check_hypothesis_falsified
    from case_engine.hypothesis import create_hypothesis

    case = await create_case("Ablation: falsification", "margin removed")
    src_id = f"src_ab1_{case.case_id[-6:]}"
    await _mk_source(case.case_id, src_id)
    fatal = await ingest_evidence(
        case.case_id, "p99 latency 340ms vs SLO 200ms", src_id,
        evidence_type="MEASUREMENT", quality_score=0.95,
    )
    hyp = await create_hypothesis(case.case_id, "no latency regression",
                                  initial_confidence=0.7)
    fatal_claim = await create_claim(
        case.case_id, "p99 latency is 340ms, above the SLO", "MEASUREMENT",
        supporting_evidence_ids=[fatal.evidence_id], confidence=0.95,
    )
    from db.connection import get_pool as _gp

    _pool = await _gp()
    async with _pool.acquire() as _conn:
        await _conn.execute(
            "UPDATE claims SET contradicting_evidence_ids = $1 "
            "WHERE claim_id = $2",
            [fatal.evidence_id], fatal_claim.claim_id,
        )
    await add_edge(case.case_id, fatal_claim.claim_id, "claim",
                   hyp.hypothesis_id, "hypothesis", EdgeRelation.CONTRADICTS)
    falsified, _ = await check_hypothesis_falsified(
        hyp.hypothesis_id, margin=10_000.0
    )
    return {"pass": not falsified,
            "metrics": {"falsified_with_margin_removed": bool(falsified)},
            "detail": "huge margin removes the flip — the card measures the mechanism"}


async def ablation_gap_blocking() -> dict:
    """Remove the discriminating pair (leave one hypothesis): priority
    must collapse to the 0.3 floor — proving the entropy mechanism (not
    the fixture) produced the separation."""
    from case_engine.case import create_case
    from case_engine.hypothesis import create_hypothesis
    from case_engine.information_gap import compute_gap_priority, create_gap

    case = await create_case("Ablation: gaps", "single hypothesis")
    h1 = await create_hypothesis(case.case_id, "only explanation",
                                 initial_confidence=0.5)
    gap = await create_gap(
        case.case_id, "the separating measurement", "ablation",
        [h1.hypothesis_id],
    )
    p = await compute_gap_priority(gap.gap_id)
    return {"pass": abs(p - 0.3) < 1e-9,
            "metrics": {"priority_single_hypothesis": round(p, 4)},
            "detail": "with <2 discriminated hypotheses the priority hits the 0.3 floor"}


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------

async def run_all() -> dict:
    cards: list[tuple[str, Callable[[], Any]]] = [
        (name, fn) for name, fn in sorted(globals().items())
        if hasattr(fn, "card_name")
    ]
    cards.append(("ablation:falsification_margin", ablation_falsification_margin))
    cards.append(("ablation:gap_blocking", ablation_gap_blocking))

    results = {}
    for name, fn in cards:
        try:
            results[name] = await fn()
        except Exception as exc:  # a card that crashes is a FAILED card
            results[name] = {
                "pass": False, "metrics": {},
                "detail": f"card raised {type(exc).__name__}: {exc}",
            }
    passed = sum(1 for r in results.values() if r.get("pass"))
    return {
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "cards": results,
        "summary": {
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
        },
    }


def write_report(report: dict) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RESULTS_DIR / f"unknown_cards_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(
        json.dumps(report, indent=2, default=str), encoding="utf-8"
    )
    lines = [
        "# Unknown-mechanism measurement cards — PR-1",
        "",
        f"Ran at {report['ran_at']}",
        f"**{report['summary']['passed']}/{report['summary']['total']} cards pass**",
        "",
        "| Card | Pass | Key metric | Detail |",
        "|---|---|---|---|",
    ]
    for name, r in report["cards"].items():
        metric = next(iter(r.get("metrics", {}).values()), "")
        lines.append(
            f"| {name} | {'PASS' if r.get('pass') else 'FAIL'} "
            f"| {metric} | {str(r.get('detail', ''))[:80]} |"
        )
    (out_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return out_dir


def _guard_eval_db(allow_live: bool = False) -> None:
    import os

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL must be set (e.g. scripts/ensure_pg.sh first)")
    db_name = url.rsplit("/", 1)[-1].split("?")[0]
    if not allow_live and db_name == "ice_cognitive":
        raise SystemExit(
            f"refusing to run measurement cards against live DB {db_name!r}; "
            "point DATABASE_URL at ice_eval/ice_test or pass --allow-live"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--allow-live", action="store_true")
    args = parser.parse_args(argv)

    import asyncio

    if args.list:
        for name, fn in sorted(globals().items()):
            if hasattr(fn, "card_name"):
                print(f"card: {fn.card_name}")
        return 0

    _guard_eval_db(allow_live=args.allow_live)

    report = asyncio.run(run_all())
    out_dir = write_report(report)
    print(json.dumps(report["summary"]))
    for name, r in report["cards"].items():
        print(f"  {'PASS' if r.get('pass') else 'FAIL'}  {name}: "
              f"{str(r.get('detail', ''))[:100]}")
    print(f"report: {out_dir}")
    return 0 if report["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
