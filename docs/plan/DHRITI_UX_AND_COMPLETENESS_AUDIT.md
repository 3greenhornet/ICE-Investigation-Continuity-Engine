# Dhriti (`dhriti-repo` v0.7.0) — UI/UX, Feature-Completeness & QoL Audit

> **Status:** Read-only external audit (no edits made to `dhriti-repo`). Ready for step-by-step implementation when you open `dhriti-repo`.
>
> **Audit Telemetry (RepoIntel + ICE):**
> - **RepoIntel `repo_id`:** `16bcd562-76d0-56d5-88f5-0c3a348842d4` (`265` code files, `1225` functions, `134` classes, `1967` call edges, Health Score `0.0` / Grade `D`, `1116` static findings: `4` critical, `201` major, `911` minor, **`list_gaps`: `0`**).
> - **ICE Case:** `case_842deb1aa91d` (`RepoIntel: dhriti-repo`, status `open`), 4 Goals (`goal_da74df580d0b`, `goal_58df80848d4e`, `goal_3329ebf20b10`, `goal_2b01257f223f`), 4 Ingested Evidence Records (`ev_2dc6acfa68a3`, `ev_ecac7b09b591`, `ev_4d3d130ed4b2`, `ev_97fafcf62890`).

---

## Executive Summary: Why Dhriti Feels "Unusable Despite Having the Code"

Your intuition from real usage is **100% confirmed in source code**. `dhriti-repo` has substantial backend engineering (`bridge.py`, `bridge_additions.py`, `vidura*.py`, `oa_simulator.py`, `capability.py`, `project_defense.py`, `topic_gate.py`, `life_mirror.py`), yet the dashboard feels broken, cramped, and forgetful in daily use for five structural reasons:

1. **Silent State Wipeouts Every 15 Seconds:** `setInterval(syncDashboardTruth, 15000)` (`dashboard/app.js:4320`) overwrites frontend arrays from `GET /targets` (`app.js:4178`), while `+ Add Target`, inline edits, target removal, `Backlog -> Add to Day`, `Auto-Fill Light Day`, `Pick Your Poison`, and `Clear Completed` only mutate in-memory JavaScript arrays — so changes vanish within 15 seconds or on refresh.
2. **Broken ID / Sync Wiring on Lists:** `Parking Lot` deletes send a client-generated `park-<timestamp>` ID (`app.js:2764`) instead of the database row ID, leaving SQLite rows intact (`app.js:1383`); `Life Mirror` deletions only touch `localStorage` and reappear on the next `/life/list` poll (`app.js:1439`, `4153`); `Log Practice` on Vidura instruments only flips button text without calling `POST /life/log` (`app.js:3841`).
3. **Vidura Is Cramped & Partially Dead Code:** Vidura is split between a single card inside `#view-desk` (`dashboard/index.html:679`) and a subsection of `#view-mirror` (`index.html:1000`), with **no `#view-vidura` screen**. Meanwhile `/api/vidura/feed`, `/api/vidura/feed/add_target`, `/api/vidura/search`, and `/api/vidura/facets` are completely unwired, shortcut `3` falsely advertises `"Vidura Study Tube"` while opening Focus Engine (`app.js:953`), and `submitViduraRecall()` (`app.js:3742-3792`) references 7 DOM IDs that do not exist in `index.html`.
4. **16+ Implemented Backend Endpoints Have Zero UI + "Honest Metrics" Replaced by Hardcoded Illusions:** Full subsystems (`project_defense.py`, `oa_simulator.py`, `capability.py`, `/api/check_query`, `/api/safe_anchor`, `/guard/state`, `/life/log`) are unreachable from the dashboard. Simultaneously, parts of `#view-desk`, `#view-guard`, and `#view-stats` render hardcoded sample strings (`Session Active: 42m`, `Stage: 88% (3h 40m)`, Mon–Sat `0h`, hardcoded JS topic keyword array).
5. **RepoIntel/ICE Didn't Catch This Automatically:** RepoIntel reported `list_gaps: 0` on `dhriti-repo` because its analyzer checks Python docstrings/stubs/test-gaps — **not** Route-to-UI reachability, List CRUD symmetry, dead DOM selectors, or mature-peer dashboard standards. Section 6 specifies how to give ICE + RepoIntel this exact capability.

