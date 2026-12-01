"""Acquisition queue: papers worth reading in full, and how to get them.

Sources of candidates: works cited by ingested papers (co-citation within the
library is the strongest signal: if several of YOUR papers cite it, it is
probably foundational for your problem) and discovery results.

Nothing is downloaded without an explicit decision by the user:
  suggested --(user approves)--> approved --(fetch)--> downloaded --(ingest)--> ingested
  closed access: suggested --(user approves)--> needs_user  (you save the PDF into the inbox)
Downloads only use the PDF URL OpenAlex reports for the work (never an
arbitrary page), must start with %PDF, and are capped in size.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Optional

from library import config, store


def _score(cocited: int, cited_by: Optional[int], year: Optional[int]) -> float:
    return round(2.0 * cocited + 0.35 * math.log1p(cited_by or 0) + (0.6 if (year or 0) >= 2024 else 0.0), 3)


def interest_profile(conn) -> str:
    """What the user cares about: titles + abstracts of their library, plus the
    headings of any LIBRARY_INTERESTS documents (e.g. a research board)."""
    import os

    parts = [f"{r['title'] or ''}. {r['abstract'] or ''}" for r in
             conn.execute("SELECT title, abstract FROM papers WHERE status != 'duplicate'")]
    for p in [x.strip() for x in os.getenv("LIBRARY_INTERESTS", "").split(";") if x.strip()]:
        try:
            text = Path(p).read_text(encoding="utf-8", errors="replace")
            parts += [ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("#")]
        except OSError:
            pass
    return "\n".join(parts)


def rescore(conn) -> int:
    """Re-rank the whole queue: co-citation by DISTINCT papers (duplicate
    copies excluded) + relevance to the interest profile (TF-IDF cosine of
    the candidate title) + citations + recency."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    dups = {r["paper_id"] for r in conn.execute("SELECT paper_id FROM papers WHERE status='duplicate'")}

    def _key(t: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", (t or "").lower())[:60]

    owned = {_key(r["title"]) for r in conn.execute("SELECT title FROM papers WHERE title IS NOT NULL")}
    for r in conn.execute("SELECT acq_id, title FROM acquisitions WHERE status='suggested'").fetchall():
        if _key(r["title"]) in owned:  # already in the library (records without a DOI)
            conn.execute("UPDATE acquisitions SET status='ingested', note='already in your library', "
                         "updated_at=? WHERE acq_id=?", (store.now(), r["acq_id"]))
    rows = conn.execute("SELECT acq_id, title, abstract, subfield, year, cited_by, requested_by FROM acquisitions "
                        "WHERE status='suggested'").fetchall()
    if not rows:
        return 0
    profile = interest_profile(conn)
    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True, ngram_range=(1, 2), min_df=1)
    mat = vec.fit_transform([profile] + [r["title"] or "" for r in rows])
    rel = cosine_similarity(mat[0:1], mat[1:]).ravel()
    rel = rel / rel.max() if rel.max() > 0 else rel
    from library.diversity import explore_scores

    far = explore_scores(conn, rows, [float(x) for x in rel])   # the far lane (library/diversity.py)
    for r, rv, fx in zip(rows, rel, far):
        req = [x for x in (r["requested_by"] or "").split("|") if x and not x.startswith("discovery:")]
        distinct = len({x for x in req if x not in dups})
        cocite = 2.0 * (distinct or (1 if req else 0))
        recency = 0.6 if (r["year"] or 0) >= 2024 else 0.0
        cites = 0.25 * math.log1p(r["cited_by"] or 0)
        score = round(cocite + 5.0 * float(rv) + cites + recency, 3)
        if distinct > 1:
            reason = f"cited by {distinct} of your papers"
        elif req:
            reason = "cited by one of your papers"
        else:
            reason = "found by discovery"
        reason += f"; relevance to your interests {rv:.2f}"
        factors = {"cocitation": cocite, "interest": round(5.0 * float(rv), 3), "citations": round(cites, 3),
                   "recency": recency, **fx}
        conn.execute("UPDATE acquisitions SET score=?, reason=?, explore_score=?, factors=? WHERE acq_id=?",
                     (score, reason, fx["explore_score"], store.jdump(factors), r["acq_id"]))
    conn.commit()
    return len(rows)


