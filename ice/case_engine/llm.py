"""case_engine/llm.py — single source of truth for every LLM call in ICE.

Owner: ICE foundation (spec Part 2 §1; circuit breaker spec Part 4 §20.1).
Purpose: structured JSON extraction with a strict provider fallback chain,
    robust JSON parsing, deterministic logging, a circuit breaker against
    provider outages, and optional deterministic seeding for benchmarks.
    Per mandatory convention §3.3.4 every LLM call in the engine goes through
    ``_call_llm_json`` (or ``_call_llm_text`` for plain prose).
Allowed downstream dependencies: litellm, stdlib, and — lazily, inside the
    call functions — ``case_engine.exceptions.LLMUnavailableError``.

Audit-mandated wiring (worklog ice-0):
  * gap #18: the ``_CircuitBreaker`` from spec §20.1 is now actually wired
    into ``_call_llm_json`` and ``_call_llm_text`` (check ``is_open()`` at
    the top; ``record_success()`` on a usable response; ``record_failure()``
    on any failed attempt — provider exception, unparseable JSON, or empty
    text).
  * improvisation I: ``_maybe_seed(kwargs)`` attaches ``seed=...`` when
    EXPERIMENT_SEED is set and the provider supports it (groq/*,
    openrouter/*), for benchmark reproducibility.

Hari ICE "addition and improvements" pass additions (see CHANGES.md):
  * ROLE-BASED MODEL ROUTING (second-pass audit: "provider fallback is
    failure recovery, not independent reasoning"). Roles GENERATOR / CRITIC
    / RANKER / EXTRACTOR can each get a dedicated model chain via the
    LLM_ROLE_<ROLE> env vars (comma-separated model list). Role chains are
    tried BEFORE the global fallback chain, so different models can
    generate, critique and rank explanations — cognitive diversity instead
    of one model reinforcing its own mistake. Falls back gracefully when a
    role has no dedicated models or their keys are missing.
  * LLM LEDGER (migration 020): every attempt is recorded with operation,
    role, prompt_id/prompt_version, model, request/response hashes, token
    estimates (usage metadata when the provider returns it, else a
    deterministic chars/4 estimate), latency and success — the
    prompt-reproducibility and cost-measurement gaps from the audits.
    ``get_llm_usage(case_id=...)`` aggregates tokens per operation/role.
"""

import hashlib
import json
import logging
import os
import asyncio
import re
import sys
import time
import uuid
import zlib
from typing import Optional

if "pytest" not in sys.modules and "PYTEST_CURRENT_TEST" not in os.environ:
    try:
        from envfiles import load_env_files

        load_env_files()
    except Exception:
        pass

import litellm
from litellm import acompletion

litellm.drop_params = True
litellm.num_retries = 2
litellm.suppress_debug_info = True

logger = logging.getLogger(__name__)

# Free-tier chain (2026-12-02, every model probed live with a JSON task). Quotas are per MODEL on
# Groq and Gemini, so several models of one provider add capacity. Ordered by quality and capacity;
# RepoIntel (app/core/reasoning/llm_client.py) uses the same pool in a different order, so the two
# services never start on the same model. Models whose provider key is missing are skipped, so the
# NVIDIA NIM / Cloudflare / Cohere slots switch on by themselves once their keys are added to .env.
# Per-provider breakers (below) skip paused providers; the local Ollama model is appended last.
# Order = measured quality (benchmark/card_models.py, 2026-12-02: same 25 labelled pairs for every
# model; F1, then share answered, then speed). Cloudflare llama-3.3-70b and Groq qwen3.8-27b 0.93;
# gpt-oss-20b/120b, Gemini 2.5-flash / 3.5-flash-lite 0.89; Cohere 0.86; OpenRouter nemotron-ultra 0.85
# (12 s). Kept low, not removed (they are fallbacks): gemini-3.1-flash-lite (12/25 answered),
# NIM nemotron-lightning (17/25, 18 s), gemini-3.8-flash (overloaded all day, unmeasured), NIM
# nemotron-super-vl (answers without JSON), OpenRouter nemotron-lightning:free (daily cap). The score
# is for judging; generation-heavy steps may rank differently. Re-run the card after model changes.
DEFAULT_FALLBACK_MODELS: list[str] = [
    "cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "groq/qwen/qwen3.8-27b",
    "groq/openai/gpt-oss-120b",
    "gemini/gemini-3.5-flash-lite",
    "groq/openai/gpt-oss-20b",
    "gemini/gemini-2.5-flash",
    "cohere_chat/command-a-03-2025",
    "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b",
    "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
    "gemini/gemini-3.1-flash-lite",
    "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
    "gemini/gemini-3.8-flash",
    "nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b",
    "openrouter/nvidia/nemotron-3.5-lightning:free",
]

