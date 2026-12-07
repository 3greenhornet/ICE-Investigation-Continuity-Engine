# Lesson 1 — How RepoIntel finds the right code for a question

No background assumed. Read slowly; every new word is explained the first time it appears.
At the end there is a "say it in an interview" section in plain words.

---

## Part 1. The problem, as a story

Imagine you join a company on day one. Someone asks you:
**"Where does this app check whether a user is logged in?"**

The project has 2,000 files. What would you do?

- **Option A:** open every file and read it. That takes days.
- **Option B:** press Ctrl+F and search for the word "login". Faster, but the function might be called
  `verify_token` or `check_session`, which never contain the word "login". You miss it.
- **Option C:** ask a senior colleague. They *understand meaning*: they know `verify_token` is about
  logins even though the word "login" is not in it.

RepoIntel tries to be Option C, built from computer techniques. It does that by combining
**three different ways of searching**, because each one alone fails in some situations.

---

## Part 2. Before searching: cutting the code into pieces ("chunks")

A whole file is too big to compare against a question, and a single line is too small to mean anything.
So RepoIntel cuts the code into **chunks**, and the best chunk is **one function or one class**.

Example: this file becomes two chunks:

```python
def verify_token(token):          # chunk 1: the whole function
    data = decode(token)
    return data["user_id"]

class ShoppingCart:               # chunk 2: the whole class
    def add(self, item): ...
```

Why one function per chunk? A function is one idea. If you cut a function in half, neither half makes sense.
(In the code: `_chunk_by_symbol` in `core/knowledge/vector_indexer.py`.)

Every search below answers the same question: **"which chunks best match the user's question?"**
Each search produces a **ranked list**: best chunk first, second-best second, and so on.

---

## Part 3. Search method 1: keyword search (called BM25)

### The idea
Count matching words, but be smart about which words matter.

Think about the question "how is the **user token** verified".
- The word **"the"** appears in almost every chunk, so a match on "the" tells you nothing.
- The word **"token"** appears in only a few chunks, so a match on "token" is a strong signal.

So:
1. **Rare words count more than common words.** (The technical name is *IDF*, inverse document frequency.
   It just means "the fewer chunks contain this word, the more a match on it is worth.")
2. **Repeating a word helps, but less each time.** A chunk saying "token" 2 times is a better match than
   one saying it once, but a chunk saying it 50 times is not 25 times better. (This is *saturation*.)
3. **Long chunks are slightly penalised**, because a huge chunk contains many words by accident.

BM25 is just a formula that does these three things. You don't need to memorise it. You need to be able
to explain those three rules in your own words. That *is* the understanding.

### A code-specific trick
Programmers glue words together: `getUserToken`, `verify_token`. Normal search sees one strange word.
RepoIntel splits them first: `getUserToken` → `get`, `user`, `token`.
Now the question "user token" matches. (In the code: `tokenize_code()` in `core/retrieval/lexical.py`.)

### Where keyword search fails
Question: "where do we check logins?" Chunk: `def verify_token(...)`. Not one shared word, so the score is 0.
Keyword search cannot know that "login" and "token" are related. That's why we need method 2.

---

## Part 4. Search method 2: meaning search (called "embeddings" or "dense search")

### The idea, with a map
Imagine every sentence could be placed as a **dot on a map**, where sentences that *mean* similar things
are placed close together:
- "check if user is logged in" → a dot here
- "verify the session token" → a dot **near it** (similar meaning)
- "add item to shopping cart" → a dot **far away**

An **embedding model** is a trained AI model that does exactly this: it turns any text into a position on
such a map. The "map" has not 2 directions but hundreds (for example 384 or 768). That's why the
position is a list of hundreds of numbers, called a **vector**. You can't picture 768 directions; just
picture the 2-D map, because the idea is the same.

### How searching works
1. When indexing, put every chunk on the map (compute its vector once, save it).
2. When a question comes, put the question on the map.
3. Find the chunks **closest** to the question. "Closeness" is measured with *cosine similarity*:
   do the two arrows from the centre of the map point in the same direction? 1 means same direction
   (same meaning), 0 means unrelated.

Now "where do we check logins?" lands near `verify_token`, even with zero shared words.
(In the code: `core/knowledge/embedding_engine.py` makes vectors; `NumpyFlatIndex.search` in
`vector_indexer.py` finds the closest ones by checking all of them, which is fine for a few thousand chunks.)

