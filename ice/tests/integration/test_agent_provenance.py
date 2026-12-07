"""Agent goal provenance + enforced creation-boundary critique (migration 026).

ECOSYSTEM_VISION.md §5.3 gaps 3-4, §5.4 priority 1 — "stop agents silently
injecting unreviewed objectives". These tests pin the boundary contract:

  * an agent-created goal is origin='agent_proposal' with its creator
    recorded — it can never pose as a developer_statement;
  * every creation path passes critique_policy(origin, kind): machine
    proposals get a MANDATORY critique (risky/conflicting proposals stay
    'exploring'), developer goals an ADVISORY one (verdict recorded, never
    downgraded without the user), questions and critique artifacts are
    exempt;
  * a machine proposal can only be ACTIVATED by a user decision, which
    stamps the acceptance trail (user_accepted_at) and promotes the origin.
"""
import pytest

pytestmark = pytest.mark.integration

from case_engine.case import create_case
from case_engine.goals import (
    create_goal, get_goal, set_goal_status, critique_policy, list_goals,
)


async def _new_case(title="Provenance case"):
    case = await create_case(title, "verify the goal-ingestion boundary")
    return case


@pytest.mark.asyncio
async def test_policy_matrix_is_origin_and_kind_specific(db_pool):
    # questions and critique artifacts are exempt at every origin
    assert critique_policy("agent_proposal", "open_question") == "exempt"
    assert critique_policy("ice_proposal", "risk") == "exempt"
    assert critique_policy("developer_statement", "alternative") == "exempt"
    # machine-proposed commitments are mandatory
    assert critique_policy("agent_proposal", "goal") == "mandatory"
    assert critique_policy("ice_proposal", "need") == "mandatory"
    assert critique_policy("ice_inference", "requirement") == "mandatory"
    # developer-stated commitments are advisory
    assert critique_policy("developer_statement", "goal") == "advisory"
    assert critique_policy("developer_confirmed", "milestone") == "advisory"
    assert critique_policy("repo_observation", "constraint") == "advisory"


@pytest.mark.asyncio
async def test_agent_goal_never_poses_as_user_statement(db_pool):
    case = await _new_case("Agent attribution")
    # 1. agent-authored developer_statement is refused
    with pytest.raises(ValueError, match="agent cannot author"):
        await create_goal(case.case_id, "Rewrite everything in Rust",
                          kind="goal", origin="developer_statement", creator="claude")
    # 2. agent_proposal without an agent identity is refused
    with pytest.raises(ValueError, match="proposing agent"):
        await create_goal(case.case_id, "Add microservices", origin="agent_proposal")
    # 3. the honest path: creator recorded, origin agent_proposal
    g = await create_goal(case.case_id, "Add a project-health dashboard",
                          kind="goal", clarity_level=3, creator="claude",
                          info_source="claude session 2026-12-07")
    assert g["origin"] == "agent_proposal"
    assert g["creator"] == "claude"
    assert g["info_source"] == "claude session 2026-12-07"
    assert g["user_accepted_at"] is None
    # mandatory critique ran at the boundary and reported itself
    assert g.get("critique", {}).get("policy") == "mandatory"
    assert g["critique"]["verdict"] in ("sound", "needs_refinement", "risky", "conflicts")


@pytest.mark.asyncio
async def test_risky_agent_proposal_cannot_activate(db_pool):
    case = await _new_case("Risky proposal")
    # a constraint the proposal will violate (deterministic conflict check)
    await create_goal(case.case_id, "No new external services without approval",
                      kind="constraint", clarity_level=3, critique="skip")
    g = await create_goal(
        case.case_id,
        "Self-host a monitoring stack with automatic restart on the production server",
        kind="goal", clarity_level=3, creator="copilot",
    )
    # mandatory critique: a flagged proposal is kept at 'exploring' even
    # though clarity_level >= 2 would normally make it active
    if g["critique"]["verdict"] in ("risky", "conflicts"):
        assert g["status"] == "exploring", (
            "a risky/conflicting machine proposal must not be an active commitment"
        )
    # no route to activation without the user
    with pytest.raises(ValueError, match="user decision"):
        await set_goal_status(g["goal_id"], "active", decided_by="ice")
    with pytest.raises(ValueError, match="user decision"):
        await set_goal_status(g["goal_id"], "active", decided_by="agent")


@pytest.mark.asyncio
async def test_user_acceptance_stamps_the_trail(db_pool):
    case = await _new_case("Acceptance trail")
    g = await create_goal(case.case_id, "Write the migration guide",
                          kind="milestone", clarity_level=2, creator="claude")
    accepted = await set_goal_status(g["goal_id"], "active", decided_by="user",
                                     note="agreed in standup")
    assert accepted["origin"] == "developer_confirmed"   # promotion (existing bridge)
    assert accepted["user_accepted_at"] is not None      # the new acceptance trail
    reread = await get_goal(g["goal_id"])
    assert reread["user_accepted_at"] == accepted["user_accepted_at"]


