"""case_engine/temporal.py — relative-time resolution (CONSOLIDATION §2.2-2).

The temporal gate in ``contradiction.check_temporal_compatibility``
ABSTAINS when a prose claim is anchored to an unresolved relative time
("cache hit rate improved after the rollback") and the other claim is a
timestamped point measurement: the pair is neither provably overlapping
nor provably disjoint, and auto-flagging it produced the report card's
open false-positive class (fixed 2026-12-07 by abstention).

This module closes the other half of the gap: the abstention is only
honest when the anchor event's time genuinely cannot be recovered. When
the case itself contains the anchor — an executed action named
"rollback", a piece of evidence whose content mentions the rollback and
carries ``observed_at``, or another claim that pins the rollback to a
timestamp — the relative reference CAN be resolved, and resolving it
turns the abstention back into a sound comparison.

Resolution sources, in priority order (all deterministic, no LLM):
  1. claims whose statement names the anchor AND carries an explicit
     valid_from/valid_until (a claim that pins the anchor in time);
  2. evidence whose content mentions the anchor and has observed_at set
     (log lines, tables, ingested reports); the MOST RECENT match wins
     when several mention it;
  3. executed actions whose target names the anchor (action_executed
     events, via the actions table's executed timestamp).

Direction semantics (the cue decides which bound is set):
  lower-bound cues (after / since / following / post-)  -> valid_from = t
  upper-bound cues (before / until / by / prior to / pre-) -> valid_until = t
  'during' is deliberately NOT resolved from a point timestamp (a window
  cannot be inferred from an instant); such claims keep abstaining.

Every successful resolution updates the claim row and emits one
``relative_time_resolved`` event carrying the full provenance (which
source, which id, which timestamp, which cue). Failures resolve nothing
and change nothing — the abstention path is untouched.

Public API:
    extract_relative_anchor(statement)      -> RelativeAnchor | None
    resolve_relative_time(case_id, anchor)  -> Resolution | None
    resolve_case_relative_claims(case_id)   -> list[Resolution]
    attempt_lazy_resolution(claim)          -> bool   (memoized, for the gate)
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from db.connection import get_pool
from case_engine import _emit_event

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Anchor extraction
# ---------------------------------------------------------------------------

_LOWER_BOUND_CUES = (
    "after", "since", "following", "post",
)
_UPPER_BOUND_CUES = (
    "before", "until", "by", "prior to", "pre",
)
# 'during' / 'rollout' style window cues are detected but not resolved.
_WINDOW_CUES = ("during", "amid")

_CUE_RE = re.compile(
    r"\b(after|before|since|until|by|during|following|prior\s+to|post-|pre-)\b",
    re.IGNORECASE,
)

_STOPWORDS = frozenset({
    "the", "a", "an", "this", "that", "these", "those", "our", "its",
    "last", "next", "recent", "first", "second", "new", "old",
    "was", "is", "were", "been", "had", "has", "have",
    "and", "or", "but", "of", "to", "in", "on", "at", "for", "with",
    "we", "they", "it", "he", "she", "you", "i",
})

_MAX_ANCHOR_WORDS = 3
# Minimum length for a usable anchor token (filters 'by x' fragments).
_MIN_ANCHOR_LEN = 4


@dataclass(frozen=True)
class RelativeAnchor:
    """A relative-time reference parsed out of a claim statement."""
    cue: str                 # the matched cue word ('after', 'prior to', ...)
    direction: str           # 'lower' | 'upper' | 'window'
    anchor: str              # the noun phrase the time hangs off ('rollback')
    statement_snippet: str   # for provenance in events and logs


@dataclass(frozen=True)
class Resolution:
    """One resolved relative-time reference (full provenance)."""
    claim_id: str
    anchor: RelativeAnchor
    resolved_at: datetime
    source_kind: str         # 'claim' | 'evidence' | 'action'
    source_id: str
    matched_text: str        # the content fragment that named the anchor
    new_valid_from: Optional[datetime] = None
    new_valid_until: Optional[datetime] = None

    @property
    def direction(self) -> str:
        return self.anchor.direction


def extract_relative_anchor(statement: str) -> Optional[RelativeAnchor]:
    """Parse the FIRST relative-time cue + its anchor noun phrase.

    Deterministic, conservative: returns None when no cue is present or
    when no content word follows the cue (nothing to resolve against).
    The anchor is 1..3 consecutive non-stopword tokens, lowercased.
    """
    if not statement:
        return None
    match = _CUE_RE.search(statement)
    if not match:
        return None
    cue = re.sub(r"\s+", " ", match.group(1).lower())
    # Normalize 'prior to' / hyphenated variants into a canonical token.
    canonical = cue.replace("prior to", "before").replace("-", "")
    direction = (
        "lower" if canonical in _LOWER_BOUND_CUES
        else "upper" if canonical in _UPPER_BOUND_CUES
        else "window"
    )
    tail = statement[match.end():]
    tokens = [t.strip(".,;:!?\"'()[]") for t in tail.split()]
    content: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if not low or low in _STOPWORDS:
            if content:
                break  # stop at the first stopword AFTER content started
            continue
        if not low.isalnum() and not low.replace("-", "").isalnum():
            break
        content.append(low)
        if len(content) >= _MAX_ANCHOR_WORDS:
            break
    content = [c for c in content if len(c) >= _MIN_ANCHOR_LEN or len(content) > 1]
    if not content:
        return None
    anchor_phrase = " ".join(content)
    if len(anchor_phrase) < _MIN_ANCHOR_LEN:
        return None
    return RelativeAnchor(
        cue=cue,
        direction=direction,
        anchor=anchor_phrase,
        statement_snippet=statement[max(0, match.start()):match.start() + 90],
    )


# ---------------------------------------------------------------------------
# Resolution against case state
# ---------------------------------------------------------------------------

def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower())


def _anchor_variants(anchor: str) -> list[str]:
    """Punctuation-tolerant forms of the anchor for SQL matching.

    'index rebuild' must match 'index-rebuild', 'index_rebuild' and
    'Index Rebuild' in targets, file paths and content.
    """
    compact = re.sub(r"[\s\-_]+", "", anchor)
    spaced = re.sub(r"[\s\-_]+", " ", anchor)
    out = [spaced]
    if compact and compact != spaced:
        out.append(compact)
    hyphen = spaced.replace(" ", "-")
    if hyphen != spaced and hyphen not in out:
        out.append(hyphen)
    underscore = spaced.replace(" ", "_")
    if underscore != spaced and underscore not in out:
        out.append(underscore)
    return out


async def _search_claims(case_id: str, anchor: str) -> Optional[tuple[str, str, datetime]]:
    """A claim that names the anchor AND carries explicit time bounds."""
    pool = await get_pool()
    if pool is None:
        return None
    async with pool.acquire() as conn:
        for variant in _anchor_variants(anchor):
            rows = await conn.fetch(
                """
                SELECT claim_id, statement, valid_from, valid_until
                FROM claims
                WHERE case_id = $1
                  AND status = 'ACTIVE'
                  AND (valid_from IS NOT NULL OR valid_until IS NOT NULL)
                  AND statement ILIKE '%' || $2 || '%'
                ORDER BY created_at DESC
                LIMIT 5
                """,
                case_id, variant,
            )
            for row in rows:
                haystack = _norm(row["statement"])
                if anchor in haystack and not _CUE_RE.search(row["statement"] or ""):
                    t = row["valid_until"] or row["valid_from"]
                    if t is not None:
                        return row["claim_id"], row["statement"], t
    return None


async def _search_evidence(case_id: str, anchor: str) -> Optional[tuple[str, str, datetime]]:
    """Evidence whose content names the anchor and carries observed_at."""
    pool = await get_pool()
    if pool is None:
        return None
    async with pool.acquire() as conn:
        for variant in _anchor_variants(anchor):
            rows = await conn.fetch(
                """
                SELECT evidence_id, content, observed_at
                FROM evidence
                WHERE case_id = $1
                  AND status = 'ACTIVE'
                  AND observed_at IS NOT NULL
                  AND content ILIKE '%' || $2 || '%'
                ORDER BY observed_at DESC
                LIMIT 5
                """,
                case_id, variant,
            )
            for row in rows:
                if anchor in _norm(row["content"][:4000]):
                    return row["evidence_id"], row["content"][:200], row["observed_at"]
    return None


async def _search_actions(case_id: str, anchor: str) -> Optional[tuple[str, str, datetime]]:
    """An action whose target names the anchor (executed or completed).

    A failed action still tells us when the named thing was worked on,
    but 'executed'/'completed' mean the outcome was real; prefer those.
    """
    pool = await get_pool()
    if pool is None:
        return None
    async with pool.acquire() as conn:
        for variant in _anchor_variants(anchor):
            rows = await conn.fetch(
                """
                SELECT action_id, target, completed_at, created_at, status
                FROM actions
                WHERE case_id = $1
                  AND status IN ('completed', 'failed')
                  AND target IS NOT NULL
                  AND target ILIKE '%' || $2 || '%'
                ORDER BY COALESCE(completed_at, created_at) DESC
                LIMIT 5
                """,
                case_id, variant,
            )
            for row in rows:
                t = row["completed_at"] or row["created_at"]
                if t is not None:
                    return row["action_id"], row["target"], t
    return None


async def resolve_relative_time(
    case_id: str, anchor: RelativeAnchor
) -> Optional[Resolution]:
    """Try to recover the anchor event's timestamp from the case itself.

    Tries claims -> evidence -> actions (most authoritative first: a claim
    with explicit bounds is a pinned statement; evidence is raw
    observation; an action target is the weakest name match).
    Returns a Resolution with the bound that the cue's direction sets,
    or None when nothing in the case names the anchor with a timestamp.
    """
    if anchor.direction == "window":
        # A window cannot be inferred from an instant; keep abstaining.
        return None
    for kind, searcher in (
        ("claim", _search_claims),
        ("evidence", _search_evidence),
        ("action", _search_actions),
    ):
        try:
            hit = await searcher(case_id, anchor.anchor)
        except Exception as exc:  # DB hiccup must never break the gate
            logger.debug("temporal resolution %s search failed: %s", kind, exc)
            continue
        if hit is None:
            continue
        source_id, matched_text, t = hit
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return Resolution(
            claim_id="",  # filled by the caller
            anchor=anchor,
            resolved_at=datetime.now(timezone.utc),
            source_kind=kind,
            source_id=source_id,
            matched_text=matched_text,
            new_valid_from=t if anchor.direction == "lower" else None,
            new_valid_until=t if anchor.direction == "upper" else None,
        )
    return None


# ---------------------------------------------------------------------------
# Applying resolutions
# ---------------------------------------------------------------------------

async def _apply_resolution(res: Resolution, case_id: Optional[str] = None) -> None:
    """Write the resolved bound to the claim row + emit the event."""
    pool = await get_pool()
    if pool is None:
        return
    async with pool.acquire() as conn:
        # Preserve any pre-existing opposite bound (a claim may already
        # carry the other side of its window).
        await conn.execute(
            """
            UPDATE claims
            SET valid_from = COALESCE(valid_from, $2),
                valid_until = COALESCE(valid_until, $3),
                updated_at = $4
            WHERE claim_id = $1
            """,
            res.claim_id, res.new_valid_from, res.new_valid_until,
            datetime.now(timezone.utc),
        )
    resolved_case_id = case_id or (await _claim_case_id(res.claim_id) if res.claim_id else "")
    await _emit_event(
        resolved_case_id,
        "relative_time_resolved",
        {
            "claim_id": res.claim_id,
            "cue": res.anchor.cue,
            "direction": res.anchor.direction,
            "anchor": res.anchor.anchor,
            "snippet": res.anchor.statement_snippet,
            "source_kind": res.source_kind,
            "source_id": res.source_id,
            "matched_text": res.matched_text,
            "new_valid_from": res.new_valid_from.isoformat() if res.new_valid_from else None,
            "new_valid_until": res.new_valid_until.isoformat() if res.new_valid_until else None,
        },
    )


async def _claim_case_id(claim_id: str) -> str:
    pool = await get_pool()
    if pool is None:
        return ""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT case_id FROM claims WHERE claim_id = $1", claim_id
        ) or ""


async def resolve_case_relative_claims(case_id: str, limit: int = 50) -> list[Resolution]:
    """Resolve every ACTIVE claim in the case that has a cue + no bounds.

    Bounded by ``limit`` (default 50) so a pathological case cannot turn
    into an unbounded scan; claims already carrying both bounds are
    skipped; window cues are skipped. Each successful resolution is one
    UPDATE + one event. Idempotent: a resolved claim has bounds and is
    therefore no longer a candidate on the next call.
    """
    pool = await get_pool()
    if pool is None:
        return []
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT claim_id, statement FROM claims
            WHERE case_id = $1 AND status = 'ACTIVE'
              AND valid_from IS NULL AND valid_until IS NULL
            ORDER BY created_at ASC
            LIMIT $2
            """,
            case_id, limit,
        )
    out: list[Resolution] = []
    for row in rows:
        anchor = extract_relative_anchor(row["statement"] or "")
        if anchor is None:
            continue
        res = await resolve_relative_time(case_id, anchor)
        if res is None:
            continue
        res = Resolution(
            claim_id=row["claim_id"], anchor=anchor, resolved_at=res.resolved_at,
            source_kind=res.source_kind, source_id=res.source_id,
            matched_text=res.matched_text,
            new_valid_from=res.new_valid_from, new_valid_until=res.new_valid_until,
        )
        await _apply_resolution(res, case_id=case_id)
        _LAZY_MEMO[row["claim_id"]] = True
        out.append(res)
    return out


