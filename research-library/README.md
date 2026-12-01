# Research library

A local library of research papers that ICE, RepoIntel and coding agents
(Claude Code, Antigravity) consult **before** searching the web. It keeps what
an expert keeps from a paper: the reusable mechanisms, with formulas, page
references and a starting-point code sketch.

## Why a separate service

PDF parsing and embeddings are heavy and run in batches; ICE and RepoIntel
answer requests. Keeping the library apart keeps both lean. It owns one SQLite
file (`data/library.db`); ICE reads it through `case_engine/library_client.py`.

## What it does

| Step | How | Notes |
|---|---|---|
| Ingest | `pymupdf4llm` turns each PDF into page-tagged Markdown, then sections, then chunks | Sources in `LIBRARY_SOURCES` are only read. Copies are detected by file hash and by DOI. References and back matter are not indexed |
| Enrich | OpenAlex: DOI, year, venue, field, citations, open-access PDF, cited works | `OPENALEX_API_KEY` gives a private quota. A title match is accepted only if it is close enough |
| Mechanisms | One LLM call per paper over its method sections | Card kinds: algorithm, model, design principle, measurement, empirical finding. Each card carries formulas in LaTeX with a page number (`reconstructed` = check that page), variables, assumptions, evidence, limitations, what transfers, inversions, and a syntax-checked (untested) Python sketch |
| Search | SQLite FTS5 (BM25), fused with local `bge` embeddings when they exist | `python -m library embed` adds embeddings (slow on CPU) |
| Acquisition | Cited works ranked by distinct co-citation, relevance to your interests (`LIBRARY_INTERESTS`, e.g. a research board), citations and recency | **Nothing downloads without your yes.** Approved open-access PDFs come only from the URL OpenAlex reports, must start with `%PDF`, and are size-capped. Closed papers become "needs you" requests: save the PDF into `data/inbox/` and the next ingest picks it up |
| Diversity (`library/diversity.py`) | The suggested queue comes in two labelled lanes. **Near**: the ranking above, DPP-diversified. **Far** (exploration): structural match to your library's domain-stripped mechanism facets × novelty (subfield you do not have, low topical similarity), scaled by a Thompson draw per subfield and chosen by a DPP conditioned on the near picks | `LIBRARY_EXPLORE_SHARE` (0.6 in `EXPERIMENT_MODE`, the default; 0.25 quiet) and `LIBRARY_DPP_LAMBDA`. Every item says which lane picked it and why; the list, a near-only baseline and the library itself get a diversity score (Gini–Simpson over subfields, intra-list diversity). Approve/reject trains subfield arms and `lane:near` / `lane:far` arms (`explore_arms` table) |

## Use

```powershell
cd research-library      # inside the ICE repository
$env:LIBRARY_SOURCES = "C:\path\to\your\papers"
..\.venv\Scripts\python.exe -m library ingest          # extract + enrich + mechanisms (resumable)
..\.venv\Scripts\python.exe -m library search "topic switching with occasional far jumps"
..\.venv\Scripts\python.exe -m library queue            # papers worth getting in full (near + exploration lanes)
..\.venv\Scripts\python.exe -m library diversify        # backfill subfields from OpenAlex, rescore, library diversity
..\.venv\Scripts\python.exe -m library approve <id>     # your decision
..\.venv\Scripts\python.exe -m library fetch            # download approved open-access PDFs, ingest them
```

MCP (`.mcp.json` at the workspace root registers it as `research-library`):
`library_search`, `library_mechanism`, `library_paper`, `library_status`,
`library_queue`, `library_get_papers` (asks you in a dialog before any
download), `library_ingest`, and the resource `library://overview`.

## Tests

`..\.venv\Scripts\python.exe -m pytest tests -q`. Every run uses a temporary
library; the real `data/library.db` is never touched.

## Known limits

- Display equations and figure text are lossy in any text extractor. Formulas are
  reconstructions until checked on the cited page. Docling (MIT licence, heavier)
  would do better on formula-heavy papers if that is needed.
- Card quality follows the model that answered. With free-tier fallbacks, the
  "transfers" line can stay close to the paper's own domain.
- `pymupdf` / `pymupdf4llm` are AGPL-licensed: fine for personal research; check
  the licence before distributing.
