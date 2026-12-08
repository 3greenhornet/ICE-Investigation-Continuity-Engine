# E0 head-to-head — what each layer adds (PR-1 item 4)

Ran at 2026-12-08T01:44:57.303698+00:00 · 5 cases · 21440.1s

| Arm | Leading hit | Top-3 hit |
|---|---|---|
| A · model alone (naive/LLM) | 1.00 | 1.00 |
| B · +RepoIntel (mock offline) | 0.20 | 0.80 |
| C · full ICE | 0.00 | 0.60 |

**Engine added value vs naive**: leading -1.00, top-3 -0.40.

**RepoIntel added value vs ICE** (offline mock — expected 0): leading +0.20, top-3 +0.20. offline the RepoIntel provider is the empty mock; a non-zero delta needs the live port (recorded honestly)

Per-case detail in report.json. Arm A's path per case is recorded (`deterministic_naive` vs `llm`) — an LLM-armed run needs provider keys and is the live version of this harness.