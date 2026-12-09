"""case_engine/experimental.py — one switch for merged-but-untested behaviour.

Merge of 2026-12-09 (the CI / CI-PG pass from
``ICE-Investigation-Continuity-Engine_merged_2026-12-09 (2)``): the code is
kept whole, but behaviour that runs on its own and has not been tested on
this machine yet stays OFF until the user turns it on. Explicit calls (an
API route, an MCP tool, a CLI command, a benchmark) still work; this gate
only stops the new pieces from running *by themselves* inside existing
paths (the autopilot loop, self-exam, consult, drives).

``ICE_EXPERIMENTAL``:
  * empty / unset (default) -> every feature listed below is off;
  * ``all``                 -> every feature is on;
  * a comma list            -> only those, e.g.
    ``ICE_EXPERIMENTAL=autopilot.consolidate,self_exam.socratic_guide``.

Features that already had their own switch keep it, and both must be on:
``ICE_GENERATIVE_OBSERVER`` (generative observer), ``ICE_RUNTIME``
(persistent cognitive runtime), ``ICE_OBSERVER_AUTOPILOT`` (atlas observer).

Read at call time (not cached) so a test can monkeypatch the env.
"""
from __future__ import annotations

import os

# name -> what turning it on does (shown by describe()).
FEATURES: dict[str, str] = {
    # autopilot mechanisms new in this merge (absent from main 9c63b46)
    "autopilot.proactive_inquiry": "autopilot interviews the project's intent for open slots (LLM)",
    "autopilot.verify_integrity": "autopilot re-verifies each case's event hash chain",
    "autopilot.consolidate": "autopilot runs the ecology laws (patterns, curiosity questions, interests, lessons)",
    "autopilot.consume_feed": "autopilot reads RepoIntel's event feed since a persisted cursor",
    "autopilot.generative_observer": "autopilot asks open questions through a sampled perspective (also needs ICE_GENERATIVE_OBSERVER=1)",
    "autopilot.problemogenesis": "autopilot generates new questions from the project's own condition",
    "autopilot.adjudicate": "autopilot challenges and adjudicates open noticings",
    # new behaviour inside existing paths
    "self_exam.socratic_guide": "self-exam may pick the LLM 'socratic guide' angle",
    "consult.ranked_findings": "consult asks RepoIntel for goal-ranked findings first (needs the RepoIntel side of the merge)",
    "drives.interest_boost": "standing interests raise the curiosity drive (up to 1.4x)",
}

_ON = ("all", "1", "true", "yes", "on")


def enabled(name: str) -> bool:
    """True when ``name`` is switched on through ICE_EXPERIMENTAL."""
    raw = os.getenv("ICE_EXPERIMENTAL", "").strip().lower()
    if not raw:
        return False
    if raw in _ON:
        return True
    return name.lower() in {p.strip() for p in raw.split(",") if p.strip()}


def describe() -> dict[str, dict[str, object]]:
    """Every gated feature, whether it is on, and what it does."""
    return {n: {"enabled": enabled(n), "what": w} for n, w in FEATURES.items()}
