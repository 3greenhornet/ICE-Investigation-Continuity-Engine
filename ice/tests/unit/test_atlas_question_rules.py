"""Unit tests — the Atlas §7.4 question rules on hand-built atlas dicts.

Regression home of the questioned_but_unlinked dead-rule fix (2026-12-09):
for three engineering passes the rule could never fire because ANY link
(including the question->module link that exists for EVERY module with an
open question) counted as 'linked'. Only a goal->module link counts now.
Pure-dict tests: no DB, no RepoIntel, deterministic.
"""


def _atlas(links, open_questions, active_goals=(), contradictions=0):
    return {
        "atlas_version": 1,
        "case_id": "case_x",
        "subsystems": [],
        "modules": [
            {
                "node_id": "mod:workspace",
                "label": "workspace",
                "open_questions": list(open_questions),
                "active_goals": list(active_goals),
                "active_contradictions": contradictions,
            }
        ],
        "links": links,
        "unlinked_goals": [],
    }


def test_questioned_but_unlinked_fires_without_goal_link():
    """A module with open questions and NO goal targeting it must raise the
    accountability question — even though a question->module link exists
    (it always does for a questioned module). Before the fix this rule was
    unfirable: any link made the module 'linked'."""
    from case_engine.atlas import atlas_questions

    atlas = _atlas(
        links=[{"kind": "question→module", "from": "q1", "to": "mod:workspace"}],
        open_questions=[{"question_id": "q1", "statement": "who owns this?"}],
    )
    rules = {q["rule"] for q in atlas_questions(atlas)}
    assert "questioned_but_unlinked" in rules


def test_questioned_but_unlinked_silent_with_goal_link():
    """The same module WITH an active goal targeting it is accountable —
    the rule stays silent."""
    from case_engine.atlas import atlas_questions

    atlas = _atlas(
        links=[
            {"kind": "question→module", "from": "q1", "to": "mod:workspace"},
            {"kind": "goal→module", "from": "g1", "to": "mod:workspace",
             "maturity": 0.2},
        ],
        open_questions=[{"question_id": "q1", "statement": "who owns this?"}],
        active_goals=[{"goal_id": "g1", "maturity": 0.2}],
    )
    rules = {q["rule"] for q in atlas_questions(atlas)}
    assert "questioned_but_unlinked" not in rules


def test_contradiction_without_question_rule_untouched():
    from case_engine.atlas import atlas_questions

    atlas = _atlas(
        links=[{"kind": "goal→module", "from": "g1", "to": "mod:workspace"}],
        open_questions=[],
        contradictions=2,
    )
    rules = {q["rule"] for q in atlas_questions(atlas)}
    assert "contradiction_without_question" in rules
