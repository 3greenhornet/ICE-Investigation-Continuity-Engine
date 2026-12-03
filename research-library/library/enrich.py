"""OpenAlex metadata: DOI, year, venue, field/subfield, citations, open-access
location and the works a paper cites (for the acquisition queue).
OPENALEX_API_KEY (if set) gives a private daily budget. Never raises."""
from __future__ import annotations

import os
import re
from typing import Optional

_BASE = "https://api.openalex.org"
_SELECT = ("id,doi,display_name,publication_year,cited_by_count,primary_location,primary_topic,"
           "open_access,best_oa_location,referenced_works,authorships,abstract_inverted_index")


def _get(path: str, params: dict) -> tuple[Optional[dict], Optional[str]]:
    import httpx

    if not path.startswith("/works") or ".." in path or "@" in path:
        return None, "OpenAlex invalid path"
    params = dict(params)
    if os.getenv("OPENALEX_API_KEY"):
        params["api_key"] = os.getenv("OPENALEX_API_KEY")
    try:
        with httpx.Client(base_url=_BASE, timeout=25, follow_redirects=False) as client:
            r = client.get(path, params=params)
        if r.status_code != 200:
            return None, f"OpenAlex HTTP {r.status_code}"
        return r.json(), None
    except Exception as exc:
        return None, f"OpenAlex {type(exc).__name__}"


def _abstract(inv: Optional[dict]) -> Optional[str]:
    if not inv:
        return None
    return " ".join(w for _, w in sorted((p, w) for w, ps in inv.items() for p in ps))[:3000]


def _norm(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", (s or "").lower()))


def summarize(w: dict) -> dict:
    loc = w.get("primary_location") or {}
    pt = w.get("primary_topic") or {}
    oa = w.get("open_access") or {}
    best = w.get("best_oa_location") or {}
    return {
        "openalex_id": w.get("id"), "doi": (w.get("doi") or "").replace("https://doi.org/", "") or None,
        "title": w.get("display_name"), "year": w.get("publication_year"), "cited_by": w.get("cited_by_count"),
        "venue": (loc.get("source") or {}).get("display_name"),
        "field": (pt.get("field") or {}).get("display_name"), "subfield": (pt.get("subfield") or {}).get("display_name"),
        "is_oa": bool(oa.get("is_oa")), "oa_pdf_url": best.get("pdf_url") or None,
        "landing_url": best.get("landing_page_url") or loc.get("landing_page_url") or w.get("doi"),
        "authors": ", ".join(a.get("author", {}).get("display_name", "") for a in (w.get("authorships") or [])[:6]),
        "referenced_works": w.get("referenced_works") or [], "abstract": _abstract(w.get("abstract_inverted_index")),
    }


def lookup(doi: Optional[str], title: Optional[str]) -> tuple[Optional[dict], Optional[str]]:
    """Find the work by DOI, else by title search (accepted only if the titles
    share most of their words, so a wrong paper is never attached)."""
    if doi:
        from urllib.parse import quote

        safe_doi = quote(doi.strip(), safe="/:.-_")
        w, err = _get(f"/works/https://doi.org/{safe_doi}", {"select": _SELECT})
        if w:
            return summarize(w), None
    if title and len(title) > 12:
        res, err = _get("/works", {"search": title[:250], "per-page": 3, "select": _SELECT})
        for w in (res or {}).get("results", []):
            a, b = _norm(title), _norm(w.get("display_name") or "")
            if a and b and len(a & b) / max(len(a), len(b)) >= 0.7:
                return summarize(w), None
        return None, err or "no confident title match"
    return None, "no DOI or title"


def works_by_ids(ids: list[str]) -> list[dict]:
    """Batch-resolve OpenAlex work ids (W123...) into summaries (50 per call)."""
    out = []
    short = [i.rsplit("/", 1)[-1] for i in ids if i]
    for k in range(0, len(short), 50):
        res, _ = _get("/works", {"filter": "openalex:" + "|".join(short[k:k + 50]), "per-page": 50, "select": _SELECT})
        out += [summarize(w) for w in (res or {}).get("results", [])]
    return out


def search_works(query: str, n: int = 10, since_year: Optional[int] = None) -> list[dict]:
    params = {"search": query[:250], "per-page": n, "select": _SELECT}
    if since_year:
        params["filter"] = f"from_publication_date:{since_year}-01-01"
    res, _ = _get("/works", params)
    return [summarize(w) for w in (res or {}).get("results", [])]