_PROVIDER_KEY_MAP: dict[str, str] = {
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "nvidia_nim": "NVIDIA_NIM_API_KEY",
    "cloudflare": "CLOUDFLARE_API_KEY",      # also needs CLOUDFLARE_ACCOUNT_ID
    "cohere_chat": "COHERE_API_KEY",
    "cohere": "COHERE_API_KEY",
}
# Providers whose OpenAI-style JSON mode LiteLLM passes through reliably; others get plain prompts
# (the response parser extracts the JSON object either way).
_JSON_MODE_PROVIDERS = ("groq", "gemini", "mistral", "openai", "nvidia_nim")

# 60 s, not 15: large free models (NIM nemotron, OpenRouter 550B) need 20-50 s; a short timeout
# made ICE fall through to weaker models (quality over speed, report card 2026-12-02).
LLM_TIMEOUT = float(os.getenv("LITELLM_NETWORK_TIMEOUT", "60.0"))

# Roles for cognitive diversity (GENERATOR proposes, CRITIC attacks,
# RANKER compares, EXTRACTOR does structured extraction, GENERAL is the
# default when no role is given).
LLM_ROLES = ("GENERATOR", "CRITIC", "RANKER", "EXTRACTOR", "GENERAL")

# Ledger writing is best-effort: a broken ledger must never break an LLM
# call. Also allows tests to disable it entirely.
_LEDGER_ENABLED = os.getenv("ENABLE_LLM_LEDGER", "true").lower() == "true"



# --- local model fallback (Ollama) -------------------------------------------
_LOCAL_PROBE: dict = {}


def local_llm_model() -> "str | None":
    """The local Ollama model, appended as the LAST fallback when the server
    answers on OLLAMA_API_BASE (default: the workspace instance on :11435).
    LOCAL_LLM_FALLBACK=0 disables it. Probed once per minute, so a stopped
    Ollama costs a 0.3 s connect attempt, not a request timeout."""
    import os
    import socket
    import time
    from urllib.parse import urlparse

    if os.getenv("LOCAL_LLM_FALLBACK", "1").strip().lower() in ("0", "false", "no"):
        return None
    model = os.getenv("LOCAL_LLM_MODEL", "ollama_chat/qwen2.5:3b").strip()
    base = os.getenv("OLLAMA_API_BASE", "http://127.0.0.1:11435").strip()
    now = time.monotonic()
    hit = _LOCAL_PROBE.get(base)
    if hit is None or now - hit[0] > 60:
        u = urlparse(base)
        try:
            with socket.create_connection((u.hostname or "127.0.0.1", u.port or 11434), timeout=0.3):
                ok = True
        except OSError:
            ok = False
        _LOCAL_PROBE[base] = hit = (now, ok)
    if not hit[1]:
        return None
    os.environ.setdefault("OLLAMA_API_BASE", base)  # LiteLLM reads it for ollama/* models
    return model

