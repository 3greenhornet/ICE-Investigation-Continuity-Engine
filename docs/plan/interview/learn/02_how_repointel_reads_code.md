# Lesson 2 — How RepoIntel reads code and remembers how it connects

No background assumed. New words are explained the first time they appear.

---

## Part 1. The problem, as a story

Your manager says: **"We're changing the `verify_token` function. What could break?"**

To answer, you need to know who **uses** `verify_token`, who uses *those*, and so on.
Text search can't tell you that reliably. The word `verify_token` might appear in a comment, a test name
or a log message that has nothing to do with calling it.

What you need is a **map of the code's structure**: which file holds which function, and which function
calls which. RepoIntel builds that map. This lesson shows how.

---

## Part 2. Step 1: the computer "reads" code like a grammar teacher (parsing)

When you read `total = price * 2`, you see a sentence. A grammar teacher would break it down:
"*total* is the thing being set; *price * 2* is the value; *price* and *2* are joined by multiplication."

**Parsing** is the computer doing that grammar breakdown for code. The result is a **tree**:

```
assignment
├── target: total
└── value: multiplication
          ├── price
          └── 2
```

This is called a **syntax tree**. For a whole file, the tree says: this file has a class `ShoppingCart`
(lines 10–40); inside it, a function `add` (lines 12–18); inside `add`, a call to `save()`, and so on.