def backfill_metadata(conn, limit: int = 400) -> int:
    """Field, subfield and abstract for queued OpenAlex works that lack them
    (rows queued before these columns existed). Metadata only: nothing is
    downloaded."""
    from library.enrich import works_by_ids

    rows = conn.execute("SELECT acq_id FROM acquisitions WHERE status='suggested' AND subfield IS NULL "
                        "AND acq_id LIKE 'https://openalex.org/%' LIMIT ?", (limit,)).fetchall()
    n = 0
    for w in works_by_ids([r["acq_id"] for r in rows]):
        cur = conn.execute("UPDATE acquisitions SET field=COALESCE(field, ?), subfield=?, "
                           "abstract=COALESCE(abstract, ?) WHERE acq_id=?",
                           (w.get("field"), w.get("subfield"), w.get("abstract"), w["openalex_id"]))
        n += cur.rowcount
    conn.commit()
    return n


def _known_dois(conn) -> set[str]:
    return {(r["doi"] or "").lower() for r in conn.execute("SELECT doi FROM papers WHERE doi IS NOT NULL")}


def add_reference_candidates(conn, paper_id: str, referenced_ids: list[str], max_new: int = 40) -> int:
    from library.enrich import works_by_ids

    title = (conn.execute("SELECT title FROM papers WHERE paper_id=?", (paper_id,)).fetchone() or {"title": ""})["title"]
    known = _known_dois(conn)
    added = 0
    for w in works_by_ids(referenced_ids[:150]):
        key = w["openalex_id"] or w["doi"]
        if not key or (w["doi"] or "").lower() in known:
            continue
        row = conn.execute("SELECT reason, requested_by, status FROM acquisitions WHERE acq_id=?", (key,)).fetchone()
        if row:
            requesters = set((row["requested_by"] or "").split("|")) | {paper_id}
            cocited = len(requesters)
            conn.execute("UPDATE acquisitions SET requested_by=?, score=?, reason=?, updated_at=? WHERE acq_id=?",
                         ("|".join(sorted(requesters)), _score(cocited, w["cited_by"], w["year"]),
                          f"cited by {cocited} of your papers", store.now(), key))
            continue
        if added >= max_new:
            continue
        access = "open" if w["oa_pdf_url"] else ("closed" if w["is_oa"] is False else "unknown")
        conn.execute(
            "INSERT INTO acquisitions (acq_id, title, doi, year, cited_by, reason, score, oa_pdf_url, landing_url, "
            "access, status, requested_by, field, subfield, abstract, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,'suggested',?,?,?,?,?,?)",
            (key, w["title"] or "(untitled)", w["doi"], w["year"], w["cited_by"], f"cited by: {title[:120]}",
             _score(1, w["cited_by"], w["year"]), w["oa_pdf_url"], w["landing_url"], access, paper_id,
             w.get("field"), w.get("subfield"), w.get("abstract"), store.now(), store.now()))
        added += 1
    conn.commit()
    return added


def add_discovery_candidates(conn, query: str, works: list[dict]) -> int:
    """Discovery found these works promising; queue the ones not in the library.
    The discovery field a work came from is kept as its subfield, so the
    diversity lanes (library/diversity.py) know where it sits."""
    known = _known_dois(conn)
    n = 0
    for w in works:
        key = w.get("openalex_id") or w.get("doi") or w.get("url")
        if not key or (w.get("doi") or "").lower() in known:
            continue
        if conn.execute("SELECT 1 FROM acquisitions WHERE acq_id=?", (key,)).fetchone():
            continue
        conn.execute(
            "INSERT INTO acquisitions (acq_id, title, doi, year, cited_by, reason, score, oa_pdf_url, landing_url, "
            "access, status, requested_by, subfield, abstract, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,'suggested',?,?,?,?,?)",
            (key, w.get("title") or "(untitled)", w.get("doi"), w.get("year"), w.get("cited_by"),
             w.get("reason") or f"relevant to: {query[:120]}", w.get("score") or 1.0, w.get("oa_pdf_url"),
             w.get("landing_url") or w.get("url"), "open" if w.get("oa_pdf_url") else "unknown",
             f"discovery:{query[:80]}", w.get("field"), (w.get("abstract") or "")[:3000] or None,
             store.now(), store.now()))
        n += 1
    conn.commit()
    return n


