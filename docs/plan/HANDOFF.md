# HANDOFF — intel-ice-workspace (state as of 2026-12-01)

> **For the current plan, state and active focus, read `docs/PLAN.md` first.** This file is history and reference; where they differ, PLAN.md (checked 2026-12-03) is newer.

> **Layout change (2026-12-01):** `research-library/` now lives inside the ICE repository at
> `ICE-improved/research-library/` (pushed with ICE; its `data/` stays git-ignored). Older mentions of
> `research-library/` below mean that folder. Lessons 0–7 + glossary are public in `ICE-improved/docs/learn/` (interview wording neutralised); lesson 8 and the two revision sheets stay private in `docs/interview/`.

## Feature inventory and public/private map (2026-12-01) — read before writing docs or claiming a gap

**Never describe the projects from memory.** Both READMEs were rewritten on 2026-12-01 from a module-by-module
inventory; they ARE the feature inventory. Before any doc, README or interview material, re-run the check:
for every module in `ICE-improved/ice/case_engine/*.py`, `app/routes/*.py` and
`repointel-ai-2/backend/app/core/*/*.py`, confirm the README mentions it (a first pass missed the guide engine,
web research, falsification, predictions, mechanism lab, self-diagnosis, the investigator agent, ML risk
prediction, the lifecycle auditor and more).

Counts measured on 2026-12-01:
- RepoIntel: 188 unit+integration tests, 22 MCP tools, 56 REST routes, dashboard pages Overview, Ask,
  Findings, Recommendations, Risk, Architecture, Health, Repositories, Lab, ICE.
- ICE: 316 unit tests (3 skipped), 91 MCP tools, 135 REST routes, 8 Streamlit screens; serendipity engine
  50 tests; chatbot recommender 41 (4 skipped); research library 10.
- Off by default (say so when describing them): falsification loop (`ENABLE_FALSIFICATION_LOOP`), induction
  and workspace passes in the cycle (per-call options), RepoIntel gap analysis / intent layer / goal
  decomposition (`ENABLE_*`), SonarQube/CodeQL, auto-ingest to ICE.

Public (GitHub) vs private:
- Public: RepoIntel repo; ICE repo incl. `research-library/` code (its `data/` is git-ignored: papers DB and
  PDFs never pushed) and `docs/learn/` (lessons 0–7 + glossary, interview wording removed).
- Private, local only: `docs/HANDOFF.md`, `docs/MASTER_DIRECTIVE.md`, `docs/interview/` (lesson 8 "not
  getting stuck" and the two revision sheets are interview coaching; publishing them would hurt the user).
  `docs/` is a local git repo with no remote yet.
- **Wording rule (user, 2026-12-01):** no "Hari", "cognitive architecture", "consciousness" or "semantic
  inversion" in public READMEs or docs. If asked about `engine/`: "an earlier personal experiment with an
  agent memory system; reused modules kept for backward compatibility". Still present (known, not yet
  cleaned): code docstrings (~89 files), `ice/CHANGES.md`, `AGENTS.md`, `INTEGRATION.md`, `GAP-ACCOUNTING.md`,
  package name `ice-hari`, git history.
- **No Claude attribution** in commits or PRs (user rule). The old `research-library/` folder at the workspace
  root is a stale copy kept only until Claude Code restarts (its MCP server held it open); delete it after
  asking the user.



Read this first in any new chat. It holds the context that a fresh session does
not have: who this is for, what the projects are trying to become, every
decision and its reason, what was built and measured, what is broken or
unfinished, and exactly how to continue.

Companion files:
- `docs/MASTER_DIRECTIVE.md`: the user's research directive, verbatim, plus the
  chatbot/serendipity problem that motivated it. Read it instead of asking the
  user to paste it again.
- `CLAUDE.md` (workspace root): rules and operating facts for the integration.
- `repointel-ai-2/CLAUDE.md`, `ICE-improved/CLAUDE.md`,
  `ICE-improved/ice/AGENTS.md`: each project's own rules.
- `research-library/README.md`: the research library service.

---

## Contents

