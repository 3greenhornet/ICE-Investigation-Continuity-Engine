# hari/engine/memory.py
import os
import uuid
import logging
from typing import List, Optional, Dict
from datetime import datetime
import numpy as np
from google import genai
from google.genai import types
from models.memory_event import MemoryEvent
import math

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-2")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
_genai_client = None

def get_genai_client():
    global _genai_client
    if _genai_client is None:
        _genai_client = genai.Client(api_key=GEMINI_API_KEY)
    return _genai_client

def _coerce_embedding(value) -> Optional[List[float]]:
    if value is None:
        return None
    if isinstance(value, list):
        return value
    return list(value)


# Embedding backend (one per database — vectors from different models are not
# comparable, so there is deliberately NO silent fallback between them):
#   local  (default) sentence-transformers, BAAI/bge-base-en-v1.5, 768-d,
#          free, offline, no quota;
#   gemini           Google's gemini-embedding API (EMBEDDING_MODEL), 768-d.
# Switching backend on an existing database: run scripts/reembed_evidence.py.
EMBEDDING_BACKEND = os.getenv("EMBEDDING_BACKEND", "local").strip().lower()
LOCAL_EMBEDDING_MODEL = os.getenv("LOCAL_EMBEDDING_MODEL", "BAAI/bge-base-en-v1.5")
EMBEDDING_DIM = 768
_local_model = None
_local_lock = None


def _cap_torch_threads() -> None:
    """Keep the local embedder from taking every core (ICE_TORCH_THREADS, default 2; 0 = no cap).

    Torch defaults to one intra-op thread per core. On an 8-core laptop that saturated the CPU while
    the autopilot embedded text, and the API's /health took up to 10 s (2026-12-07).
    """
    n = int(os.getenv("ICE_TORCH_THREADS", "2") or 0)
    if n <= 0:
        return
    try:
        import torch

        if torch.get_num_threads() > n:
            torch.set_num_threads(n)
    except Exception as exc:  # torch missing or already in a parallel region: run uncapped
        logger.debug("torch thread cap skipped: %s", exc)


def _get_local_model():
    global _local_model, _local_lock
    import threading

    if _local_lock is None:
        _local_lock = threading.Lock()
    with _local_lock:
        if _local_model is None:
            from sentence_transformers import SentenceTransformer

            _cap_torch_threads()

            _local_model = SentenceTransformer(LOCAL_EMBEDDING_MODEL, device="cpu")
            dim = (getattr(_local_model, "get_embedding_dimension", None)
                   or _local_model.get_sentence_embedding_dimension)()
            if dim != EMBEDDING_DIM:
                raise RuntimeError(f"{LOCAL_EMBEDDING_MODEL} has {dim} dimensions; evidence.embedding is vector(768)")
    return _local_model


def embed_local_sync(texts: List[str]) -> List[List[float]]:
    model = _get_local_model()
    vecs = model.encode([t[:8000] for t in texts], normalize_embeddings=True, batch_size=16,
                        show_progress_bar=False)
    return [v.astype(np.float32).tolist() for v in vecs]


def embedding_backend_name() -> str:
    return f"local:{LOCAL_EMBEDDING_MODEL}" if EMBEDDING_BACKEND != "gemini" else f"gemini:{EMBEDDING_MODEL}"


async def embed(text: str) -> List[float]:
    if EMBEDDING_BACKEND != "gemini":
        import asyncio

        if _local_model is None:
            # Import sentence_transformers/sklearn/pyarrow on the main thread before
            # spawning worker threads (avoids Python 3.14 Windows pyarrow C-init crash).
            import sentence_transformers  # noqa: F401
        return (await asyncio.to_thread(embed_local_sync, [text]))[0]
    client = get_genai_client()
    response = await client.aio.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=768),
    )
    return response.embeddings[0].values

