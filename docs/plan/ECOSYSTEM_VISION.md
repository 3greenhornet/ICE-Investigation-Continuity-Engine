# ECOSYSTEM VISION — RepoIntel → ICE → reciprocal dogfooding → HARI

> **What this file is.** A consolidation (not a summary) of the 155-page conversation
> `ICE DEC6 ideas.pdf` (the user with ChatGPT, 2026-12-06). The conversation repeated itself, the
> user's longest message appears three times, and the same answer ("dogfood ICE with Claude") was
> given three times with different details. Every distinct idea, example, list, table and caveat
> is kept here once, sorted by topic. Only these were dropped: exact repeats, web-search image
> captions (e.g. "Guri Singh on X", "Aidora Labs", university/agency names) and filler.
>
> **How to read it.**
> - *Said by the user* = the user's own intention (authoritative). *Proposed* = ChatGPT's design
>   idea (input, not a decision). *Estimate* = a guess, not a measurement.
> - **Repo check (2026-12-07)** notes compare a claim with the code at ICE `eecb1ec`,
>   RepoIntel `21fc4eb`. Status words follow PLAN.md §2.5 (implemented → integrated → operable →
>   recoverable → validated → adopted).
> - Nothing in here is active work. PLAN.md §6 lists the backlog rows that point here; only the
>   user moves an item into PLAN.md §4.
> - Appendix B maps every PDF page to a section, so the PDF can be deleted after checking it.

Contents
1. The user's master plan (their words, condensed)
2. Staged strategy and the road to HARI
3. Did the cognitive-architecture foundation help?
4. ICE as its own development environment (Claude as user *and* developer)
5. Common sense and proactive inquiry
6. Situated reasoning: answering, connecting, solving (the broader correction)
7. Living Project Model ("Project Atlas") and the Project Observer
8. Where PLAN.md fits; where the plans should live
9. What the ecosystem adds for Claude and for small free models
10. Portfolio, teaching and personal growth
11. Product identity, completion and time estimates
12. Repo check: claims in the conversation vs the code (2026-12-07)
Appendix A. Proposed MCP tools and records (all *proposed*, none exist)
Appendix B. Page-to-section coverage map

---

## 1. The user's master plan (their words, condensed)

*Said by the user, 2026-12-06. Kept close to the original wording.*

1. **Develop by dogfooding.** Use ICE and RepoIntel on themselves instead of leaving them unused or
   testing them only on other projects. Connect them to Claude Code / Antigravity (as MCP servers,
   "as they are designed to be MCPs and automate") while those agents work on ICE.
2. **The agent is both user and developer.** Claude knows it is *not just using ICE, it is also
   working on the ICE repo to make it work and be robust as intended*. So it does not take ICE's
   outputs at face value: it evaluates, checks, improves, fills gaps, and finds problems both
   independently and with ICE's help. Imperfect ICE output still has value as hints and clues that
   Claude makes stronger or corrects.
3. **Claude can put issues into ICE and ask ICE to judge**, including ICE saying a thing is wrong
   ("it didn't implement it right").
4. **The developer comes last**, or at important points. The agents (Claude, Antigravity) make the
   best use of the tools, change them, add and fix things as they use them, instead of a human
   manually coding again.
5. **Persistent memory for the agent.** Claude stores what it does in ICE instead of only in its
   chat context, which is forgotten. A new session gets context from previous sessions because
   earlier Claude/Antigravity sessions recorded it, instead of the user carrying docs around
   ("hassle"). ICE can also *remind* Claude that it is currently developing, not just using, so it
   does not forget mid-session and treat ICE as a finished product to use blindly.
6. **The agent must bring its own intelligence.** Claude need not only do what ICE says. Its strong
   models should synthesise and suggest things unasked, the way ChatGPT did in that conversation
   with the user playing the role of ICE. Otherwise the expensive subscription (5-hour and weekly
   limits that "burn like hot potatoes") is wasted on blind execution.
7. **Saves tokens and accelerates.** Faster than regular projects or developing in isolation; fewer
   tokens than Claude re-summarising earlier chats in every session (though it still has to check
   where things stand on its own).
8. **ICE does not blindly accept anything** from Claude or the user anyway; that is already a design
   goal.
9. **Order of building:** RepoIntel first (more efficient RAG and LLM capabilities that ICE can use
   instead of the less efficient manual way) → ICE (the more ambitious project, uses RepoIntel) →
   both, with Claude and the user, develop themselves until mature, strong, connected and ideal →
   all three are used on **HARI**. They are meant for any project, not just HARI.
