"""CI-PG offline tests: the collaborator registry (routing-as-reasoning,
health honesty, extensibility) and the need→evidence bundle (Watson's
investigate_technical_question). Fake RepoIntel client; no LLM."""
import pytest


# ---------------------------------------------------------------- registry
async def test_route_need_reasons_are_recorded():
    from case_engine.collaborators import route_need

    routed = await route_need("How is the login function implemented in code?")
    assert routed, "a code-shaped question must route somewhere"
    top = routed[0]
    assert top["id"] == "repointel"
    assert top["score"] >= 1
    assert "applicability match" in top["reason"]  # the WHY is in the trace
    assert "health" in top


async def test_route_need_design_questions_prefer_reasoning():
    from case_engine.collaborators import route_need

    routed = await route_need(
        "What design alternative should we consider for memory consolidation?")
    ids = [r["id"] for r in routed]
    assert "llm_chain" in ids


async def test_coding_agent_slot_is_honestly_unbound():
    from case_engine.collaborators import get, route_need

    spec = get("coding_agent")
    assert spec is not None and spec.kind == "implementation"
    routed = await route_need("implement the patch and fix the module")
    coding = [r for r in routed if r["id"] == "coding_agent"]
    assert coding and "unbound" in coding[0]["health"]  # never a silent skip


def test_registry_is_extensible_by_registration():
    from case_engine.collaborators import (
        CollaboratorSpec, all_specs, get, register,
    )

    async def _health():
        return "available"

    register(CollaboratorSpec(
        id="test_scanner", kind="forensic", cost_tier=0,
        description="a test-only scanner",
        applies_if=(r"\bscanner\b",)), health=_health)
    try:
        assert get("test_scanner") is not None
        assert any(s.id == "test_scanner" for s in all_specs())
    finally:
        from case_engine import collaborators as cmod

        cmod._REGISTRY.pop("test_scanner", None)
        cmod._HEALTH.pop("test_scanner", None)
        cmod._INVESTIGATE.pop("test_scanner", None)


def test_register_rejects_unknown_kind():
    from case_engine.collaborators import CollaboratorSpec, register

    with pytest.raises(ValueError):
        register(CollaboratorSpec(id="bad", kind="psychic",
                                  description="no"))


# ---------------------------------------------------------------- bundle
class _FakeRepoIntel:
    def __init__(self, hits):
        self._hits = hits

    @property
    def is_available(self):
        return True

    def search_code(self, query, repo_id=None, limit=5):
        return self._hits

    def search_symbols(self, query, limit=10, repo_id=None):
        return []


_HITS = [
    {"file_path": "app/login.py", "line_start": 42, "qualified_name": "login",
     "snippet": "def login(user, pw): ..."},
    {"file_path": "app/login.py", "line_start": 90, "qualified_name": "check_pw",
     "snippet": "def check_pw(...): ..."},
]


async def test_bundle_grounds_evidence_with_file_line(case_id, monkeypatch):
    from case_engine import collaboration as collab
    from case_engine.need_analysis import investigate_technical_question

    monkeypatch.setattr(
        collab, "_safe_repo_client", lambda repo: _FakeRepoIntel(_HITS))
    bundle = await investigate_technical_question(
        "How is the login function implemented?", case_id=case_id)
    assert bundle["verdict"] == "supported"
    assert bundle["evidence"], "grounded rows must exist"
    e = bundle["evidence"][0]
    assert e["path"] and e["line"] and e["via"] == "repointel"
    assert bundle["routing_trace"][0]["id"] == "repointel"
    assert bundle["discriminating_test"]


async def test_bundle_grounds_absence_within_scope(case_id, monkeypatch):
    from case_engine import collaboration as collab
    from case_engine.need_analysis import investigate_technical_question

    monkeypatch.setattr(
        collab, "_safe_repo_client", lambda repo: _FakeRepoIntel([]))
    bundle = await investigate_technical_question(
        "Is there any code that implements the flux capacitor?",
        case_id=case_id)
    # searched real scope, found nothing: a GROUNDED absence, not silence
    assert bundle["verdict"] == "absent_within_scope"
    assert bundle["absence_scope"]["searched"] is True
    assert "within this scope" in bundle["absence_scope"]["note"]
    assert bundle["next_questions"]  # absence claims state their scope


async def test_bundle_degrades_visibly_when_forensics_down(case_id, monkeypatch):
    from case_engine import collaboration as collab
    from case_engine.need_analysis import investigate_technical_question

    class _Dead:
        @property
        def is_available(self):
            return False

        def search_code(self, *a, **k):
            raise RuntimeError("down")

    monkeypatch.setattr(collab, "_safe_repo_client", lambda repo: _Dead())
    bundle = await investigate_technical_question(
        "Who calls the login function in the code?", case_id=case_id)
    assert bundle["verdict"] == "inconclusive"  # never faked
    assert any("unavailable" in str(t.get("health", "")) or
               "unreachable" in str(t.get("reason", ""))
               for t in bundle["routing_trace"])


async def test_malformed_question_is_named(case_id):
    from case_engine.need_analysis import investigate_technical_question

    bundle = await investigate_technical_question("", case_id=case_id)
    assert bundle["verdict"] == "malformed_question"


