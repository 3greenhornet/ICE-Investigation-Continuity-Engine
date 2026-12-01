"""Ingestion: scan sources (read-only) + inbox -> dedupe by content hash ->
extract -> chunks -> OpenAlex enrichment -> mechanism extraction -> reference
candidates for the acquisition queue. Each stage is resumable: a paper's
`status` says how far it got, and re-running continues from there."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Optional

from library import config, store
from library.extract import abstract_of, chunk_sections, find_ids, guess_title, pdf_pages, sections, sha256_file

logger = logging.getLogger(__name__)


def scan(extra: Optional[list[Path]] = None) -> list[Path]:
    roots = list(config.SOURCES) + [config.INBOX, config.DOWNLOADS] + list(extra or [])
    seen, out = set(), []
    for root in roots:
        root = Path(root)
        files = [root] if root.is_file() else (sorted(root.rglob("*.pdf")) if root.is_dir() else [])
        for f in files:
            if f.suffix.lower() == ".pdf" and f.resolve() not in seen:
                seen.add(f.resolve())
                out.append(f)
    return out


def ingest_file(conn, path: Path, log: Callable[[str], None] = print) -> tuple[str, str]:
    """Extract one PDF into the store. Returns (paper_id, 'new'|'duplicate'|'known'|'failed')."""
    size_mb = path.stat().st_size / 1e6
    if size_mb > config.MAX_PDF_MB:
        return "", "failed"
    pid = sha256_file(path)
    row = conn.execute("SELECT path, status FROM papers WHERE paper_id=?", (pid,)).fetchone()
    if row:
        return pid, "known" if Path(row["path"]) == path else "duplicate"
    try:
        pages = pdf_pages(path)
    except Exception as exc:
        store.upsert_paper(conn, {"paper_id": pid, "path": str(path), "title": path.stem, "status": "failed",
                                  "error": f"extract: {exc}"[:300], "added_at": store.now(), "updated_at": store.now()})
        conn.commit()
        return pid, "failed"
    secs = sections(pages)
    ids = find_ids(pages)
    chunks = chunk_sections(secs, pages)
    store.upsert_paper(conn, {
        "paper_id": pid, "path": str(path), "title": guess_title(pages, path.stem), "doi": ids["doi"],
        "pages": len(pages), "chars": sum(len(p["text"]) for p in pages), "abstract": abstract_of(secs),
        "status": "extracted", "error": None, "added_at": store.now(), "updated_at": store.now()})
    store.insert_chunks(conn, pid, chunks)
    conn.commit()
    log(f"  extracted {path.name}: {len(pages)} pages, {len(chunks)} chunks")
    return pid, "new"


def enrich_paper(conn, pid: str, log: Callable[[str], None] = print) -> Optional[list[str]]:
    from library.enrich import lookup

    p = conn.execute("SELECT title, doi FROM papers WHERE paper_id=?", (pid,)).fetchone()
    meta, err = lookup(p["doi"], p["title"])
    if not meta:
        store.update_paper(conn, pid, status="enriched", error=f"openalex: {err}"[:200])
        conn.commit()
        log(f"  no OpenAlex match ({err})")
        return None
    twin = conn.execute("SELECT paper_id, path FROM papers WHERE paper_id != ? AND status != 'duplicate' AND "
                        "((doi IS NOT NULL AND lower(doi) = lower(?)) OR (openalex_id IS NOT NULL AND openalex_id = ?))",
                        (pid, meta.get("doi") or "", meta.get("openalex_id") or "")).fetchone()
    if twin:
        # Same work as an ingested paper (different download of the same PDF):
        # keep the first, drop this copy's passages so search is not doubled.
        conn.execute("DELETE FROM chunks WHERE paper_id=?", (pid,))
        store.update_paper(conn, pid, status="duplicate", doi=meta.get("doi"), title=meta.get("title"),
                           error=f"same work as {Path(twin['path']).name}")
        conn.commit()
        log(f"  duplicate of {Path(twin['path']).name} (same DOI); passages removed")
        return None
    fields = {k: meta[k] for k in ("doi", "year", "venue", "field", "subfield", "cited_by", "openalex_id", "authors")}
    fields["title"] = meta["title"] or p["title"]
    current = conn.execute("SELECT abstract FROM papers WHERE paper_id=?", (pid,)).fetchone()["abstract"]
    if not current and meta.get("abstract"):
        fields["abstract"] = meta["abstract"]
    store.update_paper(conn, pid, status="enriched", error=None, **fields)
    conn.commit()
    log(f"  OpenAlex: {fields['title'][:70]} ({fields['year']}, {fields['field']}, cited {fields['cited_by']})")
    return meta.get("referenced_works") or []


def mechanisms_for(conn, pid: str, log: Callable[[str], None] = print) -> int:
    from library.mechanisms import extract

    p = conn.execute("SELECT title, pages FROM papers WHERE paper_id=?", (pid,)).fetchone()
    chunks = [dict(r) for r in conn.execute(
        "SELECT section, page_start, page_end, text FROM chunks WHERE paper_id=? ORDER BY chunk_id", (pid,))]
    cards, fp, model = extract(p["title"], chunks, p["pages"] or 0)
    if model is None:
        log("  mechanisms: no LLM answered; will retry on the next run")
        return 0
    conn.execute("DELETE FROM mechanisms WHERE paper_id=?", (pid,))
    for c in cards:
        conn.execute(
            "INSERT INTO mechanisms (paper_id, name, kind, summary, evidence, formulas, variables, assumptions, "
            "complexity, limitations, transferable, inversions, code, code_ok, pages, structure, data_object, "
            "inference, problem_form, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, c["name"], c["kind"], c["summary"], c["evidence"], store.jdump(c["formulas"]),
             store.jdump(c["variables"]), c["assumptions"], c["complexity"], c["limitations"], c["transferable"],
             store.jdump(c["inversions"]), c["code"], int(c["code_ok"]), store.jdump(c["pages"]), c["structure"],
             c["data_object"], c["inference"], c["problem_form"], store.now()))
    store.update_paper(conn, pid, status="mechanisms", fingerprint=store.jdump({**fp, "model": model}))
    conn.commit()
    log(f"  mechanisms: {len(cards)} cards ({model}); code sketches parse: "
        f"{sum(c['code_ok'] for c in cards)}/{sum(1 for c in cards if c['code'])}")
    return len(cards)


def run(extra: Optional[list[Path]] = None, mechanisms: bool = True, references: bool = True,
        log: Callable[[str], None] = print) -> dict:
    """Ingest everything pending. Safe to re-run (resumes by status)."""
    from library.acquire import add_reference_candidates

    conn = store.connect()
    stats = {"scanned": 0, "new": 0, "duplicate": 0, "known": 0, "failed": 0, "enriched": 0, "cards": 0}
    for path in scan(extra):
        stats["scanned"] += 1
        pid, state = ingest_file(conn, path, log)
        stats[state] += 1
        if state == "duplicate":
            log(f"  duplicate of an ingested paper: {path.name}")
    todo = conn.execute("SELECT paper_id, status, path FROM papers WHERE status IN ('extracted','enriched')").fetchall()
    for r in todo:
        log(f"- {Path(r['path']).name}")
        refs = None
        if r["status"] == "extracted":
            refs = enrich_paper(conn, r["paper_id"], log)
            stats["enriched"] += 1
        if refs and references:
            n = add_reference_candidates(conn, r["paper_id"], refs)
            log(f"  {n} cited works added to the acquisition queue as suggestions")
        if mechanisms:
            stats["cards"] += mechanisms_for(conn, r["paper_id"], log)
    from library.acquire import mark_ingested, rescore

    mark_ingested(conn)
    stats["queue_rescored"] = rescore(conn)
    conn.close()
    return stats
