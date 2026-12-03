# Lesson 4 — How ICE remembers an investigation (and the bug that broke it)

No background assumed.

---

## Part 1. The problem ICE solves

You use an AI assistant to investigate something hard, like "why does my chatbot keep repeating itself?",
over several weeks. Every new chat starts **from zero**: the assistant has forgotten what you tried, what
you found, what you ruled out and why. You end up re-explaining everything.

A human detective doesn't work like that. They keep a **case file**: the evidence, the suspects
(hypotheses), what contradicts what, open questions, decisions made and why.

**ICE is that case file, kept by a program**, so any AI (or you) can continue an investigation exactly
where it stopped. The name means *Investigation Continuity Engine*: it keeps the investigation going over time.

What's inside a case (plain meanings):
- **Evidence**: raw material: a document, a web page, a tool's output (e.g. a RepoIntel security finding).
- **Claim**: one statement taken from evidence ("the bot reuses the last 3 topics").
- **Hypothesis**: a possible explanation ("topic selection has no diversity mechanism"), supported or
  contradicted by claims.
- **Contradiction**: two claims that can't both be true.
- **Gap**: something we don't know yet that matters.
- **Goal**: what we're trying to achieve, with success criteria.
- **Decision**: what we chose, and why.

---

## Part 2. Where it's stored: PostgreSQL

ICE stores cases in **PostgreSQL** ("Postgres"), a full database server, more powerful than SQLite. Why?
- Several programs write at the same time (the API, background jobs, RepoIntel), and Postgres handles
  that safely.
- **Transactions**: a group of changes that happen **all together or not at all**. If you record a new
  hypothesis *and* its supporting link, you never end up with half of it saved.
- **pgvector**: an add-on that stores embeddings (the "positions on a meaning map" from Lesson 1) and
  finds similar ones. ICE uses this to spot similar evidence (Lesson 5).

---

## Part 3. The big design idea: the diary (event log)

### The analogy
A bank doesn't just store your balance. It stores **every transaction**, and the balance follows from
them. If someone asks "why is my balance this?", the bank shows the list.

ICE does the same. Besides the current state, every change is written as an **event** in a table called
`case_events`: "evidence added", "hypothesis created", "hypothesis superseded", "decision made"...
- Events are **never edited or deleted** (*immutable*, *append-only*).
- Hypotheses are never deleted either; a newer version **supersedes** the old one, and the old one stays.

So you can always answer: **"Why did the system believe this on Tuesday?"** Just read the diary up to
Tuesday. This design is called **event sourcing**.

### Discipline: only one door writes the diary
The code is split into layers (called "planes"):
```
 top:    API routes, command line, web UI, MCP tools  → may only ASK the layer below
 middle: case_engine/                                 → the ONLY code allowed to change data
 bottom: Postgres                                     → the data
```
Every change goes through `case_engine`, and every change writes **exactly one** event through one
function, `_emit_event`. Only event types from an approved list (`EVENT_TYPES`) are allowed.
Why so strict? If ten places could write data, one of them would eventually forget to log the event, and
then the diary lies. One door means the rule can't be skipped.

---

## Part 4. The bug: two writers, same number

### Event numbers
Each event in a case gets a number in order: 1, 2, 3, ... (`event_seq`). The database has a rule:
**no two events in the same case may have the same number.**

How the next number was chosen: "find the biggest number so far, add 1"
(in SQL: `MAX(event_seq) + 1`).

### What went wrong (draw this on paper; interviewers love it)
Two background jobs wrote to the **same case at the same moment**:

```
time   Writer A                         Writer B
 1     reads biggest number → 41
 2                                      reads biggest number → 41
 3     saves event #42  ✔
 4                                      saves event #42  ✘ ERROR: number already used
```
Both read before either wrote, so both picked 42. This is called a **race condition**: the result depends
on who wins a race in timing. This kind specifically is a **read-then-write race**.

Why didn't the database prevent it? By default Postgres lets transactions read committed data at any time
(the default "isolation level", called READ COMMITTED). Reading the max doesn't block anyone else from
reading the same max.