@pytest.mark.asyncio
async def test_developer_goal_advisory_never_downgrades(db_pool):
    case = await _new_case("Advisory critique")
    # a goal phrased to trip the deterministic risk check, but authored by
    # the developer: the boundary records the verdict and links risks, but
    # the developer's own goal is never downgraded without their decision.
    g = await create_goal(
        case.case_id,
        "Wipe production database state every night before rebuild",
        kind="goal", clarity_level=3,
    )
    assert g["origin"] == "developer_statement"
    assert g["critique"]["policy"] == "advisory"
    assert g["critique"]["verdict"] in ("risky", "conflicts")
    assert g["status"] == "active", "advisory critique must not downgrade a developer goal"
    # linked risk node exists (critique artifact, exempt, ice-proposed)
    kinds = [x["kind"] for x in await list_goals(case.case_id)]
    assert "risk" in kinds


@pytest.mark.asyncio
async def test_open_questions_stay_exempt_and_uncritiqued(db_pool):
    case = await _new_case("Questions exempt")
    q = await create_goal(case.case_id, "Who authorises modifications?",
                          kind="open_question", clarity_level=2, creator="claude")
    assert "critique" not in q or q.get("critique", {}).get("policy") != "mandatory"
    assert q["status"] == "active"  # clarity >= 2 rule untouched for questions


@pytest.mark.asyncio
async def test_supersede_chain_preserves_provenance(db_pool):
    case = await _new_case("Provenance on revision")
    g = await create_goal(case.case_id, "Improve search ranking", kind="goal",
                          clarity_level=2, creator="claude")
    from case_engine.goals import revise_goal
    g2 = await revise_goal(g["goal_id"], statement="Improve search ranking with a hybrid index")
    assert g2["creator"] == "claude"          # provenance survives revision
    assert g2["origin"] == "agent_proposal"
    # every status change bumps the version; a trusted agent's sound goal is
    # self-activated at creation (2026-12-07), so compare, don't hard-code
    assert g2["version"] > g["version"]
    assert g2["supersedes"] == g["goal_id"]


# --- self-activation policy (2026-12-07, user decision) --------------------
from case_engine.action import get_autonomy_level, set_autonomy_level  # noqa: E402


@pytest.fixture
def _dial():
    old = get_autonomy_level()
    yield set_autonomy_level
    set_autonomy_level(old)


@pytest.mark.asyncio
async def test_trusted_agent_sound_proposal_self_activates(db_pool, _dial):
    _dial(0)  # the trusted agent does not need the dial
    case = await _new_case("Trusted agent activation")
    g = await create_goal(case.case_id, "Write a short README for the CLI",
                          kind="milestone", clarity_level=2, creator="claude")
    assert g["critique"]["verdict"] == "sound"
    assert g["status"] == "active"
    assert g["origin"] == "agent_proposal"          # still the agent's proposal
    assert g["user_accepted_at"] is None            # never poses as user acceptance
    assert g["critique"]["self_activation"]["actor"] == "claude"
    # the user can still confirm it, which records the acceptance trail
    confirmed = await set_goal_status(g["goal_id"], "active", decided_by="user")
    assert confirmed["origin"] == "developer_confirmed"
    assert confirmed["user_accepted_at"] is not None


@pytest.mark.asyncio
async def test_ice_proposal_self_activates_only_with_the_dial(db_pool, _dial):
    case = await _new_case("ICE self-activation")
    _dial(0)
    low = await create_goal(case.case_id, "Add a changelog entry per release",
                            kind="requirement", clarity_level=2, origin="ice_proposal")
    assert low["status"] == "exploring"
    assert low["critique"]["self_activation"]["allowed"] is False
    _dial(3)
    high = await create_goal(case.case_id, "Document the setup steps",
                             kind="requirement", clarity_level=2, origin="ice_proposal")
    assert high["status"] == "active"
    # the earlier one can now be activated by ICE itself, with the reason recorded
    act = await set_goal_status(low["goal_id"], "active", decided_by="ice")
    assert act["status"] == "active" and act["user_accepted_at"] is None


@pytest.mark.asyncio
async def test_untrusted_agent_needs_higher_dial(db_pool, _dial):
    case = await _new_case("Untrusted agent")
    _dial(3)
    g = await create_goal(case.case_id, "Add type hints to the config module",
                          kind="goal", clarity_level=2, creator="copilot")
    assert g["status"] == "exploring"
    with pytest.raises(ValueError, match="user decision"):
        await set_goal_status(g["goal_id"], "active", decided_by="copilot")
    _dial(5)
    act = await set_goal_status(g["goal_id"], "active", decided_by="copilot")
    assert act["status"] == "active"


@pytest.mark.asyncio
async def test_risky_goal_never_self_activates_even_for_trusted(db_pool, _dial):
    _dial(10)
    case = await _new_case("Risky stays with the user")
    await create_goal(case.case_id, "No new external services without approval",
                      kind="constraint", clarity_level=3, critique="skip")
    g = await create_goal(
        case.case_id,
        "Self-host a monitoring stack with automatic restart on the production server",
        kind="goal", clarity_level=3, creator="claude",
    )
    if g["critique"]["verdict"] != "sound":
        assert g["status"] == "exploring"
        with pytest.raises(ValueError, match="user decision"):
            await set_goal_status(g["goal_id"], "active", decided_by="claude")