async def store_memory(event: MemoryEvent) -> None:
    from db.connection import get_pool
    pool = await get_pool()
    if pool is None:
        return
    embedding = await embed(event.content)
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO memories (id, session_id, turn_number, role, content, event_type,
                                thematic_tags, significance, meaning_summary, embedding, created_at,
                                usage_count, last_retrieved_turn, explanatory_power,
                                valence, arousal)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16)
        """, event.id, event.session_id, event.turn_number,
            event.role, event.content, event.event_type,
            event.thematic_tags, event.significance,
            event.meaning_summary, embedding,
            event.created_at,
            event.usage_count, event.last_retrieved_turn, event.explanatory_power,
            event.valence, event.arousal)

async def retrieve_similar(
    query: str,
    session_id: str,
    limit: int = 5,
    threshold: float = 0.65,
    recency_weight: float = 0.2,
    significance_weight: float = 0.2
) -> List[MemoryEvent]:
    from db.connection import get_pool
    pool = await get_pool()
    if pool is None:
        return []
        # Guard: empty or whitespace-only queries cannot be embedded
    if not query or not query.strip():
        return []
    
    query_emb = await embed(query)
    max_turn = await pool.fetchval(
        "SELECT COALESCE(MAX(turn_number),0) FROM memories WHERE session_id=$1", session_id
    ) or 1
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT id, session_id, turn_number, role, content, event_type,
                   thematic_tags, significance, meaning_summary, created_at,usage_count, last_retrieved_turn, explanatory_power ,
                   1 - (embedding <=> $1) AS similarity
            FROM memories
            WHERE session_id = $2
              AND 1 - (embedding <=> $1) > $3
            ORDER BY similarity DESC
            LIMIT $4
            """, query_emb, session_id, threshold, limit*2)
    scored = []
    for r in rows:
        similarity = r["similarity"]
        recency_norm = (max_turn - r["turn_number"]) / max_turn
        recency_score = 1 - recency_norm
        significance = r["significance"]
        final_score = (similarity * (1 - recency_weight - significance_weight) +
                       recency_score * recency_weight +
                       significance * significance_weight)
        scored.append((final_score, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:limit]
    results = []
    for _, r in top:
        emb_value = r.get("embedding")

        results.append(MemoryEvent(
            id=r["id"], session_id=r["session_id"], turn_number=r["turn_number"],
            role=r["role"], content=r["content"], event_type=r["event_type"],
            thematic_tags=r["thematic_tags"], significance=r["significance"],
            meaning_summary=r["meaning_summary"], created_at=r["created_at"],
            embedding=emb_value   # will be None if not present
        ))
    return results

# Inside engine/memory.py, add or replace retrieve_candidates:

async def retrieve_candidates(
    query: str,
    session_id: str,
    limit: int = 25,
    similarity_threshold: float = 0.6
) -> List[MemoryEvent]:
    """
    Retrieve memory candidates for workspace competition.
    Uses pgvector cosine similarity, returns up to `limit` results.
    """
    from db.connection import get_pool
    pool = await get_pool()
    if pool is None:
        return []
    query_embedding = await embed(query)

    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT id, session_id, turn_number, role, content, event_type,
                   thematic_tags, significance, meaning_summary, embedding,
                   created_at, usage_count, last_retrieved_turn, explanatory_power,
                   1 - (embedding <=> $1) AS similarity
            FROM memories
            WHERE session_id = $2 AND embedding IS NOT NULL
              AND 1 - (embedding <=> $1) > $3
            ORDER BY similarity DESC
            LIMIT $4
            """, query_embedding, session_id, similarity_threshold, limit)
    memories = []
    for row in rows:
        embedding_value = _coerce_embedding(row["embedding"])

        mem = MemoryEvent(
            id=row["id"],
            session_id=row["session_id"],
            turn_number=row["turn_number"],
            role=row["role"],
            content=row["content"],
            event_type=row["event_type"],
            thematic_tags=row["thematic_tags"],
            significance=row["significance"],
            meaning_summary=row["meaning_summary"],
            embedding=embedding_value,  # now a list or None
            created_at=row["created_at"],
            usage_count=row.get("usage_count", 0),
            last_retrieved_turn=row.get("last_retrieved_turn", 0),
            explanatory_power=row.get("explanatory_power", 0.5),
        )
        memories.append(mem)
    return memories

async def increment_memory_usage(memory_ids: List[str], current_turn: int) -> None:
    from db.connection import get_pool
    if not memory_ids:
        return
    pool = await get_pool()
    if pool is None:
        return
    async with pool.acquire() as conn:
        await conn.execute("""
            UPDATE memories
            SET usage_count = usage_count + 1,
                last_retrieved_turn = $2,
                significance = LEAST(1.0, significance + 0.005)
            WHERE id = ANY($1::text[])
        """, memory_ids, current_turn)


def compute_actr_base_level_activation(
    usage_count: int,
    turns_since_last_retrieval: int,
    decay_rate: float = 0.5
) -> float:
    if usage_count <= 0:
        return -10.0
    t = max(1, turns_since_last_retrieval)
    base_activation = math.log(usage_count / (1.0 - decay_rate)) - (decay_rate * math.log(t))
    return base_activation


def compute_full_actr_activation(
    memory_item,
    current_turn: int,
    query_embedding: list,
    decay_d: float = 0.5,
    mismatch_penalty_P: float = 1.0,
    noise_s: float = 0.25
) -> float:
    time_since_last = max(current_turn - memory_item.turn_number, 0.001)
    B_i = math.log((memory_item.usage_count + 1) / (time_since_last ** decay_d))

    mem_vec = memory_item.embedding
    if mem_vec is not None and query_embedding is not None:
        m_vec = np.array(mem_vec)
        q_vec = np.array(query_embedding)
        sim = np.dot(m_vec, q_vec) / (np.linalg.norm(m_vec) * np.linalg.norm(q_vec) + 1e-9)
        partial = mismatch_penalty_P * (float(sim) - 1.0)
    else:
        partial = 0.0

    noise = np.random.gumbel(0, noise_s) if noise_s > 0 else 0.0
    return B_i + partial + noise


def compute_somatic_bonus(
    current_valence: float,
    current_arousal: float,
    memory_valence: float,
    memory_arousal: float
) -> float:
    distance_sq = (current_valence - memory_valence)**2 + (current_arousal - memory_arousal)**2
    concordance = math.exp(-distance_sq / (2 * 0.5**2))
    return 0.8 * math.log(concordance + 1e-5)


async def retrieve_candidates_hybrid(
    query: str,
    session_id: str,
    current_turn: int,
    state_drives: Dict[str, float],
    limit: int = 35,
    vector_weight: float = 0.5,
    keyword_weight: float = 0.3,
    recency_weight: float = 0.2
) -> List[MemoryEvent]:
    """
    Executes a unified vector + BM25 keyword + recency candidate search.
    Returns up to `limit` candidates with computed scores.
    """
    if not query or not query.strip():
        return []
    from db.connection import get_pool
    pool = await get_pool()
    if pool is None:
        return []

    query_embedding = await embed(query)

    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT id, session_id, turn_number, role, content, event_type,
                   thematic_tags, significance, meaning_summary,
                   usage_count, last_retrieved_turn, explanatory_power, created_at,
                   valence, arousal, embedding,
                   (1 - (embedding <=> $1)) AS vector_similarity,
                   ts_rank_cd(text_search_vector, plainto_tsquery('english', $2)) AS keyword_score
            FROM memories
            WHERE session_id = $3 AND embedding IS NOT NULL
              AND (
                1 - (embedding <=> $1) > 0.3
                OR text_search_vector @@ plainto_tsquery('english', $2)
              )
            ORDER BY vector_similarity DESC
            LIMIT $4
        """, query_embedding, query, session_id, limit)

    candidates: List[MemoryEvent] = []

    for row in rows:
        raw_embedding = row["embedding"]
        embedding_value = None
        if raw_embedding is not None:
            # pgvector returns a Vector object. It supports numpy-style
            # conversion but not list(). Use np.asarray to get a plain array,
            # then tolist() for a Python list of floats.
            try:
                embedding_value = np.asarray(raw_embedding, dtype=np.float32).tolist()
            except Exception:
                try:
                    embedding_value = list(map(float, raw_embedding))
                except Exception:
                    embedding_value = None

        mem = MemoryEvent(
            id=row["id"],
            session_id=row["session_id"],
            turn_number=row["turn_number"],
            role=row["role"],
            content=row["content"],
            event_type=row["event_type"],
            thematic_tags=row["thematic_tags"] or [],
            significance=row["significance"],
            meaning_summary=row["meaning_summary"],
            embedding=embedding_value,
            created_at=row["created_at"],
            usage_count=row["usage_count"],
            last_retrieved_turn=row["last_retrieved_turn"],
            explanatory_power=row["explanatory_power"]
        )

        v_sim_raw = row["vector_similarity"]
        if isinstance(v_sim_raw, np.ndarray):
            v_sim = float(v_sim_raw.item())
        else:
            v_sim = float(v_sim_raw or 0.0)
        v_sim = max(0.0, v_sim)
        k_score = min(1.0, (row["keyword_score"] or 0.0) / 10.0)

        turn_delta = max(0, current_turn - mem.turn_number)
        recency_score = math.exp(-0.015 * turn_delta)

        base_score = (
            (v_sim * vector_weight) +
            (k_score * keyword_weight) +
            (recency_score * recency_weight)
        )

        # P0 fix C (ICE spec Part 1 §8.3): the dead drive-based boost block that
        # was computed here but never added to computed_score has been removed.

        actr_score = compute_full_actr_activation(
            mem, current_turn, query_embedding, decay_d=0.5, noise_s=0.25
        )
        somatic_bonus = compute_somatic_bonus(
            state_drives.get("valence", 0.0),
            state_drives.get("arousal", 0.0),
            row.get("valence", 0.0),
            row.get("arousal", 0.0)
        )
        mem.computed_score = base_score + (actr_score * 0.1) + somatic_bonus
        candidates.append(mem)

    candidates.sort(key=lambda x: x.computed_score, reverse=True)
    return candidates



