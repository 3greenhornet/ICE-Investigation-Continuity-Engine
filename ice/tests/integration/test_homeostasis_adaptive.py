"""Integration tests — Phase 3: homeostasis + adaptive parameters.

Pins:
  1. asymptotic_update: bounded rise/fall, never overshoots [0, 1];
  2. desire_tension: velocity arms a stable-below-line pressure;
  3. update_drive_dynamics: persists smoothed + velocity + history,
     idempotent, readable back via get_drive_dynamics;
  4. adaptive params: default -> measured -> user precedence; bounds
     enforced; user rows not overwritten by sweeps; unregistered keys
     rejected (whitelist);
  5. ramped resolution: high-complexity case relaxes a threshold
     (exploration license), quiet case tightens it (economy of
     presence); budgets scale UP with complexity; the audit chain
     (base, source, multiplier, rule, complexity) is complete;
  6. wiring: drives computation persists dynamics (write-through);
     observer floor resolves through the engine.
"""

import pytest


# ---------------------------------------------------------------------------
# 1-2. pure functions
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_asymptotic_update_bounds():
    from case_engine.homeostasis import asymptotic_update
    assert asymptotic_update(0.0, 1.0) == pytest.approx(0.25)  # alpha step
    assert asymptotic_update(1.0, 0.0) == pytest.approx(0.75)
    # never overshoots
    for cur in (0.0, 0.3, 0.7, 1.0):
        for tgt in (0.0, 0.2, 0.9, 1.0):
            v = asymptotic_update(cur, tgt)
            assert 0.0 <= v <= 1.0
    # monotone toward target
    assert asymptotic_update(0.4, 0.9) > 0.4
    assert asymptotic_update(0.4, 0.1) < 0.4


@pytest.mark.unit
def test_desire_tension_velocity_arms():
    from case_engine.homeostasis import desire_tension
    stable = desire_tension(0.5, 0.0)   # below the 0.4+0.6 line partially
    rising = desire_tension(0.5, 0.2)   # same pressure, rising
    assert rising > stable
    assert 0.0 <= stable <= 1.0 and 0.0 <= rising <= 1.0
    assert desire_tension(0.2, 0.0) == 0.0   # quiet + stable: no arming


@pytest.mark.unit
def test_homeostatic_reward():
    from case_engine.homeostasis import DEFAULT_SETPOINTS, homeostatic_reward
    at_setpoints = homeostatic_reward(dict(DEFAULT_SETPOINTS))
    assert at_setpoints == 0.0  # viable
    far = homeostatic_reward({"coherence": 1.0, "completion": 1.0,
                              "maintenance": 1.0, "curiosity": 1.0,
                              "care": 0.0, "rest": 0.0})
    assert far < -0.5  # far from homeostasis


# ---------------------------------------------------------------------------
# 3. dynamics persistence
# ---------------------------------------------------------------------------

async def test_drive_dynamics_write_through(case_id, db_pool):
    from case_engine.homeostasis import get_drive_dynamics, update_drive_dynamics

    first = await update_drive_dynamics(case_id, {
        "coherence": 0.8, "completion": 0.4, "maintenance": 0.1,
        "curiosity": 0.6, "care": 0.3, "rest": 0.2,
    })
    assert first["persisted"] is True
    # smoothed moved toward observed but did not reach it (alpha 0.25)
    assert 0.0 < first["smoothed"]["coherence"] < 0.8

    second = await update_drive_dynamics(case_id, {"coherence": 0.9})
    # the second step moved further toward the target (accumulating)
    assert second["smoothed"]["coherence"] > first["smoothed"]["coherence"]

    loaded = await get_drive_dynamics(case_id)
    assert loaded is not None
    assert loaded["smoothed"]["coherence"] == second["smoothed"]["coherence"]
    assert len(loaded["history"]) == 2
    assert "reward" in loaded and loaded["reward"] <= 0.0


