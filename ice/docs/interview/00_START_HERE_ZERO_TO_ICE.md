# Start Here: ICE From Zero (No Developer Experience Assumed)

**Read this document before the technical playbook.**  
You do not need to know Python, databases, APIs, Git, or software architecture before starting.

This is a learning guide for the person who initiated and directed an AI-assisted build of ICE. It is deliberately written in small lessons. Do not try to learn the entire repository in one sitting.

## 1. What is your role in this project?

Based on the project owner's description, the intended story is:

- You identified a problem and a product direction.
- You described what you wanted the project to do.
- You directed Claude and other AI tools/agents to implement features, connect components, investigate issues and revise the code.
- You made or guided product and design decisions.
- You now need to understand the important parts, inspect the actual implementation, reproduce a convincing demonstration and explain the decisions honestly.

That is a real form of AI-assisted project direction. It is not the same as personally writing every line of code.

### How to describe it honestly

Use language that matches what you actually did:

- “I initiated the project and defined the outcome I wanted.”
- “I directed AI coding agents to implement the components and connect the workflows.”
- “I evaluated the design choices and asked for changes where the result did not meet the intended behaviour.”
- “I am now validating the important flows and learning the implementation details so I can explain the trade-offs.”

Do not claim you personally wrote a module, fixed a bug, ran a test or deployed a service unless you did. When a code change was made by an AI agent, you can say that you directed the change if that is accurate, then explain the requirement, the proposed solution, your review and the evidence that it worked.

**Your interview goal:** show that you understand the problem, can explain the system's behaviour, can defend the choices you directed, and can recognise limitations. You are not expected to recite the whole codebase.

## 2. What is ICE, in ordinary language?

Imagine a team is trying to solve a problem at work. They collect emails, reports, measurements and comments. They have a few possible explanations. Some clues agree; some seem to disagree. They need to decide what to check next.

If they use an ordinary chat assistant, the discussion may be helpful, but the team still needs a reliable way to keep the evidence, possibilities, open questions and decisions together.

**ICE (Investigation Continuity Engine) is designed to keep that investigation organised over time.**

It helps organise:
1. The information collected.
2. Individual statements found in that information.
3. Possible explanations.
4. Clues that support or challenge those explanations.
5. Questions that still need answers.
6. Suggested next steps.
7. A history of important changes and decisions.

The simple pitch is:

> “I wanted an investigation to keep its memory and working state, rather than relying only on a conversation. I directed the build of ICE around persistent evidence, competing explanations, next steps and a traceable history.”

## 3. First example: an online shopping website becomes slow

This is the example already included in the repository's demo data. It is a **synthetic training scenario**, not a claim about a real customer incident.

Imagine you run an online shop. A customer chooses a phone, adds it to the basket and clicks Pay Now. Normally the page responds quickly. Suddenly, customers wait much longer.

The engineering team needs to investigate.

The sample case contains these clues:
- The checkout service was responding more slowly after a software/configuration release called v42.
- A setting limiting simultaneous database connections was reduced from 100 to 20.
- The team also changed a cache setting.
- An engineer reported that the database connection pool became full and requests had to wait.
- The case includes performance measurements, a duplicate report, alternative explanations and an unanswered question.

The intended answer key in the synthetic fixture says the main cause is connection-pool exhaustion after the limit was reduced. However, the benchmark report also records a run where ICE ranked the cache explanation first. So the demo should show how ICE structures and investigates the case, not promise that it always identifies the right explanation.

## 4. Three words from the demo, explained without jargon

### 4.1 Latency = waiting time

Latency simply means how long something takes to respond.

Example: You tap “Pay Now.” If the page takes a quarter of a second to respond, the waiting time is short. If it takes nearly a full second, it is slower.

The demo says:
- Before the problem: 240 milliseconds.
- During the problem: 890 milliseconds.

A millisecond is one-thousandth of a second. So 240 ms is 0.24 seconds, and 890 ms is 0.89 seconds.

The performance got worse. That is called a **latency regression**.

You can say:

> “Latency is the time between a request and its response. In the sample incident, checkout response time rose from about 240 milliseconds to 890 milliseconds.”

### 4.2 Connection pool = available service counters

Imagine a restaurant with 20 service counters. Each counter can serve one customer at a time. If 100 customers arrive together, some can be served while others wait.

A website also needs to talk to its database. The database stores information such as orders, customers and products. A **database connection** is one communication channel between the application and that database.

A **connection pool** is a collection of reusable database connections. The application takes an available connection, uses it to ask the database something, then releases it so another request can use it.

In the synthetic ICE incident, the configured maximum number of connections changed from 100 to 20. That means the application could have fewer simultaneous database conversations. If many requests arrive, some may wait for a connection.

