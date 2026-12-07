"""The dashboard's Activity page reads the autopilot's live state and can pause/resume it."""
import pytest

pytestmark = pytest.mark.unit


def test_pause_and_resume_are_reported_in_status(monkeypatch, tmp_path):
    import case_engine.autopilot as ap

    monkeypatch.setenv("ICE_AUTOPILOT_STATE", str(tmp_path / "autopilot.json"))
    monkeypatch.setitem(ap._LIVE, "paused", False)
    assert ap.set_paused(True)["paused"] is True
    assert ap.status()["live"]["paused"] is True
    assert ap.set_paused(False)["paused"] is False
    assert ap.live()["running"] is None


def test_live_is_a_copy():
    import case_engine.autopilot as ap

    snap = ap.live()
    snap["paused"] = "tampered"
    assert ap.live()["paused"] != "tampered"


def test_torch_thread_cap_respects_zero(monkeypatch):
    from engine import memory

    monkeypatch.setenv("ICE_TORCH_THREADS", "0")
    memory._cap_torch_threads()  # must not import or touch torch


def test_run_trace_scoped_and_never_raises():
    from case_engine import run_trace

    run_trace.note("outside a run")  # no-op, no error
    tr, tok = run_trace.begin("t")
    run_trace.note("one", kind="tool", ms=3, obj=object())  # non-scalar data dropped
    run_trace.end(tok, tr)
    run_trace.note("after")  # no longer recorded
    assert [s["text"] for s in tr["steps"]] == ["one"] and tr["done"] and "obj" not in tr["steps"][0]["data"]


def test_repointel_mechanisms_are_traced_only_inside_a_run():
    from case_engine import run_trace

    class Fake:
        def search_code(self, query, repo_id=None, limit=5):
            return [1, 2]

    run_trace.instrument_repointel(Fake)
    assert Fake().search_code("x") == [1, 2]
    tr, tok = run_trace.begin("t")
    Fake().search_code(query="cache eviction")
    run_trace.end(tok, tr)
    assert tr["steps"][0]["text"] == "RepoIntel: searched the code for “cache eviction” → 2 results"


def test_events_text_is_plain_language():
    from case_engine.autopilot import _events_text

    assert _events_text({"evidence_ingested": 3, "claim_extracted": 1, "x": 9}, 1) == \
        "3 pieces of evidence, 1 claim, goal maturity +1"
