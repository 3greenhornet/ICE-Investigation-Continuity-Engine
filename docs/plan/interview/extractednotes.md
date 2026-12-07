First, let me answer your two questions directly and honestly:

1. **Why you don't feel ICE saving tokens yet — and whether it's contributing:**
   - **RepoIntel** already saves tokens on code lookups (`-30%` input tokens measured in `repointel-ai-2/benchmarks/agent_ab/results/summary_v192.md`).
   - **ICE** is *not* a single-turn token saver — its job is saving wasted work **across sessions** (not repeating dead ends) and catching hidden contradictions. Today it still mostly works when pushed (`autopilot_run.py` / MCP calls) because we haven't left the background autopilot running continuously or run `E0` across multi-session tasks yet.
   - **Dogfooding *did* already pay off:** running ICE on itself today caught a real bug (`induction.py` firing ops-incident templates on `research` cases) that we fixed immediately.

2. **"Does that mean I have nothing to demo or study for my interview in 1 week?"**
   - **Not at all.** You do **not** need the finished autonomous V2 vision to crush an interview or LinkedIn demo.
   - What you already have working and measured in **ICE** today is plenty to be deeply credible:
     - **Event-sourced Postgres case state** (with a real concurrency bug & advisory-lock fix),
     - **Evidence provenance + echo/duplicate clustering** (cosine `0.95`, local `bge-base`),
     - **Cross-domain discovery** (Thompson sampling × DPP, `0/8 -> 3/8`),
     - **NLI contradiction prefilter** (`-72.6%` LLM calls, `0.971` precision), and
     - **Learned semantic router** (`15/16` vs `9/16` regex).
   - **Interview secret:** saying *"X works and is measured (`-72.6%` LLM calls); Y is still `2/5` because the extractor paraphrases conflicts away — here's what we found"* makes you sound like a **real engineer**, not someone overselling an AI toy.

---

# ICE — Step 1 of 3: Live Demo & End-to-End Walkthrough

*(Pacing this step-by-step so it's not a wall of text. We'll do Step 1 now, then Hero Mechanisms in Step 2, then your 1-Week Plan in Step 3, then RepoIntel.)*

### The Demo Story (LinkedIn / Interview Pitch, 30 seconds)
> "Normal AI chats have amnesia: every new chat forgets what you tried, what you ruled out, and what contradicted what. **ICE (Investigation Continuity Engine)** is a structured case file in **PostgreSQL** so investigations survive across weeks, every conclusion traces back to its source, and it can search *other scientific fields* when you're stuck."

### Concrete Live Demo Scenario (5 steps, input → output)
Imagine investigating: **"Why are checkout requests timing out after yesterday's deploy?"**