def queue(conn=None, status: Optional[str] = "suggested", limit: int = 25) -> list[dict]:
    own = conn is None
    conn = conn or store.connect(readonly=True)
    try:
        sql = "SELECT * FROM acquisitions" + (" WHERE status=?" if status else "") + " ORDER BY score DESC, cited_by DESC LIMIT ?"
        rows = conn.execute(sql, ((status, limit) if status else (limit,))).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def decide(conn, acq_ids: list[str], approve: bool, note: str = "") -> list[dict]:
    """Record the user's decision. Approved open-access items become 'approved'
    (fetch downloads them); approved closed ones become 'needs_user'."""
    out = []
    for a in acq_ids:
        row = conn.execute("SELECT oa_pdf_url, landing_url, doi, title, subfield, status FROM acquisitions "
                           "WHERE acq_id=?", (a,)).fetchone()
        if not row:
            out.append({"acq_id": a, "error": "unknown"})
            continue
        if row["status"] == "suggested":   # a decision trains exploration, not only ranking
            from library.diversity import record_decision

            record_decision(conn, row, approve)
        oa_url = row["oa_pdf_url"]
        if approve and not oa_url and str(a).startswith("https://openalex.org/"):
            # discovery hands over works without access info: resolve it now
            from library.enrich import works_by_ids

            found = works_by_ids([a])
            if found and found[0].get("oa_pdf_url"):
                oa_url = found[0]["oa_pdf_url"]
                conn.execute("UPDATE acquisitions SET oa_pdf_url=?, access='open' WHERE acq_id=?", (oa_url, a))
        status = "rejected" if not approve else ("approved" if oa_url else "needs_user")
        msg = note
        if status == "needs_user":
            msg = (f"Not openly downloadable. Open {row['landing_url'] or ('https://doi.org/' + (row['doi'] or ''))}, "
                   f"download the PDF and save it into {config.INBOX} -- the next ingest picks it up.")
        conn.execute("UPDATE acquisitions SET status=?, note=?, updated_at=? WHERE acq_id=?", (status, msg, store.now(), a))
        out.append({"acq_id": a, "title": row["title"], "status": status, "note": msg})
    conn.commit()
    return out


def _safe_name(title: str, acq_id: str) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "_", title or "paper").strip("_")[:80]
    return f"{base}_{re.sub(r'[^A-Za-z0-9]', '', acq_id)[-12:]}.pdf"


def fetch_approved(conn, limit: int = 10) -> list[dict]:
    """Download approved open-access PDFs into data/downloads (then run ingest)."""
    import httpx

    config.ensure_dirs()
    out = []
    for r in conn.execute("SELECT * FROM acquisitions WHERE status='approved' LIMIT ?", (limit,)).fetchall():
        dest = config.DOWNLOADS / _safe_name(r["title"], r["acq_id"])
        try:
            with httpx.stream("GET", r["oa_pdf_url"], timeout=60, follow_redirects=True,
                              headers={"User-Agent": "research-library/0.1 (personal research)"}) as resp:
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}")
                data = bytearray()
                for block in resp.iter_bytes():
                    data += block
                    if len(data) > config.MAX_PDF_MB * 1e6:
                        raise RuntimeError("larger than LIBRARY_MAX_PDF_MB")
            if not bytes(data[:5]).startswith(b"%PDF"):
                raise RuntimeError("not a PDF (publisher page or paywall); download it yourself")
            dest.write_bytes(bytes(data))
            conn.execute("UPDATE acquisitions SET status='downloaded', note=?, updated_at=? WHERE acq_id=?",
                         (str(dest), store.now(), r["acq_id"]))
            out.append({"acq_id": r["acq_id"], "title": r["title"], "status": "downloaded", "path": str(dest),
                        "mb": round(len(data) / 1e6, 1)})
        except Exception as exc:
            note = (f"Download failed ({exc}). Open {r['landing_url']}, save the PDF into {config.INBOX}.")[:500]
            conn.execute("UPDATE acquisitions SET status='needs_user', note=?, updated_at=? WHERE acq_id=?",
                         (note, store.now(), r["acq_id"]))
            out.append({"acq_id": r["acq_id"], "title": r["title"], "status": "needs_user", "note": note})
        conn.commit()
    return out


def mark_ingested(conn) -> int:
    """Close the loop: downloaded items whose DOI is now in the library."""
    known = _known_dois(conn)
    n = 0
    for r in conn.execute("SELECT acq_id, doi FROM acquisitions WHERE status IN ('downloaded','needs_user')").fetchall():
        if r["doi"] and r["doi"].lower() in known:
            conn.execute("UPDATE acquisitions SET status='ingested', updated_at=? WHERE acq_id=?", (store.now(), r["acq_id"]))
            n += 1
    conn.commit()
    return n