def _resolve_active_models() -> list[str]:
    """Return the ordered list of fallback models whose provider API key is set.

    Preconditions:
        None (reads environment only).
    Postconditions:
        Order preserves LLM_FALLBACK_CHAIN (or DEFAULT_FALLBACK_MODELS).
        Models whose provider key is missing or empty are dropped.
    Raises:
        Nothing.
    Side effects:
        Logs one warning per skipped model.
    """
    chain = os.getenv("LLM_FALLBACK_CHAIN", "").strip()
    models = (
        [m.strip() for m in chain.split(",") if m.strip()]
        if chain
        else DEFAULT_FALLBACK_MODELS
    )
    active = _filter_keyed(models)
    local = local_llm_model()
    if local and local not in active:
        active.append(local)
    return active


def _filter_keyed(models: list[str]) -> list[str]:
    """Drop models whose provider key is missing; warn once each."""
    active: list[str] = []
    for model in models:
        provider = model.split("/", 1)[0].lower()
        if provider in ("ollama", "ollama_chat"):
            if local_llm_model() is not None:
                active.append(model)
            continue
        key_env = _PROVIDER_KEY_MAP.get(provider)
        if key_env is None:
            logger.warning(
                "Unknown provider '%s' in model '%s'; skipping", provider, model
            )
            continue
        if provider == "cloudflare" and not os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip():
            continue
        if not os.getenv(key_env, "").strip():
            logger.warning(
                "Provider key %s missing; skipping model %s", key_env, model
            )
            continue
        active.append(model)
    return active


def _role_models(role: str) -> list[str]:
    """Resolve the dedicated model chain for a cognitive role.

    Reads LLM_ROLE_<ROLE> (comma-separated model list) at CALL time.
    Returns [] when the role has no dedicated chain — the caller then falls
    back to the global ACTIVE_FALLBACK_MODELS chain.
    """
    role = (role or "GENERAL").upper()
    if role not in LLM_ROLES:
        role = "GENERAL"
    raw = os.getenv(f"LLM_ROLE_{role}", "").strip()
    if not raw:
        return []
    return _filter_keyed([m.strip() for m in raw.split(",") if m.strip()])


ACTIVE_FALLBACK_MODELS: list[str] = _resolve_active_models()


def llm_available() -> bool:
    """True when at least one provider model is configured with a key.

    Deterministic engine paths (induction fallback, retrieval, benchmark
    offline mode) branch on this instead of catching LLMUnavailableError.
    """
    return bool(ACTIVE_FALLBACK_MODELS)


# =====================================================================
# LLM ledger (migration 020) — prompt/operation reproducibility + cost
# =====================================================================


