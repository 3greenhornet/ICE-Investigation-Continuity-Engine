#!/usr/bin/env python3
"""scripts/st7_child.py — the ST7 chaos child (kill -9 mid-transaction).

Started by tests/stress/test_st3_st7_db_death.py. Opens a transaction,
takes the per-case advisory lock, inserts an 'executing' action, prints
IN_FLIGHT, then sleeps — the parent SIGKILLs it before COMMIT. On
recovery the uncommitted row must be gone (Postgres rollback on
disconnected backend) and the event chain must still verify.

Usage: python scripts/st7_child.py <case_id>
"""
import asyncio
import os
import sys


async def main() -> None:
    import asyncpg

    case_id = sys.argv[1]
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        async with conn.transaction():
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                case_id,
            )
            await conn.execute(
                """
                INSERT INTO actions (
                    action_id, case_id, action_type, target, expected_outcome,
                    status, approval_class, created_at
                ) VALUES (
                    'act_st7_orphan', $1, 'RUN_TEST', 'st7-target',
                    'killed before commit', 'executing', 'READ_ONLY', NOW()
                )
                """,
                case_id,
            )
            print("IN_FLIGHT", flush=True)
            await asyncio.sleep(30)  # the parent kills us here
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
