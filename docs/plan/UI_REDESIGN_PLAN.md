# UI redesign plan: one workbench for RepoIntel + ICE

> **Status:** PLAN ONLY, written 2026-12-07 for review. Nothing here is built yet. Build starts only
> after Bharath approves (or edits) this file. Each phase in §12 has its own acceptance check.
> Related: `PLAN.md` §4 (active focus "make it run, then Phase 0"), `ECOSYSTEM_VISION.md` §7 (Living
> Project Model) and §11 (product). Dashboard code: `repointel-ai-2/backend/app/static/`
> (`index.html`, `app.css`, `app.js`; no build step, no CDN).

---

## 1. What Bharath asked for (his words, condensed only where repeated)

- ICE's part of the RepoIntel UI is "very little (one section) for so much back end".
- Redesign so it looks good and **not generic**, but follows standards, convenience and usability.
- **No neon colours, no gradients, no multi-coloured text all around.**
- Sleek and thoughtful. Easy, effective, efficient. It should **showcase the features, not hide them**.
- Good enough for a **demo video** (LinkedIn, or showing someone what both projects can do).
- Plan first. Research and compare with existing products.
- See the "gears turning" (autopilot and agents at work) instead of operating everything from terminals.
- **A non-coder, or a developer new to a repo, must be able to use it**: ingest a repo, then learn
  and act from the UI alone, without opening the repo in an IDE or wondering what to type in a
  terminal.
- Plain language: many people don't know what "blast radius" means.
- **Architecture should draw itself by default**: first a diagram of the main parts and files; clicking
  a part opens its own sub-diagram; then pick a file or function for its own diagram, including a
  circular "who calls this" diagram (that one already exists, behind a text box).
- Expect many more "common sense" features like this that nobody has listed yet (§7.9 collects them).
- Fonts: he attached several; **be selective**, don't use them all. Use *italic* and ***bold italic***
  in chosen places (he likes italic, but not everywhere).

## 2. Honest assessment of today's UI (checked live, 2026-12-07)

What is good and stays:
- A calm token base already exists: warm neutral greys, one blue accent, light and dark themes,
  severity colours reserved for status, always with a text label (`app.css` lines 5–60).
- No build step, no CDN, everything escaped with `esc()`. These rules stay.
- The RepoIntel pages (Overview, Findings, Priorities, Risk, Health) are clear and dense.

What is wrong:

| # | Problem | Evidence |
|---|---|---|
| P1 | **ICE is almost invisible.** ICE serves about 110 routes (cases, evidence, claims, hypotheses, contradictions, gaps, actions, decisions, goals, discovery, guide, autopilot). The dashboard uses 6 of them, through `/api/v1/ice/{status,outbox,context,advise,outbox/flush,ingest-finding}`. Its only page, "ICE link", shows connection plumbing (Connection, Outbox, Circuit breaker), not the investigation. | `openapi.json` on :8001; `grep 'api("/api/v1/' app.js` |
| P2 | **False "ICE offline".** ICE was up but saturated: the machine was at 100 % CPU (8 cores), and ICE's `/health` took 0.1–10 s. RepoIntel's client gives up after 8 s, opens the breaker, and the page says *Offline / Circuit breaker Open*. Busy and down look identical. | curl timings; `Get-CimInstance Win32_Processor` LoadPercentage 100 |
| P3 | **The ICE page never refreshes.** The header pill re-polls every 30 s (`setInterval(loadChrome, 30000)`), but the page body keeps whatever it rendered first, so the two can disagree. No "checked N s ago" anywhere. | `app.js:1372`, `app.js:1061` |
| P4 | **Architecture starts empty.** Four counts, a "Most-called symbols" bar list and a text box "Symbol name, e.g. hash_password". No map of the repository until you type a name you may not know. | `app.js:839–877` |
| P5 | **Jargon without explanation**: *blast radius*, *circuit breaker*, *outbox*, *clarity 2 — emerging*, *hub symbols*, *transitive*. Fine for the author, a wall for anyone else. | page text |
| P6 | **The gears are invisible.** The autopilot runs inside ICE's API every few minutes and nothing in any UI shows it. `app.js` contains 0 references to "autopilot". | grep |
| P7 | **Two UIs.** ICE also has a Streamlit UI (:8501, not started by the launcher) that defaults to the wrong port. A user doesn't know which to open. | `ice-ui` launch config |
| P8 | Header says "indexed 3 days ago" next to today's commit `d7dd5e5`. It is unclear whether the index is behind HEAD. A newcomer can't tell whether the answers are current. | header |

