"""Unit tests for the report-card contradiction judge's three-class verdict
(benchmark/card_pipeline.py, report card 2026-12-07).

The open report-card item: "the judge rubric needs a 'real but not
planted' class" — real tensions the answer key does not contain were
counted as false positives. summarize() now reports
real_unplanted_semantic separately from false_positives_semantic.
"""

import pytest

from benchmark.card_pipeline import summarize


def _row(**overrides) -> dict:
    base = {
        "arm": "extracted",
        "claims": 40,
        "fact_a_present": True,
        "fact_b_present": True,
        "root_cause_present": True,
        "planted_found": False,
        "planted_found_semantic": False,
        "false_positives_semantic": 0,
        "real_unplanted_semantic": 0,
        "primary_rank": None,
        "primary_rank_semantic": None,
        "contradictions_detected": 3,
        "pairs_checked": 70,
        "extraction_llm_calls": 3.0,
        "contradiction_llm_calls": 15.0,
        "induction_llm_calls": 20.0,
        "detector_models": ["groq/a"],
        "judge_models": ["cohere_chat/b"],
        "judge_independent": True,
    }
    base.update(overrides)
    return base


class TestThreeClassVerdict:
    @pytest.mark.unit
    def test_real_unplanted_counted_separately(self):
        s = summarize([
            _row(false_positives_semantic=2, real_unplanted_semantic=3),
            _row(false_positives_semantic=1, real_unplanted_semantic=1),
        ])
        arm = s["extracted"]
        assert arm["false_positives_semantic"] == 3
        assert arm["real_unplanted_semantic"] == 4

    @pytest.mark.unit
    def test_old_rows_without_the_field_default_to_zero(self):
        row = _row()
        del row["real_unplanted_semantic"]
        s = summarize([row])
        assert s["extracted"]["real_unplanted_semantic"] == 0

    @pytest.mark.unit
    def test_all_three_classes_can_coexist(self):
        s = summarize([
            _row(
                planted_found_semantic=True,
                false_positives_semantic=1,
                real_unplanted_semantic=2,
            )
        ])
        arm = s["extracted"]
        assert arm["planted_found_semantic"] == 1
        assert arm["false_positives_semantic"] == 1
        assert arm["real_unplanted_semantic"] == 2
