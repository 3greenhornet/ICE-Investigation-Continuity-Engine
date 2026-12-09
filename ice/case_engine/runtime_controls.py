"""case_engine/runtime_controls.py — live runtime toggle & parameter persistence.

Allows operators to inspect and adjust ICE_EXPERIMENTAL features, Phase 1–6
Atlas/Homeostasis/Observer toggles, autonomy level, and adaptive_params live
from the UI without editing code or restarting, while persisting changes to
`ice/data/runtime_controls.json` so they survive restarts.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Optional

from case_engine import experimental
from case_engine.action import get_autonomy_level, set_autonomy_level
from case_engine.adaptive_params import PARAM_SPECS, clamp_param, get_param, set_param

logger = logging.getLogger(__name__)

_TRUTHY = ("1", "true", "yes", "on")

PHASE_TOGGLES: list[dict[str, str]] = [
    {
        "env": "ICE_TEMPORAL_RESOLUTION",
        "label": "Temporal Contradiction Resolution",
        "group": "Atlas & Reasoning",
        "description": "Distinguish evolving codebase state over time from true contradictions.",
        "cost_hint": "Free (deterministic)",
    },
    {
        "env": "ICE_OBSERVER_AUTOPILOT",
        "label": "Atlas Project Observer (Autopilot)",
        "group": "Atlas & Reasoning",
        "description": "Run the deterministic Project Atlas observer during autopilot cycles to notice gaps.",
        "cost_hint": "Free (deterministic)",
    },
    {
        "env": "ICE_EPISTEMIC_OPPORTUNITIES",
        "label": "Endogenous Problem Generation",
        "group": "Atlas & Reasoning",
        "description": "Generate candidate questions from disconnected mechanisms, weak predictions, and findings.",
        "cost_hint": "Free (deterministic)",
    },
    {
        "env": "ICE_BRIEFING_MAP",
        "label": "Goal-Biased Briefing Map",
        "group": "Atlas & Reasoning",
        "description": "Include PageRank-prioritized architecture briefing map when building case briefings.",
        "cost_hint": "Free (deterministic)",
    },
    {
        "env": "ICE_DYNAMIC_RAMP",
        "label": "Dynamic Complexity Ramp",
        "group": "Safety & Self-Tuning",
        "description": "Scale exploration thresholds up/down dynamically based on case age and complexity.",
        "cost_hint": "Free (deterministic)",
    },
    {
        "env": "ICE_HOMEOSTASIS_ENABLED",
        "label": "Self-Balancing Drives (Homeostasis)",
        "group": "Safety & Self-Tuning",
        "description": "Allow curiosity/confidence/coverage drives to self-regulate without runaway fixation.",
        "cost_hint": "Free (deterministic)",
    },
    {
        "env": "ICE_ADAPTIVE_PARAMS_ENABLED",
        "label": "Adaptive Parameters Override",
        "group": "Safety & Self-Tuning",
        "description": "Use measured/user adaptive_params thresholds instead of static code defaults.",
        "cost_hint": "Free (deterministic)",
    },
    {
        "env": "ICE_PERSONAL_LAYER",
        "label": "Personal Preferences Layer",
        "group": "Safety & Self-Tuning",
        "description": "Include saved user working-style preferences in case briefings.",
        "cost_hint": "Free (deterministic)",
    },
    {
        "env": "ICE_GENERATIVE_OBSERVER",
        "label": "Generative LLM Observer",
        "group": "Proactive LLM",
        "description": "Ask open-ended curious questions using sampled perspectives verified against RepoIntel.",
        "cost_hint": "Uses AI calls",
    },
]


def is_truthy(val: Optional[str]) -> bool:
    return str(val or "").strip().lower() in _TRUTHY


def controls_path() -> Path:
    override = os.getenv("ICE_RUNTIME_CONTROLS_FILE", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[1] / "data" / "runtime_controls.json"


def read_controls_file() -> dict[str, Any]:
    path = controls_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.warning("Failed to read %s: %s", path, exc)
        return {}


def write_controls_file(data: dict[str, Any]) -> None:
    path = controls_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def apply_controls_to_env(data: dict[str, Any]) -> None:
    exp_map = data.get("experimental")
    if isinstance(exp_map, dict):
        # Merge with current experimental flags so unknown keys aren't silently dropped
        current = {name: experimental.enabled(name) for name in experimental.FEATURES}
        for k, v in exp_map.items():
            if k in experimental.FEATURES:
                current[k] = bool(v)
        enabled_list = [k for k, v in current.items() if v]
        os.environ["ICE_EXPERIMENTAL"] = ",".join(enabled_list)

    phase_map = data.get("phase_toggles")
    if isinstance(phase_map, dict):
        known_envs = {item["env"] for item in PHASE_TOGGLES}
        for k, v in phase_map.items():
            if k in known_envs:
                os.environ[k] = "1" if v else "0"

    if "autonomy_level" in data and data["autonomy_level"] is not None:
        try:
            set_autonomy_level(int(data["autonomy_level"]))
        except Exception as exc:
            logger.warning("Failed to apply autonomy_level: %s", exc)

    params_map = data.get("params")
    if isinstance(params_map, dict):
        for k, v in params_map.items():
            spec = PARAM_SPECS.get(k)
            if spec is not None and spec.env:
                try:
                    os.environ[spec.env] = str(clamp_param(k, float(v)))
                except Exception:
                    pass


async def load_saved_controls() -> dict[str, Any]:
    data = read_controls_file()
    if data:
        apply_controls_to_env(data)
        params_map = data.get("params")
        if isinstance(params_map, dict):
            for k, v in params_map.items():
                if k in PARAM_SPECS:
                    try:
                        await set_param(
                            k,
                            float(v),
                            source="user",
                            evidence={"origin": "runtime_controls"},
                        )
                    except Exception as exc:
                        logger.debug("Skipping DB set_param(%s) on startup: %s", k, exc)
    return data


async def get_controls_state() -> dict[str, Any]:
    exp_desc = experimental.describe()
    experimental_items = [
        {
            "name": name,
            "description": desc,
            "enabled": experimental.enabled(name),
        }
        for name, desc in exp_desc.items()
    ]

    phase_items = [
        {
            **item,
            "enabled": is_truthy(os.getenv(item["env"], "0")),
        }
        for item in PHASE_TOGGLES
    ]

    param_items: list[dict[str, Any]] = []
    for key, spec in PARAM_SPECS.items():
        try:
            val = await get_param(key)
        except Exception:
            env_val = os.getenv(spec.env or "", "").strip()
            try:
                val = clamp_param(key, float(env_val)) if env_val else spec.default
            except ValueError:
                val = spec.default
        param_items.append(
            {
                "key": key,
                "value": val,
                "default": spec.default,
                "lo": spec.lo,
                "hi": spec.hi,
                "kind": spec.kind,
                "env": spec.env,
            }
        )

    return {
        "autonomy_level": get_autonomy_level(),
        "experimental": experimental_items,
        "phase_toggles": phase_items,
        "params": param_items,
        "file_path": str(controls_path()),
    }


async def update_controls(
    experimental_map: Optional[dict[str, bool]] = None,
    phase_map: Optional[dict[str, bool]] = None,
    autonomy_level: Optional[int] = None,
    params_map: Optional[dict[str, float]] = None,
) -> dict[str, Any]:
    saved = read_controls_file()

    if experimental_map is not None:
        current_exp = {name: experimental.enabled(name) for name in experimental.FEATURES}
        for k, v in experimental_map.items():
            if k in experimental.FEATURES:
                current_exp[k] = bool(v)
        saved["experimental"] = current_exp

    if phase_map is not None:
        known_envs = {item["env"] for item in PHASE_TOGGLES}
        current_phase = {
            item["env"]: is_truthy(os.getenv(item["env"], "0"))
            for item in PHASE_TOGGLES
        }
        for k, v in phase_map.items():
            if k in known_envs:
                current_phase[k] = bool(v)
        saved["phase_toggles"] = current_phase

    if autonomy_level is not None:
        saved["autonomy_level"] = max(0, min(3, int(autonomy_level)))

    if params_map is not None:
        current_params = dict(saved.get("params") or {})
        for k, v in params_map.items():
            if k not in PARAM_SPECS:
                continue
            clamped = clamp_param(k, float(v))
            current_params[k] = clamped
            try:
                await set_param(
                    k,
                    clamped,
                    source="user",
                    evidence={"origin": "controls_ui"},
                )
            except Exception as exc:
                logger.debug("DB set_param(%s) failed (env override still applied): %s", k, exc)
        saved["params"] = current_params

    write_controls_file(saved)
    apply_controls_to_env(saved)
    return await get_controls_state()