---

## 1. Checklists, Targets & List CRUD Symmetry Audit

Comparison of what users reasonably expect on every list/checklist (Add, Edit, Complete/Toggle, Reopen/Undo, Delete, Clear/Bulk, Persistence across reload/poll, Empty State CTA) vs. what `dhriti-repo` actually implements:

| List / Surface | UI Location (`index.html`) | Add | Inline Edit | Toggle / Claim | Reopen / Undo | Delete | Persist to Backend? | Observed Bug / QoL Friction |
|---|---|---|---|---|---|---|---|---|
| **Active Contract Tasks** | `#view-tasks` (`L814`) | `+ Add Target` (`app.js:2958`) | Inline dblclick/icon (`app.js:845`) | Checkbox -> `/targets/claim` (`app.js:819`) & Verify 50w -> `/targets/verify_recall` (`app.js:3146`) | **No** (no unclaim handler on uncheck at `app.js:816`) | `[data-remove-task]` (`app.js:900`) | **NO** (only `/targets/claim` & `/targets/verify_recall` hit backend) | Adding, renaming, or removing a target updates `state.activeTasks` in RAM only and is **erased within 15s** by `syncDashboardTruth()` (`app.js:4320`). Cannot adjust task effort `units` after creation. |
| **Completed Work** | `#view-completed` (`L849`) | Auto via claim | No | Read-only | **No** (cannot mark incomplete if clicked accidentally) | `Clear Completed` (`L839`, `app.js:3353`) | **NO** (`state.completedTasks = []` only) | `Clear Completed` wipes RAM and sets `0 verified` text, then `syncDashboardTruth()` brings all items back 15s later. |
| **Dynamic Backlog** | `#view-backlog` (`L1026`) | `+ Add to Backlog` (`app.js:3311`) | **No** | `Add to Day` (`app.js:1487`), `Auto-Fill Light Day` (`app.js:2593`), `Pick Your Poison` (`app.js:1136`) | N/A | `✕` (`app.js:1509`) | **localStorage only** (`dhriti_backlog`) | No search, filter by tier (`light`/`medium`/`hard`/`challenging`), sort, or inline edit. When promoting to Active Tasks via `Add to Day` or `Pick Your Poison` (`app.js:1200`), item is not persisted to `/targets` (vanishes in 15s), and `Pick Your Poison` copies formatted string `"Title (1.0u)"` with hardcoded `units: 1.0` without removing items from `state.backlog`. |
| **Curiosity Parking Lot** | `#view-desk` (`L671`) & `#view-parking` (`L905`) | `Park Thought` / `+ Add` (`app.js:2760`) | **No** | `Approve to Contract` (`app.js:1360,1373`) | N/A | `Drop` (`app.js:1361`) & `/parking/delete` (`L1383`) | **BROKEN SYNC** | `addParkedThought()` creates temp ID `park-${Date.now()}` (`app.js:2764`) and ignores any server ID from `POST /guard/park`. Clicking `Drop` or `Approve` sends that `park-...` ID to `/parking/delete` (`bridge_additions.py:426`), deleting 0 SQLite rows. Also `Approve to Contract` doesn't persist to `/targets`. Plus raw `${item.text}` without `escapeHtml()` in `app.js:1356`. |
| **Life Mirror Alternatives** | `#view-mirror` (`L947`) | Inline + Modal (`app.js:2885, 2972`) | **No** | Click chip spawns bubble; **no UI button calls `POST /life/log`** (`bridge_additions.py:480`) | N/A | Chip `✕` (`app.js:1436`) | **Add yes; Delete NO** | Deleting a life alternative updates `localStorage` only (`app.js:1441`); `loadLifeAltsFromBridge()` (`app.js:4153`) pulls it right back from `GET /life/list` unless `items.length === 0`. Also `app.js:1422` renders `${alt.label}` unescaped. |
| **Practice Instruments (Vidura)** | `#view-mirror` (`L1000`) | Synced via Vidura | No | `Log Practice` (`app.js:3841`) | No | No | **NO** | `Log Practice` only sets `logBtn.textContent = 'Logged!'` in DOM (`app.js:3842`) — refreshes reset it and nothing records to `/life/log` or ledger. |
| **Topic-Time Bars** | `#view-desk` (`L609`) & `#view-topics` (`L871`) | `+ Add Topic` (`app.js:2927`) | No | Read-only (Desk defaults all manual adds to `is_stage: true`) | N/A | `✕` (`app.js:753`) | **NO** | Manual topics on Desk aren't persisted (`POST /topic/tick` exists in `bridge_additions.py:394` but isn't wired); cannot choose `Stage` vs `Audience` when adding manually. |
| **Daily Ritual Targets** | `#ritual-modal-overlay` (`L1338`) | `+ Add Row` (`app.js:3999`) | Input rows | `Seal Today's Contract` -> `/ritual/seal` (`app.js:4056`) | **Locked cold once sealed** | Row `✕` (`app.js:3951`) | **Yes (`contract` table)** | Good pattern here (`Add Row`, `✕`, `Use Yesterday's Plan`), EXCEPT **Escape key fails to close `#ritual-modal-overlay`** (`app.js:3483` checks `.ritual-modal-overlay.active`, while `app.js:3970` sets `style.display = 'flex'`). Also `ritual` defaults pre-populate hardcoded LeetCode/Kunal Kushwaha sample strings (`app.js:3972-3974`). |
| **Motivational Quotes** | Settings Modal (`L1508`) | `Add Quote` (`app.js:3365`) | **No** | Cycle on canvas | N/A | `✕` (`app.js:1545`) | `localStorage` (`dhriti_quotes`) | Only accessible inside legacy Settings Modal (`#tab-quotes`), NOT inside the sidebar `#view-settings` view (`L1142-1224`), creating two split Settings surfaces. |

