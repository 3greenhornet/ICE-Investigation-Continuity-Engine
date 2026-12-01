"""PDF -> page-tagged markdown (pymupdf4llm) -> sections -> chunks.

pymupdf4llm keeps headings, reading order and tables, which is what an LLM
needs to find methods and formulas. Display equations and figure text are
lossy in any text extractor, so every chunk keeps its page range and
mechanism formulas are labelled as reconstructions with the page to check.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Optional

from library.config import CHUNK_CHARS

_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>{}]+[^\s\"<>{}.,;)\]])", re.I)
_ARXIV = re.compile(r"arXiv:\s?(\d{4}\.\d{4,5})(v\d+)?", re.I)
_HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_REFS = re.compile(r"^(references|bibliography|works cited)\b", re.I)
_BACK = re.compile(r"^(acknowledg|ethics statement|reproducibility statement|the use of large language models)", re.I)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pdf_pages(path: Path) -> list[dict]:
    """[{page: 1-based, text: markdown}] for the whole PDF."""
    import pymupdf
    import pymupdf4llm

    doc = pymupdf.open(path)
    try:
        pages = pymupdf4llm.to_markdown(doc, page_chunks=True, show_progress=False)
    finally:
        doc.close()
    out = []
    for i, p in enumerate(pages, 1):
        meta = p.get("metadata") or {}
        out.append({"page": int(meta.get("page", i) or i), "text": p.get("text") or ""})
    return out


def guess_title(pages: list[dict], fallback: str) -> str:
    first = pages[0]["text"] if pages else ""
    for line in first.splitlines()[:40]:
        m = _HEAD.match(line.strip())
        t = (m.group(2) if m else "").strip("*_ ").strip()
        if m and 12 <= len(t) <= 220 and not re.match(r"^(abstract|introduction|\d+\s)", t, re.I):
            return t
    for line in first.splitlines()[:15]:  # bold first lines are often the title
        t = line.strip().strip("*_# ").strip()
        if 15 <= len(t) <= 220 and not t.lower().startswith(("published", "proceedings", "arxiv")):
            return t
    return fallback


def find_ids(pages: list[dict]) -> dict:
    text = "\n".join(p["text"] for p in pages[:2])
    doi = _DOI.search(text)
    arx = _ARXIV.search(text)
    return {"doi": doi.group(1).lower() if doi else None, "arxiv": arx.group(1) if arx else None}


def sections(pages: list[dict]) -> list[dict]:
    """Split into sections by markdown headings: [{section, page, text}]."""
    out: list[dict] = []
    cur = {"section": "front matter", "page": pages[0]["page"] if pages else 1, "lines": []}
    for p in pages:
        for line in p["text"].splitlines():
            m = _HEAD.match(line.strip())
            if m and len(m.group(2)) < 160:
                if cur["lines"]:
                    out.append({"section": cur["section"], "page": cur["page"], "text": "\n".join(cur["lines"])})
                cur = {"section": m.group(2).strip("*_ "), "page": p["page"], "lines": []}
            else:
                cur["lines"].append(line)
                cur.setdefault("last_page", p["page"])
                cur["last_page"] = p["page"]
    if cur["lines"]:
        out.append({"section": cur["section"], "page": cur["page"], "text": "\n".join(cur["lines"])})
    return out


def abstract_of(secs: list[dict]) -> Optional[str]:
    for s in secs[:6]:
        if s["section"].lower().startswith("abstract"):
            return re.sub(r"\s+", " ", s["text"]).strip()[:3000]
    for s in secs[:3]:
        m = re.search(r"(?is)\babstract\b[\s.:—-]*(.{200,2500}?)(\n\s*\n|\n#)", s["text"])
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    return None


def chunk_sections(secs: list[dict], pages: list[dict], max_chars: int = CHUNK_CHARS) -> list[dict]:
    """Paragraph-packed chunks per section; references and back matter excluded."""
    page_of_line: list[tuple[int, str]] = []
    chunks: list[dict] = []
    in_refs = False
    for s in secs:
        title = s["section"]
        if _REFS.match(title):
            in_refs = True
        if in_refs or _BACK.match(title):
            if in_refs and not _REFS.match(title) and re.match(r"^[A-Z]\b|^appendix", title, re.I):
                in_refs = False  # appendices after references are content again
            else:
                continue
        paras = [x.strip() for x in re.split(r"\n\s*\n", s["text"]) if x.strip()]
        buf, start = "", s["page"]
        for para in paras:
            if len(buf) + len(para) > max_chars and buf:
                chunks.append({"section": title, "page_start": start, "page_end": s["page"], "text": buf.strip()})
                buf, start = "", s["page"]
            buf += para + "\n\n"
        if buf.strip() and len(buf.strip()) > 80:
            chunks.append({"section": title, "page_start": start, "page_end": s["page"], "text": buf.strip()})
    del page_of_line
    # page_end: the last page whose text contains the chunk's final words
    for c in chunks:
        tail = c["text"][-80:]
        for p in pages:
            if p["page"] >= c["page_start"] and tail[:40] in p["text"]:
                c["page_end"] = p["page"]
                break
    return chunks
