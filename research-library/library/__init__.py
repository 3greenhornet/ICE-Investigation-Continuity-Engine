"""Research library: ingest research papers, extract mechanisms (with formulas
and code sketches), search them locally, and queue promising papers for the
user to approve or download.

A separate service on purpose: PDF parsing and embeddings are heavy and run in
batches, and ICE, RepoIntel and coding agents all read the same library. ICE
reads its SQLite file read-only (case_engine/library_client.py), the same
pattern as RepoIntel's knowledge base.
"""

__version__ = "0.1.0"
