"""case_engine/run_trace.py — a live, human-readable log of what one autopilot run is doing.

The dashboard shows it while the run is in progress ("Searched the code for ...", "Asked a
language model to ..."), like a terminal's step log, so nobody watches a blank screen.

A ContextVar scopes the log to the run's own task tree: an unrelated API request served at the same
time never writes into it. Recording is best-effort and never raises into the caller. Projection
only: nothing here is persisted except through the autopilot's own history entry.
"""
from __future__ import annotations

import contextvars
import functools
import time
from typing import Any, Callable, Optional

_CUR: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("ice_run_trace", default=None)
MAX_STEPS = 80


def begin(title: str) -> tuple[dict, contextvars.Token]:
    """Start a trace for the current task; returns (trace, token for end())."""
    tr = {"title": title, "started": time.time(), "steps": [], "done": False}
    return tr, _CUR.set(tr)


def end(token: contextvars.Token, tr: dict) -> None:
    tr["done"] = True
    tr["seconds"] = round(time.time() - tr["started"], 1)
    try:
        _CUR.reset(token)
    except ValueError:  # reset from another context: the trace is still finished
        pass


def note(text: str, kind: str = "step", **data: Any) -> None:
    """Add one line to the active trace (no-op outside a run). kind: step | tool | llm | result | warn."""
    tr = _CUR.get()
    if tr is None:
        return
    try:
        steps = tr["steps"]
        entry = {"t": round(time.time() - tr["started"], 1), "kind": kind, "text": str(text)[:240]}
        if data:
            entry["data"] = {k: v for k, v in data.items() if isinstance(v, (str, int, float, bool))}
        if len(steps) >= MAX_STEPS:
            steps[-1] = {"t": entry["t"], "kind": "step", "text": f"… and more ({len(steps)} shown)"}
            return
        steps.append(entry)
    except Exception:  # tracing must never break the work it describes
        pass


def active() -> bool:
    return _CUR.get() is not None


def _short(v: Any, n: int = 60) -> str:
    s = str(v).replace("\n", " ").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# Plain-language descriptions of RepoIntel's mechanisms, used when ICE calls them during a run.
_REPOINTEL_TEXT: dict[str, Callable[..., str]] = {
    "search_code": lambda a, k: f"RepoIntel: searched the code for “{_short(k.get('query', a[0] if a else ''))}”",
    "search_symbols": lambda a, k: f"RepoIntel: looked up functions named like “{_short(k.get('query', a[0] if a else ''))}”",
    "get_callers": lambda a, k: f"RepoIntel: asked who calls {_short(k.get('symbol_name', a[0] if a else ''), 50)}",
    "get_callees": lambda a, k: f"RepoIntel: asked what {_short(k.get('symbol_name', a[0] if a else ''), 50)} calls",
    "get_impact_radius": lambda a, k: f"RepoIntel: measured what breaks if {_short(a[0] if a else k.get('symbol_name', ''), 50)} changes",
    "get_findings": lambda a, k: "RepoIntel: read the open findings",
    "explain_finding": lambda a, k: "RepoIntel: explained a finding",
    "get_file_snippet": lambda a, k: f"RepoIntel: read code from {_short(a[0] if a else k.get('file_path', ''), 70)}",
    "get_architecture": lambda a, k: "RepoIntel: read the architecture summary",
    "get_health_score": lambda a, k: "RepoIntel: read the health score",
    "list_gaps": lambda a, k: "RepoIntel: listed known gaps",
    "decompose_goal_checks": lambda a, k: "RepoIntel: split a goal into checks it can verify in code",
    "check_goal_code_maturity": lambda a, k: "RepoIntel: checked a goal against the code graph",
    "get_git_hotspots": lambda a, k: "RepoIntel: read the most-changed files",
    "get_git_commits": lambda a, k: "RepoIntel: read recent commits",
}


def _count(result: Any) -> str:
    if isinstance(result, list):
        return f"{len(result)} {'result' if len(result) == 1 else 'results'}"
    if isinstance(result, dict):
        for key in ("matches", "results", "findings", "callers", "items", "checks"):
            if isinstance(result.get(key), list):
                return f"{len(result[key])} {key}"
        if result.get("error"):
            return "no answer"
    return ""


def instrument_repointel(cls: type) -> type:
    """Wrap RepoIntelClient's public mechanisms so each call made during a run is logged."""
    for name, describe in _REPOINTEL_TEXT.items():
        fn = getattr(cls, name, None)
        if fn is None or getattr(fn, "_traced", False):
            continue

        def make(fn=fn, describe=describe):
            @functools.wraps(fn)
            def wrapper(self, *args, **kwargs):
                if not active():
                    return fn(self, *args, **kwargs)
                t0 = time.monotonic()
                result = fn(self, *args, **kwargs)
                try:
                    n = _count(result)
                    note(f"{describe(args, kwargs)}{f' → {n}' if n else ''}", kind="tool",
                         ms=int((time.monotonic() - t0) * 1000))
                except Exception:
                    pass
                return result
            wrapper._traced = True  # type: ignore[attr-defined]
            return wrapper
        setattr(cls, name, make())
    return cls
