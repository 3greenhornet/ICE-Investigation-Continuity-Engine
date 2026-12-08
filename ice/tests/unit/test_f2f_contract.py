"""Integration tests — Phase 4: the friend-to-friend contract.

Tested against a LIVE RepoIntel service (started from the sibling
clone) when REPOINTEL_URL is set; every test also passes OFFLINE by
exercising the contract pieces directly (the ledger is a pure SQLite
module; the ranking is a pure function). This file pins BOTH sides:

RepoIntel side (sibling repo, f2f branch):
  - the versioned event ledger: record -> cursor read -> paging -> head;
  - goal-weighted ranking: goal-relevant findings outrank irrelevant
    critical ones; provenance carried; degraded mode honest.

ICE side (this repo):
  - client.get_events_since / get_ranked_findings degrade honestly
    (unavailable: True, never fabricated) when no service is reachable;
  - the routes exist and delegate.
"""

import os
import tempfile
from pathlib import Path

import pytest

_REPOINTEL_SRC = (
    Path(os.getenv("REPOINTEL_DIR", str(Path(__file__).resolve().parents[4] / "repointel-ai-2")))
    / "backend"
)
if not _REPOINTEL_SRC.exists():
    _REPOINTEL_SRC = Path(__file__).resolve().parents[4] / "repointel-ai-2" / "backend"
_LIVE = bool(os.getenv("REPOINTEL_URL"))


# ---------------------------------------------------------------------------
# RepoIntel side — the versioned ledger (offline, direct module test)
# ---------------------------------------------------------------------------

def _load_sibling_module(rel: str, name: str):
    """Load a module from the sibling RepoIntel clone BY PATH.

    Importing its `app` package would shadow ICE's own `app` in
    sys.modules (the two projects share the top-level package name);
    spec_from_file_location keeps the namespaces disjoint.
    """
    import importlib.util
    file = _REPOINTEL_SRC / rel
    if not file.exists():
        pytest.skip(f"sibling clone missing: {file}")
    spec = importlib.util.spec_from_file_location(name, file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_sibling(code: str) -> dict:
    """Run a snippet inside the sibling RepoIntel clone (fresh interpreter).

    The two projects share the top-level package name `app`; the only
    clean isolation is a subprocess with RepoIntel's backend first on
    sys.path. Returns the JSON the snippet prints, or raises with the
    subprocess's stderr.
    """
    import json as _json
    import subprocess
    import sys as _sys

    if not _REPOINTEL_SRC.exists():
        pytest.skip(f"sibling clone missing: {_REPOINTEL_SRC}")
    # cwd inside the sibling: `python -c` puts the CWD first on
    # sys.path, so ICE's own `app` package must not be visible.
    proc = subprocess.run(
        [_sys.executable, "-c", code],
        capture_output=True, text=True, timeout=120,
        cwd=str(_REPOINTEL_SRC),
        env={**os.environ, "PYTHONPATH": str(_REPOINTEL_SRC)},
    )
    if proc.returncode != 0:
        raise AssertionError(f"sibling subprocess failed: {proc.stderr[-800:]}")
    return _json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.mark.unit
def test_event_ledger_record_read_paging():
    out = _run_sibling("""
import json, tempfile
from pathlib import Path
from app.core.bridge.event_ledger import close_connections, latest_seq, read_events, record_event

with tempfile.TemporaryDirectory() as td:
    db = Path(td) / "f2f.db"
    s1 = record_event(db, "IndexCompleted", repo_id="r1", details={"files_count": 10})
    s2 = record_event(db, "FindingDetected", repo_id="r1", file_path="a.py",
                      finding_id="f1", severity="CRITICAL", details={"message": "sql injection"})
    s3 = record_event(db, "RepositoryFilesChanged", repo_id="r2")
    assert s1 == 1 and s2 == 2 and s3 == 3
    assert latest_seq(db) == 3
    assert latest_seq(db, repo_id="r1") == 2
    assert latest_seq(db, repo_id="nope") == 0
    page1 = read_events(db, repo_id="r1", since=0, limit=1)
    assert page1["count"] == 1 and page1["events"][0]["seq"] == 1
    assert page1["has_more"] is True and page1["next_cursor"] == 1
    page2 = read_events(db, repo_id="r1", since=1, limit=10)
    assert page2["count"] == 1
    assert page2["events"][0]["event_type"] == "FindingDetected"
    assert page2["events"][0]["severity"] == "CRITICAL"
    assert page2["events"][0]["details"]["message"] == "sql injection"
    assert page2["has_more"] is False and page2["next_cursor"] == 2
    assert page2["feed_version"] == "v1"
    assert all(e["repo_id"] == "r1" for e in page2["events"])
    close_connections()
print(json.dumps({"ok": True}))
""")
    assert out == {"ok": True}


@pytest.mark.unit
def test_goal_ranked_findings_relevance_outranks_severity():
    out = _run_sibling("""
import json
from app.core.bridge.goal_ranked_findings import rank_findings_by_goals

goals = [{"goal_id": "g1", "kind": "quality_objective",
          "statement": "harden the sql injection defences in the payment api",
          "status": "active"}]
findings = [
    {"id": "f-crit-irrelevant", "severity": "critical",
     "message": "dead code in utils", "file_path": "src/utils/misc.py",
     "finding_type": "bug", "rule_id": "vulture"},
    {"id": "f-minor-relevant", "severity": "minor",
     "message": "raw sql string concatenation in payment api handler",
     "file_path": "src/api/payment.py", "finding_type": "security",
     "rule_id": "sql-string-concat"},
]
ranked = rank_findings_by_goals(findings, goals)
top = ranked[0]
assert top["id"] == "f-minor-relevant", ranked
assert top["matched_goal"]["goal_id"] == "g1"
assert top["goal_relevance"] > 0
assert ranked[1]["id"] == "f-crit-irrelevant"
assert ranked[1]["matched_goal"] is None or ranked[1]["goal_relevance"] == 0.0
no_goal = rank_findings_by_goals(findings, [])
assert no_goal[0]["id"] == "f-crit-irrelevant"
print(json.dumps({"ok": True}))
""")
    assert out == {"ok": True}


# ---------------------------------------------------------------------------
# ICE side — honest degradation + routes
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_client_feed_degrades_honestly():
    from case_engine.repointel_client import RepoIntelClient

    client = RepoIntelClient()
    feed = client.get_events_since(repo_id="r1", since=0)
    if not _LIVE:
        assert feed.get("unavailable") is True
        assert feed["events"] == []
    else:
        assert "next_cursor" in feed

    ranked = client.get_ranked_findings("r1", case_id="case_x")
    if not _LIVE:
        assert ranked.get("unavailable") is True
        assert ranked["findings"] == []
    else:
        assert "ranked_by" in ranked


@pytest.mark.unit
def test_f2f_routes_registered():
    import os as _os
    _os.environ.setdefault("ICE_AUTOPILOT", "0")
    from fastapi.testclient import TestClient
    from app.main import app

    paths = set(app.openapi().get("paths", {}).keys())
    assert "/api/v1/repointel/events/feed" in paths
    assert "/api/v1/repointel/findings/ranked" in paths

    client = TestClient(app)
    r = client.get("/api/v1/repointel/events/feed", params={"repo_id": "r1", "since": 0})
    assert r.status_code == 200
    body = r.json()
    if not _LIVE:
        assert body.get("unavailable") is True
    r2 = client.get("/api/v1/repointel/findings/ranked", params={"repo_id": "r1"})
    assert r2.status_code == 200
    if not _LIVE:
        assert r2.json().get("unavailable") is True
