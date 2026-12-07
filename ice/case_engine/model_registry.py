"""case_engine/model_registry.py — the model registry (PR-5, §2.1-3).

Problem (from the ideas ledger): ``source_llm`` is a free string; model
version drift is invisible to calibration — an eval scored "gemini"
yesterday and "gemini-1.5" today silently mixes two different models'
behavior under one label.

Design:
  * data/models.json — the registry itself: canonical name, provider,
    family, context window, knowledge of when it was registered. Ships
    with the repo so runs are reproducible; editable without code.
  * canonicalize(source_llm) -> ModelRef — maps ANY provider string
    (with prefixes, dates, aliases) to a canonical registry entry, or
    marks it unregistered (never raises, never blocks: an unknown model
    must still be recorded — invisibly-wrong is the failure mode this
    fixes, and refusing would trade visible for lost).
  * registry_report() — which models have actually appeared in the
    llm_ledger, which are unregistered, and how many ledger rows each
    canonical model accounts for (the drift-visibility the ledger
    lacked).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "models.json"
)


@dataclass(frozen=True)
class ModelRef:
    name: str                 # canonical registry name
    provider: str
    family: str
    context_tokens: Optional[int]
    registered: bool
    raw: str                  # the original source string (audit trail)


_REGISTRY_CACHE: Optional[dict] = None


def load_registry(refresh: bool = False) -> dict:
    """data/models.json -> {models: [...], aliases: {...}} (cached)."""
    global _REGISTRY_CACHE
    if _REGISTRY_CACHE is not None and not refresh:
        return _REGISTRY_CACHE
    if not REGISTRY_PATH.exists():
        _REGISTRY_CACHE = {"models": [], "aliases": {}}
        return _REGISTRY_CACHE
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    data.setdefault("models", [])
    data.setdefault("aliases", {})
    _REGISTRY_CACHE = data
    return data


def canonicalize(source_llm: str) -> ModelRef:
    """Map any provider model string to a canonical registry entry."""
    raw = (source_llm or "").strip() or "unknown"
    low = raw.lower()
    registry = load_registry()
    models = {m["name"].lower(): m for m in registry["models"]}

    # 1. exact canonical name
    if low in models:
        m = models[low]
        return ModelRef(m["name"], m.get("provider", "?"), m.get("family", "?"),
                        m.get("context_tokens"), True, raw)
    # 2. registered alias
    alias_target = registry["aliases"].get(low)
    if alias_target and alias_target.lower() in models:
        m = models[alias_target.lower()]
        return ModelRef(m["name"], m.get("provider", "?"), m.get("family", "?"),
                        m.get("context_tokens"), True, raw)
    # 3. prefix/dated variants: "gemini-1.5-pro-002 (via litellm)" ->
    #    "gemini-1.5-pro-002"; "gemini-1.5-pro-latest" -> family match
    stripped = re.sub(r"\s*\(via[^)]*\)\s*", "", low).strip()
    stripped = re.sub(r"[-_](latest|preview|exp-[0-9]+)$", "", stripped).strip()
    if stripped in models:
        m = models[stripped]
        return ModelRef(m["name"], m.get("provider", "?"), m.get("family", "?"),
                        m.get("context_tokens"), True, raw)
    for name, m in models.items():
        if stripped.startswith(name) or name.startswith(stripped):
            if len(stripped) >= 6:  # avoid trivial prefix collisions
                return ModelRef(m["name"], m.get("provider", "?"),
                                m.get("family", "?"),
                                m.get("context_tokens"), True, raw)
    # 4. unregistered — recorded, flagged, never rejected
    family = raw.split("-")[0] if "-" in raw else raw
    return ModelRef(raw, "?", family, None, False, raw)


async def registry_report(case_id: Optional[str] = None) -> dict:
    """Which canonical models the llm_ledger actually used, and which
    source strings were unregistered (the drift-visibility view)."""
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return {"error": "no DB pool", "models": [], "unregistered": []}
    where = "WHERE case_id = $1" if case_id else ""
    args = [case_id] if case_id else []
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT model, COUNT(*) AS n FROM llm_ledger {where} "
            f"GROUP BY model ORDER BY n DESC",
            *args,
        )
    by_canonical: dict[str, dict] = {}
    unregistered: list[dict] = []
    for r in rows:
        ref = canonicalize(r["model"])
        entry = by_canonical.setdefault(
            ref.name, {"model": ref.name, "provider": ref.provider,
                       "rows": 0, "source_strings": []}
        )
        entry["rows"] += int(r["n"])
        if str(r["model"]) not in entry["source_strings"]:
            entry["source_strings"].append(str(r["model"]))
        if not ref.registered:
            unregistered.append({
                "source_string": str(r["model"]),
                "rows": int(r["n"]),
            })
    return {
        "models": sorted(by_canonical.values(), key=lambda m: -m["rows"]),
        "unregistered": unregistered,
        "case_id": case_id,
    }
