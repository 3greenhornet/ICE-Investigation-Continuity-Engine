"""case_engine/mechanism_map.py — the mechanism interaction map.

The answer to 'intelligent parts, unintelligent whole' (PLAN §5.0; the
collaborator review 2026-12-09): mechanisms that work individually, repeat
each other, and never feed the next one. Centralising the STORES (ledger,
knowledge cards, request queue, migration 028) was necessary but is not
sufficient — two mechanisms can both write to the shared ledger and still
make their decisions from completely independent feedback.

This module makes the flow DECLARED and AUDITABLE:

1. Every reasoning mechanism declares what shared vocabulary types it
   PRODUCES and CONSUMES. Not a new store: a declaration over mechanisms
   that already exist, each entry citing its module.
2. ``audit_static()`` catches structural fragmentation mechanically:
   orphan producers (output nobody consumes), starved consumers (input
   nobody produces), duplicate producers, and — the drift guard —
   autopilot knowledge sources missing from the map.
3. ``audit_live()`` checks on a real database that the loop actually
   CLOSES: outcomes recorded per origin, knowledge cards actually
   recalled (not just stored — needs migration 033), questions answered
   (not just asked).

The audit's own findings are the point: whatever it flags is a real
integration gap, exactly the class of problem a collaborator should
notice about itself. ``tests/unit/test_mechanism_map.py`` turns the
invariants into CI; ``tests/integration/test_mechanism_flow.py`` proves
the produce→consume chain closes end to end.

External participants are first-class map citizens (intention 3, PLAN
§1): the user and coding agents consume briefings and requests, and
produce the answers, decisions and preferences no internal mechanism can.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

try:  # pragma: no cover - import only for the drift guard
    from case_engine.autopilot import KNOWLEDGE_SOURCES
except Exception:  # pragma: no cover
    KNOWLEDGE_SOURCES = []  # type: ignore[assignment]


@dataclass
class Mech:
    name: str
    role: str                      # perception | spine | interview | project_model | attention | delivery | learning | compat
    produces: list[str] = field(default_factory=list)
    consumes: list[str] = field(default_factory=list)
    module: str = ""               # citation
    note: str = ""


# ---------------------------------------------------------------------------
# The shared vocabulary. Small on purpose: types are what flows BETWEEN
# mechanisms; a type nobody produces or nobody consumes is a finding.
# ---------------------------------------------------------------------------
TYPES = [
    "evidence", "claim", "contradiction", "hypothesis", "prediction", "gap",
    "goal", "decision", "question", "action", "finding", "architecture",
    "knowledge_card", "outcome", "briefing", "adaptive_params",
    "drive_pressure", "atlas_view", "maturity", "localization",
    "flow_report", "memory_diagnostic", "route", "llm_weight", "guide_probe",
    "pattern", "interest", "lesson", "preference", "user_input",
    "failure_localization", "epistemic_opportunity", "integrity_report",
    "architectural_observation", "socratic_doubt", "flow_report",
    "memory_diagnostic",
]

MECHANISMS: list[Mech] = [
    # ---- perception (RepoIntel side, via repointel_client) ----
    Mech("repointel_client", "perception",
         produces=["finding", "architecture"],
         consumes=[],
         module="case_engine/repointel_client.py",
         note="RepoIntel is the shared perception of software reality; ICE interprets."),
    Mech("f2f_event_feed", "perception",
         produces=["finding"], consumes=["goal"],
         module="case_engine/repointel_client.py (event feed) + Repo-Intel bridge/goal_ranked_findings.py",
         note="ICE goals rank RepoIntel findings; the closed friend-to-friend loop."),

    # ---- the investigative spine ----
    Mech("extract_claims", "spine", produces=["claim"], consumes=["evidence"],
         module="case_engine/claim.py"),
    Mech("check_contradictions", "spine", produces=["contradiction"], consumes=["claim"],
         module="case_engine/contradiction.py + claim.find_contradicting_claims"),
    Mech("induce_hypotheses", "spine", produces=["hypothesis"], consumes=["claim", "llm_weight"],
         module="case_engine/induction.py + hypothesis._evidence_weight (calibration)"),
    Mech("falsify_leading_hypothesis", "spine", produces=["hypothesis"], consumes=["hypothesis", "evidence"],
         module="case_engine/falsification.py",
         note="Falsification updates hypothesis confidence: disproving is progress."),
    Mech("check_predictions", "spine", produces=["prediction"], consumes=["hypothesis", "claim"],
         module="case_engine/predictions.py"),
    Mech("information_gap", "spine", produces=["gap"], consumes=["question", "hypothesis"],
         module="case_engine/information_gap.py",
         note="Unanswered questions become real gaps (dedup'd, capped)."),
    Mech("investigation_cycle", "spine",
         produces=["gap"], consumes=["evidence", "claim", "hypothesis"],
         module="case_engine/cycle.py",
         note="The consolidated cycle: known → gaps → next; runs the workspace inside."),
    Mech("execute_readonly_actions", "spine", produces=["evidence"], consumes=["action", "route"],
         module="case_engine/action.py (+ router for SEARCH routing)",
         note="Read-only actions produce evidence; authorisation questions raised here."),
    Mech("causal_links_from_timeline", "spine", produces=["knowledge_card"], consumes=["evidence"],
         module="case_engine/causal.py"),
    Mech("decision", "spine", produces=["decision"], consumes=["hypothesis", "evidence"],
         module="case_engine/decision.py"),

    # ---- goals & intent ----
    Mech("form_goals", "interview", produces=["goal"], consumes=["gap", "hypothesis", "user_input"],
         module="case_engine/goals.py (propose_adjacent_goals grounding)"),
    Mech("critique_goal", "interview", produces=[], consumes=["goal", "finding", "knowledge_card"],
         module="case_engine/goals.py (critique gate + cross_case_conflicts)",
         note="Consumes but produces no new type: its output revises goal status in place."),
    Mech("decompose_vague_goal", "interview", produces=["goal"], consumes=["goal"],
         module="case_engine/goals.py (GORE-lite)"),
    Mech("check_goal_maturity", "project_model", produces=["maturity"], consumes=["goal", "architecture", "finding"],
         module="case_engine/goals.py (sync_maturity_from_code + auto_discovery)"),

    # ---- interviews & collaboration ----
    Mech("commonsense_probe", "interview",
         produces=["question", "knowledge_card"], consumes=["goal", "outcome", "finding"],
         module="case_engine/collaboration.py (commonsense_workflow_probe)",
         note="Operational workflow questions; verification vs RepoIntel repaired 2026-12-09."),
    Mech("proactive_inquiry", "interview",
         produces=["question"], consumes=["goal", "outcome"],
         module="case_engine/collaboration.py (proactive_inquiry_probe) + autopilot KS",
         note="The pre-repo interviewer; wired into the autopilot 2026-12-09."),
    Mech("consult_repointel", "interview",
         produces=["knowledge_card", "claim"], consumes=["finding", "architecture", "knowledge_card", "goal", "adaptive_params"],
         module="case_engine/collaboration.py (consult_repointel_for_need)",
         note="Recall (memory read path) before every LLM call; ramped VOI floor from homeostasis."),
    Mech("self_examine", "interview",
         produces=["question", "gap", "socratic_doubt"],
         consumes=["hypothesis", "claim", "prediction", "finding", "knowledge_card", "outcome", "guide_probe"],
         module="case_engine/self_exam.py",
         note="Angle selection reads the shared ledger since 2026-12-09; the socratic_guide angle (LLM-gated) joined CI-1C."),
    Mech("common_sense_bank", "interview",
         produces=["question"], consumes=["action", "goal", "claim", "outcome"],
         module="case_engine/common_sense.py",
         note="The fixed bank: PR-0..PR-5 guards; a floor, not the ceiling."),

    # ---- research & discovery ----
    Mech("research_open_gap", "interview", produces=["question", "gap"], consumes=["gap"],
         module="case_engine/research.py"),
    Mech("discovery", "interview", produces=["question"], consumes=["gap"],
         module="case_engine/discovery.py (+ fingerprint_problem)"),

    # ---- project model (all derived views, no new store) ----
    Mech("project_atlas", "project_model",
         produces=["atlas_view"], consumes=["architecture", "goal", "claim", "decision"],
         module="case_engine/atlas.py"),
    Mech("briefing_map", "project_model",
         produces=["briefing"], consumes=["architecture", "knowledge_card"],
         module="case_engine/briefing_map.py (PageRank over the graph)"),
    Mech("observe_architecture", "project_model",
         produces=["question", "gap", "architectural_observation"],
         consumes=["atlas_view", "architecture", "goal", "finding"],
         module="case_engine/project_observer.py",
         note="Every fresh rule finding lands in the epistemic-opportunity record (CI-1A) and competes for attention."),
    Mech("case_briefing", "delivery",
         produces=["briefing"], consumes=["question", "outcome", "knowledge_card", "preference", "pattern", "lesson", "interest"],
         module="case_engine/collaboration.py (build_case_briefing: found / unsure / needs_you)"),

    # ---- attention & coordination ----
    Mech("drives", "attention",
         produces=["drive_pressure"], consumes=["contradiction", "gap", "goal", "maturity", "outcome", "preference", "interest"],
         module="case_engine/drives.py (the six Hari drives; rest drive included)"),
    Mech("homeostasis", "attention",
         produces=["adaptive_params"], consumes=["outcome"],
         module="case_engine/homeostasis.py + adaptive_params.py (migration 031)"),
    Mech("workspace", "attention",
         produces=[], consumes=["drive_pressure", "question", "hypothesis", "epistemic_opportunity"],
         module="case_engine/workspace.py (run_workspace_cycle inside the investigation cycle)",
         note="Consumes only: competition SELECTS, it does not generate."),
    Mech("autopilot", "attention",
         produces=["outcome"], consumes=["drive_pressure", "adaptive_params", "outcome"],
         module="case_engine/autopilot.py (Hearsay-II blackboard scheduler)"),
    Mech("next_best_action", "attention",
         produces=["action"], consumes=["hypothesis", "evidence", "goal"],
         module="case_engine/next_best_action.py (EIG)"),
    Mech("router", "attention",
         produces=["route"], consumes=[],
         module="case_engine/router.py (semantic router)",
         note="Learned web-vs-code routing for SEARCH; action.py consults it before executing."),
    Mech("endogenous", "attention",
         produces=["question"], consumes=["gap", "contradiction"],
         module="case_engine/endogenous.py",
         note="Surfaces the unattended; feeds candidates to the workspace."),

    # ---- delivery & learning ----
    Mech("questions_protocol", "delivery",
         produces=["question"], consumes=["question", "user_input"],
         module="case_engine/questions.py",
         note="Routing + answers; answers resolve the questions mechanisms asked."),
    Mech("request_queue", "delivery",
         produces=[], consumes=["question", "gap"],
         module="case_engine/request_queue.py",
         note="One place for everything that needs a yes or a hand."),
    Mech("outcome_ledger", "learning",
         produces=["outcome"], consumes=["outcome"],
         module="case_engine/outcome_ledger.py",
         note="The shared reward bus: every learner reads from here (§5.0)."),
    Mech("generative_observer", "interview",
         produces=["epistemic_opportunity"],
         consumes=["atlas_view", "goal", "knowledge_card", "architecture"],
         module="case_engine/generative_observer.py (CI-2)",
         note="The open question no template contains: DPP-sampled perspective, RepoIntel referee, triage ladder; opt-in (ICE_GENERATIVE_OBSERVER)."),
    Mech("consume_feed", "perception",
         produces=["epistemic_opportunity"], consumes=[],
         module="case_engine/autopilot.py::_ks_consume_feed",
         note="CI-3/CI-4: the versioned feed consumed with a persisted cursor; every missed event is a noticing."),
    Mech("problemogenesis", "interview",
         produces=["epistemic_opportunity"],
         consumes=["goal", "prediction", "finding", "knowledge_card", "architecture"],
         module="case_engine/problemogenesis.py (CI-PG)",
         note="Endogenous question generation: seven generators (discrepancy, "
              "learning progress, properties, counterfactuals, donors, pairs, "
              "perspective), originality gate, generator bandit on adjudication yield."),
    Mech("adjudicate", "learning",
         produces=["lesson"], consumes=["epistemic_opportunity"],
         module="case_engine/problemogenesis.py::adjudicate_open (CI-PG)",
         note="Pays the question debt: challenge with competing explanations, "
              "bankrupt the ancient untested, graduate lessons to knowledge cards."),
    Mech("cognitive_runtime", "attention",
         produces=[], consumes=["epistemic_opportunity", "goal", "contradiction", "drive_pressure"],
         module="case_engine/cognitive_runtime.py (CI-PG)",
         note="The persistent tick: pressure from the project's own condition "
              "routes the kind of cognition; adaptive cadence; owns only "
              "pg_runtime_state."),
    Mech("need_analysis", "project_model",
         produces=["route"], consumes=["finding", "architecture"],
         module="case_engine/need_analysis.py (CI-3 completed)",
         note="investigate_technical_question: the evidence bundle with routing "
              "trace, file:line evidence, grounded absences, discriminating test."),
    Mech("collaborators", "delivery",
         produces=["route"], consumes=[],
         module="case_engine/collaborators.py (CI-PG)",
         note="The registry of minds (reasoning/forensic/research/implementation) "
              "and route_need — the collaborator choice as a reasoned, auditable decision."),
    Mech("consolidate", "learning",
         produces=[], consumes=["knowledge_card"],
         module="case_engine/autopilot.py::_ks_consolidate",
         note="The in-loop caller of the ecology laws (CI-1C); cadence-gated, idempotent at every boundary."),
    Mech("verify_integrity", "learning",
         produces=[], consumes=[],
         module="case_engine/autopilot.py::_ks_verify_integrity",
         note="The in-loop caller of verify_event_chain (CI-1C); a broken chain becomes a defect-class opportunity."),
    Mech("opportunity_record", "learning",
         produces=["epistemic_opportunity"],
         consumes=["architectural_observation", "integrity_report", "failure_localization", "socratic_doubt"],
         module="case_engine/opportunity.py (migration 034, CI-1A)",
         note="The single noticing record: every noticing lands once, with its lifecycle; the workspace attention pass is its consumer."),
    Mech("knowledge_recall", "learning",
         produces=[], consumes=["knowledge_card"],
         module="case_engine/knowledge.py (recall_for_need; usage-tracked since 033)",
         note="The memory read path; recall_count makes 'stored but never retrieved' measurable."),
    Mech("consolidation_laws", "learning",
         produces=["pattern", "interest", "lesson"], consumes=["knowledge_card", "contradiction"],
         module="case_engine/consolidation_laws.py",
         note="Wired 2026-12-09 (CI-1C): the consolidate KS runs the full chain every ~16 events; interests are read by drives, recall ranking and the briefing."),
    Mech("personal_layer", "learning",
         produces=["preference"], consumes=["user_input"],
         module="case_engine/personal.py (migration 032)",
         note="Foundations only: identity + preferences with provenance/supersession."),

    # ---- diagnostics (surface + in-loop) ----
    Mech("diagnose", "spine",
         produces=["failure_localization"],
         consumes=["hypothesis", "contradiction", "flow_report", "memory_diagnostic"],
         module="case_engine/trajectory.py (AgentRx-lite, via autopilot KS)",
         note="Wired 2026-12-09 (CI-1C): eats the flow report + memory decision table; localizations re-enter the loop as opportunities."),
    Mech("memory_diagnostics", "learning",
         produces=["memory_diagnostic"], consumes=["claim", "knowledge_card"],
         module="case_engine/diagnostics.py (EvalMem-lite)",
         note="Wired 2026-12-09 (CI-1C): the diagnose KS calls it with the localization + top gaps as expected facts."),
    Mech("event_chain_verify", "learning",
         produces=["integrity_report"], consumes=["evidence", "claim"],
         module="case_engine/retention.py (verify_event_chain)",
         note="Wired 2026-12-09 (CI-1C): the verify_integrity KS schedules it every ~24 events; a broken chain becomes a defect-class opportunity."),
    Mech("introspection", "learning",
         produces=["flow_report"], consumes=[],
         module="case_engine/introspection.py (PM4Py inversion)",
         note="Wired 2026-12-09 (CI-1C): the diagnose KS consumes the flow report (stalls, loops, unexecuted)."),
    Mech("guide_engine", "interview",
         produces=["guide_probe"], consumes=["architecture"],
         module="case_engine/code_understanding.py + self_exam._socratic_guide_pass",
         note="Wired 2026-12-09 (CI-1C): the socratic_guide self-exam angle asks ICE about ICE; RepoIntel grades each doubt against code."),
    Mech("calibration", "learning",
         produces=["llm_weight"], consumes=["outcome"],
         module="case_engine/calibration.py (Bayesian shrinkage; hypothesis.py consumes)"),
    Mech("pedagogy", "compat", produces=[], consumes=[],
         module="case_engine/pedagogy.py",
         note="Backward-compat shim onto code_understanding; excluded from flow analysis."),
    Mech("replay", "learning", produces=[], consumes=["evidence", "claim"],
         module="case_engine/replay.py",
         note="Round-trip verification; exercised by CI tests, not by the loop."),

    # ---- external participants (first-class, intention 3) ----
    Mech("user_and_agents", "external",
         produces=["user_input"], consumes=["briefing", "question"],
         module="people + Claude/Antigravity via MCP/API",
         note="The user and coding agents: answers, decisions, preferences, approvals — the only source of intent."),
]

_BY_NAME = {m.name: m for m in MECHANISMS}


# ---------------------------------------------------------------------------
# Static audit — no DB, pure declarations. CI-enforced invariants.
# ---------------------------------------------------------------------------
def audit_static() -> dict[str, list[str]]:
    """Structural fragmentation check over the declarations.

    orphan_producers  — a mechanism's output type no OTHER mechanism (or the
                         external participant) consumes: work that flows nowhere.
    starved_consumers — a mechanism needs a type nothing produces.
    duplicate_producers — several mechanisms produce the same type. Informational
                         only: alternative generators are legitimate (several
                         interviewers may all raise questions); the audit reports,
                         it does not ban.
    unmapped_ks        — autopilot knowledge sources missing from the map: the
                         declaration drifted from reality (the guard test fails CI).
    """
    producers: dict[str, list[str]] = {}
    consumers: dict[str, list[str]] = {}
    for m in MECHANISMS:
        if m.role == "compat":
            continue
        for t in m.produces:
            producers.setdefault(t, []).append(m.name)
        for t in m.consumes:
            consumers.setdefault(t, []).append(m.name)

    orphan_producers = sorted(
        f"{name} -> {t}" for t, names in producers.items() for name in names
        if t not in consumers
    )
    starved_consumers = sorted(
        f"{name} <- {t}" for t, names in consumers.items() for name in names
        if t not in producers
    )
    duplicate_producers = sorted(
        f"{t}: {', '.join(sorted(names))}" for t, names in producers.items()
        if len(names) > 1
    )
    unmapped_ks = sorted(
        ks.name for ks in KNOWLEDGE_SOURCES
        if ks.name not in _BY_NAME
    )
    return {
        "orphan_producers": orphan_producers,
        "starved_consumers": starved_consumers,
        "duplicate_producers": duplicate_producers,
        "unmapped_ks": unmapped_ks,
    }


# ---------------------------------------------------------------------------
# Live audit — needs a reachable DB. Checks the loop CLOSES, not just exists.
# ---------------------------------------------------------------------------
async def audit_live(case_id: Optional[str] = None) -> dict[str, object]:
    """Runtime evidence that information actually flows.

    With migration 033, knowledge recall is measurable: cards stored vs
    cards ever recalled, per kind. Questions: raised vs answered. Ledger:
    which origins have actually recorded outcomes. Every number here is
    one SELECT; nothing is cached, nothing is inferred.
    """
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return {"error": "no database pool"}

    out: dict[str, object] = {}
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT kind,
                   COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE COALESCE(recall_count, 0) > 0) AS recalled
            FROM knowledge_cards
            GROUP BY kind ORDER BY kind
            """
        )
        out["knowledge"] = {
            r["kind"]: {"total": int(r["total"]), "recalled": int(r["recalled"])}
            for r in rows
        }
        out["knowledge_never_recalled"] = int(
            sum(max(0, int(r["total"]) - int(r["recalled"])) for r in rows)
        )

        q_rows = await conn.fetch(
            """
            SELECT
              COUNT(*) AS raised,
              COUNT(*) FILTER (WHERE status IN ('answered','resolved','superseded','dismissed')) AS answered
            FROM case_questions
            WHERE ($1::text IS NULL OR case_id = $1)
            """,
            case_id,
        )
        if q_rows:
            out["questions"] = {
                "raised": int(q_rows[0]["raised"]),
                "answered": int(q_rows[0]["answered"]),
            }

        l_rows = await conn.fetch(
            """
            SELECT mechanism, COUNT(*) AS n,
                 COUNT(*) FILTER (WHERE outcome = 'helped') AS helped,
                 COUNT(*) FILTER (WHERE outcome = 'hurt') AS hurt
            FROM outcome_ledger
            WHERE ($1::text IS NULL OR case_id = $1)
            GROUP BY mechanism ORDER BY n DESC
            """,
            case_id,
        )
        out["ledger_origins"] = {
            r["mechanism"]: {"rows": int(r["n"]), "helped": int(r["helped"]), "hurt": int(r["hurt"])}
            for r in l_rows
        }

    static = audit_static()
    out["static"] = static
    return out


