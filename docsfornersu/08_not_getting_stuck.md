# Lesson 8 — Not getting stuck: hard follow-ups, honest answers, and how to demo

Read this after lessons 1–7. Interviewers don't stop at your prepared paragraph; they push with
"why?", "what if?", "how would you scale it?" and "did AI write this?". This lesson prepares those.

---

## Part 1. The rescue moves (when you don't know)

1. **Think out loud from what you DO know.** "I haven't measured that, but here's how I'd reason: the
   reranker is the slow step because it runs a model per candidate, so I'd expect latency to grow with the
   number of candidates..." Interviewers grade reasoning, not memory.
2. **Name the trade-off.** Almost every design question has the answer "it trades X for Y". Examples:
   exact vector search trades speed for perfect recall; the outbox trades disk space for not losing
   messages; the circuit breaker trades freshness (it may skip calls ICE could have answered) for speed.
3. **Say "I'd measure it" and say how.** "I'd run the benchmark with and without that piece; that's an
   ablation test."
4. **Admit limits before they find them.** Saying "a known limitation is..." makes you look senior.
5. **Never invent a number.** "I don't remember the exact figure; it was roughly..." is fine; a made-up
   precise number that falls apart under one more question is not.

---

## Part 2. "Did AI write this?" (it WILL come up)

Answer calmly and honestly:
> "Yes, I used AI coding assistants heavily, the way teams do now. My part was deciding what to build and
> why, choosing the architecture, setting the rules (one write path, fallbacks never invent data), writing
> the experiments and benchmarks, and verifying the output. Verifying is where I found real bugs: the
> event-number race, an agent tool running untrusted code with our API keys, and a benchmark that was
> secretly circular. I can walk you through any of these."

