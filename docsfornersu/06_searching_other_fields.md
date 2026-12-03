# Lesson 6 — How ICE searches other fields for ideas (Thompson sampling and DPP)

No background assumed. This is the most "research-y" lesson, and also your most original story.
Take it slowly; there are two clever ideas, explained with everyday examples first.

---

## Part 1. Your story (tell it in interviews; it's genuine and memorable)

You asked an AI: "How can my chatbot sometimes explore unrelated topics instead of always circling
around the user?" It answered with ideas from AI-agent research only, because that's where chatbots live.

Then, studying NLP, you met **MMR** (Maximal Marginal Relevance), a 1998 technique from **search
engines** for picking results that are relevant but *not all the same*. That was exactly the mechanism you
needed. It came from a **different field**.

Lesson: **the best solution to a problem is often already solved in another field**, and AIs (and people)
tend to search only inside the problem's own field. ICE's discovery feature exists to fix that habit
automatically. (Code: `case_engine/discovery.py`.)

---

## Part 2. The pipeline in plain steps

1. **Remove the field's words from the problem.** "Make the chatbot explore new topics" becomes
   "choose items that balance value and novelty". Now it sounds like a question for statisticians,
   ecologists or economists, not just AI people. (`abstract_problem`, done by the language model.)
2. **Find which fields have studied that neutral problem.** Two independent sources:
   - **OpenAlex**, a free database of ~250 million scientific papers: search the neutral phrases and count
     which fields the hits come from. That's data, not opinion (`openalex_field_census`).
   - the language model's suggestions (`llm_fields`).
3. **Choose a handful of fields: relevant, but different from each other.** This is where the two clever
   ideas come in (Parts 3 and 4). (`select_fields`)
4. **Get papers from each chosen field** (`field_sources`), plus your own research library first.
5. **Rank papers by what they compute, not their vocabulary.** Each paper is reduced to a
   "fingerprint" of its structure (what goes in, what operation, what comes out), so a biology paper
   that computes the same thing as your problem ranks high even though no words match
   (`case_engine/fingerprint.py`).
6. **Extract "mechanism cards"** (what the method does, how it would transfer to your problem), and
   **every card must cite a real paper from the list**. Cards citing nothing real are thrown away. This
   blocks invented answers (`extract_cards`).

---

## Part 3. Clever idea 1: Thompson sampling (learning which fields pay off)

### The restaurant problem
You're in a new city for a month. There are 20 restaurants. Each night you pick one.
- Always go to the best one so far? You might never discover a better one. (**Exploitation** only.)
- Always try a new one? You waste nights on bad food. (**Exploration** only.)
This trade-off is called **explore vs exploit**, and this setup is called a **multi-armed bandit**
(named after slot machines, "one-armed bandits": which machine pays best?).

### Thompson's trick: keep a belief and roll the dice with it
For each restaurant, keep a score of **good visits** and **bad visits**. Your belief about how good it is:
- a place with 9 good and 1 bad: "probably great, and I'm fairly sure";
- a place never visited: "could be anything from awful to amazing; no idea".

Each night, for **each** restaurant, draw a random guess **from your belief**:
- the 9-good place usually draws something high, like 0.85;
- the unknown place draws anything between 0 and 1; **sometimes 0.95**.
Then go to whichever drew highest.

Result: you mostly go to proven places, but unknown places **sometimes win their draw and get tried**.
And as you learn, your beliefs sharpen and the draws become reliable. **Nobody had to set an exploration
percentage by hand**; the uncertainty does it.

The math name for this belief is the **Beta distribution**: Beta(1 + good, 1 + bad).
Beta(1,1) is "completely unknown, every value equally likely".

### In ICE
- The "restaurants" are **scientific fields**.
- "Good visit" = you marked a mechanism from that field **reuse** or **adapt**; "bad visit" = **reject**
  (`decide_mechanism` → `FieldBandit.record`).
- Each run, every candidate field draws a number (`FieldBandit.draw`), and relevance is multiplied by
  (0.5 + draw). Fields you found useful rise; untried fields still get chances.

### Classic interview comparison
- **ε-greedy**: explore at random, say 10% of the time. Simple, but explores blindly.
- **UCB** (Upper Confidence Bound): prefer options with high average *plus* a bonus for uncertainty.
  Deterministic.
