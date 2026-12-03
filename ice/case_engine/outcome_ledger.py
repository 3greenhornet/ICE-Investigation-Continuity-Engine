"""case_engine/outcome_ledger.py — Shared append-only outcome ledger (§5.0).

Unifies outcome signals across autopilot mechanisms, self_exam, consult,
and discovery so learners share one auditable record of what helped,
what was neutral, and what hurt (with cost and delta).
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

LEDGER_PATH = Path(
    os.getenv(
        "ICE_OUTCOME_LEDGER",
        str(Path(__file__).resolve().parent.parent / "data" / "outcome_ledger.jsonl"),
    )
)
_LOCK = threading.Lock()
_VALID_OUTCOMES = frozenset({"helped", "neutral", "hurt"})


def _ledger_path() -> Path:
    env = os.getenv("ICE_OUTCOME_LEDGER")
    return Path(env) if env else LEDGER_PATH


def record_outcome(
    mechanism: str,
    case_id: Optional[str],
    target_key: str,
    outcome: str,
    delta: float = 0.0,
    cost: int = 0,
    metadata: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Append one outcome record to the shared JSONL ledger."""
    norm_outcome = outcome if outcome in _VALID_OUTCOMES else "neutral"
    entry: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "mechanism": mechanism,
        "case_id": case_id,
        "target_key": target_key,
        "outcome": norm_outcome,
        "delta": round(float(delta), 4),
        "cost": int(cost),
    }
    if metadata:
        entry["metadata"] = metadata
    path = _ledger_path()
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")
    return entry


def read_outcomes(
    mechanism: Optional[str] = None,
    case_id: Optional[str] = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Read recent outcome records, optionally filtered by mechanism or case_id."""
    path = _ledger_path()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if mechanism and row.get("mechanism") != mechanism:
            continue
        if case_id and row.get("case_id") != case_id:
            continue
        out.append(row)
        if len(out) >= limit:
            break
    out.reverse()
    return out


def summarize_outcomes(mechanism: Optional[str] = None) -> dict[str, dict[str, Any]]:
    """Aggregate helped/neutral/hurt counts and mean delta per mechanism."""
    rows = read_outcomes(mechanism=mechanism, limit=2000)
    by_mech: dict[str, dict[str, Any]] = {}
    for r in rows:
        m = r.get("mechanism") or "unknown"
        bucket = by_mech.setdefault(
            m, {"helped": 0, "neutral": 0, "hurt": 0, "total": 0, "delta_sum": 0.0}
        )
        o = r.get("outcome", "neutral")
        if o in _VALID_OUTCOMES:
            bucket[o] += 1
        bucket["total"] += 1
        bucket["delta_sum"] += float(r.get("delta", 0.0))
    for b in by_mech.values():
        b["mean_delta"] = round(b.pop("delta_sum") / max(1, b["total"]), 4)
    return by_mech