### Immediate P0 Fixes Needed for Lists & Checklists
1. **Add real target mutation endpoints in `dhriti/bridge.py`** (or transactional contract/daily-target table updates honoring your cold-seal / pivot rules): `POST /targets/add`, `POST /targets/update`, `POST /targets/delete`, `POST /targets/unclaim` (or explicit `clear_completed` archival) — and make `syncDashboardTruth()` merge/reflect server truth cleanly instead of silently discarding user edits.
2. **Return `{ "ok": true, "id": row_id }` from `POST /guard/park`**, update `addParkedThought()` to store the real ID, and add `POST /life/delete` in `dhriti/bridge_additions.py` so Parking Lot and Life Mirror deletions actually stick.
3. **Wire `Log Practice` (`app.js:3841`) to `POST /life/log`** and update counts/badges immediately.
4. **Sanitize all dynamic renders (`escapeHtml()`)** at `app.js:1356` (`item.text`) and `app.js:1422` (`alt.label`) to match your existing `renderContractTasks()` standard.

---

## 2. Elevating Vidura Into Its Own Dedicated Section (`#view-vidura`)

### Why Vidura Currently Fails as a Feature
Across `dhriti/vidura_corpus.py`, `dhriti/vidura_feed.py` (`166` lines), `dhriti/vidura_facets.py`, `dhriti/vidura_surface.py`, and `dhriti/vidura.py` (SM-2 spaced review), Vidura is one of the richest engines in `dhriti-repo` (`2,925` curated corpus items across 4 placement tracks, 4-facet classification `[Domain, Intent, Form, Effort]`, decaying bookmark recall-before-reveal, and SM-2 due queues).

