"""case_engine/calibration.py — data-driven external-LLM evidence weight.

Owner:      Hari ICE Part 4 polish (2026-12-07). Closes the honest note in
            hypothesis._evidence_weight (doc Part 2 §12 shortcut #1): the
            0.4 weight for external-LLM analyses "is a made-up round
            number … a placeholder, not a calibrated value — the
            principled version would calibrate against how often external
            LLM analyses turn out to be right, per LLM and model version."
Purpose:    BE that principled version, honestly:
              1. measure per-LLM reliability from resolved outcomes in the
                 case database;
              2. only replace the 0.4 placeholder when enough resolved
                 outcomes exist (Bayesian shrinkage toward 0.4, so thin
                 data cannot swing the weight);
              3. expose the factors (n, hits, method) — silent scoring is
                 forbidden (Part 3 §0 rule 11).

What counts as an outcome (operationalization, honest about its limits):
    A claim whose supporting evidence includes a MODEL_INFERENCE row with
    source_llm set, linked to a hypothesis whose status became CONFIRMED
    or FALSIFIED:
        SUPPORTS    -> CONFIRMED   = the LLM-backed support was right (hit)
        CONTRADICTS -> FALSIFIED   = the LLM-backed doubt was right (hit)
        SUPPORTS    -> FALSIFIED   = miss
        CONTRADICTS -> CONFIRMED   = miss
    Hypothesis status is itself evidence-weighted, so this measures
    agreement with what the investigation concluded, not ground truth;
    the calibration report says so.

Formula (Bayesian shrinkage toward the placeholder):
    weight(llm) = (hits + PRIOR_MEAN * PRIOR_STRENGTH)
                  / (n + PRIOR_STRENGTH)
    used only when n >= MIN_SAMPLES (else exactly the 0.4 placeholder).

Env:
    ICE_LLM_WEIGHT_CALIBRATION  off | auto (default auto)
        auto: the first external_llm_weight() call in a process computes
              the table once and caches it (TTL below); with no resolved
              outcomes in the database the table is empty and every
              weight stays the 0.4 placeholder — zero silent change.
        off:  always the placeholder (the B-baselines can pin this).
    ICE_LLM_WEIGHT_CACHE_TTL    seconds (default 600)
    ICE_LLM_WEIGHT_MIN_SAMPLES  default 20
"""

import logging
import os
import time
from datetime import datetime, timezone
logger = logging.getLogger("case_engine.calibration")

# Placeholder this module exists to calibrate — must match the value in
# hypothesis._evidence_weight (single source of truth would be better, but
# hypothesis must not import this module's DB scan at import time).
PLACEHOLDER_WEIGHT = 0.4

PRIOR_MEAN = 0.4      # shrinkage target == the placeholder
PRIOR_STRENGTH = 10.0  # ~10 pseudo-observations: thin data cannot swing far
DEFAULT_MIN_SAMPLES = 20
DEFAULT_CACHE_TTL = 600.0

_cache: dict = {"computed_at": 0.0, "table": {}, "computed": False}


def _min_samples() -> int:
    try:
        return int(os.getenv("ICE_LLM_WEIGHT_MIN_SAMPLES", DEFAULT_MIN_SAMPLES))
    except ValueError:
        return DEFAULT_MIN_SAMPLES


def _ttl() -> float:
    try:
        return float(os.getenv("ICE_LLM_WEIGHT_CACHE_TTL", DEFAULT_CACHE_TTL))
    except ValueError:
        return DEFAULT_CACHE_TTL


def _mode() -> str:
    return (os.getenv("ICE_LLM_WEIGHT_CALIBRATION", "auto") or "auto").strip().lower()


def _max_weight() -> float:
    """Ceiling for a calibrated weight (default: the 0.4 placeholder itself).

    Merge review 2026-12-07: the AGENTS/CLAUDE contract says the external-LLM
    weight is a deliberate placeholder that must not be RAISED. Calibration
    is also self-referential (outcomes are hypothesis statuses that this
    weight helps decide), so an upward-only feedback loop is the dangerous
    direction. By default calibration may therefore only LOWER the weight
    for an LLM whose analyses keep disagreeing with the conclusions; raising
    it needs an explicit, recorded decision (ICE_LLM_WEIGHT_MAX > 0.4).
    """
    try:
        cap = float(os.getenv("ICE_LLM_WEIGHT_MAX", str(PLACEHOLDER_WEIGHT)))
    except ValueError:
        cap = PLACEHOLDER_WEIGHT
    return min(1.0, max(0.0, cap))


def _cache_fresh() -> bool:
    return _cache["computed"] and (time.monotonic() - _cache["computed_at"]) < _ttl()


def _shrunk_weight(n: int, hits: int) -> float:
    """Bayesian shrinkage toward the placeholder (pure, unit-testable).

    weight = (hits + PRIOR_MEAN * PRIOR_STRENGTH) / (n + PRIOR_STRENGTH)
    Thin data stays near 0.4; only consistent outcomes move it.
    """
    return (hits + PRIOR_MEAN * PRIOR_STRENGTH) / (n + PRIOR_STRENGTH)