def _estimate_tokens(text: str) -> int:
    """Deterministic token estimate (~chars/4) when usage metadata is absent."""
    return max(0, len(text or "") // 4)


def _hash_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", errors="replace")).hexdigest()[:16]


async def record_llm_call(
    operation: str,
    role: str,
    model: str,
    prompt_id: str,
    prompt_version: str,
    prompt_text: str,
    response_text: Optional[str],
    latency_ms: float,
    success: bool,
    error: Optional[str] = None,
    case_id: Optional[str] = None,
    usage: Optional[dict] = None,
) -> None:
    """Best-effort ledger write for one LLM operation (never raises)."""
    try:  # live run log for the dashboard; a no-op outside an autopilot run
        from case_engine.run_trace import note
        note(f"Asked a language model to {operation.replace('_', ' ')}"
             f"{'' if success else ' (failed, trying the next model)'} · {model.split('/')[-1]}",
             kind="llm", ms=int(latency_ms))
    except Exception:
        pass
    if not _LEDGER_ENABLED:
        return
    try:
        from db.connection import get_pool

        pool = await get_pool()
        if pool is None:
            return
        usage = usage or {}
        tokens_in = usage.get("prompt_tokens")
        tokens_out = usage.get("completion_tokens")
        if tokens_in is None:
            tokens_in = _estimate_tokens(prompt_text)
        if tokens_out is None:
            tokens_out = _estimate_tokens(response_text or "")
        from case_engine.model_registry import canonicalize

        canonical = canonicalize(model)
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO llm_ledger (
                    ledger_id, case_id, operation, role, prompt_id,
                    prompt_version, model, request_hash, response_hash,
                    tokens_in, tokens_out, latency_ms, success, error,
                    canonical_model, model_registered
                ) VALUES (
                    $1, $2, $3, $4, $5, $6, $7, $8, $9,
                    $10, $11, $12, $13, $14, $15, $16
                )
                """,
                f"led_{uuid.uuid4().hex[:12]}",
                case_id,
                operation,
                (role or "GENERAL").upper(),
                prompt_id,
                prompt_version,
                model,
                _hash_text(prompt_text),
                _hash_text(response_text or ""),
                int(tokens_in),
                int(tokens_out),
                float(latency_ms),
                bool(success),
                error,
                canonical.name,
                canonical.registered,
            )
    except Exception as exc:  # never break the caller
        logger.debug("llm_ledger write failed: %s", exc)


async def get_llm_usage(case_id: Optional[str] = None) -> dict:
    """Aggregate token usage per operation/role from the ledger.

    Returns {"total_calls", "total_tokens_in", "total_tokens_out",
    "by_operation": {op: {calls, tokens_in, tokens_out}},
    "by_role": {role: {calls, tokens}}}. Empty structure when the ledger
    table is unavailable (e.g. migration 020 not applied).
    """
    try:
        from db.connection import get_pool

        pool = await get_pool()
        if pool is None:
            return {"total_calls": 0, "total_tokens_in": 0, "total_tokens_out": 0}
        async with pool.acquire() as conn:
            if case_id:
                rows = await conn.fetch(
                    """
                    SELECT operation, role,
                           COUNT(*) AS calls,
                           COALESCE(SUM(tokens_in), 0) AS tin,
                           COALESCE(SUM(tokens_out), 0) AS tout
                    FROM llm_ledger WHERE case_id = $1
                    GROUP BY operation, role
                    """,
                    case_id,
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT operation, role,
                           COUNT(*) AS calls,
                           COALESCE(SUM(tokens_in), 0) AS tin,
                           COALESCE(SUM(tokens_out), 0) AS tout
                    FROM llm_ledger
                    GROUP BY operation, role
                    """
                )
        by_op: dict[str, dict] = {}
        by_role: dict[str, dict] = {}
        total_in = total_out = total_calls = 0
        for r in rows:
            calls, tin, tout = int(r["calls"]), int(r["tin"]), int(r["tout"])
            total_calls += calls
            total_in += tin
            total_out += tout
            op = by_op.setdefault(
                r["operation"], {"calls": 0, "tokens_in": 0, "tokens_out": 0}
            )
            op["calls"] += calls
            op["tokens_in"] += tin
            op["tokens_out"] += tout
            rl = by_role.setdefault(
                r["role"], {"calls": 0, "tokens_in": 0, "tokens_out": 0}
            )
            rl["calls"] += calls
            rl["tokens_in"] += tin
            rl["tokens_out"] += tout
        return {
            "total_calls": total_calls,
            "total_tokens_in": total_in,
            "total_tokens_out": total_out,
            "by_operation": by_op,
            "by_role": by_role,
        }
    except Exception as exc:
        logger.debug("llm usage aggregation failed: %s", exc)
        return {"total_calls": 0, "total_tokens_in": 0, "total_tokens_out": 0}


# =====================================================================
# Circuit breaker (spec Part 4 §20.1; wired here per audit gap #18)
# =====================================================================


