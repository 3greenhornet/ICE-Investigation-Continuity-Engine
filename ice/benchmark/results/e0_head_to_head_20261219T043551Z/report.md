# E0 head-to-head — what each layer adds (PR-1 item 4)

Ran at 2026-12-19T04:35:51.355268+00:00 · 10 cases · 970.3s

| Arm | Leading hit | Top-3 hit |
|---|---|---|
| A · model alone (naive/LLM) | 0.00 | 0.00 |
| B · +RepoIntel (mock offline) | 0.00 | 0.00 |
| C · full ICE | 0.70 | 1.00 |

**Engine added value vs naive**: leading +0.70, top-3 +1.00.

**RepoIntel added value vs ICE** (offline mock — expected 0): leading -0.70, top-3 -1.00. offline the RepoIntel provider is the empty mock; a non-zero delta needs the live port (recorded honestly)

Per-case detail in report.json. Arm A's path per case is recorded (`deterministic_naive` vs `llm`) — an LLM-armed run needs provider keys and is the live version of this harness.