1. **Input enters through one door (`case_engine/evidence.py::ingest_evidence`):**
   - You (or RepoIntel) feed in 2 logs and 1 doc:
     - Log A: *"Auth service is healthy on port 8001"*
     - Doc B: *"Deploy notes say timeout was raised to 30s"*
     - Log C: *"Auth service is unhealthy on /login"*
   - **Plain-English basics:**
     - **PostgreSQL ("Postgres"):** A serious database server (unlike a single-file SQLite notebook) that safely handles multiple programs reading and writing at once.
     - **Transaction:** An "all-or-nothing" wrapper around database writes — either *both* the evidence and its log entry save together, or *neither* saves, so state never ends up half-written.
   - **What ICE does here:** Records **where** each item came from (`HUMAN`, `TOOL`, or `URL`), turns the text into a **768-number meaning vector ("embedding")** locally on your laptop (`BAAI/bge-base-en-v1.5`), and checks if any two items are ≥ `0.95` similar (so 5 copies of the same log don't count as 5 independent proofs).

2. **Every change writes one line to an immutable diary (`case_engine/__init__.py::_emit_event`):**
   - Every write goes through `case_engine/` (never straight from an API route to SQL) and appends one row to `case_events` (`event_seq = 1, 2, 3...`).
   - You can always answer: *"Why did ICE believe Hypothesis X on Tuesday?"* by reading the diary up to Tuesday.

3. **Claims & Contradiction Check (`case_engine/claim.py`, `case_engine/contradiction.py`):**
   - ICE splits evidence into atomic **claims**, pairs candidates (`find_contradicting_claims`), runs a **fast local NLI model** (`nli-deberta-v3-small`) to skip obvious non-conflicts for free (`0` LLM calls), and sends only real suspects to the LLM judge.
   - Output: flags the conflict between *"Auth service is healthy"* and *"Auth service is unhealthy"*.

4. **Hypotheses & Next Best Action (`case_engine/induction.py`, `case_engine/cycle.py`):**
   - ICE generates competing explanations (hypotheses) with confidence scores and testable predictions, and `run_investigation_cycle` picks the next best action (`COMPARE` the conflict, `RUN_TEST` to separate two hypotheses, or `SEARCH`).

5. **Where does `SEARCH` go? (`case_engine/router.py` + `case_engine/discovery.py`):**
   - **Semantic Router:** Decides whether a question belongs to the **codebase** (via RepoIntel) or the **web / research** — and learns from which searches actually produced useful evidence.
   - **Cross-Domain Discovery:** If you're stuck, it strips domain jargon (e.g. *"chatbot topics"* → *"select items balancing value and novelty"*), uses **Thompson sampling × DPP** to pick diverse fields (like Information Retrieval or Ecology), searches OpenAlex/arXiv, and extracts mechanism cards that must cite real sources.

---

**Check-in before Step 2:**
Does this end-to-end flow (one ingestion door → event diary → contradiction prefilter → hypotheses/actions → semantic router/discovery) make sense in plain English? If anything in Step 1 feels fuzzy, ask now — otherwise say **"next"** for **Step 2 (the 3 Hero Mechanisms & what breaks if you remove them)**.


# ICE — Step 2 of 3: The 3 Hero Mechanisms (and What Breaks Without Them)

In an interview, **do not try to explain all ~90 tools**. Master these **3 hero mechanisms** deeply.

---

### Hero 1: Event-Sourced Case State & the Concurrency Lock (`case_engine/__init__.py`)
- **The problem it solves:** Two background jobs write to the same investigation case at the exact same moment. Both read *"latest event number is 41"*, both try to save `#42`, and Postgres crashes with a duplicate-key error.
- **Plain-English basics:**
  - **Race condition:** When two tasks run at the same time and the result depends on who finishes first.
  - **Transaction-scoped advisory lock (`pg_advisory_xact_lock`):** Instead of locking a database row, Postgres hands out a temporary "talking stick" keyed by `case_id`. Writer B waits until Writer A commits `#42`, then Writer B reads `42` and saves `#43`. Different cases never block each other, and the lock auto-releases when the transaction ends.
  - **One write door (`case_engine/`):** API routes and UI can never write SQL directly; every state change emits exactly one row in `case_events`.
- **What breaks if removed:** Concurrent writers (autopilot + webhooks + goal sync) collide on `event_seq`, or partial updates happen without diary entries — so *"why did ICE believe this on Tuesday?"* becomes unanswerable.

---

### Hero 2: Evidence Independence + Local NLI Contradiction Prefilter (`evidence.py`, `contradiction.py`)
- **The problem it solves:**
  1. **The "five newspapers" trap:** If 5 logs copy the same alert, naive systems treat it as 5 independent proofs and become overconfident.
  2. **The $O(N^2)$ LLM cost trap:** Checking every pair of 50 claims with an LLM burns quota and triggers false alarms.
- **How it works:**
  - **Duplicate clustering (`0.95` cosine similarity):** Local `bge-base` embeddings group near-identical evidence into one `duplicate_cluster_id` so echoes count once. AI-generated guesses (`MODEL_INFERENCE`) are down-weighted (`0.4` or `0`), never treated as ground truth.
  - **Local NLI prefilter (`nli-deberta-v3-small`):** Runs locally on CPU in milliseconds. Pairs below `0.10` contradiction probability skip the LLM completely; only real suspects go to the LLM judge.
- **Measured numbers:** Cut contradiction LLM calls by **-72.6%** (`57.6 → 15.8` calls/case), achieved **0.971** NLI precision (`38/40` non-contradictions skipped with `0` LLM calls), and reduced semantic false positives (`3 → 1`).
- **What breaks if removed:** Without duplicate clustering, repeated alerts inflate confidence. Without the NLI prefilter, LLM calls jump ~3.6× and false positives triple. *(Honest limit to mention: end-to-end recall is still `2/5` because claim extraction sometimes paraphrases conflicts away.)*

---

### Hero 3: Cross-Domain Discovery (Thompson × DPP) & Learned Semantic Router (`discovery.py`, `router.py`)
- **The problem it solves:**
  1. Ask an LLM *"how do I stop my chatbot from repeating topics?"* and it only searches AI papers—missing **MMR** from Information Retrieval.
  2. A keyword regex kept routing *"where is..."* or cross-field questions to the wrong place (codebase vs web).
- **How it works:**
  - **Domain-neutral abstraction + Thompson × DPP:** Strips domain jargon, scores scientific fields with **Thompson sampling** (Beta distribution balancing *trying new fields* vs *reusing proven ones*), and selects a **diverse set** at once using a **DPP** (Determinantal Point Process — penalizes picking 3 near-identical fields).
  - **Learned Semantic Router (`SemanticRouter`):** Compares a query's embedding to past successful route examples (k-nearest neighbors), **abstains** (`None` → regex fallback) when the margin is too close, and learns whenever a routed search yields real evidence.
- **Measured numbers:** Discovery improved from **`0/8` → `3/8`** on cross-field benchmark problems; Semantic Router hit **`15/16`** accuracy vs **`9/16`** for regex.
- **What breaks if removed:** Without DPP + abstraction, discovery stays stuck in the home field (`0/8`). Without the semantic router + abstain rule, search queries misroute (`9/16`).

---

**Check-in before Step 3:**
If an interviewer asks *"what happens if you remove the NLI prefilter?"* or *"why an advisory lock instead of `SERIAL`?"*, do these 3 answers feel clear? Say **"next"** for **ICE Step 3 (your focused 1-week study & practice plan)**, and then we'll do **RepoIntel**!

# ICE — Step 3 of 3: Your 1-Week Study & Practice Plan

You already pushed your study pack to `ICE-improved/docsfornersu/`. Don't read random code files—follow this 7-day sequence (~45–60 min/day):

- **Day 1 — Fundamentals + ICE Memory (`00_foundations.md` + `04_how_ice_remembers.md`):**
  - *Concepts to nail:* process vs port, HTTP, Postgres vs SQLite, **transactions**, **event sourcing**, **race condition**, and **advisory locks**.
  - *Practice:* Draw the 4 planes on paper (`app/ → case_engine/ → evidence.py → Postgres`) and draw the 2-writer `event_seq = 42` collision timeline + `pg_advisory_xact_lock` fix.
- **Day 2 — Evidence Provenance & NLI Prefilter (`05_where_evidence_came_from.md`):**
  - *Concepts to nail:* **embeddings**, **cosine similarity** (`0.95` cluster), **independence of evidence** ("five newspapers"), why `MODEL_INFERENCE` weight is `0.4`, and why NLI (`-72.6%` LLM calls) sits before the LLM judge.
  - *Practice:* Explain why you can't mix two embedding models in one DB without re-embedding (`reembed_evidence.py`).
- **Day 3 — Cross-Field Discovery & Routing (`06_searching_other_fields.md` + `07_deciding_where_a_question_goes.md`):**
  - *Concepts to nail:* **explore vs exploit**, **Thompson sampling** (Beta distribution vs ε-greedy/UCB), **DPP** (set diversity via determinant vs MMR), and **semantic router + abstaining** (`15/16` vs `9/16`).
  - *Practice:* Compute the 2×2 DPP example by hand (`det = 1 - 0.9² = 0.19` vs `1 - 0.1² = 0.99`).
- **Day 4 — Live ICE Demo Dry Run (`ICE_INTERVIEW.md` + Streamlit `8501`):**
  - Run `.\scripts\start-both.ps1`, open `http://127.0.0.1:8501`, and practice a **3-minute walkthrough** of `case_overview` → `evidence_graph` → `hypothesis_board` → `investigation_trace` → `discovery_lab`.
- **Days 5–6 — RepoIntel (`01`, `02`, `03` + `REPOINTEL_INTERVIEW.md`):**
  - Hybrid search (BM25 + embeddings + graph + RRF + FlashRank), AST/Merkle indexing, circuit breaker + durable outbox + `-30%` token benchmark. *(We'll walk through RepoIntel next!)*
- **Day 7 — Mock Pressure Test (`08_not_getting_stuck.md`):**
  - Practice answering out loud without notes: *"Why not just use a vector DB / RAG?"*, *"What breaks if you remove X?"*, *"How much of this did AI write?"* (own the architecture, invariants, bugs found, and honest limits like `2/5` contradiction recall).

---

That completes **ICE**! Ready to switch to **RepoIntel — Step 1 of 3 (Live Demo & End-to-End Walkthrough)**? Say **"next"** (or ask any ICE question first).


You are completely right to call that out. My last three replies read like **revision cards**, not real explanations for someone still building up the fundamentals and needing to *own* the engineering under interview pressure.

Here is specifically what I skipped or compressed too much in ICE, filled in properly:

---

### 1. The Foundational Terms I Skipped (Everyday Analogy → How ICE Uses It)

- **HTTP & FastAPI:**
  - *Everyday:* HTTP is the standard mail format two separate programs use to talk over a network (`GET` = "send me this", `POST` = "save/do this"). FastAPI is the Python reception desk that receives HTTP requests, checks that the fields look right, and sends back JSON.
  - *In ICE:* `app/routes/*.py` is that reception desk (`port 8001`). It never runs raw SQL itself—it hands the request down to `case_engine/`.
- **Async execution (`async` / `await`):**
  - *Everyday:* A cook who puts water on to boil and chops vegetables while waiting, instead of staring at the pot doing nothing.
  - *In ICE:* Waiting for Postgres or an LLM takes hundreds of milliseconds to seconds. `async` lets ICE handle other requests while waiting, instead of freezing the whole server.
- **Latency:**
  - *Everyday:* How long you wait from pressing "order" until the food arrives on your table.
  - *In ICE:* A local NLI check takes ~10–30 milliseconds; a free-tier LLM call takes 1–12 seconds (or 40s on local Ollama cold start). That's why we filter locally *before* calling an LLM.
- **Connection pool (`asyncpg` pool):**
  - *Everyday:* Opening a brand-new bank account every time you want to check your balance is slow. Instead, a restaurant keeps 5–10 phone lines already open to the supplier and hands one to whoever needs it.
  - *In ICE:* `db/connection.py` keeps a pool of open Postgres connections (`get_pool()`). Every query borrows a connection and returns it when done.
- **Cache & Bounded queue / concurrency:**
  - *Everyday:* A **cache** is keeping today's most-used phone numbers on a sticky note on your desk instead of walking to the filing cabinet every time. **Bounded** means putting a hard maximum size on a waiting line (e.g., max 20 candidates, max `4096` tokens, max `2000` lines read) so one giant input can't crash your laptop's 16 GB RAM.

---

### 2. "What Failure Forced It?" & "Why Not Something Else?" (How to Sound Like the Owner)

Memorize **3 real failure stories**—interviewers test ownership by asking *"what broke that made you build it that way?"*:

1. **Why `pg_advisory_xact_lock` instead of `SERIAL` or `SQLite`?**
   - *What broke:* Two background jobs wrote to the same case at once. Postgres's default isolation (`READ COMMITTED`) let both read `MAX(event_seq) = 41` and both try to insert `#42` → crash.
   - *Why not `SERIAL`?* A Postgres `SERIAL` column is global across the whole table and leaves gaps if a transaction rolls back. We needed **gap-free per-case** numbers (`1, 2, 3...` per `case_id`) for deterministic replay.
   - *Why not SQLite?* SQLite locks the *entire database file* on a write. Postgres's `pg_advisory_xact_lock(hashtextextended(case_id, 0))` locks **only that one case**, so 10 other cases keep writing at full speed.

2. **Why per-provider circuit breakers + wait-on-rate-limit (`llm.py`)?**
   - *What broke:* Originally ICE had **one global circuit breaker**. When one provider had a dead/unpaid key (Mistral 402), *every* provider—including healthy Groq and Gemini—got blocked for 60 seconds. And when a model returned a rate limit (`"try again in 3.9s"`), ICE immediately fell back to a weaker model, hurting accuracy.
   - *The fix & trade-off:* Separate circuit breaker per provider (`test_llm_bulkhead.py`), quarantine dead auth/billing errors for 1 hour, and **wait** up to `ICE_LLM_MAX_WAIT` on rate limits rather than silently dropping to a dumb model (*"slower and right beats fast and weak"*).

3. **Why local NLI (`0.10`) + `0.95` duplicate clusters instead of "just ask the LLM"?**
   - *What broke:* Sending every claim pair to the LLM cost **`57.6` calls/case** and caused false contradictions on CSV rows (e.g. RSA vs ECDSA at the same timestamp).
   - *Why not just raise LLM temperature=0?* The LLM is slow, rate-limited, and still gets fooled by $O(N^2)$ noise. Putting deterministic scope/time gates + local `nli-deberta-v3-small` in front cut LLM calls by **-72.6%** (`57.6 → 15.8`) and false positives (`3 → 1`).

---

### 3. Honest Check: Is `docsfornersu/` Enough to Study From?
- **Yes, for depth:** `docsfornersu/00_foundations.md` through `08_not_getting_stuck.md` were written specifically with **no background assumed** ("everyday story → mechanism → interview line → 5 self-check questions → Going deeper"). If you actually read `00`, `04`, `05`, `06`, `07`, `08` slowly (not skimming!), they explain *all* of this from zero.
- **Where you get stuck if you only read:** Reading feels like understanding until someone asks *"why?"* out loud. That's why `08_not_getting_stuck.md` has the 5-minute demo script and *"did AI write this?"* answers.

---

**Next step:**
Before we move to **RepoIntel**, want to do **one quick 2-question mock interview drill on ICE** right here (I ask you a tough interviewer follow-up, you answer in your own words, and I tell you what's strong vs what sounds shaky), OR do you want to move straight to **RepoIntel**?


Fair — you're right. A good teacher doesn't just answer the exact 7 words a student happened to type; they look at the student's level and teach **every foundational concept the project actually stands on** so you don't get blindsided by a follow-up question.

Here are the **remaining core concepts** an interviewer will probe on **ICE** (and the RepoIntel bridge), explained from scratch:

---

### A. Database & Storage Concepts (Why Postgres behaves the way it does)
1. **Schema & Migrations (`db/migrations/012...`, `018...`):**
   - *Everyday:* A blueprint for your filing cabinets (what folders and columns exist). A **migration** is a numbered, repeatable instruction sheet (`018_reasoning_loop.sql`) that upgrades the cabinets safely without losing existing files.
   - *Why interviewers ask:* *"What happens if two developers or servers have different columns?"* → Numbered migrations + explicit column mapping (`_row_to_*`, never `SELECT *`) catch drift immediately instead of crashing silently.
2. **Relational Columns vs `JSONB`:**
   - *Everyday:* Fixed columns (`case_id`, `status`) are labeled slots for fast sorting/filtering. `JSONB` (used in `actions.result_payload` or `claims.scope`) is an indexed flexible envelope for extra metadata whose fields vary.
3. **Database Index & Vector Index (`HNSW`):**
   - *Everyday:* Looking up a word in a 500-page book by flipping every page (**full table scan**, slow) vs checking the alphabetical index at the back (**index**, instant). `pgvector` builds a special map index (`HNSW`) so finding similar 768-number embeddings stays fast as cases grow.
4. **Isolation Level (`READ COMMITTED`):**
   - *Everyday:* Two clerks reading the same chalkboard before either erases and updates it. Postgres defaults to `READ COMMITTED`, which lets two concurrent transactions see the same `MAX = 41` at once—that's why you needed `pg_advisory_xact_lock`.
5. **Idempotency:**
   - *Everyday:* Pressing an elevator button 5 times doesn't summon 5 elevators—the result is the same as pressing it once.
   - *In ICE:* Re-running `detect_contradiction` or `run_investigation_cycle` won't create duplicate contradictions because of `ON CONFLICT (case_id, claim_pair_key) DO NOTHING`.

---

### B. AI / ML Engineering Concepts (How ICE avoids being a dumb LLM wrapper)
6. **Bi-Encoder (Embeddings) vs Cross-Encoder (NLI):**
   - *Everyday:*
     - **Bi-encoder (`bge-base`):** Summarizes Text A into 768 numbers alone, Text B into 768 numbers alone, then checks how close the two points are. **Fast** (can search 10,000 items), **weak at negation** (*"is healthy"* and *"is unhealthy"* look similar!).
     - **Cross-encoder (`nli-deberta-v3-small`):** Reads Text A and Text B *side-by-side* word for word to ask *"do these contradict?"* **Much smarter**, **slower** — so you use cheap overlap/bi-encoders to narrow down candidates, then cross-encoder NLI on top pairs, then the LLM judge only on survivors.
7. **Precision vs Recall vs F1:**
   - *Everyday:*
     - **Precision (`0.971`):** When ICE says *"contradiction!"*, how often is it actually right? (97.1% — almost never cries wolf.)
     - **Recall (`0.825`):** Out of all *real* contradictions that exist, how many did it catch? (82.5% on NLI alone; `2/5` end-to-end because extraction paraphrased some away.)
     - **F1 (`0.892`):** The combined balance of both.
8. **Deterministic Fallback & `temperature=0.0`:**
   - *Everyday:* `temperature` is the LLM's "creativity knob." For judges/evaluators you set `0.0` (consistent, repeatable). And when every LLM API is down, ICE falls back to deterministic rules (antonym cues, table parsers) so it degrades honestly instead of crashing.
9. **Prior, Posterior & Explore/Exploit (Thompson Sampling):**
   - *Everyday:* Picking restaurants in a new city. Always eating at the first decent place (**exploit**) means missing better ones; trying random places forever (**explore**) means bad meals. A **Beta distribution** starts uncertain (`Beta(1,1)`), updates after every meal, and **Thompson sampling** rolls a weighted die from that belief—naturally trying new options early and settling on winners later.
10. **Abstaining (`ABSTAIN` / `None`):**
    - *Everyday:* A doctor saying *"we need one more blood test before deciding"* instead of guessing surgery. In `SemanticRouter` and `decide()`, returning `ABSTAIN` / `None` when confidence is low is a core safety feature.

---

### C. Systems & Reliability Concepts (How two services talk safely)
11. **Process vs Thread vs Subprocess (`stdio` MCP):**
    - *Everyday:* A **process** is a separate house with its own memory (RepoIntel, ICE, MCP server). A **thread** is two people sharing one kitchen. An MCP server runs as a child **subprocess** talking JSON over `stdin`/`stdout` pipes—which is why a stray `print()` to `stdout` corrupts the conversation (the exact bug we fixed in `app/mcp/server.py`!).
12. **Circuit Breaker:**
    - *Everyday:* Your home's electrical breaker trips when a wire shorts so the house doesn't burn down. When an LLM provider or ICE server fails repeatedly, the breaker **opens** (stops sending traffic for a cooldown), then lets **one** test request through (**half-open**) before restoring normal traffic.
13. **Rate Limit (`HTTP 429`) & Backoff:**
    - *Everyday:* A bouncer saying *"too many people entered this minute, wait 4 seconds."* Hammering the door makes it worse; **backoff** means waiting (ICE reads the provider's hinted reset delay).
14. **Outbox Pattern (which we'll dive into in RepoIntel):**
    - *Everyday:* Writing a letter and putting it in your outgoing tray when the post office is closed, then mailing them in order when it reopens so nothing is lost.

---

### How to check if you actually understand these (do this without looking):
Pick any **3** above and explain them out loud in 2 sentences as if to a friend:
1. *"Why did we put a cross-encoder NLI model in front of the LLM, instead of just using embeddings?"*
2. *"What's the difference between high precision (`0.971`) and low recall (`2/5`), and why is that honest to say in an interview?"*
3. *"What is idempotency, and why does a background investigation loop need it?"*

Whenever you're ready, tell me if any of **A, B, or C** still feels blurry, or say **"RepoIntel"** and we'll do **RepoIntel** step-by-step at this same foundational depth.


Two last ICE/evaluation concepts interviewers *love* (and then we'll jump straight into **RepoIntel**):

1. **Evaluation Integrity (No Data Leakage & Independent Judges):**
   - *Everyday:* You don't grade a student using the exact questions you put on their study sheet, and you don't let a student grade their own exam.
   - *In ICE:* Never put examples from `benchmark/cases/*` into production prompts (`test_benchmark_prompt_leakage.py` blocks this), and `card_pipeline.py` forces the **judge model** (`Cohere`) to be from a completely different model family than the **detector models** (`Groq`, `Cloudflare`, `Gemini`, `NIM`).
2. **Unit Tests (Mocked) vs Integration / Eval Tests (Real DB):**
   - *Everyday:* Testing a car's brake pedal on a simulator (`unit test`, runs in 3 seconds, no Postgres needed) vs driving it on a closed test track (`ice_eval` / `ice_test`, catches real SQL column/constraint bugs, never touching live customer data `ice_cognitive`).

---

# RepoIntel — Step 1 of 3: Live Demo & End-to-End Walkthrough

### The 30-Second Pitch
> "When coding agents explore a codebase, they burn tokens reading huge files with `grep` and still miss who calls whom. **RepoIntel** indexes a repository into a **syntax/call graph** + **keyword index (BM25)** + **meaning index (embeddings)**, merges and reranks results in **SQLite**, and exposes compact MCP tools—cutting agent input tokens by **30%** with **12/12** accuracy, while keeping a **circuit breaker + durable outbox** so it never goes down when ICE is offline."

### Concrete Live Demo Scenario (Input → Output)
Suppose you point RepoIntel at a repository (`ICE-improved` or `demo-web-shop`) and ask:
**"What breaks if I change `find_contradicting_claims`, and are there any security issues?"**

1. **Indexing (`Phase1Pipeline` — parsing & Merkle tree):**
   - **Plain-English basics:**
     - **AST (Abstract Syntax Tree) & `tree-sitter`:** Instead of treating Python/JS code as plain text, `tree-sitter` parses it into a grammar tree (*"this is a function definition, this is a call to `get_pool()`"*).
     - **Merkle tree / file hashing (incremental indexing):** Every file gets a fingerprint (hash). On re-index, RepoIntel skips unchanged files so re-indexing takes seconds instead of minutes.
     - **SQLite (`repointel.db`):** A single-file local database (perfect here because one indexer writes and ICE reads it **read-only** via `mode=ro`).
   - Output: `nodes` (files, classes, functions) and `edges` (`CONTAINS`, `CALLS`) plus static analyzer findings (`ruff`, `semgrep`, `radon`, `gitleaks`, `pip-audit`).

2. **Hybrid Search + Reranking (`search_code` / `query_repository`):**
   - RepoIntel runs **3 searches in parallel** (`NO LLM call`):
     1. **BM25 (keyword search):** Finds exact symbol/error names (`find_contradicting_claims`).
     2. **Vector embeddings (meaning search):** Finds conceptually related code even if worded differently.
     3. **Graph traversal:** Follows `CALLS` edges to find callers and callees.
   - **RRF (Reciprocal Rank Fusion):** Combines the 3 ranked lists cleanly without needing their raw scores to be on the same scale.
   - **FlashRank Reranker (`ms-marco-TinyBERT-L-2-v2`):** A tiny, fast cross-encoder reads the top candidates and re-orders them by relevance (~60× faster than heavy rerankers on a laptop CPU).

3. **Blast Radius (`get_impact` / `find_symbol_references`):**
   - Instead of dumping 42,000 characters of raw DB rows, `find_symbol_references` walks the call graph and returns compact grouped callers (`direct_callers` + `indirect_callers` up to depth 3, `-96%` characters vs raw rows!).

4. **Connecting to ICE (`IceClient` — Circuit Breaker + Outbox):**
   - RepoIntel sends critical findings or advice requests to ICE over HTTP (`127.0.0.1:8001`). If ICE is down, RepoIntel **never crashes**—it queues writes to `ice_outbox.jsonl` and replays them in order when ICE comes back.

---

Ready for **RepoIntel Step 2 (the 3 Hero Mechanisms, why each exists, and what breaks if removed)**? Say **"next"** or ask about anything in Step 1.


# RepoIntel — Step 2 of 3: The 3 Hero Mechanisms (and What Breaks Without Them)

### Hero 1: Hybrid Retrieval + RRF + Fast Reranking (`search_code`)
- **The problem it solves:**
  - Keyword search (`grep` / BM25) misses code when you describe a *concept* (*"how do we stop hammering a dead server?"* won't match `circuit_breaker`).
  - Meaning search (embeddings) misses exact symbol/config names (`ICE_BREAKER_COOLDOWN`).
  - Heavy cross-encoder rerankers take several seconds per query on a laptop CPU.
- **How it works:**
  1. Runs **BM25 + embeddings + graph** together and merges them with **RRF (Reciprocal Rank Fusion)** — instead of adding incompatible raw scores, RRF scores each item by `1 / (k + rank)` across lists so an item ranked near the top in multiple lists wins.
  2. Re-scores top candidates with `FlashRank` (`ms-marco-TinyBERT-L-2-v2`, ~60× faster on CPU).
  3. **Measured result (`agent_ab/results/summary_v192.md`):** `-30%` input tokens (`118k` vs `170k`), `12/12` correct answers.
- **What breaks if removed:** Agents fall back to blind `grep` + full-file reads, burning ~30–43% more context tokens and missing indirect callers.

---

### Hero 2: Compact Graph Tools + Security Boundaries (`find_symbol_references`, `get_file_snippet`)
- **The failure that forced it:**
  - Originally `find_symbol_references` dumped raw database rows and an entire architecture summary — `42,433` characters (~12k tokens) for a single symbol (`_emit_event`)!
  - And graph tools reloaded the whole vector index into RAM even when answering pure SQLite graph queries.
- **The fix:**
  - Grouped callers by file (direct + indirect up to depth 3, with an `omitted` cap) → **`42,433 → 1,602` characters (`-96%`)**, and skipped loading embeddings on graph-only queries (`0.02s`).
  - **Security boundary (`get_file_snippet`):** Refuses `..` path traversal, drive letters, UNC paths, symlink escapes, and secret files (`.env`, keys, `*.db`), and caps reads at `2,000` lines.
- **What breaks if removed:** One symbol lookup blows up the agent's context window, and a crafted file path could leak `.env` API keys.

---

### Hero 3: Fault-Tolerant Bridge — Circuit Breaker + Durable Outbox + Contract Test (`IceClient`)
- **The problem it solves:** RepoIntel and ICE are two separate processes. If ICE crashes or Postgres isn't running, RepoIntel must **stay up** and **never lose writes**.
- **Plain-English basics:**
  - **Thundering herd:** 40 requests fail at once; without a **half-open** single-probe lock, all 40 retry the moment cooldown ends and knock ICE down again. `IceClient` lets **exactly 1 probe** through (`ICE_CONNECT_TIMEOUT = 1s`) while the other 39 short-circuit in ~5 ms.
  - **Durable outbox (`ice_outbox.jsonl`) + Atomic write:** Failed writes (5xx / 429 / connection refused) are appended to a bounded outbox file (`status: queued_offline`); 4xx bad-input errors are rejected immediately (`status: rejected`, never queued). Writes use **atomic write** (write to a temp file, then rename) so a power cut never leaves half a JSON file.
  - **Contract test (`test_ice_bridge_contract.py`):** Loads ICE's real FastAPI OpenAPI schema and fails CI if `IceClient` calls any URL/method that doesn't exist in ICE.
  - **p95 latency:** Not the average—the speed of the slowest 5% of requests (`2000` mixed requests at concurrency `40`: `0` errors, `p50 = 258 ms`, `p95 = 896 ms`; `1000/1000` writes queued cleanly when ICE was down).
- **What breaks if removed:** If ICE goes down, RepoIntel hangs for 6–8s per request on Windows (`localhost` IPv6 `::1` retry, which is why we force `127.0.0.1`), drops findings, or drifts out of sync with ICE's API routes.

---

# Step 3: How to Own Both Projects Under Pressure (Days 5–7)

- **Days 5–6 (RepoIntel):** Read `docsfornersu/01_how_repointel_finds_code.md`, `02_how_repointel_reads_code.md`, `03_staying_up_when_ice_is_down.md`, and `REPOINTEL_INTERVIEW.md`. Practice drawing:
  1. `Query → BM25 + Vector + Graph → RRF → FlashRank → Compact MCP JSON`
  2. `RepoIntel → IceClient (Breaker: Closed / Open / Half-Open 1 probe) → ICE :8001` (or `ice_outbox.jsonl` if down).
- **Day 7 (Mock Defense — "Did AI write this?"):**
  - **Do not lie and claim you typed every line by hand.** Say confidently:
    > *"I used AI coding agents as implementation leverage, but I owned the architecture, invariants, and verification: I split ICE into 4 planes so routes can't bypass event logging, caught the `event_seq` race and fixed it with `pg_advisory_xact_lock`, caught the global circuit-breaker bug when a dead key blocked healthy providers, caught benchmark prompt leakage and enforced disjoint judge models, and built the benchmark harnesses (`card_pipeline`, `card_loop`, `agent_ab`) to measure what actually works vs what's still `2/5`."*

That gives you the complete, honest, step-by-step blueprint for both **ICE** and **RepoIntel**. If you want to do a **live mock interview Q&A** on any part right now, hit me with your own explanation of one hero mechanism and I'll critique it like an interviewer!


# RepoIntel — Step 2 of 3: The 3 Hero Mechanisms (and What Breaks Without Them)

### Hero 1: Hybrid Retrieval + RRF + Fast Reranking (`search_code`)
- **The problem it solves:**
  - Keyword search (`grep` / BM25) misses code when you describe a *concept* (*"how do we stop hammering a dead server?"* won't match `circuit_breaker`).
  - Meaning search (embeddings) misses exact symbol/config names (`ICE_BREAKER_COOLDOWN`).
  - Heavy cross-encoder rerankers take several seconds per query on a laptop CPU.
- **How it works:**
  1. Runs **BM25 + embeddings + graph** together and merges them with **RRF (Reciprocal Rank Fusion)** — instead of adding incompatible raw scores, RRF scores each item by `1 / (k + rank)` across lists so an item ranked near the top in multiple lists wins.
  2. Re-scores top candidates with `FlashRank` (`ms-marco-TinyBERT-L-2-v2`, ~60× faster on CPU).
  3. **Measured result (`agent_ab/results/summary_v192.md`):** `-30%` input tokens (`118k` vs `170k`), `12/12` correct answers.
- **What breaks if removed:** Agents fall back to blind `grep` + full-file reads, burning ~30–43% more context tokens and missing indirect callers.

---

### Hero 2: Compact Graph Tools + Security Boundaries (`find_symbol_references`, `get_file_snippet`)
- **The failure that forced it:**
  - Originally `find_symbol_references` dumped raw database rows and an entire architecture summary — `42,433` characters (~12k tokens) for a single symbol (`_emit_event`)!
  - And graph tools reloaded the whole vector index into RAM even when answering pure SQLite graph queries.
- **The fix:**
  - Grouped callers by file (direct + indirect up to depth 3, with an `omitted` cap) → **`42,433 → 1,602` characters (`-96%`)**, and skipped loading embeddings on graph-only queries (`0.02s`).
  - **Security boundary (`get_file_snippet`):** Refuses `..` path traversal, drive letters, UNC paths, symlink escapes, and secret files (`.env`, keys, `*.db`), and caps reads at `2,000` lines.
- **What breaks if removed:** One symbol lookup blows up the agent's context window, and a crafted file path could leak `.env` API keys.

---

### Hero 3: Fault-Tolerant Bridge — Circuit Breaker + Durable Outbox + Contract Test (`IceClient`)
- **The problem it solves:** RepoIntel and ICE are two separate processes. If ICE crashes or Postgres isn't running, RepoIntel must **stay up** and **never lose writes**.
- **Plain-English basics:**
  - **Thundering herd:** 40 requests fail at once; without a **half-open** single-probe lock, all 40 retry the moment cooldown ends and knock ICE down again. `IceClient` lets **exactly 1 probe** through (`ICE_CONNECT_TIMEOUT = 1s`) while the other 39 short-circuit in ~5 ms.
  - **Durable outbox (`ice_outbox.jsonl`) + Atomic write:** Failed writes (5xx / 429 / connection refused) are appended to a bounded outbox file (`status: queued_offline`); 4xx bad-input errors are rejected immediately (`status: rejected`, never queued). Writes use **atomic write** (write to a temp file, then rename) so a power cut never leaves half a JSON file.
  - **Contract test (`test_ice_bridge_contract.py`):** Loads ICE's real FastAPI OpenAPI schema and fails CI if `IceClient` calls any URL/method that doesn't exist in ICE.
  - **p95 latency:** Not the average—the speed of the slowest 5% of requests (`2000` mixed requests at concurrency `40`: `0` errors, `p50 = 258 ms`, `p95 = 896 ms`; `1000/1000` writes queued cleanly when ICE was down).
- **What breaks if removed:** If ICE goes down, RepoIntel hangs for 6–8s per request on Windows (`localhost` IPv6 `::1` retry, which is why we force `127.0.0.1`), drops findings, or drifts out of sync with ICE's API routes.

---

# Step 3: How to Own Both Projects Under Pressure (Days 5–7)

- **Days 5–6 (RepoIntel):** Read `docsfornersu/01_how_repointel_finds_code.md`, `02_how_repointel_reads_code.md`, `03_staying_up_when_ice_is_down.md`, and `REPOINTEL_INTERVIEW.md`. Practice drawing:
  1. `Query → BM25 + Vector + Graph → RRF → FlashRank → Compact MCP JSON`
  2. `RepoIntel → IceClient (Breaker: Closed / Open / Half-Open 1 probe) → ICE :8001` (or `ice_outbox.jsonl` if down).
- **Day 7 (Mock Defense — "Did AI write this?"):**
  - **Do not lie and claim you typed every line by hand.** Say confidently:
    > *"I used AI coding agents as implementation leverage, but I owned the architecture, invariants, and verification: I split ICE into 4 planes so routes can't bypass event logging, caught the `event_seq` race and fixed it with `pg_advisory_xact_lock`, caught the global circuit-breaker bug when a dead key blocked healthy providers, caught benchmark prompt leakage and enforced disjoint judge models, and built the benchmark harnesses (`card_pipeline`, `card_loop`, `agent_ab`) to measure what actually works vs what's still `2/5`."*

That gives you the complete, honest, step-by-step blueprint for both **ICE** and **RepoIntel**. If you want to do a **live mock interview Q&A** on any part right now, hit me with your own explanation of one hero mechanism and I'll critique it like an interviewer!


You shouldn't have to ask twice — here are **all the foundational concepts RepoIntel stands on**, taught from scratch in plain English (just like we did for ICE), so nothing catches you off guard:

---

### A. Code Parsing, Graphs & Storage (How RepoIntel understands a repo)
1. **Regex vs AST (`tree-sitter`):**
   - *Everyday:* Regex searches code like plain text, so `"def foo"` inside a comment or string fools it. An **AST (Abstract Syntax Tree)** is a grammar tree of the code (*"this is a real function, and line 42 inside it calls `get_pool()`"*). `tree-sitter` builds that tree for Python, JS, Go, Rust, etc.
2. **Graph (`Nodes` & `Edges`) & Blast Radius:**
   - *Everyday:* Cities (`nodes` = files/functions) connected by one-way roads (`edges` = `CALLS` or `CONTAINS`). **Direct callers** (depth 1) call `X` directly; **indirect callers** (depth 2–3) call the callers of `X`. **Blast radius** (`get_impact`) answers: *"If I edit `X`, what else might break?"*
3. **Hashing & Merkle Tree (Incremental Indexing):**
   - *Everyday:* A **hash** is a unique fingerprint of a file's text—change one character and the hash changes completely. A **Merkle tree** organizes file/folder hashes in a tree so when 2 files out of 500 change, RepoIntel only re-indexes those 2 files.
4. **Why RepoIntel uses SQLite (`mode=ro`) while ICE uses Postgres:**
   - *Everyday:* **SQLite** is a single file (`repointel.db`) with zero server setup—fast when **one** indexer writes and ICE only opens it **read-only** (`mode=ro`, so ICE can never corrupt it). **Postgres** is a full multi-writer server, which ICE needs because multiple workers write to cases at once.

---

### B. Search & Ranking (Why RepoIntel finds the right code in fewer tokens)
5. **BM25 (Sparse) vs Vector Embeddings (Dense):**
   - *Everyday:* **BM25** is smart keyword matching (rare exact words like `pg_advisory_xact_lock` score high). **Vector embeddings** match *meaning* (*"stop hammering dead server"* finds `circuit_breaker`). Using both catches what either misses alone.
6. **RRF (Reciprocal Rank Fusion) & Reranking (`FlashRank`):**
   - *Everyday:* BM25 gives scores like `14.2`, vectors give `0.78`—you can't add those directly. **RRF** ignores raw scores and combines **ranks** (`1 / (k + rank)`), so code ranked high in *both* lists rises to the top. Then **FlashRank** (`TinyBERT`) reads the top candidates side-by-side with your question to put the best match at #1.
7. **Token Budget / Context Window (Why `-30%` tokens matters):**
   - *Everyday:* An AI agent's context window is its working desk. Dumping 42,000 chars of raw JSON for one symbol crowds out the desk, costs money/quota, and makes the AI lose focus. Returning grouped caller names (`1,602` chars, `-96%`) keeps the desk clean.

---

### C. HTTP, Reliability & Security (How RepoIntel stays up & safe)
8. **HTTP Status Codes (`200`, `4xx`, `5xx`, `429`) & Outbox Rules:**
   - *Everyday:*
     - **`200`:** Delivered.
     - **`4xx` (`400`, `404`):** *Your* request was invalid—retrying won't fix it, so `IceClient` **rejects** it immediately (never puts `4xx` in the outbox).
     - **`5xx` / connection refused:** ICE is down or overloaded—`IceClient` **queues** it in `ice_outbox.jsonl` to replay later.
     - **`429`:** *"Too many requests, slow down"* (rate limiter doing its job).
9. **Token Bucket Rate Limiter & `127.0.0.1` vs `localhost`:**
   - *Everyday:* A **token bucket** holds `100` tickets and refills `2/sec`—allows normal bursts without letting one caller flood the server. And on Windows, `localhost` tries IPv6 (`::1`) first before IPv4 (`127.0.0.1`), adding 6–8s timeouts on closed ports—so we always use `127.0.0.1`.
10. **Static Analysis (SAST) & Cyclomatic Complexity:**
    - *Everyday:* **SAST** (`semgrep`, `ruff`, `gitleaks`) scans code *without running it* to catch bugs/secrets. **Cyclomatic complexity** (`radon`) counts `if`/`for`/`try` branches—complexity 40+ means too many paths to test reliably.
11. **Security Boundary (Path Traversal & Symlink Escapes):**
    - *Everyday:* Asking for `../../.env` to escape the repo folder and read API keys. `get_file_snippet` resolves symlinks, verifies the path stays inside the repo root, and blocks `.env*` / key files.

---

**Self-test check (answer these 3 out loud without looking):**
1. *"Why did you use RRF instead of just adding BM25 and vector scores together?"*
2. *"Why does `IceClient` queue `5xx` errors in the outbox, but throw away `4xx` errors?"*
3. *"Why does RepoIntel use SQLite while ICE uses Postgres?"*

If you want to practice answering any of those—or run a 5-minute mock interview Q&A across both projects—just reply with your answer to any question above!

Almost — here are the **last two practical pieces** so you aren't missing anything for next week's demo or interview:

### 1. The 5-Minute Live Demo Script (What to Show in Order)
1. **Minute 1 — The Problem (30s):** *"AI chats forget everything between sessions, and coding agents burn tokens grepping giant files. Here are two services that fix both."*
2. **Minute 2 — RepoIntel (`http://127.0.0.1:8000`):** Show an indexed repo (`ICE-improved`), run a `search_code` / impact lookup (`find_contradicting_claims`), and point out how it returns grouped callers (`-96%` characters) + static findings without burning LLM calls.
3. **Minute 3–4 — ICE (`http://127.0.0.1:8501`):** Open `case_overview` → `evidence_graph` → `hypothesis_board` → `investigation_trace` (show the immutable `case_events` diary) → `discovery_lab` (cross-domain fields & cited mechanism cards).
4. **Minute 5 — Resilience & Honesty (60s):** Show that if ICE stops, RepoIntel keeps serving and queues writes to `ice_outbox.jsonl`—and finish with real measured limits (`-72.6%` contradiction LLM calls, `15/16` semantic routing, `-30%` RepoIntel tokens, `2/5` end-to-end contradiction recall still being improved).

---

### 2. Five "Trap" Questions Interviewers Ask (2-Sentence Answers)
1. **"Why not just put everything in Pinecone / Chroma (a plain vector DB)?"**
   - *"A vector DB only does similarity search—it doesn't track contradictions, versions of hypotheses, provenance, or an audit log of why a decision was made. Also, vectors alone are bad at negation (`healthy` vs `unhealthy` look similar), which is why we needed local NLI + Postgres event sourcing."*
2. **"Why not use LangChain / CrewAI?"**
   - *"Frameworks hide the control flow and state behind abstractions. Here, the hard problems—per-case advisory locks, strict write planes, provider circuit breakers, and disjoint benchmark judges—needed explicit control."*
3. **"How do you know your benchmarks aren't grading themselves or leaking answers?"**
   - *"We hit that exact trap once and fixed it: `test_benchmark_prompt_leakage.py` blocks benchmark examples from prompts, `ice_eval` is isolated from live `ice_cognitive`, and `card_pipeline.py` enforces a disjoint judge model family (`Cohere`) from the detector models (`Groq`/`Cloudflare`/`Gemini`)."*
4. **"What happens when an LLM API goes down or rate-limits you?"**
   - *"Every provider has its own circuit breaker (`llm.py`), auth/billing errors quarantine for 1 hour without blocking healthy providers, rate limits wait up to `ICE_LLM_MAX_WAIT` instead of silently degrading, and deterministic fallbacks keep the pipeline from crashing."*
5. **"What is the weakest part of your system right now?"**
   - *"End-to-end contradiction recall is still `2/5` because claim extraction sometimes paraphrases conflicts away, and multi-session `E0` head-to-head benchmarking (`model alone` vs `+ICE`) isn't run yet—those are our active tracked goals."*

---

You now have the complete picture (walkthroughs, hero mechanisms, foundations, demo script, and trap questions) alongside `docsfornersu/` (`00`–`08`, `ICE_INTERVIEW.md`, `REPOINTEL_INTERVIEW.md`). Whenever you want to **practice answering any question out loud** for feedback, just type your answer!


Here is the exact tech stack for both projects and how to defend **every choice against the common alternatives** interviewers bring up (including **when you *would* switch** to the alternative—showing mature engineering judgment):

---

### 1. The Tech Stack at a Glance
- **ICE:** Python 3.14, **FastAPI**, **`asyncpg` + PostgreSQL + `pgvector`**, **LiteLLM** (with custom per-provider circuit breakers), **`sentence-transformers`** (`BAAI/bge-base-en-v1.5` + `nli-deberta-v3-small`), **Streamlit** (8 screens), custom **`stdio` MCP** server, `pytest` + `schemathesis`.
- **RepoIntel:** Python 3.14, **FastAPI**, **SQLite** (`repointel.db`), **`tree-sitter`**, **BM25 + embeddings + FlashRank** (`ms-marco-TinyBERT-L-2-v2`), **`httpx`** (`IceClient` breaker + outbox), **ruff / semgrep / radon / gitleaks / pip-audit**, **vanilla HTML/CSS/JS** dashboard (no build step), custom **MCP** server.

---

### 2. "Why This and NOT That?" (The Interview Playbook)

1. **Custom `case_engine` + Blackboard `autopilot` vs. LangChain / LangGraph / CrewAI / AutoGen**
   - *Why not LangChain / CrewAI?* Frameworks wrap prompts, retries, and state in magic abstractions. Here, the hard parts—strict 4-plane write rules, per-case `pg_advisory_xact_lock`, Thompson-sampling `autopilot` over `KnowledgeSources`, and disjoint benchmark judges—break or become opaque inside a generic framework.
   - *Why not LangGraph?* LangGraph models a fixed state-machine graph of nodes. ICE's `autopilot` is a **Blackboard architecture** where 15 independent `KnowledgeSources` compete dynamically via Thompson sampling and workspace attention—new mechanisms plug in without rewiring edges.
   - *When to switch:* If you were building a standard 3-step customer-support workflow with standard LangSmith tracing, LangGraph is faster to wire.

2. **PostgreSQL + `pgvector` (ICE) & SQLite (RepoIntel) vs. Pinecone / Chroma / Qdrant / Neo4j**
   - *Why not a separate vector DB (Pinecone/Chroma) or graph DB (Neo4j)?* Every extra database creates **dual-write sync bugs** (e.g. an item deletes in SQL but stays in Pinecone) and adds operational overhead. Keeping tables + `vector(768)` inside **one Postgres** gives ACID transactions across evidence, events, and embeddings; keeping RepoIntel's graph + findings in **one SQLite file** lets ICE read it via `mode=ro` with zero server dependency.
   - *When to switch:* At 10M+ vectors or multi-node graph analytics across huge orgs, a dedicated vector DB (Qdrant/Pinecone) or Neo4j earns its complexity.

3. **LiteLLM (with custom bulkhead) vs. OpenAI SDK / OpenRouter-only**
   - *Why LiteLLM?* One uniform call interface across Groq, Gemini, Cloudflare, Cohere, OpenRouter, NVIDIA NIM, and local Ollama (`:11435`) so the project isn't locked into one paid API.
   - *Why add our own circuit breaker?* LiteLLM didn't give us per-provider 1h quarantine on auth errors (`402`/`401`) + rate-limit reset waiting (`ICE_LLM_MAX_WAIT`)—we built that bulkhead layer on top.

4. **FastAPI vs. Django / Flask**
   - *Why FastAPI?* Native **`async`/`await`** (critical when waiting on DB + LLM + HTTP without blocking), automatic **Pydantic** input validation, and an auto-generated **OpenAPI schema**—which directly powers RepoIntel↔ICE's contract test (`test_ice_bridge_contract.py`).
   - *Why not Django?* Django's ORM and admin are heavy for an async AI service that prefers explicit SQL (`asyncpg` `$1` queries) and zero hidden queries.

5. **`tree-sitter` vs. Regex / Python `ast`**
   - *Why not Python's built-in `ast`?* `ast` only parses Python; `tree-sitter` parses Python, JS/TS, Go, Rust, C#, C++ with one uniform syntax tree.
   - *Why not Regex?* Regex breaks on comments, strings, and nested scopes.

6. **Local `bge-base` + `nli-deberta-v3-small` + `FlashRank` vs. OpenAI Embeddings / Cohere Rerank API**
   - *Why local models?* Zero API cost, works offline, and keeps private code/research on the laptop. Trade-off: slower on CPU (~1–2 texts/s for `bge-base`), which is why we chose `TinyBERT` (`FlashRank`, ~60× faster) and cap batch sizes.

7. **Durable JSONL Outbox + `asyncio` vs. Redis + Celery / Kafka**
   - *Why not Redis/Celery/Kafka?* Running Redis + Celery workers on a 16 GB Windows laptop adds deployment friction and failure modes for a single-user local tool. A bounded atomic JSONL outbox (`ice_outbox.jsonl`) + `asyncio` loop gives durable offline queuing with zero extra infrastructure.
   - *When to switch:* Multi-server production with horizontal workers needs Redis/Postgres job queues (`SKIP LOCKED`) or Kafka.

8. **Streamlit (ICE) & Vanilla HTML/JS (RepoIntel) vs. React / Next.js**
   - *Why Streamlit / Vanilla?* Zero frontend build step (`npm`/Webpack) so backend changes ship in seconds.
   - *When to switch:* If shipping a commercial multi-user SaaS UI with complex state/auth, React/Next.js replaces Streamlit.

9. **MCP (`stdio` JSON-RPC) vs. REST-only**
   - *Why MCP?* Gives Claude Code, Antigravity, and other agents native tool discovery (`tools/list`, `tools/call`) without writing custom glue per client—while REST still serves the UI and cross-service HTTP calls.

---

**Quick retention tip:** You don't need to memorize every bullet—just remember the **one rule behind all 9 choices**: *"Every piece was chosen to run reliably on a single 16 GB laptop, with zero paid lock-in, ACID/outbox safety, and measurable benchmarks—while avoiding extra infrastructure (Pinecone, Neo4j, Redis, React) until scale actually demands it."*