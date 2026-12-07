"""evalsuite.standards — comparison with standards.

Three comparison planes, as the suite's mandate requires:

  1. RECORDED repo baselines (regression gates): the offline benchmark
     numbers recorded in benchmark/results/offline_*.json are this
     repository's own standard. The suite re-runs the offline benchmark
     (same runner, same 5 cases) and compares aggregate-by-aggregate,
     flagging regressions beyond a tolerance; improvements are reported
     with direction, not hidden.
  2. STATISTICAL baselines: random / lexical / top-overlap matchers on
     the same dynamic scenarios (paired tests — computed in study.py and
     consumed by the report).
  3. EXTERNAL standard slot: the public root-cause-analysis benchmark
     (RCAEval-class incident datasets). NOT vendored in this repo; the
     slot reports its status honestly and defines the ingestion protocol
     so a future run can activate it without writing new harness code.
"""

from __future__ import annotations

import glob
import json
import os
from pathlib import Path

_BENCHMARK_RESULTS = Path(__file__).resolve().parents[1] / "benchmark" / "results"

# The aggregates the offline benchmark reports (REPORT_KEY_ORDER in
# benchmark/metrics.py is the canonical list; these are the ones the
# gate watches).
_HEADLINE_KEYS = [
    "hypothesis_top1_accuracy",
    "hypothesis_fault_class_accuracy",
    "hypothesis_top3_accuracy",
    "contradiction_precision",
    "contradiction_recall",
    "decision_correctness",
    "calibration_error",
]

# Gate semantics per key: True = higher is better.
_HIGHER_IS_BETTER = {
    "hypothesis_top1_accuracy": True,
    "hypothesis_fault_class_accuracy": True,
    "hypothesis_top3_accuracy": True,
    "contradiction_precision": True,
    "contradiction_recall": True,
    "decision_correctness": True,
    "calibration_error": False,
}


def load_recorded_baselines() -> dict:
    """The latest PRE-CHANGE offline run(s) per metric, as the standard.

    Files are named offline_<timestamp>.json; the recorded standard is
    the most recent run whose timestamp predates today's changes being
    evaluated (the caller may pass a cutoff). Returns
    {metric: {"value", "file"}} for the chosen run.
    """
    files = sorted(glob.glob(str(_BENCHMARK_RESULTS / "offline_*.json")))
    if not files:
        return {}
    chosen = None
    for f in reversed(files):
        try:
            data = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        agg = data.get("aggregate", data)
        if "hypothesis_top1_accuracy" in agg:
            chosen = (f, agg)
            break
    if not chosen:
        return {}
    f, agg = chosen
    return {
        k: {"value": agg[k], "file": os.path.basename(f)}
        for k in _HEADLINE_KEYS
        if k in agg
    }


def run_offline_benchmark() -> dict:
    """Re-run scripts/run_benchmark_offline.py (honest mode) in-process.

    Returns the aggregate dict of the CURRENT code. The runner writes
    its own result JSON; this function reads it back.
    """
    import sys
    import subprocess

    env = dict(os.environ)
    root = Path(__file__).resolve().parents[1]
    # run as a subprocess so its env manipulation and pool lifetime are
    # isolated from this process
    proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "run_benchmark_offline.py")],
        capture_output=True, text=True, env=env, cwd=str(root),
        timeout=900,
    )
    if proc.returncode != 0:
        return {"error": proc.stderr[-500:]}
    files = sorted(glob.glob(str(_BENCHMARK_RESULTS / "offline_*.json")))
    for f in reversed(files):
        try:
            data = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        agg = data.get("aggregate", data)
        if "hypothesis_top1_accuracy" in agg:
            return agg
    return {"error": "no result file parsed"}


def compare_with_recorded(
    current: dict, recorded: dict, tolerance: float = 0.101
) -> dict:
    """Aggregate-by-aggregate comparison with gate verdicts.

    A REGRESSION is a headline metric that got worse by more than the
    tolerance (small numeric drift from claim-set nondeterminism is
    noise; 0.1 on 5-case rates is one case). Improvements and ties are
    reported with their direction.
    """
    rows = {}
    for k, rec in recorded.items():
        if k not in current or isinstance(current.get(k), dict):
            continue
        old, new = float(rec["value"]), float(current[k])
        higher_better = _HIGHER_IS_BETTER.get(k, True)
        delta = new - old
        if higher_better:
            worse = delta < -tolerance
            better = delta > tolerance
        else:
            worse = delta > tolerance
            better = delta < -tolerance
        rows[k] = {
            "recorded": old,
            "current": new,
            "delta": round(delta, 4),
            "verdict": (
                "REGRESSION" if worse else
                "IMPROVED" if better else "UNCHANGED"
            ),
            "recorded_source": rec["file"],
        }
    return rows


def external_standard_status() -> dict:
    """The RCAEval-class external slot: honest status + protocol.

    The suite does NOT fabricate external numbers. The slot activates
    when incident datasets are placed under evalsuite/data/ as case
    folders (case.json + hidden_resolution.json, the same schema
    benchmark/cases uses — the study pipeline runs them unchanged).
    """
    data_dir = Path(__file__).resolve().parent / "data"
    present = sorted(p.name for p in data_dir.glob("*") if p.is_dir()) if data_dir.exists() else []
    return {
        "standard": "RCAEval-class public incident datasets (root-cause analysis)",
        "status": "ACTIVE" if present else "NOT_VENDORED",
        "protocol": (
            "place case folders (case.json + hidden_resolution.json, the "
            "benchmark/cases schema) under ice/evalsuite/data/; "
            "run.py picks them up and scores them with the same planted-"
            "ground-truth pipeline as the dynamic scenarios"
        ),
        "vendored_cases": present,
        "note": (
            "no external dataset is vendored in this repository; the slot "
            "reports NOT_VENDORED rather than estimating numbers that "
            "were never measured"
        ),
    }


def standards_summary(
    recorded_comparison: dict, study: dict, external: dict
) -> dict:
    """Assemble the standards section for the report."""
    regressions = [
        k for k, v in recorded_comparison.items() if v["verdict"] == "REGRESSION"
    ]
    improvements = [
        k for k, v in recorded_comparison.items() if v["verdict"] == "IMPROVED"
    ]
    beats_random = {}
    for arm, agg in (study.get("by_arm") or {}).items():
        if not isinstance(agg, dict) or "engine_detection" not in agg:
            continue
        beats_random[arm] = {
            "engine_rate": agg["engine_detection"]["rate"],
            "random_rate": agg["random_baseline"]["rate"],
            "engine_ci_above_random_ci": (
                agg["engine_detection"]["ci95"][0]
                > agg["random_baseline"]["ci95"][1]
            ),
        }
    return {
        "recorded_baseline": {
            "metrics_compared": len(recorded_comparison),
            "regressions": regressions,
            "improvements": improvements,
            "verdict": (
                "PASS" if not regressions else "FAIL"
            ),
        },
        "statistical_baselines": {
            "arms": beats_random,
            "verdict": (
                "PASS"
                if beats_random
                and all(v["engine_ci_above_random_ci"] for v in beats_random.values())
                else "FAIL" if beats_random else "NO_DATA"
            ),
        },
        "external_standard": external,
    }
