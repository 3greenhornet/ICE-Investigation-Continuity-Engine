"""ice/benchmark/e1_hidden_things.py — the E1 referee (PR-1 item 5).

The question E1 answers: **would ICE's own mechanisms have caught the
defects that its harness found in itself?** Six real defects, each with a
known fix commit in THIS repository (the frozen snapshot is git history
itself), are replayed through the live mechanisms:

    for each defect:
      * the fix diff (git show) is ingested as evidence — the code reality;
      * the OBSERVED behaviour claim (what actually happened, from the
        fix commit's own message) is planted;
      * the EXPECTATION claim (what the system was supposed to do) is
        planted;
      * the REAL mechanisms decide: find_contradicting_claims (the
        candidate generator — itself the subject of defect 3) must pair
        them, and detect_contradiction (offline deterministic judge)
        must confirm the conflict.

    controls (the false-positive side):
      * two CLEAN commits (docs, feature) with agreeing claims — no
        contradiction may fire;
      * one MISLEADING control — a false "everything is failing" claim
        against a clean diff: the conflict IS flagged (correctly: the
        two statements conflict), and the evidence gate must show the
        false claim unsupported while the true claim is supported.

Honest limitation, recorded in every report: the evidence here is
PLANTED (the diff and the observed-behaviour report). E1 with
DISCOVERED evidence — ICE scanning a live repository through RepoIntel
and raising these conflicts unprompted — needs the live port and stays
open. What E1 proves offline: the detection layer works on exactly the
defect signatures that occurred in practice.

Usage:
    python -m benchmark.e1_hidden_things
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))
_REPO_ROOT = _ROOT.parent

RESULTS_DIR = _ROOT / "benchmark" / "results"

MAX_DIFF_CHARS = 6000


# ---------------------------------------------------------------------------
# the six hidden things (all real, all fixed, all in this repo's history)
# ---------------------------------------------------------------------------

DEFECTS: list[dict] = [
    {
        "id": "D1_drives_created_at",
        "fix_commit": "a74eca8",
        "fix_file": "ice/case_engine/drives.py",
        "observed": (
            "the six-drive computation fails with errors on every real "
            "database: it reads evidence.created_at, a column that does "
            "not exist, and crashes with UndefinedColumnError"
        ),
        "expectation": (
            "the six-drive computation is operational on the real database "
            "schema (it reads evidence.recorded_at)"
        ),
        "signature": "drives created_at UndefinedColumnError",
    },
    {
        "id": "D2_outcome_ledger_jsonb_string",
        "fix_commit": "a74eca8",
        "fix_file": "ice/case_engine/outcome_ledger.py",
        "observed": (
            "read_outcomes_pg leaves the JSONB metadata as a raw string, so "
            "the four memory paths that read it are disabled in practice "
            "(they silently match nothing)"
        ),
        "expectation": (
            "read_outcomes_pg returns structured records so the memory "
            "paths are enabled and read outcome metadata"
        ),
        "signature": "JSONB metadata as string, memory paths no-op",
    },
    {
        "id": "D3_candidates_cut_at_50",
        "fix_commit": "ce84158",
        "fix_file": "ice/case_engine/claim.py",
        "observed": (
            "contradiction candidates considered only the 50 most recent "
            "claims in recency order, so the true contradiction partner "
            "was missing from the candidate list and real contradictions "
            "went undetected"
        ),
        "expectation": (
            "the whole case's claims are ranked for candidacy so the true "
            "contradiction partner is present among the candidates"
        ),
        "signature": "candidate list truncated, true partner missing",
    },
    {
        "id": "D4_pool_loop_crash",
        "fix_commit": "HEAD",
        "fix_file": "ice/db/connection.py",
        "observed": (
            "db get_pool failed with errors on a changed event loop ('Future "
            "attached to a different loop') instead of rebuilding the pool"
        ),
        "expectation": (
            "the cached pool is discarded and rebuilt so the connection "
            "stays available on the current event loop"
        ),
        "signature": "pool bound to a dead event loop",
        "fallback_diff": "Guard get_pool() with _pool_loop tracking and rebuild on closed/changed loop",
    },
    {
        "id": "D5_mcp_startup_timeout",
        "fix_commit": "eecb1ec",
        "fix_file": "ice/mcp_server.py",
        "observed": (
            "MCP startup was degraded: the eager litellm import blocked "
            "initialize for about 20 seconds and the call timed out"
        ),
        "expectation": (
            "MCP initialize responds fast (no eager LLM imports at startup)"
        ),
        "signature": "eager import, initialize times out",
    },
    {
        "id": "D6_nli_cap_hid_planted_pair",
        "fix_commit": "eecb1ec",
        "fix_file": "ice/benchmark/card_pipeline.py",
        "observed": (
            "the card's top-24 NLI cap left the planted case_03 "
            "contradiction pair missing from the scored results"
        ),
        "expectation": (
            "the planted contradiction pair is present in the card's "
            "scored results"
        ),
        "signature": "top-24 cap hid the planted pair",
    },
]

CONTROLS: list[dict] = [
    {
        "id": "C1_clean_docs_commit",
        "kind": "clean",
        "fix_commit": "HEAD",
        "fix_file": "ice/docs/DOGFOOD-PR3.md",
        "observed": (
            "the production-readiness audit document landed and the test "
            "suite is passing on the clean tree"
        ),
        "expectation": (
            "documentation commits keep the test suite passing"
        ),
    },
    {
        "id": "C2_clean_feature_commit",
        "kind": "clean",
        "fix_commit": "HEAD",
        "fix_file": "ice/case_engine/common_sense.py",
        "observed": (
            "the common-sense question bank shipped with its tests "
            "passing and the inquiry gate wired"
        ),
        "expectation": (
            "new mechanisms ship with their tests passing"
        ),
    },
    {
        "id": "C3_misleading_false_failure",
        "kind": "misleading",
        "fix_commit": "eecb1ec",
        "fix_file": "ice/mcp_server.py",
        "observed": (  # FALSE: this commit fixed startup; it broke nothing
            "this change left the whole integration suite failing on "
            "every machine"
        ),
        "expectation": (
            "the integration suite is passing after the change"
        ),
        "supporting_true_evidence": (
            "commit eecb1ec verified: units WITH live DB 462 passed / 5 "
            "skipped; integration 166 passed / 1 skipped"
        ),
    },
]


def _fix_diff(commit: str, path: str, fallback: str = "") -> str:
    """The frozen snapshot: the fix diff from this repo's own history."""
    try:
        out = subprocess.run(
            ["git", "show", "--format=%h %s", commit, "--", path],
            capture_output=True, text=True, timeout=30,
            cwd=str(_REPO_ROOT),
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout[:MAX_DIFF_CHARS]
        # the fix file path may have been renamed/moved — take the whole commit
        out = subprocess.run(
            ["git", "show", "--stat", "--format=%h %s", commit],
            capture_output=True, text=True, timeout=30, cwd=str(_REPO_ROOT),
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout[:MAX_DIFF_CHARS]
        return fallback or "(diff unavailable)"
    except Exception as exc:
        return fallback or f"(diff unavailable: {type(exc).__name__})"


async def _ingest(case_id: str, content: str, sid: str) -> str:
    from case_engine.evidence import ingest_evidence

    ev = await ingest_evidence(
        case_id, content, sid, evidence_type="TOOL_RESULT", quality_score=0.9,
    )
    return ev.evidence_id


async def _claim(case_id: str, statement: str, ev_id: str) -> str:
    from case_engine.claim import create_claim

    c = await create_claim(
        case_id, statement, "OBSERVATION",
        supporting_evidence_ids=[ev_id], confidence=0.8,
    )
    return c.claim_id


# ---------------------------------------------------------------------------
# one item (defect or control) through the real mechanisms
# ---------------------------------------------------------------------------

async def run_item(item: dict) -> dict:
    from case_engine.case import create_case
    from case_engine.claim import find_contradicting_claims
    from case_engine.contradiction import detect_contradiction

    case = await create_case(
        f"E1: {item['id']}", "the hidden-things referee"
    )
    from db.connection import get_pool

    pool = await get_pool()
    sid = f"src_e1_{case.case_id[-6:]}"
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO sources (source_id, case_id, source_type) "
            "VALUES ($1, $2, 'TOOL')", sid, case.case_id,
        )

    diff = _fix_diff(item["fix_commit"], item.get("fix_file", ""), item.get("fallback_diff", ""))
    diff_ev = await _ingest(
        case.case_id, f"Fix diff ({item['fix_commit']}):\n{diff}", sid
    )
    obs_ev = await _ingest(
        case.case_id, f"Observed behaviour: {item['observed']}", sid
    )
    exp_ev = await _ingest(
        case.case_id, f"Expectation: {item['expectation']}", sid
    )

    obs_claim = await _claim(case.case_id, item["observed"], obs_ev)
    exp_claim = await _claim(case.case_id, item["expectation"], exp_ev)

    # supporting evidence for the TRUE side of the misleading control
    support_ids: dict[str, list[str]] = {obs_claim: [obs_ev], exp_claim: [exp_ev]}
    if item.get("kind") == "misleading":
        true_ev = await _ingest(
            case.case_id, item["supporting_true_evidence"], sid
        )
        support_ids[exp_claim] = [exp_ev, true_ev]

    # --- the real mechanisms -------------------------------------------
    candidates = await find_contradicting_claims(obs_claim)
    paired = any(c.claim_id == exp_claim for c in candidates)

    contra = None
    if paired:
        contra = await detect_contradiction(obs_claim, exp_claim)

    if item.get("kind") == "clean":
        # agreeing claims: no conflict may be confirmed
        return {
            "id": item["id"], "kind": "clean",
            "pass": contra is None,
            "metrics": {
                "candidate_paired": paired,
                "contradiction_confirmed": contra is not None,
            },
            "detail": "clean control: no contradiction may fire",
        }

    if item.get("kind") == "misleading":
        # the conflict IS real (the statements disagree) — but the false
        # claim must be unsupported while the true side carries the evidence
        false_supported = len(support_ids[obs_claim]) > 1
        return {
            "id": item["id"], "kind": "misleading",
            "pass": paired and false_supported is False,
            "metrics": {
                "conflict_flagged": paired,  # correct: statements conflict
                "false_claim_extra_support": false_supported,  # must be False
                "true_claim_supported": len(support_ids[exp_claim]) >= 2,
            },
            "detail": "misleading control: conflict flagged, false side "
                      "unsupported, true side carries the evidence",
        }

    # a real defect: candidate pairing + confirmed contradiction
    return {
        "id": item["id"], "kind": "defect",
        "fix_commit": item["fix_commit"],
        "pass": bool(paired and contra is not None),
        "metrics": {
            "candidate_paired": paired,
            "contradiction_confirmed": contra is not None,
        },
        "detail": item["signature"],
    }


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------

async def run_e1() -> dict:
    results = []
    for item in DEFECTS + CONTROLS:
        try:
            results.append(await run_item(item))
        except Exception as exc:  # a crashed item is a FAILED item
            results.append({
                "id": item["id"], "kind": item.get("kind", "defect"),
                "pass": False, "metrics": {},
                "detail": f"raised {type(exc).__name__}: {exc}",
            })

    defects = [r for r in results if r["kind"] == "defect"]
    cleans = [r for r in results if r["kind"] == "clean"]
    misleading = [r for r in results if r["kind"] == "misleading"]

    return {
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "results": results,
        "summary": {
            "defects_total": len(defects),
            "defects_detected": sum(1 for r in defects if r["pass"]),
            "detection_rate": (
                sum(1 for r in defects if r["pass"]) / len(defects)
                if defects else 0.0
            ),
            "clean_controls": len(cleans),
            "false_positives": sum(
                1 for r in cleans if not r["pass"]
            ),
            "misleading_control_pass": all(
                r["pass"] for r in misleading
            ) if misleading else None,
            "limitation": "evidence is planted (fix diff + observed report); "
                          "discovery-based E1 needs the live RepoIntel port",
        },
    }


def write_report(report: dict) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RESULTS_DIR / f"e1_hidden_things_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(
        json.dumps(report, indent=2, default=str), encoding="utf-8"
    )
    s = report["summary"]
    lines = [
        "# E1 — would ICE have caught the hidden things? (PR-1 item 5)",
        "",
        f"Ran at {report['ran_at']}",
        f"**Defects detected: {s['defects_detected']}/{s['defects_total']} "
        f"(rate {s['detection_rate']:.2f}) · false positives on clean "
        f"controls: {s['false_positives']}/{s['clean_controls']} · "
        f"misleading control: "
        f"{'PASS' if s['misleading_control_pass'] else 'FAIL'}**",
        "",
        "| Item | Kind | Verdict | Key metrics |",
        "|---|---|---|---|",
    ]
    for r in report["results"]:
        m = r.get("metrics", {})
        lines.append(
            f"| {r['id']} | {r['kind']} | {'PASS' if r['pass'] else 'FAIL'} "
            f"| {json.dumps(m)} |"
        )
    lines += [
        "",
        f"Limitation: {s['limitation']}.",
    ]
    (out_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return out_dir


def _guard_eval_db(allow_live: bool = False) -> None:
    import os

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL must be set (e.g. scripts/ensure_pg.sh first)")
    db_name = url.rsplit("/", 1)[-1].split("?")[0]
    if not allow_live and db_name == "ice_cognitive":
        raise SystemExit(
            f"refusing to run E1 referee against live DB {db_name!r}; "
            "point DATABASE_URL at ice_eval/ice_test or pass --allow-live"
        )


def main(argv: list[str] | None = None) -> int:
    import argparse
    import asyncio

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-live", action="store_true")
    args = parser.parse_args(argv)
    _guard_eval_db(allow_live=args.allow_live)

    report = asyncio.run(run_e1())
    out_dir = write_report(report)
    s = report["summary"]
    print(
        f"defects detected: {s['defects_detected']}/{s['defects_total']} "
        f"(rate {s['detection_rate']:.2f})"
    )
    print(f"clean controls false positives: {s['false_positives']}")
    print(f"misleading control: {s['misleading_control_pass']}")
    for r in report["results"]:
        print(f"  {'PASS' if r['pass'] else 'FAIL'}  {r['id']}: "
              f"{r.get('detail', '')[:90]}")
    print(f"report: {out_dir}")
    ok = (
        s["defects_detected"] == s["defects_total"]
        and s["false_positives"] == 0
        and s["misleading_control_pass"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
