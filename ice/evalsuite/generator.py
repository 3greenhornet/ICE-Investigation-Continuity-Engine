"""evalsuite.generator — dynamic scenario generation with planted ground truth.

The replacement for "five fixed fixture cases": every run draws NEW
scenarios from a seeded generator, so the engine cannot be tuned to the
test set and the measured numbers carry real sampling uncertainty.

Design rules (the anti-leakage contract):
  1. The engine receives ONLY what a real investigator would supply:
     prose evidence sentences and document rows. Ground truth (root
     cause, the planted contradiction pair) never crosses the engine
     boundary — it lives in the harness only.
  2. Difficulty is a KNOB, not an accident: whether the planted
     contradiction carries an antonym cue the deterministic detector can
     use, how much distractor noise surrounds it, how many near
     duplicates inflate the corpus.
  3. Round-trip verification: after materialization the harness checks
     that the planted statements actually became claims (deterministic
     extraction is sentence-based); a scenario whose ground truth did
     not survive ingestion is reported as a GENERATOR issue, not scored
     against the engine.

Scenario structure (per case):
  - one root-cause fault (service, metric, mechanism, free-text signal)
  - 3-6 supporting statements about the root cause's service/metric
  - 2 planted contradiction statements (same subject; value cue chosen
    from the detector's curated antonym pairs when difficulty.cue=True)
  - n_noise distractor statements about OTHER services/metrics
  - duplicate_rate fraction of near-duplicate restatements
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Optional


SERVICES = [
    "checkout", "auth", "payments", "inventory", "search", "notifications",
    "reporting", "sessions", "orders", "shipping", "pricing", "ledger",
]
METRICS = [
    "latency p99", "error rate", "memory usage", "cpu utilization",
    "cache hit rate", "queue depth", "connection count", "gc pause time",
    "request throughput", "disk usage",
]
FAULT_MECHANISMS = [
    ("connection pool exhaustion", "saturated"),
    ("memory leak", "leaked"),
    ("certificate expiry", "expired"),
    ("config drift", "misconfigured"),
    ("database lock contention", "blocked"),
    ("gc pause storm", "stalled"),
    ("queue backlog", "backed up"),
    ("cache stampede", "thundered"),
]
# Antonym cue pairs matching contradiction._ANTONYM_CUES (the curated
# detector vocabulary) — used when difficulty.cue is True so the
# deterministic detector has a real signal to find.
CUE_PAIRS = [
    ("spiked", "dropped"),
    ("increased", "decreased"),
    ("rose", "fell"),
    ("regressed", "improved"),
    ("healthy", "down"),
    ("available", "unavailable"),
    ("enabled", "disabled"),
    ("present", "missing"),
]
# Value-direction pairs for cue-absent contradictions: same subject,
# different values, NO antonym cue word — the honest-miss class the
# deterministic detector is expected (and allowed) to miss offline.
VALUE_PAIRS = [
    ("41 ms", "38 ms"),
    ("1.9 GB", "2.3 GB"),
    ("97 percent", "96.2 percent"),
    ("812 requests per second", "844 requests per second"),
]


@dataclass
class Difficulty:
    """Knobs that make the detection task easier or harder."""

    cue: bool = True            # antonym cue present in the planted pair
    n_noise: int = 6            # distractor statements
    duplicate_rate: float = 0.0 # near-duplicate restatements fraction
    paraphrase: bool = False    # paraphrase the planted statements


@dataclass
class ScenarioSpec:
    """Pure (pre-DB) scenario: texts + ground truth."""

    seed: int
    title: str
    objective: str
    root_cause: str                      # ground truth: mechanism text
    root_service: str
    root_metric: str
    statements: list                     # (text, evidence_type) rows
    planted_a: str                       # ground truth: contradiction
    planted_b: str                       # (harness-only, never leaked)
    difficulty: Difficulty = field(default_factory=Difficulty)

    def ground_truth_summary(self) -> dict:
        return {
            "root_cause": self.root_cause,
            "root_service": self.root_service,
            "root_metric": self.root_metric,
            "planted_a": self.planted_a,
            "planted_b": self.planted_b,
            "cue": self.difficulty.cue,
            "n_noise": self.difficulty.n_noise,
            "duplicate_rate": self.difficulty.duplicate_rate,
        }


def _supporting_statement(rng, service, metric, mechanism, verb):
    templates = [
        f"The {service} service {verb} after the {mechanism} began.",
        f"{metric.capitalize()} on {service} degraded at the same window.",
        f"Engineers observed {mechanism} on the {service} deployment.",
        f"The {service} dashboard shows {metric} outside its normal band.",
        f"Logs from {service} are consistent with {mechanism}.",
    ]
    return rng.choice(templates)


def _noise_statement(rng, service, metric):
    templates = [
        f"The {service} service is healthy; {metric} is within its normal band.",
        f"{service} reported no incidents; {metric} remained flat all day.",
        f"Routine maintenance on {service} completed with {metric} unchanged.",
        f"The {service} team confirmed {metric} has been stable this week.",
        f"{metric.capitalize()} on {service} matches last week's baseline.",
    ]
    return rng.choice(templates)


def _duplicate_of(rng, text):
    """Near-duplicate: same tokens, shuffled clause or filler prefix."""
    fillers = [
        "Also, ", "In addition, ", "Separately, ", "Note that ", "Again: ",
    ]
    return rng.choice(fillers) + text[0].lower() + text[1:]


def _paraphrase(rng, text):
    swaps = [
        ("The", "The reported"), ("service", "component"),
        ("shows", "indicates"), ("observed", "noted"),
        ("began", "started"), ("degraded", "worsened"),
        ("normal band", "expected range"), ("flat", "unchanged"),
    ]
    out = text
    for a, b in swaps:
        if rng.random() < 0.6:
            out = out.replace(a, b)
    return out


def generate_spec(seed: int, difficulty: Optional[Difficulty] = None) -> ScenarioSpec:
    """Draw one scenario. Pure — no engine, no DB, no side effects."""
    rng = random.Random(seed)
    difficulty = difficulty or Difficulty()
    service = rng.choice(SERVICES)
    other_services = [s for s in rng.sample(SERVICES, k=min(4, len(SERVICES))) if s != service][:3]
    metric = rng.choice(METRICS)
    mechanism, participle = rng.choice(FAULT_MECHANISMS)

    # -- root-cause signal statements --------------------------------------
    statements = []
    n_support = rng.randint(3, 5)
    for i in range(n_support):
        text = _supporting_statement(rng, service, metric, mechanism, participle)
        if difficulty.paraphrase:
            text = _paraphrase(rng, text)
        statements.append((text, "HUMAN_ASSERTION"))

    # -- planted contradiction ----------------------------------------------
    subject = f"the {service} {metric}"
    if difficulty.cue:
        cue_a, cue_b = rng.choice(CUE_PAIRS)
        planted_a = f"{subject.capitalize()} {cue_a} sharply this morning."
        planted_b = f"{subject.capitalize()} {cue_b} sharply this morning."
    else:
        val_a, val_b = rng.choice(VALUE_PAIRS)
        planted_a = f"{subject.capitalize()} is at {val_a} this morning."
        planted_b = f"{subject.capitalize()} is at {val_b} this morning."
    if difficulty.paraphrase:
        planted_a = _paraphrase(rng, planted_a)
        planted_b = _paraphrase(rng, planted_b)
    # interleave the pair with the noise so position is not a tell
    statements.append((planted_a, "MEASUREMENT"))
    statements.append((planted_b, "MEASUREMENT"))

    # -- distractor noise ----------------------------------------------------
    for _ in range(difficulty.n_noise):
        s = rng.choice(other_services or [service])
        m = rng.choice([x for x in METRICS if x != metric])
        statements.append((_noise_statement(rng, s, m), "MEASUREMENT"))

    # -- near-duplicates -----------------------------------------------------
    n_dups = int(round(difficulty.duplicate_rate * len(statements)))
    for _ in range(n_dups):
        base = rng.choice(statements)[0]
        statements.append((_duplicate_of(rng, base), "HUMAN_ASSERTION"))
    rng.shuffle(statements)

    root_cause = f"{mechanism} on the {service} service"
    return ScenarioSpec(
        seed=seed,
        title=f"Generated incident {seed}",
        objective=f"Find the root cause of the {metric} anomaly on {service}",
        root_cause=root_cause,
        root_service=service,
        root_metric=metric,
        statements=statements,
        planted_a=planted_a,
        planted_b=planted_b,
        difficulty=difficulty,
    )


# ---------------------------------------------------------------------------
# Materialization: run the scenario through the REAL engine.
# ---------------------------------------------------------------------------


async def materialize(spec: ScenarioSpec, tag: str = "") -> dict:
    """Create the case, ingest every statement, extract claims.

    Returns {"case_id", "evidence_ids", "claims": [Claim...],
    "planted_claim_ids": (a, b) or None, "generator_ok": bool}.

    The engine sees ONLY the statement texts — the ground truth in the
    spec (root_cause, planted pair) is never passed in. If the planted
    statements do not become claims (deterministic extraction is
    sentence-based; a paraphrase could break it), the scenario is marked
    generator_ok=False and excluded from scoring rather than scored as
    an engine miss.
    """
    from case_engine.case import create_case
    from case_engine.claim import extract_claims, get_claims_for_case
    from case_engine.evidence import _create_source, ingest_evidence

    title = f"{spec.title}{(' ' + tag) if tag else ''}"
    case = await create_case(
        title, spec.objective, case_type="debug"
    )
    src = await _create_source(case.case_id, "HUMAN", None)
    evidence_ids = []
    for text, etype in spec.statements:
        ev = await ingest_evidence(
            case.case_id, text, src.source_id, etype
        )
        evidence_ids.append(ev.evidence_id)
        await extract_claims(ev.evidence_id)

    claims = [
        c for c in await get_claims_for_case(case.case_id)
        if c.status == "ACTIVE"
    ]
    planted_ids = None
    for c in claims:
        if spec.planted_a[:60] in c.statement:
            for d in claims:
                if spec.planted_b[:60] in d.statement and d.claim_id != c.claim_id:
                    planted_ids = (c.claim_id, d.claim_id)
                    break
            break

    return {
        "case_id": case.case_id,
        "evidence_ids": evidence_ids,
        "claims": claims,
        "planted_claim_ids": planted_ids,
        "generator_ok": planted_ids is not None,
    }
