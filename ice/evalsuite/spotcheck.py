"""evalsuite.spotcheck — the human spot-check protocol + agreement stats.

Report card "Next, in order" item 1: "Human spot check of ~10-17 judge
verdicts (results/SPOT_CHECK_2026-12-02.md)". This module makes that
protocol systematic instead of ad-hoc:

  1. build_sheet()     extracts every semantic-judge verdict from the
                       latest card_pipeline JSON (or the evalsuite's own
                       detected contradictions) into a numbered sheet
                       with the pair texts and the judge's call;
  2. the HUMAN fills agree/disagree per row (CSV or the Markdown sheet's
                       table);
  3. kappa()           computes Cohen's kappa (chance-corrected
                       agreement) between judge and human — the standard
                       inter-rater statistic — plus raw agreement and
                       the confusion matrix.

No LLM calls; pure analysis of recorded results.
"""

from __future__ import annotations

import csv
import glob
import json
import os
from pathlib import Path


def _latest_card_run() -> dict:
    files = sorted(
        glob.glob(
            str(
                Path(__file__).resolve().parents[1]
                / "benchmark" / "results" / "card_pipeline_*.json"
            )
        )
    )
    for f in reversed(files):
        try:
            data = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and data.get("cases"):
            data["_source_file"] = os.path.basename(f)
            return data
    return {}


def build_sheet(limit: int = 20, source: str = "card") -> list:
    """Rows for the human: what the judge said, for the human to confirm.

    Each row: {"id", "case", "claim_a", "claim_b", "judge_verdict",
    "human_agree": None}. The judge_verdict is the recorded call
    (planted/found, real, false-positive); the human marks agree=True /
    disagree=False.
    """
    rows = []
    if source == "card":
        data = _latest_card_run()
        for case_block in data.get("cases", []):
            case = case_block.get("case", "?")
            for i, pr in enumerate(case_block.get("detected_examples", [])[:4]):
                rows.append(
                    {
                        "id": f"{case}-{i}",
                        "case": case,
                        "claim_a": pr.get("claim_a", ""),
                        "claim_b": pr.get("claim_b", ""),
                        "judge_verdict": "detected_by_engine (judge scored it; see file)",
                        "human_agree": None,
                    }
                )
    if not rows:
        # fallback: the evalsuite's own latest results
        files = sorted(
            glob.glob(
                str(Path(__file__).resolve().parent / "results" / "*.json")
            )
        )
        for f in reversed(files[:1]):
            try:
                data = json.loads(Path(f).read_text(encoding="utf-8"))
            except Exception:
                continue
            for rec in data.get("study", {}).get("records", []):
                if rec.get("engine_detected"):
                    rows.append(
                        {
                            "id": f"study-{rec['seed']}",
                            "case": rec["arm"],
                            "claim_a": rec.get("planted_a", ""),
                            "claim_b": rec.get("planted_b", ""),
                            "judge_verdict": "engine_detected=true (offline)",
                            "human_agree": None,
                        }
                    )
    return rows[:limit]


def write_sheet_csv(rows: list, path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=list(rows[0].keys()) if rows else
            ["id", "case", "claim_a", "claim_b", "judge_verdict", "human_agree"]
        )
        writer.writeheader()
        writer.writerows(rows)


def read_filled_sheet(path) -> list:
    """Read back a sheet the human filled (human_agree true/false)."""
    out = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            raw = (row.get("human_agree") or "").strip().lower()
            if raw in ("true", "false"):
                row["human_agree"] = raw == "true"
                out.append(row)
    return out


def kappa(judge: list, human: list) -> dict:
    """Cohen's kappa + raw agreement + confusion matrix.

    judge/human: aligned boolean lists. Kappa = (po - pe) / (1 - pe);
    pe = chance agreement from the marginal rates.
    """
    if len(judge) != len(human) or not judge:
        return {"kappa": None, "agreement": None, "n": 0}
    n = len(judge)
    po = sum(1 for a, b in zip(judge, human) if a == b) / n
    p_judge_yes = sum(1 for a in judge if a) / n
    p_human_yes = sum(1 for b in human if b) / n
    pe = p_judge_yes * p_human_yes + (1 - p_judge_yes) * (1 - p_human_yes)
    k = (po - pe) / (1 - pe) if pe < 1.0 else 1.0
    confusion = {
        "both_yes": sum(1 for a, b in zip(judge, human) if a and b),
        "judge_yes_human_no": sum(1 for a, b in zip(judge, human) if a and not b),
        "judge_no_human_yes": sum(1 for a, b in zip(judge, human) if not a and b),
        "both_no": sum(1 for a, b in zip(judge, human) if not a and not b),
    }
    # Landis-Koch bands for interpretation
    band = (
        "almost perfect" if k > 0.8 else
        "substantial" if k > 0.6 else
        "moderate" if k > 0.4 else
        "fair" if k > 0.2 else
        "slight/poor"
    )
    return {
        "kappa": round(k, 4),
        "agreement": round(po, 4),
        "n": n,
        "confusion": confusion,
        "interpretation_band": band,
    }
