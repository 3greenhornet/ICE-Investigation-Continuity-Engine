"""MCP server for the research library (official MCP Python SDK 2.x).

Tools (compact text output, no LLM calls except library_ingest's mechanism step):
  library_search          mechanisms (default) or text passages, local first, with page refs
  library_mechanism       one mechanism card in full (formulas, variables, code sketch)
  library_paper           one paper: metadata + its mechanism list
  library_status          what is in the library and the queue
  library_queue           papers worth getting in full: near + exploration lanes, labelled, with diversity scores
  library_get_papers      ask YOU (elicitation dialog) to approve downloads; downloads only on your yes
  library_ingest          ingest new PDFs (inbox, sources) and extract mechanisms
Resource:
  library://overview      the library in one page (attach with @)

Run: python -m library.mcp_server   (stdio)
"""
from __future__ import annotations

import sys
from typing import Optional

from pydantic import BaseModel, Field

from mcp.server.mcpserver import Context, MCPServer

from library import acquire, config, diversity, ingest, search, store

INSTRUCTIONS = """Research library of papers the user has read or approved. Use it BEFORE web search when a
problem might be solved by a known mechanism: library_search returns mechanism cards (what it computes,
formulas with page numbers, what transfers to other domains, inversions, a code sketch). Cite paper + page.
Formulas marked 'reconstructed' must be checked on that page. When a promising paper is missing or only
its abstract is known, use library_queue / library_get_papers: the user approves every download."""

server = MCPServer(name="research-library", instructions=INSTRUCTIONS)


def _fmt_card(c: dict, full: bool = False) -> str:
    lines = [f"## [{c['mech_id']}] {c['name']} ({c['kind']}) - {c['paper']['title']} ({c['paper']['year']}), "
             f"p.{','.join(map(str, c['pages'])) or '?'}",
             c["summary"] or "", f"Transfers: {c['transferable']}"]
    if c["inversions"]:
        lines.append("Inversions: " + " | ".join(c["inversions"]))
    for f in c["formulas"][: (12 if full else 2)]:
        lines.append(f"  $ {f['latex']}  ({f['meaning']}; p.{f['page']}{'' if f['verbatim'] else ', reconstructed - verify'})")
    if full:
        if c["variables"]:
            lines.append("Variables: " + "; ".join(f"{k} = {v}" for k, v in c["variables"].items()))
        for k in ("evidence", "assumptions", "complexity", "limitations"):
            if c.get(k):
                lines.append(f"{k.capitalize()}: {c[k]}")
        lines.append("Facets: " + ", ".join(f"{k}={v}" for k, v in c["facets"].items() if v))
        if c["code"]:
            lines.append(f"Code sketch ({'parses' if c['code_parses'] else 'DOES NOT PARSE'}; untested):\n```python\n{c['code']}\n```")
    return "\n".join(lines)


@server.tool()
def library_search(query: str, kind: str = "mechanisms", limit: int = 6) -> str:
    """Search the local research library. kind='mechanisms' (default: reusable mechanism cards)
    or 'passages' (text with section and pages)."""
    limit = max(1, min(limit, 15))
    if kind == "passages":
        rows = search.chunks(query, limit)
        return "\n\n".join(f"## {r['title']} ({r['year']}) - {r['section']}, p.{r['pages']}\n{r['text'][:900]}"
                           for r in rows) or "No passages matched."
    rows = search.mechanisms(query, limit)
    return "\n\n".join(_fmt_card(c) for c in rows) or "No mechanism matched. Try kind='passages' or broader words."


@server.tool()
def library_mechanism(mech_id: int) -> str:
    """One mechanism card in full: formulas, variables, assumptions, evidence and the code sketch."""
    conn = store.connect(readonly=True)
    try:
        r = conn.execute("SELECT m.*, p.title AS paper_title, p.year, p.doi, p.field FROM mechanisms m "
                         "JOIN papers p ON p.paper_id=m.paper_id WHERE m.mech_id=?", (mech_id,)).fetchone()
        return _fmt_card(search._card(r), full=True) if r else f"No mechanism {mech_id}."
    finally:
        conn.close()


@server.tool()
def library_paper(query: str) -> str:
    """A paper by title words or DOI: metadata, abstract and its mechanism list."""
    conn = store.connect(readonly=True)
    try:
        r = conn.execute("SELECT * FROM papers WHERE doi = ? OR lower(title) LIKE ? ORDER BY cited_by DESC LIMIT 1",
                         (query.lower(), f"%{query.lower()}%")).fetchone()
        if not r:
            return "No such paper in the library."
        mechs = conn.execute("SELECT mech_id, name, kind FROM mechanisms WHERE paper_id=?", (r["paper_id"],)).fetchall()
        return (f"# {r['title']} ({r['year']})\nDOI: {r['doi'] or '-'} | {r['venue'] or '-'} | {r['field'] or '-'} | "
                f"cited {r['cited_by'] or '-'} | {r['pages']} pages | file: {r['path']}\n\n{(r['abstract'] or '')[:1500]}\n\n"
                + "\n".join(f"- [{m['mech_id']}] {m['name']} ({m['kind']})" for m in mechs))
    finally:
        conn.close()


@server.tool()
def library_status() -> str:
    """Papers, mechanisms, embeddings and the acquisition queue at a glance."""
    c = store.connect(readonly=True)
    try:
        papers = dict(c.execute("SELECT status, count(*) FROM papers GROUP BY status").fetchall())
        kinds = dict(c.execute("SELECT kind, count(*) FROM mechanisms GROUP BY kind").fetchall())
        q = dict(c.execute("SELECT status, count(*) FROM acquisitions GROUP BY status").fetchall())
        d = diversity.library_diversity(c)
        return (f"Papers: {papers}\nMechanisms: {kinds}\nQueue: {q}\nInbox (drop PDFs here): {config.INBOX}\n"
                f"Library diversity: score {d['score']} (0-1), {d['effective_subfields']} effective subfields, "
                f"largest subfield share {d['largest_subfield_share']}; subfields {d['subfields']}")
    finally:
        c.close()