class _CircuitBreaker:
    """Trip after ``threshold`` consecutive-ish failures; auto-close after
    ``recovery_seconds`` so callers can retry without a restart."""

    def __init__(self, threshold: int = 5, recovery_seconds: float = 60.0):
        self.threshold = threshold
        self.recovery_seconds = recovery_seconds
        self.failure_count = 0
        self.opened_at: Optional[float] = None

    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.time() - self.opened_at > self.recovery_seconds:
            self.opened_at = None
            self.failure_count = 0
            return False
        return True

    def record_failure(self) -> None:
        self.failure_count += 1
        if self.failure_count >= self.threshold:
            self.opened_at = time.time()

    def record_success(self) -> None:
        self.failure_count = 0
        self.opened_at = None


_breaker = _CircuitBreaker()

# Report card 2026-12-02 (bulkhead pattern): the single breaker above used to count every failed
# attempt on every provider. One call where Groq returned bad JSON and the Mistral key had no
# subscription tripped it, and ICE then refused ALL providers for 60 s although OpenRouter and Gemini
# were healthy ("All LLM models exhausted", induction crashed). Now each provider has its own
# breaker; an error that cannot heal by retrying (billing, auth, unknown model) quarantines that
# provider for an hour; the global breaker only counts calls that exhausted the whole chain.
_PERMANENT_ERROR_MARKERS = (
    "subscription", "billing", "no_api_budget", "insufficient_quota", "invalid api key",
    "invalid_api_key", "authenticationerror", "permissiondenied", "notfounderror", "model_not_found",
    "does not exist",
)
_PERMANENT_STATUS = {401, 402, 403, 404}
PROVIDER_QUARANTINE_SECONDS = float(os.getenv("ICE_LLM_PROVIDER_QUARANTINE", "3600"))
# Without max_tokens OpenRouter reserves the model's whole output window (117,737 tokens measured)
# against the account's credits and refuses small-credit accounts outright.
LLM_MAX_TOKENS = int(os.getenv("ICE_LLM_MAX_TOKENS", "4096"))
_model_breakers: dict[str, _CircuitBreaker] = {}


def _model_breaker(model: str) -> _CircuitBreaker:
    br = _model_breakers.get(model)
    if br is None:
        br = _model_breakers[model] = _CircuitBreaker(threshold=3, recovery_seconds=60.0)
    return br


def _record_model_failure(model: str, exc: Optional[BaseException] = None) -> None:
    br = _model_breaker(model)
    text = f"{type(exc).__name__}: {exc}".lower() if exc is not None else ""
    status = getattr(exc, "status_code", None)
    transient = status == 429 or "ratelimit" in text or "rate limit" in text or "timeout" in text
    json_bad = (
        status == 400
        or "failed to generate json" in text
        or "json_validate_failed" in text
    )
    if (
        exc is not None
        and not transient
        and not json_bad
        and (status in _PERMANENT_STATUS or any(m in text for m in _PERMANENT_ERROR_MARKERS))
    ):
        br.recovery_seconds = PROVIDER_QUARANTINE_SECONDS
        br.failure_count = br.threshold
        br.opened_at = time.time()
        logger.warning("LLM provider %s quarantined for %.0f s: %s", model, br.recovery_seconds, str(exc)[:160])
        return
    # A daily quota ("tokens per day") will not reset in a minute; a per-minute limit will, and Groq
    # says exactly when ("Please try again in 3.95s").
    hint = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", text)
    if transient and ("per day" in text or "tpd" in text or "rpd" in text):
        br.recovery_seconds = 900.0
    elif transient and hint:
        br.recovery_seconds = min(60.0, float(hint.group(1) or 0) * 60 + float(hint.group(2)) + 0.5)
    else:
        br.recovery_seconds = 60.0
    br.transient = transient
    if transient:
        # a rate limit is not a broken provider: pause it for exactly the hinted time
        br.failure_count = br.threshold
        br.opened_at = time.time()
        return
    br.record_failure()


LLM_MAX_WAIT = float(os.getenv("ICE_LLM_MAX_WAIT", "120"))


