# AGENTS.md — intel-ice-workspace (Always-On Workspace Rules)

**Read `docs/PLAN.md` first** (intentions, current state, the one active focus, idea backlog). At the end of a session update its §3 and §8; put new ideas in §6, never straight into active work.

These rules apply automatically in every session in `C:\claude.env\intel-ice-workspace` (Antigravity and other coding agents). See also `CLAUDE.md` for full architecture notes, `docs/HANDOFF.md` for project context, and `docs/MASTER_DIRECTIVE.md` for research priorities.

## 1. MCP-First Tool Policy (Mandatory by Default)
Whenever **`repointel`** and **`ice`** MCP servers are connected:
1. **RepoIntel MCP FIRST for codebase search, navigation, and analysis** (never fall back to raw `grep`/`rg`/`Select-String` or full-file shell reads across indexed repos unless checking uncommitted git diffs, untracked files, or non-indexed files):
   - `search_code` — semantic + BM25 + graph hybrid lookup (`NO LLM call`)
   - `grep_code` — exact regex/literal matches (`NO LLM call`, max 50 matches)
   - `file_outline` — functions, classes, and signatures without file body
   - `read_lines` — exact 1-indexed line ranges (`max 400 lines`)
   - `find_symbol_references`, `get_architecture`, `get_impact`, `find_findings`, `list_gaps`, `get_health_score` — call/impact graphs and analyzer findings
   - **Indexed `repo_id`s (`repointel.db`):**
     - `dhriti-repo`: `16bcd562-76d0-56d5-88f5-0c3a348842d4`
     - `ICE-improved`: `d364e987-d31b-534e-a3ff-4b6e340a8a0d`
     - `repointel-ai-2`: `209c838c-6b85-5d3c-a8ad-64a454fc1aa5`
     - `Hari_Core`: `ccf1ce7c-c5e8-538a-9823-8d380d7c750a`
2. **ICE MCP FIRST for investigation cases, goals, evidence, hypotheses, decisions, and discovery**:
   - In compact mode (`ICE_MCP_MODE=compact`), use the 7 core tools (`ask_ice`, `get_case_summary`, `list_cases`, `ice_list_goals`, `ingest_evidence`, `ice_discover`, `decide`) plus `ice_find_tools` -> `ice_call_tool` (1 hop to all specialist tools).
   - Never query `ice_cognitive` ad-hoc with SQL when an ICE MCP tool provides the state.
   - **Write-back to ICE (Mandatory):** Whenever you discover a real bug, gap, dead end, architectural decision, or user requirement/priority during a session, store it immediately in the repo's active ICE case (`ice_record_agent_note` / `ice_create_goal` / `ingest_evidence`) — never leave important findings only in chat.
3. Keep RepoIntel current after commits: `ICE-improved` and `repointel-ai-2` have non-blocking `post-commit` hooks running `scripts/refresh_repointel.py`, or call it manually if uncommitted/offline edits accumulate.

## 2. Hard Engineering & Benchmark Discipline
- **Workspace boundary:** Keep all files, scripts, DBs, and edits inside `C:\claude.env`. External repos (`Hari_Core`, `dhriti-repo`, papers) are read-only.
- **Python environment:** Always use `C:\claude.env\intel-ice-workspace\.venv\Scripts\python.exe` with `$env:LITELLM_LOCAL_MODEL_COST_MAP='True'`.
- **No benchmark answer leakage:** Never place examples, counts, hosts, or answers from `ICE-improved/ice/benchmark/cases/*` into production prompts (`prompts.py`) or judge rubrics (`benchmark/*.py`). Keep `tests/unit/test_benchmark_prompt_leakage.py` passing.
- **Independent evaluation & honest reporting:** Benchmark judges must never fall back to the detector's primary models (`cloudflare/*`, `groq/qwen/*`). Always run benchmarks against `*_eval` DBs (`ice_eval`), record exact `detector_models` and `judge_models` per run, and distinguish smoke tests from quality metrics.
- **Pre-commit check:** Run `powershell -ExecutionPolicy Bypass -File scripts/fast_check.ps1` before committing.