@server.tool()
def library_queue(status: str = "suggested", limit: int = 12) -> str:
    """Papers worth reading in full (status: suggested | needs_user | approved | downloaded | rejected).
    'suggested' comes in two labelled lanes: near (your co-citations and interests) and exploration
    (structurally matching your mechanisms but from fields you do not have), with diversity scores."""
    limit = max(1, min(limit, 40))
    if status == "suggested":
        c = store.connect(readonly=True)
        try:
            q = diversity.diverse_queue(c, limit=limit)
        finally:
            c.close()
        d, b, lib = q["diversity"], q.get("baseline_near_only_diversity", {}), q["library_diversity"]
        head = (f"Exploration share {q['explore_share']} (EXPERIMENT_MODE={q['experiment_mode']}). "
                f"List diversity {d.get('score')} vs near-only {b.get('score')}; "
                f"{d.get('effective_subfields')} effective subfields, "
                f"{d.get('outside_your_subfields')} outside your subfields. "
                f"Library diversity {lib['score']}.")
        body = "\n".join(f"- [{r['lane']}] {r['acq_id']} | {r['title'][:100]} ({r['year']}, cited {r['cited_by']}, "
                         f"{r['access']}; {r['subfield'] or 'subfield ?'})\n    {r['picked_by']}" for r in q["items"])
        return head + "\n" + (body or "Nothing suggested.")
    rows = acquire.queue(status=status, limit=limit)
    return "\n".join(f"- {r['acq_id']} | {r['title'][:100]} ({r['year']}, cited {r['cited_by']}, {r['access']}) "
                     f"score {r['score']} - {r['reason']}" + (f"\n    note: {r['note']}" if r.get("note") else "")
                     for r in rows) or f"Nothing with status '{status}'."


class _Approve(BaseModel):
    approve: bool = Field(description="Download / request these papers")


@server.tool()
async def library_get_papers(acq_ids: list[str], ctx: Context) -> str:
    """Ask the user to approve getting these papers. Open-access PDFs are downloaded and ingested
    only after the user confirms in the dialog; closed-access ones become 'needs_user' requests
    with the link to download manually into the inbox."""
    conn = store.connect()
    rows = [conn.execute("SELECT * FROM acquisitions WHERE acq_id=?", (a,)).fetchone() for a in acq_ids[:10]]
    rows = [r for r in rows if r]
    if not rows:
        return "None of these ids are in the queue (see library_queue)."
    listing = "\n".join(f"- {r['title'][:110]} ({r['year']}) - "
                        + (f"open PDF from {r['oa_pdf_url'].split('/')[2]}" if r["oa_pdf_url"] else "not openly available: you download it")
                        for r in rows)
    try:
        res = await ctx.elicit(f"Get these papers for the research library?\n{listing}", _Approve)
    except Exception:
        return ("This client cannot show an approval dialog, so nothing was downloaded. Ask the user to run:\n"
                f"python -m library approve {' '.join(r['acq_id'] for r in rows)}  then  python -m library fetch")
    if getattr(res, "action", "") != "accept" or not getattr(res.data, "approve", False):
        acquire.decide(conn, [r["acq_id"] for r in rows], approve=False, note="declined in dialog")
        return "The user declined; nothing was downloaded."
    decided = acquire.decide(conn, [r["acq_id"] for r in rows], approve=True)
    fetched = acquire.fetch_approved(conn)
    # stdio transport: never print to stdout (it is the protocol channel)
    stats = ingest.run(log=lambda s: None) if any(f["status"] == "downloaded" for f in fetched) else {}
    acquire.mark_ingested(conn)
    need = [d for d in decided if d["status"] == "needs_user"] + [f for f in fetched if f["status"] == "needs_user"]
    return ("Downloaded: " + ", ".join(f"{f['title'][:60]} ({f['mb']} MB)" for f in fetched if f["status"] == "downloaded")
            + (f"\nIngested: {stats}" if stats else "")
            + ("\nNeeds you (save the PDF into the inbox):\n" + "\n".join(f"- {d['title'][:80]}: {d['note']}" for d in need)
               if need else ""))


@server.tool()
def library_ingest(source: Optional[str] = None, mechanisms: bool = True) -> str:
    """Ingest new PDFs from the inbox, LIBRARY_SOURCES, or an extra folder/file path (read-only),
    and extract mechanism cards (LLM). Resumable."""
    from pathlib import Path

    stats = ingest.run([Path(source)] if source else None, mechanisms=mechanisms, log=lambda s: None)
    return f"{stats}"


@server.resource("library://overview", name="overview", description="The research library at a glance",
                 mime_type="text/markdown")
def overview() -> str:
    c = store.connect(readonly=True)
    try:
        lines = ["# Research library"]
        for p in c.execute("SELECT paper_id, title, year, field FROM papers ORDER BY year DESC"):
            ms = c.execute("SELECT name FROM mechanisms WHERE paper_id=?", (p["paper_id"],)).fetchall()
            lines.append(f"- **{p['title']}** ({p['year']}, {p['field'] or '-'}): " + "; ".join(m["name"] for m in ms[:6]))
        return "\n".join(lines)
    finally:
        c.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None
    server.run("stdio")


if __name__ == "__main__":
    main()
