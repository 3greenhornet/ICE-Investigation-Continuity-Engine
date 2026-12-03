# Lesson 0 — Foundations: the computer ideas everything else is built on

Read this first if any of these feel shaky: "server", "port", "HTTP", "database", "thread", "async",
"JSON", "API", "hash". Everything in lessons 1–8 is built from these pieces. This lesson is long on
purpose: it's meant to still make sense to you years from now, when you've forgotten the details.

---

## 1. Programs, processes, and why two programs need to "talk"

A **program** is a file of instructions (for us, Python files). When you run it, the operating system
(Windows) creates a **process**: the program running, with its own memory. RepoIntel running is one process;
ICE running is another. They **cannot** read each other's memory. That's a safety feature of operating
systems: one crashing program can't corrupt another.

So if RepoIntel wants ICE to store something, it has to **send a message**. Three common ways:
1. **Over the network** (even on the same computer): HTTP requests. RepoIntel → ICE uses this.
2. **Through a shared file**: one writes, the other reads. ICE reads RepoIntel's SQLite file this way
   (read-only, so it can't damage it).
3. **Through standard input/output (stdio)**: one program starts the other and they exchange text through
   its input and output streams, like typing into a terminal. MCP servers talk to Claude Code this way.

Why split into separate programs at all, instead of one big one?
- Each can be **started, stopped, upgraded and crash independently**.
- Each can use **different tools** (ICE needs Postgres; RepoIntel doesn't).
- The boundary forces a **clear agreement** (the API) about what one may ask of the other.
The price: messages can fail, be slow, or arrive twice. Lesson 3 is entirely about handling that.

---

## 2. Networks in five minutes: IP addresses, ports, and `127.0.0.1`

- An **IP address** identifies a computer on a network. `127.0.0.1` is special: it always means
  **"this same computer"** (also called *localhost* or *loopback*). Messages to it never leave your laptop.
- A **port** is a numbered door on a computer. One computer runs many network programs, each listening
  on its own port. Here: RepoIntel listens on **8000**, ICE on **8001**, Postgres on **5432**, the
  local AI model (Ollama) on **11435**. Two programs can't listen on the same port; that's the
  "port already in use" error.
- So `http://127.0.0.1:8001` means "the program on *this computer* behind door *8001*", which is ICE.

A real detail from this project: on Windows, the name `localhost` first tries the newer address
format (IPv6, `::1`). If nothing listens there, the attempt takes 6–8 seconds to fail before falling back.
That's why the project always writes `127.0.0.1` instead of `localhost`. Small details like this can make a
system feel broken.

---

## 3. HTTP: how programs ask each other for things

**HTTP** is the language of the web. A message from client to server is a **request**:
```
POST /api/v1/cases/case_ab12/evidence HTTP/1.1      ← method + path
Content-Type: application/json                       ← headers (metadata)

{"content": "SQL injection in login.py", "source_type": "TOOL"}   ← body (the data)
```
- **Method** says what kind of action:
  - `GET` = read something (should change nothing);
  - `POST` = create or do something;
  - `PUT`/`PATCH` = update;
  - `DELETE` = remove.
- **Path** says what it's about (`/cases/case_ab12/evidence` = the evidence of case ab12).
- The server answers with a **response**: a **status code** plus usually a body.
  - **2xx success**: 200 OK, 201 Created.
  - **4xx your fault**: 400 bad request, 401 not logged in, 403 not allowed, 404 not found,
    422 data in the wrong shape, 429 too many requests.
  - **5xx server's fault**: 500 internal error, 503 unavailable.
  Remember: **4xx = fix your request; 5xx = try again later.** Lesson 3's outbox depends on this.

An **API** (Application Programming Interface) is the set of requests a program accepts: its menu.
A **REST API** is an API built from HTTP methods and paths in this style.

**JSON** is the text format both sides use for data: `{"name": "value", "list": [1, 2], "nested": {...}}`.
It's readable by humans and by every programming language.

**OpenAPI** is a standard JSON document that *describes* an API: every path, method and data shape.
FastAPI generates it automatically from your Python code. Lesson 3's contract test reads ICE's OpenAPI
document to check that RepoIntel only calls paths that really exist.

---

## 4. FastAPI and uvicorn: how our services are built

Both RepoIntel and ICE are written with **FastAPI**, a Python web framework:
```python
from fastapi import FastAPI
app = FastAPI()

@app.get("/api/v1/health")          # "when a GET request arrives at this path..."
def health():
    return {"status": "ok"}         # "...answer with this JSON"
```
The `@app.get(...)` line is a **decorator**: it registers the function as the handler for that path.
FastAPI also checks incoming data against declared types and rejects wrong shapes with a 422.

**uvicorn** is the server program that actually listens on the port and hands requests to FastAPI:
`uvicorn app.main:app --port 8000`. One uvicorn **worker** is one process; `--workers 4` runs four copies.
Copies don't share memory, which is why the project notes that the rate limiter and the outbox are
"per process".

---

## 5. Doing several things at once: threads, async, locks

### Why it matters
A server receives many requests at the same time. If it handled them strictly one by one, one slow request
(like a 10-second AI call) would block everybody.

### Threads
A **thread** is a line of execution inside a process. A process can run several threads that **share
the same memory**. RepoIntel runs its three searches in three threads at the same time
(`ThreadPoolExecutor(max_workers=3)` in Lesson 1). Total waiting = the slowest search, not the sum.

### The danger: two threads changing the same thing
Two threads both doing `count = count + 1` can both read 5 and both write 6, and one increase is lost. This is
a **race condition** (the same shape as Lesson 4's database bug, just in memory).

### Locks
A **lock** (also *mutex*, "mutual exclusion") is a token only one thread can hold. "Take the lock, change
the shared thing, release the lock" means only one thread is inside that section at a time.
```python
with self._lock:          # wait until I hold the lock
    self._count += 1      # only one thread at a time runs this
                          # lock released automatically here
```
Rules of thumb you'll see in the code:
- Hold locks for as **short** a time as possible.
- **Never hold a lock while waiting on the network**. Everyone else would be stuck waiting too.
  (Lesson 3's outbox flush follows this rule.)
- `acquire(blocking=False)` means "take it if free, otherwise tell me immediately instead of waiting".
  That's how the circuit breaker lets exactly one probe through.

### async / await (asynchronous code)
Another way to do many things at once, inside **one** thread. While one request waits for the network or
the database, the program switches to another request instead of sitting idle.
```python
async def get_case(case_id):
    row = await db.fetchrow("SELECT ...", case_id)   # "await" = pause here, let others run, resume later
    return row
```
- Best for **waiting-heavy** work (network, databases): ICE uses async with **asyncpg** for Postgres.
- Threads are simpler for mixing in ordinary blocking code; async scales to thousands of waiting tasks cheaply.
- A real Windows detail from this project: reading the MCP server's input with async pipes crashed on
  Windows (its event loop doesn't support that), so the input is read in a separate thread instead.

---

## 6. Databases: tables, SQL, indexes

A **database** stores data so it can be searched, updated safely, and survives restarts.
A **relational** database stores **tables**: rows and named columns, like a spreadsheet with strict rules.

```
table: evidence
| evidence_id | case_id   | content                     | source_type |
|-------------|-----------|-----------------------------|-------------|
| ev_001      | case_ab12 | SQL injection in login.py   | TOOL        |
```

**SQL** is the language for asking:
```sql
SELECT content FROM evidence WHERE case_id = 'case_ab12';           -- read
INSERT INTO evidence (evidence_id, case_id, content) VALUES (...);  -- add
UPDATE goals SET maturity = 0.6 WHERE goal_id = 'g1';               -- change
```

**Parameterised queries** (very important for security): never glue user text into SQL.
```python
# DANGEROUS: if case_id is  x'; DROP TABLE evidence; --  the table is deleted ("SQL injection")
db.execute(f"SELECT * FROM evidence WHERE case_id = '{case_id}'")
# SAFE: the value is sent separately; the database never treats it as SQL code
await db.fetch("SELECT content FROM evidence WHERE case_id = $1", case_id)
```
ICE always uses `$1, $2` placeholders. That's the "asyncpg `$1`" rule in the project notes.

An **index** in a database is like a book's index: a sorted structure that finds rows without scanning the
whole table. Without one, finding one row among a million means checking a million rows.

**SQLite vs PostgreSQL:**
| | SQLite | PostgreSQL |
|---|---|---|
| What it is | a library; the whole database is one file | a server program you connect to |
| Setup | none | install/run a server (here: in Docker) |
| Many writers at once | limited (one writer at a time) | built for it |
| Extensions | few | many, e.g. **pgvector** for embeddings |
| Used by | RepoIntel's index, the research library | ICE's case state |

**Transactions** (detail in Lesson 4): a group of statements that all succeed or all fail. Classic
example: moving money takes "subtract from A" and "add to B". A crash between them must not lose money, so
both go in one transaction.

**Migrations**: numbered files that change the database structure step by step
(`012_add_goals.sql`, `013_...`). Never edit an old one; add a new one. Then every database can be brought
to the same structure by running the files in order.

**Docker** (where ICE's Postgres runs): a tool that runs software in an isolated, pre-packaged box called
a **container**. `docker start ice-pgvector` starts a box that already contains Postgres with pgvector,
so nothing has to be installed on Windows itself.

---

## 7. Hashes: fingerprints for data

A **hash function** turns any data into a short fixed-size value:
```
sha256("hello")  = 2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824
sha256("hello!") = ce06092fb948d9ffac7d1a376e404b26b7575bcc11ee05a4615fef4fec3a308b
```
Properties that make it useful:
- **Same input → same hash, always.**
- **Tiny change → completely different hash.**
- **Can't reverse it**: you can't get "hello" back from the hash.
- **Collisions** (two inputs with the same hash) are practically impossible for good hashes like SHA-256.

Uses in this project:
- **change detection**: compare hashes instead of whole files (Lesson 2's Merkle tree);
- **duplicate detection**: the research library spots copies of the same PDF by hashing its bytes;
- **turning a name into a number**: ICE hashes a case id into the number its advisory lock needs (Lesson 4).

---

## 8. Files done safely: append, atomic replace, JSONL

- **Append** means adding to the end of a file. It's cheap, and existing content is never rewritten, so a crash can
  at worst damage the last line.
- **Atomic replace**: to change a file safely, write a complete new version under a temporary name, then
  swap it in with one operation (`os.replace`). Readers see the old file or the new file, never half of
  each. On Windows, antivirus or indexers sometimes briefly lock files, so the project retries the swap
  (`case_engine/atomic_file.py`). That's a real fix in this codebase.
- **JSONL** (JSON Lines): one JSON object per line. Easy to append; a corrupt line can be skipped without
  losing the rest. Used for the outbox.

---

## 9. AI pieces in plain words

- **LLM** (large language model): a model trained on huge text that predicts the next words; it can
  answer, summarise and extract. It can also confidently produce false statements (**hallucination**),
  which is why this project makes it answer **from evidence** and **cite sources**.
- **Embedding model**: a smaller model that turns text into a vector (a position on a meaning map). It
  doesn't write text; it only measures meaning. (Lesson 1.)
- **Local vs API model**: local runs on your laptop (free, private, slower); an API model runs on a
  company's servers (paid or rate-limited, faster, smarter). This project uses both: local for embeddings
  and a fallback chat model (Ollama, `qwen2.5:3b`); API models for harder reasoning.
- **Rate limit**: a service allows only N requests per time window, and answers 429 beyond that.
- **Token (LLM sense)**: a piece of a word; models are priced and limited in tokens. (This is a different
  meaning from "token" in Lesson 1's keyword search, and from an "API token", which is a password-like key.)
- **MCP** (Model Context Protocol): a standard way for an AI assistant to call a program's tools. Our three
  services expose tools (search code, read lines, add evidence...) so an assistant like Claude Code can use
  them instead of reading whole files.

---

## 10. Testing words

- **Unit test**: tests one small piece alone, fast, no database or network (ICE: `tests/unit`).
- **Integration test**: tests pieces working together with real infrastructure, e.g. a real Postgres
  (ICE: `tests/integration`, about 2 minutes).
- **pytest**: the Python testing tool; `python -m pytest tests/unit -q` runs all unit tests quietly.
- **Mock / monkeypatch**: replace a real dependency (the AI, the internet) with a fake in a test, so the test
  is fast and deterministic.
- **Benchmark**: a fixed set of tasks with known answers, used to *measure* quality (discovery 3/8,
  router 15/16), as opposed to tests that check *correctness*.
- **Coverage**: the percentage of code lines that tests execute (RepoIntel: 61%).

---

## Check yourself
1. Why can't RepoIntel just read ICE's memory directly?
2. What does `127.0.0.1:8001` point to, and why does this project avoid `localhost`?
3. A request gets 422; another gets 503. Which should be retried later, and why?
4. What problem does a lock solve? What's the one thing you must never do while holding one?
5. Why are parameterised SQL queries safe and string-glued queries dangerous?
6. Name three uses of hashing in this project.
7. Why write to a temporary file and then swap it in?