10. **HARI uses ICE and RepoIntel the same way** as any other project uses them, and selectively
    adopts things from them, instead of being developed separately and by hand again ("manually try
    and fail on HARI"). The aim is a collaborator, not a blind assistant.
11. **Analogy:** like Madara Uchiha using Obito as a tool to bring himself back: HARI (the original
    cognitive architecture) was used to make ICE and RepoIntel, which will later help build HARI.
    ICE was built from HARI's codebase, repurposed.
12. **Long term:** after months or years, when HARI matures, it uses all four — ICE, RepoIntel,
    Claude and itself (an entity with its own agentic capabilities and more permissions than Claude,
    "to operate like me", granted and observed by the user) plus sandboxes — to improve itself
    recursively: document, then implement, test its plans, improve. Open question the user raised:
    does it have to shut down to apply changes, since it "can't run and test at the same time", or
    can it? (Answered in §2.6.) It also keeps learning while it runs.
13. **What ICE should copy from the assistant:** not only the questioning pattern, but how the
    assistant answered, connected, introduced new ideas and solved problems from the start of the
    chat. Both are needed (§5 and §6). HARI will later selectively learn this from ICE too.
14. **Common sense is ordinary, not niche.** The user's own questions were common-sense questions,
    not technical formulas; the assistant's answers showed common sense too. Extract it properly so
    ICE replicates it as consistent behaviour, not as a surface-level prompt.
15. **Example of a needed common-sense doubt:** does ICE ask about goals if none exist? When a goal
    is created by a person, by ICE or by Claude, ICE should evaluate it from what it knows and
    critique it if it would hurt the project. (This doubt led to the goal critique gate,
    2026-12-04.) Without this kind of curiosity, questioning and observing, sophisticated individual
    mechanisms are wasted.
16. **ICE needs the whole repo**, not just fragments: a synopsis from time to time or something
    better. It should not be a support engineer who only stores tickets and their fixes ("latency is
    high"); it can be much more.

---

## 2. Staged strategy and the road to HARI

### 2.1 The stages
*Proposed framing of the user's plan.* Name: **progressive capability bootstrapping through
reciprocal dogfooding.** One sentence: *build the code-understanding layer first, build the
persistent reasoning and collaboration layer on it, use both with strong coding agents to improve
and validate themselves, then use the resulting ecosystem to develop HARI.*

| Stage | What | First job |
|---|---|---|
| 1 RepoIntel — understanding layer | Source, symbols, relationships, dependencies, architecture, changes, findings, evidence; better access to software knowledge for agents | Help ICE understand code far better than feeding files and snippets to an LLM by hand |
| 2 ICE — reasoning and collaboration layer | Persistent project understanding, goals, evidence, investigation, curiosity, common sense, learning, research, collaboration, critique, initiative | Turn repository understanding into investigations, decisions, questions, proposals and actions |
| 3 ICE + RepoIntel + Claude/Antigravity — reciprocal development (maturation) | MCP plus session workflows. ICE supplies context, insights, goals, open problems, evidence; RepoIntel supplies code intelligence; agents reason, investigate, implement, challenge; ICE evaluates and stores; RepoIntel re-indexes and checks; agents use the improved tools on the next task | The systems become part of their own development environment |
| 4 HARI | Selectively adopt capabilities developed *and validated* in ICE/RepoIntel; use the mature ecosystem to research, develop and evaluate HARI | Avoid starting HARI as one huge theoretical build struggled through by hand |
| Long-term | HARI + ICE + RepoIntel + strong external models; HARI develops its own capabilities and takes part in improving itself | Controlled permissions, independent evaluation, recoverable experiments |

Why the order is sensible: each stage produces a capability the next one needs; it avoids solving
two hard problems at once (building the cognitive architecture *and* the engineering/research
environment needed to build it); the systems are tested in real development instead of staying
theoretical.

### 2.2 What HARI is (from its README, as read in the conversation)
An autonomous cognitive presence rather than an assistant; its own continuity, interests and
judgement; internal drives and affect shaping attention; workspace competition between memories,
hypotheses, curiosities and narratives; self-monitoring, hypothesis testing and consolidation; an
intellectual trajectory across conversations. Inspirations named: Global Workspace Theory, Active
Inference, Predictive Processing. So **HARI is not the next version of ICE**; it has a different
identity and purpose.

### 2.3 Shared ecosystem, distinct identities (proposed)
| Part | Role |
|---|---|
| RepoIntel | Shared *perception* of software: structure, dependencies, implementation, evidence, impact |
| ICE | Investigative and collaborative intelligence: project understanding, research, goals, curiosity, practical judgement, learning, engineering collaboration |
| HARI | Cognitive presence: identity, drives, interests, internal perspective, attention, continuity, intellectual development, autonomous judgement |
| Claude and other models | External reasoning and implementation: deeper reasoning, alternative perspectives, coding, independent critique, specialised problem solving |

The separation is conceptual: services can be shared without merging identities. Example: HARI
develops an interest in an unfamiliar science topic. *HARI's own architecture* decides it deserves
attention; it then asks ICE to investigate, RepoIntel to examine research software, Claude to help
with a hard technical question. **The decision to pursue the interest belongs to HARI, not ICE.**
HARI should not become "ICE with an identity model attached".

### 2.4 Recursive Development & Capability Transfer (proposed concept for the master plan)
Three separate processes:
| Process | Meaning |
|---|---|
| Self-dogfooding | RepoIntel and ICE are used to develop and evaluate themselves |
| Cross-project transfer | Proven capabilities and lessons are selectively transferred to HARI |
| Recursive self-improvement | HARI eventually uses its own capabilities and the ecosystem to investigate and improve itself |

Record for every transfer: **which capability, why, how it was adapted, and whether it actually
improved the receiving system.** HARI inherits something because there is a reason it belongs in
HARI, not because it exists or looks impressive. PLAN.md §5 G (drives → desires → competition →
transformation laws) is the first such case: prototype a bounded version in ICE, measure it, take
the verified lesson back to HARI. (The conversation had only the plan, not a fresh audit of HARI's
repo, so "ready to port" is not claimed.)

### 2.5 Five conditions on the sequence (proposed)
1. **Don't wait for a perfect ICE.** Define a maturity threshold at which it becomes useful for
   HARI work, then keep improving it while using it.
2. **Don't let dogfooding be the only evaluation.** Keep independent projects and external
   benchmark tasks.
3. **Don't let Claude become ICE's unquestioned authority.** Keep independent assessment, evidence
   and disagreement.
4. **Don't let ICE become HARI.** Transfer selectively, preserve HARI's own principles.
5. **Don't equate self-modification with self-improvement.** Only measured, reproducible
   improvements count.

### 2.6 HARI's controlled self-improvement cycle (proposed) and the "shut down to test?" question
1. HARI notices a limitation, curiosity, inconsistency or opportunity in its own operation.
2. HARI records and investigates: ICE preserves the discovery and helps formulate the investigation;
   RepoIntel examines the implementation.
3. Claude and other models challenge it: independent explanations, alternatives, implementation
   proposals.
4. An experiment is prepared in an isolated branch or sandbox with explicit success criteria.
5. The new version is tested: tests, benchmark scenarios, regression and behavioural checks.
6. Old and candidate versions are compared on the same scenarios.
7. Approval and deployment, with backups, rollback and versioned records.
8. The outcome becomes knowledge in ICE and HARI: what worked, failed, remains uncertain.

**Answer to the user's question:** HARI does not have to shut down to test a new version. The live
version keeps running while a candidate runs in a separate process or sandbox; the candidate
replaces it only after the required checks and authorisation. HARI may later get more autonomy to
*propose and run* experiments, but **writing to its own live code, changing its own permissions
and replacing its running version stay controlled operations.**

### 2.7 Levels of trust for dogfooding (proposed)
Do not wait for an ideal ICE; climb levels, each with a baseline:
1. **Assisted dogfooding.** Claude invokes ICE/RepoIntel MCP tools by hand, checks results, records
   problems; the user reviews the process.
2. **Persistent collaboration.** Session briefings, agent notes, shared requests, decisions and open
   issues work across sessions; Claude resumes without rebuilding everything.
3. **Verified tool use.** Claude routinely uses the tools where appropriate, checks findings
   independently, records tool failures and false positives.
4. **Proactive ICE.** ICE notices changes and important gaps, investigates what it can, prepares
   high-value requests for Claude or the user.
5. **Reciprocal improvement.** Claude contributes its own discoveries and proposals; ICE evaluates
   and remembers them; both are tested continuously against intended capabilities.
6. **HARI development.** Use the mature ecosystem to investigate, research, prototype and evaluate
   HARI.

Track at each level: engineering time saved; repeated investigations avoided; tokens per completed
task; correctness of findings; useful discoveries made without prompting; defects found before they
settle in; share of MCP tool calls that actually contributed to finishing the task; improvements
that survive independent testing.

### 2.8 Size, research challenges and risks
It is a multi-stage research and engineering programme, not a normal product. Seven research
challenges inside it: (1) reliable structural understanding of large repos; (2) persistent,
evidence-backed project memory; (3) useful common-sense reasoning and proactive investigation;
(4) coordinating different AI models and human contributors; (5) learning from outcomes rather
than generating activity; (6) evaluating recursive software improvement; (7) a cognitive
architecture with continuity, drives, attention and independent judgement. The ambitious part is
making them reinforce one another.

Risks: integration complexity; memory quality and stale information; model inconsistency;
incorrect self-evaluation; excessive autonomous activity; tool failures and permission boundaries;
cost and latency; difficulty measuring real intelligence gains. Some mechanisms will need to be
simplified or removed: PLAN.md §2.3 (measure, keep or remove) applies.

Assessment given: moving from HARI-first to RepoIntel → ICE → reciprocal dogfooding → HARI is a
defensible strategic decision, not abandoning the ambition. "The ambition is extraordinary; the
individual steps are implementable." The next milestone is making ICE a genuinely useful partner
for its own development, not waiting until it is ideal; its limitations then become real
engineering work for Claude, ICE and the user.

---

## 3. Did the cognitive-architecture foundation help?

### 3.1 Lineage (from ICE's own change history, 2026-10-22 revamp)
The original HARI codebase was **semantically inverted**: its memory, attention, curiosity and
endogenous tick loop were redirected from simulating an inner mind to maintaining an *external
investigation*.

| Cognitive-architecture concept | In ICE |
|---|---|
| Global Workspace Theory | Investigative candidates compete for limited attention (`workspace.py`) |
| ACT-R-style memory activation | The earlier memory subsystem has activation-based retrieval and usage tracking |
| Spreading activation / curiosity graph | Surfacing open questions, neglected evidence, unexplained observations |
| Cognitive generativity | `next_best_action.py` replaced the old GenerativityEstimator with action scoring |
| Endogenous cognition / tick loop | ICE can start investigative work without waiting for a message |
| Blackboard architecture | The autopilot coordinates reasoning mechanisms over shared case state |

Not everything was inherited: `case_engine/endogenous.py` says it is new work, not a port. The
architecture gave ideas and some infrastructure; investigation-specific parts had to be designed.

Design decisions that set ICE apart (as read from its README): case state instead of chat
history (evidence, claims, hypotheses, contradictions, decisions, open questions as explicit
objects); memory with provenance; event-based evolution (conclusions can be reconstructed); an
investigation cycle (known → gaps → next); self-monitoring (forgotten evidence, neglected threads,
where an investigation went wrong); explicit autonomy and approval (proposing ≠ authorised to
execute).

### 3.2 Would someone starting from scratch get here?
1. **Probably anyway:** a database of investigations, evidence and source references, claims and
   competing hypotheses, contradiction tracking, history, API and UI.
2. **Probably not soon:** what deserves attention among 50 open things; noticing neglect; noticing a
   hypothesis has stopped being productive; generating genuinely different explanations instead of
   favouring the leader; choosing the action that reduces uncertainty most; recognising that its own
   process is malfunctioning; balancing immediate tasks against exploration. These need a model of
   cognition, attention, memory, curiosity, uncertainty and action selection; a chatbot-plus-database
   design would rediscover them through failures.
3. **Biggest advantage — whole-system thinking.** Conventional: *user asks → LLM searches and
   reasons → save → wait.* ICE: *persistent case model → evidence/provenance → claims/hypotheses →
   contradictions/gaps → goals/predictions → attention → induction/falsification/action selection →
   new evidence → update state → repeat.*

### 3.3 Caveat: mechanisms ≠ an integrated system
The 2026-12-02 audit found many reasoning mechanisms not running on real cases (cases with evidence
but zero claims and zero hypotheses; the old TickRunner not running in the API): "a toolbox rather
than an investigator". The fix was the Hearsay-II-style blackboard autopilot; a 2-case, 30-step run
showed many more claims and hypotheses. That is engineering evidence, not a controlled comparison.

| Benefit | Judgement |
|---|---|
| Conceptual starting point | Very significant |
| Architectural reuse | Significant |
| Independent reinvention avoided | Likely significant |
| Demonstrated reasoning effectiveness | **Not yet established** |

The cognitive architecture is **a source of hypotheses and design principles, not proof** that the
software has those capabilities; proof comes from implementation, integration and evaluation. The
best decision was not copying it wholesale but translating ideas into externally verifiable
investigative functions.

### 3.4 HARI ambitions that ICE lets you build and test piece by piece
| HARI ambition | Developed/explored through ICE |
|---|---|
| Memory | Persistent project and investigative knowledge |
| Attention | Prioritisation and workspace allocation |
| Curiosity | Question generation and investigation |
| Learning | Outcome evaluation and feedback |
| Prediction | Hypotheses and expected outcomes |
| Self-examination | Independent critique and code verification |
| Research | Cross-domain discovery and synthesis |
| Collaboration | Persistent interaction with external agents |
| Goal understanding | Intent profiles and goal critique |

Not a claim that ICE implements HARI's functions, nor that every ICE mechanism should be moved into
HARI. Also hard in HARI and not covered above: persistent identity, internal drives, consolidation,
prediction and surprise, autonomous intellectual development.

---

## 4. ICE as its own development environment (Claude as user *and* developer)

*Proposed name for a PLAN section:* **"ICE as Its Own Development Environment — Continuous
Dogfooding and Reciprocal Agent Intelligence."** The conversation recommended treating it as a
**development operating principle, placed beside §5.0 and the Phase 2 loop, not in the idea
backlog**, and starting it now in read-only observe-and-report mode rather than waiting for Phase 5.
(Placement is the user's decision; see PLAN.md §10.)

### 4.1 The shape
Not *Developer → Claude → ICE tools*, but:

```
                    DEVELOPER (important decisions)
                               |
                             CLAUDE
                      /                 \
               Uses ICE               Develops ICE
                  |                         |
                 ICE  <-------------->  ICE CODE
                  |                         |
              RepoIntel                 RepoIntel
                  |                         |
          Project knowledge          Implementation evidence
                  +------------+------------+
                               |
                   Persistent shared record
                               |
                   Next Claude / agent session
```

Ordinary dogfooding = developers use their product. This is **agent-assisted, continuous,
self-referential development**: ICE observes its own development; RepoIntel understands its own and
ICE's code; Claude/Antigravity use both through MCP while developing; ICE evaluates the work,
including Claude's; Claude reads ICE's findings and investigates or fixes them; ICE re-checks; the
user uses the system, finds real-world problems and steps in at important decisions.

The agent has **five roles at once**: user of ICE; developer of ICE; independent evaluator of ICE;
contributor of new ideas; beneficiary of ICE's persistent memory.

### 4.2 Role A (consumer) and Role B (developer/evaluator)
**Role A — Claude uses ICE to:** retrieve project context and the briefing; recover earlier
investigations; understand goals, constraints and decisions; ask what changed since its last
session; find open questions and help requests; ask RepoIntel about code and dependencies; ask ICE
to investigate or to critique its proposed goals and solutions; record discoveries, decisions,
failed attempts and implementation notes; get evidence-backed feedback; ask ICE to prepare a handoff.

**Role B — Claude also:** inspects ICE's implementation (including the tools it is using); tests
whether MCP tools behave correctly; checks whether ICE's conclusions and claims are justified by the
code; notices missing, misleading, incomplete or broken tools; finds missing integrations and
mechanisms ICE has not noticed; finds bugs in ICE's reasoning; suggests better architecture and new
capabilities; improves over-simple mechanisms; writes tests that expose failures; reports ICE's
mistakes back to ICE; fixes them; checks the fix works in a *new* session.

Rules: Claude never assumes an ICE answer is correct, nor that a capability ICE says exists actually
works. Equally, Claude does not dismiss ICE because its output is imperfect: a partly correct
finding can hold a valuable clue. **ICE must learn from Claude and Claude from ICE; neither is
subordinate in reasoning.** ICE is also a participant whose own work is evaluated.

### 4.3 Worked examples
**A. Curiosity mechanism (10 steps).** (1) Claude asks ICE what it knows about its curiosity
implementation. (2) ICE gives its understanding, evidence, past experiments, known limits.
(3) Claude inspects the code through RepoIntel. (4) Claude finds candidates are generated but their
outcomes don't consistently influence later selection. (5) Claude records this in ICE as an
externally observed problem. (6) ICE relates it to its architecture and earlier learning mechanisms
and proposes explanations. (7) Claude checks those against the code. (8) Claude develops a fix on a
separate branch. (9) Tests and benchmarks evaluate it. (10) The verified result and remaining
uncertainty are stored in ICE. The next session retrieves the whole investigation. If Claude finds a
second problem ICE never noticed, it enters the same system.

**B. Self-examination (6 steps).** (1) Claude reads goals, decisions, history; asks ICE which
weaknesses are known. (2) ICE: "self-exam could generate doubts but sometimes confirmed them with
irrelevant evidence; fixed in one path; broader validation outstanding." (3) Claude verifies, finds
another untested path, writes a test reproducing a false confirmation. (4) ICE records it, links it
to the self-exam goal and the earlier failure, proposes a broader verification requirement.
(5) Claude fixes, adds regression tests, updates docs. (6) RepoIntel re-indexes; ICE re-examines;
Claude runs tests; outcome and leftovers recorded.

**C. Mixed findings.** Claude asks for open problems in goal critique; ICE returns three. One is
correct, one rests on stale index data, one is a false positive from wrong goal scoping. Claude
records which was which, *why* each error happened and what would prevent it; then fixes the stale
indexing and the scoping defect. ICE is later re-tested on the same problem plus new held-out ones.
More useful than "your result was wrong".

**D. "Goal critique is now integrated."** Claude checks: is it actually called? for the right goal
types? any bypasses? are findings saved? does the result change goal status? are there tests? does it
work through the real MCP interface, not just a Python unit test? Then reports back; if ICE was
wrong, the disagreement and evidence are preserved and ICE revises.

**E. ICE reviews Claude.** Claude reports "implemented, all tests pass" and asks ICE to evaluate.
ICE checks the original goal, intended architecture, changed files, execution paths, whether the
autopilot invokes it, whether results reach shared knowledge, whether tests cover the whole flow.
Illustrative output:
> **ICE implementation review — needs correction.** Finding: the mechanism exists but the autopilot
> does not invoke it. Evidence: registered as a route, not called on the normal autopilot path.
> Impact: passes isolated unit tests without delivering autonomous behaviour. Recommendation: wire it
> into the cycle and add an end-to-end test that shows it runs. Status: implementation present;
> integration not verified.

Claude may find ICE right and fix it, or show ICE misread the path and ask it to reconsider. ICE
must not assume its own assessment is correct.

**F. ICE creates work for Claude.** ICE detects a mechanism idle for days, an unconnected function, a
recurring failure, a goal with no implementation evidence, a decision/code mismatch, or a promising
fix for fragmentation, and files an evidence-backed request. Illustrative briefing item:
> **ICE → development agent: verify self-examination integration.** Found: implemented; integration
> into the normal path unverified; earlier evaluations don't establish effectiveness. Requested:
> trace the execution path; decide if the concern is valid; fix any confirmed problem; add an
> end-to-end regression test; ask ICE to re-evaluate. Expected: evidence of actual execution, not
> the existence of a function.

**G. A normal development session.** User changes the autopilot → RepoIntel sees changed modules and
dependencies → ICE checks if the change relates to a recorded goal → notices the mechanism was never
evaluated → proposes a test → an agent investigates → user approves the fix → results recorded → ICE
updates its architecture understanding. Next change to the autopilot starts with more knowledge.

### 4.4 Persistent collaboration protocol (proposed capabilities)
| Capability | What it does |
|---|---|
| Session registration | Record which agent is working, on which project and task |
| Context briefing | Relevant goals, decisions, history, unresolved issues |
| Insight recording | Store discoveries immediately, not in chat |
| Independent issue reporting | Claude reports problems ICE has not detected |
| ICE assessment | ICE examines and classifies externally reported findings |
| Agent challenge | Claude disagrees with ICE's interpretation |
| Investigation requests | ICE asks Claude for deeper analysis |
| Work handoff | Preserve current work, findings, next steps |
| Verification reporting | Tests, evidence, failures, confidence |
| Session recovery | Rebuild relevant context when a new session starts |

**Active-agent awareness.** While Claude works on ICE, ICE knows: which area Claude is
investigating; what it is trying to achieve; which findings are open; which parts await
verification; whether Claude reported an ICE defect; whether an implementation is under way.

**Role reminder** (returned by session start, a task briefing or development mode), so a long
session doesn't drift into blind use:
> You are not only using ICE to develop this project. You are also responsible for independently
> checking whether ICE's capabilities work as intended. Record discoveries and verification results
> back into ICE. Do not treat its outputs as authoritative.

**What an agent must be able to tell ICE:** "I found something ICE doesn't know." · "ICE's existing
finding is incorrect." · "I have a better approach." · "This mechanism isn't working as intended." ·
"I implemented this, but haven't verified it." · "This issue is resolved; here is the evidence." ·
"I need a developer decision." **An agent's statement that something is fixed must not close an
issue by itself.**

### 4.5 ICE Development Mode (proposed)
Purpose: every agent working on ICE both benefits from ICE and makes it better. Duties: load the
development briefing; understand the intended capability before changing it; retrieve earlier
failures and decisions; inspect the real implementation via RepoIntel; ask ICE for insights and
critique; investigate the same problem independently; record discoveries and disagreements; test the
capability end to end; update ICE after changes; leave a handoff. Dedicated MCP tools instead of
dozens of loose calls: see Appendix A (`ice_dev_*`, all proposed).

### 4.6 Agent workflow before / during / after coding
- **Before:** read the ICE briefing; retrieve goals and earlier decisions; ask RepoIntel for
  architecture and affected code; check ICE for related issues, hypotheses, failed attempts; record
  the intended change and open uncertainties; check existing knowledge before proposing a duplicate
  mechanism.
- **During:** RepoIntel for implementation details; consult ICE on architectural uncertainty; record
  discoveries and open questions; check the solution against existing goals; use ICE's evaluation to
  challenge its own assumptions.
- **After:** run tests (unit, integration, end-to-end); re-index RepoIntel; ask ICE to evaluate the
  work against the original goal and execution evidence; investigate ICE's findings; record what was
  actually verified; confirmed defects become tracked work, wrong findings are challenged and
  corrected; outcomes and lessons go to the shared knowledge and outcome stores; briefings stay
  current.

| Event | What should happen |
|---|---|
| New session | Agent gets the ICE briefing and active requests |
| Before major work | Check goals, constraints, history, existing discoveries |
| During work | Query RepoIntel and ICE as needed |
| ICE gives an insight | Agent checks it against code and independent evidence |
| Agent finds a problem | Recorded in ICE with evidence and provenance |
| Agent implements a fix | Tests and RepoIntel verify the change |
| Agent finishes | ICE receives decisions, dead ends, results, remaining uncertainty |
| Next session | Accumulated context retrieved again |

MCP makes tools *available*; it does not make agents use them well. That needs project
instructions, clear tool descriptions, session-start procedures, lifecycle hooks where supported
(Claude Code has SessionStart and post-tool hooks; Antigravity supports MCP with configurable tool
permissions), and an explicit instruction to **contribute its own reasoning, not obey ICE**.
A session-start hook cannot inject unlimited context: concise, prioritised briefing; depth on demand.

### 4.7 Agent-first development contract (proposed text for PLAN)
**Agent-first, continuous self-development.** ICE and RepoIntel must be used as active development
infrastructure while developing ICE and RepoIntel. It is a permanent dogfooding and validation
practice, not a final-stage test or demo.
- *Before development:* agents read the briefing, goals, decisions and open requests from ICE; use
  RepoIntel to understand relevant code; check existing knowledge before proposing duplicates;
  record significant intentions and uncertainties.
- *During:* Claude Code, Antigravity and other compatible agents use ICE and RepoIntel MCP tools in
  normal investigation, design, implementation and review. ICE can raise evidence-backed questions,
  find integration gaps, challenge proposals, create help requests. Agents submit their findings,
  implementation claims and open issues to ICE. ICE evaluates proposals and claims regardless of who
  made them, including its own mechanisms. Agents must investigate ICE's findings, give
  counter-evidence when they disagree, and fix confirmed problems.
- *After:* agents run relevant tests; RepoIntel refreshes; ICE evaluates the change against the goal
  and execution evidence; confirmed defects become tracked work; wrong findings are challenged and
  corrected; outcomes and lessons are stored; briefings and records stay current.
- *Authority and safety:* agents investigate and propose within their permissions; risky operations
  and material changes need approval; **ICE must not approve its own changes on its own assessment**;
  code existing, successful generation and passing isolated tests do not establish a feature is
  complete; the user controls direction and important approvals, not every routine action.

### 4.8 Division of labour and authority
| Participant | Primary responsibility |
|---|---|
| ICE | Understand, observe, question, remember, evaluate, initiate; coordinate and challenge |
| RepoIntel | Inspect and explain actual code; verify code reality |
| Claude Code | Investigate, design, implement, test, correct |
| Antigravity | Additional development and review agent |
| Developer | Direction, priorities, product judgement, approvals |

| Activity | Who generally handles it |
|---|---|
| Discovering code issues | RepoIntel and agents |
| Investigating findings | ICE and agents |
| Suggesting improvements | ICE, Claude, Antigravity |
| Critiquing suggestions | Each, independently |
| Implementing changes | Coding agents |
| Running tests and verification | Agents and automation |
| Recording project knowledge | ICE |
| Prioritising important trade-offs | Developer, helped by ICE |
| Approving consequential changes | Developer |
| Changing core permissions or safety rules | Developer |

The user is still involved when: a strategic direction must be chosen; two valid approaches have
different trade-offs; a proposal changes important product behaviour; a risky operation needs
authorisation; ICE and Claude disagree without enough evidence; a real user experience needs human
judgement. ICE must never silently change its own fundamental rules, erase important evidence or
authorise risky self-modification. "Developer comes last" is phrased as: *agents initiate and
investigate; ICE coordinates, remembers and challenges; RepoIntel verifies code reality; the
developer sets direction and keeps authority over important decisions.* PLAN.md §2.7 (four
permissions) applies.

### 4.9 Accountability and verification
**Agent-to-ICE report** (instead of "implemented successfully"): what it intended to change; what it
actually changed; tests run; what failed; what it discovered independently; which ICE suggestions it
used; which it rejected and why; what remains unverified; what ICE should investigate next. ICE
compares the report with the repo and test evidence. Two-way loop: ICE challenges the agent's work,
the agent challenges ICE's reasoning, both keep evidence, both can be wrong, the outcome decides
what is learned.

**Verification layers**
| Layer | Responsibility |
|---|---|
| Claude / Antigravity | Implementation and initial testing |
| RepoIntel | Independent structural inspection and code evidence |
| ICE | Goal, architecture, integration and reasoning evaluation |
| Deterministic test suite | Actual executable behaviour |
| Separate reviewer / model | Challenge questionable interpretations |
| Developer | Final authority on important product and strategy decisions |

Three sources of judgement: ICE (context, analysis, questions, proposals, accumulated findings);
Claude/Antigravity (independent reasoning, implementation, review, challenge); tests/RepoIntel/
external evidence (what is actually true). For critical features use tests built to fail when the
feature is disconnected, broken or bypassed (PLAN.md Phase 2: break each link on purpose).

**Development evidence chain** for every meaningful change: (1) need or goal → (2) investigation and
evidence → (3) agent proposal and design decision → (4) code change and commit → (5) tests and real
execution results → (6) ICE's independent evaluation → (7) corrections, approval, final outcome.

**Capability evaluation record (ICE knows when it is being tested).** Claude asks e.g. "does your
common-sense reviewer detect a goal that conflicts with existing constraints?" ICE answers; Claude
checks independently: all relevant constraints retrieved? existing goals overlooked? interpretation
right? evidence relevant? conclusion follows? useful alternative given? Stored side by side:
| Capability | ICE's assessment | Independent assessment |
|---|---|---|
| Goal critique | No conflict | Missed a constraint |
| Evidence retrieval | Sufficient | Correct |
| Risk identification | Low risk | Medium risk |
| Recommendation | Proceed | Refine first |
ICE learns where its reasoning is unreliable. Neither ICE nor Claude is the sole judge.

### 4.10 The self-confirming loop trap
Two versions of the same story: (1) ICE wrongly believes a feature works / makes a wrong
architectural assessment; (2) Claude accepts it unchecked; (3) Claude changes code based on it;
(4) ICE records the change as an improvement / successful outcome; (5) both now hold more confidence
in something still broken, and later investigations treat the outcome as evidence the original
assessment was right.

Defences: keep ICE proposals separate from verified facts; Claude must inspect the real code; tests
and independent evaluation wherever possible; preserve disagreements instead of resolving them in
ICE's favour or in favour of whoever spoke last; periodically use fresh sessions or evaluators that
don't rely on ICE's conclusions; test on external repos too so ICE isn't tuned only to its own
architecture; frozen historical cases (E1); different model families as judges; human review of
strategic correctness; held-out benchmarks. Rules: ICE's and Claude's proposals are not
automatically correct; a passing unit test ≠ the intended workflow works; an agent's report ≠ a
reproduced result; a successful code change does not prove the reasoning behind it; material
changes need human authorisation. **ICE can recommend that a capability is ready, but cannot
certify its own capability as working without independent evidence.** Using ICE to *observe* its own
development can start early; letting it *change* its own code stays behind the Lab and the user.

### 4.11 ICE Self-Development Case (proposed)
A permanent case containing: ICE's purpose and goals; RepoIntel's purpose and integration contract;
current architecture and Project Atlas (§7); the strategic plan; decisions and past investigations;
known limitations; open questions; every significant development task; implementation reviews and
test results; lessons from failed changes. Every session contributes; later work on Dhriti or other
projects is compared with what dogfooding taught. *Repo check:* `case_dff5b10f54da`
("RepoIntel: ICE-improved") exists as a dogfooding case (PLAN §3); it does not yet hold these
contents in a structured way.

Persistent records it needs (more than chat summaries): findings and evidence; goals with
provenance; decisions and rejected alternatives; unfinished investigations; implementation changes;
test and benchmark results; agent recommendations and disagreements; known limits and confidence;
questions awaiting answers; work attempted but not finished. Each with who said it, when, on what
evidence, whether verified, whether still current. Multiple agents share it: Claude finds a bug
today, Antigravity a related weakness tomorrow, ICE connects them, a later agent fixes it, ICE keeps
decision, evidence and verification.

### 4.12 Agent Continuity and Co-Development Protocol (proposed lifecycle)
1. **Session initialisation:** agent connects, gets briefing, objectives, previous work, open findings.
2. **Independent understanding:** agent inspects the repo; decides if ICE's understanding is current
   and correct.
3. **Collaborative work:** query ICE, request RepoIntel investigations, record discoveries, retrieve
   decisions.
4. **Independent challenge:** check ICE's recommendations, add own ideas, record disagreements or
   missing capabilities.
5. **Implementation and verification:** change code, run tests, report what was actually verified.
6. **Knowledge consolidation:** ICE takes in verified discoveries, updates understanding, keeps
   unfinished work.
7. **Next-session continuity:** a fresh briefing, never an assumption that the last session finished.

Durable memory lives in ICE, not in a Claude conversation. Claude's own project instructions or
memory can bootstrap; ICE is the authority for shared project history. A memory record from
yesterday is not proof the code is unchanged today.

Illustrative session briefing:
> **Project:** ICE — self-improvement integration. **Objective:** complete and validate the shared
> outcome-learning path. **Previous session established:** goal critique works through the primary
> MCP path; some automated proposal origins bypass critique; outcomes are not consistently consumed
> across mechanisms. **Known issue:** a mechanism run is sometimes counted as progress with no real
> outcome. **Unfinished:** trace the outcome lifecycle; add an integration test; compare before/after.
> **ICE's assessment:** partially complete; cross-mechanism learning unverified. **Verify
> independently:** inspect current code; run tests; confirm a stored outcome changes a later
> decision. **Next step:** the outcome consumer and its link to the autopilot reward.

Practical requirements: reliable MCP availability; session-start integration; incremental RepoIntel
indexing; safe handling of concurrent agents and changing repo state; agents keep working when ICE
is down, with an honest fallback rather than a deadlock (workspace CLAUDE.md fallback rules).

### 4.13 Does it accelerate and save tokens? (with the honest qualifications)
Advantages: shorter investigations (no re-reading the same docs and rediscovering old problems);
continuous testing under real conditions (exposes what unit tests miss); feedback from a capable
independent model (inconvenient tools, answers lacking context, incomplete investigations, ICE
misunderstanding its own architecture).

| Approach | Main limitation |
|---|---|
| Build ICE, then test occasionally | Problems found late |
| Test ICE on unrelated projects | Agent lacks ICE's internal history |
| Use ICE while developing ICE | Continuous real feedback on its own mechanisms |
| ICE + RepoIntel + Claude develop ICE | Feedback, implementation, independent review and persistent learning reinforce each other |

| Conventional | Proposed |
|---|---|
| Developer gathers context by hand | ICE provides accumulated context |
| Developer investigates architecture | RepoIntel supplies structural evidence |
| Developer remembers sessions or writes summaries | ICE stores decisions, dead ends, open work |
| Agent works from its own interpretation | Agent compares its view with ICE's project model |
| Developer notices every integration gap | ICE and RepoIntel help find discrepancies |
| Improvements tested once | Findings become recurring regression scenarios |
| Explanations rebuilt repeatedly | Verified discoveries reused |

Where tokens can be saved: less repeated repo exploration; less conversation re-summarising; less
rediscovery of failed approaches; targeted prompts instead of repo dumps; better task selection;
fewer wasted implementation attempts. Costs: MCP calls, retrieved context, ICE's own reasoning and
extra verification all spend tokens; repeated self-analysis can cost more than it saves. ICE must
return the **smallest useful context** plus references for depth. The goal is avoiding *unnecessary*
reconstruction, not zero reconstruction; the agent still checks current state itself.

Measure (extends PLAN E0): tokens and cost per completed engineering task; time to understand an
unfamiliar subsystem; repeated context retrieval avoided; defects caught before merge;
false-positive and false-negative rates; regression rates; developer interventions needed; quality
of the final implementation; time to a verified solution; repeated investigations; incorrect changes.
Arms: **A Claude alone · B Claude + RepoIntel · C Claude + RepoIntel + ICE · D the full connected
workflow**, same tasks, repeated as ICE matures. Target: more useful engineering progress per unit of
cost. (Current evidence, PLAN §5 E0: RepoIntel's `agent_ab` = same answers, ~30% fewer tokens; ICE has
no head-to-head yet.)

### 4.14 Two tracks and three environments (proposed)
- **Track A — prove the existing system:** PLAN's Dhriti hands-on pass, baselines, E0/E1, on an
  external real target.
- **Track B — dogfood now:** use ICE and RepoIntel on their own repos from now on, first read-only
  observe-and-report, then controlled experiments, approved fixes, measured feedback. Keep PLAN's
  ordering for making ICE the *authoritative* project memory (Phase 5) but don't wait for Phase 5 to
  use them as development aids.

| Environment | What it teaches ICE |
|---|---|
| ICE itself | Self-understanding, architectural consistency, self-examination, recursive development |
| RepoIntel itself | Repo analysis, indexing quality, code intelligence, dependency understanding |
| Dhriti and other external projects | Whether it works outside its own assumptions and helps real users |

Why both: ICE could understand itself very well and fail on an unfamiliar app; without self-use it
"describes how intelligent it could be without using its intelligence to develop anything".

Implementation priorities proposed (build the relationship first): (1) persistent agent memory MCP
tools (session start, context, record finding/decision, update task, handoff) — foundation;
(2) repository-grounded verification with source references; (3) independent agent evaluation
(challenge ICE, create issues, record disagreement, test claimed functionality); (4) continuous
co-development (use ICE *while* implementing ICE); (5) outcome learning (did suggestions and changes
improve things); (6) autonomous initiative with approval at consequential boundaries.

Closing principle: *Claude should become more effective because ICE remembers, understands and
contributes; ICE should become better because Claude independently challenges, uses and improves
it. Neither should blindly trust the other.* "Make ICE indispensable to building ICE." It is a
laboratory where the intelligence infrastructure is both the subject and one of the instruments.

---

## 5. Common sense and proactive inquiry

### 5.1 The gap
ICE should notice what people *haven't* told it, recognise when something doesn't make sense, and ask
what a competent engineer would ask. **A system that can answer a question is not necessarily one
that knows when to ask one.** Example: told "we are adding an autonomous agent that will modify the
codebase", ICE should ask: who authorises modifications? can it touch production-critical parts? how
does it verify a change works? what if it meets a requirement it doesn't understand? is there
rollback? does it conflict with existing constraints?

Five levels: (1) having memory; (2) mechanisms to process it; (3) curiosity to notice what is
missing; (4) judgement to see what should be questioned; (5) initiative to actually raise it. ICE has
partial progress on 1–4; 5 is the big opportunity. Even sophisticated memory, attention, reasoning,
learning and planning are ineffective without knowing what to think about, doubt or ask next. Aim:
not *more* questions but **the right questions, at the right time, to the right participant**.

### 5.2 What already exists (repo check 2026-12-07)
| Mechanism | Where | What it does | Status / limits |
|---|---|---|---|
| Intent profile | `goals.py:914 intent_profile()` | 8 dimensions: problem, users, outcomes, scenarios, quality (reliability, privacy, performance), constraints, assumptions, open decisions; works before a repo exists; unfilled dimensions returned as questions | implemented |
| Commonsense workflow probe | `collaboration.py:576 commonsense_workflow_probe()` | LLM as "practical, skeptical engineer from a real user's perspective": missing automation, duplicates, manual-ID friction, silent failures, crashes, reboots, blind spots; filters questions already answered by RepoIntel snippets; stores `open_question` goals, `origin=ice_proposal` | integrated; autopilot KS `commonsense_probe` (`autopilot.py:529`) needs a repo, autonomy ≥ 2, and a re-index or 8 new events |
| Goal critique | `goals.py:1496 critique_goal()` | Checks constraints, decisions, requirements, risks, RepoIntel critical findings, operational problems → `sound / needs_refinement / risky / conflicts`; creates linked risk and alternative goals; downgrades unconfirmed risky/conflicting goals active → exploring | integrated via MCP `ice_create_goal` (`tools_registry.py:160`, unless `skip_critique`); **`create_goal()` itself does not critique** |
| MCP exposure | `tools_registry.py` | `ice_commonsense_probe`, `ice_critique_goal`, `ice_case_briefing`, `ice_create_goal` | operable for agents |

Levels: **generate questions** — implemented; **evaluate and preserve questions** — partly
(checked against code, proposals registered, goals critiqued, decisions kept); **proactively
challenge and interact** — incomplete (continuous noticing, choosing whom to ask, timing, following
the answer to implementation).

### 5.3 Four specific gaps (verified)
1. **Probe is narrow:** needs a repository, runs after re-index or enough events, autonomy 2. Not a
   general project interviewer for a vague idea before code exists.
2. **Generating ≠ asking:** questions are stored but nothing guarantees they reach the user or Claude
   during work. `build_case_briefing` (`collaboration.py:489`) has found / unsure / needs_you but
   **no section listing proposed open questions**.
3. **Not every goal is critiqued:** only the MCP wrapper calls critique; ICE-proposed goals and other
   routes can bypass it.
4. **Goal provenance lacks an agent origin:** origins are `developer_statement`,
   `developer_confirmed`, `ice_inference`, `ice_proposal`, `repo_observation`; the default is
   `developer_statement` (`goals.py:183`). A Claude-suggested goal can be stored as if the user said
   it. Need to separate: who created it, where the information came from, inferred / proposed /
   confirmed, and whether the user accepted it.

Illustrative self-question (what ICE should produce about itself): *"Should goal critique be
enforced at the shared goal-ingestion boundary? Some creation paths invoke critique and others
don't, so goals created by ICE's own autopilot can bypass safeguards applied to MCP goals.
Investigate whether all origins should go through one validation process with origin- and
type-specific review policies. Recipient: developer / Claude."* This is noticing a structural
inconsistency in its own architecture, not asking a canned "have you considered security?".

### 5.4 Proactive Inquiry Engine (proposed)
Cycle: **Observe** (changes, goals, discussions, code, decisions, evidence) → **Understand**
(compare with intent, assumptions, constraints) → **Question** (omissions, ambiguities,
contradictions, ordinary engineering doubts) → **Challenge** (risks, unnecessary complexity,
negative consequences) → **Triage** (does ICE already know? is it important? who should answer?) →
ask developer (intent, trade-offs, preferences, decisions) or Claude/agent (code inspection,
implementation verification, technical investigation) → **record** answers, update understanding,
learn → repeat.

ICE vs Claude in this:
| ICE | Claude |
|---|---|
| Maintains the project model | Understands and works with code |
| Finds missing goals and assumptions | Investigates technical questions |
| Critiques proposed objectives | Proposes implementation options |
| Detects neglected questions | Runs inspections and tests |
| Tracks unresolved decisions | Provides evidence and technical analysis |
| Evaluates changes against long-term intent | Implements approved changes |

Exchange: (1) ICE notices an open architectural question; (2) records it and its importance;
(3) Claude receives it through an MCP tool or question queue; (4) investigates code, returns
findings; (5) ICE ingests them as externally attributed evidence; (6) ICE decides resolved / partly
/ needs the developer; (7) project model updated. Missing today: a reliable protocol that exchanges
questions, answers, evidence and decisions without losing attribution.

**ICE questions its own proposals too:** developer goals, Claude goals, ICE goals, architectural
changes, new features, research conclusions, refactoring plans, ICE's own priorities. Otherwise it
critiques everyone but trusts itself.

Review lifecycle for every proposal: (1) enters with creator and provenance; (2) checked against
goals, constraints, assumptions, evidence; (3) missing questions and risks generated; (4) existing
information searched before asking anyone; (5) open questions assigned to ICE, Claude or developer;
(6) responses and evidence recorded; (7) recommendation presented for the right approval. Questions
are prioritised by expected information value, impact and urgency; minor ones stay tracked until
relevant (prevents endless questioning).

Priorities proposed: 1 unified goal provenance and critique (stop agents silently injecting
unreviewed objectives); 2 general proactive inquiry engine; 3 question delivery and response
protocol; 4 self-questioning and architectural observation; 5 learned question prioritisation (which
questions produce useful decisions; avoid needless interruptions). All build on the goal model,
autopilot and collaboration layer.

### 5.5 Practical Common Sense — behaviour and architecture specification (proposed)
**Purpose:** a consistent ability to understand practical situations, see what is missing, connect
information, anticipate consequences, challenge assumptions and ask useful questions without being
told what to investigate. Cross-cutting across ICE, RepoIntel and connected agents; not a chatbot
prompt.

**Seven abilities:** (1) situational understanding — what is happening, who is involved, what they
want, which constraints apply; (2) contextual connection — link to goals, decisions, architecture,
history, discoveries; (3) practical expectation — what normally happens next, what a person would
reasonably expect; (4) consequence anticipation — if it changes, fails, succeeds or stays open;
(5) doubt generation — assumptions, missing information, contradictions; (6) judgement — is the
doubt worth investigating, asking or just observing; (7) adaptation — learn from answers and real
outcomes. Purpose is noticing what matters, not asking many questions.

**Common sense is not:** a static edge-case checklist; hardcoded "what happens when…" questions; an
LLM told to act like a wise engineer; generating more goals or tickets; treating every uncertainty as
a problem; agreeing automatically with the developer or another AI; inventing requirements, metrics
or objectives; interrupting whenever ICE has an idea. Templates may generate candidates; contextual
reasoning decides which matter.

**Behaviours shown in the conversation (A–G):**
- **A. Look beyond the literal question.** "Does cognitive architecture help?" → which capabilities,
  which would otherwise need reinventing, effect on implementation, professional advantage. Answer
  the question *and* the concern behind it.
- **B. Connect apparently separate things.** PLAN.md was not "another backlog" but vision + goals +
  decisions + limits + active work + future + evaluation → so where does Atlas fit? (Atlas = actual
  reality; plan = intended direction.)
- **C. Notice what might be missing.** "Are the plans on GitHub?" → separate public code repos from
  workspace planning material; when something important lives outside the main system, ask if it is
  discoverable, maintained, connected and available to those who need it (continuity, access,
  ownership gaps).
- **D. Follow consequences.** Professional value → can it teach, Socratic teaching, unfamiliar
  projects, preserving knowledge, lifelong use. Second-order effects, not just immediate function.
- **E. Whole system over components.** Recursive improvement = goals/memory → code understanding →
  weakness found → research → Claude investigates → test → approved change → updated understanding.
  The value is in the connected cycle.
- **F. Possibility vs reality.** Be optimistic about potential without claiming unproven capability
  works (§2.5 statuses).
- **G. Abstract → ordinary situations.** Not "understand failure modes" but: what if the computer
  restarts? does an unfinished task survive? a request fails halfway? does retrying duplicate data?
  can the user recover? does the app say what happened?

**Eight-stage reasoning cycle** (run when an important goal, observation, proposal, change, decision
or open situation appears):
1. *Understand the situation:* which project/repo/case/subsystem; the goal; who wants the outcome;
   constraints and decisions; what was tried; known / inferred / unknown; what changed to make it
   relevant now. Never question an isolated sentence when context exists elsewhere.
2. *Build a practical picture:* what happens before, during, after; who depends on the result; what
   state must survive; ordinary failures; what a reasonable user expects. Includes human workflow and
   usability, not just code.
3. *Predict consequences:* implemented / not / partly; dependency unavailable; duplication, data
   loss, confusion, extra work; conflicts with another goal; solves one problem and creates a bigger
   one; simpler alternative. Predictions are tied to the situation, not facts.
4. *Find tensions and opportunities:* goal vs implementation; docs vs code; assumption vs evidence;
   intended behaviour vs actual UX; duplicate mechanisms; missing connections; repeated problem with
   no preventive mechanism; unpursued opportunity; violation of the user's stated preferences.
   Positive opportunities count, not only faults.
5. *Form useful questions*, each knowing: trigger; why it matters; supporting evidence; assumption
   tested; what changes depending on the answer; can another source answer without interrupting the
   user.
6. *Investigate before asking:* memory; goals and constraints; past Q&A; RepoIntel architecture and
   source; docs and decisions; tests and saved results; past investigations and failed approaches;
   research. Never ask the user what the repo or memory already answers.
7. *Decide what to do:* investigate alone; ask RepoIntel; use ICE's own reasoning; request research;
   prepare a question for Claude/agent; ask the user for intent, preference or approval; record for
   later; propose an action; **stay silent**.
8. *Resolve and learn:* record answer, evidence, decision, outcome; later judge whether it exposed a
   real issue, was unnecessary, was already answerable, prevented a mistake, changed a goal or
   decision, led to a better implementation, was premature or misrouted, was worth its cost. Feeds
   future generation and prioritisation.

**Reasoning dimensions** (not a checklist to run every time):
- *Intent and goals:* what are we really trying to achieve; why; who benefits; how will we know it
  worked; consistent with the original intent; could achieving it make the project worse; a more
  useful alternative?
- *Normal operation and workflow:* how would someone actually use it; before/after; unnecessary
  manual steps; must the user know an internal ID; discoverable; doable without expert knowledge?
- *Failure and recovery:* service stops; restart; partial success; repeated request; two processes
  at once; data loss; recover without hand-repairing the database?
- *Consistency and integrity:* docs match code; implementation fulfils the goal; test exercises the
  real workflow; index current; proposal conflicts with a recorded decision; evidence in the right
  project and case?
- *Dependencies and consequences:* who depends on it; what changes if modified; does something
  already solve it; duplication; more maintenance; another memory store or learner?
- *Human and product:* would a new user understand; setup practical; errors understandable; UI
  exposes the capability; working path to finish the task; useful enough to adopt?
- *Alternatives and opportunities:* simpler solution; underused component; two mechanisms that
  could cooperate; prevent instead of repeatedly detect; another field or repo has a technique;
  combining outside idea + own knowledge gives something better?
- *Self-examination:* relying on an assumption; evidence supports the hypothesis; proposing outside
  the repo's scope; recurring mistake; rewards encouraging wrong behaviour; activity mistaken for
  progress?

**Question record** (persistent, traceable, learnable): scope; trigger; question; reason; evidence;
assumption; consequence; recipient (ICE, RepoIntel, Claude, user, external); answerability (can a
tool resolve it); expected value (could it change a decision); urgency; status (proposed,
investigating, awaiting answer, resolved, deferred, dismissed); outcome (did resolving it help).

**Quality rules:** specific to the project and situation; plain language; grounded in evidence or
marked as hypothesis; important enough for the attention; answerable by an identified participant;
able to change understanding, action or a decision. Bad: "Could the architecture be improved?" Good:
"Three separate mechanisms keep their own learning state. Does this mean a useful outcome in one
cannot influence the others' decisions?"

**Whom to ask:**
| Recipient | Appropriate questions |
|---|---|
| ICE | What do our goals, history, evidence and decisions imply? |
| RepoIntel | What does the code implement? What depends on this? |
| Claude / strong agent | How to investigate a complicated implementation or architecture problem? |
| Research library / web | What outside knowledge or alternatives exist? |
| Developer | Intended outcome, preference, priority, authorisation |
Rules: a goal that conflicts with a user constraint is not for Claude to decide; "does f call g?"
goes to RepoIntel before the user; a hard trade-off → gather facts, then ask Claude to weigh options.
The source of a proposal is distinct from who confirmed it; an agent goal is not a user-approved goal.

**How proactive:** three modes — *investigate silently* (answerable with tools and memory); *queue
and summarise* (interesting, not urgent → next briefing/digest); *interrupt or request a decision*
(blocked decision, material risk, approval needed, valuable opportunity about to be lost). Economy of
presence (PLAN §5 G); suppress repeats; remember dismissals; don't re-chase resolved issues. Silence
is a legitimate outcome.

**Integration (no new silo, no own memory/learner/reward):** Project Atlas (multi-level
understanding); intent profile and goals (what proposals are judged against); goal critique;
commonsense probe (practical doubts); self-examination (doubts on ICE's own hypotheses and code);
autopilot and workspace (what deserves attention); RepoIntel (implementation evidence); research
discovery; collaboration (routing); shared outcome ledger, knowledge index and request queue (PLAN
§5.0). Any mechanism can ask for a common-sense assessment using the same context, index, evidence
and outcome history: when examining a goal, reviewing a change, interpreting a discovery, assessing
a feature, investigating an incident or reviewing ICE itself.

**With inexpensive models:** (1) deterministic tools gather facts, check known constraints, inspect
dependencies, detect duplicates, verify references; (2) small models interpret bounded situations,
suggest doubts, phrase questions; (3) ICE supplies memory, goals, history and evidence so the small
model need not understand the repo from scratch; (4) independent tools and evidence check
conclusions; (5) stronger models (Claude) are reserved for hard synthesis, architectural judgement
and complex implementation; (6) the user decides important intent and approvals. The system must
recognise when it lacks capability and **escalate rather than pretend**.

**Measuring it** (never reward question count): share of surfaced questions that found real issues;
meaningful issues missed; questions answerable from existing knowledge; duplicates; right repo,
case and component; right recipient; prevented a bad decision or exposed a hidden assumption;
improved the final outcome; user attention and model usage consumed; learned not to repeat unhelpful
questions. Measure the mechanism alone and its contribution to the whole system (PLAN §2.12 layers).

**Ten evaluation scenarios:** (1) user or Claude creates a goal that conflicts with a constraint;
(2) a backend feature has no user-reachable workflow; (3) a proposed action could lose data after a
restart; (4) a document claims something works that the code doesn't support; (5) several components
store learning state separately and can't share outcomes; (6) a new feature is proposed though an
existing mechanism might solve it; (7) ICE keeps asking for information RepoIntel already has;
(8) ICE invents a requirement or success metric; (9) a genuine opportunity exists with no bug or
ticket; (10) nothing important to do — correct behaviour is silence. Include clean controls,
misleading evidence and held-out scenarios; don't tune only on seen questions.

**What good looks like (example).** An agent proposes "add an automatic project-health monitoring
module". ICE reasons: what problem does it solve; does the project already collect health data; are
existing mechanisms integrated; evidence users need another monitor; does it conflict with "measure
existing mechanisms before building new ones"; would improving an existing one be better; what does
RepoIntel show; what should Claude investigate; what must the user decide. Conclusion: *"Not
necessarily bad, but some health/monitoring mechanisms already exist and their integration and
usefulness aren't validated. Another module now could add complexity without solving the underlying
problem. Measure and connect the existing ones first."* Not blind acceptance, not automatic
rejection.

**Fourteen-rule behavioural contract:** (1) understand before questioning; (2) connect information
before proposing something new; (3) inspect before asking someone else; (4) consider practical
consequences, not only technical correctness; (5) challenge proposals whoever made them; (6) respect
the user's actual goals and constraints; (7) never turn an inference into a fact; (8) never invent
success criteria; (9) verify concerns against evidence where possible; (10) ask the right
participant, not the nearest model; (11) prefer useful questions over many; (12) learn from outcomes,
not action counts; (13) recognise when to wait or stay silent; (14) apply the same standards to ICE's
own proposals and behaviour.

**Desired end state:** nobody needs to say "check whether the system has a recovery mechanism",
"question this goal" or "connect these two ideas"; ICE understands purpose and workflow well enough
to see that recovery matters, inspect whether it exists, judge the evidence, and raise it when the
answer could change something; to see when a goal conflicts with the project, its users,
constraints or architecture; and to discover relationships, judge if they are meaningful and test
what follows.

**Connection to PLAN (proposed):** §5.0 — must use the shared memory, ledger and queue; §5 G —
common-sense observations feed the coherence / completion / maintenance / curiosity / care pressures
(drives decide what deserves attention; common sense helps understand what the situation means);
Phase 2 — integrate into noticing, interpreting, deciding to ask, testing, learning and delivery,
not only the workflow probe. Warning: don't call `commonsense_workflow_probe` finished once it asks
three practical questions; the current self-exam is still the simplified 4-angle version (PLAN §3
BvD #1).

---

## 6. Situated reasoning: answering, connecting, solving (the broader correction)

*Said by the user:* not just the questioning pattern, but how the assistant **answered, connected,
introduced and solved** from the start. *Proposed correction:* questioning is one expression of
common sense; answering, explaining, synthesising, proposing and solving are others. Broaden from a
"Common-Sense Question Engine" to a **general practical reasoning and collaboration capability**.

What the assistant did in its answers: interpreted what the user was really getting at; connected it
to earlier discussion; introduced a new way of seeing the problem; explained why the connection
mattered; turned abstractions into examples and designs; separated implemented from planned; followed
implications into areas not yet asked about; adjusted when challenged or refined.

### 6.1 Nine observable capabilities to reproduce
1. **Understand what is really being asked.** E.g. "can ICE help the developer's career?" is about
   the broader value: growth, learning, ability, productivity, credibility. Infer the purpose, never
   assume the inference is certain.
2. **Build connections not explicitly given** (relational reasoning). Cognitive architecture, repo
   intelligence, plans, teaching, research discovery, self-examination, Claude integration, outcome
   learning are not separate features: repo intelligence feeds self-exam evidence; self-exam finds
   weaknesses; research supplies alternatives; Claude investigates complex fixes; outcome learning
   improves the choice of future investigations.
3. **Introduce useful ideas:** distinctions, abstractions, analogies, architectural concepts, and say
   why they are relevant. E.g. *living project model = what is true; strategic plan = what it is
   meant to become*, which resolved how two "competing" knowledge systems fit.
4. **Synthesise, don't just retrieve.** Repo A has a scheduling mechanism + ICE has a learning-based
   mechanism selector + history shows providers fail in bursts → propose an original recovery
   strategy, explain it, suggest a test (= PLAN §2/§5 C synthesis: donor + need + memory + own idea).
5. **Construct complete answers:** direct answer → what it means → context → implications → example
   → practical approach → limits and uncertainty. Choose the depth; not every answer needs all seven.
   A system that only generates doubts feels incomplete.
6. **Solve, not just discuss.** Observation (two mechanisms keep separate learning records) →
   interpretation (they can't benefit from each other's outcomes) → investigation (state stores,
   reward calculations, consumers) → proposal (shared outcome signal, keep separate algorithms) →
   implementation (Lab or coding agent, approved) → verification (tests, whole-system comparison) →
   learning (did sharing measurably help).
7. **Teach at the right level:** sometimes the answer, sometimes the why, sometimes help to find it
   yourself. E.g. database transaction: everyday analogy → technical explanation → a check question
   on what happens when it fails. The Socratic guide engine is one teaching method, not the only mode.
8. **Anticipate useful next steps** without being asked (small models → RepoIntel evidence →
   memory → independent verification → escalation → common sense), but don't bolt on unrelated
   suggestions.
9. **Know when to be uncertain or stop:** separate what it knows, what evidence suggests, what it
   suspects, what it hasn't investigated, what needs human judgement; no convincing inventions;
   sometimes "the evidence doesn't justify another action" is the smartest contribution.

### 6.2 Situated Reasoning Engine (proposed; a capability the rest of ICE invokes, not another agent or database)
1 **Understand** (request, goal, situation, participants, context) → 2 **Connect** (memory, project
knowledge, evidence, architecture, decisions) → 3 **Reason** (interpret, compare, infer, anticipate,
detect tensions, find opportunities) → 4 **Construct** (explanations, answers, concepts,
alternatives, syntheses, questions, solutions) → 5 **Evaluate** (evidence, relevance, feasibility,
risk, uncertainty, expected value) → 6A **Respond** (answer, explain, teach, propose, create,
challenge) or 6B **Initiate** (investigate, ask, collaborate, plan, act) → 7 **Learn** (check results,
record insights, improve future decisions). Answering and initiating share the same reasoning and
knowledge.

| Existing component | Relation to situated reasoning |
|---|---|
| Project Atlas | What the system understands about its projects |
| Common-sense reviewer | Practical doubts and observations |
| Goal critique | Reasoning to challenge and improve goals |
| Guide / Socratic engine | Teaching and understanding |
| Self-examination | Reasoning applied to ICE's own beliefs and code |
| Discovery | External knowledge and new possibilities |
| Synthesis | External mechanisms + internal knowledge |
| Autopilot / workspace | What deserves attention and when |
| RepoIntel | Grounded implementation evidence |
| Collaboration | Connects reasoning to developers and agents |
| Lab | Turns approved proposals into code changes |
| Outcome ledger | Learns which reasoning and actions were worthwhile |
Without §5.0 centralisation this would become another disconnected feature.

### 6.3 Example of the target answer
User: "Should we add another memory mechanism?" Weak: a generic list of memory techniques. Target:
> I would investigate the existing memory system first. We already have several stores for different
> kinds of knowledge and learning, and the plan names fragmentation between them as a significant
> problem. Two possibilities: (1) the stores lack common retrieval and coordination; (2) some
> representations genuinely need to differ. Adding another memory could worsen (1). First map what
> each store holds, who writes and reads it, and whether its outcomes reach other mechanisms.
> Distinction: we may need several specialised *storage* systems without needing several
> disconnected *knowledge and learning* systems. Recommendation: test the shared knowledge index and
> memory read path before designing another memory.

What it did: answered; recalled the architecture and plan; linked the proposal to a known problem;
introduced a distinction; laid out two competing explanations; proposed a concrete investigation. It
made progress **without asking five questions first**, and asks only when a real decision depends on
missing information.

### 6.4 Small models and evaluation
A small model lacks project history; ICE supplies a compact context (goals, memory architecture,
decisions on fragmentation, current implementation, RepoIntel evidence, research and past
experiments) so the task is well defined; small models do bounded interpretation and candidate
generation, deterministic tools verify, strong models do complex synthesis. Direct experiment
(extends E0): the same model with no help / with RepoIntel / with ICE context and reasoning / fully
integrated; measure quality, novelty, correctness, cost, usefulness.

| Test | What we want |
|---|---|
| Direct questions | Understands and answers the actual question |
| Ambiguous intentions | Infers likely purpose without pretending certainty |
| Multiple documents and plans | Connects information correctly |
| New ideas | Introduces useful, relevant concepts |
| Research synthesis | Combines sources with project knowledge |
| Hard engineering issue | Develops and verifies a solution |
| Teaching | Adapts explanations to the user's understanding |
| Goal proposals | Challenges harmful or misguided directions |
| Proactive behaviour | Notices important things unprompted |
| Self-examination | Finds and corrects its own unsupported assumptions |
| Clean control | Recognises when there is nothing useful to add |
Human reviewers compare against the same model without ICE, on unseen cases. Measure useful
understanding or progress added, not how convincing or long it sounds.

**Don't copy surface style** (headings, long explanations, diagrams, enthusiastic suggestions).
Reproduce the capability: *understand the situation → connect what is relevant → develop an
interpretation → find what follows → construct something useful → check it is sound → communicate
naturally → act when appropriate → learn from the result.* Both directions: when asked, ICE answers,
explains, teaches, discovers, solves; when nobody asks, it notices developments, investigates,
synthesises, proposes and brings findings to the user or Claude. Proposed as a **foundational
requirement alongside persistent memory and project understanding, not a late add-on**; without it
ICE risks being an ever more elaborate tool collection.

---

## 7. Living Project Model ("Project Atlas") and the Project Observer

*Said by the user:* ICE needs the whole repo, not fragments; more than a support engineer storing
tickets. *Proposed:* ICE needs an evolving mental model of the project — what it is, why it exists,
how pieces work together, what changed, what is uncertain or missing, where it could go. **Remembering
a project ≠ understanding its development.**

### 7.1 What exists vs what's missing (repo check 2026-12-07)
- **RepoIntel (structural, implemented):** files and directories; classes, functions, symbols;
  relationships and call graphs; module dependencies and structure; docs and code chunks; git history,
  hotspots, coupling; static-analysis, security findings, code gaps; hybrid retrieval, architecture
  queries, impact analysis, agentic exploration.
- **ICE (investigative, partial):** goals and intentions; evidence, claims, competing hypotheses;
  contradictions and open questions; plans, decisions, revisions; goal ↔ implementation maturity;
  research perspectives and cross-domain mechanisms.
- **Missing:** a persistent, continuously updated *semantic* model combining both. RepoIntel's
  `get_architecture_summary` (`graph_builder.py:50`, `sqlite_graph_store.py:406`) returns counts and
  most-connected functions, not "this is an investigative reasoning platform whose subsystems work
  together like this, with these limits, open decisions and opportunities". `intent_profile` covers
  intent, not the architectural narrative. No `atlas` / project-model / module-summary code exists in
  either repo. **Code graph ≠ living project model.**

### 7.2 Hierarchical model (proposed)
Project level (what is it, why does it exist, what should it become) → subsystem level (major
subsystems and how they cooperate) → module level (responsibilities, interfaces, dependencies,
limits) → component level (important functions, classes, data flows, tests) → a knowledge graph
connecting goals, subsystems, components, evidence, decisions, tests, assumptions and questions.
Every level links to its sources and the repo version.

ICE's own project-level model would hold: **identity** (aims, users, philosophy, long-term goals);
**architecture** (how attention, memory, evidence, goals, induction, curiosity, falsification and
autonomous investigation work together); **current implementation** (what exists, partial,
disconnected, experimental); **design rationale** (why, alternatives considered, unverified
assumptions); **evolution** (what changed, introduced, removed, why, with what consequences);
**open opportunities** (what is missing, unexplored directions worth considering) — what the project
*could become*, not only what it is.

### 7.3 Keep it alive (proposed)
Repo change → RepoIntel indexes changed files and updates the graph → find affected modules,
dependencies and capabilities → update affected summaries and relationships → reconcile goals,
assumptions, plans and implementation evidence → ICE's updated understanding answers: what changed;
why it matters; what functionality is affected; new risks; an earlier assumption invalidated; a new
opportunity or question. Plus periodic full consistency reviews. Summaries are **derived, not truth**:
each carries source references, repo commit, last-verified time and confidence; when code changes,
older summaries are flagged as possibly unreliable — prevents confident reasoning from outdated
knowledge. (ICE already flags stale RepoIntel insights by commit in `build_case_briefing`; that is
the seed of this.)

### 7.4 Curiosity on the global model
Not only "which evidence is unused?" but "does the architecture support what the developer wants?"

| ICE observes | Question it could raise |
|---|---|
| A subsystem isn't connected to the main workflow | Why was it built; is it meant to be active? |
| A feature has no tests | How do we know it works? |
| Goals not linked to components | How is the system planning to achieve this? |
| A major architectural change happened | Does the original rationale still apply? |
| Two components solve overlapping problems | Should they cooperate, or is it duplication? |
| Sophisticated mechanism, no useful feedback | How does it learn whether it helped? |
| Old design doc conflicts with code | Intentional change or drift? |
| The same failure keeps recurring | Is a preventive mechanism missing? |
These are architectural, product and opportunity questions, not just bug reports: the difference
between a support engineer (resolves known problems) and a project-intelligence system (finds
unrecognised problems, questions assumptions, finds opportunities, helps decide direction).

Mechanism maturity for this (as assessed in the conversation):
| Mechanism | Present | Limitation |
|---|---|---|
| Attention | Portfolio-based investigative workspace | Mostly prioritises known candidate types |
| Curiosity | Endogenous gap and unexplained-observation sources | Still largely trigger-driven |
| Questioning | Commonsense workflow probe | Narrow operational categories |
| Self-questioning | `self_exam.py` | Four predefined doubt angles |
| Learning | Thompson sampling in autopilot and self-exam | Crude progress / issue-found signals |
| Exploration | Cross-domain discovery with diversity | Research exploration, not project-wide curiosity |
The old `engine/` and `psyche/` substrate is legacy, kept for case-mode functions; not the original
architecture running as one integrated system.

Learning should reward questions and investigations that **improve the project**: uncovered an
unknown design problem; prevented an inappropriate change; exposed a goal conflict; led to an
important decision; found a better implementation; was irrelevant or already answered; Claude or the
user disagreed, and why. Learn which question strategies suit which project types and stages, and
when **not** to ask — curiosity without relevance is noise.

### 7.5 Project Observer (proposed), on RepoIntel + goals + workspace
Five duties: **understand** (hierarchical model), **observe** (changes in architecture,
implementation, goals, decisions, behaviour), **question** (missing knowledge, questionable
assumptions, contradictions, possibilities), **challenge** (the project's direction, including ICE's
own proposals), **learn** (did its observations help). It feeds the existing curiosity, attention,
induction, falsification, planning and autopilot mechanisms instead of replacing them. Layers:
Living Project Model → Project Observer → {Curiosity: what is missing? · Common sense: what should be
questioned? · Introspection: what have we overlooked? · Exploration: what else is possible?} →
Attention and learning (select questions, learn from outcomes, allocate effort) → Claude/agents
(investigate, analyse, implement) and developer (intent, clarification, approval) → new evidence,
decisions, outcomes → update the model, repeat.

| Application | Capability |
|---|---|
| Software development | Understand the project, challenge architecture, find omissions, suggest improvements |
| Research | Maintain knowledge, find open questions, explore alternative explanations |
| Product development | Challenge assumptions, user needs, scope, priorities |
| Architecture | Notice drift, unnecessary complexity, missing connections |
| Personal projects | Long-term intentions, plans, decisions, open questions |
| AI-agent supervision | Observe Claude's work, question decisions, detect omissions, keep continuity |

Strongest recommendation of that section: before adding many more individual mechanisms, give ICE a
persistent, hierarchical, evidence-grounded model of the whole project and connect curiosity,
questioning, self-examination and learning to it. ICE should know what the project is trying to
become. Ultimate question it should be able to ask unprompted on a project its developer thinks is
going well: **"Are we actually building the right thing? What are we assuming? What have we
overlooked? Is there a better way to reach the original objective?"**

---

## 8. Where PLAN.md fits; where the plans should live

### 8.1 Four layers in PLAN.md
| Layer | What belongs there | Where it fits |
|---|---|---|
| Ecosystem vision and rules | Intentions, end state, principles, permissions, what ICE must never do | Top-level plan |
| Shared intelligence architecture | Unified memory, outcome ledger, consult loop, request queue, self-exam, initiative, learning | ICE's core architecture (with RepoIntel and the library) |
| Project understanding | Goals, architecture, modules, dependencies, decisions, tests, real implementation status | Project Atlas |
| Execution and validation | Active focus, phases, measurements, handoffs, decisions, backlog | Working roadmap and agent coordination |

**The plan says what the ecosystem should become; Atlas says what is actually true about the
projects.** Atlas must understand the plan and keep comparing it with reality. Atlas is a coherent
multi-level *view* on the one shared knowledge index (§5.0 item 2), not another database or memory.
PLAN.md is a blueprint for an intelligent, proactive, persistent research and engineering partner,
not a pile of enhancements; Atlas, shared memory, the consult loop, drives, outcome learning and
collaboration all sit inside it. Capabilities it already names beyond repo understanding: initiative
from drives; collaboration (when to ask whom); synthesis; self-examination; learning from outcomes;
usability; evidence of benefit (E0, E1).

### 8.2 Are the plans on GitHub?
Conversation's finding (2026-12-06): neither public repo (ICE, RepoIntel) contains PLAN.md,
HANDOFF.md or MASTER_DIRECTIVE.md; PLAN §3 issue 14 lists "a private GitHub repo for `docs/`" as an
open user-side item; no recorded decision says never to push them. Reasons not to put the
unredacted plan in a public code repo: personal priorities, internal strategy, local Windows paths,
DB and operational details, unfinished decisions (assessment, not a decision).
**Repo check:** `docs/` is a local git repository with **no remote** (2026-12-07), so the plans are
versioned locally only. Still the user's call.

Proposed private workspace repo layout: `PLAN.md` (vision, principles, roadmap) ·
`MASTER_DIRECTIVE.md` (research rules) · `HANDOFF.md` (current work, continuity) · `projects/ICE.md`,
`projects/RepoIntel.md`, `projects/Dhriti.md` (per-project objectives and status) · `decisions/` ·
`archive/`. Public repos keep implementation, technical docs and sanitised roadmaps; the private plan
stays the authoritative cross-project direction; later ICE ingests and maintains it and PLAN.md
becomes a human-readable view (PLAN §6, dogfooding row).

---

## 9. What the ecosystem adds for Claude and for small free models

### 9.1 Recursive improvement loop on its own repos
ICE knows goals, history, hypotheses and limits → RepoIntel examines code (architecture,
dependencies, symbols, tests, changes) → ICE finds problems and opportunities (contradictions,
missing capabilities, inefficient mechanisms, open questions) → research, challenge, propose (Claude,
papers, outside repos, experiments) → test, measure, approve (benchmarks, independent verification,
human approval) → update code, memory, understanding (re-index, ICE evaluates what changed and what
it learned) → again. Example: self-exam produces doubts but can't tell which are relevant → RepoIntel
inspects → ICE links to earlier evaluations → researches alternatives → asks Claude → proposes,
tests, measures whole-system effect → re-examines the improved version. Boundary: it improves
software, procedures, memory, questions and orchestration, **not model weights**; propose → measure →
user approves (PLAN §1.9).

### 9.2 What it brings to Claude
Ordinary session: "look at this repo, how can we improve it?" → suggestions from the context in
reach. With a mature ICE that has been observing, Claude gets something like:
> I noticed these three mechanisms don't exchange outcome information, which caused repeated work. I
> found a related approach in another repository, but our architecture has an advantage that could
> make a different implementation better. Here is the evidence, two possible explanations, and the
> experiment that would tell them apart. Can you investigate?
That is the result of another system's persistent investigation, not just repo context (PLAN §6 role
split: ICE observes and initiates; strong models go deep on the best leads). Limit: ICE cannot wake
Claude or Antigravity; it prepares requests, briefings and help-wanted items for the next session —
hence the SessionStart hook and a persistent request queue.

### 9.3 Small free models: system-level leverage
| Without the ecosystem | With it |
|---|---|
| Generic question | Specific, evidence-backed question |
| Limited context | Relevant history and architecture |
| No persistent memory | Earlier insights and failed attempts |
| Guessing about implementation | RepoIntel supplies code evidence |
| Self-grading | Independent verification |
| One answer | Competing explanations and tests |
| No learning from outcome | Outcome stored for future decisions |
Give a small model a well-built question, the relevant code and architecture, goals and constraints,
past investigations, a structured process, tools and an independent check, and it can produce much
more useful results. That does not make it intrinsically smarter; it uses its capability better.
Small models can still produce nonsense or miss subtle links, so referee and evidence rules stay
essential.

Common-sense example: "automatically delete old project data to save storage". A generic model talks
implementation and efficiency. ICE asks: what if it holds unresolved investigative evidence? another
mechanism still references it? the user needs history to understand a regression? consistent with
memory-retention requirements? would archiving be safer? — then checks dependencies via RepoIntel,
compares with constraints, asks the user about open preferences. Contextual, operational common sense.
No architecture guarantees human-level common sense.

### 9.4 Pieces only work connected
| Capability | Contributes to the others |
|---|---|
| Project Atlas | Shared understanding of the whole project |
| Persistent memory | Historical context and lessons |
| RepoIntel | Grounding in the real implementation |
| Curiosity and drives | Reasons to investigate |
| Common-sense questioning | Practical unknowns |
| Goal critique | Stops harmful or misguided direction |
| Research discovery | Outside knowledge |
| Synthesis | Outside ideas + internal knowledge |
| Claude integration | Deeper reasoning and implementation |
| Outcome ledger | Which actions helped |
| Self-examination | Weaknesses in its own reasoning and code |
| Human approval | Keeps important decisions with the user |
E.g. curiosity uses the project model to spot an opportunity, research to investigate it, RepoIntel
to check reality, Claude for depth, the ledger to learn if it was worth it.

Three stages: **today** — promising mechanisms, some integrated, much validation and integration
left; **mature** — mechanisms cooperate on shared memory and evidence, proven on real projects;
**ideal** — a persistent engineering and research ecosystem that understands projects, notices
what's missing, initiates, learns from outcomes, works with strong models and improves its own
procedures and software under approval. Compounding loop: *better understanding → better questions
→ better investigations → better decisions → better software → better understanding.*

---

## 10. Portfolio, teaching and personal growth

**Portfolio.** A system that understands a large repo and its architecture; keeps context,
decisions, mistakes and open questions across sessions; finds contradictions between docs, code,
tests and goals; challenges decisions; investigates, finds research and synthesises from other
projects; collaborates with coding agents and developers; learns which approaches work; respects cost
limits, evidence requirements and approval safeguards. Shows architecture, AI engineering, retrieval,
agent orchestration, knowledge management, evaluation, product thinking and integration. What makes
it credible is **proof**: working demo, repeatable evaluations (E0, E1), real users, measured gains.

**Teaching (in the design, PLAN §5 B and §9):**
- *ICE teaches the developer.* "I think the cache causes this bug" → why do you suspect it? what
  evidence? what would you see if it weren't the cache? which experiment separates the explanations?
  Builds reasoning, not just answers; also for the user's own questions when they "can't think
  clearly".
- *ICE teaches itself.* ICE is the student: "does falsification actually feed back into hypothesis
  confidence? show me where", answers checked against RepoIntel, tests and evidence.

| Situation | How it helps |
|---|---|
| Learning something new | Explains concepts, asks questions, checks understanding |
| Joining an unfamiliar project | RepoIntel maps code; ICE explains purpose, architecture, decisions, open problems |
| Solving hard problems | Hypotheses, missing evidence, discriminating tests |
| Engineering decisions | Challenges assumptions, compares alternatives, keeps the reasoning |
| Growing professionally | Papers, other implementations, synthesising new techniques |
Accumulates: architectural understanding; decision history and reasons; what succeeded and failed;
debugging and investigation habits; techniques from other fields; understanding of one's own projects
and working patterns. A coding assistant helps finish a task; this could help someone get better at
future tasks. It won't make anyone a great engineer by itself; the models don't get smarter, the
procedures, questions and memory do.

| Area | Potential benefit |
|---|---|
| Portfolio | Advanced AI and software engineering shown |
| Professional work | Onboarding, investigation, architecture, development |
| Personal growth | Understanding, reasoning, research, problem solving |
Potential, not demonstrated. Advice: don't build it to impress employers; build it so the developer
really uses it to learn and deliver better software; then the portfolio shows something meaningful.

---

## 11. Product identity, completion and time estimates

**Age (public repo creation dates, as of 2026-12-06):** RepoIntel 2026-11-01 (~35 days), Dhriti
2026-11-17 (~19 days), ICE 2026-11-21 (~15 days). Creation dates, not when work began; ICE descends
from HARI. The documented integration push (2026-12-02 → 12-04) is days old: benchmarks and model
selection (12-02); learning infrastructure, outcome ledger, cross-project collaboration, self-exam,
recursive dogfooding (12-03); goal critique, practical questioning, autonomy, fixes, built-vs-proven
review (12-04). Plan status: Phase 0 partial; Phase 1 baselines outstanding; Phase 2 partly built,
not quality-validated; Phases 3–4 outstanding; Phase 5 deferred; active focus awaiting the user. A
completion percentage can't be computed (no task-level checklist). **The bottleneck is not inventing
mechanisms but proving the existing ones work together.**

**Estimates (ChatGPT's guesses, two versions given; assume one developer + coding agents, limited
budget; interruptions, hardware, free-tier limits and validation findings could extend them):**
| Version 1 | Estimate |
|---|---|
| First dependable end-to-end version (real project + goal → investigates, consults RepoIntel, keeps knowledge, useful findings, collaborates with an agent, measurable benefit) | 3–6 months from Dec 2026 |
| Reliable, regularly used companion (multiple projects, continuity, common sense, memory, recovery, teaching, real workflows) | 6–12 months |
| Broad version near the ideal (self-exam, cross-project learning, outside-repo synthesis, drives, orchestration, measured recursive improvement) | 12–24+ months |

| Version 2 (stages, can overlap) | Estimate |
|---|---|
| Reliable foundation: fix integration gaps, trustworthy baselines, validate existing mechanisms | 2–6 weeks |
| Coherent loop: noticing, memory, questioning, investigation, synthesis, action, learning connected | 1–3 months |
| Useful real-world system shown on Dhriti and other projects | +2–4 months |
| Mature self-improving workflow: stress, self-exam, self-repair, controlled self-dogfooding, strong evals | +3–9 months |
| Broader ideal ecosystem | ongoing |
Summary: useful version in a few months; credible mature companion 6–18 months; the ideal has no
end date. A useful version should come long before the ideal one. PLAN §9's "2–3 months of real use"
figures are guesses to replace with measurements, not deadlines.

**Defined end?** Milestones yes, intellectual end no: **a bounded core with an expandable
intelligence platform around it.** "ICE v1 is complete and reliably useful" should be sayable; "ICE
can never improve again" need not be. PLAN §1.9 already defines the initial end state and limits.
Later additions: better teaching and mentorship; reasoning and synthesis; new languages and analysis;
more research sources; project and architecture understanding; new model integrations; cross-project
learning; more reliable self-improvement; new ways to examine real apps and user workflows. Danger:
a system that can always add a capability can become bloated, unfocused and unvalidatable; safeguard
= pull by real goals, measure, keep or remove (PLAN §2.3).

**Permanent purpose (proposed):** *help people and intelligent agents understand, investigate,
improve and maintain complex projects, while learning from the outcomes of that work.* Everything
else is expandable if it serves that.

**Is it a product?** Today: an experimental developer intelligence platform. Identities: RepoIntel —
repository intelligence, potential standalone tool for developers and coding agents; ICE —
investigation and engineering intelligence, potential AI engineering companion; the combination — a
developer intelligence platform; also a professional companion, an agent collaboration platform, and
a research and experimentation platform. A product needn't be one app with fixed buttons or a pricing
page; it can be a daily tool, open source, internal or commercial. First test: does it reliably
solve real problems for its users. Technically interesting ≠ used (the `adopted` status; Dhriti is
built but unused). For others it would also need reliable setup, docs, security, data controls,
understandable workflows, a clear audience. Its capability space is wider than a bounded product
(own repo, team products, unfamiliar OSS, research, new products, itself, other agents' work), but
resist supporting every use case before the first one is excellent; Dhriti's value is being a real
target.

**Two definitions of completion (proposed):**
- **Definition A — successful product:** a developer can rely on it in real work: it understands
  their project, keeps continuity, finds important problems, answers useful questions, challenges bad
  decisions, helps investigate, delivers measurable improvements, and is reliable enough to be part
  of the normal workflow.
- **Definition B — architectural ideal:** a persistent engineering and research companion that
  understands multiple projects, initiates valuable investigations, synthesises outside knowledge,
  works with strong and weak models, teaches its developer, evaluates itself and improves its
  procedures through measured outcomes.
A gives something finished and demonstrable; B gives room to grow. Danger: years of adding
mechanisms without showing everyday work got better. Best milestone: **when the developer finds it
hard to imagine complex project work without ICE's accumulated understanding.** Completion = a
dependable platform that can keep growing without losing its purpose, where every new capability
must show it makes the ecosystem better. The developer doesn't have to finish ICE to benefit: an early
version can already examine the code, keep decisions, find contradictions and prepare briefings.

---

## 12. Repo check: claims in the conversation vs the code (2026-12-07)

| Claim in the conversation | Verified state |
|---|---|
| `intent_profile()` with 8 dimensions in `goals.py` | Yes, `goals.py:914` |
| `commonsense_workflow_probe()` in `collaboration.py`, stores `open_question` with `origin=ice_proposal` | Yes, `collaboration.py:576`; writes via `case_engine` |
| Probe needs a repo, autonomy 2, re-index or event count | Yes, `autopilot.py:529-533` (re-index or +8 events) |
| `critique_goal()` with 4 verdicts, downgrade active → exploring | Yes, `goals.py:1496`, downgrade at `:1619` (not for `developer_confirmed`) |
| MCP `ice_create_goal` auto-critiques; base `create_goal` doesn't | Yes, `tools_registry.py:128,160` (`skip_critique`); `goals.py:178` has no critique call |
| No goal origin for an external LLM; default `developer_statement` | Yes, origins at `goals.py:22-26,66`; default at `:183` |
| Briefing has no open-questions section | Yes, `build_case_briefing` returns found / unsure / needs_you only |
| `ice_commonsense_probe`, `ice_critique_goal`, `ice_case_briefing` exist as MCP tools | Yes (`tools_registry.py`) |
| Agent notes exist | Yes, `record_agent_note`, kinds only `decision`, `dead_end`, `help_request` (`collaboration.py:27`); no `finding`, `disagreement`, `verified`, `unverified_claim` kinds |
| `ice_dev_*` tools | Do not exist (proposed) |
| A living project model / Atlas | Does not exist; RepoIntel `get_architecture_summary` is counts + most-connected |
| SessionStart briefing hook | Exists: `.claude/settings.local.json` → `scripts/session_briefing.py` |
| Dogfooding case | Exists: `case_dff5b10f54da` (PLAN §3) |
| Plans not on GitHub | `docs/` is a local git repo with no remote |

---

## Appendix A. Proposed MCP tools and records (none exist yet)

| Proposed tool | Purpose |
|---|---|
| `ice_dev_session_start` | Load objectives, current state, outstanding work, role reminder |
| `ice_dev_context` | Relevant architectural and historical context for the task |
| `ice_dev_review` | ICE evaluates a proposal, implementation or finding |
| `ice_dev_record_finding` | Store an independently found issue with evidence |
| `ice_dev_record_decision` | Keep a technical decision and its rationale |
| `ice_dev_verify_capability` | Check a capability against its intended behaviour |
| `ice_dev_session_end` | Record results, prepare the handoff |
Also proposed elsewhere: a question queue (§5.4), the question record (§5.5), the capability
evaluation record (§4.9), the agent report (§4.9), the development evidence chain (§4.9), and goal
provenance fields (creator, information source, inferred/proposed/confirmed, user accepted) (§5.3).
Before building any of these, extend the existing `record_agent_note`, `build_case_briefing`,
outcome ledger and §5.0 queue rather than adding parallel stores (PLAN §2.4, §5.0).

## Appendix B. Page-to-section coverage map

| PDF pages | Content | Section here |
|---|---|---|
| 1–7, 110–111, 141–143 | User's messages (dogfooding, master plan, HARI; the long one appears 3×) | §1 |
| 7–10, 143–144 | Master plan restated, Hari README, stages | §2.1–2.3 |
| 11–18 | Claude user+developer, curiosity example, protocol, active-agent awareness, token risks, measures | §4.1–4.4, §4.13 |
| 19–21 | A/B/C experiment; HARI ambition table | §4.13, §3.4 |
| 21–28 | HARI inherits, recursive HARI loop, big project, 5 conditions, capability transfer | §2.3–2.8 |
| 28–34 | Did cognitive architecture help | §3 |
| 34–44 | Common sense, existing mechanisms, gaps, Proactive Inquiry Engine, priorities | §5.1–5.4 |
| 44–54 | Whole-repo understanding, Living Project Model, Project Observer | §7 |
| 54–58 | Where PLAN.md fits, GitHub, private repo layout | §8 |
| 58–62 | Portfolio, teaching | §10 |
| 62–68 | Recursive improvement, what it brings Claude, small models, connecting pieces | §9 |
| 68–85 | Practical Common Sense specification | §5.5 |
| 85–96 | Situated Reasoning Engine | §6 |
| 96–110 | Age, estimates, end, product, definitions A/B, dogfooding self | §11, §4.14 |
| 111–121 | Dogfooding loop, ICE judges Claude, verification layers, work requests, contract | §4.3, §4.7–4.11 |
| 121–141 | Dogfooding (second and third answers): roles, Development Mode, tools, accountability, briefing, protocol, token savings, priorities | §4.2–4.6, §4.9–4.14, App. A |
| 144–155 | Stages again, Claude's two roles, event table, acceleration tables, self-confirming loop, levels of trust, risks, final assessment | §2.1, §2.7–2.8, §4.2, §4.3 C, §4.6, §4.10, §4.13 |
