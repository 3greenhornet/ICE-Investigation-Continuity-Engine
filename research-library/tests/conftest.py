import os
import sys
import tempfile
from pathlib import Path

# Every test run gets its own library home: the real data/library.db is never touched.
_HOME = tempfile.mkdtemp(prefix="library-test-")
os.environ["LIBRARY_HOME"] = _HOME
os.environ["LIBRARY_DB"] = str(Path(_HOME) / "library.db")
os.environ["LIBRARY_SOURCES"] = ""
os.environ["LIBRARY_ENV_FILES"] = str(Path(_HOME) / "no.env")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
