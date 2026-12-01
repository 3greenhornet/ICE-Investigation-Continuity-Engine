# Learn how ICE and RepoIntel work, from zero

A step-by-step course on the ideas behind [RepoIntel](https://github.com/3greenhornet/Repo-Intel) and ICE,
written for someone with no background in search, databases or distributed systems. Each lesson starts
from an everyday situation, explains every new word, points to the real code, and ends with a one-paragraph
summary and five self-check questions. Each of lessons 1–7 then has a **"Going deeper"** part: the real
code line by line, the maths worked by hand, alternatives and history.

| # | Lesson | You'll be able to explain |
|---|---|---|
| 0 | [Foundations](00_foundations.md) | processes, ports, HTTP, FastAPI, threads/async/locks, SQL and databases, hashing, safe file writes, AI and testing vocabulary |
| 1 | [How RepoIntel finds the right code](01_how_repointel_finds_code.md) | keyword search (BM25, worked by hand), embeddings, graph search, Reciprocal Rank Fusion, rerankers, RAG |
| 2 | [How RepoIntel reads code](02_how_repointel_reads_code.md) | parsing, syntax trees, tree-sitter, code graphs, impact analysis, Merkle-tree incremental indexing |
| 3 | [Staying up when ICE is down](03_staying_up_when_ice_is_down.md) | HTTP status codes, circuit breaker, thundering herd, durable outbox, atomic writes, contract tests, p95 |
| 4 | [How ICE remembers an investigation](04_how_ice_remembers.md) | evidence/claims/hypotheses, Postgres, transactions and isolation, event logs, a real race condition and its fix |
| 5 | [Where evidence came from](05_where_evidence_came_from.md) | provenance, lineage, duplicate clusters with pgvector, evidence weights, local embeddings |
| 6 | [Searching other fields for ideas](06_searching_other_fields.md) | explore vs exploit, Beta distributions, Thompson sampling, determinants and DPPs, MMR |
| 7 | [Deciding where a question goes](07_deciding_where_a_question_goes.md) | regex vs semantic routing, nearest neighbours, abstaining, online learning, held-out evaluation |

Forgot a word? See the [glossary](99_glossary.md): about 120 terms, each pointing to the lesson that
explains it.

**How to study one lesson (about 45 minutes):** read it once slowly; open the files it names and find the
functions; close everything and answer the five questions out loud; then explain the summary paragraph in
your own words.