async def retrieve_multi_source(
    session_id: str,
    current_turn: int,
    event_text: str,
    active_thought_texts: List[str],
    active_question_texts: List[str],
    per_source_limit: int = 8,
) -> List[MemoryEvent]:
    """Merge event, endogenous, question, keyword, and recency retrieval streams."""
    import asyncio
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return []

    async def vector_search(text: str) -> List[MemoryEvent]:
        if not text or not text.strip():
            return []
        try:
            embedding = await embed(text)
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT id, session_id, turn_number, role, content, event_type,
                           thematic_tags, significance, meaning_summary,
                           usage_count, last_retrieved_turn, explanatory_power,
                           created_at, 1 - (embedding <=> $1) AS similarity
                    FROM memories
                    WHERE session_id = $2 AND embedding IS NOT NULL
                      AND 1 - (embedding <=> $1) > 0.30
                    ORDER BY similarity DESC LIMIT $3
                    """,
                    embedding,
                    session_id,
                    per_source_limit,
                )
        except Exception as error:
            logger.warning("Vector retrieval stream failed: %s", error)
            return []
        results = []
        for row in rows:
            memory = MemoryEvent(
                id=row["id"], session_id=row["session_id"], turn_number=row["turn_number"],
                role=row["role"], content=row["content"], event_type=row["event_type"],
                thematic_tags=row["thematic_tags"] or [], significance=row["significance"],
                meaning_summary=row["meaning_summary"], created_at=row["created_at"],
                usage_count=row["usage_count"] or 0,
                last_retrieved_turn=row["last_retrieved_turn"] or 0,
                explanatory_power=row["explanatory_power"] or 0.5,
            )
            memory.computed_score = float(row["similarity"] or 0.0)
            results.append(memory)
        return results

    async def keyword_search(text: str) -> List[MemoryEvent]:
        if not text or not text.strip():
            return []
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT id, session_id, turn_number, role, content, event_type,
                           thematic_tags, significance, meaning_summary,
                           usage_count, last_retrieved_turn, explanatory_power,
                           created_at, ts_rank_cd(text_search_vector,
                           plainto_tsquery('english', $2)) AS keyword_score
                    FROM memories
                    WHERE session_id = $1
                      AND text_search_vector @@ plainto_tsquery('english', $2)
                    ORDER BY keyword_score DESC LIMIT $3
                    """,
                    session_id,
                    text,
                    per_source_limit,
                )
        except Exception as error:
            logger.warning("Keyword retrieval stream failed: %s", error)
            return []
        results = []
        for row in rows:
            memory = MemoryEvent(
                id=row["id"], session_id=row["session_id"], turn_number=row["turn_number"],
                role=row["role"], content=row["content"], event_type=row["event_type"],
                thematic_tags=row["thematic_tags"] or [], significance=row["significance"],
                meaning_summary=row["meaning_summary"], created_at=row["created_at"],
                usage_count=row["usage_count"] or 0,
                last_retrieved_turn=row["last_retrieved_turn"] or 0,
                explanatory_power=row["explanatory_power"] or 0.5,
            )
            memory.computed_score = min(1.0, float(row["keyword_score"] or 0.0))
            results.append(memory)
        return results

    texts = []
    if event_text and event_text.strip():
        texts.extend((vector_search(event_text), keyword_search(event_text)))
    if active_thought_texts:
        joined = " ; ".join(text for text in active_thought_texts[:4] if text and text.strip())
        if joined:
            texts.append(vector_search(joined))
    if active_question_texts:
        joined = " ; ".join(text for text in active_question_texts[:4] if text and text.strip())
        if joined:
            texts.append(vector_search(joined))

    groups = await asyncio.gather(*texts) if texts else []
    merged: Dict[str, MemoryEvent] = {}
    for group in groups:
        for memory in group:
            current = merged.get(memory.id)
            if current is None or memory.computed_score > current.computed_score:
                merged[memory.id] = memory

    async with pool.acquire() as conn:
        recent_rows = await conn.fetch(
            """
            SELECT id, session_id, turn_number, role, content, event_type,
                   thematic_tags, significance, meaning_summary, usage_count,
                   last_retrieved_turn, explanatory_power, created_at
            FROM memories WHERE session_id = $1
            ORDER BY turn_number DESC LIMIT $2
            """,
            session_id,
            per_source_limit,
        )
    for row in recent_rows:
        if row["id"] in merged:
            continue
        memory = MemoryEvent(
            id=row["id"], session_id=row["session_id"], turn_number=row["turn_number"],
            role=row["role"], content=row["content"], event_type=row["event_type"],
            thematic_tags=row["thematic_tags"] or [], significance=row["significance"],
            meaning_summary=row["meaning_summary"], created_at=row["created_at"],
            usage_count=row["usage_count"] or 0,
            last_retrieved_turn=row["last_retrieved_turn"] or 0,
            explanatory_power=row["explanatory_power"] or 0.5,
            computed_score=0.30,
        )
        merged[memory.id] = memory
    return list(merged.values())


async def get_memory_by_id(memory_id: str) -> Optional[MemoryEvent]:
    """Fetch a memory by ID. Used for expanding hooks."""
    from db.connection import get_pool
    pool = await get_pool()
    if not pool:
        return None
    
    try:
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM memories WHERE id = $1", memory_id)
            if row:
                return MemoryEvent(
                    id=row["id"],
                    session_id=row["session_id"],
                    turn_number=row["turn_number"],
                    role=row["role"],
                    content=row["content"],
                    event_type=row.get("event_type"),
                    thematic_tags=row.get("thematic_tags") or [],
                    significance=row.get("significance", 0.5),
                    meaning_summary=row.get("meaning_summary"),
                    embedding=row.get("embedding"),
                    created_at=row["created_at"],
                    usage_count=row.get("usage_count", 0),
                    last_retrieved_turn=row.get("last_retrieved_turn", 0),
                    explanatory_power=row.get("explanatory_power", 0.5)
                )
    except Exception as e:
        logger.error(f"Failed to fetch memory {memory_id}: {e}")
        return None


async def ensure_memories_table():
    """Table already created manually – do nothing."""
    pass