### Where meaning search fails
Question: "where is `calc_vat_v2` used?" That's an exact, rare name. The map only knows it's "something
about tax", so it may return `calc_vat` (version 1) or other tax code. Keyword search would have found the
exact name instantly. **Each method covers the other's blind spot.**

---

## Part 5. Search method 3: following connections (the "graph")

Code has relationships that words don't show:
- file `auth.py` **contains** function `verify_token`
- function `login_route` **calls** `verify_token`

RepoIntel stores these as a **graph**: dots (files, functions) and arrows (contains, calls).
So for "what uses verify_token?" it can follow the arrows backwards and list every caller.
Neither keyword nor meaning search can do that. (In the code: `core/storage/sqlite_graph_store.py`;
the arrows are saved in an ordinary SQLite database in two tables, `nodes` and `edges`.)

---

## Part 6. Combining the three lists (called "Reciprocal Rank Fusion", RRF)

Now we have **three ranked lists** for the same question. How do we merge them into one?

### Why we can't just add the scores
Keyword search gives scores like 12.7; meaning search gives scores like 0.83. These are different units,
like adding kilometres to kilograms. So RRF **ignores the scores and only uses the positions**
(1st, 2nd, 3rd...), which mean the same thing in every list.

### The rule
Every time a chunk appears in a list, it earns points: **1 ÷ (60 + its position)**.
Add up its points from all lists. Highest total wins.

### Worked example (do this by hand once)
| Chunk | Keyword list | Meaning list | Graph list | Points |
|---|---|---|---|---|
| A | 1st | not found | not found | 1/61 = **0.0164** |
| B | 2nd | 1st | 1st | 1/62 + 1/61 + 1/61 = **0.0489** |
| C | 3rd | 2nd | not found | 1/63 + 1/62 = **0.0320** |

B wins, even though A was first in the keyword list. Why? **Three different methods agreed on B.**
Agreement between independent methods is stronger evidence than one method's top pick.

Why the 60? It makes 1st and 2nd place worth almost the same (1/61 vs 1/62). So being found by *more lists*
matters more than being *top* of one list. That's the whole trick.
(In the code: `reciprocal_rank_fusion()` in `core/retrieval/fusion.py`, about 15 lines. Read it; it's
exactly this table.)

### Doing the three searches at the same time
The three searches run **in parallel** (three workers at once), so waiting time is the slowest one, not all
three added up. And if one search crashes, the other two still merge. The system degrades instead of
failing. (`hybrid_retrieve()` in the same file.)

---

## Part 7. The final check: the reranker ("second opinion")

The merged list is good but rough. So the top ~20 chunks get a **careful second look**.

