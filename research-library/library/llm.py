"""LLM calls through LiteLLM with a provider fallback chain.

Same providers as RepoIntel and ICE, rotated again so the library asks a
different provider at each position; the workspace Ollama model is last.
LIBRARY_LLM_CHAIN overrides the order. Never raises: returns None.
"""
from __future__ import annotations

import json
import logging
import os
import re
import socket
from typing import Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

_CHAIN = ["gemini/gemini-2.5-flash", "groq/openai/gpt-oss-120b", "openrouter/meta-llama/llama-3.3-70b-instruct",
          "mistral/mistral-small-latest", "groq/openai/gpt-oss-20b"]
_KEYS = {"gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "groq": ("GROQ_API_KEY",),
         "openrouter": ("OPENROUTER_API_KEY",), "mistral": ("MISTRAL_API_KEY",)}


def _local() -> Optional[str]:
    if os.getenv("LOCAL_LLM_FALLBACK", "1").lower() in ("0", "false", "no"):
        return None
    base = os.getenv("OLLAMA_API_BASE", "http://127.0.0.1:11435")
    u = urlparse(base)
    try:
        with socket.create_connection((u.hostname or "127.0.0.1", u.port or 11434), timeout=0.3):
            os.environ.setdefault("OLLAMA_API_BASE", base)
            return os.getenv("LOCAL_LLM_MODEL", "ollama_chat/qwen2.5:3b")
    except OSError:
        return None


def chain() -> list[str]:
    raw = os.getenv("LIBRARY_LLM_CHAIN", "")
    models = [m.strip() for m in raw.split(",") if m.strip()] or list(_CHAIN)
    out = [m for m in models if any(os.getenv(k) for k in _KEYS.get(m.split("/", 1)[0], ()))]
    loc = _local()
    if loc:
        out.append(loc)
    return out


def _parse_json(text: str) -> Optional[dict]:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else {"items": v}
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                return None
    return None


def call_json(prompt: str, system: str = "Return ONLY valid JSON.", temperature: float = 0.1,
              max_tokens: int = 6000, timeout: float = 120.0) -> tuple[Optional[dict], Optional[str]]:
    """(parsed JSON, model used) from the first model that answers with valid JSON."""
    import litellm

    litellm.suppress_debug_info = True
    for model in chain():
        kwargs = {"model": model, "temperature": temperature, "max_tokens": max_tokens,
                  "timeout": max(timeout, 240.0) if model.startswith("ollama") else timeout,
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
        if not model.startswith("openrouter"):
            kwargs["response_format"] = {"type": "json_object"}
        try:
            resp = litellm.completion(**kwargs)
            parsed = _parse_json(resp.choices[0].message.content or "")
            if parsed is not None:
                return parsed, model
            logger.info("model %s returned non-JSON", model)
        except Exception as exc:  # next provider
            logger.info("model %s failed: %s", model, str(exc)[:200])
    return None, None
