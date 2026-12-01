"""Local-first search over the library: mechanism cards and text chunks.

BM25 (SQLite FTS5) always; when chunk embeddings exist (library embed) the
top BM25 candidates are re-scored with the local bge embedder and the two
rankings are fused. Results are compact text-friendly dicts with page
references, so an agent can open the exact page instead of the whole paper.
"""
from __future__ import annotations

import re
from typing import Optional

from library import store

_STOP = set("a an and are as at be by can do does for from has have how in into is it its of on or that the "
            "this to was we what when where which while who why will with without".split())


def _fts_query(text: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{2,}", text.lower()) if w not in _STOP]
    # OR over terms: BM25 ranks documents that match more (and rarer) terms higher
    return " OR ".join(f'"{w}"' for w in dict.fromkeys(words))[:2000] or '""'


def mechanisms(query: str, limit: int = 8, kind: Optional[str] = None, conn=None) -> list[dict]:
    own = conn is None
    conn = conn or store.connect(readonly=True)
    try:
        sql = ("SELECT m.*, p.title AS paper_title, p.year, p.doi, p.field, bm25(mechanisms_fts) AS rank "
               "FROM mechanisms_fts JOIN mechanisms m ON m.mech_id = mechanisms_fts.rowid "
               "JOIN papers p ON p.paper_id = m.paper_id WHERE mechanisms_fts MATCH ?")
        args: list = [_fts_query(query)]
        if kind:
            sql += " AND m.kind = ?"
            args.append(kind)
        rows = conn.execute(sql + " ORDER BY rank LIMIT ?", (*args, limit)).fetchall()
        return [_card(r) for r in rows]
    finally:
        if own:
            conn.close()


def _card(r) -> dict:
    return {
        "mech_id": r["mech_id"], "name": r["name"], "kind": r["kind"], "summary": r["summary"],
        "evidence": r["evidence"], "formulas": store.jload(r["formulas"], []), "variables": store.jload(r["variables"], {}),
        "assumptions": r["assumptions"], "complexity": r["complexity"], "limitations": r["limitations"],
        "transferable": r["transferable"], "inversions": store.jload(r["inversions"], []),
        "code": r["code"], "code_parses": bool(r["code_ok"]), "pages": store.jload(r["pages"], []),
        "facets": {k: r[k] for k in ("structure", "data_object", "inference", "problem_form")},
        "paper": {"title": r["paper_title"], "year": r["year"], "doi": r["doi"], "field": r["field"],
                  "paper_id": r["paper_id"]},
        "score": round(-float(r["rank"]), 3) if "rank" in r.keys() else None,
    }


def chunks(query: str, limit: int = 8, conn=None, rerank: bool = True) -> list[dict]:
    own = conn is None
    conn = conn or store.connect(readonly=True)
    try:
        rows = conn.execute(
            "SELECT c.chunk_id, c.paper_id, c.section, c.page_start, c.page_end, c.text, p.title, p.year, "
            "bm25(chunks_fts) AS rank FROM chunks_fts JOIN chunks c ON c.chunk_id = chunks_fts.rowid "
            "JOIN papers p ON p.paper_id = c.paper_id WHERE chunks_fts MATCH ? ORDER BY rank LIMIT ?",
            (_fts_query(query), max(limit * 4, 20))).fetchall()
        hits = [{"chunk_id": r["chunk_id"], "paper_id": r["paper_id"], "title": r["title"], "year": r["year"],
                 "section": r["section"], "pages": f"{r['page_start']}-{r['page_end']}", "text": r["text"],
                 "bm25": -float(r["rank"])} for r in rows]
        if rerank and hits:
            hits = _fuse_with_embeddings(conn, query, hits)
        return hits[:limit]
    finally:
        if own:
            conn.close()


def _fuse_with_embeddings(conn, query: str, hits: list[dict]) -> list[dict]:
    import numpy as np

    vecs = {r["chunk_id"]: np.frombuffer(r["vector"], dtype=np.float32) for r in conn.execute(
        f"SELECT chunk_id, vector FROM embeddings WHERE chunk_id IN ({','.join('?' * len(hits))})",
        [h["chunk_id"] for h in hits])}
    if len(vecs) < len(hits) // 2:
        return hits  # embeddings not computed for these chunks: keep BM25 order
    try:
        from library.embed import embed_texts

        q = embed_texts([query], query=True)[0]
    except Exception:
        return hits
    # reciprocal rank fusion of BM25 and cosine rankings (k=60)
    by_cos = sorted(hits, key=lambda h: -float(vecs[h["chunk_id"]] @ q) if h["chunk_id"] in vecs else 0.0)
    rrf = {h["chunk_id"]: 0.0 for h in hits}
    for rank, h in enumerate(hits):
        rrf[h["chunk_id"]] += 1 / (60 + rank)
    for rank, h in enumerate(by_cos):
        rrf[h["chunk_id"]] += 1 / (60 + rank)
    return sorted(hits, key=lambda h: -rrf[h["chunk_id"]])
