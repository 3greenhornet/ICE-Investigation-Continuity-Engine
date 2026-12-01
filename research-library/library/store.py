"""SQLite store: papers, chunks (FTS5 full-text), mechanisms (FTS5),
acquisitions (download queue) and optional chunk embeddings."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from library.config import DB_PATH, ensure_dirs

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    paper_id     TEXT PRIMARY KEY,          -- sha256 of the PDF bytes (dedupes copies)
    path         TEXT NOT NULL,             -- where it was read from
    title        TEXT, authors TEXT, year INTEGER, doi TEXT, venue TEXT,
    field        TEXT, subfield TEXT, cited_by INTEGER, openalex_id TEXT,
    pages        INTEGER, chars INTEGER,
    abstract     TEXT,
    fingerprint  TEXT,                      -- JSON: domain-stripped computational fingerprint
    status       TEXT NOT NULL DEFAULT 'extracted',   -- extracted | enriched | mechanisms | failed
    error        TEXT,
    added_at     REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id  TEXT NOT NULL REFERENCES papers(paper_id) ON DELETE CASCADE,
    section   TEXT, page_start INTEGER, page_end INTEGER,
    text      TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, section, content='chunks', content_rowid='chunk_id');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
  INSERT INTO chunks_fts(rowid, text, section) VALUES (new.chunk_id, new.text, new.section); END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, text, section) VALUES ('delete', old.chunk_id, old.text, old.section); END;
CREATE TABLE IF NOT EXISTS embeddings (
    chunk_id INTEGER PRIMARY KEY REFERENCES chunks(chunk_id) ON DELETE CASCADE,
    model    TEXT NOT NULL, vector BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS mechanisms (
    mech_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id     TEXT NOT NULL REFERENCES papers(paper_id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    kind         TEXT,      -- algorithm | model | design_principle | measurement | empirical_finding
    summary      TEXT,      -- what it computes / claims, domain-stripped
    evidence     TEXT,      -- what supports it in the paper (experiment, data, proof)
    formulas     TEXT,      -- JSON list of {latex, meaning, page, verbatim}
    variables    TEXT,      -- JSON {symbol: meaning}
    assumptions  TEXT, complexity TEXT, limitations TEXT,
    transferable TEXT,      -- which property transfers to other problems
    inversions   TEXT,      -- JSON list: ways to invert / repurpose it
    code         TEXT,      -- Python sketch (syntax-checked, untested)
    code_ok      INTEGER,   -- 1 = parses, 0 = does not
    pages        TEXT,      -- JSON list of page numbers it is based on
    structure    TEXT, data_object TEXT, inference TEXT, problem_form TEXT,
    created_at   REAL NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS mechanisms_fts USING fts5(name, summary, transferable, inversions, content='mechanisms', content_rowid='mech_id');
CREATE TRIGGER IF NOT EXISTS mech_ai AFTER INSERT ON mechanisms BEGIN
  INSERT INTO mechanisms_fts(rowid, name, summary, transferable, inversions)
  VALUES (new.mech_id, new.name, new.summary, new.transferable, new.inversions); END;
CREATE TRIGGER IF NOT EXISTS mech_ad AFTER DELETE ON mechanisms BEGIN
  INSERT INTO mechanisms_fts(mechanisms_fts, rowid, name, summary, transferable, inversions)
  VALUES ('delete', old.mech_id, old.name, old.summary, old.transferable, old.inversions); END;
CREATE TABLE IF NOT EXISTS acquisitions (
    acq_id       TEXT PRIMARY KEY,          -- openalex id or doi
    title        TEXT NOT NULL, doi TEXT, year INTEGER, cited_by INTEGER,
    reason       TEXT,                      -- why it looks promising
    score        REAL,
    oa_pdf_url   TEXT,                      -- open-access PDF if one exists
    landing_url  TEXT,
    access       TEXT,                      -- open | closed | unknown
    status       TEXT NOT NULL DEFAULT 'suggested',  -- suggested | approved | rejected | downloaded | needs_user | ingested | failed
    note         TEXT,
    requested_by TEXT,                      -- paper_id or 'discovery:<query>'
    created_at   REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS explore_arms (    -- Beta posteriors trained by approve/reject
    arm       TEXT PRIMARY KEY,                -- 'subfield:<name>' or 'lane:near' / 'lane:far'
    approved  INTEGER NOT NULL DEFAULT 0,
    rejected  INTEGER NOT NULL DEFAULT 0,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS idx_chunks_paper ON chunks(paper_id);
CREATE INDEX IF NOT EXISTS idx_mech_paper ON mechanisms(paper_id);
CREATE INDEX IF NOT EXISTS idx_acq_status ON acquisitions(status);
"""


def connect(path: Path = DB_PATH, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)
    else:
        ensure_dirs()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        _migrate(conn)
    conn.row_factory = sqlite3.Row
    return conn


# Columns added after the first release: CREATE TABLE IF NOT EXISTS does not
# add them to an existing database, so they are added here (idempotent).
_ADDED_COLUMNS = {
    "acquisitions": [("field", "TEXT"), ("subfield", "TEXT"), ("abstract", "TEXT"),
                     ("explore_score", "REAL"), ("factors", "TEXT")],
}


def _migrate(conn: sqlite3.Connection) -> None:
    for table, cols in _ADDED_COLUMNS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, typ in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
    conn.commit()


def now() -> float:
    return time.time()


def jdump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def jload(v: Optional[str], default: Any = None) -> Any:
    if not v:
        return default
    try:
        return json.loads(v)
    except ValueError:
        return default


def upsert_paper(conn: sqlite3.Connection, row: dict) -> None:
    cols = list(row)
    conn.execute(
        f"INSERT INTO papers ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)}) "
        f"ON CONFLICT(paper_id) DO UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in cols if c != 'paper_id')}",
        [row[c] for c in cols])


def update_paper(conn: sqlite3.Connection, paper_id: str, **fields: Any) -> None:
    fields["updated_at"] = now()
    conn.execute(f"UPDATE papers SET {', '.join(f'{k}=?' for k in fields)} WHERE paper_id=?",
                 [*fields.values(), paper_id])


def insert_chunks(conn: sqlite3.Connection, paper_id: str, chunks: Iterable[dict]) -> int:
    conn.execute("DELETE FROM chunks WHERE paper_id=?", (paper_id,))
    n = 0
    for c in chunks:
        conn.execute("INSERT INTO chunks (paper_id, section, page_start, page_end, text) VALUES (?,?,?,?,?)",
                     (paper_id, c.get("section"), c.get("page_start"), c.get("page_end"), c["text"]))
        n += 1
    return n