# ------------------------------------------------------- reasoning arm
async def _make_reasoning_available(monkeypatch, fake_llm_response):
    """Patch the registry's llm_chain health to available and the LLM call
    itself; the reasoning arm must then actually be consulted."""
    import case_engine.llm as llm_mod
    from case_engine import collaborators as cmod

    async def _health():
        return "available"

    async def _fake_call(prompt, **kwargs):
        if isinstance(fake_llm_response, Exception):
            raise fake_llm_response
        return fake_llm_response

    monkeypatch.setitem(cmod._HEALTH, "llm_chain", _health)
    monkeypatch.setattr(llm_mod, "_call_llm_json", _fake_call)


async def test_reasoning_arm_is_called_and_cited(case_id, monkeypatch):
    from case_engine import collaboration as collab
    from case_engine.need_analysis import investigate_technical_question

    await _make_reasoning_available(monkeypatch, {
        "agrees_with_deterministic": True,
        "assessment": "The hits show login and check_pw; together they "
                      "answer the design question.",
        "citations": [
            {"file_path": "app/login.py", "symbol": "login"},
            {"file_path": "app/made_up.py", "symbol": "ghost"},  # must be filtered
        ],
        "decisive_next_check": "Read check_pw's error path end to end.",
        "confidence_0_to_1": 0.8,
    })
    monkeypatch.setattr(
        collab, "_safe_repo_client", lambda repo: _FakeRepoIntel(_HITS))
    bundle = await investigate_technical_question(
        "Why does the login design route password checks through code?",
        case_id=case_id)
    r = bundle["reasoning"]
    assert r["degraded"] is False
    assert "login" in r["assessment"]
    # hallucinated citations are filtered to the grounded evidence set
    assert {c["file_path"] for c in r["citations"]} == {"app/login.py"}
    # the decisive check leads the next questions
    assert bundle["next_questions"][0] == "Read check_pw's error path end to end."
    # agreement keeps the deterministic verdict intact
    assert bundle["verdict"] == "supported"
    assert any(t["id"] == "llm_chain" for t in bundle["routing_trace"])


async def test_reasoning_disagreement_lowers_confidence_visibly(
        case_id, monkeypatch):
    from case_engine import collaboration as collab
    from case_engine.need_analysis import investigate_technical_question

    await _make_reasoning_available(monkeypatch, {
        "agrees_with_deterministic": False,
        "assessment": "The hits only name login; nothing shows the check "
                      "is actually wired into the flow.",
        "citations": [],
        "decisive_next_check": "Trace one call site of login().",
        "confidence_0_to_1": 0.3,
    })
    monkeypatch.setattr(
        collab, "_safe_repo_client", lambda repo: _FakeRepoIntel(_HITS))
    bundle = await investigate_technical_question(
        "Why does the login design route password checks through code?",
        case_id=case_id)
    assert bundle["reasoning"]["agrees_with_deterministic"] is False
    assert bundle["verdict"] == "supported"  # deterministic verdict stands
    assert bundle["confidence"] < 0.7        # but visibly discounted
    assert bundle["reasoning"]["degraded"] is False


async def test_reasoning_garbage_degrades_without_faking(case_id, monkeypatch):
    from case_engine import collaboration as collab
    from case_engine.need_analysis import investigate_technical_question

    await _make_reasoning_available(monkeypatch, {"unparseable": "junk"})
    monkeypatch.setattr(
        collab, "_safe_repo_client", lambda repo: _FakeRepoIntel(_HITS))
    bundle = await investigate_technical_question(
        "Why does the login design route password checks through code?",
        case_id=case_id)
    assert bundle["reasoning"]["degraded"] is True
    assert "deterministic verdict stands alone" in bundle["reasoning"]["reason"]
    assert bundle["verdict"] == "supported"


async def test_reasoning_failure_is_recorded_not_hidden(case_id, monkeypatch):
    from case_engine import collaboration as collab
    from case_engine.need_analysis import investigate_technical_question

    await _make_reasoning_available(
        monkeypatch, RuntimeError("chain down mid-call"))
    monkeypatch.setattr(
        collab, "_safe_repo_client", lambda repo: _FakeRepoIntel(_HITS))
    bundle = await investigate_technical_question(
        "Why does the login design route password checks through code?",
        case_id=case_id)
    assert bundle["reasoning"]["degraded"] is True
    assert "RuntimeError" in bundle["reasoning"]["reason"]


async def test_reasoning_not_routed_is_honest(case_id, monkeypatch):
    """A purely code-shaped question may not route the reasoning mind at
    all — the bundle must say 'not consulted', never fake an opinion."""
    from case_engine import collaboration as collab
    from case_engine.need_analysis import investigate_technical_question

    monkeypatch.setattr(
        collab, "_safe_repo_client", lambda repo: _FakeRepoIntel(_HITS))
    bundle = await investigate_technical_question(
        "How is the login function implemented?", case_id=case_id)
    assert bundle["reasoning"]["degraded"] is True
    assert "not consulted" in bundle["reasoning"]["reason"] \
        or "not_routed" in bundle["reasoning"]["reason"]