### The fix: take a ticket before reading
Before reading the biggest number, a writer takes a **lock** for *that case*: like a "one person at a time"
key for that case's diary. Writer B has to wait until A has finished and saved #42; then B reads 42 and
saves #43.

The specific tool is a Postgres **advisory lock**:
```sql
SELECT pg_advisory_xact_lock(hashtextextended(case_id, 0))
```
In plain words:
- `hashtextextended(case_id, 0)` turns the case's name into a number (a lock needs a number);
- **advisory** = the lock isn't on any table row; it's a lock on that number, which the program agrees to
  respect;
- **xact** = "transaction": it releases automatically when the transaction finishes, so nobody can forget
  to unlock;
- different cases have different numbers, so **writers on different cases never wait for each other**.
  Only same-case writers queue up.

### Proof it works
A test fires **25 events at the same time** at one case and checks they're numbered exactly 1 to 25
(`tests/integration/test_event_seq_concurrency.py`).

### Other fixes you could mention (shows you thought about it)
- A database **sequence** (auto-number): fast, but shared across all cases and can leave gaps; we wanted
  per-case numbers without gaps.
- Lock the case's row (`SELECT ... FOR UPDATE`): also works; locks a real row.
- The strictest isolation level (SERIALIZABLE) and retry on conflict: works, but needs retry logic everywhere.

---

## Say it in an interview

> "ICE keeps an investigation's state in Postgres with an append-only event log, like a bank ledger, so
> any conclusion can be traced back to when and why it was made. Only one layer may write, and every write
> records exactly one event. We hit a race: two concurrent writers both computed MAX plus one for the same
> case's event number and collided on a unique constraint. I fixed it with a transaction-scoped Postgres
> advisory lock keyed by a hash of the case id, which serialises writers per case without blocking other
> cases. A test fires 25 concurrent events and checks they get 1 to 25."

## Check yourself
1. What's the difference between evidence, a claim and a hypothesis?
2. Why keep a log of events instead of just the current state?
3. Draw the two-writer timeline that causes the bug.
4. What do "advisory" and "xact" mean in `pg_advisory_xact_lock`?
5. Why doesn't the fix slow down work on *different* cases?


---
---

# Going deeper

## D1. The real `_emit_event`, line by line (`ICE-improved/ice/case_engine/__init__.py`)
```python
async def _insert_on(connection):
    # 1. take the per-case lock (released automatically at commit/rollback)
    await connection.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", case_id)
    # 2. now it's safe to compute the next number
    next_seq = await connection.fetchval(
        "SELECT COALESCE(MAX(event_seq), 0) + 1 FROM case_events WHERE case_id = $1", case_id)
    # 3. insert the event
    await connection.execute("""
        INSERT INTO case_events (event_id, case_id, event_type, event_seq,
                                 conversation_turn, wall_clock_time, payload)
        VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb)""",
        str(uuid.uuid4()), case_id, event_type, next_seq, conversation_turn,
        datetime.now(timezone.utc), json.dumps(payload, default=str))
```
Explain each piece:
- `COALESCE(MAX(event_seq), 0) + 1`: `MAX` of an empty case is `NULL` (no value); `COALESCE(x, 0)`
  means "x, or 0 if x is NULL". So the first event gets number 1.
- `$1 ... $7` are **parameters** (Lesson 0: they prevent SQL injection).
- `$7::jsonb`: the payload is stored as **jsonb**, Postgres's binary JSON type. The `::jsonb` is an
  explicit **cast** ("treat this text as JSON"), which the project requires for asyncpg.
- `uuid.uuid4()`: every event also gets a random unique id, besides its sequence number.
- `datetime.now(timezone.utc)`: always **UTC with a timezone attached**. Times without a timezone are
  ambiguous ("10:00 where?") and cause bugs when servers or users are in different zones. That's a
  project-wide rule.

**Two calling modes** (an important design point):
- `conn` given → the event is inserted **inside the caller's transaction**. If the caller's change
  (e.g. creating a hypothesis) fails and rolls back, the event rolls back too, and vice versa. The change
  and its diary entry are **atomic**: you can never get one without the other.
- no `conn` → the function opens its own transaction from the connection **pool** (a set of
  already-open database connections that requests borrow and return, because opening a connection is slow).