# ---------------------------------------------------------------------------
# Lazy resolution for the contradiction gate (memoized per claim)
# ---------------------------------------------------------------------------

_LAZY_MEMO: dict[str, bool] = {}
_LAZY_LOCK = asyncio.Lock()
_LAZY_MEMO_MAX = 4096


def invalidate_temporal_memo() -> None:
    """Clear negative/stale lazy-resolution cache when new evidence/claims arrive."""
    _LAZY_MEMO.clear()


async def attempt_lazy_resolution(claim) -> bool:
    """Try once to resolve a claim's relative time; memoize the outcome.

    Called by the contradiction gate right before it would abstain: if
    the anchor is recoverable, the claim's in-memory bounds are set and
    the caller re-runs the comparison; if not, the abstention stands.
    Memoized per claim_id so repeated pair scans do not re-query: a
    claim that failed resolution once keeps abstaining until new
    evidence arrives (the memo is per-process and small by design).
    """
    claim_id = getattr(claim, "claim_id", None)
    if not claim_id:
        return False
    async with _LAZY_LOCK:
        if claim_id in _LAZY_MEMO:
            return _LAZY_MEMO[claim_id]
        ok = False
        try:
            anchor = extract_relative_anchor(claim.statement or "")
            if anchor is not None and anchor.direction != "window":
                res = await resolve_relative_time(claim.case_id, anchor)
                if res is not None:
                    res = Resolution(
                        claim_id=claim_id, anchor=anchor, resolved_at=res.resolved_at,
                        source_kind=res.source_kind, source_id=res.source_id,
                        matched_text=res.matched_text,
                        new_valid_from=res.new_valid_from,
                        new_valid_until=res.new_valid_until,
                    )
                    await _apply_resolution(res, case_id=getattr(claim, "case_id", None))
                    # Mutate the caller's in-memory claim so the re-check
                    # sees the resolved bounds (Claim is a pydantic model;
                    # assignment is allowed — validate_assignment off).
                    try:
                        if res.new_valid_from is not None:
                            claim.valid_from = res.new_valid_from
                        if res.new_valid_until is not None:
                            claim.valid_until = res.new_valid_until
                    except Exception:
                        pass  # frozen model: the DB is still updated
                    ok = True
        except Exception as exc:
            logger.debug("lazy temporal resolution failed for %s: %s", claim_id, exc)
            ok = False
        if len(_LAZY_MEMO) >= _LAZY_MEMO_MAX:
            _LAZY_MEMO.clear()
        _LAZY_MEMO[claim_id] = ok
        return ok