1. [Who this is for and how they work](#1-who-this-is-for-and-how-they-work)
2. [What the projects are trying to become](#2-what-the-projects-are-trying-to-become)
3. [Non-negotiable rules](#3-non-negotiable-rules)
4. [System map: services, ports, stores, paths, IDs](#4-system-map-services-ports-stores-paths-ids)
5. [What exists today, component by component](#5-what-exists-today-component-by-component)
6. [Measured results](#6-measured-results)
7. [History of decisions and their reasons](#7-history-of-decisions-and-their-reasons)
8. [Bugs found and fixed (do not reintroduce)](#8-bugs-found-and-fixed-do-not-reintroduce)
9. [Open work: unfinished, deferred, or done only partly](#9-open-work-unfinished-deferred-or-done-only-partly)
10. [The user's open concerns and questions](#10-the-users-open-concerns-and-questions)
11. [Tokens and usage: what costs what](#11-tokens-and-usage-what-costs-what)
12. [External things only the user can do](#12-external-things-only-the-user-can-do)
13. [How to start and run everything](#13-how-to-start-and-run-everything)
14. [Verification commands](#14-verification-commands)
15. [How to start the new chat](#15-how-to-start-the-new-chat)

---

## 1. Who this is for and how they work

- **The user:** Bharath. This is a **serious, personal research project**, not a
  product. Commercial appeal does not matter; working capability does.
- **The core research is Hari** (`Hari_Core`): a conversational cognitive
  architecture, not an assistant. RepoIntel and ICE were built to serve that
  research and anything harder.
- **The user wants an independent technical collaborator, not a follower.**
  - Find what they don't know exists.
  - Look across fields, not only inside AI or agent research.
  - Reuse existing tools first and build only what is missing.
  - Be honest about what works and what doesn't.
- **They verify claims.** They regularly paste answers from other AIs (and
  from Antigravity) and ask whether they are true. Check against primary
  sources (official docs, papers, the actual code) and say plainly what is
  right, outdated, overstated or invented.
- **They want detail, not summaries,** whenever context must survive. Status
  reports must name what is unfinished.
- **Ask immediately when something external is needed** (an API key, a
  download, a login-only paper, a McAfee exclusion, a Docker restart), instead
  of working around it and wasting time or tokens.
- **Token use matters.** Their Claude usage limits climbed fast in the long
  chat this file came from. See section 11.
- **Machine:**
  - Windows 11 Pro, i7-8650U (8 threads), 16 GB RAM, GTX 1050.
  - Laptop-class: CPU embeddings run at about 1–2 abstracts per second.
- **Antivirus:** McAfee may interfere (file locks, Docker start-up). Mention it
  whenever something looks like antivirus interference.
- **Also uses Antigravity** (another coding agent) on the same projects.
  Antigravity once edited files *at the same time* as Claude; nothing was lost,
  but **never run both agents on the same files at once**.
- **Other projects** (for example "Dhrithi") should later use the same tools.

## 2. What the projects are trying to become

The goal, in the user's words: whenever RepoIntel and ICE come into *any*
repository, they should treat it as their own project and work on it like a
committed engineer. That means:

1. **Understand intent** from README / AGENTS / docs / `.md` files and from the
   code itself.
2. **Form goals** with success criteria, and keep them aligned with that intent.
3. **Compare with standards:** analyzers, the auditor, industry practice.
4. **Find issues** the way the user found them by hand. Examples from this chat:
   - "there is no way to remove an ingested repo";
   - "the UI looks fake";
   - "it only shows contradictions";
   - "the goal matching is weak".
5. **Research across fields, not domain-locked.** Ask which other discipline
   already solved this problem: MMR from NLP/IR for a chatbot that revolves
   around the user; latching dynamics from cortical memory research; potential
   fields from control theory.
6. **Recall the mechanisms we already built, by intention, across the user's
   repos** (for example ICE's serendipity engine for Hari's topic-diversity
   goal). Then research whether something newer or better exists, instead of
   settling (section 9.12). Also **use the user's own research library first,** like an expert who knows
   their field, then reach outward. Ask the user to get papers that matter
   (login-only sources such as IEEE Xplore), never silently skip them, and
   never only skim abstracts.
7. **Propose mechanisms, not heuristics.** Give formulas, page references,
   inversions and adaptations, and code sketches showing how to convert a
   mechanism to fit the need.
8. **Learn across the user's own projects.** ICE grew out of Hari, and both have since
   improved independently, so each can give the other mechanisms (section 9.13).
9. **Propose and apply improvements safely:** the Improvement Lab with guards,
   tests and revert.
10. **Think outside the box sometimes,** with deliberate diversity, not only
   more of the same. Investigation and detective work in the true sense.
11. **Do all this without hard-coded prompts or heuristics.** The behaviour
    should come from mechanisms: data, retrieval, bandits, DPP, learned
    routing, benchmarks.

Agreed operating model (the "middle ground"):
- Claude Code or Antigravity is the reasoning layer.
- RepoIntel, ICE and the research library are MCP tools it calls cheaply.
- Replacing Claude Code entirely was judged a far stretch: model quality is the
  limit, not code.

## 3. Non-negotiable rules

From `C:\claude.env\CLAUDE.md` and the user:

- **Keep every file, script, env file, database and change inside
  `C:\claude.env`.** Never modify anything outside it.
  - External folders (Hari_Core, the papers folder) are **read-only**: index
    and read them, never write into them.
  - The Lab cannot apply changes there.
- **Ask before deleting files or running destructive commands.**
  - The user chose to keep `.pgdata` (a broken 19 MB Postgres bind-mount
    folder) and the empty `repointel-ai-2/data/repos/demo-web-shop/shop.db`.
    Do not delete them.
- **Python:**
  - Use the workspace venv `C:\claude.env\intel-ice-workspace\.venv\Scripts\python.exe`
    (3.14, created with `--system-site-packages`).
  - Install packages with `.venv\Scripts\python.exe -m pip install --no-cache-dir <pkg>`,
    never into the global Python.
  - aider has its own `.venv-aider` (Python 3.11).
- **Downloads land inside the workspace** (`.cache/…`, `research-library/data/…`).
  Every paper download needs the user's explicit yes.
- **Secrets:**
  - API keys live in `repointel-ai-2/.env` (git-ignored); never print, log or
    copy their values.
  - The OpenAlex key is also there (`OPENALEX_API_KEY`). The user said they may
    rotate it.
- **Privacy:** never send the user's email or personal details to external
  services.
- **Commits:** only when the user asks.
- **ICE's `AGENTS.md` rules:**
  - Only `case_engine` writes ICE tables.
  - Every mutation emits exactly one `case_events` row.
  - New event types need an `EVENT_TYPES` entry; don't add them casually.
  - No `SELECT *` in `_row_to_*`; asyncpg `$1` placeholders with casts.
  - New migrations are numbered; shipped ones are never edited.
- **Hari_Core's `AGENTS.md` rules (for any Hari work):**
  - The workspace softmax competition is the only gateway into the prompt.
  - No hard-coded heuristics (`if state.x > threshold`).
  - Asymptotic saturation updates with α = 0.25.
  - The LLM is a sensory organ, not a decision-maker.
  - The projection layer; observability through `DecisionTrace`.
  - Emergence over scripting; refraction, not mirroring.

## 4. System map: services, ports, stores, paths, IDs

| Service | Folder | Port | Store |
|---|---|---|---|
| RepoIntel (FastAPI + SPA dashboard) | `repointel-ai-2/backend` | 8000 | SQLite `repointel-ai-2/data/repointel.db`; Lab state in `data/lab/`; self-audit reports in `data/reports/` |
| ICE (FastAPI) | `ICE-improved/ice` | 8001 | Postgres + pgvector in Docker container `ice-pgvector` (volume `ice_pgdata`), DB `ice_cognitive`; tests use `ice_test` |
| ICE Streamlit UI | `ICE-improved/ice/ui` | 8501 | none; needs `API_BASE_URL=http://127.0.0.1:8001/api/v1` (its default is RepoIntel's port) |
| Research library | `research-library/` | stdio MCP, CLI | SQLite `research-library/data/library.db`; inbox `data/inbox/`; downloads `data/downloads/` |
| Ollama (workspace instance) | models in `.cache/ollama` | 11435 | `qwen2.5:3b`. The user's own Ollama on 11434 keeps its models in the user profile; don't pull models there |

Local state files:
- ICE: `ice/data/`
  - `fingerprints.json`: structural fingerprint cache;
  - `discovery_fields.json`: field bandit;
  - `search_router.json`: router examples;
  - `auto_discovery.json`: stall-trigger cooldowns;
  - `serendipity_store.sqlite`;
  - `code_understanding_store.json`.
- RepoIntel: `data/ice_outbox.jsonl`.

Caches and tools:
- `.cache/huggingface`: bge-base, FlashRank / MiniLM, UniXcoder, TinyBERT.
- `.cache/ms-playwright`: headless Chromium.
- `.cache/tools/bin/gitleaks.exe`: gitleaks 8.30.1, checksum-verified.
- `.cache/datasets/cpr`: the CPR-eval dataset (ODC-BY).

External folders (read-only):
- Hari_Core: `C:\Users\sreen\OneDrive\Pictures\Bharath Gitam\ai !411\Hari_Core`
  (a git repo; it has `.env` and `.venv`; never read its `.env`).
- Papers: `C:\Users\sreen\OneDrive\Pictures\Bharath Gitam\ai !411\hari research papers\hari research papers-oct15`
  (19 PDFs plus `Hari_Conversational_Intelligence_Research_Board_v4.md`,
  4,172 lines: the user's research board).

Important IDs:

| What | ID |
|---|---|
| RepoIntel repo: Hari_Core | `ccf1ce7c-c5e8-538a-9823-8d380d7c750a` (108 files) |
| RepoIntel repo: repointel-ai-2 | `209c838c-6b85-5d3c-a8ad-64a454fc1aa5` |
| RepoIntel repo: demo-web-shop | `fa6c1d90-547d-5875-be6e-7cf014f76d45` |
| ICE case "RepoIntel: Hari_Core" | `case_a97807251d52` |
| Hari goal 1 (P1): Hari introduces new conversational directions on her own, related or occasionally unrelated, without hard-coded heuristics | `goal_eec127598374` |
| Hari goal 2 (P2): resists sycophantic stance reversal, still updates on genuinely new evidence | `goal_e16e36d2c57f` |
| Hari goal 3 (P3): short, natural, context-sensitive turns | `goal_518c6ec94262` |
| repointel-ai-2 goals (auto-discovery has fired on both) | `goal_12133786c999`, `goal_e5ef953518a5` |

The three Hari goals were created by Claude from Hari's `AGENTS.md` and the
research board; the user may revise or archive them.

Model chains (LiteLLM, keys from `repointel-ai-2/.env`). Each service asks a
different provider at each position, and the local model is always last:

| Service | Order |
|---|---|
| RepoIntel | openrouter llama-3.3-70b → groq gpt-oss-120b → gemini-2.5-flash → mistral-small → groq gpt-oss-20b → local qwen2.5:3b |
| ICE | groq gpt-oss-120b → mistral-small → openrouter llama-3.3-70b → gemini-2.5-flash → groq gpt-oss-20b → local |
| Library | gemini-2.5-flash → groq gpt-oss-120b → openrouter llama → mistral → groq gpt-oss-20b → local |

Gemini's free tier allows about 20 requests per day.

MCP (`.mcp.json` at the workspace root, project scope; Claude Code asks for
approval on first use):

| Server | Tools | Built on |
|---|---|---|
| `repointel` | 22 (including the compact LLM-free `search_code`, `file_outline`, `read_lines`, `grep_code`) | Hand-written JSON-RPC |
| `ice` | 91 | Hand-written JSON-RPC |
| `research-library` | 7, plus the resource `library://overview` | Official MCP Python SDK 2.3 (`MCPServer`) |

All three were verified with the official SDK client.

## 5. What exists today, component by component

### RepoIntel (`repointel-ai-2`)
- Indexing: tree-sitter for Python, JS, TS, Java, Go, Rust, C# and C++; graph
  store; hybrid retrieval (BM25 + dense + graph, RRF, FlashRank rerank).
- Incremental updates via git status or a filesystem delta. They now **apply
  the repo's stored include/exclude patterns** (`repositories.config`).
- Analyzers:
  - the built-in rules;
  - semgrep;
  - `external_tools.py`: ruff with Bandit-derived `S` rules, vulture, radon,
    gitleaks (redacted, git-ignore aware), pip-audit (pinned requirements
    only).
- Auditor (`audit_analyzer.py`):
  - lifecycle check: entities that can be created and listed but have no
    reachable way to be removed;
  - APIs with no authentication anywhere;
  - dead UI endpoints, with two-sided dynamic-segment matching;
  - stubs and untested modules.
  - It is regression-tested on the old commit `94cf070`, where it finds the
    "no way to remove a repo" gap.
- Dashboard (`app/static/`, assets `?v=13`):
  - Overview (with Standards & Contract Audit and Self-audit cards), Ask,
    Findings, Priorities, Risk, Architecture, Health, Repositories, Lab, ICE
    link;
  - goal Done/Archive buttons on the ICE link page.
- Improvement Lab:
  - SEARCH/REPLACE or aider edits in a sandbox;
  - guards, including an AST-based anti-Goodhart guard;
  - baseline and after-change tests, a review by a second model, the review
    state, Apply/Revert;
  - Antigravity added a 3-attempt repair loop, automatic file selection,
    re-sync after apply, and ICE advice on failure.
- Self-audit (`app/core/selfaudit.py`):
  - every `SELF_AUDIT_INTERVAL_HOURS` (default 24; first run 10 minutes after
    start);
  - incremental re-index, new/resolved findings, ICE goal re-checks;
  - writes `data/reports/self_audit_*.md` and `.json`.
- Security:
  - `run_targeted_tests` is off by default (`AGENT_RUN_TESTS=1`); when on it
    runs in a sandbox copy with API keys stripped, and never for remote clones
    unless `AGENT_RUN_TESTS_REMOTE=1`;
  - `advise` honours `REQUIRE_AUTH`;
  - Lab writes are local-only when auth is off.
- MCP server:
  - protocol negotiation;
  - logs go to stderr in stdio mode (`LOG_STREAM=stderr`).

### ICE (`ICE-improved/ice`)
- Case engine: evidence, claims, hypotheses, contradictions, gaps, actions,
  decisions, goals with maturity and progress deltas, induction, research.
- Discovery (`case_engine/discovery.py`):
  1. restate the problem domain-neutrally;
  2. collect candidate fields from an OpenAlex census plus the LLM;
  3. pick diverse fields with Thompson sampling × DPP, pushed away from the
     home field;
  4. gather sources from OpenAlex, with arXiv and Semantic Scholar as
     fallbacks;
  5. put the **research library first**;
  6. re-rank by **structural fingerprints** (`fingerprint.py`, adapted from
     arXiv:2609.07595, combining original and domain-stripped wording with
     facet agreement);
  7. extract cards that cite real sources;
  8. attach GitHub implementations;
  9. check what's already in the repo (RepoIntel);
  10. store cards as case evidence and in `mechanism_lab`;
  11. queue promising papers in the library.
  - Reuse/adapt/reject feedback trains the field bandit.
- Router (`case_engine/router.py`): learned semantic routing between web and
  code (bge embeddings, seed examples, learns from outcomes); the regex is only
  a fallback.
- Research questions use the fields discovery picks
  (`research._cross_domain_questions`); the old lens templates remain only as
  the no-LLM fallback.
- Stall trigger: two maturity checks without improvement start discovery for
  that goal in the background (needs `AUTONOMY_LEVEL >= 1`; once a day per
  goal).
- Local embeddings (`engine/memory.py`, bge-base, 768-d); re-embed script; the
  model is warmed at start-up.
- Antigravity added:
  - the `Ask ICE` orchestrator (`case_engine/orchestrator.py`,
    `POST /cases/{id}/ask`);
  - webhook auto-cycles;
  - the LAB_PROPOSE action;
  - adjacent-goal proposals;
  - the web relevance filter;
  - the Streamlit Goals and Discovery Lab tabs.
- Fixes:
  - event-number race (advisory lock);
  - retrying file replace on Windows;
  - MCP stdin read in a thread, with protocol negotiation;
  - bounded query parameters;
  - jsonb payload decoding in the event and trace routes;
  - claim status route.

### Research library (`research-library/`, new third service)
- **Ingestion:** PyMuPDF and pymupdf4llm produce page-tagged Markdown, which
  is split into sections and chunks. References and back matter are not
  indexed. Copies are detected by file hash and by DOI.
- **Enrichment:** OpenAlex fills in DOI, year, venue, field, citations, the
  open-access PDF link and cited works.
- **Mechanism cards:** one LLM call per paper over its method sections.
  - Kinds: algorithm, model, design principle, measurement, empirical finding.
  - Each card carries a domain-stripped summary, evidence, formulas in LaTeX
    with a page number (and a verbatim/reconstructed flag), variables,
    assumptions, complexity, limitations, what transfers, inversions, a Python
    sketch (checked with `ast.parse`, untested), and facets.
- **Search:** FTS5 BM25, fused with bge embeddings when they exist. No
  embeddings have been computed yet (`python -m library embed`).
- **Acquisition queue:**
  - candidates come from cited works and from discovery;
  - ranked by distinct co-citation, relevance to `LIBRARY_INTERESTS` (the
    research board), citations and recency;
  - **downloads only after the user's yes**, given in an MCP elicitation
    dialog or with `python -m library approve`;
  - open-access PDFs come only from the URL OpenAlex reports, must start with
    `%PDF`, and are size-capped;
  - closed papers become `needs_user` requests: save the PDF into
    `research-library/data/inbox/`.
- **Current contents:**
  - 18 PDFs read; 16 unique papers (2 duplicates set aside);
  - 891 chunks; 85 mechanism cards (82 + 3 after one retry);
  - 37 formulas; 31 code sketches, 26 of which parse;
  - 318+ suggestions in the queue, plus discovery-added ones.
- **Note:** PyMuPDF is AGPL-licensed. Fine for personal research; check it
  before any distribution.

## 6. Measured results

| Measure | Result |
|---|---|
| Tests (2026-12-01) | RepoIntel **188 passed**; ICE unit **312 passed**, 3 skipped; ICE integration **132 passed** (real Postgres); library **7 passed**; serendipity engine 50 OK |
| RepoIntel coverage | **61%**, below the GitHub CI gate of 70% (`--cov-fail-under=70`). New modules are at 71–92%; gaps are in `llm_client`, `postgres_store` (0%), `baselines`, `graph_builder`, `investigator` |
| Cross-service smoke test | 26/26 checks; 300-request stress run at concurrency 20: 0 errors, p95 1.2 s (under load) |
| API fuzzing (Schemathesis, GET only) | About 3,800 requests; 0 server errors after fixes. Found an int4 overflow (500), event/trace jsonb decoding (400 for every case with events), and a slow first search |
| Browser checks (Playwright) | All 10 RepoIntel dashboard pages clean; all 8 Streamlit tabs render with no exceptions |
| MCP token saving (`scripts/measure_mcp_savings.py`, 6 questions) | 92% fewer tokens than grep-and-read-whole-files; right file found 5/6 vs 3/6. **Optimistic baseline:** realistic saving against Claude Code's own grep and line-range reads is perhaps 30–60% on exploration-heavy work |
| Plain text vs JSON on `search_code` output | 13% smaller (measured) |
| Learned router vs regex (`benchmark/router_eval.py`, 16 held-out questions) | 15/16 vs 9/16; the regex sent cross-field questions into the codebase |
| Discovery end to end (`benchmark/discovery_live.py`, 8 cases with expected cross-field answers) | Old domain-locked research **0/8**; discovery 1/8; discovery with structural ranking **3/8** (MMR, decorrelated backoff, ant-colony stigmergy); expected field reached 6/8. A rerun after the ranking change hit OpenAlex and Semantic Scholar 429s (no key then); not yet rerun with the key |
| CPR-eval cross-field retrieval (80-query sample, abstract subset, random R@10 = 0.17) | TF-IDF 0.28, bge 0.25, hybrid 0.29. On a 30-query LLM subset, original + domain-stripped query combined reached **0.43** (stripped alone 0.30–0.37). Small sample: indicative only |
| Hari_Core discovery (goal 1) | 5 broad fields (cognitive neuroscience, reinforcement learning, operations research, control theory, statistical physics). Strong cards: latching dynamics in Potts networks (cortical free association: topics as attractors, mostly related hops, occasional far jumps), potential-field gradients (Hari's "pressure fields"), latent topic Markov transitions, Boltzmann/temperature selection. It checked Hari's code and pointed at `engine/curiosity_graph.py`, `engine/attention.py`, `engine/generativity_estimator.py`. Library search was imprecise (refusal/trust cards; correctly not used). GitHub implementations were noise; GitHub returned 403 (rate limit) |
| Goal maturity on Hari goal 1 | Reported "connected, 3/3 checks" but backed by generic symbols (`HariState`, `generate_hari_response`, a logger): **over-optimistic**. The relevant modules (`curiosity_graph`, `pursuits`, `endogenous`, `volition_engine`) were not chosen. 48 s in-process; 96 s via RepoIntel when warm; about 6 minutes on first use while the embedder loaded |
| Autonomous chain (verified 2026-12-01) | Scheduled self-audit → re-index → ICE goal checks → stall detected on three goals → discovery ran in the background → cards stored → papers queued in the library for the user, with nobody starting it. Hari goal 1 stalled early because Claude's manual test checks counted |

## 7. History of decisions and their reasons

1. **Workspace `CLAUDE.md`** written first to map how RepoIntel and ICE connect
   (shared APIs, client wiring, fallback rules, running on Windows inside
   `C:\claude.env`).
2. **Integration hardening:**
   - one ICE client with circuit breaker, outbox and case resolution;
   - the OpenAPI contract test;
   - fallbacks never invent state;
   - stress-tested.
3. **RepoIntel dashboard rebuilt** (the user said it looked fake and outdated;
   "only shows contradictions" was a real bug).
4. **Pasted conversation on UCB / Thompson / DPP / Semantic Router / conformal
   OOD:**
   - DPP implemented; Thompson made the default;
   - a semantic router came later, built on the local embedder instead of
     adding the library;
   - conformal OOD not implemented (no concrete need yet).
5. **Ingestion of both projects from local paths works,** so no GitHub push
   was needed. Goal-driven research added.
6. **Repo removal, triage and background jobs added** (the user noticed there
   was no remove option).
7. **Improvement Lab** with aider/LiteLLM, guards, a second-model review,
   review/acknowledge and Revert. Evaluated live; Revert restored the file
   byte for byte.
8. **Antigravity worked on the projects** and covered much of the roadmap.
   Claude then verified it and found:
   - a security hole: `run_targeted_tests` executed repo code with the
     server's keys;
   - an auditor that missed the motivating case;
   - a circular benchmark;
   - anti-Goodhart gaps.
   All were fixed.
9. **Middle ground chosen:** these projects as MCP tools for Claude Code /
   Antigravity, not a replacement. Reasons: model quality is the limit;
   measured token savings exist.
10. **Researched the pasted MCP advice against official docs:**
    - Claude Code defers MCP tool schemas by default (tool search), so tool
      count costs little context;
    - a tree-of-tools router is unnecessary and would weaken per-tool
      permissions;
    - Skills over MCP (public beta, needs Claude Code ≥ 2.1.331; this install
      appeared to be 2.1.330), Tasks (GA) and Elicitation (GA) are real;
    - file uploads to MCP were not yet live;
    - `/context` and `/usage` exist; `/usage` attributes usage to MCP servers
      on subscription plans;
    - the main conversation's cache lasts 1 hour on a subscription; switching
      model resets it; changing effort on 5.5-series models keeps it.
11. **Research library as a separate service** (the user asked whether to
    separate it):
    - heavy, batch-oriented dependencies;
    - shared by all three consumers;
    - keeps ICE and RepoIntel lean;
    - same read-only pattern as RepoIntel's SQLite.
12. **Downloads always need the user's yes.** Their stated wish, and the
    safety rules.
13. **The user's own library is not "ideal ground truth".** The user said
    their research is biased and too direct. The library must not only
    reinforce it; see 9.1.

## 8. Bugs found and fixed (do not reintroduce)

RepoIntel:
- MCP `initialize` always answered `2026-07-28`, and SDK clients rejected it.
  It now negotiates (`negotiate_protocol`).
- JSON logs went to stdout and corrupted MCP stdio; use `LOG_STREAM=stderr`.
- Incremental updates ignored exclude patterns (the self-audit pulled
  `repomix.md` back in). Patterns are now stored and applied; excluded files
  are deleted.
- The maturity sync timed out at 60 s and reported ICE as unreachable; the
  timeout is now `ICE_SYNC_TIMEOUT` (300 s).
- Lab `proposal.json` read/write sharing violations on Windows; retried.
- Anti-Goodhart: `assert True` passed and guard-only edits were allowed; the
  guard is now AST-based and protected files are blocked.
- The agent test tool executed untrusted repo code with keys; now opt-in,
  sandboxed and scrubbed.
- `advise` routes lacked auth.
- Analyzer noise: B008/FastAPI `Depends`, password heuristics on
  `token_type`, vulture on decorated routes, gitleaks on empty `KEY=` and
  git-ignored `.env`, stdin `\r\n` on Windows breaking `git check-ignore`
  (now `-z`).

ICE:
- Event-number race (`case_events_case_id_event_seq_key`); fixed with a
  per-case advisory lock inside a transaction.
- The MCP server crashed on Windows (asyncio pipe on stdin); stdin is now read
  in a thread.
- `os.replace` PermissionError on state files (antivirus or indexer); retried
  via `case_engine/atomic_file.py`.
- The fingerprint index fell back to the real file when an *empty* index was
  passed (`__len__` made it falsy); use `is not None`.
- Event and trace routes returned 400 for every case with events (jsonb as
  text); explicit mapping and decoding.
- `after_seq` int4 overflow returned 500; query parameters are bounded.
- Unit tests loaded real models or read the real library; disabled in
  `tests/conftest.py`.
- The Streamlit client defaulted to RepoIntel's port; it now appends
  `/api/v1`, and the `ice-ui` launch config sets the base URL.

Library:
- Duplicate papers with different bytes; deduplicated by DOI.
- Duplicate copies inflated co-citation; distinct papers only.
- Papers already owned (no DOI) were suggested; matched by title.

## 9. Open work: unfinished, deferred, or done only partly

Ordered by importance for the user's goals.

### 9.1 Diversity, not bias (the user's latest and most important concern)
**Status 2026-12-01: first pass done (library queue, discovery fields,
research questions). Goal proposals not done. Nothing committed.**

The problem: the library's acquisition ranking was **exploitation only**
(co-citation and similarity to the user's interests), which narrows the
research. What was built:
- **`EXPERIMENT_MODE`** (default on) plus per-mechanism dials, in both ICE
  (`discovery.dial`) and the library (`diversity.dial`). The exploration share
  is 0.6 while experimenting and 0.25 quiet. Dials:
  - ICE: `ICE_DISCOVERY_EXPLORE_SHARE`, `ICE_DISCOVERY_DPP_LAMBDA`;
  - library: `LIBRARY_EXPLORE_SHARE`, `LIBRARY_DPP_LAMBDA`.
- **Library queue in two lanes** (`research-library/library/diversity.py`).
  - Near: the old score, DPP-diversified.
  - Far: structural match × novelty, × a Thompson draw per subfield, then a
    DPP conditioned on the near picks.
    - Structural match: TF-IDF of the candidate against the library's
      domain-stripped mechanism facets.
    - Novelty: subfield not owned, low topical similarity.
  - Every item is labelled with its lane and why it was picked.
  - Diversity scores for the list, for a near-only baseline, and for the
    library itself.
  - Approve/reject trains subfield arms and lane arms (`explore_arms` table).
  - New columns `field`, `subfield`, `abstract`, `explore_score`, `factors`
    (migrated in `store._migrate`).
  - `python -m library diversify` backfills metadata from OpenAlex
    (metadata only) and rescores.
- **ICE field selection in two lanes** (`select_fields`).
  - Near: the old DPP.
  - Exploration: sqrt(relevance) × Thompson draw × distance from home and from
    the near picks, then a DPP.
  - Labels: `lane` on picks, cards and research questions.
  - `result.diversity` includes `field_set_diversity`.
  - Reuse/adapt/reject also trains per-lane posteriors (`lane_stats()`).
- Measured on the real library (339 suggestions, 332 backfilled):
  - The library is narrow: 16 papers, 2.87 effective subfields, 57% in
    Artificial Intelligence, Gini–Simpson 0.58.
  - Top 12 of the old ranking: **1 subfield, diversity 0.20**.
  - Two-lane list (share 0.6): **12 subfields, 75% outside the library's
    subfields, diversity 0.96**.
  - Far-pick quality is mixed.
    - Good: a latent topic model with Markov transitions (the same structure
      as a Hari card); emotional valence and the free-energy principle.
    - Weak: blockchain legal contracts; the critical incident technique;
      visual place recognition.
  - Reason: TF-IDF structural matching is noisy, and the structural score is
    max-normalised, so the top item always scores 1.0.
- Still open in 9.1:
  1. Replace the TF-IDF structural match with the fingerprints
     (`ICE case_engine/fingerprint.py`) or with embeddings, once
     `python -m library embed` has run.
  2. Apply the lanes to **goal proposals** (Antigravity's adjacent-goal
     proposals).
  3. See the lane feedback move: there have been no approve/reject decisions
     yet.
  4. A live `ice_discover` run to see the lanes end to end. The running MCP
     server predates the change, so restart it first.
  5. Measure on `discovery_live` whether the exploration lane helps or hurts
     the 3/8 score.

### Principle: see the mechanism work before optimising it (applies to all experimental mechanisms)
Most of these mechanisms are experimental. At a "safe" low strength their
effect is invisible, and it becomes impossible to tell whether they did
anything at all. So, while experimenting:
- **Run experimental mechanisms at high strength: 45% to 80%.** Covers:
  - the exploration share in the library queue, discovery fields and
    research questions;
  - Thompson exploration;
  - DPP diversity weight;
  - how often the semantic router overrides;
  - stall-trigger sensitivity;
  - auto-discovery frequency;
  - and similar dials.
- **Make every firing visible:**
  - label each output with the mechanism that produced it (e.g. "exploration
    pick", "DPP-diversified", "router override", "stall-triggered");
  - log or trace it, in the spirit of Hari's `DecisionTrace`;
  - show it in reports and the dashboard.
- **One switch:** a dial per mechanism, plus a global `EXPERIMENT_MODE` that
  sets the high defaults. Production or quiet mode turns them down once the
  effect has been seen and measured.
- **Only then optimise.** Tune thresholds and shares with the benchmarks
  (`discovery_live`, `cpr_eval`, `router_eval`) instead of guessing.

### 9.13 Hari ↔ ICE lineage: transfer both ways
ICE grew out of Hari. ICE still contains Hari's engine: **61 module files with
the same names** (35 in `engine/`, 6 in `psyche/`, 17 in `models/`, 3 in
`providers/`; only `engine/prm_discriminator.py` is ICE-only). ICE then built
its own investigation layer on top (`case_engine/`).

Measured on 2026-12-01:
- 60 of the 61 files differ by hash, but most have identical line counts,
  which suggests line-ending or whitespace differences only. **To verify,**
  diff while ignoring whitespace and CRLF.
- Real divergence is in about 8 files, all larger on ICE's side:
  - `engine/events.py` (+71 lines);
  - `engine/generate.py` (+244);
  - `engine/health.py` (+68);
  - `engine/memory.py` (+32, local embeddings);
  - `engine/prediction.py` (+22);
  - small changes in `promotions.py`, `attention_instrumentation.py` and
    `config.py`.

The opportunity (the user's idea): both lineages improved independently, so
each has mechanisms the other lacks. Run a lineage diff and map mechanisms by
intention in both directions.
- **ICE → Hari (candidates):**
  - the serendipity engine (DPP, Thompson, Pixie random walk, taxonomy
    siblings) for Hari goal 1;
  - continuity of open questions and evidence across sessions;
  - goal maturity and progress tracking;
  - the learned router;
  - the structural fingerprints and cross-domain discovery, to feed Hari's
    curiosity graph with "unexpectedly related" topics.
  - Every transfer must respect Hari's `AGENTS.md`: only as workspace
    candidates through the softmax / pressure fields, asymptotic updates, no
    thresholds, observability.
- **Hari → ICE (candidates):**
  - the softmax workspace competition with pressure fields (to choose which
    gap or question ICE pursues next, instead of fixed scoring);
  - asymptotic saturation updates;
  - retrieval fatigue;
  - the curiosity graph of open questions with Hebbian co-activation;
  - narrative threads with completion estimates;
  - the projection layer;
  - `DecisionTrace` telemetry (which also serves the visibility principle
    above).
- **Method:**
  1. use RepoIntel on both repos;
  2. diff the shared modules for real logic changes;
  3. run 9.12 own-mechanism recall in both directions;
  4. propose transfers as Lab proposals (ICE side, inside the workspace) or as
     diffs for the user to apply (Hari side, outside the workspace).

### 9.14 Also from the user's prompts: not yet done (audit of 2026-12-01)
Collected by re-reading every prompt in the original chat.

1. **Think straight even with cheap or weak models.**
   - Not done: tuning the few remaining prompts against a metric instead of by
     hand, with DSPy's GEPA or MIPROv2 (`pip install dspy` / `gepa`), using
     the discovery and router benchmarks as the metric.
   - Also: a critic or self-consistency pass on important outputs; use the
     local model for bulk work and paid or strong models for judgment.
   - This was step 7 of the two-week plan and was never started.
2. **"Compare with industry standards; spot what important thing is
   missing."**
   - The auditor covers lifecycle, auth and contracts only.
   - Not done:
     - standards checklists per repo type (OWASP ASVS / API Security Top 10,
       12-factor, WCAG for UIs, testing pyramid and coverage, packaging and
       SemVer/changelog conventions);
     - a "mature-peer comparison": find popular projects of the same
       category (e.g. other dashboards, other agent memories) and list the
       features they have that ours lack. The user asked for this for the
       RepoIntel UI; it was done once by hand, not as a mechanism.
3. **"The projects should use each other's tools dynamically, when needed,
   instead of passing whole outputs every time."**
   - Partly done: compact MCP tools, bridges with breaker and outbox.
   - Not audited: payload sizes on ICE ↔ RepoIntel calls (e.g. goal sync and
     evidence ingestion send long texts), and calling only the tool needed
     rather than full pipelines.
4. **Recursive self-improvement on RepoIntel and ICE themselves.**
   - The loop exists: self-audit → goal checks → stall → discovery → Lab
     proposal (LAB_PROPOSE).
   - **Never run end to end live on the projects' own repos**, from a finding
     through a Lab proposal to apply/revert and a re-check showing whether the
     goal improved. Needs a test run inside the workspace.
5. **Antigravity should use the tools too.** Only Claude Code is registered
   (`.mcp.json`). Antigravity's own MCP config is not set up. Also: register
   the servers for sessions opened in other projects (Hari_Core, Dhrithi);
   that is at user scope, so the user does it. **Dhrithi has not been
   onboarded** (location unknown; ask the user).
6. **Optional tools the user asked to consider** (ask before installing):
   - **Context7** (`upstash/context7`): live, version-correct library docs;
     cheap and low-risk.
   - **Serena** (`oraios/serena`): symbol-level navigation through language
     servers.
   - **RTK** (`rtk-ai/rtk`): trims shell output such as test logs; Windows
     support unverified.
   - **Docling**: better formula extraction.
   - **CodeRankLLM**: GPU-only reranker.
7. **From the pasted UCB / DPP / Semantic Router / conformal OOD
   conversation:**
   - **conformal prediction / out-of-distribution detection** was not
     implemented;
   - a natural use: let the router and discovery **abstain** or flag "this is
     unlike anything seen" with calibrated confidence, instead of guessing.
8. **Hari goals 2 and 3** (sycophancy resistance; short natural turns) have
   goals but **no discovery or maturity runs yet**. The user's research board
   (sections on sycophancy, length bias, ToM, datasets, model archaeology,
   unlearning) is a ready source of goals, for the onboarding of 9.2.
9. **Production-readiness asks from the start:**
   - real test cases, stress tests and limits are done for the integration;
   - not yet for the library (concurrent ingestion, large PDFs, corrupt files)
     or for discovery under rate limits.
   - "When cutting things, check very carefully": keep using the Lab guards
     and never weaken them.
10. **Pushing to GitHub** (the user's repos `3greenhornet/Repo-Intel` and
    `3greenhornet/ICE-Investigation-Continuity-Engine`) is still pending. Ask
    before committing or pushing; `research-library` has no repository yet.

### 9.2 Repo onboarding: "treat any repo as its own"
- Missing: on ingest, ICE reads README / AGENTS / docs / code, infers intent,
  **proposes** goals with success criteria (`origin='ice_proposal'`), compares
  against standards (auditor and analyzers), and starts research. The
  scheduled loop then continues.
- Today, goals were created by hand (Hari).
- The pieces exist: intent profile, goal decomposition, adjacent proposals,
  the auditor, discovery, the stall trigger.

### 9.3 Encode the user's own working process as mechanisms (not prompts)
- Claim verification against primary sources before storing.
- A "what did we miss?" gap pass after each step.
- Reuse-first search for existing tools before building.
- Cross-field discovery.
- Asking for papers when they matter.
- Honesty labels: verified, reconstructed, proposal.
- Package as a **Skill over MCP** playbook served by the servers (needs Claude
  Code ≥ 2.1.331).

### 9.4 Goal-to-code matching for abstract goals
- On Hari it was over-optimistic and generic.
- Ideas:
  - use the goal's domain-stripped fingerprint;
  - match against module-level summaries;
  - require evidence from the modules most related to the success criteria;
  - penalise matches on generic symbols.
- Add a benchmark from known Hari goal → module mappings.

### 9.5 MCP integration, still to do (agreed plan)
- Move the RepoIntel and ICE servers onto the official MCP SDK (the library
  already uses it). That unlocks:
  - **Tasks** for discovery (2–8 minutes), the self-audit (5 minutes) and
    indexing;
  - **Elicitation** for destructive actions;
  - **Resources**: project brief and architecture;
  - **Skills**: workflow playbooks.
- Curate ICE's 91 tools to about 10 core ones, plus consistent namespacing
  (`ice.goals.*`, `ice.discovery.*`, `repointel.search.*`).
- Plain-text tool output instead of JSON (13% smaller).
- A `project_brief` tool and resource (about 500 tokens: goals, decisions,
  open questions, recent changes) to replace re-explaining context.
- A Claude Code hook: run ruff and the affected tests after edits.
- **Claude has not yet used the MCP tools in a real session.** They were
  registered mid-session, and Claude Code loads them only in a new one. The
  first new chat should use them for real and measure.
- Other projects (Hari_Core, Dhrithi) need the servers registered at **user
  scope** (outside the workspace; the user runs the command) or a
  project-scoped `.mcp.json` inside their folder (outside the workspace;
  the user must decide).

### 9.6 Library quality
- **Search precision:** BM25 OR-queries pull loosely related cards (refusal
  cards for a topic-shift problem). Compute embeddings
  (`python -m library embed`, about 15–25 minutes for 891 chunks) and add a
  relevance gate.
- **Card "transfers" are shallow** with fallback models: they stay in the
  original domain. Consider a second pass with the best available model, or a
  critic pass.
- **Formulas are reconstructions** until checked on the page. Docling (MIT,
  heavier) is optional for formula-heavy papers.
- Two papers are not in OpenAlex (the SCAB framework, the IJARCCE
  affective-computing paper): no metadata.
- A **paper-level "needs full text" signal:** when only an abstract exists,
  ask for the PDF.

### 9.7 Discovery quality
- 3/8 on the benchmark is progress, not success. **Rerun
  `benchmark/discovery_live.py` now that the OpenAlex key exists,** then
  improve from the results.
- GitHub implementation matching is noisy, and the unauthenticated API
  rate-limits (403). A `GITHUB_TOKEN` (read-only, no scopes) would help: ask
  the user.
- The CPR-eval sample is small (80 / 30 queries); about 1 abstract per second
  makes the full run take hours.

### 9.8 Antigravity's additions that need fixing
- **The webhook auto-cycle has no debouncing:** a burst of high-severity
  findings starts one LLM-heavy investigation cycle per event. Needs one cycle
  per case at a time with a minimum interval.
- Its failures are silently swallowed (`except Exception: pass`); log them.
- The orchestrator's `is_status_only_query` is a keyword regex; use the
  learned router.

### 9.9 Single UI
- RepoIntel's SPA has Goals, Research and Done/Archive, and a read-only
  hypothesis list.
- Missing:
  - Ask ICE;
  - a **Discovery page** (mechanism cards, sources, implementations,
    reuse/adapt/reject feedback);
  - a **Library page** (search, the queue with approve buttons, the inbox);
  - hypotheses and actions with approve/reject.
- Streamlit can stay as a developer view.

### 9.10 Tests and coverage
- RepoIntel coverage 61% vs the CI gate of 70%. A separate session was
  proposed: behavioural tests for `llm_client`, `graph_builder`,
  `postgres_store`, `baselines`, `investigator`, `query_pipeline`, `server`.
- The old ICE research-question lens templates and the induction fault
  templates remain as fallbacks (hard-coded).
- The web relevance cutoff (0.18) has not been calibrated.

### 9.12 Own-experience first, then challenger research (the user's own discovery path)
How the user actually found MMR: from their own experience (an NLP syllabus),
recognised that it fits the intention, integrated it, then kept researching
for better, newer, standard approaches instead of settling. The projects
should follow the same path, by mechanism:

1. **Recall by intention from our own work.** Build an index of the
   mechanisms already implemented across the user's repos, matched by intention
   and structural fingerprint rather than keywords. It covers:
   - ICE: the serendipity engine (DPP, Thompson, Pixie random walk, taxonomy
     siblings), the router, fingerprints, the stall trigger;
   - RepoIntel: the reranker, the auditor;
   - `ICE-improved/chatbot-recommender/`;
   - Hari_Core;
   - the `mechanism_lab` catalogue;
   - the research library.
   When a goal, thought or idea in any repo matches, say "we already have a
   mechanism for this intention" and point to the code.
   **Concrete miss today:** Hari goal 1 (related and occasionally unrelated
   topics, painting → sculpture) maps directly to ICE's serendipity engine,
   whose taxonomy docstring uses that exact example, and to
   `chatbot-recommender`. Discovery did not surface either, because it searches
   papers and the library, never the user's own code.
   Intent sources:
   - stored goals and intent profiles;
   - README / AGENTS / docs;
   - the code itself (docstrings, module purposes);
   - the user's notes.
2. **Then challenger research.** For a recalled mechanism, automatically
   search for newer, stronger or more standard alternatives:
   - recency-filtered OpenAlex / arXiv;
   - other fields via discovery;
   - maintained implementations.
   Compare against the current one on a benchmark (or define one), and
   recommend keep, upgrade, or combine. Record the decision in
   `mechanism_lab`.
3. **Then adapt across repos.** Propose how the recalled or upgraded
   mechanism transfers into the target repo's rules (for Hari: only through
   softmax / pressure fields, no thresholds), as a Lab proposal or diff.

### 9.15 Interview readiness (user request, 2026-12-01)
- Done: `docs/interview/REPOINTEL_INTERVIEW.md` and `docs/interview/ICE_INTERVIEW.md`.
  - Both go from foundations to intermediate, covering 4 core pieces each,
    with exact files and functions, formulas, measured numbers, likely
    questions and exercises.
- Next session:
  1. Rewrite both projects' READMEs: accurate, measured results, a
     one-command demo, honest limits.
  2. Harden the 8 core pieces so each is tested and proven, not half-built:
     - RepoIntel: hybrid retrieval, parsing and incremental indexing, the
       ICE client, evidence-first answering and the MCP tools;
     - ICE: event-sourced state, evidence ingestion, discovery, the router.
  3. Then push to GitHub (ask first).

### 9.11 Housekeeping
- **Nothing from 2026-11-28 onward is committed.**
  - RepoIntel `main` is 1 commit ahead of GitHub; ICE is 3 ahead (Antigravity's
    commits, unpushed).
  - All later changes are uncommitted working-tree changes.
  - `research-library/` and the workspace root are not git repositories.
  - Ask before committing or pushing.
- `CLAUDE.md` has grown to about 25 KB, loaded every session. Trim it to about
  8 KB and move the details into `docs/`.
- A project registry (repo ↔ ICE case ↔ library collection ↔ goals) for
  onboarding new projects like Dhrithi.
- The Lab cannot modify Hari_Core (outside the workspace). For Hari
  experiments: either Lab proposals produce diffs the user applies, or the
  user copies Hari_Core into the workspace. The user decides.

## 10. The user's open concerns and questions

Stated in their own terms during the chat:

- "Is all this possible?" Mostly yes. The limits are free-model reasoning
  quality, laptop CPU speed, and judgment calls that stay with the user.
- "Where does all this information get stored, and does it need to be
  separate?" Section 4. The three services are separate; a registry is still
  missing.
- "Are the MCPs saving tokens or making it worse?" Not yet used in a real
  session; see 9.5 and 11.
- "Do the test suites take so long, and are we wasting tokens running them
  every turn?" See 11.
- "My research is biased and too direct; the system must diversify, not copy
  me." See 9.1.
- "Never only read abstracts; ask me to download login-only papers." Built (the
  queue plus `needs_user`); make it proactive inside discovery (9.6).
- "Show mechanisms like an expert: formulas, code, inversions, conversions, not
  random library searching." Built (cards); quality depends on the model (9.6).
- "Tell me about McAfee interference." See 12.
- "Ask immediately for anything external." Standing instruction.
- "Single UI or Streamlit?" See 9.9.
- "Replace Claude Code or Antigravity?" Judged a far stretch; use the middle
  ground.

## 11. Tokens and usage: what costs what

- **The biggest cost is a long conversation.** Every turn re-sends the whole
  history. The chat this file came from was enormous; that, not MCP, drove the
  usage.
- **Pasting the directive costs about 8–10k tokens each time.** Now it's in
  `docs/MASTER_DIRECTIVE.md`; say "follow docs/MASTER_DIRECTIVE.md" instead.
- **Test suites:**
  - wall-clock times: RepoIntel 6–22 minutes, ICE unit 30 s to 3 minutes, ICE
    integration about 5 minutes, library about 12 s;
  - token cost is small (only the last lines are read), but each run adds
    tool calls;
  - **practice: targeted tests while working, full suites once at the end of a
    task.**
- **MCP:** tool schemas are deferred by default in Claude Code, so connecting
  costs little; savings come from compact tools replacing whole-file reads.
- Practices:
  - one task per session; `/compact` with a focus note on long tasks;
  - subagents for broad searches;
  - `/context` and `/usage` to check where tokens go;
  - don't switch models mid-session (it resets the cache).

## 12. External things only the user can do

- **McAfee:** if real-time scanning is on, exclude these folders. File-lock
  errors and a slow Docker start appeared today and are typical of antivirus
  scanning.
  - `C:\claude.env\intel-ice-workspace\.venv`
  - `C:\claude.env\intel-ice-workspace\.cache`
  - `C:\claude.env\intel-ice-workspace\research-library\data`
  - `C:\claude.env\intel-ice-workspace\repointel-ai-2\data`
  - `C:\claude.env\intel-ice-workspace\ICE-improved\ice\data`
- **Docker Desktop** sometimes needs a second launch before its engine
  starts.
- **Optional keys:**
  - `GITHUB_TOKEN` (read-only) for GitHub search limits;
  - `SEMANTIC_SCHOLAR_API_KEY` to stop 429s;
  - both go in `repointel-ai-2/.env`.
- **Claude Code update** to ≥ 2.1.331 for Skills over MCP.
- **Approve the three MCP servers** when Claude Code first asks.
- **Login-only papers:** download them yourself into
  `research-library\data\inbox\` when the queue lists them as "needs you".
- Decide whether Hari_Core may be copied into the workspace for Lab
  experiments (9.11).

## 13. How to start and run everything

```powershell
# 1. Database (Docker Desktop must be running)
docker start ice-pgvector

# 2. All services (opens windows; workspace Ollama on 11435, RepoIntel 8000, ICE 8001)
cd C:\claude.env\intel-ice-workspace
.\scripts\start-both.ps1
```

In the Claude desktop app, `.claude/launch.json` has the configs `repointel`,
`ice`, `repointel-loadtest` (rate-limit exempt, self-audit off), `ollama` and
`ice-ui`.

Research library:

```powershell
cd C:\claude.env\intel-ice-workspace\research-library
$env:LIBRARY_SOURCES = "C:\Users\sreen\OneDrive\Pictures\Bharath Gitam\ai !411\hari research papers\hari research papers-oct15"
$env:LIBRARY_INTERESTS = "$env:LIBRARY_SOURCES\Hari_Conversational_Intelligence_Research_Board_v4.md"
..\.venv\Scripts\python.exe -m library status
..\.venv\Scripts\python.exe -m library search "topic switching with occasional far jumps"
..\.venv\Scripts\python.exe -m library queue
```

## 14. Verification commands

```powershell
cd C:\claude.env\intel-ice-workspace\repointel-ai-2\backend
..\..\.venv\Scripts\python.exe -m pytest tests\unit tests\integration -q

cd C:\claude.env\intel-ice-workspace\ICE-improved\ice
..\..\.venv\Scripts\python.exe -m pytest tests\unit -q
$env:DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:5432/ice_test"
..\..\.venv\Scripts\python.exe -m pytest tests\integration -q

cd C:\claude.env\intel-ice-workspace\research-library
..\.venv\Scripts\python.exe -m pytest tests -q

cd C:\claude.env\intel-ice-workspace
.venv\Scripts\python.exe scripts\integration_smoke.py --ri http://127.0.0.1:8000 --ice http://127.0.0.1:8001
```

Benchmarks (ICE `benchmark/`): `discovery_live.py`, `cpr_eval.py`,
`router_eval.py`. RepoIntel: `scripts/measure_mcp_savings.py` and
`scripts/ui_probe.py --url http://127.0.0.1:8000`.

## 15. How to start the new chat

1. Open Claude Code (desktop app, Code tab) with the folder
   `C:\claude.env\intel-ice-workspace`. Approve the `repointel`, `ice` and
   `research-library` MCP servers when asked.
2. Start Docker Desktop, then run `docker start ice-pgvector` and
   `.\scripts\start-both.ps1`, or ask Claude to start the launch configs.
3. First message to paste:

   > Read docs/HANDOFF.md and docs/MASTER_DIRECTIVE.md first and follow
   > them. Use the repointel, ice and research-library MCP tools instead of
   > reading whole files. Task for this session: [pick ONE from section 9,
   > e.g. "9.1 diversity of the library and discovery", or "9.2 repo
   > onboarding"]. Ask me immediately if you need anything external.
   > Targeted tests while working, full suites once at the end. Don't commit
   > unless I ask.

4. **One task per session.** Suggested order:
   1. 9.1 diversity;
   2. 9.12 own-mechanism recall plus challenger research (pairs naturally with
      9.1; start with Hari goal 1 ↔ ICE's serendipity engine), together with
      9.13, the Hari ↔ ICE lineage transfer;
   3. 9.2 onboarding;
   4. 9.5 MCP SDK migration with Tasks, Elicitation, Skills and the project
      brief, then the `CLAUDE.md` trim;
   5. 9.4 goal matching;
   6. 9.8 Antigravity fixes;
   7. 9.9 single UI;
   8. 9.6 / 9.7 quality passes;
   9. 9.10 coverage (a separate session).
5. At the end of each session, ask Claude to update this file (sections 5, 6,
   9) so the next chat starts from the truth.
