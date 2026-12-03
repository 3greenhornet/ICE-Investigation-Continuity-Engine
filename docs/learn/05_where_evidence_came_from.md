# Lesson 5 — How ICE checks where evidence came from (and avoids counting it twice)

No background assumed. Read Lesson 1 (meaning map, cosine similarity) and Lesson 4 (what a case is) first.

---

## Part 1. Two ways a detective gets fooled

**Trap 1: not knowing the source.** "A witness said the car was red." Which witness? Were they there?
Evidence without a source can't be weighed.

**Trap 2: the echo.** Five newspapers report the same story. It feels like five confirmations, but if
all five copied one press release, it's really **one** source repeated. Counting it five times makes you
far too confident.

ICE has a mechanism against each trap. Both live in `case_engine/evidence.py`.

---

## Part 2. One entrance: `ingest_evidence`

Nothing enters a case except through one function, `ingest_evidence(...)`. (Same idea as the "one door"
in Lesson 4: if there's only one entrance, every rule is checked every time.)

On the way in, each piece of evidence gets:
1. **a type** (`classify_evidence_type`), e.g. a log, a document, a tool result;
2. **a source record** (`_create_source`): what kind of source (`HUMAN`, `TOOL` for RepoIntel findings,
   `URL` for web pages) and where exactly (`source_uri`). This is called **provenance**, literally
   "where it came from", the word museums use for an artwork's ownership history;
3. **lineage** (`_resolve_lineage`): if this evidence was *derived* from another piece (a summary of a
   document), the link is recorded, so a derived copy isn't mistaken for independent confirmation;
4. **a duplicate check** (`_detect_duplicate_cluster`), below.

---

## Part 3. The echo detector (duplicate clusters)

### How it decides "this is basically the same thing"
1. The new evidence is turned into an **embedding**: its position on the meaning map (Lesson 1). ICE uses
   a model called `BAAI/bge-base-en-v1.5`, which gives 768 numbers per text.
2. It's compared with the evidence already in **this case** using **cosine similarity** (1 = same
   direction = same meaning).
3. If the similarity is **at least 0.95** (nearly identical meaning), the new item joins the existing
   item's **duplicate cluster**: a group label (`duplicate_cluster_id`) meaning "these are echoes of each
   other".

### Why it matters
Hypotheses get stronger when supported by evidence. If ten copies of one finding counted as ten
independent supports, a hypothesis would look far more certain than it is. With clusters, ICE knows they're
one source. (The word for what we protect is **independence** of evidence.)

### Why 0.95 and not 0.8?
At 0.8, things that are merely *on the same topic* would be merged, and you'd lose genuinely different
evidence. 0.95 merges only near-copies. This is a threshold choice; say honestly that it's a reasonable
setting, not a scientifically tuned one.

---

## Part 4. Not all evidence is equally trustworthy

An AI's **opinion** isn't an **observation**. If a language model says "probably the cache is the problem",
that's a guess, not a measurement.

So evidence marked `MODEL_INFERENCE` (made by an AI) gets a **low weight**: 0.4, and **0** if we don't
even know which model produced it. A test result or a log line counts fully. The weight is kept
deliberately low; the project rules say not to raise it.

In one line: "Model output enters the case as a weighted hypothesis source, never as ground truth."

---

## Part 5. Why ICE computes embeddings on your own computer

The embedding model runs **locally** (on the laptop), not through a paid online service.
- **Cost**: free, no matter how much evidence.
- **Privacy**: your research text doesn't leave your machine.
- **Works offline.**
- **Trade-off**: slow on a laptop CPU, about 1–2 texts per second. Fine for adding evidence one by one;
  slow for big batches.

### A rule that prevents a subtle bug
Never mix two embedding models in one database. Each model builds its **own** meaning map; positions from
map A and map B can't be compared, just as coordinates on two different city maps can't. So switching
models means re-computing every stored embedding (`scripts/reembed_evidence.py`).

---

## The whole flow in one picture

```
new evidence ──► ingest_evidence()
                    ├─ classify type
                    ├─ record source (HUMAN / TOOL / URL + where)      ← provenance
                    ├─ link to parent evidence if derived              ← lineage
                    ├─ embed (local bge, 768 numbers)
                    ├─ similarity ≥ 0.95 to existing? → same duplicate cluster   ← echo detector
                    ├─ weight (AI opinion = 0.4 or 0)
                    └─ save + write one event (Lesson 4)
```

## The whole idea in one paragraph

> "All evidence enters through one ingestion function that records provenance (source type and URI) and
> lineage, embeds the text locally with bge-base, and clusters near-duplicates at cosine similarity 0.95,
> so repeated reports of the same finding don't inflate support for a hypothesis. Model-generated evidence
> is down-weighted, because a model's opinion isn't an observation. Embeddings are local for cost and
> privacy, and we never mix embedding models in one database, because vectors from different models aren't
> comparable."

## Check yourself
1. What is provenance, and why does a detective need it?
2. Explain the "five newspapers" problem and how duplicate clusters solve it.
3. Why is the threshold 0.95 rather than something lower?
4. Why is AI-generated evidence down-weighted?
5. Why can't you mix two embedding models in one database?


