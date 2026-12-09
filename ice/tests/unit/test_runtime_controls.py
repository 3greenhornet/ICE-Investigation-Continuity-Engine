"""Unit tests for ICE live runtime controls and persistence."""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import controls as controls_route
from case_engine import experimental
from case_engine.runtime_controls import load_saved_controls


def _make_client() -> TestClient:
    app = FastAPI()
    app.include_router(controls_route.router, prefix="/api/v1")
    return TestClient(app)


def test_controls_roundtrip_and_persistence(tmp_path, monkeypatch):
    ctl_file = tmp_path / "runtime_controls.json"
    monkeypatch.setenv("ICE_RUNTIME_CONTROLS_FILE", str(ctl_file))
    monkeypatch.delenv("ICE_EXPERIMENTAL", raising=False)
    monkeypatch.delenv("ICE_TEMPORAL_RESOLUTION", raising=False)
    monkeypatch.delenv("ICE_OBSERVER_SEVERITY_FLOOR", raising=False)

    with patch("case_engine.runtime_controls.set_param", new_callable=AsyncMock), \
         patch("case_engine.runtime_controls.get_param", side_effect=RuntimeError("no db")):
        client = _make_client()
        r0 = client.get("/api/v1/controls")
        assert r0.status_code == 200
        body0 = r0.json()
        assert len(body0["experimental"]) == len(experimental.FEATURES)
        assert len(body0["phase_toggles"]) >= 8

        r1 = client.post(
            "/api/v1/controls",
            json={
                "experimental": {"autopilot.adjudicate": True, "drives.interest_boost": True},
                "phase_toggles": {"ICE_TEMPORAL_RESOLUTION": True},
                "autonomy_level": 2,
                "params": {"observer_severity_floor": 0.25},
            },
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["autonomy_level"] == 2
        assert experimental.enabled("autopilot.adjudicate") is True
        assert experimental.enabled("drives.interest_boost") is True
        assert os.environ["ICE_TEMPORAL_RESOLUTION"] == "1"
        assert ctl_file.exists()

        # Simulate fresh process restart: clear env vars and reload from file
        monkeypatch.delenv("ICE_EXPERIMENTAL", raising=False)
        monkeypatch.delenv("ICE_TEMPORAL_RESOLUTION", raising=False)
        monkeypatch.delenv("ICE_OBSERVER_SEVERITY_FLOOR", raising=False)

        import asyncio
        asyncio.run(load_saved_controls())

        assert experimental.enabled("autopilot.adjudicate") is True
        assert os.environ["ICE_TEMPORAL_RESOLUTION"] == "1"
        assert os.environ["ICE_OBSERVER_SEVERITY_FLOOR"] == "0.25"


def test_controls_note_saves_note_and_goal():
    client = _make_client()
    with patch("case_engine.collaboration.record_agent_note", new_callable=AsyncMock) as mock_note:
        mock_note.return_value = {"id": "n1", "kind": "observation"}
        r = client.post(
            "/api/v1/controls/note",
            json={"case_id": "case_842deb1aa91d", "kind": "observation", "text": "Check audio latency"},
        )
        assert r.status_code == 200
        assert r.json()["saved_as"] == "note"
        mock_note.assert_awaited_once()

    with patch("case_engine.goals.create_goal", new_callable=AsyncMock) as mock_goal:
        mock_goal.return_value = {"goal_id": "g1", "statement": "Reduce audio latency"}
        r = client.post(
            "/api/v1/controls/note",
            json={"case_id": "case_842deb1aa91d", "kind": "goal", "text": "Reduce audio latency", "priority": 4},
        )
        assert r.status_code == 200
        assert r.json()["saved_as"] == "goal"
        mock_goal.assert_awaited_once()
