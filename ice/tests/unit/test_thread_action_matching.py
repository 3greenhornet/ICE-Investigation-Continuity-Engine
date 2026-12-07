"""Unit tests for semantic thread<->action matching (Part 4 polish, 2026-12-07).

Closes doc Part 2 §12 shortcut #3: compute_thread_debt_bonus matched
action targets to thread questions by word overlap (>= 1 shared word);
it now matches SEMANTICALLY (local bge cosine >= 0.6) with word overlap
as the labelled fallback. Tests opt in via ICE_SEMANTIC_THREAD_MATCH=1
(conftest keeps unit runs on the deterministic fallback by default).

Engine surface under test (case_engine/next_best_action.py):
    _thread_match_similarities(target, questions) -> [(sim, method)]
    compute_thread_debt_bonus(action) -> float
"""

import pytest

from case_engine.next_best_action import (
    _thread_match_similarities,
    compute_thread_debt_bonus,
)

from tests.unit.test_next_best_action_formula import (  # noqa: F401
    _FakeRegistry,
    _action,
    _thread,
    nba_enabled,  # pytest resolves this fixture by module namespace
)
import case_engine.investigation_thread as thread_mod  # noqa: F401 (patch target)


@pytest.fixture
def semantic_on(monkeypatch):
    monkeypatch.setenv("ICE_SEMANTIC_THREAD_MATCH", "1")


class TestThreadMatchSimilarities:
    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_semantic_matches_paraphrase_where_words_miss(
        self, semantic_on
    ):
        """The docstring's own miss case: 'examine connection limits'
        shares ZERO words with 'Investigate pool saturation timing' but
        addresses the same thread (measured cosine 0.649)."""
        sims = await _thread_match_similarities(
            "examine connection limits",
            ["Investigate pool saturation timing"],
        )
        assert sims[0][1] == "semantic"
        assert sims[0][0] >= 0.6

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_semantic_refuses_unrelated_target(self, semantic_on):
        sims = await _thread_match_similarities(
            "inspect disk usage", ["Why did latency regress?"]
        )
        assert sims[0][1] == "semantic"
        assert sims[0][0] < 0.6  # measured 0.454

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_word_fallback_when_disabled(self, monkeypatch):
        monkeypatch.setenv("ICE_SEMANTIC_THREAD_MATCH", "0")
        sims = await _thread_match_similarities(
            "measure latency p99", ["Why did latency regress?"]
        )
        # >= 1 shared word -> 1.0, labelled 'word' (the old rule exactly)
        assert sims[0] == (1.0, "word")

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_word_fallback_zero_when_no_shared_word(self, monkeypatch):
        monkeypatch.setenv("ICE_SEMANTIC_THREAD_MATCH", "0")
        sims = await _thread_match_similarities(
            "examine connection limits",
            ["Investigate pool saturation timing"],
        )
        assert sims[0] == (0.0, "word")

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_empty_questions(self, semantic_on):
        assert await _thread_match_similarities("anything", []) == []


class TestDebtBonusSemantic:
    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_semantic_match_grants_bonus(
        self, semantic_on, nba_enabled, monkeypatch
    ):
        monkeypatch.setattr(
            thread_mod,
            "InvestigationThreadRegistry",
            lambda case_id: _FakeRegistry(
                case_id, [_thread("Investigate pool saturation timing")], debt=15.0
            ),
        )
        # zero shared words with the thread question; semantic match only
        bonus = await compute_thread_debt_bonus(
            _action(target="examine connection limits")
        )
        assert bonus == pytest.approx(0.3)

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_semantic_refusal_gives_zero(
        self, semantic_on, nba_enabled, monkeypatch
    ):
        monkeypatch.setattr(
            thread_mod,
            "InvestigationThreadRegistry",
            lambda case_id: _FakeRegistry(
                case_id, [_thread("Why did latency regress?")], debt=15.0
            ),
        )
        assert await compute_thread_debt_bonus(
            _action(target="inspect disk usage")
        ) == pytest.approx(0.0)