async def _wait_for_capacity(chain: list[str]) -> bool:
    """Slower and right beats fast and degraded: when every provider in the chain is paused and at
    least one only by a rate limit, sleep until the earliest one reopens (<= ICE_LLM_MAX_WAIT).
    Returns True when some provider is usable (now or after the wait)."""
    if any(not (_model_breakers.get(m) and _model_breakers[m].is_open()) for m in chain):
        return True
    now = time.time()
    waits = [b.opened_at + b.recovery_seconds - now for m in chain
             if (b := _model_breakers.get(m)) and b.is_open() and getattr(b, "transient", False)]
    if not waits or min(waits) > LLM_MAX_WAIT:
        return False
    delay = max(0.0, min(waits)) + 0.25
    logger.info("all LLM providers rate-limited; waiting %.1f s for capacity", delay)
    await asyncio.sleep(delay)
    return True


def provider_status() -> dict[str, str]:
    """Which providers are currently usable (for health routes and the report card)."""
    return {m: ("paused" if b.is_open() else "ok") for m, b in _model_breakers.items()}


# =====================================================================
# Deterministic seeding (audit improvisation I)
# =====================================================================


def _maybe_seed(kwargs: dict) -> None:
    """Attach ``seed`` to an acompletion kwargs dict when reproducibility is
    requested and the provider supports it.

    Preconditions:
        kwargs contains a "model" key (str) and is mutable.
    Postconditions:
        When EXPERIMENT_SEED is non-empty and the model starts with
        "groq/" or "openrouter/" (Gemini/Mistral do not reliably honor
        ``seed``), kwargs["seed"] is a deterministic int derived from the
        env value. Otherwise kwargs is unchanged.
    Raises:
        Nothing.
    Side effects:
        None (beyond mutating kwargs as described).

    Note: the int is derived via zlib.crc32 (stable across processes), not
    the builtin hash(), which is salted per process and would silently break
    benchmark reproducibility.
    """
    seed_env = os.getenv("EXPERIMENT_SEED", "").strip()
    if not seed_env:
        return
    model = str(kwargs.get("model", ""))
    if not (model.startswith("groq/") or model.startswith("openrouter/")):
        return
    kwargs["seed"] = int(zlib.crc32(seed_env.encode("utf-8")))


# =====================================================================
# JSON extraction
# =====================================================================


def _extract_json_safely(raw_text: str) -> str:
    """Extract the first valid JSON object from a string.

    Preconditions:
        raw_text is a string (may be empty).
    Postconditions:
        Returns a compact JSON string that parses with json.loads().
    Raises:
        ValueError: if no valid JSON object is found.
    Side effects:
        None.
    """
    text = (raw_text or "").strip()
    decoder = json.JSONDecoder()

    for start, char in enumerate(text):
        if char != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(text[start:])
            return json.dumps(obj, separators=(",", ":"))
        except json.JSONDecodeError:
            continue

    # Greedy fallback: outermost braces, even if raw_decode rejected it —
    # the caller's json.loads() will retry and route to the next model.
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return match.group(0)

    raise ValueError("No valid JSON object found in the response")


# =====================================================================
# Public call paths
# =====================================================================


