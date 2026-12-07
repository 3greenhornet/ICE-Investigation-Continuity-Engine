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
