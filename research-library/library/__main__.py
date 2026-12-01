"""CLI: python -m library <command>

  ingest [--source DIR ...] [--no-mechanisms]   ingest PDFs from LIBRARY_SOURCES, the inbox and --source
  status                                         papers, mechanisms, queue
  search "query" [--chunks]                      local-first search
  queue [--status suggested|approved|needs_user|...] [--share 0.6] [--json]
                                                 'suggested' = near + exploration lanes, labelled
  diversify [--no-refresh]                       backfill subfields (OpenAlex metadata), rescore, show diversity
  approve ID [ID ...] | reject ID [ID ...]       record your decision
  fetch                                          download APPROVED open-access PDFs, then ingest them
  embed                                          compute chunk embeddings (optional, slow on CPU)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="library")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("--source", action="append", default=[])
    p.add_argument("--no-mechanisms", action="store_true")
    sub.add_parser("status")
    p = sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("--chunks", action="store_true")
    p.add_argument("--limit", type=int, default=6)
    p = sub.add_parser("queue")
    p.add_argument("--status", default="suggested")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--share", type=float, default=None, help="exploration share (default: LIBRARY_EXPLORE_SHARE dial)")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("diversify")
    p.add_argument("--no-refresh", action="store_true", help="skip the OpenAlex metadata backfill")
    for name in ("approve", "reject"):
        p = sub.add_parser(name)
        p.add_argument("ids", nargs="+")
        p.add_argument("--note", default="")
    sub.add_parser("fetch")
    sub.add_parser("embed")
    a = ap.parse_args(argv)

    from library import acquire, ingest, search, store

    if a.cmd == "ingest":
        print(json.dumps(ingest.run([Path(s) for s in a.source], mechanisms=not a.no_mechanisms), indent=1))
    elif a.cmd == "status":
        c = store.connect()
        print(json.dumps({
            "papers": dict(c.execute("SELECT status, count(*) FROM papers GROUP BY status").fetchall()),
            "chunks": c.execute("SELECT count(*) FROM chunks").fetchone()[0],
            "embedded": c.execute("SELECT count(*) FROM embeddings").fetchone()[0],
            "mechanisms": dict(c.execute("SELECT kind, count(*) FROM mechanisms GROUP BY kind").fetchall()),
            "queue": dict(c.execute("SELECT status, count(*) FROM acquisitions GROUP BY status").fetchall()),
        }, indent=1))
    elif a.cmd == "search":
        res = search.chunks(a.query, a.limit) if a.chunks else search.mechanisms(a.query, a.limit)
        for r in res:
            if a.chunks:
                print(f"\n## {r['title']} ({r['year']}) - {r['section']} p.{r['pages']}\n{r['text'][:600]}")
            else:
                print(f"\n## {r['name']} [{r['kind']}] - {r['paper']['title']} ({r['paper']['year']}) p.{r['pages']}")
                print(f"{r['summary']}\nTransfers: {r['transferable']}")
                for f in r["formulas"][:3]:
                    print(f"  $ {f['latex']}  -- {f['meaning']} (p.{f['page']}{'' if f['verbatim'] else ', reconstructed'})")
    elif a.cmd == "queue" and a.status == "suggested":
        from library import diversity

        q = diversity.diverse_queue(store.connect(readonly=True), limit=a.limit, share=a.share)
        if a.json:
            print(json.dumps(q, indent=1, default=str))
        else:
            print(json.dumps({k: q[k] for k in ("experiment_mode", "explore_share", "diversity",
                                                "baseline_near_only_diversity", "lane_feedback")}, indent=1))
            for r in q["items"]:
                print(f"[{r['lane']:4}] {r['acq_id']}  {r['title'][:90]} ({r['year']}, {r['subfield'] or 'subfield ?'})"
                      f"\n        {r['picked_by']}")
    elif a.cmd == "diversify":
        from library import diversity

        c = store.connect()
        filled = 0 if a.no_refresh else acquire.backfill_metadata(c)
        n = acquire.rescore(c)
        print(json.dumps({"metadata_backfilled": filled, "rescored": n,
                          "library_diversity": diversity.library_diversity(c)}, indent=1))
    elif a.cmd == "queue":
        for r in acquire.queue(status=a.status, limit=a.limit):
            print(f"[{r['score']}] {r['acq_id']}  {r['title'][:90]} ({r['year']}, cited {r['cited_by']}, "
                  f"{r['access']}) - {r['reason']}")
    elif a.cmd in ("approve", "reject"):
        print(json.dumps(acquire.decide(store.connect(), a.ids, a.cmd == "approve", a.note), indent=1))
    elif a.cmd == "fetch":
        c = store.connect()
        print(json.dumps(acquire.fetch_approved(c), indent=1))
        print(json.dumps(ingest.run(), indent=1))
        print("marked ingested:", acquire.mark_ingested(store.connect()))
    elif a.cmd == "embed":
        from library.embed import embed_pending

        print("embedded:", embed_pending(store.connect()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
