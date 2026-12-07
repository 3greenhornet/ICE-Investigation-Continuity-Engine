# Glossary: every term in the lessons, in plain words

Alphabetical. The number in brackets is the lesson that explains it properly (0 = foundations, D = its
"Going deeper" section). When you forget a word in five years, start here.

**Ablation** [8, 6D]: remove one part of a system and measure what changes, to prove that part matters.
**Abstain** [7]: a model declines to decide when it isn't confident (the router returns "close call").
**ACID** [4D]: Atomicity, Consistency, Isolation, Durability, the four promises of a database transaction.
**Advisory lock** [4]: a Postgres lock on a number the program chooses, not on a row; used to serialise per-case event numbering.
**API** [0]: the set of requests a program accepts; its "menu".
**Append-only** [4]: data is only ever added, never edited or deleted (the event log, the outbox).
**Approximate nearest neighbour (ANN)** [1D]: fast vector search that may occasionally miss the true nearest (HNSW, IVF).
**async / await** [0]: one thread handles many waiting tasks by switching while each waits for I/O.
**AST / syntax tree** [2]: a program's structure as a tree, without formatting or comments.
**At-least-once delivery** [3D, 8]: a message may arrive more than once, but is never lost.
**Atomic replace** [0, 3]: write a new file under a temporary name, then swap it in with one operation.
**Attention** [1D]: the transformer mechanism letting every token look at every other token.
**Bandit (multi-armed)** [6]: repeatedly choosing among options with unknown payoff; balancing explore and exploit.
**Benchmark** [0, 8]: a fixed task set with known answers, used to measure quality.
**Beta distribution** [6, 6D]: a belief curve over a success rate; Beta(1+successes, 1+failures).
**BFS (breadth-first search)** [2D]: graph walk ring by ring, using a queue.
**Bi-encoder** [1, 1D]: encodes query and document separately, then compares vectors; fast.
**BM25** [1, 1D]: keyword ranking with rare-word weighting (IDF), saturation (k1) and length normalisation (b).
**Bounded queue** [3]: a queue with a maximum size; the outbox drops the oldest items, with a warning.
**Bulkhead** [3D]: isolating resources so one failing dependency can't exhaust everything (not implemented here).
**Cache invalidation** [2D, 7D]: throwing away derived data when its source changes.
**Cast (`::jsonb`)** [4D]: telling Postgres to treat a value as a given type.
**Cholesky (incremental)** [6D]: a matrix factorisation updated one item at a time; makes greedy DPP fast.
**Chunk** [1]: a piece of code indexed for search, ideally one function or class.
**Circuit breaker** [3]: stops calling a failing service for a cooldown, then lets one probe test it.
**Claim** [4]: one statement extracted from evidence.
**COALESCE** [4D]: SQL "use this value, or a default if it's NULL".
**Conjugate prior** [6D]: a prior that stays the same family after updating (Beta for coin flips).
**Contract test** [3]: checks that every endpoint one service calls exists in the other's OpenAPI spec.
**Contrastive learning** [1D]: training embeddings by pulling matches together and pushing non-matches apart.
**Cosine similarity** [1, 1D]: how aligned two vectors are; 1 = same direction, 0 = unrelated.
**CQRS** [4D]: separating the write side from the read side of a system.
**Cross-encoder** [1, 1D]: reads query and document together; accurate, slow; used for reranking.
**Dead-letter queue** [3D]: a place for messages that can never succeed, for a human to inspect.
**Decorator** [0]: Python `@something` above a function, registering or wrapping it (FastAPI routes).
**Determinant** [6, 6D]: for a set of vectors, the (squared) volume they span; the core of DPPs.
**Docker / container** [0]: runs software in an isolated pre-packaged box (ICE's Postgres).
**DPP (Determinantal Point Process)** [6, 6D]: chooses sets that are both relevant and mutually diverse.
**Duplicate cluster** [5, 5D]: group of near-identical evidence (cosine ≥ 0.95) counted as one source.
**Durability** [4D]: committed data survives crashes.
**Edge / node** [2]: arrow / dot in a graph.
**Embedding** [1, 1D]: a vector representing a text's meaning (its position on the "meaning map").
**Event sourcing** [4, 4D]: recording every change as an immutable event; ICE keeps an event log alongside current-state tables.
**Evidence** [4, 5]: raw material in a case (document, tool output, web page).
**Exactly-once** [8]: delivering each message exactly once; impractical over unreliable networks.
**Explore vs exploit** [6]: trying unknown options vs using known good ones.
**Exponential backoff** [3D]: waiting 1, 2, 4, 8... seconds between retries, often with random jitter.
**FAISS** [1D]: Meta's library for fast vector search.
**FastAPI** [0]: the Python web framework both services use.
**FIFO** [3D]: first in, first out (a queue).
**Fingerprint (structural)** [6, 6D]: a domain-stripped description of what a paper computes.
**Glob** [2D]: file patterns like `*.py` or `data/**`.
**Goodhart's law** [8]: when a measure becomes a target, it stops being a good measure.
**Graceful degradation** [1, 8]: when a part fails, the system works worse instead of not at all.
**Graph** [2]: nodes joined by edges (files, functions, "contains", "calls").
**Hallucination** [0]: an AI stating false things confidently.
**Hash** [0, 2D]: a fixed-size fingerprint of data; same input → same hash, tiny change → different hash.
**Held-out set** [7, 7D]: test examples kept separate from training/examples, for fair evaluation.
**HNSW** [1D, 5D]: a layered graph index for approximate vector search.
**HTTP / status codes** [0, 3]: the request/response protocol; 2xx ok, 4xx your fault, 5xx server's fault, 429 slow down.
**Hypothesis** [4]: a candidate explanation, supported or contradicted by claims; versioned, never deleted.
**Idempotent / idempotency key** [3D, 8]: doing it twice has the same effect as once; an id to recognise repeats.
**IDF** [1, 1D]: inverse document frequency; rarer words count more.
**Impact analysis** [2]: which code is affected if a symbol changes (walk callers backwards).
**Incremental indexing** [2]: re-index only what structurally changed.
**Index (database/search)** [0, 1]: a structure built in advance to make lookups fast.
**Isolation level** [4D]: how much concurrent transactions are shielded from each other (READ COMMITTED is Postgres's default).
**IVF** [1D]: clustering-based approximate vector index.
**JSON / JSONL / jsonb** [0, 3, 4D]: text data format / one JSON object per line / Postgres binary JSON.
**k-nearest neighbours (kNN)** [7, 7D]: classify by the most similar known examples.
**Kernel matrix (L)** [6D]: L_ij = q_i · S_ij · q_j; quality and similarity combined for a DPP.
**Latency / throughput** [8]: time per request / requests per second.
**Lineage** [5]: which evidence was derived from which.
**Localhost / 127.0.0.1** [0]: this same computer.
**Lock / mutex** [0]: a token only one thread holds at a time.
**Lost update / write skew** [4D]: two transactions act on a stale read; the family of ICE's race bug.
**LLM** [0]: large language model.
**MCP** [0, 1]: Model Context Protocol; lets AI assistants call a program's tools.
**Merkle tree** [2, 2D]: a hash tree where a parent's hash is built from its children's hashes.
**Migration** [0, 4D]: a numbered file that changes database structure; never edit shipped ones.
**MMR** [6, 6D]: Maximal Marginal Relevance; relevance minus similarity to the most similar chosen item.
**Monotonic clock** [3D]: a clock that only moves forward; used for durations.
**MRR** [1D]: Mean Reciprocal Rank; rewards putting the right result first.
**Null test** [8, 6D]: run with the mechanism switched off to confirm the baseline (exploration share 0).
**Online learning** [7]: learning continuously from use (the router's `record()`).
**OpenAlex** [6]: free database of scientific works with an API.
**OpenAPI** [0, 3]: machine-readable description of an API; FastAPI generates it.
**Outbox** [3, 3D]: durable queue of writes that couldn't be delivered yet.
**p50 / p95** [3]: the response time that 50% / 95% of requests beat.
**Parameterised query** [0]: SQL with `$1` placeholders; prevents SQL injection.
**Parsing** [2]: turning text (code) into a structured tree.
**pgvector** [1, 5D]: Postgres extension for vectors and similarity search (`<=>` = cosine distance).
**Poison message** [3D]: a message that can never succeed and blocks a queue.
**Pool (connection)** [4D]: reusable open database connections.
**Port** [0]: a numbered network "door"; RepoIntel 8000, ICE 8001, Postgres 5432.
**Precision / recall** [8, 1D]: of what you returned, how much was right / of what was right, how much you returned.
**Probe (half-open)** [3]: the single request allowed through to test a recovering service.
**Process / thread** [0]: a running program with its own memory / a line of execution inside it.
**Provenance** [5]: where a piece of evidence came from.
**Race condition** [0, 4]: the result depends on the timing of concurrent operations.
**RAG** [1]: Retrieval-Augmented Generation; retrieve evidence first, then let the model answer from it.
**Rate limit** [0]: a cap on requests per time window; exceeded → 429.
**Recall@k** [1D]: fraction of questions whose correct answer is in the top k.
**Regex** [7]: a text pattern; the router's keyword fallback.
**Regret** [6D]: total loss vs always choosing the best option; good bandits keep it growing slowly.
**Reranker** [1]: a slower, more accurate model that reorders the top candidates.
**REST** [0]: API style built on HTTP methods and paths.
**RRF (Reciprocal Rank Fusion)** [1, 1D]: merge rankings by summing 1/(60 + position).
**Saturation (k1)** [1D]: repetitions of a word help less and less.
**Schema drift** [4D]: code and database structure slowly disagreeing; prevented by explicit `_row_to_*` mapping.
**Semantic router** [7]: routes a query to the route whose example sentences are most similar in meaning.
**Single source of truth** [8]: one place owns and writes the data (`case_engine`).
**SQL / SQL injection** [0]: database query language / an attack where user text becomes SQL code.
**SQLite vs PostgreSQL** [0]: single-file embedded database vs full server database.
**Stale index** [2D]: an index that still contains data that changed or was removed.
**stdio** [0]: standard input/output streams; how MCP servers talk to Claude Code.
**Symbol** [2]: a named thing in code (function, class, method).
**Thompson sampling** [6, 6D]: choose by drawing from each option's belief curve; explores automatically.
**Thundering herd** [3]: many clients hitting a recovering service at once.
**Token** [0]: (search) a word piece; (LLM) a unit of text for pricing and limits; (API) a secret key.
**Transaction** [0, 4D]: a group of database changes that succeed or fail together.
**Transport error** [3]: no HTTP answer at all (connection refused, timeout); trips the breaker.
**tree-sitter** [2, 2D]: fast, error-tolerant, multi-language parser.
**UCB** [6]: Upper Confidence Bound; average plus an uncertainty bonus.
**UTC with timezone** [4D]: the project's rule for all timestamps, to avoid time-zone bugs.
**uvicorn / worker** [0]: the server process running a FastAPI app / one copy of it.
**UUID** [3D, 4D]: a random 128-bit id, practically never repeated.
**Vector** [1]: a list of numbers; here, an embedding.