Then **prove it** with one bug story told in detail (Lesson 4's race is the best one). Being able to
explain why something broke is the strongest evidence that you understand it.

---

## Part 3. Hard follow-ups, with answers

### Search (Lessons 1–2)
- **"How would you know your search is good?"** Build a test set of questions with known correct files;
  measure *recall@k* ("is the right file in the top k?") and *MRR* ("how high is the first correct
  result?"). Compare against each retriever alone. That shows whether fusion helps. (Our MCP measurement:
  right file 5/6 vs 3/6 for grep, a small sample.)
- **"Why not just give the whole repo to a long-context model?"** Cost per question, slowness, and
  models get worse at finding details in very long inputs. Retrieval also gives citations you can check.
- **"What breaks at 10 million chunks?"** Exact vector search (checking every vector) becomes too slow
  → approximate nearest-neighbour indexes (HNSW, IVF in FAISS) trade a little recall for big speed; BM25
  indexes per repository get large → shard them; reranking stays fixed at top-20, so it's fine.
- **"What if the embedding model doesn't understand your codebase's jargon?"** That's exactly why BM25 and
  the graph are there: hybrid search degrades gracefully. A further step would be a code-specific
  embedding model.
- **"Why does RRF use 60?"** It's the constant from the original paper (Cormack et al., 2009) and works
  well across tasks; it flattens the difference between top positions so agreement matters more. It could
  be tuned on a benchmark.

### Reliability (Lesson 3)
- **"Can the outbox deliver the same message twice?"** Yes, if ICE stored it but the response got lost.
  That's *at-least-once delivery*. The fix is **idempotency**: the receiver recognises a repeat and doesn't
  store it twice. ICE's duplicate clusters catch repeated evidence by meaning; a stronger fix would be a
  unique message id checked by ICE. Say this honestly as a known gap.
- **"Exactly-once delivery?"** In distributed systems it's effectively impossible over an unreliable
  network; real systems do at-least-once plus idempotent receivers.
- **"Why not a message queue like RabbitMQ or Kafka?"** For one user on one laptop, a JSONL file needs
  zero extra infrastructure and is enough. With many users and machines, a real broker would be the right
  upgrade. (Knowing *when* to use the big tool is the point.)
- **"What happens if the disk is full?"** The append fails; the client never crashes the pipeline (rule:
  the bridge never raises), so the write is reported as not delivered. Honest gap: no alert for it.

### State (Lessons 4–5)
- **"Isn't storing every event wasteful?"** Text events are tiny compared with what auditability is worth;
  if needed, old events can be archived. Banks and Git make the same choice.
- **"Why Postgres for ICE but SQLite for RepoIntel?"** ICE has many concurrent writers and needs vector
  search (pgvector); RepoIntel's index is mostly written by one indexing job and read a lot, and SQLite is
  zero-setup. Different access patterns, different tools.
- **"Could the advisory lock cause deadlocks?"** A deadlock needs two locks taken in opposite orders.
  Each transaction takes one lock per case here, and it's released automatically at commit, so the
  classic deadlock pattern doesn't arise in this path.
- **"How do you test concurrency bugs?"** Make them likely: fire many simultaneous writes (we fired 25 at
  one case) and assert the invariant (numbers 1..25, no errors). Races hide in normal use.

### Discovery and routing (Lessons 6–7)
- **"Isn't Thompson sampling just randomness?"** No. The randomness is *shaped by evidence*: proven fields
  draw high reliably, and only uncertain ones vary a lot. Pure randomness ignores what you've learned.
- **"How do you know the diversity is useful and not just random?"** Honest answer: that's the open
  question. We measure diversity (it went from 1 subfield to 12 in the library queue), but usefulness
  needs the user's approve/reject decisions on exploration picks. Each pick is labelled with its lane so
  this can be measured. Diversity alone can be gamed.
- **"Why not let the LLM pick the fields directly?"** LLMs list the obvious fields first and stay near
  the problem's domain (the failure that started the project). The census adds data, the bandit adds
  learning from your feedback, and the DPP adds guaranteed spread.
- **"3 of 8 isn't great."** Agreed: it's progress from 0, not success. The benchmark is small, and the
  next steps are a better structural match and a larger benchmark.
- **"Your router learns from its own outputs. Isn't that dangerous?"** It can reinforce mistakes (a
  wrong route that still returned something gets learned). Mitigations: abstaining when unsure, and
  evaluating on held-out questions so drift is visible.

---

## Part 4. A 5-minute demo script (practise it until it's smooth)
1. **Start both services** (`scripts\start-both.ps1`) and open the RepoIntel dashboard at
   `http://127.0.0.1:8000`. *Say:* "Two services: code intelligence and investigation memory."
2. **Ask RepoIntel a question** about an indexed repo. *Show:* the answer cites files and lines.
   *Say:* "Three retrievers, fused with RRF, reranked, then the model answers only from this evidence."
3. **Stop ICE, send a write**, and show the status `queued_offline` and the line in `ice_outbox.jsonl`.
   **Start ICE, flush**: the outbox empties. *Say:* "Circuit breaker plus durable outbox."
4. **Show an ICE case**: evidence with sources, a hypothesis, the event timeline. *Say:* "Append-only
   events, so every belief is traceable."
5. **Show a discovery result**: fields with their lanes, a mechanism card citing a real paper. *Say:*
   "Thompson sampling times a DPP, pushed away from the home field."
Rehearse on your machine first. Demos fail on stage when they weren't rehearsed (Docker not started,
ports busy). Have screenshots as a backup.

---

## Part 5. Words you might hear and should recognise
- **Latency vs throughput**: time per request vs requests per second.
- **Idempotent**: doing it twice has the same effect as once.
- **Ablation**: remove one part and measure what changes, to prove that part matters.
- **Null test**: run with the mechanism switched off (e.g. exploration share 0) to confirm the baseline.
- **Precision / recall**: of what you returned, how much was right / of what was right, how much you returned.
- **Graceful degradation**: when a part fails, the system works worse, not not-at-all.
- **Single source of truth**: one place owns the data (ICE: `case_engine` writes, nobody else).
- **Goodhart's law**: "when a measure becomes a target, it stops being a good measure". This is why the
  Improvement Lab blocks patches that just edit the tests to pass.

## Check yourself
1. Answer "did AI write this?" out loud in under 40 seconds, ending with a bug story.
2. What is at-least-once delivery, and what makes it safe?
3. Why SQLite for RepoIntel but Postgres for ICE?
4. How would you prove the exploration lane is useful, not just random?
5. Run the demo script once on your laptop this week.