Yet in the UI (`dashboard/index.html` & `dashboard/app.js`):
- **Cramped split placement:** It lives as a 1-card footer (`#card-vidura-recall`) inside `#view-desk` (`index.html:679-717`) and `#vidura-instruments-list` buried at the bottom of `#view-mirror` (`index.html:1000`).
- **Four Vidura backend endpoints are completely dead in the frontend:**
  - `GET /api/vidura/feed` (`bridge.py:566`) — categorized carousels (*Core Java & Spring*, *DSA*, *System Design*, *Quantitative Aptitude*, `vidura_feed.py:22-43`) **never rendered**.
  - `POST /api/vidura/feed/add_target` (`bridge.py:997`) — 1-click promote a Vidura item into today's contract + TopicGate safe anchor (`vidura_feed.py:108-166`) **never wired**.
  - `GET /api/vidura/search` (`bridge.py:318`) — corpus search across bookmarks/videos **no search bar in UI**.
  - `GET /api/vidura/facets` (`bridge.py:349`) — 4-facet counts/breakdown **never displayed**.
- **Broken / Dead UI Code in `app.js`:**
  - `submitViduraRecall()` (`app.js:3742-3792`) is **never called**, and attempts to toggle/populate 7 DOM IDs (`vidura-recall-masked-view`, `vidura-recall-revealed-view`, `vidura-revealed-status`, `vidura-revealed-title`, `vidura-revealed-desc`, `vidura-revealed-meta`, `vidura-revealed-thumb`) that **do not exist in `dashboard/index.html`**.
  - Clicking `Mark Reviewed` or `Log Reflection` (`app.js:3866-3895`) fires `POST /api/vidura/recall` and **discards the JSON response**, never showing recall status, description, YouTube thumbnail, or next review date.
  - Meanwhile the Mode 1 card text calls it `"Vidura Study Vault"`, Palette/Shortcuts line (`app.js:953`, `index.html:1682`) calls shortcut `3` `"Vidura Study Tube & Deep Focus"` — which actually opens `Pomodoro Focus Engine` (`#view-focus`), NOT Vidura!
  - `Sync YouTube Queue` (`app.js:3918-3926`) starts a daemon background thread (`bridge.py:785`) and fakes completion after a hardcoded `3500ms` timeout without polling progress, errors, or newly imported item counts.

### Target Information Architecture: Dedicated `#view-vidura`

Promote Vidura to a top-level sidebar item (**right after `The Desk` and `Focus Engine`**) with a slim summary jump-card left on `#view-desk` (`"Today's Decaying Bookmark -> Open in Vidura"`):

1. **Tab 1 — Today's Spaced Recall (Recall-Before-Reveal + SM-2 Queue):**
   - Implement the missing `#vidura-recall-masked-view` (title/domain/age prompt + reflection input BEFORE showing URL/thumbnail) -> `#vidura-recall-revealed-view` (unlocked link, YouTube thumbnail preview, description, recall result badge, and SM-2 next interval) so `submitViduraRecall()` (`app.js:3742`) actually works.
   - Add `+ Add to Today's Targets` button wired to `POST /api/vidura/feed/add_target`.
   - Allow manual SM-2 / due queue browsing from `vidura.py` (`due` / `review`), with optional opt-in toggle cleanly matching Design Law config.
2. **Tab 2 — Placement Streams Feed (`/api/vidura/feed`):**
   - Render the 4 categorized carousels from `vidura_feed.py` (*Core Java & Spring Ecosystem*, *DSA*, *System Design & Distributed Backend*, *Quantitative Aptitude & Placement Drills*) with duration badges (`duration_min`) and a 1-click **`+ Commit to Today's Targets`** button calling `POST /api/vidura/feed/add_target` + refreshing `syncDashboardTruth()`.
3. **Tab 3 — Library Search & 4-Facet Explorer (`/api/vidura/search` + `/api/vidura/facets`):**
   - Instant debounced search bar + facet filter chips (`Domain`, `Intent`, `Form`, `Effort`) + quick add-to-contract + external link launch.
   - Also move **YouTube / Bookmark Sync status** here (and mirror in Settings) with real job-status polling (`GET /api/vidura/sync/status`) showing imported count & auth/cookie errors instead of a blind `3.5s` timeout.
4. **Tab 4 — Cadence Practice Instruments (`/api/vidura/instruments` + `/life/log`):**
   - Move `#vidura-instruments-list` out of the bottom of `#view-mirror` into `#view-vidura` (or keep a cross-link badge in `#view-mirror`), wiring `Log Practice` directly to `POST /life/log`.

---