async def _call_llm_json(
    prompt: str,
    system_prompt: str = (
        "You are a structured data extraction engine. Return ONLY valid JSON."
    ),
    temperature: float = 0.1,
    timeout: float = LLM_TIMEOUT,
    max_retries: int = 3,
    role: str = "GENERAL",
    operation: str = "json_call",
    prompt_id: str = "adhoc",
    prompt_version: str = "v0",
    case_id: Optional[str] = None,
    _round: int = 0,
) -> Optional[dict]:
    """Call LLMs in the fallback chain until one returns parseable JSON.

    Role routing (Hari ICE improvements pass): the dedicated chain for
    ``role`` (LLM_ROLE_<ROLE> env, e.g. a different provider for the CRITIC)
    is tried BEFORE the global fallback chain — model diversity for
    generate/critique/rank instead of one model reinforcing itself.

    Ledger: exactly one ledger row is written per call attempt batch
    (success or terminal failure) with prompt_id/version, model, hashes,
    token estimates and latency (migration 020).

    Preconditions:
        The circuit breaker is closed (checked at call time).
        At least one model chain is non-empty.
        prompt is a non-empty string.
    Postconditions:
        Returns a Python dict parsed from the LLM's response.
        Returns None if every model × every retry fails.
    Raises:
        LLMUnavailableError: if the circuit breaker is open or every
            chain is empty.
        ValueError: if prompt is empty.
    Side effects:
        Breaker: record_success() on a parsed response; record_failure()
        on every failed attempt (provider exception, unparseable JSON, or
        a response containing no JSON object).
        One best-effort llm_ledger row (success flag set accordingly).
    """
    from case_engine.exceptions import LLMUnavailableError

    if _breaker.is_open():
        raise LLMUnavailableError("Circuit breaker open")

    model_chain = _role_models(role) or list(ACTIVE_FALLBACK_MODELS)
    if not model_chain:
        raise LLMUnavailableError(
            "No LLM providers configured (no role chain, "
            "ACTIVE_FALLBACK_MODELS empty)"
        )

    if not prompt or not prompt.strip():
        raise ValueError("_call_llm_json requires a non-empty prompt")

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]

    started = time.time()
    last_error: Optional[str] = None

    if not await _wait_for_capacity(model_chain):
        raise LLMUnavailableError("every LLM provider is paused (per-provider breakers)")
    skipped = 0
    for model in model_chain:
        if _model_breaker(model).is_open():
            skipped += 1
            continue
        for attempt in range(max_retries):
            try:
                kwargs: dict = {
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": LLM_MAX_TOKENS,
                    # a local model needs time to load and runs on CPU/small GPU
                    "timeout": max(timeout, 180.0) if model.startswith("ollama") else timeout,
                }
                if model.split("/", 1)[0] in _JSON_MODE_PROVIDERS:
                    kwargs["response_format"] = {"type": "json_object"}

                _maybe_seed(kwargs)

                response = await acompletion(**kwargs)
                raw = response.choices[0].message.content
                clean = _extract_json_safely(raw)
                parsed = json.loads(clean)
                _breaker.record_success()
                _model_breaker(model).record_success()
                usage = getattr(response, "usage", None)
                usage_dict = (
                    {"prompt_tokens": usage.prompt_tokens,
                     "completion_tokens": usage.completion_tokens}
                    if usage else None
                )
                await record_llm_call(
                    operation=operation, role=role, model=model,
                    prompt_id=prompt_id, prompt_version=prompt_version,
                    prompt_text=prompt, response_text=raw,
                    latency_ms=(time.time() - started) * 1000.0,
                    success=True, case_id=case_id, usage=usage_dict,
                )
                return parsed

            except json.JSONDecodeError as exc:
                last_error = f"JSON decode failed: {exc}"
                _record_model_failure(model)
                logger.debug(
                    "attempt=%d model=%s parse_failed: %s", attempt, model, exc
                )
                continue

            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                _record_model_failure(model, exc)
                logger.debug(
                    "attempt=%d model=%s call_failed: %s", attempt, model, exc
                )
                break  # Move to next model

    if _round < 2 and await _wait_for_capacity(model_chain):
        # every provider failed this round, but some were only rate-limited: wait and try again
        return await _call_llm_json(prompt, system_prompt, temperature, timeout, max_retries, role,
                                    operation, prompt_id, prompt_version, case_id, _round=_round + 1)
    if skipped == len(model_chain):
        raise LLMUnavailableError("every LLM provider is paused (per-provider breakers)")
    _breaker.record_failure()
    logger.error("All LLM models exhausted. Last error: %s", last_error)
    await record_llm_call(
        operation=operation, role=role, model=model_chain[0],
        prompt_id=prompt_id, prompt_version=prompt_version,
        prompt_text=prompt, response_text=None,
        latency_ms=(time.time() - started) * 1000.0,
        success=False, error=last_error, case_id=case_id,
    )
    return None


