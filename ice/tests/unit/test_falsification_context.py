"""Falsification prompts v2 carry the case context and the sources that can really be searched."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_repo_case_context_names_repo_and_excludes_production_sources():
    from case_engine import falsification as fz

    case = SimpleNamespace(title="RepoIntel: dhriti-repo", objective="Make Dhriti usable", case_type="research")
    with patch("case_engine.case.get_case", new=AsyncMock(return_value=case)):
        ctx, sources = await fz._case_context("case_x")
    assert "dhriti-repo" in ctx and "Make Dhriti usable" in ctx
    assert "repository 'dhriti-repo'" in sources
    assert "No production monitoring" in sources


@pytest.mark.asyncio
async def test_case_lookup_failure_degrades_without_inventing():
    from case_engine import falsification as fz

    with patch("case_engine.case.get_case", new=AsyncMock(side_effect=RuntimeError("db down"))):
        ctx, sources = await fz._case_context("case_y")
    assert "case_y" in ctx and "not stated" in ctx
    assert "Nothing else is connected" in sources


@pytest.mark.asyncio
async def test_generation_prompt_v2_receives_context(monkeypatch):
    from case_engine import falsification as fz

    monkeypatch.setattr(fz, "ENABLE_FALSIFICATION_LOOP", True)
    seen = {}

    async def fake_llm(prompt, **kw):
        seen["prompt"], seen["version"] = prompt, kw.get("prompt_version")
        return {"candidates": [{"description": "a caller that skips the check", "source_type": "code"}]}

    case = SimpleNamespace(title="RepoIntel: dhriti-repo", objective="o", case_type="research")
    monkeypatch.setattr(fz, "get_hypothesis", AsyncMock(return_value=SimpleNamespace(statement="H", case_id="c")))
    monkeypatch.setattr(fz, "get_current_version", AsyncMock(return_value=SimpleNamespace(confidence=0.5)))
    monkeypatch.setattr(fz, "get_supporting_evidence", AsyncMock(return_value=[]))
    monkeypatch.setattr(fz, "_call_llm_json", fake_llm)
    with patch("case_engine.case.get_case", new=AsyncMock(return_value=case)):
        out = await fz.generate_falsification_candidates("h1")
    assert out and seen["version"] == "v2"
    assert "SOURCES THAT CAN ACTUALLY BE SEARCHED NOW" in seen["prompt"]
    assert "dhriti-repo" in seen["prompt"]
