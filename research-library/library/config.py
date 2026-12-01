"""Paths and settings. Everything the library writes lives under LIBRARY_HOME
(default: research-library/data inside the workspace). Source folders listed
in LIBRARY_SOURCES are only ever READ (they may be outside the workspace)."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
# The library lives inside the ICE repository (ICE-improved/research-library); the workspace
# is the first parent folder that holds the sibling RepoIntel checkout.
WORKSPACE = next((p for p in PROJECT.parents if (p / "repointel-ai-2").is_dir()), PROJECT.parent)


def _env_files() -> None:
    """Load KEY=VALUE files (LLM keys, OPENALEX_API_KEY) without overriding the
    environment; default: the sibling RepoIntel .env (read, never copied)."""
    raw = os.getenv("LIBRARY_ENV_FILES") or str(WORKSPACE / "repointel-ai-2" / ".env")
    for part in raw.replace(",", ";").split(";"):
        p = Path(part.strip())
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


_env_files()

HOME = Path(os.getenv("LIBRARY_HOME", str(PROJECT / "data")))
DB_PATH = Path(os.getenv("LIBRARY_DB", str(HOME / "library.db")))
INBOX = HOME / "inbox"
DOWNLOADS = HOME / "downloads"
# Read-only source folders (";" separated). Example: your papers folder.
SOURCES = [Path(s.strip()) for s in os.getenv("LIBRARY_SOURCES", "").split(";") if s.strip()]
MAX_PDF_MB = float(os.getenv("LIBRARY_MAX_PDF_MB", "60"))
CHUNK_CHARS = int(os.getenv("LIBRARY_CHUNK_CHARS", "1800"))


def ensure_dirs() -> None:
    for d in (HOME, INBOX, DOWNLOADS):
        d.mkdir(parents=True, exist_ok=True)