## 3. Complete Backend-to-UI Parity Matrix & "Illusion UI" Hardcodes

### A. Backend Routes Never Called by the Dashboard

Checked across **all** files in `dashboard/` (`app.js`, `thought_bubbles.js`, `index.html`):

| Backend Route & Module | Purpose | Current UI State | Recommended Destination |
|---|---|---|---|
| `GET /api/vidura/feed` (`bridge.py:566`) | 4 categorized study streams (`vidura_feed.py`) | **Unwired** | `#view-vidura` (Streams tab) |
| `POST /api/vidura/feed/add_target` (`bridge.py:997`) | Add Vidura item to contract + TopicGate safe anchor | **Unwired** | `#view-vidura` item cards |
| `GET /api/vidura/search` (`bridge.py:318`) | Search Vidura corpus | **Unwired** | `#view-vidura` search bar |
| `GET /api/vidura/facets` (`bridge.py:349`) | 4-facet counts breakdown (`vidura_facets.py`) | **Unwired** | `#view-vidura` facet filters/stats |
| `GET /api/defense/cards` (`bridge.py:548`) & `POST /api/defense/generate` (`bridge.py:931`) | Generate & review technical defense Q&A cards (`project_defense.py`) | **Zero UI** | New **`#view-readiness`** ("Practice & Drills") |
| `GET /api/oa/drill` (`bridge.py:526`) & `POST /api/oa/submit` (`bridge.py:950`) | Daily Online Assessment placement drill (`oa_simulator.py`) | **Zero UI** | `#view-readiness` (OA Drill tab) |
| `GET /api/capability/drills` (`bridge.py:537`), `POST /api/capability/start` (`bridge.py:964`), `POST /api/capability/verify` (`bridge.py:979`) | Timed coding drills + machine test-case verification (`capability.py`) | **Zero UI** | `#view-readiness` (Coding Sandbox tab — **after fixing `exec()` security hole!**) |
| `POST /api/check_query` (`bridge.py:715`) | Semantic topic alignment check against today's contract (`topic_gate.py`) | **Unwired** (UI uses fake JS word array!) | Wire `#view-guard` Prompt Divergence Sandbox (`app.js:1568`) |
| `POST /api/safe_anchor` (`bridge.py:745`) | Whitelist approved topic/query into `TopicGate` | **Unwired** | Button on `#view-guard` / held prompts (`"Approve as Safe Anchor"`) |
| `GET /guard/state` (`bridge_additions.py:96`) | Real ChatGuard mode, debt, anchors, enforce flag | **Unwired** | Wire `#view-guard` top status + `#guard-active-topic` + budget panel |
| `POST /pivot/declare` / `/pivot/confirm` (`bridge.py:697`) | Declare bounded mid-day pivot (max 3/day) | **Unwired** | Button in `#view-tasks` / `#view-guard` (`"Declare Bounded Pivot"`) |
| `POST /life/log` (`bridge_additions.py:480`) | Log completion of a Life Mirror / instrument session | **Unwired** | Wire `Log Practice` button (`app.js:3841`) & Life chip action |
| `GET/POST /api/system/shutdown` (`bridge.py:575, 1014`) | Alias for daemon stop | Unwired alias | Keep alias cleanly |

### B. Hardcoded "Illusion UI" Elements (Violating Honest Metrics Law L-2)

Even without opening a backend failure log, the current HTML/JS displays fake numbers when live state differs:
1. **`dashboard/index.html:537`**: `<span class="session-pill active">Session Active: 42m</span>` — static text `"42m"`, **never updated** by `app.js`! Should read real session status/elapsed time from `/status` or `/history` (`"No active session"` / `"Session: Xm"`).
2. **`dashboard/index.html:595-596`**: `.donut-legend` hardcodes `Stage: 88% (3h 40m)` and `Audience: 12% (30m)` while the canvas donut next to it draws real `state.stageRatio` (e.g. `0%`!).
3. **`dashboard/index.html:1061` & `dashboard/app.js:1572`**: `#view-guard` hardcodes topic `"Dhriti v0.7.0 Tactile Dashboard and Architecture"` and `evaluatePromptAlignment()` checks `['dhriti', 'tactile', 'dashboard', 'architecture', 'token', 'sqlite', 'chime', 'bridge']` instead of calling `/guard/state` and `/api/check_query`.
4. **`dashboard/index.html:1075-1084`**: ChatGuard Budget displays static `15m / 15m`, `15m 00s`, `0s (Ready)` with no DOM IDs or live binding to `/guard/state`.
5. **`dashboard/app.js:1616-1622`**: `renderStreakRibbon()` hardcodes `Mon` through `Sat` to `hours: 0` instead of grouping `hist.sessions` by day over the last 7 local calendar dates.