RepoIntel uses a parser called **tree-sitter**. Why tree-sitter?
- It knows **many languages** (Python, JavaScript, Java, Go, Rust, C#, C++...), so one tool works for any repository.
- It's **forgiving**: half-written code with errors still gets a usable tree.
- It's **fast**.

From the tree, RepoIntel pulls out the **symbols**: the named things (functions, classes, methods), each
with its file and line numbers.
(In the code: `core/parsing/tree_sitter_parser.py` and `core/parsing/symbol_extractor.py`.)

---

## Part 3. Step 2: drawing the map (the graph)

A **graph** in computing doesn't mean a chart. It means **dots joined by arrows**:
- the dots (called **nodes**) are things: a file, a function, a class;
- the arrows (called **edges**) are relationships: "contains", "calls".

```
[file auth.py] ──contains──► [verify_token]
[file routes.py] ──contains──► [login_route] ──calls──► [verify_token]
[file admin.py] ──contains──► [admin_panel] ──calls──► [login_route]
```

Now the manager's question is easy: start at `verify_token` and **walk the "calls" arrows backwards**:
`verify_token` ← `login_route` ← `admin_panel`. Changing `verify_token` might affect those two.
That's called **impact analysis**. RepoIntel walks up to 5 steps back
(`trace_impact_radius(start_node, max_depth=5)`; the user-facing version is `get_impact_analysis`).

How does the walk work? Look at all direct callers first, then their callers, one ring at a time,
like ripples in water. That's called **breadth-first search**.

### Where the map is stored
In an ordinary **SQLite** database: a single file, no database server to run. It has two tables:
`nodes` (the dots) and `edges` (the arrows). (In the code: `core/storage/sqlite_graph_store.py`,
class `SQLiteGraphStore`.)

Interview question: *"Why not a real graph database like Neo4j?"* Answer: our walks are short (5 steps at
most) and the graphs are small. SQLite needs zero setup and is very reliable. A graph database pays off
when graphs are huge and walks are long.

### A real bug you can tell as a story
RepoIntel can hold **several repositories** in the same database. Two repositories could both have a
function named `main`, so the dots weren't automatically labelled with their repository. Counting
"functions in repository X" over the whole table mixed repositories together.
Fix: every question goes through one helper, `_repo_symbol_ids(repo_id)`. It starts from that
repository's file dots and follows only their "contains" arrows, so it only ever sees that repository's
symbols. (One door for every query means the rule can't be forgotten somewhere.)

---

## Part 4. Step 3: don't redo everything when one file changes (incremental indexing)

### The problem
Building the map and the search indexes for a big repository takes minutes. If you fix one typo and
RepoIntel rebuilds everything, that's wasteful.

### Idea 1: fingerprints
A **hash** is a short fingerprint computed from content. The same content always gives the same
fingerprint, and any change gives a completely different one. (Example algorithm: SHA-256.)
So: keep each file's fingerprint; if it hasn't changed, skip the file.

### Idea 2: fingerprint the *structure*, not the text
But if you only fix a comment or reformat spaces, the *text* changed while the *behaviour* didn't.
A text fingerprint would still trigger a rebuild.

So RepoIntel fingerprints the **syntax tree** from Part 2 instead. Comments and spacing aren't part of the
tree, so the fingerprint stays the same, and nothing is rebuilt. Only real changes (new logic, renamed
things) change the tree.

### Idea 3: fingerprints of fingerprints (a "Merkle tree")
Each function gets its own fingerprint. The file's fingerprint is computed **from its functions'
fingerprints**. Picture a family tree where the parent's ID is made from the children's IDs:

```
file fingerprint  =  hash( fp(verify_token) + fp(decode) + fp(login_route) )
```

If only `decode` changed, the file fingerprint changes, and comparing children shows **exactly which
function** changed. Only that one function is re-read, re-embedded and re-linked in the map. This idea is
called a **Merkle tree**, and Git uses the same idea to notice which files changed.

(In the code: `core/ingestion/incremental.py`: `compute_ast_structural_hash`,
`find_structurally_changed_nodes`, `IncrementalASTIndexer.process_file_diff`. The map is patched with
`remove_file_graph` and `insert_partial_graph` in the graph store.)

### Another real bug
Users can say "ignore these files" (exclude patterns), for example big generated dumps. The first version
forgot those rules during *updates*, so ignored files crept back in. Fix: the rules are saved per
repository and applied on every update, not just the first scan.

---

## The whole flow in one picture

```
repository files
     │  (only files whose structure-fingerprint changed)
     ▼
tree-sitter parses ──► syntax tree ──► symbols (functions, classes + line numbers)
                                            │
                    ┌───────────────────────┼──────────────────────┐
                    ▼                       ▼                      ▼
          graph: nodes + edges      chunks for search        fingerprints saved
          (SQLite)                  (Lesson 1)               for next time
```

---

## Say it in an interview

> "RepoIntel parses code with tree-sitter into syntax trees, extracts the symbols, and stores the
> relationships (which file contains which function, which function calls which) as a graph in SQLite.
> That lets it answer impact questions by walking the call edges backwards. For updates it doesn't rehash
> text. It hashes the syntax tree as a Merkle tree, so comment or formatting changes cost nothing, and
> only functions whose structure actually changed are re-indexed."

## Check yourself
1. What is a syntax tree, in one sentence?
2. What are nodes and edges? Give one example of each from a real program.
3. Why does fixing a comment not trigger re-indexing?
4. In a Merkle tree, how do you find which function changed?
5. Why was SQLite a reasonable choice for the graph?


---
---

# Going deeper

## D1. What a real syntax tree looks like
Python ships with its own parser, so you can see a tree yourself:
```python
import ast
print(ast.dump(ast.parse("total = price * 2"), indent=2))
```
prints (shortened):
```
Module(body=[
  Assign(
    targets=[Name(id='total')],
    value=BinOp(left=Name(id='price'), op=Mult(), right=Constant(value=2)))])
```
Every box (`Assign`, `BinOp`, `Name`) is a **node** of the tree. Comments and spaces are **not** in it.
That's exactly why fingerprinting the tree ignores formatting (Part 4 of the lesson).

tree-sitter produces the same kind of tree, but for ~40 languages, and it keeps exact byte positions, so
RepoIntel knows that `verify_token` runs from line 12 to line 18. tree-sitter also has a **query language**
for pulling patterns out of trees, roughly "find every `function_definition` and give me its `name` child".
That's how symbols are extracted without writing a separate parser per language.

**Incremental parsing** (tree-sitter's specialty): when you edit one line, it re-parses only the part of the
tree that changed. Code editors use it to recolour code as you type.

## D2. Breadth-first search (BFS) for impact analysis, in code
"Who is affected if `verify_token` changes?" means: walk the "calls" arrows **backwards**, ring by ring.
```python
from collections import deque

def impact(start, callers_of, max_depth=5):
    seen = {start}
    queue = deque([(start, 0)])          # (symbol, how many steps away)
    affected = []
    while queue:
        node, depth = queue.popleft()    # take the OLDEST item: that's what makes it breadth-first
        if depth == max_depth:
            continue
        for caller in callers_of(node):  # who calls this node?
            if caller not in seen:       # never visit twice (graphs can have cycles: A calls B calls A)
                seen.add(caller)
                affected.append((caller, depth + 1))
                queue.append((caller, depth + 1))
    return affected
```
Key points to say:
- **Queue** (first in, first out) → breadth-first: all distance-1 callers before distance-2.
  A **stack** (last in, first out) would make it depth-first instead.
- `seen` prevents infinite loops when code is **recursive** (functions that call each other in a cycle).
- `max_depth` (5 in RepoIntel's `trace_impact_radius`) stops the ripple at some point. Otherwise in a big
  codebase almost everything is "affected" at distance 10, which is useless.
- Cost: each node and edge is visited at most once → O(nodes + edges).

In SQL terms, `callers_of(node)` is:
```sql
SELECT source_id FROM edges WHERE target_id = ? AND edge_type = 'calls'
```
(A database can also do the whole walk in one query with a *recursive CTE*, `WITH RECURSIVE ...`.)

## D3. Why the map is per repository: the scoping function
Symbol ids look like `verify_token` or `auth.verify_token`. They're **not** prefixed with the repository,
so two repositories can produce the same id. File nodes *are* prefixed: `file:<repo_id>:auth.py`.
`_repo_symbol_ids(repo_id)` starts from all `file:<repo_id>:` nodes and follows their `CONTAINS` edges,
collecting only symbols that belong to that repository. Every graph query is filtered through that set.
Design lesson: when an invariant matters ("never mix repositories"), make **one function** the only way in,
so nobody can forget it.

## D4. A Merkle tree, worked
Say a file has three functions. Hash each function's **syntax tree** (not its text):
```
h1 = hash(tree of verify_token)   = 9f2a...
h2 = hash(tree of decode)         = 41c7...
h3 = hash(tree of login_route)    = e08b...
file hash = hash(h1 + h2 + h3)    = 7d55...
```
Now someone edits `decode`'s logic:
```
h2' = 03aa...                   (changed)
file hash' = hash(h1 + h2' + h3) = b912...   (changed, because a child changed)
```
Comparing old and new:
1. File hash differs → something inside changed.
2. Compare children: h1 same, **h2 different**, h3 same → only `decode` changed.
3. Re-chunk, re-embed and re-link **only** `decode`.

If someone only added a comment, the trees are identical, so every hash is identical and nothing happens.

Where else Merkle trees appear (good to mention): **Git** (every commit is a hash over a tree of file hashes,
which is why Git notices any change instantly), **Bitcoin** (transactions in a block), **file sync tools**
(compare folder trees quickly), and databases like Cassandra (repairing replicas).

## D5. Re-indexing a changed function touches three stores
When `decode` changes, three things must be updated **consistently**:
1. **graph**: remove the file's old nodes/edges (`remove_file_graph`), insert the new ones (`insert_partial_graph`);
2. **vector index**: remove `decode`'s old chunk and vector, add the new one;
3. **keyword index**: the BM25 index for that repository is invalidated and rebuilt
   (`RetrievalComponent.invalidate_repo`).
If one were skipped, the search would find code that no longer exists. That's a *stale index*.
Interview phrase: "derived indexes must be invalidated together with their source."

## D6. Exclude patterns, in detail
Patterns like `data/**` or `*repomix*` use **glob** syntax: `*` = any characters inside one folder level,
`**` = any number of folder levels. RepoIntel stores each repository's include/exclude patterns with the
repository and applies them on the first scan **and** on every update; files that become excluded are
deleted from the indexes. The original bug was applying them only on the first scan.
