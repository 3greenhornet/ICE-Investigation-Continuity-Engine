"""Tests ensuring production prompts and benchmark judge rubrics never leak benchmark answers."""

from __future__ import annotations

import json
import re
from pathlib import Path


CASES_DIR = Path(__file__).resolve().parents[2] / "benchmark" / "cases"
CARD_PIPELINE = Path(__file__).resolve().parents[2] / "benchmark" / "card_pipeline.py"

_STOP_PHRASES = frozenset({
    "the health check fails",
    "in the load balancer",
    "of the new certificate",
    "that the service is",
})


def _extract_leak_needles() -> tuple[set[str], set[str]]:
    """Collect 4-word answer phrases and benchmark-specific identifiers from hidden_resolution.json."""
    ngrams: set[str] = set()
    identifiers: set[str] = set()
    for path in sorted(CASES_DIR.glob("*/hidden_resolution.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        texts: list[str] = []
        for key in ("root_cause", "primary_hypothesis", "decision"):
            if isinstance(data.get(key), str):
                texts.append(data[key])
        for c in data.get("contradictions") or []:
            for key in ("claim_a", "claim_b", "resolution"):
                if isinstance(c.get(key), str):
                    texts.append(c[key])
        for text in texts:
            low = re.sub(r"[^a-z0-9_.\-/]+", " ", text.lower()).strip()
            words = low.split()
            for i in range(len(words) - 3):
                gram = " ".join(words[i : i + 4])
                if gram not in _STOP_PHRASES:
                    ngrams.add(gram)
            for tok in re.findall(r"\b(?:backend-\d+|user_status|account_state|ecdsa|r310|v42|max_connections)\b", text.lower()):
                identifiers.add(tok)
    return ngrams, identifiers


def test_active_prompts_contain_no_benchmark_answer_leaks():
    from case_engine import prompts

    ngrams, identifiers = _extract_leak_needles()
    assert ngrams and identifiers

    assert prompts._PROMPTS["claim_extraction"][0] == "v3"
    assert {"v1", "v2"}.issubset(prompts._SUPERSEDED.get("claim_extraction", {}))

    for prompt_id, (_ver, template) in prompts._PROMPTS.items():
        norm = re.sub(r"[^a-z0-9_.\-/]+", " ", template.lower())
        hit_grams = [g for g in ngrams if g in norm]
        hit_ids = [t for t in identifiers if re.search(rf"\b{re.escape(t)}\b", norm)]
        assert not hit_grams, f"Prompt {prompt_id!r} leaked benchmark phrases: {hit_grams}"
        assert not hit_ids, f"Prompt {prompt_id!r} leaked benchmark identifiers: {hit_ids}"


def test_card_pipeline_judge_rubrics_and_model_independence():
    ngrams, identifiers = _extract_leak_needles()
    src = CARD_PIPELINE.read_text(encoding="utf-8")
    # Inspect non-comment code lines (so rubric prompts and string literals cannot contain answers).
    non_comment = "\n".join(
        line for line in src.splitlines() if not line.lstrip().startswith("#")
    )
    norm = re.sub(r"[^a-z0-9_.\-/]+", " ", non_comment.lower())
    hit_grams = [g for g in ngrams if g in norm]
    hit_ids = [t for t in identifiers if re.search(rf"\b{re.escape(t)}\b", norm)]
    assert not hit_grams, f"card_pipeline.py leaked benchmark phrases: {hit_grams}"
    assert not hit_ids, f"card_pipeline.py leaked benchmark identifiers: {hit_ids}"

    from benchmark import card_pipeline
    from case_engine import llm

    detector_top3 = set(llm.DEFAULT_FALLBACK_MODELS[:3])
    assert not (detector_top3 & set(card_pipeline.JUDGE_MODELS)), (
        f"JUDGE_MODELS overlaps detector top models: {detector_top3 & set(card_pipeline.JUDGE_MODELS)}"
    )
    judge_providers = {m.split("/", 1)[0] for m in card_pipeline.JUDGE_MODELS}
    assert "cloudflare" not in judge_providers and "groq" not in judge_providers, (
        f"JUDGE_MODELS must stay disjoint from detector providers, got {judge_providers}"
    )
