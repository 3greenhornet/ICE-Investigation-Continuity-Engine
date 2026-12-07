#!/usr/bin/env python3
"""scripts/verify_event_chains.py — tamper-evidence check for case events.

PR-5 (§2.3-4): every event row carries sha256(prev_hash || case_id ||
type || seq || payload). This walks one case's chain (or every case's)
and reports validity, the first broken link, and the size of any
unhashed prefix (rows predating migration 029).

Usage:
    python scripts/verify_event_chains.py [case_id ...]     # all cases when none given
Exit code: 0 when every requested chain is valid, 1 otherwise.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ice"))


async def main(argv: list[str]) -> int:
    from case_engine.retention import verify_event_chain
    from db.connection import close_db, get_pool

    pool = await get_pool()
    if pool is None:
        print("no DB pool — set DATABASE_URL")
        return 1
    if argv:
        case_ids = argv
    else:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT DISTINCT case_id FROM case_events ORDER BY case_id"
            )
        case_ids = [r["case_id"] for r in rows]

    failures = 0
    for cid in case_ids:
        result = await verify_event_chain(cid)
        if result.get("error"):
            print(f"{cid}: ERROR {result['error']}")
            failures += 1
            continue
        status = "VALID" if result["valid"] else f"BROKEN at seq {result['first_broken_seq']}"
        extra = (
            f" (+{result['unhashed_prefix_rows']} unhashed prefix rows)"
            if result.get("unhashed_prefix_rows") else ""
        )
        print(f"{cid}: {status} — {result['events']} events, "
              f"{result['hashed_events']} hashed{extra}")
        if not result["valid"]:
            failures += 1
    await close_db()
    print(f"\n{len(case_ids) - failures}/{len(case_ids)} chains valid")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