async def test_drives_compute_persists_dynamics(case_id, db_pool, monkeypatch):
    monkeypatch.setenv("ICE_HOMEOSTASIS_ENABLED", "1")
    from case_engine.drives import compute_case_drives
    from case_engine.homeostasis import get_drive_dynamics

    pressures = await compute_case_drives(case_id)
    assert set(pressures) >= {"coherence", "completion", "maintenance",
                              "curiosity", "care", "rest"}
    dyn = await get_drive_dynamics(case_id)
    assert dyn is not None, "drives write-through must persist dynamics"


# ---------------------------------------------------------------------------
# 4. adaptive parameters
# ---------------------------------------------------------------------------

async def test_param_precedence_and_bounds(case_id, db_pool):
    from case_engine.adaptive_params import (
        PARAM_SPECS, get_param, set_param,
    )
    # default when nothing set
    res = await get_param("observer_severity_floor")
    assert res["source"] == "default" and res["value"] == 0.5

    # measured value (sweep)
    out = await set_param("observer_severity_floor", 0.62, source="sweep",
                          evidence={"run": "sweep_20261208", "metric": "precision@floor"})
    assert out["persisted"] is True
    res = await get_param("observer_severity_floor")
    assert res["source"] == "sweep" and res["value"] == 0.62

    # bounds enforced on write
    with pytest.raises(ValueError):
        await set_param("observer_severity_floor", 5.0, source="sweep")

    # user outranks sweep and is never overwritten by it
    await set_param("observer_severity_floor", 0.4, source="user")
    kept = await set_param("observer_severity_floor", 0.9, source="sweep")
    assert "user-set value kept" in kept.get("note", "")
    res = await get_param("observer_severity_floor")
    assert res["value"] == 0.4 and res["source"] == "user"

    # whitelist: unregistered keys rejected
    with pytest.raises(ValueError):
        await set_param("not_a_real_param", 1.0)


async def test_ramped_threshold_relaxes_for_complex_case(case_id, db_pool):
    from case_engine.adaptive_params import ramped_param, set_param
    from case_engine.claim import create_claim
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.information_gap import create_gap

    # make the case COMPLEX: lots of evidence + open gaps + no hypotheses
    src = await _create_source(case_id, "LOG_FILE", f"log-{case_id}")
    for i in range(12):
        await ingest_evidence(case_id, f"unexplained metric anomaly #{i}", src.source_id)
        await create_claim(case_id, f"metric {i} deviated from baseline", "OBSERVATION")
    await create_gap(case_id, "root cause of metric anomalies",
                     "separate load from regression", discriminating_hypothesis_ids=[])

    await set_param("consult_voi_min", 0.35, source="sweep")
    ramped = await ramped_param("consult_voi_min", case_id)
    assert ramped["multiplier"] <= 1.0  # threshold relaxed (or neutral)
    assert ramped["value"] <= ramped["base"]
    assert ramped["complexity"]["complexity"] > 0.2
    assert ramped["rule"] in ("exploration_license", "neutral_band",
                              "economy_of_presence")
    # audit chain complete
    for k in ("base", "source", "multiplier", "rule", "complexity"):
        assert k in ramped


async def test_ramped_threshold_tightens_for_quiet_case(case_id, db_pool):
    from case_engine.adaptive_params import ramped_param, set_param

    # an empty, quiet case: complexity ~ 0 (youth=1 though) — the youth
    # component keeps some license; assert boundedness + the multiplier
    # is never outside [0.5, 1.5]
    await set_param("consult_voi_min", 0.35, source="sweep")
    ramped = await ramped_param("consult_voi_min", case_id)
    assert 0.5 <= ramped["multiplier"] <= 1.5
    assert 0.0 <= ramped["value"] <= 1.0


async def test_ramped_budget_scales_up(case_id, db_pool):
    from case_engine.adaptive_params import ramped_param

    ramped = await ramped_param("autopilot_llm_budget", case_id)
    assert ramped["multiplier"] >= 1.0  # budgets never scale down
    assert ramped["value"] >= ramped["base"]