async def compute_external_llm_reliability() -> dict:
    """Scan resolved outcomes; returns the per-LLM reliability table.

    Returns:
        {"computed_at": iso, "per_llm": {llm: {"n", "hits", "weight",
        "method"}}, "note": str}

    Never raises on empty tables; raises DatabaseUnavailableError only
    when there is no pool (same contract as the rest of case_engine).
    """
    from db.connection import get_pool
    from case_engine.exceptions import DatabaseUnavailableError

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool for calibration")

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT e.source_llm AS llm,
                   ge.relation AS relation,
                   h.status AS hstatus,
                   COUNT(*) AS n
            FROM claims c
            JOIN evidence_graph_edges ge
                 ON ge.from_node = c.claim_id AND ge.from_type = 'claim'
            JOIN hypotheses h ON h.hypothesis_id = ge.to_node
            JOIN evidence e ON e.evidence_id = ANY(c.supporting_evidence_ids)
            WHERE e.evidence_type IN ('MODEL_INFERENCE', 'MODEL_SUMMARY')
              AND e.source_llm IS NOT NULL
              AND ge.relation IN ('SUPPORTS', 'CONTRADICTS')
              AND h.status IN ('CONFIRMED', 'FALSIFIED')
            GROUP BY 1, 2, 3
            """
        )

    per_llm: dict = {}
    for row in rows:
        llm = row["llm"]
        stats = per_llm.setdefault(llm, {"n": 0, "hits": 0})
        n = int(row["n"])
        stats["n"] += n
        hit = (row["relation"] == "SUPPORTS" and row["hstatus"] == "CONFIRMED") or (
            row["relation"] == "CONTRADICTS" and row["hstatus"] == "FALSIFIED"
        )
        if hit:
            stats["hits"] += n

    min_samples = _min_samples()
    cap = _max_weight()
    table: dict = {}
    for llm, stats in per_llm.items():
        n, hits = stats["n"], stats["hits"]
        capped = False
        uncapped = None
        if n >= min_samples:
            weight = _shrunk_weight(n, hits)
            method = "calibrated"
            if weight > cap:
                uncapped, weight, capped = weight, cap, True
        else:
            weight = PLACEHOLDER_WEIGHT
            method = "placeholder_insufficient_samples"
        table[llm] = {
            "n": n,
            "hits": hits,
            "weight": round(min(1.0, max(0.0, weight)), 4),
            "method": method,
            "capped": capped,
            "uncapped_weight": round(uncapped, 4) if uncapped is not None else None,
        }

    _cache["computed"] = True
    _cache["computed_at"] = time.monotonic()
    _cache["table"] = table
    return {
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "per_llm": table,
        "note": (
            "Outcomes are hypothesis CONFIRMED/FALSIFIED statuses, which are "
            "themselves evidence-weighted — this measures agreement with the "
            "investigation's conclusions, not external ground truth. Weights "
            "shrink toward the 0.4 placeholder (prior strength "
            f"{PRIOR_STRENGTH}) and replace it only at n >= {min_samples}."
        ),
    }


async def external_llm_weight(source_llm: str) -> tuple:
    """(weight, factors) for one external LLM.

    Placeholder (0.4) unless calibration mode is auto AND a fresh table
    has been computed for a source_llm with enough samples. Factors expose
    n/hits/method — silent scoring is forbidden.
    """
    if not source_llm:
        return PLACEHOLDER_WEIGHT, {"method": "placeholder_no_llm"}

    if _mode() == "off":
        return PLACEHOLDER_WEIGHT, {"method": "placeholder_mode_off"}

    if not _cache_fresh():
        try:
            await compute_external_llm_reliability()
        except Exception as exc:
            # Calibration must never break the confidence loop; the
            # placeholder is the honest fallback and the factors say so.
            logger.debug("LLM weight calibration unavailable: %s", exc)
            return PLACEHOLDER_WEIGHT, {"method": "placeholder_scan_failed"}

    entry = _cache["table"].get(source_llm)
    if entry is None:
        return PLACEHOLDER_WEIGHT, {"method": "placeholder_no_data"}
    if entry["method"] != "calibrated":
        return PLACEHOLDER_WEIGHT, {
            "method": entry["method"],
            "n": entry["n"],
            "hits": entry["hits"],
        }
    weight = entry["weight"]
    capped = entry.get("capped", False)
    cap = _max_weight()
    if weight > cap:  # defense in depth: a table computed under another cap
        weight, capped = cap, True
    return weight, {
        "method": "calibrated",
        "n": entry["n"],
        "hits": entry["hits"],
        "capped": capped,
        "uncapped_weight": entry.get("uncapped_weight") or (entry["weight"] if capped else None),
    }


def calibration_report_sync() -> dict:
    """The cached table without a DB scan (for routes/status surfaces)."""
    return {
        "mode": _mode(),
        "computed": _cache["computed"],
        "per_llm": dict(_cache["table"]),
        "placeholder": PLACEHOLDER_WEIGHT,
        "min_samples": _min_samples(),
        "prior_mean": PRIOR_MEAN,
        "prior_strength": PRIOR_STRENGTH,
    }


def reset_calibration_cache() -> None:
    """Test/ops hook: drop the in-process cache."""
    _cache["computed"] = False
    _cache["computed_at"] = 0.0
    _cache["table"] = {}