---

## 4. Onboarding, Navigation, Shortcuts & Edge-Case Friction

1. **Heavy Multi-Step Cold Setup (`START_HERE.md:169-179` + `dashboard/index.html:1524-1533`):**
   - Today a new user must run `init`, install `tzdata` on Windows, start `bootcamp`, run `ritual`, launch `daemon`, load the unpacked Chrome extension, inspect `~/.dhriti/bridge_token`, open legacy Settings Modal (`#tab-system`), and paste the token — with **zero in-dashboard status banner** showing what is connected vs. missing (`bridge` health, `extension` heartbeat, `vidura.sqlite3` existence, `sealed` contract today).
   - **Fix:** Add a compact **System Readiness Checklist / Status Strip** (collapsible once green) in `#view-desk` or `#view-settings` driven by `/healthz` + `/status` + `/guard/state`, and consolidate the two separate Settings surfaces (`#view-settings` sidebar view vs `#settings-overlay` modal containing Quotes/PoetryDB/Token/Factory Reset) into one coherent `#view-settings`.
2. **Escape Key & Ritual Modal Trap (`app.js:3483` vs `app.js:3970`):**
   - `open` sets `#ritual-modal-overlay.style.display = 'flex'`, while global `Escape` checks `.ritual-modal-overlay.active`. Pressing `Escape` leaves the ritual modal open and flips Mode 1 / Mode 2 underneath.
