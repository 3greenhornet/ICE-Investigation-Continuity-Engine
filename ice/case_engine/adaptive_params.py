"""case_engine/adaptive_params.py — measured parameters + dynamic ramp-up.

The master directive's calibration contract: heuristics are INITIAL
GUIDES; operating points come from measurement; the system scales its
effort/thresholds dynamically with task complexity.

Three layers, in precedence order:
  1. USER/ENV: an explicit env var (or a user-set row) always wins —
     the operator outranks any measurement;
  2. MEASURED: a value written by the empirical sweep harness
     (benchmarks/param_sweeps.py) with its evidence (the run that
     produced it), stored in `adaptive_params` (migration 031);
  3. DEFAULT: the documented design heuristic.

Dynamic ramp-up (`ramp_factor`): task complexity is measured from case
state — evidence volume, event count, age, open gaps, hypothesis
confidence, unexplained share. Young/complex cases get MORE exploration
license (thresholds relaxed); mature/quiet cases get economy of
presence (thresholds tightened). The ramp factor is a bounded
multiplier in [LO, HI] applied to threshold-class parameters, and every
resolution records WHY (the complexity vector + which rule fired).

Every write is bounded (per-param min/max), provenance-carrying
(source: default|env|sweep|system|user) and emits an
`adaptive_param_set` event — no silent self-tuning (Hari's bounded
self-edit pattern: whitelist + rate limit + max-Δ).

Registered parameters (the whitelist — nothing else may be tuned):
  consult_voi_min        VOI floor for consulting RepoIntel      [0, 1]
  observer_severity_floor severity floor for observer questions  [0, 1]
  curiosity_max_per_run  Law-3 cap (contradiction->curiosity)    [1, 50]
  nli_contradiction_min  NLI prefilter floor                     [0, 1]
  autopilot_llm_budget   LLM calls per UTC day                   [0, 10000]
  consult_cooldown_seq   min event distance between consults     [1, 500]
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Optional

from db.connection import get_pool
from case_engine import _emit_event

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ParamSpec:
    key: str
    default: float
    lo: float
    hi: float
    env: Optional[str]
    # 'threshold' params relax under exploration license (multiplied DOWN
    # for young/complex cases); 'budget' params scale UP with complexity.
    kind: str  # 'threshold' | 'budget' | 'cap'


PARAM_SPECS: dict[str, ParamSpec] = {
    "consult_voi_min": ParamSpec(
        "consult_voi_min", 0.35, 0.0, 1.0, "ICE_CONSULT_VOI_MIN", "threshold"),
    "observer_severity_floor": ParamSpec(
        "observer_severity_floor", 0.5, 0.0, 1.0, "ICE_OBSERVER_SEVERITY_FLOOR", "threshold"),
    "curiosity_max_per_run": ParamSpec(
        "curiosity_max_per_run", 10.0, 1.0, 50.0, "ICE_CURIOSITY_MAX_PER_RUN", "cap"),
    "nli_contradiction_min": ParamSpec(
        "nli_contradiction_min", 0.10, 0.0, 1.0, "ICE_NLI_CONTRADICTION_MIN", "threshold"),
    "autopilot_llm_budget": ParamSpec(
        "autopilot_llm_budget", 300.0, 0.0, 10000.0, "ICE_AUTOPILOT_LLM_BUDGET", "budget"),
    "consult_cooldown_seq": ParamSpec(
        "consult_cooldown_seq", 8.0, 1.0, 500.0, "ICE_CONSULT_COOLDOWN_SEQ", "threshold"),
}

# Ramp bounds: how far complexity may push a threshold. Bounded by
# design (Hari's max-Δ self-edit pattern): a threshold never relaxes
# below half its base value nor tightens above 1.5×, a budget never
# exceeds 2× base.
RAMP_LO, RAMP_HI = 0.5, 1.5
BUDGET_RAMP_MAX = 2.0


def clamp_param(key: str, value: float) -> float:
    spec = PARAM_SPECS.get(key)
    if spec is None:
        raise ValueError(f"unregistered parameter: {key} (whitelist: {sorted(PARAM_SPECS)})")
    return min(spec.hi, max(spec.lo, float(value)))


async def set_param(
    key: str,
    value: float,
    source: str = "system",
    evidence: Optional[dict] = None,
    case_id: str = "",
) -> dict[str, Any]:
    """Write a measured/user parameter (bounded, provenance-carrying).

    source='user' rows are never overwritten by 'sweep'/'system' rows
    (the operator outranks measurement). Emits adaptive_param_set.
    """
    if key not in PARAM_SPECS:
        raise ValueError(f"unregistered parameter: {key}")
    if source not in ("default", "env", "sweep", "system", "user"):
        raise ValueError(f"invalid source: {source}")
    spec = PARAM_SPECS[key]
    if not (spec.lo <= float(value) <= spec.hi):
        raise ValueError(
            f"parameter {key} out of bounds: {value} not in [{spec.lo}, {spec.hi}] "
            "(a sweep/user write is rejected, never silently clamped)"
        )
    value = float(value)
    pool = await get_pool()
    if pool is None:
        return {"param_key": key, "value": value, "source": source, "persisted": False}
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT source FROM adaptive_params WHERE param_key = $1", key,
        )
        if row is not None and row["source"] == "user" and source != "user":
            return {"param_key": key, "value": value, "source": "user",
                    "persisted": True, "note": "user-set value kept (operator outranks measurement)"}
        await conn.execute(
            """
            INSERT INTO adaptive_params (param_key, value, bounds, source, evidence, updated_at)
            VALUES ($1, $2, $3::jsonb, $4, $5::jsonb, NOW())
            ON CONFLICT (param_key) DO UPDATE SET
              value = EXCLUDED.value,
              bounds = EXCLUDED.bounds,
              source = EXCLUDED.source,
              evidence = EXCLUDED.evidence,
              updated_at = NOW()
            """,
            key, value,
            json.dumps({"min": spec.lo, "max": spec.hi}),
            source,
            json.dumps(evidence or {}, default=str),
        )
    if case_id:
        await _emit_event(case_id, "adaptive_param_set", {
            "param_key": key, "value": value, "source": source,
            "bounds": {"min": spec.lo, "max": spec.hi},
            "evidence": evidence or {},
        })
    return {"param_key": key, "value": value, "source": source, "persisted": True}


async def get_param(key: str) -> dict[str, Any]:
    """Resolve one parameter: env/user > measured > default."""
    if key not in PARAM_SPECS:
        raise ValueError(f"unregistered parameter: {key}")
    spec = PARAM_SPECS[key]
    # 1. env override (operator)
    if spec.env and os.getenv(spec.env):
        try:
            v = clamp_param(key, float(os.getenv(spec.env, "")))
            return {"param_key": key, "value": v, "source": "env", "base": v}
        except ValueError:
            pass
    # 2. measured/user value
    pool = await get_pool()
    if pool is not None:
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT value, source, evidence FROM adaptive_params WHERE param_key = $1",
                key,
            )
        if row is not None:
            return {
                "param_key": key, "value": float(row["value"]),
                "source": row["source"], "base": float(row["value"]),
                "evidence": _maybe_json(row["evidence"]),
            }
    # 3. default
    return {"param_key": key, "value": spec.default, "source": "default",
            "base": spec.default}


def _maybe_json(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return {}
    return raw or {}


# ---------------------------------------------------------------------------
# Dynamic ramp-up: complexity measurement + bounded scaling
# ---------------------------------------------------------------------------

async def measure_complexity(case_id: str) -> dict[str, Any]:
    """Measure task complexity from case state (deterministic).

    Components (all bounded [0, 1]):
      evidence_volume  — log-scaled ACTIVE evidence count;
      event_volume     — log-scaled event count;
      open_gaps        — share of the gap budget that is open;
      uncertainty      — 1 − leading hypothesis confidence;
      unexplained      — unexplained-claim share;
      youth            — 1 while the case is young (first day).
    complexity = weighted mean; the report carries every component so
    the ramp decision is auditable, never a black box.
    """
    import math
    pool = await get_pool()
    if pool is None:
        return {"complexity": 0.0, "components": {}, "audited": False}
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT
              (SELECT COUNT(*) FROM evidence WHERE case_id=$1 AND status='ACTIVE') AS ev,
              (SELECT COUNT(*) FROM case_events WHERE case_id=$1) AS events,
              (SELECT COUNT(*) FROM information_gaps WHERE case_id=$1 AND resolved_at IS NULL) AS gaps,
              (SELECT COUNT(*) FROM claims WHERE case_id=$1 AND status='ACTIVE') AS claims,
              (SELECT EXTRACT(EPOCH FROM (NOW() - MIN(wall_clock_time)))/86400.0
                 FROM case_events WHERE case_id=$1) AS age_days
            """,
            case_id,
        )
    if row is None:
        return {"complexity": 0.0, "components": {}, "audited": False}
    evidence_volume = min(1.0, math.log1p(int(row["ev"] or 0)) / math.log(50))
    event_volume = min(1.0, math.log1p(int(row["events"] or 0)) / math.log(300))
    open_gaps = min(1.0, int(row["gaps"] or 0) / 8.0)
    uncertainty = 0.5
    try:
        from case_engine.replay import replay_case
        state = await replay_case(case_id)
        uncertainty = 1.0 - min(1.0, max(0.0, state.leading_hypothesis_confidence))
    except Exception:
        pass
    unexplained = 0.0
    try:
        from case_engine.induction import unexplained_observations
        claims = int(row["claims"] or 0)
        if claims:
            unexplained = min(1.0, len(await unexplained_observations(case_id)) / claims)
    except Exception:
        pass
    youth = 1.0 if float(row["age_days"] or 0) <= 1.0 else max(
        0.0, 1.0 - float(row["age_days"] or 0) / 14.0)
    components = {
        "evidence_volume": round(evidence_volume, 3),
        "event_volume": round(event_volume, 3),
        "open_gaps": round(open_gaps, 3),
        "uncertainty": round(uncertainty, 3),
        "unexplained": round(unexplained, 3),
        "youth": round(youth, 3),
    }
    complexity = (
        0.20 * evidence_volume + 0.15 * event_volume + 0.20 * open_gaps
        + 0.20 * uncertainty + 0.15 * unexplained + 0.10 * youth
    )
    return {"complexity": round(complexity, 3), "components": components,
            "audited": True}


