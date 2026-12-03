# Lesson 3 — How RepoIntel keeps working when ICE is down

No background assumed. This lesson is your best "distributed systems" story for interviews.

---

## Part 1. The setup

RepoIntel and ICE are two separate programs (two **services**). They talk over the network:
RepoIntel sends ICE messages like "here is a security finding, store it as evidence".
In computing terms, RepoIntel sends an **HTTP request** to an address like
`http://127.0.0.1:8001/api/v1/cases/.../evidence`, and ICE sends back a **response** with a
**status code**:
- **200** = OK;
- **4xx** (400, 404, 422...) = "your request is wrong" (your fault);
- **5xx** (500, 503...) = "something broke on my side" (their fault);
- **429** = "too many requests, slow down".

Sometimes ICE is **not running at all** (stopped, crashed, restarting). Then there's no response; the
connection simply fails. That's a **transport error**.

## Part 2. The three rules we wanted
1. **RepoIntel must never crash or hang because ICE is down.** Indexing a repository shouldn't fail
   just because a side service is off.
2. **Messages must not be lost.** A security finding is important; dropping it silently is unacceptable.
3. **Never lie.** If ICE didn't store it, RepoIntel must not report "stored".

And one practical problem: on Windows, connecting to a program that isn't running can take **6–8
seconds** to fail. If every request waits 8 seconds, everything becomes painfully slow.

All of this lives in one place: `core/bridge/ice_client.py` (class `IceClient`). There's a rule that
nobody writes a second ICE client, so these protections can't be bypassed.

---

## Part 3. Mechanism 1: the circuit breaker

### The analogy
Your house has a circuit breaker. When there's a fault, it **trips** and cuts power, so you don't keep
pushing electricity into a broken circuit. Later you flip it back on to test it.

In software: when ICE fails, stop calling it for a while, then test carefully.

### The three states (memorise these; it's a classic question)
1. **Closed** (normal; like a closed electrical circuit, current flows): every request goes to ICE.
2. **Open** (tripped): after a failure, for a cooldown period (`ICE_BREAKER_COOLDOWN` seconds), requests
   **don't even try**. They return "ICE unreachable" instantly. That's about **5 milliseconds instead
   of 8 seconds**.
3. **Half-open** (testing): after the cooldown, **exactly one** request is allowed through as a
   **probe**.
   - Probe succeeds → back to Closed; ICE is healthy again.
   - Probe fails → back to Open for another cooldown.

### Why only ONE probe?
If 50 requests are waiting and all of them rush in the moment the cooldown ends, a service that's just
waking up gets flooded and falls over again. This is called the **thundering herd** problem. So only one
request tests the water; the rest still get the quick "unreachable" answer.

### How "only one" is enforced
With a **lock**: a token only one thread can hold at a time. The code *tries* to grab it without
waiting (`acquire(blocking=False)`). Whoever gets it is the probe; everyone else sees it's taken and
backs off immediately. The functions: `_admit()` decides, `_trip()` opens the breaker, `_end_probe()`
closes or re-opens it. The probe is also given a short time limit (`ICE_CONNECT_TIMEOUT`, 1 second).

---

## Part 4. Mechanism 2: the outbox (don't lose messages)

### The analogy
You want to post a letter but the post office is closed. You don't throw the letter away, and you don't
tell your friend "sent!". You put it in your **outbox tray** and post it when the office opens.

### How it works
- When a message to ICE fails because ICE is unreachable, overloaded (5xx) or rate-limited (429), it's written
  to a file, `ice_outbox.jsonl`, and RepoIntel reports the honest status **`queued_offline`**.
- **JSONL** means "one JSON object per line". Why this format?
  - Adding a message = appending one line (fast and simple).
  - If the computer crashes mid-write, at worst the last line is damaged; the reader skips a broken line
    instead of losing the whole file.
- When ICE is back, **flush** (`drain()`) sends the queued messages in order.

### The careful details (these impress interviewers)
1. **4xx is never queued.** "Your request is wrong" will be wrong forever, so retrying is pointless.
   It's reported as `rejected`. Only failures that might succeed later are queued.
