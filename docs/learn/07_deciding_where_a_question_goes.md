# Lesson 7 — How ICE decides where a question should go (the learned router)

No background assumed. Uses the "meaning map" from Lesson 1.

---

## Part 1. The problem

During an investigation ICE generates search questions, and each must go to the right place:
- **"Which techniques reduce repetition in recommendations?"** → the **web** (outside knowledge);
- **"Where in our code do we pick the next topic?"** → **our codebase**, via RepoIntel.

Send a question to the wrong place and you get useless results: the web knows nothing about your private
code, and your code contains no research papers.

## Part 2. The first version: keyword rules (and why it failed)

The first version used a list of trigger words: if the question contains "code", "function", "file",
"where in"... send it to the codebase; otherwise the web. Such a rule is called a **regular expression**
(regex): a text pattern.

It failed on questions like "how do *other fields* decide *where* to explore next?". That has the word
"where", so it went to the codebase, but it's clearly a research question. Keyword rules see words, not
meaning. On a test of 16 questions it got only **9 right**.

## Part 3. The fix: route by meaning ("semantic router")

### The idea, as a sorting office
A post-office worker learns by example: "letters like *these* go to bin A, letters like *those* go to bin B".
A new letter goes to the bin whose examples it resembles most.

The router does exactly that:
1. Each route (web, code) has a handful of **example questions**.
2. All examples are placed on the meaning map (embeddings, using ICE's local bge model).
3. A new question is placed on the map; it goes to the route whose examples are **closest**
   (cosine similarity, as in Lesson 1).

This technique is called **nearest-neighbour classification**: decide by your closest known examples.
The pattern is known as a *semantic router* (the open-source project aurelio-labs/semantic-router
popularised it). ICE implements it in about 100 lines on top of the embedder it already has, instead of
adding another library. A small, deliberate reuse decision you can mention.
(Code: `case_engine/router.py`, class `SemanticRouter`, methods `scores()`, `route()`, `record()`.)

## Part 4. Two smart details

### 1. It says "I'm not sure" instead of guessing
If the question is about equally close to both routes (the difference, called the **margin**, is below
`ROUTER_MIN_MARGIN`), `route()` returns **nothing**, and ICE falls back to the old keyword rule. Better to
admit uncertainty than to flip a coin with confidence. (In AI this is called **abstaining**.)

### 2. It learns from results
When a routed search actually **produced useful evidence**, that question is added as a new example of
its route (`record()`). Over time the examples look more and more like the questions *you* really ask, so
routing gets better without anyone rewriting rules. This is **online learning**: learning continuously
from use, not in one training session. The examples are saved in `data/search_router.json`.

Honest caveat to mention: learning from "produced evidence" assumes that evidence means the route was
right. Usually true, but a wrong route that happens to return something would be learned too.

## Part 5. Does it work?
On 16 held-out questions (questions not used as examples; *held-out* means kept aside for testing):
**15 of 16** correct with the router vs **9 of 16** with keywords (`benchmark/router_eval.py`).
The regex's main failure was sending cross-field research questions into the codebase.

## The whole flow in one picture
```
question ──► embed (local bge) ──► similarity to web examples vs code examples
                                         │
                     clear winner? ──yes──► route there ──► evidence found? ──► add as new example
                                         │no (margin too small)
                                         ▼
                                   fall back to keyword rule
```

## The whole idea in one paragraph

> "ICE routes each search either to the web or to the codebase. The first version used keyword rules and
> got 9 of 16 right, because it matched words like 'where' rather than meaning. I replaced it with a
> semantic router: each route has example questions embedded with a local model, and a new question goes
> to the route with the most similar examples, which is nearest-neighbour classification. It abstains
> when the margin is small and falls back to the rules, and it learns online by adding questions whose
> searches produced evidence as new examples. On held-out questions it scores 15 of 16."

## Check yourself
1. Why did the keyword rule fail on "how do other fields decide where to explore next"?
2. Explain nearest-neighbour classification with the sorting-office example.
3. What does the router do when it's unsure, and why is that good?
4. What is online learning? What's one risk of how this router learns?
5. What does "held-out" mean, and why test on held-out questions?


---
---

# Going deeper: the real router code (`ICE-improved/ice/case_engine/router.py`)

## D1. How a question is scored
```python
def scores(self, text):
    q = self._embed([text])                    # the question's vector (local bge model)
    out = {}
    for route in SEED:                         # SEED = the starting examples: {"web": [...], "code": [...]}
        vecs = self._route_vecs(route)         # vectors of that route's examples (seed + learned)
        sims = np.sort(vecs @ q[0])[::-1]      # similarity to every example, highest first
        out[route] = float(np.mean(sims[:3]))  # route score = average of its 3 closest examples
    return out
```
Why "average of the **3** closest" instead of just the single closest?
- **1 closest** (1-nearest-neighbour) is fragile: one odd example can hijack a decision.
- **All examples averaged** blurs everything: a route with many varied examples gets a mushy average.
- **Top 3** is the middle ground. It's a form of **k-nearest-neighbour** scoring with k = 3.
`vecs @ q[0]` is a matrix–vector product: one dot product per example in one step. The vectors are
normalised, so the dot product is the cosine similarity.

## D2. The "I'm not sure" rule
```python
def route(self, text):
    sc = self.scores(text)
    best = max(sc, key=sc.get)
    margin = sc[best] - min(sc.values())       # how far ahead the winner is
    if margin < MIN_MARGIN:                    # MIN_MARGIN = 0.015 (env ROUTER_MIN_MARGIN)
        return None, {"reason": "close call"}  # abstain → caller falls back to the keyword rule
    return best, {"reason": "semantic"}
```
Every decision also returns its **scores and margin**, so a wrong route can be debugged ("it chose code with
margin 0.02"). Decisions that explain themselves are a recurring theme in this project.

Why is 0.015 so small? Cosine similarities between sentences embedded by the same model sit close
together (often between 0.6 and 0.9), so differences that matter are small numbers. The value is a
judgment call; the principled way to set it is to sweep values on the held-out questions and pick the one with
the best accuracy-to-abstention trade-off.

## D3. Learning, and its guard rails
```python
def record(self, text, route):
    if route not in SEED or not text or text in SEED[route] or text in self._learned[route]:
        return                                                   # ignore unknown routes and repeats
    self._learned[route] = (self._learned[route] + [text[:300]])[-_CAP:]   # keep the newest 400
    self._vecs.pop(route, None)                                  # forget cached vectors → recompute next time
    ... write the file atomically (temp file + replace, with retry on Windows)
```
Guard rails to mention:
- **Cap of 400 learned examples per route** (`_CAP`): memory and time stay bounded, and very old examples age out.
- **Texts trimmed to 300 characters.**
- **Seed examples are never removed**, so the router can't "forget" its original definition of each route.
- **Cache invalidation**: after learning, the route's cached vectors are dropped so the next decision
  includes the new example. (Same principle as Lesson 2's D5: derived data must be refreshed with its source.)
- **A lock** around the update, because several requests may learn at the same time.

## D4. Why not a trained classifier (logistic regression, fine-tuned model)?
Possible, and with thousands of labelled questions it might be more accurate. But:
- a few dozen examples is too little to train well; nearest neighbours work from few examples;
- adding an example takes effect **immediately**, with no retraining step;
- it's **transparent**: you can list the examples that caused a decision.
This is a good "I considered the alternative" answer.

## D5. How the evaluation is fair
`benchmark/router_eval.py` uses **16 held-out questions**: questions that are **not** among the
examples. Testing on the examples themselves would be like grading a student on the exact questions they
memorised. Results: semantic router **15/16**, keyword rule **9/16**. The regex mainly failed on cross-field
research questions containing code-ish words like "where".
Honest note: 16 questions is small. A bigger set would give a more reliable number.

## D6. Where it plugs in
The investigation cycle proposes a SEARCH action; the action executor asks the router for "web" or
"code"; "web" runs keyless web and paper search, "code" goes to RepoIntel through the RepoIntel
executor; if the search produced evidence, `record()` teaches the router. A closed feedback loop: **decide → act →
observe → learn**.
