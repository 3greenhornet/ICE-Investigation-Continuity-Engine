"""Client for the research library (sibling project research-library/).

ICE uses the library's own Python API (library.search / library.acquire), so
the library stays the only owner of its SQLite file; searches open it
read-only. Located via ICE_LIBRARY_DIR (default: research-library/ next to ice/ (see _DEFAULT_LIB) from
this package). Every call degrades to [] / 0 when the library is missing.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)
# Default: research-library/ next to ice/ in this repository (older layouts kept it one level up).
_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_LIB = next((p for p in (_REPO_ROOT / "research-library", _REPO_ROOT.parent / "research-library") if p.is_dir()),
                    _REPO_ROOT / "research-library")
_LIB_DIR = Path(os.getenv("ICE_LIBRARY_DIR", str(_DEFAULT_LIB)))


def _ready() -> bool:
    db = Path(os.getenv("LIBRARY_DB", str(_LIB_DIR / "data" / "library.db")))
    if not (_LIB_DIR / "library").is_dir() or not db.is_file():
        return False
    if str(_LIB_DIR) not in sys.path:
        sys.path.insert(0, str(_LIB_DIR))
    return True


def available() -> bool:
    return _ready()


def search_mechanisms(query: str, limit: int = 8) -> list[dict]:
    if not _ready():
        return []
    try:
        from library import search

        return search.mechanisms(query, limit)
    except Exception as exc:
        logger.info("library search failed: %s", exc)
        return []


def as_works(cards: list[dict]) -> list[dict]:
    """Library mechanism cards in the shape discovery uses for sources, so
    they are fingerprinted, ranked and cited exactly like external papers."""
    out = []
    for c in cards:
        p = c["paper"]
        formulas = "; ".join(f"{f['latex']} ({f['meaning']})" for f in c["formulas"][:3])
        out.append({
            "title": f"{c['name']} - {p['title']}", "year": p["year"],
            "url": f"https://doi.org/{p['doi']}" if p.get("doi") else f"library://mechanism/{c['mech_id']}",
            "abstract": (f"{c['summary']} Transferable: {c['transferable']} "
                         + (f"Formulas: {formulas}. " if formulas else "")
                         + (f"Pages {','.join(map(str, c['pages']))}." if c["pages"] else ""))[:1800],
            "venue": "your research library", "cited_by": None, "library_mech_id": c["mech_id"],
        })
    return out


def queue_candidates(query: str, works: list[dict]) -> int:
    """Hand promising external papers to the library's acquisition queue (the
    user approves any download there)."""
    if not _ready():
        return 0
    try:
        from library import acquire, store

        conn = store.connect()
        try:
            return acquire.add_discovery_candidates(conn, query, works)
        finally:
            conn.close()
    except Exception as exc:
        logger.info("library queue failed: %s", exc)
        return 0