async def _call_llm_text(
    prompt: str,
    system_prompt: str = "",
    temperature: float = 0.3,
    timeout: float = LLM_TIMEOUT,
    role: str = "GENERAL",
    operation: str = "text_call",
    prompt_id: str = "adhoc",
    prompt_version: str = "v0",
    case_id: Optional[str] = None,
    _round: int = 0,
) -> Optional[str]:
    """Call LLMs in the fallback chain until one returns non-empty text.

    Role routing + ledger identical to _call_llm_json.

    Preconditions:
        The circuit breaker is closed (checked at call time).
        At least one model chain is non-empty.
        prompt is a non-empty string.
    Postconditions:
        Returns stripped response text.
        Returns None if every model fails or returns empty text.
    Raises:
        LLMUnavailableError: if the circuit breaker is open or every
            chain is empty.
        ValueError: if prompt is empty.
    Side effects:
        Breaker + one best-effort llm_ledger row (see _call_llm_json).
    """
    from case_engine.exceptions import LLMUnavailableError

    if _breaker.is_open():
        raise LLMUnavailableError("Circuit breaker open")

    model_chain = _role_models(role) or list(ACTIVE_FALLBACK_MODELS)
    if not model_chain:
        raise LLMUnavailableError("No LLM providers configured")

    if not prompt or not prompt.strip():
        raise ValueError("_call_llm_text requires a non-empty prompt")

    messages: list[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    started = time.time()
    if not await _wait_for_capacity(model_chain):
        raise LLMUnavailableError("every LLM provider is paused (per-provider breakers)")
    skipped = 0
    for model in model_chain:
        if _model_breaker(model).is_open():
            skipped += 1
            continue
        try:
            kwargs: dict = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": LLM_MAX_TOKENS,
                "timeout": max(timeout, 180.0) if model.startswith("ollama") else timeout,
            }
            _maybe_seed(kwargs)

            response = await acompletion(**kwargs)
            text = (response.choices[0].message.content or "").strip()
            if text:
                _breaker.record_success()
                _model_breaker(model).record_success()
                usage = getattr(response, "usage", None)
                usage_dict = (
                    {"prompt_tokens": usage.prompt_tokens,
                     "completion_tokens": usage.completion_tokens}
                    if usage else None
                )
                await record_llm_call(
                    operation=operation, role=role, model=model,
                    prompt_id=prompt_id, prompt_version=prompt_version,
                    prompt_text=prompt, response_text=text,
                    latency_ms=(time.time() - started) * 1000.0,
                    success=True, case_id=case_id, usage=usage_dict,
                )
                return text
            _record_model_failure(model)
            logger.debug("model=%s returned empty text; trying next model", model)
        except Exception as exc:
            _record_model_failure(model, exc)
            logger.debug("model=%s text_call_failed: %s", model, exc)
            continue

    if _round < 2 and await _wait_for_capacity(model_chain):
        return await _call_llm_text(prompt, system_prompt, temperature, timeout, role, operation,
                                    prompt_id, prompt_version, case_id, _round=_round + 1)
    if skipped == len(model_chain):
        raise LLMUnavailableError("every LLM provider is paused (per-provider breakers)")
    _breaker.record_failure()

    await record_llm_call(
        operation=operation, role=role, model=model_chain[0],
        prompt_id=prompt_id, prompt_version=prompt_version,
        prompt_text=prompt, response_text=None,
        latency_ms=(time.time() - started) * 1000.0,
        success=False, error="all models exhausted", case_id=case_id,
    )
    return None