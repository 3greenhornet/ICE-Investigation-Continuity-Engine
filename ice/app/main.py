"""app/main.py — FastAPI application entrypoint (spec Part 4 §13.2).

Owner: ICE revamp, Part 4 §13.2.
Purpose: build the FastAPI app: lifespan-managed DB pool, CORS, the single
    catch-all exception handler, and mounting of all 11 routers under
    /api/v1. Route logic lives in app/routes/, services in app/deps.py.
Run:    uvicorn app.main:app --reload
"""

import logging
import os

# Load ice/.env and ICE_ENV_FILES before any case_engine import
# (case_engine.llm computes its model chain at import time).
from envfiles import load_env_files

load_env_files()

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.errors import register_exception_handlers
from app.routes import autopilot as autopilot_routes
from app.routes import (
    actions, cases, claims, contradictions, controls, decisions, discovery, evidence, gaps,
    goals, guide, health, hypotheses, investigation, knowledge, questions, reasoning,
    repointel, replay, requests, drives, atlas,
)
from db.connection import close_db, init_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    logger.info("ICE database pool initialized")
    try:
        from case_engine.runtime_controls import load_saved_controls
        await load_saved_controls()
    except Exception as exc:
        logger.warning("Failed to load saved runtime controls: %s", exc)
    # Load the local embedding model in the background so the first search or
    # ingest does not pay the model load (found by API fuzzing: >60 s first call).
    import threading

    def _warm_embedder():
        try:
            from engine.memory import EMBEDDING_BACKEND, embed_local_sync

            if EMBEDDING_BACKEND != "gemini" and os.getenv("ICE_WARM_EMBEDDER", "1") != "0":
                embed_local_sync(["warm-up"])
                logger.info("local embedding model loaded")
        except Exception as exc:
            logger.warning("embedding warm-up skipped: %s", exc)

    threading.Thread(target=_warm_embedder, name="ice-embed-warmup", daemon=True).start()
    # ICE investigates on its own: the autopilot observes every open case, picks the mechanism most
    # likely to move it forward (learned), runs it and learns from the result. Gated by AUTONOMY_LEVEL
    # (0 = off) and a daily LLM-call budget; ICE_AUTOPILOT=0 disables the background loop.
    pilot = None
    if os.getenv("ICE_AUTOPILOT", "1") != "0":
        from case_engine.autopilot import Autopilot

        pilot = Autopilot()
        pilot.start()
    yield
    if pilot is not None:
        await pilot.stop()
    await close_db()
    logger.info("ICE database pool closed")


app = FastAPI(
    title="Investigation Continuity Engine",
    version="1.0.0",
    lifespan=lifespan,
)

import secrets as _secrets
import starlette.requests as _starlette_requests
import starlette.responses as _starlette_responses


@app.middleware("http")
async def _require_api_token(request: _starlette_requests.Request, call_next):
    api_token = os.getenv("ICE_API_TOKEN", "").strip()
    if api_token and request.url.path.startswith("/api/"):
        is_health = request.url.path.rstrip("/").endswith("/health")
        auth = request.headers.get("authorization") or ""
        expected = f"Bearer {api_token}"
        token_ok = _secrets.compare_digest(auth, expected)
        if not (token_ok or is_health):
            return _starlette_responses.JSONResponse(
                {"detail": "unauthenticated: provide 'Authorization: Bearer <token>'"},
                status_code=401,
            )
    return await call_next(request)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:8501").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

PREFIX = "/api/v1"
app.include_router(cases.router, prefix=PREFIX, tags=["cases"])
app.include_router(evidence.router, prefix=PREFIX, tags=["evidence"])
app.include_router(claims.router, prefix=PREFIX, tags=["claims"])
app.include_router(hypotheses.router, prefix=PREFIX, tags=["hypotheses"])
app.include_router(contradictions.router, prefix=PREFIX, tags=["contradictions"])
app.include_router(gaps.router, prefix=PREFIX, tags=["gaps"])
app.include_router(investigation.router, prefix=PREFIX, tags=["investigation"])
app.include_router(actions.router, prefix=PREFIX, tags=["actions"])
app.include_router(decisions.router, prefix=PREFIX, tags=["decisions"])
app.include_router(replay.router, prefix=PREFIX, tags=["replay"])
# Hari ICE improvements pass: reasoning-loop surface (induction,
# predictions, timeline, ACH/causal, workspace, search, plan,
# introspection/trajectory/diagnostics, mechanism lab).
app.include_router(reasoning.router, prefix=PREFIX, tags=["reasoning"])
# Hari ICE improvements pass, goal-system phase: the Evolving Project
# Model (goals, clarity, provenance, maturity, reconciliation, intent
# profile) + STORM-lite research mode.
app.include_router(goals.router, prefix=PREFIX, tags=["goals"])
app.include_router(questions.router, prefix=PREFIX, tags=["questions"])
# 2026-12-07 centralisation pass: the one knowledge index + memory read
# path (§5.0 items 2-3), the ONE request queue (item 4), the six Hari
# drives (§5 G) and the per-case cost report (CONSOLIDATION §2.5).
app.include_router(knowledge.router, prefix=PREFIX, tags=["knowledge"])
app.include_router(requests.router, prefix=PREFIX, tags=["requests"])
app.include_router(drives.router, prefix=PREFIX, tags=["drives"])
# Cross-domain mechanism discovery (abstract -> diverse fields -> cited cards).
app.include_router(discovery.router, prefix=PREFIX, tags=["discovery"])
# RepoIntel domain integration: selective AST, call graph, and maturity checks
app.include_router(repointel.router, prefix=f"{PREFIX}/repointel", tags=["repointel"])
# Code-understanding guide over HTTP (previously MCP-only; RepoIntel's
# bridge calls /api/v1/guide/import-learnharness and /walkthrough).
app.include_router(guide.router, prefix=f"{PREFIX}/guide", tags=["guide"])
app.include_router(health.router, prefix=PREFIX, tags=["health"])
app.include_router(autopilot_routes.router, prefix=PREFIX, tags=["autopilot"])
# 2026-12-08: Living Project Model (Project Atlas), Project Observer and
# the goal-biased PageRank briefing map (ECOSYSTEM_VISION §7 + PLAN §6).
app.include_router(atlas.router, prefix=PREFIX, tags=["atlas"])
app.include_router(controls.router, prefix=PREFIX, tags=["controls"])