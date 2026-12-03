# Learn RepoIntel and ICE from zero (interview preparation)

Read in order. Each lesson starts from an everyday story, explains every new word, ends with
"say it in an interview" and five self-check questions. Do the self-checks without looking.

| # | Lesson | You'll be able to explain |
|---|---|---|
| 0 | [Foundations](00_foundations.md) | processes, ports, HTTP, FastAPI, threads/async/locks, SQL and databases, hashing, safe files, AI and testing words. **Start here if anything feels shaky** |
| 1 | [How RepoIntel finds the right code](01_how_repointel_finds_code.md) | keyword search (BM25), meaning search (embeddings), graph, merging lists (RRF), reranker, RAG |
| 2 | [How RepoIntel reads code and remembers connections](02_how_repointel_reads_code.md) | parsing, syntax trees, tree-sitter, graphs, impact analysis, Merkle-tree incremental indexing |
| 3 | [How RepoIntel keeps working when ICE is down](03_staying_up_when_ice_is_down.md) | HTTP status codes, circuit breaker, thundering herd, outbox, atomic writes, contract tests, p95 |
| 4 | [How ICE remembers an investigation](04_how_ice_remembers.md) | evidence/claims/hypotheses, Postgres, transactions, event sourcing, race condition, advisory lock |
| 5 | [Where evidence came from](05_where_evidence_came_from.md) | provenance, lineage, duplicate clusters, evidence weights, local embeddings |
| 6 | [Searching other fields for ideas](06_searching_other_fields.md) | explore vs exploit, Thompson sampling, Beta distribution, DPP and determinants, MMR |
| 7 | [Deciding where a question goes](07_deciding_where_a_question_goes.md) | regex vs semantic routing, nearest neighbours, abstaining, online learning, held-out tests |
| 8 | [Not getting stuck](08_not_getting_stuck.md) | hard follow-ups with answers, "did AI write this?", rescue moves, a 5-minute demo script, key vocabulary |

Every lesson 1–7 also ends with a **"Going deeper"** section: the real code line by line, the math worked
by hand, alternatives and history. Read it on a second pass. When you forget a word, use the
[glossary](99_glossary.md).

After all of them: `../REPOINTEL_INTERVIEW.md` and `../ICE_INTERVIEW.md` are the compact revision sheets
(file names, functions, numbers) for the night before an interview.

How to study one lesson (about 45 minutes):
1. Read it once, slowly.
2. Open the files it names and find the functions. Just see they exist and roughly what they do.
3. Close everything and answer the five questions out loud.
4. Say the interview paragraph in your own words, to a wall or a friend, until it sounds natural.
