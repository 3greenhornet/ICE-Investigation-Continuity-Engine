"""case_engine/knowledge.py — the one knowledge index (PLAN.md §5.0 item 2).

"Paper cards, code cards, insights and lessons in one card format, each
pointing at its home store (library.db row, repointel symbol/file:line,
ICE claim id). The index references; it does not copy."

Kinds: insight / lesson / pattern / interest / paper_card / code_card.
(pattern and interest are written by case_engine.consolidation_laws —
the Hari ecology transformation chain; lesson likewise.)

Dedupe (§5.0 item 5): key = (source, content hash, extractor version).
``record_card`` upserts on the key and bumps ``seen_count`` instead of
duplicating — the evidence-coalescing contract applied to knowledge.

Memory read path (§5.0 item 3): ``recall_for_need`` is what consult,
self-exam, synthesis and discovery call BEFORE any LLM, so ICE adds
what it knows instead of asking from zero.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Optional

from case_engine import _emit_event
from case_engine.exceptions import DatabaseUnavailableError
from db.connection import get_pool

KINDS = frozenset(
    {"insight", "lesson", "pattern", "interest", "paper_card", "code_card"}
)
_CARD_STATUSES = frozenset({"active", "superseded"})
_STOPWORDS = frozenset(
    "a an the and or of to in on for with without by from at is are was were be "
    "been being this that these those it its as not no do does did can could "
    "should would may might must will shall".split()
)


def content_hash(text: str) -> str:
    """Stable hash of card content (the dedupe identity of the idea)."""
    return hashlib.sha1(re.sub(r"\s+", " ", (text or "").strip().lower()).encode("utf-8")).hexdigest()[:20]


def dedupe_key(source: Optional[str], hash_: str, extractor_version: str = "v0") -> str:
    """§5.0 item 5: the dedupe-before-work key."""
    return f"{source or 'unknown'}|{extractor_version}|{hash_}"


def _tokens(text: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9_\-]{2,}", (text or "").lower())
        if t not in _STOPWORDS
    }


# explicit columns (contract: no SELECT * feeding _row_to_*)
_CARD_COLUMNS = (
    "card_id, kind, title, content, topic, dedupe_key, source, "
    "extractor_version, content_hash, seen_count, home_store, case_id, "
    "status, provenance, created_at, updated_at, "
    "recall_count, last_recalled_at"
)


def _row_to_card(row) -> dict[str, Any]:
    d = dict(row)
    for k in ("home_store", "provenance"):
        v = d.get(k)
        if isinstance(v, str):
            try:
                d[k] = json.loads(v)
            except (TypeError, ValueError):
                d[k] = {}
    for k in ("created_at", "updated_at", "last_recalled_at"):
        if hasattr(d.get(k), "isoformat"):
            d[k] = d[k].isoformat()
    return d


async def record_card(
    kind: str,
    title: str,
    content: str,
    topic: Optional[str] = None,
    source: Optional[str] = None,
    extractor_version: str = "v0",
    home_store: Optional[dict[str, str]] = None,
    case_id: Optional[str] = None,
    provenance: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Record one knowledge card (or coalesce a duplicate: seen_count++).

    Postconditions: knowledge_cards row + knowledge_card_recorded event
    (new cards only — a coalesced sighting is a bump, not a new card;
    pattern/interest/lesson kinds emit their own events from
    consolidation_laws and are exempt here to avoid double events).
    """
    if kind not in KINDS:
        raise ValueError(f"Invalid card kind: {kind}")
    if not title or not title.strip():
        raise ValueError("title must be non-empty")
    if not content or not content.strip():
        raise ValueError("content must be non-empty")

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    hash_ = content_hash(content)
    key = dedupe_key(source, hash_, extractor_version)
    now = datetime.now(timezone.utc)

    async with pool.acquire() as conn:
        async with conn.transaction():
            existing = await conn.fetchrow(
                "SELECT card_id, seen_count FROM knowledge_cards WHERE dedupe_key = $1",
                key,
            )
            if existing:
                await conn.execute(
                    "UPDATE knowledge_cards SET seen_count = seen_count + 1, "
                    "updated_at = $2 WHERE card_id = $1",
                    existing["card_id"], now,
                )
                row = await conn.fetchrow(
                    "SELECT " + _CARD_COLUMNS + " FROM knowledge_cards WHERE card_id = $1",
                    existing["card_id"],
                )
                out = _row_to_card(row)
                out["duplicate_of"] = existing["card_id"]
                return out

            card_id = f"kc_{hashlib.sha1(f'{now.isoformat()}|{key}'.encode()).hexdigest()[:14]}"
            await conn.execute(
                """
                INSERT INTO knowledge_cards (
                    card_id, kind, title, content, topic, dedupe_key, source,
                    extractor_version, content_hash, home_store, case_id,
                    status, provenance, created_at, updated_at
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb,$11,'active',
                          $12::jsonb,$13,$13)
                """,
                card_id, kind, title.strip(), content.strip(), topic, key,
                source, extractor_version, hash_,
                json.dumps(home_store or {}), case_id,
                json.dumps(provenance or {}), now,
            )
            # case_events.case_id is FK-bound to cases — global cards
            # (case_id None) carry no case event; their audit trail is
            # the card's own provenance chain. pattern/interest/lesson
            # kinds emit their own events from consolidation_laws.
            if case_id and kind not in ("pattern", "interest", "lesson"):
                await _emit_event(
                    case_id, "knowledge_card_recorded",
                    {
                        "card_id": card_id,
                        "kind": kind,
                        "title": title.strip()[:200],
                        "topic": topic,
                        "source": source,
                        "dedupe_key": key,
                    },
                    conn=conn,
                )

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT " + _CARD_COLUMNS + " FROM knowledge_cards WHERE card_id = $1", card_id
        )
    return _row_to_card(row)