---
---

# Going deeper

## D1. pgvector: how "find similar evidence" runs inside Postgres
pgvector adds a column type and distance operators:
```sql
CREATE EXTENSION vector;
ALTER TABLE evidence ADD COLUMN embedding vector(768);     -- 768 numbers per row

-- the 5 most similar items in one case:
SELECT evidence_id, 1 - (embedding <=> $2) AS cosine_similarity
FROM evidence
WHERE case_id = $1
ORDER BY embedding <=> $2        -- <=> is cosine DISTANCE (0 = identical direction)
LIMIT 5;
```
- `<=>` = cosine **distance** = 1 − cosine similarity. A similarity threshold of **0.95** is a distance of
  **0.05**.
- `<->` = ordinary (Euclidean) distance; `<#>` = negative dot product.
- With many rows, pgvector can build an approximate index (**HNSW** or **IVFFlat**, the same ideas as
  Lesson 1's appendix D2), so this stays fast.
- Big advantage: the similarity search and the normal filters (`WHERE case_id = $1`) run in **one**
  database, inside the same transactions. No second system to keep in sync.

## D2. The duplicate check, as an algorithm
```
given new evidence with embedding v, in case c:
    nearest = the existing evidence in case c with the highest cosine similarity to v
    if nearest exists and similarity(v, nearest) >= 0.95:
        new.duplicate_cluster_id = nearest.duplicate_cluster_id   # join its cluster
    else:
        new.duplicate_cluster_id = None (or a new cluster)        # it's something new
```
(`_detect_duplicate_cluster(case_id, embedding, threshold=0.95)` in `case_engine/evidence.py` returns an
existing cluster id or `None`.)

Limits worth knowing (honesty scores points):
- It's **per case**. The same finding in two different cases isn't merged, which is intended (cases are
  separate investigations).
- It compares **meaning**, so two reports that are word-for-word different but say the same thing are
  merged; two that share words but say opposite things ("X is safe" vs "X is not safe") can score high
  too. Embeddings are weak at negation. That's a known weakness of embedding similarity in general.
- It's a **threshold**, chosen by judgment. A principled way to set it: label pairs as duplicate or
  not-duplicate, then pick the threshold that best separates them (plot precision/recall per threshold).

## D3. Provenance fields and why each exists
| Field | Example | Why |
|---|---|---|
| `source_type` | `HUMAN`, `TOOL`, `URL` | different trust; a tool's finding ≠ a person's note ≠ a web page |
| `source_uri` | `https://arxiv.org/abs/...`, `repointel://finding/123` | go back and check the original |
| lineage link | "derived from ev_017" | a summary isn't independent of what it summarises |
| `duplicate_cluster_id` | `dc_4a1...` | repeated reports count once |
| weight | 1.0 observation, 0.4 model inference | an AI opinion isn't an observation |
The defaults matter too: when a caller doesn't say, `source_type` defaults to `HUMAN`, the
conservative choice. RepoIntel explicitly sends `TOOL`.

## D4. Why "independence" is the real point (a little probability)
If two witnesses **independently** say the car was red, and each is right 80% of the time, together they're
much more convincing than one. But if the second just repeated the first, you still have one 80% witness.
Treating copies as independent double-counts the same information and makes the system **overconfident**.
In statistics this is the difference between independent observations and correlated ones, and it's why
the clusters and lineage links exist.

## D5. The local embedding model, concretely
- `BAAI/bge-base-en-v1.5`: "BGE" = BAAI General Embedding, from the Beijing Academy of AI; "base" = the
  medium size (about 110 million parameters); output 768 numbers; English.
- Runs through the `sentence-transformers` library on the CPU; about 1–2 texts per second on this laptop.
- Swapping it for another model needs `scripts/reembed_evidence.py` (re-compute every stored vector), because
  different models produce incompatible maps (the lesson's "two city maps" point).
- A design pattern hidden here: the embedding backend is a **replaceable component** (`EMBEDDING_BACKEND`).
  A bigger model or a GPU later shouldn't require redesigning ICE.

## D6. Provenance beyond ingestion: carrying "why this mattered" into actions
Evidence provenance is only half the story. When ICE's background scanner (`case_engine/endogenous.py`) spots an
uncited log, a stuck hypothesis, or an aged contradiction, it turns that signal into a `REVISIT_HYPOTHESIS`
action (`case_engine/action.py`).

Earlier, that hand-off dropped the candidate's metadata and wrote a generic description
(`"Integrate previously-unused material"`). You could see *what* action ICE proposed, but not *which*
signal triggered it or *why* it mattered.

Now `_endogenous_action_kwargs` passes `result_payload={"provenance": {...}}` into `create_action`
(carrying `candidate_id`, `source`, `item_type`, `origin`, `activated_by`, `urgency`, and
`internal_activation`) alongside a specific `expected_outcome`, and `execute_action` preserves that
`"provenance"` block when the action finishes. That keeps the chain intact from raw source → evidence →
endogenous signal → proposed action → executed outcome.