Analogy: a recruiter skims 1,000 CVs quickly (that's the three searches), then an expert interviews the
top 20 carefully (that's the reranker).

The difference in how they read:
- The embedding model (method 2) read the question and each chunk **separately**, then compared
  their positions. That's fast, because chunk positions were computed in advance.
- The **reranker** (a *cross-encoder*) reads the question **and** one chunk **together, at the same time**,
  so it notices how the words relate to each other. That's much more accurate, but slow, so it's only used on
  the top 20, never on all 2,000.

Shortcut: if the question names an exact function and that function is already clearly first,
RepoIntel skips the slow expert step. (`_exact_symbol_fast_path` in `core/retrieval/retrieval_service.py`.)

---

## Part 8. Only now, the AI answers

The best ~10 chunks are given to the language model (the AI) with the question:
"Answer using only these pieces of code." This is called **RAG** (Retrieval-Augmented Generation):
*retrieve* first, *generate* the answer second.

Why not let the AI read the whole project? It can't fit, it's expensive, and when an AI answers from
memory instead of evidence it makes things up. With RAG, every answer points to real code you can check.

---

## The whole flow in one picture

```
question ──┬─► keyword search (BM25) ───► ranked list 1 ─┐
           ├─► meaning search (vectors) ─► ranked list 2 ─┼─► merge by positions (RRF) ─► top 20
           └─► follow connections (graph) ► ranked list 3 ─┘                                │
                                                                                            ▼
                                       answer with evidence ◄── AI ◄── top 10 ◄── careful second look
                                                                                    (reranker)
```

---

## Say it in an interview (in your own words, roughly like this)

> "Code search fails in different ways: keyword search misses synonyms, meaning-based search misses exact
> names, and neither sees which function calls which. So I run all three in parallel and merge their
> rankings with Reciprocal Rank Fusion, which uses positions instead of raw scores because the scores are
> on different scales, and it rewards results that several methods agree on. Then a cross-encoder
> re-checks the top 20 more carefully, and only then does the language model answer, using just that
> evidence."

If they ask "why?" after any sentence, the answer is in the matching part above.

## Check yourself (answer without looking)
1. Why does the word "the" count for almost nothing in keyword search?
2. Give a question where keyword search beats meaning search, and one where it's the other way round.
3. In the RRF table, why did B beat A?
4. Why is the reranker only used on 20 chunks?
5. What does "RAG" stand for, and what problem does it solve?


---
---

# Going deeper (read once the lesson above feels comfortable)

## D1. BM25, computed by hand on a tiny example

Three chunks (documents), already split into words:
```
D1: verify user token decode token        (5 words)
D2: add item cart save                    (4 words)
D3: user profile page render user name    (6 words)
```
Question: **"user token"**. Average document length `avgdl` = (5 + 4 + 6) / 3 = 5.

**Step 1: how rare is each query word? (IDF)**
N = 3 documents. `n(q)` = number of documents containing the word.
- "user" appears in D1 and D3 → n = 2
- "token" appears only in D1 → n = 1

BM25's IDF formula: `IDF(q) = ln( (N − n + 0.5) / (n + 0.5) + 1 )`
- IDF(user)  = ln( (3 − 2 + 0.5)/(2 + 0.5) + 1 ) = ln(1.6) ≈ **0.47**
- IDF(token) = ln( (3 − 1 + 0.5)/(1 + 0.5) + 1 ) = ln(2.667) ≈ **0.98**
"token" is rarer, so it's worth about twice as much. That's rule 1 from the lesson, now in numbers.

**Step 2: term frequency with saturation and length normalisation**
`TFpart = f · (k1 + 1) / ( f + k1 · (1 − b + b · |D| / avgdl) )`, with the usual k1 = 1.5, b = 0.75.

D1 (|D| = 5, so |D|/avgdl = 1, and the bracket = 1 − 0.75 + 0.75 = 1):
- "user": f = 1 → 1 · 2.5 / (1 + 1.5) = **1.0**
- "token": f = 2 → 2 · 2.5 / (2 + 1.5) ≈ **1.43** (two occurrences give 1.43, not 2.0: that's saturation)
- Score D1 = 0.47 · 1.0 + 0.98 · 1.43 ≈ **1.87**

D3 (|D| = 6, |D|/avgdl = 1.2, bracket = 0.25 + 0.75 · 1.2 = 1.15):
- "user": f = 2 → 5 / (2 + 1.5 · 1.15) = 5 / 3.725 ≈ 1.34
- "token": f = 0 → 0
- Score D3 = 0.47 · 1.34 ≈ **0.63**

D2: no query words → **0**.

Ranking: **D1 (1.87) > D3 (0.63) > D2 (0)**. D3 says "user" twice, but D1 wins because it has the rare,
informative word "token". If you can redo this on a whiteboard, you understand BM25 better than most
candidates.

What the two knobs control:
- **k1**: how fast repetition stops helping. k1 = 0 → repetition doesn't matter at all. Large k1 → like raw counts.
- **b**: how much long documents are penalised. b = 0 → no penalty. b = 1 → full normalisation.

BM25 has been the default ranking in search engines like Lucene and Elasticsearch for years. It's the
standard baseline any fancier method must beat.

## D2. Embeddings: what's inside the "meaning map"

**How is such a model trained?**
1. Collect many pairs of texts known to be related: a question and its answer, a function and its
   docstring, two paraphrases.
2. Train a neural network so related pairs get **close** vectors and unrelated texts get **far** ones.
   This is **contrastive learning**: learning by contrasting matches with non-matches.
3. Afterwards the model places *new* texts sensibly, because it has learned which features carry meaning.

**Cosine similarity, computed:**
```
a = (1, 2, 2)      b = (2, 1, 2)
a·b (dot product) = 1·2 + 2·1 + 2·2 = 8
|a| = √(1+4+4) = 3      |b| = √(4+1+4) = 3
cosine = 8 / (3·3) = 0.89      → very similar direction
```
Formula: `cos(a, b) = (a · b) / (|a| · |b|)`. Dividing by the lengths means only **direction** matters,
so a long and a short text about the same thing still match. If vectors are stored pre-scaled to length 1,
cosine is just the dot product, which is fast.

**Exact search, in code terms.** `NumpyFlatIndex.search` essentially does:
```python
scores = all_vectors @ query_vector      # one dot product per chunk, all at once
best = argsort(scores)[::-1][:top_k]     # positions of the highest scores
```
That's n dot products per query, milliseconds for a few thousand chunks.

**Approximate search (when n is huge):**
- **IVF** (inverted file): group vectors into clusters; search only the clusters near the query. Like
  checking only the right shelves in a library.
- **HNSW** (hierarchical navigable small world graph): each vector links to near neighbours; a search hops
  closer and closer, like asking person to person for directions.
- **PQ** (product quantisation): compress vectors into short codes to save memory.
All three trade a little **recall** (sometimes missing the true nearest) for big speed or memory gains.
FAISS (from Meta) implements them; RepoIntel uses FAISS automatically if it's installed.

## D3. The real RRF code, line by line (`core/retrieval/fusion.py`)
```python
def reciprocal_rank_fusion(ranked_lists, k=RRF_K):        # RRF_K = 60
    scores = {}                                           # chunk id → total points
    chunk_map = {}                                        # chunk id → the chunk
    for ranked_list in ranked_lists:                      # one list per retriever
        if not ranked_list:
            continue                                      # a failed retriever adds nothing
        for rank, evidence in enumerate(ranked_list, start=1):   # positions 1, 2, 3...
            chunk_id = evidence.chunk.id
            if chunk_id not in chunk_map:
                chunk_map[chunk_id] = evidence.chunk
                scores[chunk_id] = 0.0
            scores[chunk_id] += 1.0 / (k + rank)          # the whole idea, in one line
    sorted_ids = sorted(scores, key=lambda x: scores[x], reverse=True)
    ...  # build the fused list in that order, with rank 1, 2, 3...
```
Be able to say:
- it never looks at the original scores, only positions;
- chunks are matched by **id**, so the same chunk from two retrievers adds up (the agreement bonus);
- lists of different lengths are fine;
- it's cheap: one pass plus one sort.

`hybrid_retrieve` asks each retriever for **50** candidates and keeps `top_k * 2` after fusion, so the
reranker has room to promote a good chunk that was ranked 15th.

## D4. Cross-encoder internals (one level deeper)
A **transformer** (the architecture behind modern language models) reads text as tokens and lets every token
look at every other token (**attention**) to build understanding.
- **Bi-encoder**: `v_q = model(question)`, `v_d = model(document)`, then compare. Question tokens never see
  document tokens. Fast, and document vectors can be computed in advance.
- **Cross-encoder**: `score = model(question [SEP] document)`. One input, so question tokens **can look at**
  document tokens. More accurate, but **nothing can be precomputed**: every pair is a full model run.
- `ms-marco-MiniLM-L-6-v2`: MiniLM = a small model distilled from a big one; L-6 = 6 layers; ms-marco =
  trained on Microsoft's MS MARCO dataset of real search queries with relevant passages.
- Inputs over 512 tokens are cut (`_truncate_tokens`), because the model can't read more at once.

## D5. Measuring retrieval quality (words interviewers use)
For a test set of questions, each with a known correct chunk:
- **Recall@k**: in what fraction of questions is the correct chunk in the top k?
- **MRR** (Mean Reciprocal Rank): average of 1/position of the first correct result (#1 → 1, #2 → 0.5,
  #4 → 0.25). It rewards putting the right thing *first*.
- **nDCG**: like MRR, but handles several relevant results with graded relevance.
- **Ablation**: run BM25 only, dense only, graph only, then all fused. If fused doesn't beat the best
  single one, fusion isn't earning its cost.

## D6. A short history (context interviewers like)
- 1970s–90s: TF-IDF, then BM25 (Robertson and colleagues): the workhorse of search engines.
- 2009: Reciprocal Rank Fusion (Cormack, Clarke, Büttcher): a simple merge that beat complex methods.
- 2018–2020: transformers (BERT); cross-encoders for reranking; dense retrieval (DPR, sentence-transformers).
- 2020: RAG (Lewis et al.) makes "retrieve, then generate" the standard way to ground LLMs.
- Today: hybrid search (BM25 + dense + reranker) is the common production recipe; RepoIntel adds a code
  graph as a third signal.