async def get_card(card_id: str) -> dict[str, Any]:
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT " + _CARD_COLUMNS + " FROM knowledge_cards WHERE card_id = $1", card_id
        )
    if row is None:
        from case_engine.exceptions import CaseEngineError

        class CardNotFound(CaseEngineError):
            pass

        raise CardNotFound(f"card {card_id} not found")
    return _row_to_card(row)


async def list_cards(
    kind: Optional[str] = None,
    topic: Optional[str] = None,
    case_id: Optional[str] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    pool = await get_pool()
    if pool is None:
        return []
    clauses, args = ["status = 'active'"], []
    if kind:
        args.append(kind)
        clauses.append(f"kind = ${len(args)}")
    if topic:
        args.append(topic)
        clauses.append(f"topic = ${len(args)}")
    if case_id:
        args.append(case_id)
        clauses.append(f"case_id = ${len(args)}")
    args.append(int(limit))
    rows = await pool.fetch(
        "SELECT " + _CARD_COLUMNS + " FROM knowledge_cards WHERE " + " AND ".join(clauses)
        + f" ORDER BY updated_at DESC LIMIT ${len(args)}",
        *args,
    )
    return [_row_to_card(r) for r in rows]


async def open_interests(limit: int = 10) -> list[dict[str, Any]]:
    """Standing interests (CI-1B): global interest cards — the system's
    persistent attention biases. Formed by consolidation Law 4 (>=5 open
    questions on one theme across >=3 cases); read by drives (curiosity
    multiplier), recall ranking (same-topic boost), the case briefing
    (one line) and the generative observer's perspective sampler (CI-2).
    """
    try:
        return await list_cards(kind="interest", limit=limit)
    except Exception:
        return []


def rank_cards_for_need(
    need_text: str,
    cards: list[dict[str, Any]],
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Pure ranking used by recall_for_need (unit-testable, no DB).

    Score = keyword overlap on (title, content, topic) + recency decay
    + helped-provenance boost. Deterministic; ties break by recency.
    """
    need_toks = _tokens(need_text)
    if not need_toks:
        return []
    now = datetime.now(timezone.utc)
    scored: list[tuple[float, dict[str, Any]]] = []
    for c in cards:
        text = " ".join(
            str(c.get(k) or "") for k in ("title", "content", "topic")
        )
        toks = _tokens(text)
        if not toks:
            continue
        overlap = len(need_toks & toks) / max(1, len(need_toks))
        if overlap <= 0:
            continue
        # recency: half-life 14 days on updated_at
        try:
            upd = datetime.fromisoformat(str(c.get("updated_at")))
            if upd.tzinfo is None:
                upd = upd.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (now - upd).total_seconds() / 86400.0)
        except (TypeError, ValueError):
            age_days = 30.0
        recency = 0.5 ** (age_days / 14.0)
        # helped-provenance: cards whose chain shows a helped outcome rank up
        prov = c.get("provenance") or {}
        helped = 1.0 if prov.get("outcome") == "helped" else 0.0
        seen = min(3, int(c.get("seen_count") or 1)) / 3.0  # repetition = robustness, capped
        score = 0.55 * overlap + 0.25 * recency + 0.10 * helped + 0.10 * seen
        # CI-1B: standing interests bias recall toward their theme — a
        # persisted interest is a promise to keep caring about this topic.
        if c.get("kind") == "interest":
            topic_toks = _tokens(str(c.get("topic") or ""))
            topic_overlap = len(need_toks & topic_toks) / max(1, len(need_toks))
            if topic_overlap > 0:
                score += 0.20 * topic_overlap
        scored.append((score, c))
    # highest score first; recency breaks ties deterministically
    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("updated_at") or "")))
    return [c for _, c in scored[:limit]]


async def recall_for_need(
    need_text: str,
    kinds: Optional[list[str]] = None,
    case_id: Optional[str] = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """The memory read path (§5.0 item 3).

    What consult / self-exam / synthesis / discovery call BEFORE the
    LLM: past insights, lessons, decisions and dead ends relevant to
    the need at hand. Never fabricates; returns what the index holds.

    Every recall is now USAGE-TRACKED (migration 033): recall_count /
    last_recalled_at make "stored but never retrieved" measurable by the
    mechanism-map audit — the read path can no longer be invisible.
    """
    pool = await get_pool()
    if pool is None:
        return []
    cards = await list_cards(case_id=None, limit=400)  # index is cross-case by design
    if kinds:
        cards = [c for c in cards if c.get("kind") in set(kinds)]
    if case_id:
        # same-case cards rank first, then cross-case (the index is
        # cross-case by design — a lesson from another case is the point)
        own = [c for c in cards if c.get("case_id") == case_id]
        own_ranked = rank_cards_for_need(need_text, own, limit=limit)
        global_ranked = rank_cards_for_need(need_text, cards, limit=limit)
        seen_ids: set[str] = set()
        out: list[dict[str, Any]] = []
        for c in own_ranked + global_ranked:
            if c.get("card_id") not in seen_ids:
                seen_ids.add(c.get("card_id"))
                out.append(c)
            if len(out) >= limit:
                break
        result = out
    else:
        result = rank_cards_for_need(need_text, cards, limit=limit)
    if result:
        try:
            await _touch_recalled([c["card_id"] for c in result if c.get("card_id")])
        except Exception:
            pass  # tracking must never break the read path
    return result


async def _touch_recalled(card_ids: list[str]) -> None:
    """Bump recall usage on the cards a recall actually returned (033).
    One UPDATE per recall call; idempotent per recall (incrementing by
    definition of a new recall)."""
    if not card_ids:
        return
    pool = await get_pool()
    if pool is None:
        return
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE knowledge_cards SET recall_count = COALESCE(recall_count, 0) + 1, "
            "last_recalled_at = NOW() WHERE card_id = ANY($1::text[])",
            card_ids,
        )


async def supersede_card(card_id: str, superseded_by: Optional[str] = None) -> dict[str, Any]:
    """Mark a card superseded (knowledge is revised, never deleted)."""
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    now = datetime.now(timezone.utc)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE knowledge_cards SET status = 'superseded', updated_at = $2, "
            "provenance = jsonb_set(provenance, '{superseded_by}', to_jsonb($3::text)) "
            "WHERE card_id = $1 RETURNING *",
            card_id, now, superseded_by or "",
        )
    if row is None:
        from case_engine.exceptions import CaseEngineError

        class CardNotFound(CaseEngineError):
            pass

        raise CardNotFound(f"card {card_id} not found")
    return _row_to_card(row)
