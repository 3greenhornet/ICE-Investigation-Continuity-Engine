import os as _os

# Unit tests never load the local embedding model through the SEARCH router
# (case_engine.router); tests that exercise it opt in explicitly.
_os.environ.setdefault("ICE_SEMANTIC_ROUTER", "0")
_os.environ.setdefault("ICE_FINGERPRINT_EMBED", "0")
_os.environ.setdefault("ICE_WARM_EMBEDDER", "0")
_os.environ.setdefault("ICE_NLI_CONTRADICTION_PREFILTER", "0")
# Unit tests keep thread<->action matching on the deterministic word
# fallback (Part 4 polish made it semantic by default); tests that
# exercise the semantic matcher opt in explicitly.
_os.environ.setdefault("ICE_SEMANTIC_THREAD_MATCH", "0")
# Tests never call a real LLM from the goal-creation critique (on a machine
# with provider keys in the environment the boundary critique otherwise ran
# live, added risk/alternative nodes and broke three integration tests,
# 2026-12-07). Tests that exercise the LLM critique call critique_goal() with
# a stubbed _call_llm_json, or opt in by setting this variable.
_os.environ.setdefault("ICE_GOAL_CRITIQUE_LLM_ON_CREATE", "off")
# Nor from the workspace's local Ollama (:11435): when it is running, it is
# appended as the last fallback model, so an unstubbed call path silently
# reached it, took ~30 s and left an llm_ledger row (2026-12-07, merge
# review of the centralisation pass). Tests that need it opt in.
_os.environ.setdefault("LOCAL_LLM_FALLBACK", "0")
# Merge 2026-12-09: production keeps the merged-but-untested behaviour off
# (case_engine/experimental.py); tests switch it ALL on so the tests written
# for it keep exercising it. test_experimental_gate.py pins the default.
_os.environ.setdefault("ICE_EXPERIMENTAL", "all")
# Unit tests never read the real research library on this machine.
_os.environ.setdefault("ICE_LIBRARY_DIR", _os.path.join(_os.path.dirname(__file__), "_no_library_in_unit_tests"))
# ...and never write the real field-bandit state (data/discovery_fields.json).
import tempfile as _tempfile  # noqa: E402

_os.environ["ICE_DISCOVERY_STATE"] = _os.path.join(_tempfile.mkdtemp(prefix="ice-discovery-"), "fields.json")
# Tests never write the REAL outcome ledger (data/outcome_ledger.jsonl): ICE's
# learners read it, and test outcomes (test_mech, case_1, throwaway cases)
# had been landing there and skewing "what helped" (found 2026-12-07 while
# backfilling it into Postgres). Forced, not setdefault, like the line above.
_os.environ["ICE_OUTCOME_LEDGER"] = _os.path.join(_tempfile.mkdtemp(prefix="ice-ledger-"), "outcome_ledger.jsonl")
_os.environ.setdefault("ICE_SELF_EXAM_STATE", _os.path.join(_tempfile.mkdtemp(prefix="ice-self-exam-"), "self_exam.json"))
_os.environ.setdefault("ICE_AUTOPILOT_STATE", _os.path.join(_tempfile.mkdtemp(prefix="ice-autopilot-"), "autopilot.json"))
"""tests/conftest.py — test-suite-local fixtures and import shims.

Why this file exists (documented deviation from the doc §5.1 tree, which
lists only the 20 test files + __init__ files):

    ``case_engine`` modules import two OPTIONAL runtime dependencies at
    module scope:

      * ``litellm``        — via case_engine/llm.py and engine/generate.py
      * ``google.genai``   — via engine/memory.py (the embedding substrate
                             pulled in by case_engine.evidence and friends)

    Neither is installed in every environment that must be able to
    *collect* the test suite (e.g. a lint/collect-only sandbox, or a CI
    unit job that installs only the test extras). When they are absent,
    merely importing ``case_engine.contradiction`` (or any module that
    transitively touches ``engine.memory``) raises ModuleNotFoundError,
    which would turn every unit test into a collection ERROR even though
    the unit tests never call an LLM.

    Fix: install minimal stub modules via ``sys.modules.setdefault`` BEFORE
    any test module imports case_engine. ``setdefault`` guarantees the REAL
    package wins whenever it is actually installed (the docker image, the
    eval CI job), so behavior in fully-provisioned environments is
    unchanged. The stubs raise if ever actually called — no test silently
    passes against a fake LLM.

    The root ``conftest.py`` (harness, spec Part 4 §18.1) already provides
    ``postgres_container`` / ``db_pool`` / ``case_id``; this file adds
    nothing DB-related on purpose.
"""

import sys
import types
from pathlib import Path

_ICE_ROOT = str(Path(__file__).resolve().parent.parent)
if _ICE_ROOT not in sys.path:
    sys.path.insert(0, _ICE_ROOT)


def _install_optional_dependency_stubs() -> None:
    """Stub litellm + google.genai when absent so collection never breaks."""
    # --- litellm -----------------------------------------------------------
    # case_engine/llm.py does:  import litellm; from litellm import acompletion
    if "litellm" not in sys.modules:
        try:  # pragma: no cover - real install path
            import litellm  # noqa: F401
        except ImportError:
            litellm_stub = types.ModuleType("litellm")

            async def _stub_acompletion(*_args, **_kwargs):  # pragma: no cover
                raise RuntimeError(
                    "litellm is stubbed in this environment — real LLM "
                    "calls are impossible; this stub should never be called"
                )

            litellm_stub.acompletion = _stub_acompletion
            sys.modules["litellm"] = litellm_stub

    # --- google.genai (engine/memory.py: from google import genai;
    #     from google.genai import types) -----------------------------------
    # Careful (fixed 2026-12-09): when google.genai is absent but the REAL
    # google namespace package is present (protobuf ships one, and
    # sentence-transformers/streamlit pull protobuf in), replacing
    # sys.modules["google"] with a bare stub CLOBBERS google.protobuf for
    # every later import. Only install the full stub when no real google
    # package exists; otherwise attach a genai stub to the real package.
    if "google.genai" not in sys.modules:
        try:  # pragma: no cover - real install path
            import google.genai  # noqa: F401
        except ImportError:
            import importlib.util as _ilu

            genai_stub = types.ModuleType("google.genai")
            types_stub = types.ModuleType("google.genai.types")

            class _StubClient:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    raise RuntimeError(
                        "google.genai is stubbed in this environment — real "
                        "embeddings are impossible"
                    )

            genai_stub.Client = _StubClient
            genai_stub.types = types_stub
            sys.modules["google.genai"] = genai_stub
            sys.modules["google.genai.types"] = types_stub
            if _ilu.find_spec("google") is None:
                # no real google package anywhere — the full stub is safe
                google_stub = types.ModuleType("google")
                google_stub.genai = genai_stub
                sys.modules["google"] = google_stub
            else:
                # real google package (protobuf et al.) — attach, don't clobber
                import google as _real_google

                _real_google.genai = genai_stub  # type: ignore[attr-defined]


_install_optional_dependency_stubs()

import pytest as _pytest

from db import connection as _db_connection


@_pytest.fixture(autouse=True)
def _drop_stale_ambient_db_pool():
    if _db_connection._pool is not None:
        _db_connection._pool = None
        _db_connection._pool_loop = None
    yield
    if _db_connection._pool is not None:
        pool = _db_connection._pool
        _db_connection._pool = None
        _db_connection._pool_loop = None
        try:
            pool.terminate()
        except Exception:
            pass