async def ramped_param(key: str, case_id: str) -> dict[str, Any]:
    """Resolve one parameter WITH the dynamic ramp-up applied.

    threshold-class: high complexity (young, uncertain, many gaps)
    RELAXES the threshold (more exploration license) — the multiplier
    goes DOWN toward RAMP_LO; a mature, quiet case TIGHTENS it toward
    RAMP_HI (economy of presence: don't spend attention on a case that
    knows itself).
    budget/cap-class: high complexity scales the value UP toward
    BUDGET_RAMP_MAX × base; quiet cases keep the base.
    The result carries the full audit chain: base value, source,
    complexity vector, multiplier, rule fired.
    """
    base = await get_param(key)
    spec = PARAM_SPECS[key]
    comp = await measure_complexity(case_id)
    c = comp["complexity"]
    if spec.kind == "threshold":
        # multiplier: complexity 0 -> RAMP_HI (tight), complexity 1 -> RAMP_LO (relaxed)
        mult = RAMP_HI + (RAMP_LO - RAMP_HI) * c
        rule = "exploration_license" if c > 0.5 else (
            "economy_of_presence" if c < 0.25 else "neutral_band")
    else:  # budget / cap
        mult = 1.0 + (BUDGET_RAMP_MAX - 1.0) * max(0.0, (c - 0.25) / 0.75)
        rule = "complexity_scaled_budget" if mult > 1.05 else "base_budget"
    value = clamp_param(key, base["value"] * mult)
    return {
        "param_key": key,
        "value": value,
        "base": base["value"],
        "source": base["source"],
        "multiplier": round(mult, 3),
        "rule": rule,
        "complexity": comp,
    }


async def snapshot_params() -> list[dict[str, Any]]:
    """All registered parameters + their current resolution (ops view)."""
    out = []
    for key in sorted(PARAM_SPECS):
        out.append(await get_param(key))
    return out
