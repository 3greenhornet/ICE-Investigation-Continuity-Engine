"""case_engine/cost.py — per-case cost report (CONSOLIDATION §2.5 gap 1).

"No monetary cost model: the ledger has tokens, not dollars; per-case
spend is computable but not surfaced (a cost_report route/UI does not
exist)."

Honesty rules:
- Token counts come from the llm_ledger (migration 020) — measured,
  never estimated.
- Dollars are OPTIONAL: if data/llm_prices.json (or $ICE_LLM_PRICES)
  defines per-model price rows ({model, usd_per_mtok_in,
  usd_per_mtok_out}), spend is computed from them; otherwise the
  report is token-only and says so explicitly. No invented prices.
- Cost-utility (§2.5 gap 3): joins llm_ledger cost with the outcome
  ledger's helped/neutral/hurt per mechanism — the join the plan asked
  for; the live curves need live runs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

_PRICES_PATH = Path(
    os.getenv(
        "ICE_LLM_PRICES",
        str(Path(__file__).resolve().parent.parent / "data" / "llm_prices.json"),
    )
)


def load_prices(path: Optional[Path] = None) -> Optional[dict[str, dict[str, float]]]:
    """Load the optional price table; None when absent (token-only mode).

    Format: {"<model>": {"usd_per_mtok_in": 0.15, "usd_per_mtok_out": 0.60}, ...}
    """
    p = path or _PRICES_PATH
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data:
            return None
        return data
    except (OSError, ValueError):
        return None


def _spend(row: dict[str, Any], prices: Optional[dict[str, dict[str, float]]]) -> Optional[float]:
    if not prices:
        return None
    model = str(row.get("model") or "")
    price = prices.get(model)
    if not price:
        return None
    tin = int(row.get("tokens_in") or 0)
    tout = int(row.get("tokens_out") or 0)
    return (
        tin / 1_000_000.0 * float(price.get("usd_per_mtok_in", 0.0))
        + tout / 1_000_000.0 * float(price.get("usd_per_mtok_out", 0.0))
    )


async def cost_report(case_id: str) -> dict[str, Any]:
    """One case's measured LLM spend + per-mechanism cost-utility join.

    Reads the llm_ledger (tokens/latency/model/operation per call) and
    the shared outcome ledger (helped/neutral/hurt per mechanism), and
    joins them: which mechanisms consumed the calls and what those
    mechanisms' outcomes were. Prices are included only when a price
    table exists — never invented.
    """
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return {"case_id": case_id, "error": "no DB pool", "total_calls": 0}

    rows = await pool.fetch(
        "SELECT * FROM llm_ledger WHERE case_id = $1 ORDER BY created_at",
        case_id,
    )
    prices = load_prices()

    total_in = sum(int(r["tokens_in"] or 0) for r in rows)
    total_out = sum(int(r["tokens_out"] or 0) for r in rows)
    latencies = [float(r["latency_ms"] or 0.0) for r in rows if r["latency_ms"]]
    failures = sum(1 for r in rows if not r["success"])

    by_model: dict[str, dict[str, Any]] = {}
    by_op: dict[str, dict[str, Any]] = {}
    for r in rows:
        m = str(r["model"] or "unknown")
        b = by_model.setdefault(m, {"calls": 0, "tokens_in": 0, "tokens_out": 0, "spend_usd": 0.0})
        b["calls"] += 1
        b["tokens_in"] += int(r["tokens_in"] or 0)
        b["tokens_out"] += int(r["tokens_out"] or 0)
        s = _spend(dict(r), prices)
        if s is not None:
            b["spend_usd"] = round(b["spend_usd"] + s, 6)
        o = str(r["operation"] or "unknown")
        ob = by_op.setdefault(o, {"calls": 0, "tokens": 0})
        ob["calls"] += 1
        ob["tokens"] += int(r["tokens_in"] or 0) + int(r["tokens_out"] or 0)

    # cost-utility join (§2.5 gap 3): per-mechanism outcomes from the
    # shared ledger against the call counts this case spent
    cost_utility: dict[str, dict[str, Any]] = {}
    try:
        from case_engine.outcome_ledger import read_outcomes_pg

        outcome_rows = await read_outcomes_pg(case_id=case_id, limit=500)
        for o in outcome_rows:
            mech = str(o.get("mechanism") or "unknown")
            cu = cost_utility.setdefault(
                mech, {"outcomes": {"helped": 0, "neutral": 0, "hurt": 0}, "ledger_cost_calls": 0}
            )
            oc = str(o.get("outcome") or "neutral")
            if oc in cu["outcomes"]:
                cu["outcomes"][oc] += 1
            cu["ledger_cost_calls"] += int(o.get("cost") or 0)
    except Exception:
        cost_utility = {}

    total_spend: Optional[float] = None
    if prices is not None:
        total_spend = round(sum(b["spend_usd"] for b in by_model.values()), 6)

    return {
        "case_id": case_id,
        "total_calls": len(rows),
        "failed_calls": failures,
        "tokens_in": total_in,
        "tokens_out": total_out,
        "mean_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "by_model": by_model,
        "by_operation": by_op,
        "spend_usd": total_spend,
        "spend_basis": (
            "measured tokens x configured prices (data/llm_prices.json)"
            if prices is not None
            else "token-only (no price table configured — no dollars invented)"
        ),
        "cost_utility": cost_utility,
    }
