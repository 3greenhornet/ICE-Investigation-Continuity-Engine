# E0 head-to-head — what each layer adds (PR-1 item 4)

Ran at 2026-12-09T10:07:35.696591+00:00 · 5 cases · 1457.3s

| Arm | Leading hit | Top-3 hit |
|---|---|---|
| A · model alone (naive/LLM) | 1.00 | 1.00 |
| B · +RepoIntel (mock offline) | 0.60 | 0.80 |
| C · full ICE | 0.40 | 0.80 |

**Engine added value vs naive**: leading -0.60, top-3 -0.20.

**RepoIntel added value vs ICE** (offline mock — expected 0): leading +0.20, top-3 +0.00. offline the RepoIntel provider is the empty mock; a non-zero delta needs the live port (recorded honestly)

Per-case detail in report.json. Arm A's path per case is recorded (`deterministic_naive` vs `llm`) — an LLM-armed run needs provider keys and is the live version of this harness.