- **Thompson sampling**: sample from your belief. Simple, Bayesian, usually works best in practice.

---

## Part 4. Clever idea 2: the DPP (choosing a varied team, not five copies)

### The problem
Suppose the five most relevant fields are Information Retrieval, Machine Learning, Recommender Systems,
AI and Human-Computer Interaction. All five are computer science; you'd get nearly the same answers five
times. You want **relevant AND different**.

### The idea, as a team-building picture
Pick a team of 5 for a quiz. Five history experts score well individually but cover only history. A good
team is strong **and** covers different subjects.

A **DPP** (Determinantal Point Process) is a mathematical way to score a *whole set* that rewards exactly
that: each member being good, and the members being different from each other.

### Why the word "determinant"? (the geometric picture)
Imagine each field as an **arrow**:
- the arrow's **length** = how relevant it is;
- the arrow's **direction** = what the field is about (similar fields point in similar directions).

For two arrows, the area of the parallelogram they form is big when both are long **and** they point
in different directions. If they point the same way, the parallelogram is flat, so the area is nearly zero.
The **determinant** is the mathematical tool that computes this area (or volume, for more arrows).
So "maximise the determinant" = "choose arrows that are long and spread out" = "relevant and diverse".

### A two-item calculation you can do by hand
Two fields, both fully relevant. Their similarity `s` goes into a little table:
```
| 1  s |
| s  1 |     determinant = 1·1 − s·s = 1 − s²
```
- very similar fields, s = 0.9 → 1 − 0.81 = **0.19** (bad team)
- quite different fields, s = 0.1 → 1 − 0.01 = **0.99** (good team)
The DPP prefers the different pair. That's all a DPP is, scaled up.

### How ICE picks the set
Finding the absolute best set is extremely slow (the number of possible sets explodes). So ICE uses a
**greedy** method: add one field at a time, each time choosing the one that increases the volume the most.
There's a known fast way to do this (Chen, Zhang & Zhou, 2018). (`serendipity.diversity.dpp_select`.)

### Pushing away from "home"
The problem's own field (e.g. computer science) is given to the DPP as already chosen ("preselected")
but never returned. Everything similar to it gets discounted, so the search is pushed **out of the home
field**. That's the "don't search only where the problem lives" lesson, built into the math.

### DPP vs MMR (likely question, and a nice link to your story)
MMR compares a candidate with the **single most similar** item already chosen. DPP looks at redundancy
with the **whole set at once**. MMR is the simpler cousin; DPP is the more principled one.

---

## Part 5. Two lanes (added for "my research is biased")

Your own research library and history lean toward AI. So the chosen fields are split into two **lanes**:
- **near lane**: the relevant, diverse picks from Part 4;
- **exploration lane**: a share of slots (60% while experimenting, a setting called
  `ICE_DISCOVERY_EXPLORE_SHARE`) for fields **far from home and from the near picks**, still loosely
  relevant, chosen by Thompson draw × distance.
Every pick is labelled with its lane, and your feedback is tracked per lane, so you can **see** whether
exploration actually finds useful things, rather than trusting that it does.

---