**Correction to the lesson above:** an event type that isn't in `EVENT_TYPES` logs a **warning** rather
than being refused. The allow-list is enforced by review and convention ("silent event types are
forbidden"), not by a hard error. Say it precisely if asked.

## D2. Transactions in depth: ACID
The four promises a transaction makes, remembered as **ACID**:
- **Atomicity**: all or nothing. (The hypothesis and its event are both saved, or neither.)
- **Consistency**: rules (constraints like "event_seq unique per case") are never left broken.
- **Isolation**: concurrent transactions don't see each other's half-finished work.
- **Durability**: once committed, it survives a crash (Postgres writes a log to disk before confirming).

In asyncpg the pattern looks like:
```python
async with pool.acquire() as conn:       # borrow a connection
    async with conn.transaction():       # BEGIN
        await conn.execute("INSERT INTO hypotheses ...")
        await _emit_event(..., conn=conn)
                                         # COMMIT at the end of the block, ROLLBACK if an exception escapes
```

## D3. Isolation levels: why the race was possible
Isolation isn't all-or-nothing; databases offer **levels**, trading safety for speed:
| Level | What it prevents | Postgres default? |
|---|---|---|
| READ UNCOMMITTED | (Postgres treats it as READ COMMITTED) | |
| **READ COMMITTED** | seeing other transactions' **uncommitted** changes ("dirty reads") | **yes** |
| REPEATABLE READ | the same query giving different answers within one transaction | |
| SERIALIZABLE | any result that couldn't happen if transactions ran one at a time | |

Under READ COMMITTED, writers A and B can both read `MAX = 41` (both see only committed data, which is
41) and both try 42. The lower level allowed it. The fix chose a **targeted lock** instead of raising
the whole system to SERIALIZABLE, which would make Postgres abort one of them, so every caller would need
retry code.

The names of the classic anomalies, in case they come up:
- **dirty read**: seeing uncommitted data;
- **non-repeatable read**: re-reading a row and getting a different value;
- **phantom read**: re-running a query and getting new rows;
- **lost update / write skew**: two transactions each act on a stale read. Our bug belongs in this family.

## D4. Why the lock key is a hash
`pg_advisory_xact_lock` needs a **number** (a 64-bit integer). Case ids are text (`case_a97807251d52`).
`hashtextextended(case_id, 0)` is Postgres's built-in hash of text to a 64-bit number (`0` is the seed).
Two different cases could in theory hash to the same number. Then they'd just wait for each other briefly:
**slower, never wrong**. A safe failure mode.

## D5. Event sourcing: what's real here and what's not
Strict event sourcing rebuilds *all* state by replaying events. ICE is a **hybrid**: it keeps normal
tables for current state (fast queries) **and** an append-only event log written in the same
transaction (audit, timeline, replay/export). Be precise in interviews: "an event log alongside current-state
tables, kept consistent by writing both in one transaction". That's more honest than claiming full event
sourcing, and it's a common practical design.

Related vocabulary:
- **Audit log**: the record of who/what changed what and when. The event log serves as one.
- **CQRS** (Command Query Responsibility Segregation): separating the write model from the read model.
  ICE's planes (only `case_engine` writes; projections only read) are in that spirit.
- **Versioning instead of deleting**: a hypothesis is *superseded* by a new version that points to the old one,
  like Git commits pointing to their parents.

## D6. Mapping rows explicitly (`_row_to_*`)
Every function that turns a database row into a Python object names each column:
```python
def _row_to_evidence(row):
    return Evidence(evidence_id=row["evidence_id"], case_id=row["case_id"], content=row["content"], ...)
```
never `Evidence(**row)` and never `SELECT *`. Why? If someone adds or renames a column, explicit mapping
fails **loudly** at the exact line, instead of silently passing wrong or extra data along. That's
"defence against **schema drift**" (the database structure and the code slowly disagreeing).

## D7. Migrations in practice
`db/migrations/` holds numbered SQL files. `scripts/apply_ice_migrations.py` applies the ones a database
hasn't had yet, in order, and is **idempotent**: running it twice does nothing the second time. Rules:
never edit a shipped migration (other databases already ran the old version); add a new numbered file instead.
