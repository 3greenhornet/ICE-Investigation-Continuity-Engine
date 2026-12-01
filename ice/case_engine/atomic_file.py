"""Atomic JSON state files that survive Windows file locking.

os.replace() fails with PermissionError (WinError 5/32) while another process
(antivirus scan, search indexer, a concurrent reader) holds the target open.
Seen live on the fingerprint cache during a discovery run. Retry briefly
instead of failing the whole operation.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any


def replace_with_retry(tmp: Path, target: Path, attempts: int = 40, delay: float = 0.05) -> None:
    for i in range(attempts):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(delay)


def write_json(target: Path, data: Any, **dump_kwargs: Any) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.stem}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, **dump_kwargs), encoding="utf-8")
    replace_with_retry(tmp, target)
