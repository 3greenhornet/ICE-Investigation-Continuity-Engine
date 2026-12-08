"""Unit tests for the induction grounding matcher (Part 4 polish, 2026-12-07).

No database. The matcher is the calibration fix named in GAP-ACCOUNTING
concern 2: supporting observations are matched to the claims they came
from SEMANTICALLY (local bge embeddings, cosine) instead of by saturated
token overlap, and the edge weight is the matcher's own score. Token
overlap remains the labelled fallback when no local embedder exists.

Engine surface under test (case_engine/induction.py):
    _match_observation_to_claim(obs, obs_tokens, claim_texts, claim_ids,
                                claim_matrix) -> tuple | None
    _embed_matrix(texts) -> ndarray | None
"""

import pytest

from case_engine.induction import (
    _claim_tokens,
    _embed_matrix,
    _match_observation_to_claim,
    _GROUNDING_SEMANTIC_MIN,
)


CLAIMS = [
    "The connection pool saturated at 14:30 and checkout latency spiked to 3.1 seconds.",
    "The nightly backup job finished at 02:10 without errors.",
    "GC pause times stayed under 40 ms throughout the incident window.",
    "A certificate rotation completed for 4 of 6 backend services.",
]
IDS = [f"claim_{i}" for i in range(len(CLAIMS))]


def _matrix_or_none():
    try:
        return _embed_matrix(CLAIMS)
    except Exception:
        return None


class TestSemanticGroundingMatcher:
    @pytest.mark.unit
    def test_embed_matrix_shape_and_norm(self):
        m = _matrix_or_none()
        if m is None:  # no local embedder in this environment: labelled skip
            pytest.skip("local embedder unavailable")
        assert m.shape == (len(CLAIMS), 768)
        # rows are unit-normalized (cosine == dot)
        norms = (m * m).sum(axis=1)
        assert all(abs(n - 1.0) < 1e-3 for n in norms)

    @pytest.mark.unit
    def test_paraphrase_matches_original_claim_semantically(self):
        m = _matrix_or_none()
        if m is None:
            pytest.skip("local embedder unavailable")
        obs = "Checkout latency rose to about 3 seconds when the pool filled up."
        matched = _match_observation_to_claim(
            obs, set(_claim_tokens(obs)), CLAIMS, IDS, m
        )
        assert matched is not None
        claim_id, weight, method, semantic, overlap = matched
        assert claim_id == IDS[0]
        assert method == "semantic"
        assert semantic == pytest.approx(weight)
        assert semantic >= _GROUNDING_SEMANTIC_MIN

    @pytest.mark.unit
    def test_generic_support_is_not_linked_semantically(self):
        """The calibration fix's core property: a generic state sentence
        (bge cosine 0.51-0.62, measured) must NOT be linked — the old
        overlap matcher linked any claim sharing its filler tokens."""
        m = _matrix_or_none()
        if m is None:
            pytest.skip("local embedder unavailable")
        obs = "The system was running normally overall."
        matched = _match_observation_to_claim(
            obs, set(_claim_tokens(obs)), CLAIMS, IDS, m
        )
        assert matched is None

    @pytest.mark.unit
    def test_absent_topic_observation_is_not_linked(self):
        """An observation about a topic no claim covers (memory growth in
        a pool/backup/GC/cert case) has no claim to ground to: best
        cosine ~0.5 must be refused."""
        m = _matrix_or_none()
        if m is None:
            pytest.skip("local embedder unavailable")
        obs = "Memory usage grew steadily until the pod was killed."
        matched = _match_observation_to_claim(
            obs, set(_claim_tokens(obs)), CLAIMS, IDS, m
        )
        assert matched is None

    @pytest.mark.unit
    def test_paraphrase_beats_token_overlap(self):
        """The recall side of the fix: a paraphrase (sem 0.86, token
        overlap 0.56) links on the semantic path; the token-only fallback
        would also link it here, but at a weight that understates the
        match. Semantic is the better matcher in both directions."""
        m = _matrix_or_none()
        if m is None:
            pytest.skip("local embedder unavailable")
        obs = "Checkout latency rose to about 3 seconds when the pool filled up."
        matched = _match_observation_to_claim(
            obs, set(_claim_tokens(obs)), CLAIMS, IDS, m
        )
        assert matched is not None
        claim_id, weight, method, semantic, overlap = matched
        assert claim_id == IDS[0]
        assert method == "semantic"
        assert semantic > overlap  # the semantic match is stronger evidence

    @pytest.mark.unit
    def test_fallback_token_path_links_identical_text(self):
        matched = _match_observation_to_claim(
            CLAIMS[1], set(_claim_tokens(CLAIMS[1])), CLAIMS, IDS, None
        )
        assert matched is not None
        claim_id, weight, method, semantic, overlap = matched
        assert claim_id == IDS[1]
        assert method == "token"
        assert semantic is None
        assert overlap == pytest.approx(weight)
        assert weight >= 0.5

    @pytest.mark.unit
    def test_fallback_rejects_low_overlap(self):
        obs = "Totally unrelated weather report about rain in Kolkata."
        matched = _match_observation_to_claim(
            obs, set(_claim_tokens(obs)), CLAIMS, IDS, None
        )
        assert matched is None

    @pytest.mark.unit
    def test_empty_inputs_return_none(self):
        assert _match_observation_to_claim("", set(), CLAIMS, IDS, None) is None
        assert _match_observation_to_claim("x y", {"x"}, [], [], None) is None

    @pytest.mark.unit
    def test_embed_matrix_none_on_remote_backend(self, monkeypatch):
        """Grounding must not spend remote embedding quota: a non-local
        backend returns None and the caller falls back to tokens."""
        import engine.memory
        monkeypatch.setattr(engine.memory, "EMBEDDING_BACKEND", "gemini")
        assert _embed_matrix(CLAIMS) is None


@pytest.mark.unit
def test_llm_candidates_outrank_generic_deterministic_templates():
    """E0 regression (2026-12-08): canned fault templates must never evict
    or outscore specific LLM hypotheses in the same cell or tournament."""
    from case_engine.induction import (
        HypothesisCandidate,
        _deterministic_tournament,
        quality_diversity_select,
    )

    llm_cand = HypothesisCandidate(
        statement="Pool max_connections reduced from 100 to 20 in v42",
        mechanism="Pool exhaustion",
        origin="llm_inducer",
        descriptors={"causal_level": "component", "mechanism_class": "resource_exhaustion"},
        score=0.45,
    )
    det_cand = HypothesisCandidate(
        statement="A resource is being exhausted (observed signals: pool)",
        mechanism="Generic template",
        origin="ice_induction_deterministic",
        descriptors={"causal_level": "component", "mechanism_class": "resource_exhaustion"},
        score=0.95,
    )

    selected = quality_diversity_select([det_cand, llm_cand], per_cell=1)
    assert selected == [llm_cand]
    ranked = _deterministic_tournament([det_cand, llm_cand])
    assert ranked[0] is llm_cand

