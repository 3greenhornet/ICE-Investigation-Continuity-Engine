"""PR-0 decisions on the two 'orphaned' modules from the audit matrix.

- atomic_file: NOT orphaned (audit row was stale) — autopilot._save uses
  write_json and FingerprintCache.put_many uses replace_with_retry. The
  test below pins both import sites so it can never silently regress to
  zero-imports again.
- action_value_estimator: a documented facade (PDF page 145 module map)
  re-exporting next_best_action's API from its canonical filename. Kept
  by decision; this test pins the re-export contract: every __all__ name
  resolves and IS the next_best_action function (no drift, no logic).
"""

from __future__ import annotations


def test_atomic_file_is_wired_into_its_two_call_sites():
    from case_engine import autopilot, fingerprint

    assert autopilot.write_json.__module__ == "case_engine.atomic_file"
    assert fingerprint.replace_with_retry.__module__ == "case_engine.atomic_file"


def test_atomic_file_write_json_is_atomic_and_retrying(tmp_path):
    """End-to-end: write_json must leave a valid file and no temp litter,
    and must retry os.replace when a transient PermissionError occurs."""
    import os
    from unittest.mock import patch

    from case_engine.atomic_file import write_json

    target = tmp_path / "nested" / "state.json"
    write_json(target, {"a": 1}, indent=1)
    assert target.read_text(encoding="utf-8") == '{\n "a": 1\n}'
    assert not list(target.parent.glob("*.tmp"))

    # transient PermissionError on first two attempts, then success
    real_replace = os.replace
    calls = {"n": 0}

    def flaky_replace(a, b):
        if calls["n"] < 2:
            calls["n"] += 1
            raise PermissionError(5, "Access is denied (simulated AV scan)")
        return real_replace(a, b)

    with patch("case_engine.atomic_file.os.replace", side_effect=flaky_replace):
        write_json(target, {"a": 2})
    assert calls["n"] == 2
    import json

    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 2}
    assert not list(target.parent.glob("*.tmp"))


def test_action_value_estimator_facade_contract():
    import case_engine.action_value_estimator as facade
    import case_engine.next_best_action as nba

    for name in facade.__all__:
        assert hasattr(facade, name), f"facade lost {name}"
        assert getattr(facade, name) is getattr(nba, name), (
            f"{name} drifted from next_best_action — the facade must re-export, "
            "not redefine"
        )
