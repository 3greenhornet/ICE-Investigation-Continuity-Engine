"""Every event type passed literally to `_emit_event` must be in EVENT_TYPES (spec §7)."""
import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_every_emitted_event_type_is_registered():
    from case_engine import EVENT_TYPES

    root = Path(__file__).resolve().parents[2]
    unregistered: dict[str, list[str]] = {}
    for pkg in ("case_engine", "app"):
        for f in (root / pkg).rglob("*.py"):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or len(node.args) < 2:
                    continue
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                arg = node.args[1]
                if name == "_emit_event" and isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    if arg.value not in EVENT_TYPES:
                        unregistered.setdefault(arg.value, []).append(f"{f.name}:{node.lineno}")
    assert not unregistered, f"Register these in case_engine/__init__.py EVENT_TYPES: {unregistered}"