## 3. What other products do (research, 2026-12-07)

| Source | Takeaway we use |
|---|---|
| Linear, "Behind the latest design refresh" ([link](https://linear.app/now/behind-the-latest-design-refresh)), "How we redesigned the Linear UI" ([link](https://linear.app/blog/how-we-redesigned-the-linear-ui)) | Keep dense information but make it calm. Their principle: *don't compete for attention you haven't earned.* Softer borders in dark mode, a theme editor driven by tokens. |
| Langfuse responsive timeline ([link](https://langfuse.com/changelog/2026-08-28-responsive-timeline.md)), Future AGI observe redesign ([link](https://futureagi.com/blog/redesigning-observe-ui)), agenttrace-ui ([link](https://community.vercel.com/t/agenttrace-ui-human-in-the-loop-approval-gates-and-reasoning-traces-built-on-ai-sdk-v6/37962)) | Agent traces: show the *shape* of a run first, then zoom in. Put failures first (triage), not a flat list of spans. Progressive disclosure: summary → reasoning → raw data. Approval gates before consequential actions. |
| Smashing Magazine, "Practical interface patterns for AI transparency" ([link](https://smashingmagazine.com/2026/05/practical-interface-patterns-ai-transparency/)) | Replace spinners with a checklist of the planned steps, ticked off as they run. |
| arXiv 2512.00742, UIs for agent governance ([link](https://arxiv.org/pdf/2512.00742)) | Step-by-step displays help oversight *only if they are faithful* to what the agent actually did. For us: show ICE's recorded events and factor breakdowns, never invented narration. |
| Analysis of Competing Hypotheses (Heuer; PARC ACH0; [Wikipedia](https://en.wikipedia.org/wiki/Analysis_of_competing_hypotheses)) | The standard view for weighing hypotheses is a **hypotheses × evidence grid** with consistent / inconsistent marks. ICE already has `GET /cases/{id}/ach`. |
| Carbon status indicator pattern ([link](https://carbondesignsystem.com/patterns/status-indicator-pattern)), Dynatrace status and health ([link](https://developer.dynatrace.com/design/patterns/status-and-health/)), Primer degraded experiences ([link](https://primer.style/ui-patterns/degraded-experiences)) | Status must not rely on colour: use at least three of text, icon, shape and colour. Distinguish the kinds of trouble. Show old readings as *last known state*, with their age. |
| Dashboard design patterns ([link](https://dashboarddesignpatterns.github.io/patterns.html)), The New Stack on data freshness ([link](https://thenewstack.io/can-you-trust-your-dashboard-the-critical-role-of-data-freshness/)) | Every data panel says when it was last updated. Users can't trust numbers of unknown age. |

The sources do not agree on a standard for showing agent reasoning. We pick the faithful,
event-based option (above) and record that choice.

## 4. Who uses it, and what they must be able to do without help

| Person | Wants | Must succeed at, from the UI only |
|---|---|---|
| **Newcomer** (non-coder, PM, new hire) | "What is this repo? Is it healthy? Where do I start?" | Add a repo by path or URL, watch it index, get a plain-language tour, see the map, ask a question, understand every term on screen. |
| **Developer** on the repo | "What breaks if I change X? What should I fix first?" | Jump to any file or function, see callers and callees, open findings with code lines, send a finding to ICE as an investigation. |
| **Researcher / owner** (Bharath) | "What is ICE thinking and doing? Is it right?" | See goals, hypotheses, evidence and contradictions; approve or reject actions; watch the autopilot; record a decision. |
| **Demo viewer** (LinkedIn) | "What can this do?" in 90 seconds | Follow the story in §11 without narration being required. |

## 5. Design principles (the rules every screen is checked against)

1. **Show, then let them ask.** Every page opens with something useful already drawn (a map, a
   summary, a list). Input boxes are for refining, never the starting point.
2. **Plain words first, the precise term second.** "What breaks if this changes" (*blast radius*).
   Every technical term has a short explanation one hover or one tap away (§7.8).
3. **Earn attention.** One accent colour. Status colours appear only for status. Nothing animates
   unless something changed.
4. **Every number has an age and a source.** "Checked 12 s ago", "from the code graph", "from ICE",
   "fallback: ICE was not reachable" (rule 2 of the workspace fallback rules, made visible).
5. **Faithful activity.** The activity view shows recorded events, real durations and the factor
   breakdowns ICE stores. No invented narration, no fake progress.
6. **Nothing consequential happens silently.** Approve, execute, apply, flush and delete show what
   will happen first, and say afterwards what happened.
7. **One place for everything.** RepoIntel and ICE in one workbench. The user never needs to know
   that two servers exist unless one of them is in trouble.

## 6. Visual system

### 6.1 Colour
- **Keep the existing tokens** (`--bg`, `--surface*`, `--text*`, `--accent`, the four status
  colours). They are already calm and warm-neutral. Tune contrast where it fails WCAG AA.
- **One accent** (the existing blue) for interactive elements and the current selection only.
- **Status colours** (`--good`, `--warning`, `--serious`, `--critical`) only for status, always with
  a text label and a shape (dot, ring or bar).
- **Diagrams:** nodes in neutral greys; *the thing you selected* in the accent colour; callers and
  callees told apart by line style and position, not by extra hues. At most one extra muted series
  colour (`--series-1`) where a legend needs it. Follow the dataviz skill when building charts.
- **Never:** gradients, neon, glow, coloured shadows, rainbow text, coloured headings.
- **Text colour:** one text colour plus two greys (`--text-2` secondary, `--text-3` tertiary).

### 6.2 Typography: three faces, each with one job

Specimen rendered from the attached files (`aqua.ttf` and the Aboreto/Arvo/Limelight/Nixie One/
Poiret One/Press Start 2P folder). Assessment:

| Face | Licence | Verdict | Where |
|---|---|---|---|
| **Aqua Grotesque** (Laura Pol, `aqua.ttf`) | Free licence in the font file: bundling allowed if the notice is kept; not to be sold on its own | Distinctive geometric shapes. **Only 80 glyphs**: no `" # $ % & ' ( ) * + , : ; = @ [ ]` and no `· → ×`. | **Wordmark only**: the product name in the sidebar, the splash on an empty workspace, the demo title card. Never for text that has punctuation. |
| **Arvo** (OFL) | OFL | Readable slab serif with regular, italic, bold and bold italic. Gives character without hurting legibility. | **Page titles (h1) and section titles (h2).** Its *italic* is the "voice" face (below). |
| **Aboreto** (OFL) | OFL | Elegant, caps only, thin. | Optional: small letter-spaced **eyebrow labels** ("ANALYZE", "INVESTIGATE") at 11–12 px, if a contrast check passes. Otherwise the system font in caps. |
| Limelight, Nixie One, Poiret One, Press Start 2P | OFL | Too decorative or too thin for a working UI: Nixie and Poiret fail contrast at small sizes, Limelight is heavy Art Deco, Press Start is a pixel face. | **Not used.** Press Start 2P might appear once, as an easter egg (for example the 404 page). |
| **System UI** (Segoe UI Variable on Windows) | system | The best body face for screens, already in use. | **All body text, tables, forms, numbers** (with `font-variant-numeric: tabular-nums`). |
| **Cascadia Code / ui-monospace** | system | Already in use. | Code, paths, symbol names, ids. |

Fonts are copied (not linked) into `app/static/fonts/` with their licence files, converted to
WOFF2 with fontTools, and loaded with `font-display: swap`. No CDN.

### 6.3 Where italic goes (selective, as asked)
- ***Bold italic (Arvo)***: the one-line **answer** at the top of a page, for example
  ***"Mostly healthy: 2 critical findings, both in auth."*** One per page at most.
- *Italic (Arvo)*: **ICE's voice**. Hypotheses, ICE's suggested next step, the briefing summary,
  research questions. The reader can tell at a glance "this is the engine's reasoning, not data".
- *Italic (system)*: the plain-language explanation under a technical term, and quotations from evidence.
- **Not italic:** numbers, code, buttons, table cells, labels, status words.

### 6.4 Space, shape and motion
- 4 px spacing grid; card radius stays 8 px; borders 1 px, soft in dark mode (Linear's lesson).
- Density: comfortable by default, with a "compact" toggle for developers.
- Motion only for change: a new activity row slides in once; a status change fades. All motion is
  off under `prefers-reduced-motion`.
- Dark and light both first-class. The demo video uses one of them (open question Q2).

## 7. Information architecture and key screens

### 7.1 Shell
```
┌──────────────┬───────────────────────────────────────────────────────────────┐
│ ICE·RepoIntel│ [repo ▾]  [case ▾]   ⌘K Search or ask…     ● All systems ok ▾  ☾ │
│  (wordmark)  ├───────────────────────────────────────────────────────────────┤
│ START        │                                                               │
│  Home        │   page                                                        │
│  Tour        │                                                               │
│ UNDERSTAND   │                                                               │
│  Map         │                                                               │
│  Ask         │                                                               │
│  Health      │                                                               │
│ IMPROVE      │                                                               │
│  Findings    │                                                               │
│  Priorities  │                                                               │
│  Lab   beta  │                                                               │
│ INVESTIGATE  ├───────────────────────────────────────────────────────────────┤
│  Goals       │ ▸ Activity: autopilot ran a cycle on "RepoIntel: ICE" 40 s ago │
│  Cases       │   (activity strip; click to open the Activity page)           │
│  Discovery   │                                                               │
│ SYSTEM       │                                                               │
│  Activity    │                                                               │
│  Repositories│                                                               │
│  Connections │                                                               │
└──────────────┴───────────────────────────────────────────────────────────────┘
```
- Groups named by **what the user wants to do** (Start, Understand, Improve, Investigate), not by
  which server answers. "Risk" and "Architecture" merge into **Map** (§7.3) and **Health**.
- **Command bar (Ctrl+K)**: jump to any file, function, finding, goal or case, or type a question
  (goes to Ask). This is the fastest path for developers and the most obvious one for newcomers.
- **System status menu** (top right) replaces the "ICE offline" pill: one summary word plus a
  dropdown with each service (§7.7).
- **Activity strip** at the bottom: one line, the latest thing that happened, click for more.

### 7.2 Home and first run
- **No repo yet:** a large, single action: *Add a repository* (local folder path or Git URL), with
  sensible excludes pre-filled and explained. Then a live progress checklist (Smashing pattern):
  ✓ files found (563) · ✓ code parsed · ◌ call graph · ◌ security scan · ◌ summary. Each step shows
  its real count and time.
- **Repo ready:** "What is this repository?" in ***bold italic***: a plain-language summary (from
  the README and the code graph; LLM-written, labelled as such), the five most important parts, a
  health line with its reasons, and three buttons: *Take the tour*, *See the map*, *Ask a question*.
- **Since you were here:** new and resolved findings (self-audit), what ICE did (autopilot cycles,
  new evidence, decisions waiting for you), goals that moved.

### 7.3 Map (replaces Architecture and absorbs Risk): draws itself, drill-down
The data is already in the index: `edges.edge_type` has `IMPORTS` (9,361) and `CALLS` (5,869)
across all repos; `CONTAINS` links files to symbols. No new indexing is needed for levels 1–3.

- **Level 1, the repository (default, no input needed).** Boxes = top-level folders/packages (for
  ICE-improved: `case_engine`, `app`, `db`, `ui`, `cli`, …), sized by code size, arrows = aggregated
  imports/calls between them, labelled with counts on hover. A short caption in *italic* says what
  each part seems to do (from its files' docstrings and names). Findings shown as a small count
  badge with a severity label, not by colouring the box.
- **Level 2, a part.** Click a box: its files and sub-folders, same layout, plus arrows to the
  outside parts it depends on (greyed). Breadcrumb `repo › case_engine › …` to go back.
- **Level 3, a file.** Its functions and classes, which call which, plus the outline (signatures)
  in a side panel and "open the code" (read-only view with line numbers, no IDE needed).
- **Level 4, a function: "Who depends on this?"** The existing radial view (target in the centre,
  callers on rings by depth), plus the reverse ("What does this use?") as a toggle. Title in plain
  words: **What breaks if this changes**, with *blast radius* explained underneath.
- **Search stays** as a way to jump straight to level 3 or 4 (command bar or the map's own box).
- **Layout without a library** where possible (the radial view already is). For levels 1–2, a
  layered layout (Sugiyama-style: rank by dependency depth, then order to reduce crossings) is
  small enough to write by hand in SVG. Above ~40 nodes on a level, group the small ones as
  "+12 smaller parts". If a library proves necessary, vendor it into `static/` (no CDN) and note
  its licence.
- **Cycles** (A imports B imports A) are drawn and listed: they are useful findings for newcomers.

### 7.4 Tour ("explain this repo to me")
ICE already has the engine for this: `/api/v1/guide/{walkthrough,plan,step,probe,evaluate,
diagram,explain}` (LearnHarness-style). The UI gives it a page:
- A sequence of 5–10 stops (entry points, core data model, main flows, tests), each with a short
  plain-language explanation, the map zoomed to that part, and the key lines of code.
- Optional check questions ("probe") for people who want to learn, not just read.
- Progress is saved; "continue the tour" on Home.

### 7.5 Investigate: Goals, Cases and the case workspace (ICE gets its full UI)
- **Goals** board: the repo's goals with priority, clarity (in words: *exploring*, *taking shape*,
  *partly specified*, *defined*), code maturity with the files that support it (link to the Map),
  and "what ICE suggests next". Create, revise, decompose and supersede from here.
- **Cases** list: title, type (debug, research, explore), status, the leading hypothesis in
  *italic*, the count of things waiting for you.
- **Case workspace**, one page with a header and tabs:
  - Header: title, type, the leading hypothesis in *italic*, the decision ladder result
    (**Act / Investigate / Abstain**, with the reasons), and **Waiting for you** (actions to approve,
    contradictions to resolve, proposed links to accept).
  - **Briefing**: `/cases/{id}/briefing`, readable as a page.
  - **Evidence**: list with source, credibility and a "where in the code" link when it came from RepoIntel.
  - **Hypotheses**: the **ACH grid** (hypotheses × evidence, consistent / inconsistent / neutral
    marks with symbols, not only colour) from `/ach`, plus the version history of each hypothesis.
  - **Contradictions and gaps**: each with "resolve" and the evidence on both sides.
  - **Actions**: the approval queue (approve, edit, reject, execute), each showing the factor
    breakdown ICE recorded for why it was suggested.
  - **Decisions**: with attribution (`/decisions/{id}/attribution`).
  - **Timeline**: the case's events (`/events`), filterable.
- **Discovery**: cross-domain mechanism cards (source citation, formula with page, what transfers,
  GitHub implementations) with **Reuse / Adapt / Reject** buttons that train the bandit.
- **Cross-links both ways**: a finding has "Investigate in ICE" (creates or adds to the case and
  shows where it went); ICE evidence that came from code links back to the Map and the code lines.

### 7.6 Activity ("the gears")
- **Now**: what is running (autopilot cycle on case X, step 3 of 5; indexing repo Y; self-audit),
  as a checklist of real steps with durations, not a spinner.
- **Recent runs**: one row per autopilot cycle or agent session: when, which case, what it did
  (actions proposed, executed, evidence added), how long, LLM calls and which provider, and errors
  first (triage-first, Future AGI lesson). Expand a row for the event list, then for raw payloads.
- **Agents**: notes recorded by coding agents (`agent-note`: decisions, dead ends, help requests),
  so Bharath sees what Claude or other agents did and asked.
- **Controls**: *Run one step now* (`POST /autopilot/step` exists), autonomy level shown in words.
  *Pause / resume* needs a new ICE endpoint (§10).
- **Data:** `/autopilot`, `/cases/{id}/events`, `/cases/{id}/trace`, `/cases/{id}/llm-usage`, plus
  RepoIntel's `/jobs` and `/self-audit/latest`. Polling every 5 s while the page is visible, backing
  off when hidden or when the service is slow. Server-sent events later if polling proves too heavy.
- Screen readers: new rows are announced through a polite, throttled `aria-live` region.

### 7.7 Connections (replaces "ICE link")
For each of **RepoIntel, ICE, ICE database, local model (Ollama), LLM providers, research library**:
- A **three-state status** in words + shape + colour: **Working** (●), **Slow** (◐, answered but
  above a threshold, with the measured time), **Not reachable** (○, with the reason and what to do:
  "Start it with Start-IntelIce.bat").
- **Checked N s ago**, re-checked every 10 s while visible. Old readings say *last known*.
- Plain-language explanations: *outbox*: "notes RepoIntel will send to ICE when it is back
  (N waiting)"; *circuit breaker*: "RepoIntel pauses calls to ICE for a few seconds after a
  failure, so the page stays fast".
- The fix for P2 is in the data, not only the label: RepoIntel's status endpoint reports latency
  and *why* a call failed (timeout vs refused) so the UI can say **Slow** instead of **Offline**.

### 7.8 Plain-language layer (for everyone, not a separate "beginner mode")
- A **glossary** (one JSON file) of every term the UI uses: blast radius, call graph, finding,
  severity, hypothesis, evidence, claim, contradiction, gap, maturity, clarity, autonomy level,
  outbox, circuit breaker, fallback, and others. Each entry has a one-line plain explanation, a
  longer one, and "where you see it".
- Terms in the UI get a dotted underline; hover or focus shows the one-liner; click opens the glossary.
- Headings say what the user gets, with the term as the subtitle:
  "**What breaks if this changes**: *blast radius*".
- **Empty states teach**: say what would appear, why it is empty, and the one action that fills it.
- Errors say what happened, what it means, and what to do (never a raw stack trace by default).

### 7.9 Common-sense features nobody listed yet (candidates; Bharath picks)
1. **"Is this current?"**: show index age *relative to the repo's HEAD* ("2 commits behind, reindex")
   instead of only "indexed 3 days ago" (P8).
2. **Read the code in the UI**: any file or line opens a read-only code view with the outline,
   findings and "who calls this" on the side, so nobody needs an IDE to look.
3. **"Explain this"** on any file, function, finding or diagram node: a short explanation from the
   code and its context (LLM, labelled), cached.
4. **Copy for an agent**: one click copies a compact context block (file, lines, finding,
   callers) to paste into Claude Code or another agent.
5. **Where do I start contributing?**: small, well-tested, low-risk areas plus the open findings
   in them, for new developers.
6. **Saved views and shareable links**: every view is a URL (already hash-routed), including map
   position, filters and selected symbol, so it can be pasted to someone.
7. **What changed**: a diff view between two index runs (new or removed files, findings, cycles).
8. **Keyboard everywhere**: `?` shows shortcuts; `g m` map, `g f` findings, `/` search.
9. **Export**: a page as Markdown or PDF (for reports), a diagram as SVG/PNG (for slides and posts).
10. **Demo mode**: larger type, hides ids and paths outside the repo, slower transitions, a
    seeded demo repo and case (`demo-web-shop` exists) so the video never depends on live luck.
11. **Undo where possible**: reject an action, then *undo* for 10 s; Lab revert already exists.
12. **Notifications that respect attention**: a quiet badge on "Waiting for you"; no toasts for
    routine background work.

## 8. Accessibility (WCAG 2.2 AA) and usability checks
- Contrast ≥ 4.5:1 for text, ≥ 3:1 for UI shapes and diagram lines, in both themes.
- Status never by colour alone (Carbon: text + shape + colour).
- Full keyboard use, visible focus, skip link, logical headings (one h1 per page).
- Diagrams: every node is focusable and listed in an accessible table next to the diagram
  ("view as list"), so the map works with a screen reader and for people who prefer lists.
- `prefers-reduced-motion`, `prefers-color-scheme`; zoom to 200 % without loss.
- Nielsen's heuristics as the review checklist for each screen (visibility of system status,
  match with the real world, user control, consistency, error prevention, recognition over recall,
  flexibility, minimalist design, error recovery, help).

## 9. Data honesty in the UI (from the workspace fallback rules)
- Anything tagged `offline_fallback`, `socratic_fallback` or `repointel_knowledge_base` shows a
  visible **Fallback** label with the reason. It is never styled as real ICE state.
- Queued writes say **Queued, not yet in ICE**, never "saved".
- Confidence numbers say *score*, not probability, and show their factor breakdown on demand
  (ICE contract: confidence is never presented as calibrated probability).
- LLM-written text (summaries, explanations) carries an *LLM-written* label and its model.

## 10. Technical approach and prerequisites
- **Stay build-free.** Split `app.js` (1,375 lines) into native ES modules (`static/js/*.js`,
  `<script type="module">`): `core` (api, esc, routing, tokens), `map`, `ice/*`, `activity`,
  `glossary`. No framework, no bundler, no CDN. Keep the `?v=` cache-busting rule.
- **How the browser reaches ICE:** through RepoIntel (one origin, no CORS, the breaker and the
  outbox stay in force). Add to `IceClient` a **read-only, allow-listed GET pass-through**
  (`/api/v1/ice/x/{path}` → ICE, only for paths on an explicit list) plus explicit methods for the
  few writes the UI needs (approve/reject/execute action, resolve contradiction, goal create/revise,
  discovery decision, autopilot step). Extend the OpenAPI contract test so every allow-listed path
  must exist in ICE's spec. Writes honour `REQUIRE_AUTH`.
- **New backend pieces (small):**
  - RepoIntel: `GET /api/v1/map/{repo_id}?level=&path=` aggregating `IMPORTS`/`CALLS` edges to
    folder or file level (read-only SQL over the existing tables, scoped through
    `_repo_symbol_ids`); `GET /api/v1/repos/{id}/freshness` (commits behind HEAD); status with
    latency and failure kind.
  - ICE: `POST /api/v1/autopilot/{pause,resume}` and a recent-runs list if `/autopilot` doesn't
    already return one; nothing else, since the reads exist.
- **Prerequisite, P0:** ICE must stay responsive under load, or every demo shows "Slow". Today the
  machine sits at 100 % CPU with ICE's `/health` at up to 10 s. Options to measure, not assume:
  cap torch threads for the embedding model (`torch.set_num_threads`), lower the autopilot's
  priority or pause it when a request is in flight, and move the remaining ~15 synchronous
  RepoIntel calls off the event loop (follow-up list in `ICE-improved/ice/CHANGES.md`).
- **Streamlit UI:** keep it working for now; once the workbench covers cases and goals, mark it
  legacy (open question Q3).
- **Doc fix found while planning:** workspace `CLAUDE.md` says ICE reads `edges` with
  `relation='calls'`; the actual column is `edge_type` with values `CALLS`, `IMPORTS`, `CONTAINS`,
  `HAS_FILE`, `HAS_FINDING`. Check `repointel_client.py` against that before the Map work.

## 11. Demo video storyboard (about 90 s, 1080p, demo mode on)
1. **0–8 s** Title card: wordmark in Aqua Grotesque; one line in *Arvo italic*: *"Understand any
   codebase. Investigate it like a scientist."*
2. **8–20 s** Add a repository by pasting a URL; the indexing checklist ticks through with real counts.
3. **20–35 s** Home: the ***bold italic*** one-line answer, then **Map** draws itself; click
   `case_engine`, then a file, then a function: "What breaks if this changes" rings open.
4. **35–45 s** Ask in plain English: "Where is login rate-limited?"; the answer cites file and lines.
5. **45–60 s** A critical finding → *Investigate in ICE*: the case opens with the evidence already
   attached; the ACH grid shows two competing explanations.
6. **60–75 s** **Activity**: the autopilot proposes a search, it runs, new evidence arrives, the
   leading hypothesis changes, every step visible with its time.
7. **75–85 s** **Goals**: a goal's code maturity rises with the files that prove it.
8. **85–90 s** Closing: the two names, one line, the repo link.
Record against the seeded demo repo and case, never the live dogfooding case.

## 12. Phases, each with its acceptance check
| Phase | Scope | Done when |
|---|---|---|
| **P0 — truthful status** | Three-state status with latency and age; ICE page re-polls; status endpoint reports failure kind; first ICE CPU-budget measures | With ICE saturated, the UI says *Slow (4.2 s)*, not *Offline*; with ICE stopped it says *Not reachable* within 10 s; `/health` p95 under load measured before and after |
| **P1 — shell and design system** | Fonts bundled (with licences), tokens tuned, new navigation, command bar, Connections page, glossary with underlined terms, ES-module split | `ui_probe.py` passes on every page in both themes; contrast check passes; no page uses more than the three faces |
| **P2 — Map** | Levels 1–4, breadcrumb, cycles, list view, code viewer | A newcomer can go from Home to a function's callers without typing; works on ICE-improved (563 files) in under 2 s per level |
| **P3 — ICE workbench** | Goals, Cases, case workspace with all tabs, approval queue, cross-links, allow-listed pass-through + contract test | Every ICE route group in §2 P1 is reachable from the UI; the contract test covers the allow-list |
| **P4 — Activity** | Now / Recent runs / Agents, run-a-step, pause/resume | An autopilot cycle is visible within 5 s of starting, with real durations; errors appear first |
| **P5 — Tour, Home, common-sense set, demo mode** | §7.2, §7.4, the items Bharath picks from §7.9, demo seed | The §11 storyboard can be recorded end to end in one take |

Each phase: tests where there is logic (map aggregation, allow-list, status classification), a
`ui_probe.py` run, screenshots in both themes, an entry in `repointel-ai-2/CHANGELOG.md` and, for
ICE changes, `ICE-improved/ice/CHANGES.md`.

## 13. Open questions for Bharath
- **Q1 Fonts:** Arvo for headings and ICE's italic voice, Aqua for the wordmark only, system UI
  for body. Agree, or try another heading face?
- **Q2 Theme for the video:** dark or light?
- **Q3 Streamlit UI:** retire it once P3 lands, or keep it as a second UI?
- **Q4 Order:** P0 → P1 → P2 (Map first, the newcomer win) → P3 → P4 → P5, or Activity earlier
  because the gears matter most to you now?
- **Q5 §7.9:** which of the twelve common-sense features to include in P5, and which to park in
  `PLAN.md` §6?
