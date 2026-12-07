"""scripts/backfill_outcome_ledger.py — copy data/outcome_ledger.jsonl into Postgres.

One-time (and safe to re-run) after migration 028: Postgres became the
outcome ledger's system of record, but the history stayed in the JSONL
file. Idempotent; never modifies the file. Usage (from ice/):

    DATABASE_URL=postgresql://... python scripts/backfill_outcome_ledger.py [--path FILE]
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def _main(path, keep_orphans=False):
    from db.connection import close_db, init_db
    from case_engine.outcome_ledger import backfill_jsonl_to_pg

    await init_db()
    try:
        print(json.dumps(await backfill_jsonl_to_pg(Path(path) if path else None, keep_orphans=keep_orphans), indent=2))
    finally:
        await close_db()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--path", default=None, help="JSONL ledger (default: ICE_OUTCOME_LEDGER or data/outcome_ledger.jsonl)")
    ap.add_argument("--keep-orphans", action="store_true",
                    help="also store lines whose case no longer exists (case_id NULL, "
                         "metadata.orphan_case_id); skipped by default")
    args = ap.parse_args()
    asyncio.run(_main(args.path, args.keep_orphans))
