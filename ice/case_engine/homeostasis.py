"""case_engine/homeostasis.py — homeostatic drive dynamics (Hari synthesis).

Hari's `psyche/state.py` keeps per-drive setpoints, applies
`asymptotic_update` (rise fast toward a target, fall fast toward 0,
never overshoot: `new = cur + α·δ·(1−cur)` upward and
`cur + α·δ·cur` downward, α = 0.25), lets pressures `natural_drift`
back to baseline, and computes a homeostatic reward
`−Σ wᵢ(vᵢ−setpointᵢ)²`. ICE computes pressures from case state
(`drives.py`) but had no trajectory: satiation was implicit and there
was no velocity — a pressure RISING fast armed nothing more than one
sitting still, and a resolved-and-recurring pressure ping-ponged.

This module adds the missing half without re-inventing the drives:

  * `update_drive_dynamics(case_id, observed)` — one write-through step:
    load the previous smoothed pressures, compute velocity
    (observed − EMA), apply the asymptotic update toward the observed
    value, apply drift toward baseline, persist (migration 031) with a
    bounded history ring;
  * `homeostatic_reward(pressures)` — Hari's viability signal over the
    six drives with ICE's setpoints;
  * `desire_tension(pressure, velocity)` — Hari's volition arming
    formula `clamp((pressure − 0.4)/0.6 + velocity·2.0)`: rising
    pressures outrank stable ones (the autopilot's Thompson sampling
    can use it as a prior; nothing here bypasses it).

Deterministic, no LLM, every step bounded and persisted.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from db.connection import get_pool

logger = logging.getLogger(__name__)

# Hari's asymptotic update rate (psyche/state.py α = 0.25).
ALPHA = 0.25
# Velocity smoothing: EMA coefficient for the smoothed pressure.
EMA_BETA = 0.6
# Drift per step toward baseline (Hari's natural_drift, gentle).
DRIFT_RATE = 0.05
# History ring size (bounded; the trajectory is diagnostic, not a log).
HISTORY_MAX = 50

# ICE's homeostatic setpoints per drive: the tension the system wants to
# hold. Deliberately low — Hari's lesson "LLMs try too hard" / economy of
# presence: a healthy case rests near 0 on every drive except care.
DEFAULT_SETPOINTS: dict[str, float] = {
    "coherence": 0.10,
    "completion": 0.15,
    "maintenance": 0.05,
    "curiosity": 0.20,
    "care": 0.35,
    "rest": 0.60,
}

_DRIVE_WEIGHTS: dict[str, float] = {
    "coherence": 1.0,
    "completion": 0.7,
    "maintenance": 0.8,
    "curiosity": 0.5,
    "care": 0.6,
    "rest": 0.3,
}


def asymptotic_update(current: float, target: float, alpha: float = ALPHA) -> float:
    """Hari's bounded update: rise toward target without overshooting.

    up:   new = cur + α·(target−cur)·(1−cur)
    down: new = cur + α·(target−cur)·cur
    Result is always inside [0, 1) when both inputs are.
    """
    current = min(max(current, 0.0), 1.0)
    target = min(max(target, 0.0), 1.0)
    delta = target - current
    if delta >= 0:
        return round(current + alpha * delta * (1.0 - current), 4)
    return round(current + alpha * delta * current, 4)


def desire_tension(pressure: float, velocity: float) -> float:
    """Hari's volition arming signal: rising pressure outranks stable.

    tension = clamp01((pressure − 0.4)/0.6 + velocity·2.0)
    A drive at 0.5 sitting still is below the arming line; the same
    drive rising at +0.2/step arms at 0.67.
    """
    base = max(0.0, pressure - 0.4) / 0.6
    return round(min(1.0, max(0.0, base + velocity * 2.0)), 4)


def homeostatic_reward(pressures: dict[str, float]) -> float:
    """Hari's viability signal: −Σ wᵢ(vᵢ−setpointᵢ)², in [−1, 0].

    0 = every drive exactly at its setpoint (viable); toward −1 = the
    case is far from homeostasis on weighted drives. Used as a health
    signal, never as a self-grading reward.
    """
    total = 0.0
    for drive, weight in _DRIVE_WEIGHTS.items():
        v = float(pressures.get(drive, 0.0) or 0.0)
        setpoint = DEFAULT_SETPOINTS.get(drive, 0.1)
        total += weight * (v - setpoint) ** 2
    return round(-min(1.0, total), 4)


async def update_drive_dynamics(
    case_id: str,
    observed: dict[str, float],
) -> dict[str, Any]:
    """One homeostatic step for the case's drives (write-through).

    Reads the previous smoothed pressures, computes velocity
    (observed − smoothed), applies the asymptotic update toward the
    observed value with drift toward baseline, and persists the new
    state + a bounded history ring. Returns the dynamics view:
    {smoothed, velocity, setpoints, reward, tensions}.
    Idempotent per call; safe under concurrency (last write wins — the
    dynamics are diagnostic, not authoritative).
    """
    pool = await get_pool()
    if pool is None:
        # Degraded mode: pure computation, no persistence.
        smoothed = {k: asymptotic_update(0.0, float(v or 0.0)) for k, v in observed.items()}
        velocity = {k: round(float(v or 0.0) - smoothed.get(k, 0.0), 4)
                    for k, v in observed.items()}
        return {
            "smoothed": smoothed, "velocity": velocity,
            "setpoints": DEFAULT_SETPOINTS,
            "reward": homeostatic_reward(observed),
            "tensions": {k: desire_tension(float(v or 0.0), velocity.get(k, 0.0))
                         for k, v in observed.items()},
            "persisted": False,
        }

    async with pool.acquire() as conn:
        prev = await conn.fetchrow(
            "SELECT pressures, setpoints, history FROM drive_dynamics WHERE case_id = $1",
            case_id,
        )
    prev_smoothed: dict[str, float] = {}
    setpoints = dict(DEFAULT_SETPOINTS)
    history: list[dict] = []
    if prev is not None:
        import json as _json
        for col, into in (("pressures", prev_smoothed), ("setpoints", setpoints)):
            raw = prev[col]
            if isinstance(raw, str):
                try:
                    raw = _json.loads(raw)
                except (TypeError, ValueError):
                    raw = {}
            if isinstance(raw, dict):
                into.update({k: float(v) for k, v in raw.items()
                             if isinstance(v, (int, float))})
        raw_hist = prev["history"]
        if isinstance(raw_hist, str):
            try:
                raw_hist = _json.loads(raw_hist)
            except (TypeError, ValueError):
                raw_hist = []
        if isinstance(raw_hist, list):
            history = raw_hist[-HISTORY_MAX:]

    smoothed: dict[str, float] = {}
    velocity: dict[str, float] = {}
    now = datetime.now(timezone.utc)
    for drive in DEFAULT_SETPOINTS:
        obs = min(1.0, max(0.0, float(observed.get(drive, 0.0) or 0.0)))
        prev_val = prev_smoothed.get(drive, 0.0)
        # drift the previous value toward baseline first (Hari's
        # natural_drift), THEN move asymptotically toward the observation.
        baseline = setpoints.get(drive, 0.1)
        drifted = prev_val + DRIFT_RATE * (baseline - prev_val)
        smoothed[drive] = asymptotic_update(drifted, obs)
        # velocity: how fast the OBSERVED pressure is moving vs the EMA.
        ema = EMA_BETA * obs + (1 - EMA_BETA) * prev_val
        velocity[drive] = round(ema - prev_val, 4)

    history.append({
        "t": now.isoformat(),
        "observed": {k: round(float(v or 0.0), 3) for k, v in observed.items()},
    })
    history = history[-HISTORY_MAX:]

    import json as _json
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO drive_dynamics (case_id, pressures, velocity, setpoints, history, updated_at)
            VALUES ($1, $2::jsonb, $3::jsonb, $4::jsonb, $5::jsonb, $6)
            ON CONFLICT (case_id) DO UPDATE SET
              pressures = EXCLUDED.pressures,
              velocity = EXCLUDED.velocity,
              setpoints = EXCLUDED.setpoints,
              history = EXCLUDED.history,
              updated_at = EXCLUDED.updated_at
            """,
            case_id,
            _json.dumps(smoothed), _json.dumps(velocity),
            _json.dumps(setpoints), _json.dumps(history), now,
        )

    return {
        "smoothed": smoothed,
        "velocity": velocity,
        "setpoints": setpoints,
        "reward": homeostatic_reward(smoothed),
        "tensions": {k: desire_tension(smoothed.get(k, 0.0), velocity.get(k, 0.0))
                     for k in smoothed},
        "persisted": True,
    }


async def get_drive_dynamics(case_id: str) -> Optional[dict[str, Any]]:
    """Load the persisted dynamics view for a case (None when absent)."""
    pool = await get_pool()
    if pool is None:
        return None
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT pressures, velocity, setpoints, history, updated_at "
            "FROM drive_dynamics WHERE case_id = $1", case_id,
        )
    if row is None:
        return None
    import json as _json

    def _d(raw):
        if isinstance(raw, str):
            try:
                return _json.loads(raw)
            except (TypeError, ValueError):
                return {}
        return raw or {}

    return {
        "smoothed": _d(row["pressures"]),
        "velocity": _d(row["velocity"]),
        "setpoints": _d(row["setpoints"]),
        "history": _d(row["history"]),
        "reward": homeostatic_reward(_d(row["pressures"])),
        "updated_at": row["updated_at"].isoformat(),
    }