def render_findings(audit: dict[str, object]) -> str:
    """Human-readable one-screen audit: what the system knows about its own flow."""
    static = audit.get("static") or {}
    lines = ["mechanism map audit — findings", ""]
    for key, label in (
        ("orphan_producers", "work that flows nowhere"),
        ("starved_consumers", "inputs nothing produces"),
        ("unmapped_ks", "autopilot sources missing from the map"),
    ):
        items = static.get(key) or []  # type: ignore[assignment]
        lines.append(f"{label}: {len(items)}")
        for it in items:
            lines.append(f"  - {it}")
    dups = static.get("duplicate_producers") or []  # type: ignore[assignment]
    lines.append(f"shared types with several producers (informational): {len(dups)}")
    for d in dups:
        lines.append(f"  - {d}")
    k = audit.get("knowledge") or {}
    never = audit.get("knowledge_never_recalled")
    lines.append(f"knowledge cards never recalled: {never} across {len(k)} kinds")
    q = audit.get("questions") or {}
    if q:
        lines.append(f"questions raised/answered: {q.get('raised')}/{q.get('answered')}")
    origins = audit.get("ledger_origins") or {}
    lines.append(f"ledger origins recording outcomes: {len(origins)}")
    for name, stats in sorted(origins.items()):
        lines.append(f"  - {name}: {stats.get('rows')} rows, helped={stats.get('helped')}, hurt={stats.get('hurt')}")
    return "\n".join(lines)
