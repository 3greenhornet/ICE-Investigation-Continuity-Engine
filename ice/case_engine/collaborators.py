"""case_engine/collaborators.py — CI-PG: the registry of minds ICE may call.

The user's framing (2026-12-09): collaboration must be an intrinsic
BEHAVIOUR, not an integration feature — ICE should recognise when another
intelligence could contribute, and the choice of collaborator should be a
REASONING DECISION, not a hardcoded task→tool table.

This module is that decision's vocabulary:

    * CollaboratorSpec — one mind/tool ICE may call, with a kind
      (reasoning | forensic | research | implementation), a cost tier and
      a description of what it is FOR;
    * the registry — built-ins registered at import, extensible by
      registration (register() at runtime, no code changes);
    * route_need(question) — scores every collaborator's applicability
      to a concrete question and returns the ordered shortlist WITH the
      reasons, so every bundle carries its own routing trace.

Health is a first-class citizen: an unhealthy or unbound collaborator is
reported as such ("unbound — none registered yet"), never silently
skipped. Honesty about who was NOT available is part of the bundle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

# cost tiers: 0 = local/free (deterministic or cached), 1 = one LLM call,
# 2 = external service or long job. Routing prefers cheap when scores tie.
KINDS = ("reasoning", "forensic", "research", "implementation")


@dataclass(frozen=True)
class CollaboratorSpec:
    id: str
    kind: str                     # one of KINDS
    description: str
    cost_tier: int = 0
    applies_if: tuple[str, ...] = field(default_factory=tuple)
    """Keyword families that make this mind the right one to consult.

    Scoring is deliberately transparent (regex over the question), so the
    routing trace can say WHY a collaborator was ranked — a reasoning
    decision you can audit, not a learned black box. New registrants can
    pass their own families.
    """


_REGISTRY: dict[str, CollaboratorSpec] = {}
_HEALTH: dict[str, Callable[[], Awaitable[str]]] = {}
_INVESTIGATE: dict[str, Callable] = {}


async def _repointel_health() -> str:
    try:
        from case_engine.collaboration import _safe_repo_client

        client = _safe_repo_client(None)
        if client is None:
            return "unavailable"
        return "available" if client.is_available else "unavailable"
    except Exception:
        return "unavailable"


async def _llm_chain_health() -> str:
    try:
        from case_engine.llm import llm_available

        return "available" if llm_available() else "unavailable (no key/chain configured)"
    except Exception:
        return "unavailable"


async def _research_health() -> str:
    try:
        import importlib.util

        if importlib.util.find_spec("library") is None:
            return "unavailable (research-library not installed)"
        return "available"
    except Exception:
        return "unavailable"


async def _unbound_health() -> str:
    return "unbound — no coding agent registered yet (register('coding_agent', ...) to bind one)"


_BUILTINS: tuple[tuple[CollaboratorSpec, Callable[[], Awaitable[str]]], ...] = (
    (
        CollaboratorSpec(
            id="repointel", kind="forensic", cost_tier=0,
            description="repo forensics: code search, symbols, callers, findings, impact",
            applies_if=(
                r"\b(how|where|who|which)\b.*\b(calls?|implements?|used|defined)\b",
                r"\b(implementation|code|function|file|line|bug|defect|vulnerab)\w*",
                r"\b(verify|check|ground|evidence|impact|affect)\w*",
                r"\b(test|coverage|unreachable|invariant)\w*",
            ),
        ),
        _repointel_health,
    ),
    (
        CollaboratorSpec(
            id="llm_chain", kind="reasoning", cost_tier=1,
            description="independent reasoning over design, trade-offs, alternatives",
            applies_if=(
                r"\b(design|architect\w*|alternative|approach|trade[- ]?off|should we)\b",
                r"\b(why|explain|reason|premise|assumption|counterfactual|what if)\b",
                r"\b(compare|evaluate|critique|challenge)\w*",
            ),
        ),
        _llm_chain_health,
    ),
    (
        CollaboratorSpec(
            id="research_library", kind="research", cost_tier=0,
            description="the paper/mechanism library — has anyone solved this before?",
            applies_if=(
                r"\b(research|paper|literature|published|state[- ]of[- ]the[- ]art)\b",
                r"\b(mechanism|technique|algorithm)\b.*\b(exists|known|prior)\b",
                r"\b(novel|first|unprecedented|has anyone)\b",
            ),
        ),
        _research_health,
    ),
    (
        CollaboratorSpec(
            id="coding_agent", kind="implementation", cost_tier=2,
            description="implementation and verification of concrete changes (slot)",
            applies_if=(
                r"\b(implement|patch|fix|refactor|write|build|deploy)\b",
                r"\b(change|modify|update)\b.*\b(code|file|module)\b",
            ),
        ),
        _unbound_health,
    ),
)


def register(
    spec: CollaboratorSpec,
    health: Optional[Callable[[], Awaitable[str]]] = None,
    investigate: Optional[Callable] = None,
) -> None:
    """Register (or replace) one collaborator. The extension point.

    A coding agent, a second reasoning model, an external scanner — all
    plug in here without touching routing code. Health defaults to
    'available' when not given (the registrant vouches for itself).
    """
    if spec.kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {spec.kind!r}")
    _REGISTRY[spec.id] = spec
    if health is not None:
        _HEALTH[spec.id] = health
    if investigate is not None:
        _INVESTIGATE[spec.id] = investigate


def get(collaborator_id: str) -> Optional[CollaboratorSpec]:
    return _REGISTRY.get(collaborator_id)


def all_specs() -> list[CollaboratorSpec]:
    return list(_REGISTRY.values())


def _score(spec: CollaboratorSpec, question: str) -> tuple[int, list[str]]:
    """Transparent applicability score: one point per matching family."""
    hits: list[str] = []
    for pattern in spec.applies_if:
        if re.search(pattern, question, re.IGNORECASE):
            hits.append(pattern)
    return len(hits), hits


async def route_need(question: str, *, max_collaborators: int = 3) -> list[dict]:
    """The reasoning decision: WHO should think about this, and why.

    Returns the ordered shortlist — score-desc, then cheap-first — each
    entry carrying the matched patterns (the reason) and live health.
    Unhealthy collaborators stay in the list with their health string:
    the bundle must show who COULD have contributed but couldn't.
    """
    scored: list[tuple[int, int, CollaboratorSpec, list[str]]] = []
    for spec in _REGISTRY.values():
        pts, hits = _score(spec, question)
        if pts > 0:
            scored.append((-pts, spec.cost_tier, spec, hits))
    scored.sort(key=lambda t: (t[0], t[1]))
    out: list[dict] = []
    for _neg, _tier, spec, hits in scored[:max_collaborators]:
        health_fn = _HEALTH.get(spec.id)
        health = "available"
        if health_fn is not None:
            try:
                health = await health_fn()
            except Exception as exc:
                health = f"error: {type(exc).__name__}"
        out.append({
            "id": spec.id, "kind": spec.kind, "score": -_neg,
            "reason": f"{len(hits)} applicability match(es): " + "; ".join(hits[:3]),
            "cost_tier": spec.cost_tier, "health": health,
        })
    return out


def _install_builtins() -> None:
    for spec, health in _BUILTINS:
        register(spec, health=health)


_install_builtins()