3. **Shortcut & Naming Mismatches (`app.js:951-960`, `3517-3524`, `index.html:1674-1712`):**
   - Number keys `1..6` map to `desk, tasks, focus, settings, parking, mirror` (which doesn't match the top-to-bottom sidebar order `desk, focus, tasks, completed, topics, parking, mirror, backlog, guard, stats, ledger, settings`), leave views `backlog/guard/stats/ledger` without number shortcuts, and mislabel key `3` as `"Vidura Study Tube"`.
   - Mode 1 (`#view-desk` hidden behind tactile flip) has good calm aesthetics, so keep Mode 1 lightweight — just make sure Mode 2 navigation labels and shortcuts match 1-for-1 (`g d`, `g v`, `g t`, etc., or matching `1..9`).
4. **Auth Header Consistency (`bridge.py:153-171` vs `app.js:172`):**
   - `_authorized()` in `dhriti/bridge.py:153-170` exempts almost all `/api/*`, `/targets*`, `/ritual*`, `/parking/*`, `/life/*`, and `/stats/*` endpoints from requiring `X-Dhriti-Token`, while `/api/vidura/sync`, `/ritual/seal`, `/lockdown/engage` don't even send `getAuthHeaders()` from JS (`app.js:3918`, `4056`, `3006`). For local-only safety: bind `127.0.0.1` strictly, inject or auto-handshake the local dashboard session token from `bridge.py` (removing manual copy-paste for the local dashboard while keeping CSRF/origin checks intact for browser POSTs).
5. **Offline / Uninitialized Empty-State Messaging (`dhriti/vidura_feed.py:58-65` & `app.js:3701-3704`):**
   - If `vidura.sqlite3` doesn't exist yet or `content_item` is empty, `/api/vidura/surface` returns `card: null` and UI says `"All saved bookmarks and study assets are up to date!"` — misleading for a first-time user who hasn't imported bookmarks or synced YouTube yet. Empty states should distinguish *"Not synced yet -> Sync YouTube / Import Bookmarks"* from *"All caught up"*.

---

## 5. Critical Security & Static-Analysis Ground Truth

| Item | Location | Verified Reality | Action |
|---|---|---|---|
| **Unrestricted `exec()` in Coding Drill Verifier** | `dhriti/capability.py:234` (`repointel:security/exec-usage`, `ruff-S102`) | **TRUE CRITICAL RISK.** `exec(code_text, {}, local_env)` executes submitted/file drill code in-process inside the Dhriti daemon/CLI process with full access to `__import__`, filesystem, and DB handles, and no timeout against infinite loops (`while True:`). | Move drill verification into an isolated `subprocess.run([sys.executable, "-I", ...], timeout=5)` worker with clean temp dir and JSON stdout result before exposing `/api/capability/verify` in the dashboard. |
| **DOM XSS via Unescaped User Strings** | `dashboard/app.js:1356, 1422` | `renderParkingTimeline()` inserts `${item.text}` and `renderLifeAlts()` inserts `${alt.label}` without `escapeHtml()` (`renderContractTasks()` at `L782` already uses `escapeHtml()`). | Wrap both in `escapeHtml(...)` (+ `alt.category`, `item.type`). |
| **RepoIntel `sql-string-concat` False Positives** | `dashboard/app.js:1481, 1545` | **FALSE POSITIVE** in RepoIntel's JS rule. Lines render HTML `<button data-backlog-delete="${idx}">` and `<button data-quote-delete="${idx}">`; the word `delete` inside a JS template literal triggered a SQL-concat heuristic. | Do not modify `app.js` here; fix RepoIntel's JS SQL regex so HTML template attributes aren't flagged as criticals. |

---

## 6. How Standard Peers Handle This — And How RepoIntel + ICE Should Catch It Automatically

### Why This Happened (Answering Your Meta-Question)
Coding agents generate features to satisfy **each prompt in isolation** (*"add a backlog view"*, *"add Vidura surface endpoint"*, *"add a card on Desk"*). Because no automated check compares **backend routes vs. frontend callers**, **list CRUD symmetry**, or **peer UX expectations**, agents routinely leave behind:
- half-wired lists (Add works in RAM, Delete misses DB ID, Edit has no persistence),
- orphaned backend endpoints (`vidura_feed`, `defense`, `oa`, `capability`), and
- cramped afterthought widgets (`#card-vidura-recall` on Desk instead of `#view-vidura`).

`dhriti-repo` already proved this gap exists right in our tools today: `repointel:list_gaps` returned **`total: 0`** on `dhriti-repo` despite 16+ unwired routes, dead DOM IDs, and broken persistence.

### Standard Peer Comparison Rubric (What "Good" Looks Like for Dhriti)

| Surface / Capability | Mature Peer Reference | Standard Expectations Missing in `dhriti-repo` |
|---|---|---|
| **Tasks / Checklists / Backlog** | **Linear / Todoist** | Optimistic UI backed by real server persistence; every row supports **Add, Inline Edit, Complete + Undo/Reopen, Priority/Effort edit, Delete**; search & filter pills; clear distinction between *Today's Sealed Contract* vs *Backlog*. |
| **Knowledge Vault & Spaced Streams (Vidura)** | **Raindrop.io + Readwise Reader + Anki** | **Dedicated top-level workspace** (not a footer widget); live search + facet filtering; stream carousels with 1-click "Save to Today"; recall-before-reveal transition that actually shows the unlocked card, thumbnail, and next review schedule. |
| **Dashboard Overview & Telemetry** | **Grafana / Linear Insights** | **Zero fake sample numbers**: every badge/chart reflects live backend state (or shows an honest `"Awaiting first session"` empty state with action CTA), plus background job status for long tasks like YouTube sync. |
| **Settings & First-Run Setup** | **Raycast / ActivityWatch** | One unified Settings view (never split between a modal and a view); automatic health probe strip showing daemon, extension bridge, token handshake, and DB/corpus readiness without terminal spelunking. |

### Closing the Loop in `ICE-improved` + `repointel-ai-2` (Planned in `HANDOFF.md §9.14 #2`)

To stop AI agents from shipping incomplete/unusable UIs in **any** project (`dhriti-repo`, `ICE`, `repointel`), add these **4 deterministic analyzers** to `repointel` + wire them into ICE's `ice_consult_repointel` / UX rubric workflow:

1. **`route_ui_parity` (Backend <-> Frontend Reachability):** Parse backend HTTP routes (`@app.route`, `do_GET`/`do_POST`, FastAPI decorators) and grep frontend `fetch`/`axios`/WS calls; automatically emit **Major UX/Parity Gaps** for every unreferenced backend route (would immediately flag all 16+ dead endpoints in `dhriti/bridge.py`).
2. **`dead_dom_and_stale_selector` (JS <-> HTML Contract Check):** Cross-reference every `getElementById('x')` / `querySelector('#x')` in frontend JS against HTML IDs (would immediately catch `vidura-recall-masked-view` and the 6 other dead IDs in `app.js:3753-3787`, plus `.ritual-modal-overlay.active`).
3. **`list_crud_symmetry` (Standard UI Pattern Check):** Detect rendered collection containers (`forEach` rendering `*-row` / `*-list` / checkbox / delete button) and verify whether each has wired handlers for `Create`, `Edit`, `Delete`, `Undo/Reopen`, `Empty State`, and a non-memory persistence call (`fetch('/...')`), flagging RAM-only mutations that collide with `setInterval(...)` pollers.
4. **`ui_rubric_packs` in ICE (`# UX/Product Completeness` Checklist):** Load domain-specific peer checklists (`list-workspace`, `knowledge-vault`, `onboarding-health`, `async-jobs`) during `ice_create_goal` / `ice_discover` on UI tasks so ICE explicitly challenges an agent with questions like: *"Where is Vidura's dedicated workspace? How do items survive the 15s sync poll? Which backend endpoints aren't reachable in the sidebar?"* **before** implementation is marked done.

---

## 7. Prioritized Implementation Roadmap for `dhriti-repo`

- **Phase P0 — Stop Data Loss & Broken Basics (Highest Impact First):**
  1. Add backend target/backlog mutation endpoints (`/targets/add`, `/targets/update`, `/targets/delete`, `/targets/unclaim`, `/life/delete`) and return real DB `id` from `POST /guard/park` (`app.js:2764` + `bridge_additions.py:418`).
  2. Prevent `syncDashboardTruth()` from silently erasing unpersisted state; persist Backlog -> Day & Pick Your Poison cleanly (moving objects, removing from backlog).
  3. Fix Escape key on `#ritual-modal-overlay` (`app.js:3483`), add `escapeHtml()` on Parking/Life renders (`app.js:1356, 1422`), and replace all hardcoded desk/guard/streak strings (`index.html:537, 595, 1061, 1075`, `app.js:1572, 1616`).
- **Phase P1 — Dedicated `#view-vidura` Workspace:**
  1. Add `"Vidura Vault"` to sidebar nav (`index.html:443+`) with 4 sub-tabs: *Spaced Recall*, *Placement Streams* (`/api/vidura/feed` + `/api/vidura/feed/add_target`), *Search & Facets* (`/api/vidura/search` + `/api/vidura/facets`), and *Practice Instruments* (`/api/vidura/instruments` + `/life/log`).
  2. Repair `submitViduraRecall()` DOM IDs (`#vidura-recall-masked-view` -> `#vidura-recall-revealed-view`), fix shortcut `3` label/mapping (`app.js:953`), and add real background job status for `/api/vidura/sync`.
- **Phase P2 — Expose Readiness Suite, TopicGate UI & Security Hardening:**
  1. Replace `exec()` in `dhriti/capability.py:234` with isolated `subprocess` + timeout (`5s`) + JSON reporter.
  2. Wire `#view-guard` to real `/guard/state`, `/api/check_query`, `/api/safe_anchor`, and `/pivot/declare`.
  3. Add `#view-readiness` for Project Defense (`/api/defense/*`), OA Simulator (`/api/oa/*`), and Capability Drills (`/api/capability/*`).
  4. Consolidate Settings modal + `#view-settings`, streamline local bridge token handshake, and add a first-run Setup & Health checklist card.