2. **The outbox has a size limit** (`ICE_OUTBOX_MAX`). When full, the oldest messages are dropped,
   **with a warning in the log**, never silently. A queue without a limit can eventually fill the disk.
3. **Safe rewriting.** To remove sent messages, the code writes a new file under a temporary name, then
   swaps it in with one atomic step (`os.replace`). Someone reading the file sees either the old version
   or the new one, never a half-written mix.
4. **Flushing stops at the first failure.** If ICE dies again halfway, stop instead of hammering it.
5. **Messages arriving during a flush survive.** The flush takes a snapshot, sends those messages, then
   **re-reads** the file and removes only the ones it actually sent. Anything appended meanwhile stays.
6. **No lock is held while waiting on the network.** Holding a lock during a slow network call would
   freeze every other part of RepoIntel that needs the outbox.

### An honest limitation (say it yourself)
The lock only protects within one running program. If RepoIntel runs as several copies (worker
processes), only one copy should flush a given outbox file. This is documented.

---

## Part 5. Mechanism 3: catching broken connections before they happen (contract test)

If ICE renames a URL, RepoIntel's calls silently break. So there's a test,
`test_every_client_call_exists_in_ice_openapi`, that starts ICE's code, asks it for its list of URLs
(FastAPI generates this automatically; it's called the **OpenAPI** description), and checks that every
URL RepoIntel calls really exists. If someone breaks the agreement, the test fails before anything runs.
This is called a **contract test**: the two services have an agreement, and the test checks it.

---

## Part 6. Did it work? (your measured numbers)
- 2,000 mixed requests between the services, 40 at a time: **0 errors**; half answered within 258 ms
  (that's "p50") and 95% within 896 ms ("p95").
- With ICE switched off: **1,000 out of 1,000** writes safely queued; each call answered in about 5 ms once
  the breaker was open.

"p50/p95" means: sort all response times; p95 is the time that 95% of requests beat. Interviewers like
p95 because averages hide slow outliers.

---

## The whole flow in one picture

```
RepoIntel wants to send X to ICE
        │
   breaker open? ──yes──► "unreachable" in ~5 ms ──► if X is a write: put X in outbox
        │ no (or this is the one probe)
        ▼
   send to ICE ──► transport error ──► trip breaker, outbox X ("queued_offline")
        │      ──► 5xx / 429 ───────► outbox X ("queued_offline")
        │      ──► 4xx ─────────────► "rejected" (not queued; the request itself is wrong)
        │      ──► 2xx ─────────────► done
   later: ICE healthy ──► flush outbox in order, stop at first failure
```

## Say it in an interview

> "RepoIntel calls ICE through a single client with a circuit breaker and a durable outbox. After a
> failure the breaker opens and calls fail fast in about 5 ms instead of hanging; after a cooldown it lets
> exactly one probe through so a recovering service isn't flooded. Writes that fail for retryable reasons
> go to an append-only JSONL outbox and are reported honestly as queued, not done. Client errors are never
> queued. The outbox is bounded, rewritten atomically, and flushed in order. A contract test checks every
> endpoint the client calls against ICE's OpenAPI spec. With ICE down, 1,000 of 1,000 writes were queued."

## Check yourself
1. Name the three breaker states and what happens in each.
2. What is the thundering herd problem, and how does the half-open state avoid it?
3. Why is a 404 not put in the outbox, but a 503 is?
4. Why write to a temporary file and then swap it in?
5. What does p95 mean?


---
---

# Going deeper: the real code, line by line

All of this is in `repointel-ai-2/backend/app/core/bridge/ice_client.py`. Open it next to this page.

## D1. How the breaker stores its state: one number
The breaker doesn't store a word like "open" or "closed". It stores **one timestamp**,
`self._breaker_open_until`:
- `0.0` → **closed** (no failure has happened, or we recovered);
- a time in the **future** → **open** until then;
- a time in the **past** (but not 0) → the cooldown is over → **half-open**.

The clock used is `time.monotonic()`: a clock that only ever moves forward and isn't affected if someone
changes the computer's time. Always use a monotonic clock for measuring durations. A wall clock can
jump backwards (daylight saving, time sync), and then a cooldown could last hours or end instantly.

```python
def breaker_open(self) -> bool:
    return time.monotonic() < self._breaker_open_until
```

## D2. `_admit()`: deciding who may go through
```python
def _admit(self) -> Tuple[bool, bool]:          # returns (admitted?, is_this_the_probe?)
    until = self._breaker_open_until
    if until == 0.0:
        return True, False                      # CLOSED: everyone goes, nobody is a probe
    if time.monotonic() < until:
        return False, False                     # OPEN: refuse instantly
    if self._probe_lock.acquire(blocking=False):
        return True, True                       # HALF-OPEN and I grabbed the probe lock: I'm the probe
    return False, False                         # HALF-OPEN but someone else is probing: refuse
```
Notice:
- `acquire(blocking=False)` never waits. Of many simultaneous callers, **exactly one** gets the lock, and
  the rest are refused at once. That's the anti-thundering-herd guarantee, in one line.
- `until` is read once into a local variable, so the function makes its decision from one consistent value
  even if another thread changes the field meanwhile.

## D3. `_trip()` and `_end_probe()`: changing state
```python
def _trip(self, exc):
    self._breaker_open_until = time.monotonic() + self.breaker_cooldown   # OPEN for cooldown seconds

def _end_probe(self, is_probe, reachable):
    if not is_probe:
        return                                  # ordinary requests don't touch the probe lock
    if reachable:
        self._breaker_open_until = 0.0          # probe got an answer → CLOSED
    self._probe_lock.release()                  # free the lock either way
```
If the probe fails, `_trip()` has already pushed `_breaker_open_until` into the future again → **OPEN**.

## D4. `_arequest()`: one request, all outcomes
```python
async def _arequest(self, method, path, *, params=None, json_body=None):
    admitted, probe = self._admit()
    if not admitted:
        return None, None                       # None status = "ICE unreachable" (breaker open)
    try:
        resp = await self._get_async_client().request(method, f"/api/v1{path}", ...)
    except httpx.TransportError as exc:         # connection refused, timeout, DNS failure...
        self._trip(exc)                         # → OPEN
        self._end_probe(probe, False)
        return None, None
    except Exception as exc:                    # anything else: log, never raise into the caller
        self._end_probe(probe, False)
        return None, None
    self._end_probe(probe, True)                # we got SOME HTTP answer → ICE is reachable
    return resp.status_code, self._decode(resp)
```
Three design decisions to explain:
1. **Return values instead of exceptions.** The result is `(status, body)`, and `status None` means
   unreachable. Callers check a value instead of needing try/except everywhere. This is how the rule
   "the bridge never raises into a pipeline" is enforced.
2. **Any HTTP answer, even a 500, counts as reachable.** A 500 means ICE is running but had a problem. The
   breaker is about "is anybody home?", not "did it work?".
3. **Only transport errors trip the breaker**, because only they mean "nobody home". A 4xx must never open
   it: one bad request shouldn't cut off every good one.

**Timeouts.** The HTTP client has a short **connect** timeout (`ICE_CONNECT_TIMEOUT`, 1 s: how long to
wait for the door to open) and a longer total timeout (how long to wait for the answer). Separating
them means a dead ICE is detected in 1 s, while a slow but working ICE (for example during an AI call) is
still given time.

## D5. The outbox, method by method
**`append(kind, payload)`**
```python
item = {"id": f"obx_{uuid4().hex[:12]}", "kind": kind, "payload": payload, "queued_at": time.time()}
with self._lock:
    open(path, "a").write(json.dumps(item) + "\n")   # "a" = append mode
    self._count += 1
    if self._count > self.max_items:                 # bounded queue
        items = self._read()
        dropped = len(items) - self.max_items
        logger.warning("ICE outbox over %d items; dropping %d oldest", self.max_items, dropped)
        self._write(items[dropped:])                 # keep the newest
```
- Every item gets a **unique id** (`uuid4`: a random 128-bit id, effectively never repeated). The flush
  uses ids to know exactly which items it sent.
- `_count` is a cached line count, so status checks don't have to re-read the file every time (`approx_size`).

**`_write(items)`: atomic replace**
```python
tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")   # unique temp name per process+thread
tmp.write_text("".join(json.dumps(i) + "\n" for i in items))
os.replace(tmp, path)                                                    # one atomic swap
```
The temp name includes the process id and thread id, so two writers never write the same temp file.

**`drain(sender, limit)`: the flush**
```python
with self._lock:
    snapshot = self._read()[:limit]          # 1. copy what's queued now (lock held briefly)
done = set()
for item in snapshot:                        # 2. send WITHOUT holding the lock
    outcome = sender(item)                   #    sender returns "sent" | "drop" | "retry"
    if outcome in ("sent", "drop"):
        done.add(item["id"])
    else:
        break                                #    ICE went away again: stop
with self._lock:
    remaining = [i for i in self._read() if i["id"] not in done]   # 3. RE-READ, remove only what we finished
    self._write(remaining)
```
Walk through a timeline to show you understand step 3:
```
t1 flush takes snapshot [A, B]
t2 flush sends A (sent), B (sent)
t3 meanwhile another request appends C          → file is now [A, B, C]
t4 flush re-reads [A, B, C], removes {A, B}     → [C]  ✔ C survives
```
If step 3 had written back "the snapshot minus done" instead of re-reading, C would be erased.

What "drop" means: during replay, ICE answered 4xx, so the item can never succeed. It's removed instead of
blocking the queue forever. (A permanently failing message at the head of a queue is called a **poison
message**. Real queue systems move such messages to a "dead-letter queue" for a human to inspect. A
possible improvement here.)

## D6. Ordering and delivery guarantees (precise vocabulary)
- **FIFO**: the outbox replays in the order items were queued. Ordering matters when a later
  write depends on an earlier one.
- **At-least-once**: an item is removed only after a success response. If ICE stored it but the response was
  lost, it will be sent again → a possible duplicate. ICE's near-duplicate evidence clusters (Lesson 5)
  soften this; a full fix is an **idempotency key**: ICE remembers recent item ids and ignores repeats.
- **Bounded**: at most `ICE_OUTBOX_MAX` items; beyond that the oldest are dropped, with a warning. That's a
  deliberate choice to protect the disk, at the cost of losing very old messages in a very long outage.

## D7. The patterns' names and origins (for context)
- **Circuit breaker**: popularised by Michael Nygard's book *Release It!* (2007) and Netflix's Hystrix
  library; today in tools like resilience4j and service meshes.
- **Transactional outbox / store-and-forward**: a standard microservices pattern: write the message
  durably first, deliver it later. Email servers have worked this way for decades.
- **Retry with exponential backoff**: wait 1 s, then 2 s, 4 s, 8 s... between retries, often with random
  "jitter" so many clients don't retry in sync. The breaker's cooldown is a simpler cousin.
- **Bulkhead** (related pattern, not implemented here): isolate resources so one failing dependency can't
  use up all threads. Named after a ship's watertight compartments.

## D8. How you'd test all this (and what exists)
- Unit tests in `repointel-ai-2/backend/tests/unit/test_ice_bridge_contract.py` use a **fake ICE** (a
  stand-in object that can be told to be down, return 500, or return 404). Each one checks one promise:
  - `test_breaker_limits_attempts_when_ice_is_down`
  - `test_half_open_breaker_sends_a_single_probe`
  - `test_5xx_is_retryable_4xx_is_dropped`
  - `test_flush_stops_at_first_transport_failure`
  - `test_outbox_bound_drops_oldest`
  - `test_outbox_concurrent_appends_are_not_lost`
  - `test_appends_during_flush_survive` (the timeline in D5)
  - `test_explicit_unknown_case_is_rejected_not_queued`
  Read their names out loud: together they are the specification of the client.
- The integration smoke script (`scripts/integration_smoke.py`) runs against both live services, including
  a stress run (`--requests`, `--concurrency`).
- The measured outcome: with ICE down, 1000/1000 writes queued, about 5 ms per call once the breaker was open.
