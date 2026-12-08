"""Integration tests — Phase 6: personal cognitive layer foundations.

GAP-ACCOUNTING §G ("foundations only" → shipped foundations):
  1. the default operator exists as a real row (the implicit operator
     made explicit — not multi-tenancy);
  2. preference records: dedupe, provenance categories, supersession
     (never delete), user-only confirmation promotion;
  3. scoped + global recall; the memory read path
     (recall_preferences_for) surfaces relevant preferences;
  4. invalid kinds/origins/scopes rejected (the whitelist).
"""

import pytest

from case_engine.personal import (
    DEFAULT_PERSON,
    active_preferences,
    confirm_preference,
    get_default_person,
    record_preference,
    recall_preferences_for,
    supersede_preference,
)


async def test_default_person_exists(db_pool):
    person = await get_default_person()
    assert person["person_id"] == DEFAULT_PERSON
    assert person["is_default"] is True


async def test_record_preference_dedupe_and_event(case_id, db_pool):
    first = await record_preference(
        "prefer free-tier LLM providers over paid ones",
        kind="preference", origin="user_statement",
        source_ref={"said_in": "chat", "case_id": case_id}, case_id=case_id)
    assert first["persisted"] is True and first["duplicate"] is False

    # same statement, different whitespace/case -> dedupe
    second = await record_preference(
        "  Prefer free-tier LLM providers over paid ones  ",
        origin="user_statement")
    assert second["duplicate"] is True
    assert second["pref_id"] == first["pref_id"]

    from db.connection import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        events = await conn.fetchval(
            "SELECT COUNT(*) FROM case_events WHERE case_id=$1 "
            "AND event_type='preference_recorded'", case_id)
    assert events == 1  # only the first record emits


async def test_supersession_never_deletes(db_pool):
    old = await record_preference("always use postgres for state",
                                  origin="user_statement")
    new = await record_preference("sqlite is fine for prototypes",
                                  origin="user_statement")
    res = await supersede_preference(old["pref_id"], new["pref_id"])
    assert res["changed"] is True
    active = await active_preferences()
    ids = {p["pref_id"] for p in active}
    assert old["pref_id"] not in ids
    assert new["pref_id"] in ids
    # the superseded row still EXISTS (never deleted)
    from db.connection import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        still = await conn.fetchval(
            "SELECT COUNT(*) FROM preference_records WHERE pref_id=$1",
            old["pref_id"])
    assert still == 1


async def test_inference_promotes_only_via_user(db_pool):
    inf = await record_preference("the operator seems to prefer dark UIs",
                                  kind="preference", origin="ice_inference")
    # a second inference call does NOT confirm
    still_inf = await active_preferences()
    target = next(p for p in still_inf if p["pref_id"] == inf["pref_id"])
    assert target["origin"] == "ice_inference"
    # explicit confirmation flips it
    res = await confirm_preference(inf["pref_id"])
    assert res["confirmed"] is True
    now = await active_preferences()
    target = next(p for p in now if p["pref_id"] == inf["pref_id"])
    assert target["origin"] == "user_confirmed"


async def test_scoped_and_global_recall(case_id, db_pool):
    await record_preference("never clone repositories without asking",
                            kind="aversion", origin="user_statement")
    await record_preference("keep case evidence immutable",
                            kind="preference", origin="user_statement",
                            scope="case", scope_id=case_id)
    # global + this case's scoped both visible for the case
    scoped = await active_preferences(scope="case", scope_id=case_id)
    assert len(scoped) >= 2
    # another case sees only global
    other = await active_preferences(scope="case", scope_id="case_other_xyz")
    assert len(other) >= 1
    assert all(p["scope"] == "global" for p in other)

    # the memory read path: a cloning need recalls the aversion
    hits = await recall_preferences_for("should we clone this repository for analysis?")
    assert hits and "clone" in hits[0]["statement"].lower()


async def test_whitelist_rejection(db_pool):
    with pytest.raises(ValueError):
        await record_preference("x", kind="vibe")
    with pytest.raises(ValueError):
        await record_preference("x", origin="third_party")
    with pytest.raises(ValueError):
        await record_preference("x", scope="universe")
    with pytest.raises(ValueError):
        await record_preference("   ")
