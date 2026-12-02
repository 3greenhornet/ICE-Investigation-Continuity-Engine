"""Run the autopilot for N steps in the foreground and print what it chose and why.

    python scripts/autopilot_run.py --steps 15 [--cases case_a,case_b]

Same environment as the API (DATABASE_URL, ICE_ENV_FILES, REPOINTEL_DB, AUTONOMY_LEVEL).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--cases", default="")
    a = ap.parse_args()
    import envfiles

    envfiles.load_env_files()  # before case_engine reads its config, like the API
    from db.connection import close_db, init_db
    from case_engine.autopilot import step

    await init_db()
    cases = [c for c in a.cases.split(",") if c] or None
    try:
        for i in range(a.steps):
            out = await step(cases)
            if out["status"] != "ran":
                print(json.dumps(out), flush=True)
                break
            print(f"[{i + 1}] {out['title']}: {out['mechanism']}  because {out['why']}  -> "
                  f"reward {out['reward']}  llm {out['llm_calls']}  {out['seconds']}s  "
                  f"result {json.dumps(out['result'], default=str)[:220]}"
                  f"{'  ERROR ' + out['error'] if out['error'] else ''}", flush=True)
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(main())