## Part 6. Does it work? (be precise and honest)
A benchmark of 8 problems whose good cross-field answers are known (`benchmark/discovery_live.py`):
- the old approach (search the problem's own field): **0 of 8**;
- discovery: 1 of 8;
- discovery + structure fingerprints: **3 of 8**. It found MMR, "decorrelated backoff" (from networking) and
  "ant-colony stigmergy" (from biology).
Say it honestly: **progress, not success**; quality depends on the language model.

---

## Say it in an interview

> "Discovery restates a problem without its domain vocabulary, finds which scientific fields studied it
> using an OpenAlex census plus the LLM, and then picks fields with Thompson sampling times a DPP. Thompson
> sampling keeps a Beta belief per field, learned from my reuse/reject feedback, so useful fields rise and
> untried ones still get explored without a hand-set exploration rate. The DPP picks a set that is relevant
> and mutually diverse, because the determinant of the similarity kernel is like the volume spanned by the
> items, and the home field is preselected so the search is pushed away from it. Papers are re-ranked by
> structural fingerprints, and mechanism cards must cite real sources. On 8 benchmark problems it went
> from 0 to 3 correct cross-field answers."

## Check yourself
1. Explain explore vs exploit with the restaurant example.
2. Why does an untried field sometimes win under Thompson sampling?
3. Compute the 2×2 determinant for similarity 0.5. Better or worse than 0.1?
4. Why is the home field "preselected" but never returned?
5. One sentence: how does DPP differ from MMR?


---
---

# Going deeper

## D1. The Beta distribution, from coin flips
Suppose a field gave useful mechanisms **s** times and useless ones **f** times. What's its true "success
rate" p? You can't know exactly, but you can hold a **belief**: a curve over all possible p from 0 to 1,
high where p is plausible.

The Beta distribution is exactly that curve: **Beta(α, β)** with α = 1 + s and β = 1 + f.
- **Beta(1, 1)**: a flat line. Every p from 0 to 1 is equally plausible ("I know nothing").
- **Beta(2, 1)** (one success): leans toward high p, but very wide.
- **Beta(10, 2)** (9 successes, 1 failure): a narrow peak around 0.8–0.85 ("probably good, and I'm fairly sure").
- **Beta(2, 10)**: narrow peak near 0.15 ("probably bad").

Useful facts:
- **Mean** = α / (α + β). Beta(10, 2) → 10/12 ≈ 0.83. That's what `FieldBandit.stats()` reports as
  `posterior_mean` (u+1)/(u+n+2).
- **Width** shrinks as α + β grows: more evidence, narrower belief.
- **Updating is just counting**: a new success adds 1 to α, a failure adds 1 to β. (The technical reason this
  works so neatly: the Beta is the *conjugate prior* of the coin-flip (Bernoulli) model. You only need to
  know the phrase.)

## D2. Thompson sampling, simulated by hand
Two fields: **A** = Beta(10, 2) (proven), **B** = Beta(1, 1) (never tried).
Each round, draw one random number from each curve; the higher draw wins.
```
round   draw A   draw B   winner
1       0.86     0.41     A
2       0.79     0.93     B   ← the flat curve sometimes produces a high number
3       0.81     0.22     A
4       0.88     0.67     A
```
How often does B win? B's draw beats A's when B happens to land above ~0.83, which a flat curve does about
15–20% of the time. So **B gets explored about one round in six, automatically**. If B is then rated
useful, its curve shifts up and it wins more; if rated useless, its curve shifts down and it fades.
**The exploration rate adjusts itself** to how uncertain you are. That's the property to explain.

The real code (`serendipity/bandit.py`):
```python
def thompson_draw(rng, alpha, beta, prior_a=1.0, prior_b=1.0):
    return rng.betavariate(alpha + prior_a, beta + prior_b)   # Python's built-in Beta sampler
```
and in `select_fields`:
```python
c["thompson"]  = bandit.draw(c["field"], rng)                      # the random draw
c["relevance"] = max(base, 0.05) * (0.5 + c["thompson"])            # scales relevance between ×0.5 and ×1.5
```
The draw doesn't replace relevance; it **modulates** it. A field must still be about the problem; feedback
tilts the odds.

**Regret** (vocabulary): the total amount you lost compared with always picking the best option. Good bandit
algorithms have regret that grows only *logarithmically* with time: they stop wasting rounds quickly.
Thompson sampling has this property.

## D3. The DPP, one level of algebra deeper
Items i (fields) with quality q_i (relevance) and similarity S_ij (S_ii = 1). The **kernel matrix**:
`L_ij = q_i · S_ij · q_j`.
The score of a set Y is `det(L_Y)` (the determinant of the rows/columns of the items in Y).

For two items it can be factored neatly:
```
det | q1²        q1·S·q2 |  = q1² · q2² · (1 − S²)
    | q1·S·q2    q2²     |
```
Read it as: **(how good is item 1)² × (how good is item 2)² × (how different they are)**.
- S = 0 (completely different) → full score;
- S = 1 (identical) → score 0. A set with duplicates is worthless.
That one formula is the entire intuition of DPPs.

For three or more items there's no such short formula, but the meaning is the same: the determinant is the
squared **volume** spanned by the item vectors, so long (relevant) and spread-out (different) vectors win.

## D4. The greedy algorithm in the real code (`serendipity/diversity.py::dpp_select`)
Finding the best set exactly means checking every possible set (for 30 fields and k = 5, about 142,000
sets, and it explodes quickly). So greedy:
```
selected = []
repeat k times:
    for every remaining item i: d2[i] = how much "new volume" i would add to the selected set
    pick the item with the largest d2      → add it
    update every other item's d2 (they lose volume in the direction just covered)
stop early if every remaining d2 is ~0 (the rest is redundant with what's chosen)
```
In the code:
- `d2[i]` starts as `L_ii` (the item's own quality²). It's the "new volume" item i would add.
- `take(j)` adds item j and, for every other item i, subtracts the part of i that **overlaps** with j
  (`d2[i] -= e * e`). After this, `d2[i]` measures only what's *new* about i.
- The trick that makes this fast is an **incremental Cholesky factorisation** (Chen, Zhang & Zhou,
  NeurIPS 2018). Cholesky is a standard way to decompose a matrix; "incremental" means updating it one
  item at a time instead of recomputing the determinant from scratch. Cost: about k²·n operations instead of
  computing determinants of all subsets.

Geometrically, `d2[i]` is the squared length of the part of item i's vector that **sticks out** of the space
already covered by the chosen items. Picking the largest each time = always adding the item that's most
"new and good".

**Relevance becomes quality** via `q_i = exp(θ · r_i)` (with r scaled to 0..1) and
`θ = λ / (2(1 − λ))`. With λ (`lambda_mult`) near 1, θ is large, relevance differences are exaggerated, and
the DPP behaves like plain ranking. With λ near 0, θ ≈ 0, all qualities ≈ 1, and only diversity matters.
That's how one knob slides from "most relevant" to "most diverse".

**Preselected items** (the home field) are passed through `take(p)` *before* the loop. They shrink every
similar item's `d2` without ever being returned. That's the mathematical form of "push away from home".

## D5. MMR next to DPP, concretely
MMR picks, one at a time:
`next = argmax over i [ λ · relevance(i) − (1 − λ) · max over chosen j of similarity(i, j) ]`
It only looks at the **single most similar** chosen item. Example: you've chosen two fields, X and Y.
Candidate Z is 0.6 similar to X **and** 0.6 similar to Y. MMR sees only 0.6. The DPP notices Z overlaps with
*both*, so it's more redundant than either number suggests. That's why the DPP handles sets better. It's also
why MMR is simpler and cheaper, and often good enough.

## D6. The two lanes, in the real code (`case_engine/discovery.py::select_fields`)
```
k_explore = round(share × k), at least 1 and at most k − 1 when k ≥ 2
near picks    = DPP over Thompson-scaled relevance, home field preselected
for each remaining field:
    distance = 1 − (max similarity to home or any near pick)
    explore_score = sqrt(base relevance) × Thompson draw × distance
exploration picks = DPP over explore_score, conditioned on home + near picks, λ ≤ 0.3
```
- `sqrt(relevance)` **flattens** relevance: a field with 0.25 relevance becomes 0.5. Weakly related fields
  get a real chance, but completely unrelated ones (relevance near 0) still can't win. "Different" must
  still mean "useful", not random.
- `share` comes from `ICE_DISCOVERY_EXPLORE_SHARE` (0.6 when `EXPERIMENT_MODE` is on, 0.25 otherwise).
- Tests (`tests/unit/test_discovery.py`): the exploration lane takes its share and is labelled; the two-lane
  set is more diverse than relevance-only top-k (an **ablation**); share 0 reproduces the old behaviour
  (a **null test**); feedback updates per-lane statistics.

## D7. Structural fingerprints (one paragraph you can say)
Words are domain-specific ("users", "topics" vs "foragers", "patches"), but the *computation* often isn't
("choose among options to balance immediate value against novelty"). The fingerprint step asks the LLM to
describe a paper by facets: **data object** (what's being processed), **structure** (graph, sequence,
set), **operation/inference** (sampling, optimisation, ranking) and **problem form** (selection under
trade-off...). Papers are ranked by similarity to the *problem's* fingerprint, combining original wording
with the domain-stripped wording. The idea is adapted from recent work on cross-domain retrieval
(arXiv 2609.07595). On a small sample, combining original and stripped wording reached 0.43 recall@10, vs
0.17 random and 0.28 for plain TF-IDF. Say "small sample, indicative".
