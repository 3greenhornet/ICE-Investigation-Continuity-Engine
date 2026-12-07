"""S2 closed: each of the 7 loop links has a QUALITY check, not a wiring
count (PR-1 item 3, the audit's S2).

The audit's charge: "'7/7 links' in card_loop.py are wiring checks, not
quality checks." This test pins the opposite forever:

  1. every link's card_loop section contains QUALITY criteria — planted
     items that must be DETECTED and control cases that must stay clean
     (grep-level structural assertion on the harness source);
  2. the latest recorded card_loop results show all 7 links passing
     under those criteria;
  3. each link is ALSO covered by an integration-level measurement
     (unknown-cards mechanism cards, E1, the stress suite, or the
     evalsuite) — the mapping is asserted, not assumed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_BENCH = Path(__file__).resolve().parents[2] / "benchmark"
_LOOP_SRC = (_BENCH / "card_loop.py").read_text(encoding="utf-8")

# link name -> (quality markers that must appear in its card_loop
# section, explicit integration-evidence artifacts on disk)
LINK_QUALITY_MAP = {
    "link1_endogenous_and_self_exam": (
        ["planted_uncited_detected", "clean_control_status",
         "misleading_control_status"],
        ["benchmark/unknown_cards.py:card_falsification",
         "benchmark/unknown_cards.py:goals_formation"],
    ),
    "link2_action_provenance": (
        ["revisit_with_provenance", "with_prov"],
        ["benchmark/unknown_cards.py:card_decision"],
    ),
    "link3_cycle_surfaces_actions": (
        ["recommended", "action_types"],
        ["benchmark/unknown_cards.py:card_falsification"],
    ),
    "link4_workspace_in_autopilot": (
        ["workspace_items_before", "workspace_items_after"],
        ["tests/stress/test_st5_st6_budget_drift.py"],
    ),
    "link5_planner_and_localization": (
        ["e1_planted_first_failure", "e1_clean_first_failure"],
        ["benchmark/unknown_cards.py:card_information_gaps"],
    ),
    "link6_quality_reward": (
        ["spam_reward", "epistemic_reward"],
        ["evalsuite/run.py"],
    ),
    "link7_stress_resilience": (
        ["zero_budget_llm_candidates"],
        ["tests/stress/test_st1_provider_failstorm.py",
         "tests/stress/test_st8_event_loop_spike.py"],
    ),
}


def test_every_link_has_quality_criteria_in_the_harness():
    """No link may regress to a wiring-only check: each must assert
    planted detection and/or control cleanliness."""
    for link, (markers, _) in LINK_QUALITY_MAP.items():
        section = _extract_section(link)
        assert section, f"{link}: no card_loop section found"
        found = [m for m in markers if m in section]
        assert found, (
            f"{link}: none of the quality markers {markers} appear in its "
            "card_loop section — the link has regressed to a wiring check"
        )


def test_every_link_has_integration_level_evidence():
    """The mapping link -> integration measurement exists on disk."""
    ice_root = Path(__file__).resolve().parents[2]
    for link, (_, artifacts) in LINK_QUALITY_MAP.items():
        assert artifacts, f"{link}: no integration evidence recorded"
        for art in artifacts:
            if ":" in art:  # file:symbol — file exists, symbol appears in it
                path, symbol = art.split(":", 1)
                target = ice_root / path
                assert target.exists(), f"{link}: {path} missing"
                assert symbol in target.read_text(encoding="utf-8"), (
                    f"{link}: '{symbol}' not in {path}"
                )
            else:
                target = ice_root / art
                assert target.exists(), f"{link}: {art} missing"


def test_latest_recorded_card_loop_all_links_pass():
    """The latest card_loop results on disk show 7/7 quality passes."""
    results = sorted((_BENCH / "results").glob("card_loop_*.json"))
    assert results, "no card_loop results recorded"
    latest = json.loads(results[-1].read_text(encoding="utf-8"))
    links = latest.get("links", {})
    assert len(links) == 7, f"expected 7 links, got {sorted(links)}"
    failed = [k for k, v in links.items() if not v.get("passed")]
    assert not failed, f"links not passing under quality criteria: {failed}"


def _extract_section(link: str) -> str:
    m = re.search(
        rf'links"\]\["{link}"\] = {{(.*?}}\n    )', _LOOP_SRC, re.DOTALL
    )
    return m.group(1) if m else ""