You can say:

> “A connection pool is a set of reusable channels to the database. The sample incident reduced its configured maximum from 100 to 20, so requests could queue while waiting for a free connection.”

Do not say the website had exactly 100 or 20 customers. These values refer to a configured connection limit, not the number of users.

### 4.3 Cache = keeping a copy handy

Imagine a shop worker who gets asked for the price of the same product repeatedly. Instead of checking the stockroom every time, they keep a note with the current price near the counter.

That note is like a **cache**: a temporary copy of information that can be retrieved quickly instead of fetching it again from the original place.

Websites use caches to avoid repeatedly retrieving the same information. A cache can make responses faster and reduce work for the database.

The demo also changes the cache's **TTL**, which means “time to live”—how long a saved copy may be reused before it should be refreshed.

- 300 seconds = 5 minutes.
- 60 seconds = 1 minute.

A shorter TTL means the saved copy is refreshed more often. Depending on the system, that can cause more requests to the database.

You can say:

> “A cache keeps frequently used information handy. TTL is how long that copy is considered fresh. The sample changed the TTL from five minutes to one minute, which is another change worth checking because more frequent refreshes can increase database work.”

Do not assume the cache change was the root cause. It is one possible explanation in the case.

## 5. What ICE is doing with this example

ICE is not the shop, database or payment system. It is the investigation organiser.

Think of a detective's case folder:

| Detective's folder | ICE concept | Plain meaning |
|---|---|---|
| Documents, photos and measurements | Evidence | The information collected |
| Individual statements written on cards | Claims | Specific things the evidence says |
| Possible explanations | Hypotheses | Theories about what caused the problem |
| Two statements that may disagree | Contradictions | Potential conflicts to check |
| Questions still unanswered | Information gaps | What we still need to find out |
| Suggested investigation tasks | Actions | What to check next |
| Case diary | Event history | What changed and when |

For example:

- Evidence: deployment notes say the connection maximum changed from 100 to 20.
- Claim: “The connection limit was reduced in v42.”
- Hypothesis: “The smaller connection pool caused the slow checkout.”
- Another hypothesis: “The cache change caused the slow checkout.”
- Information gap: “What was pool utilisation before and after the deployment?”
- Possible action: “Retrieve the connection-pool metrics.”

That is the basic ICE story. We will study each concept separately later. You do not need to understand the implementation yet.

## 6. How we will learn: one small lesson at a time

Follow this order. Do not skip ahead just because the repository has many folders.

| Lesson | Topic | What you should be able to explain afterwards |
|---|---|---|
| 1 | The shopping incident: latency, connection pool, cache | What went wrong in the example |
| 2 | What a website, application, server and database are | Where software runs and where information is kept |
| 3 | What Python, a library, an API and HTTP mean | How separate pieces of software communicate |
| 4 | What ICE is: a case, evidence, claim and hypothesis | The key product concepts |
| 5 | What an LLM and an AI agent do in this project | Where Claude/other models help and what ordinary code does |
| 6 | How ICE's main workflow works | What happens after evidence is added |
| 7 | What the database remembers and why | Persistence, events and replay |
| 8 | How ICE chooses a next action | Ranking, confidence and human approval |
| 9 | How to run and demonstrate the project | Reproduce the synthetic incident |
| 10 | How to explain your role and answer interview questions | A truthful and confident project story |

Each lesson should contain:
- A plain-language explanation.
- One everyday analogy.
- A concrete example from ICE.
- A short explanation of what the code does, only after the concept makes sense.
- A few likely interview questions.
- A quick check that you understood it.

Do not try to learn all ten lessons in one session.

## 7. How to use the other ICE study document

The technical playbook is a reference, not a beginner textbook:

[ICE One-Week Interview & Live-Demo Playbook](ICE_ONE_WEEK_INTERVIEW_PLAYBOOK.md)

Do not start by reading all its file names, formulas and API details. Use it only after the corresponding beginner lesson makes sense.

For example, learn what a database connection pool is in this document first. Only then open `ice/db/connection.py` to see how ICE creates and reuses one.

## 8. Your first self-check

Try to answer these in your own words. It is fine to be unsure.

1. In the shopping example, what does latency mean?
2. Why might reducing the database connection limit make requests wait?
3. Why does a website keep a cache?
4. Is the cache change automatically proven to be the root cause?
5. What is ICE supposed to organise while the team investigates?

The point is understanding, not memorising the exact sentences in this guide.

---

**The rule for this preparation:** explain the real-world problem first, the idea second, and the code third. Never begin with a technical term that has not been explained.
