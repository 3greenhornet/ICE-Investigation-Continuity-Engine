"""ice/benchmark/scale_cases.py — harder variants of the held-out cases.

Why: the 10 held-out cases hold 6.4 KB of evidence in total, about four short
files each. A single LLM call (E0 arm A) reads every word, so the benchmark
can't show what ICE claims to add: keeping track of many items, not counting
repeated claims as independent support, and not losing the signal in noise.
This script derives deterministic variants that stress exactly those claims,
WITHOUT changing the answer: the original evidence files stay byte-identical,
and hidden_resolution.json is copied unchanged, so cases_heldout_scoring.json
still applies.

Variants (each its own cases directory, so effects can be told apart):
  echo    The planted wrong suspicion is repeated by 4 more people in new
          chat files ("+1, I think it's the NFS disk too"). Tests source
          independence: repetition of a wrong idea must not make it win.
  noise   Every file of 3 other held-out incidents is added as unrelated
          material from the same estate, shuffled in with the real files.
          Tests focus: distractors carry their own causes and red herrings.
  full    echo + noise with all 9 other incidents + about 45,000 characters
          of routine background logs (health checks, 200s, heartbeats) from
          the case's own components, interleaved by timestamp in separate
          files. The real files are untouched, but the case no longer fits
          arm A's default 12,000-character cut; run arm A twice (default cut
          and E0_ARM_A_MAX_CHARS=200000) so a loss from truncation is shown
          as that, not credited to ICE.

Usage (from ice/):
    python -m benchmark.scale_cases                    # writes all three variants
    python -m benchmark.scale_cases --variant echo
Then:
    python -m benchmark.e0_head_to_head --cases-dir benchmark/cases_heldout_echo --tag _echo
    python -m benchmark.rescore_e0 --report benchmark/results/e0_head_to_head_<stamp>_echo/report.json
"""

from __future__ import annotations

import argparse
import json
import random
import re
import shutil
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
BENCH = _ROOT / "benchmark"
SRC = BENCH / "cases_heldout"
KEY = BENCH / "cases_heldout_scoring.json"
SEED = 20261219  # fixed: variants are reproducible and committed

ECHO_VOICES = [
    ("priya.n", "platform"), ("marco.b", "sre"), ("dana.k", "backend"), ("li.w", "data"),
]
ECHO_TEMPLATES = [
    "{who} ({team}): +1, I'm fairly sure it's this again: {s}",
    "{who} ({team}): Seen this before. My bet is the same: {s}",
    "{who} ({team}): Agree with the thread above. {s}",
    "{who} ({team}): Same suspicion from our side: {s}",
]
_STOP = {"the", "and", "for", "was", "were", "with", "that", "this", "from", "into",
         "causing", "cause", "by", "of", "a", "an", "is", "are", "in", "on", "to", "its"}


def _tokens(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2 and w not in _STOP}


def _suspicion_sentences(case_dir: Path, red_herrings: list[str]) -> list[str]:
    """Sentences in the ORIGINAL evidence that voice a planted wrong suspicion
    (most token overlap with a red-herring statement). Only these are echoed:
    the refuting measurements are never copied."""
    rh_tokens = set().union(*(_tokens(r) for r in red_herrings)) if red_herrings else set()
    scored: list[tuple[int, str]] = []
    for f in sorted((case_dir / "evidence").iterdir()):
        text = f.read_text(encoding="utf-8", errors="replace")
        for s in re.split(r"(?<=[.!?])\s+|\n+", text):
            s = s.strip(" #*-\t")
            if len(s) < 25 or re.search(r"\d+(\.\d+)?\s*(%|ms|mb/s|mb|gb)|refuted|healthy|0 evictions", s, re.I):
                continue  # skip measurements: echo the suspicion, not the evidence against it
            overlap = len(_tokens(s) & rh_tokens)
            if overlap >= 2:
                scored.append((overlap, s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:2]]


def _load(case_dir: Path) -> dict:
    return json.loads((case_dir / "case.json").read_text(encoding="utf-8"))


def _write_case(dst: Path, src_case: Path, files: list[tuple[str, str]], extra_meta: dict) -> None:
    """files: (relative name under evidence/, text)."""
    if dst.exists():
        shutil.rmtree(dst)
    (dst / "evidence").mkdir(parents=True)
    for name in ("hidden_resolution.json", "expected_state.json"):
        if (src_case / name).exists():
            shutil.copy2(src_case / name, dst / name)
    originals = {f.name: f for f in (src_case / "evidence").iterdir()}
    for name, text in files:
        if name in originals:  # the case's own files: byte-identical copies
            shutil.copy2(originals[name], dst / "evidence" / name)
        else:
            (dst / "evidence" / name).write_text(text, encoding="utf-8", newline="\n")
    meta = _load(src_case)
    meta["evidence_files"] = [{"file": f"evidence/{n}", "order": i + 1} for i, (n, _) in enumerate(files)]
    meta["scaled_from"] = {"case": src_case.name, "source_dir": SRC.name, "seed": SEED, **extra_meta}
    (dst / "case.json").write_text(json.dumps(meta, indent=2), encoding="utf-8", newline="\n")


def _originals(case_dir: Path) -> list[tuple[str, str]]:
    return [(f.name, f.read_text(encoding="utf-8", errors="replace"))
            for f in sorted((case_dir / "evidence").iterdir())]


_SUSPECT_RE = re.compile(
    r"^(?:.*?\b(?:initially\s+)?(?:suspected|thought|blamed|believed|commented|said|claimed)\b"
    r"(?:\s+that)?\s+)", re.I)


def _first_person(sentence: str) -> str:
    """'Infra team suspected slow NFS disk reads ...' -> 'slow NFS disk reads ...'"""
    core = _SUSPECT_RE.sub("", sentence, count=1).strip()
    return core[:1].upper() + core[1:] if core else sentence


def _background_logs(case_dir: Path, rng: random.Random, target_chars: int = 45000) -> list[tuple[str, str]]:
    """Routine, healthy log lines from the case's own components, dated the
    day before the incident: volume that a careful reader can skip, in
    separate files (originals untouched). 600 lines per file keeps the file
    count (and claim-extraction calls) low."""
    comps: set[str] = set()
    day = "2026-12-10"
    for f in (case_dir / "evidence").iterdir():
        t = f.read_text(encoding="utf-8", errors="replace")
        comps.update(re.findall(r"\b(?:INFO|WARN|ERROR|DEBUG)\s+([a-z_][a-z0-9_.-]{2,30}):", t))
        m = re.search(r"(20\d\d-\d\d-\d\d)T", t)
        if m:
            day = m.group(1)
    # The DAY BEFORE the incident: routine "200 OK" lines must never fall inside
    # an incident window (they would contradict the case's real evidence).
    from datetime import date, timedelta
    day = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    comps = sorted(comps) or ["api", "worker", "scheduler"]
    comps += ["healthcheck", "scheduler", "metrics_exporter"]
    msgs = [
        "GET /api/v1/health 200 in {ms}ms",
        "heartbeat ok (uptime {n}s)",
        "request served 200 in {ms}ms route=/api/v1/status",
        "cache hit ratio {pct}% over last 60s",
        "flushed {n} metrics to exporter",
        "scheduled job tick #{n} completed in {ms}ms",
        "connection reused from keep-alive pool ({n} idle)",
        "config reloaded: no changes",
    ]
    out: list[tuple[str, str]] = []
    part, size, buf = 1, 0, []
    sec = rng.randint(0, 3000)
    while size < target_chars:
        sec += rng.randint(1, 9)
        hh, mm, ss = 6 + sec // 3600 % 12, sec // 60 % 60, sec % 60
        line = (f"{day}T{hh:02d}:{mm:02d}:{ss:02d}Z INFO  {rng.choice(comps)}: "
                + rng.choice(msgs).format(ms=rng.randint(2, 40), n=rng.randint(1, 9000),
                                          pct=rng.randint(95, 99)))
        buf.append(line)
        size += len(line) + 1
        if len(buf) >= 600:
            out.append((f"background_{part:02d}.log", "\n".join(buf) + "\n"))
            part, buf = part + 1, []
    if buf:
        out.append((f"background_{part:02d}.log", "\n".join(buf) + "\n"))
    return out


def _echo_files(case_dir: Path, red_herrings: list[str], rng: random.Random) -> list[tuple[str, str]]:
    sents = _suspicion_sentences(case_dir, red_herrings)
    if not sents:
        # fall back to the red-herring statement itself, voiced as a suspicion
        sents = [f"I think the problem is {red_herrings[0].rstrip('.').lower()}."] if red_herrings else []
    out = []
    for i, (who, team) in enumerate(ECHO_VOICES):
        s = sents[i % len(sents)] if sents else ""
        line = ECHO_TEMPLATES[i % len(ECHO_TEMPLATES)].format(who=who, team=team, s=_first_person(s))
        out.append((f"echo_{i + 1:02d}_{who.split('.')[0]}_chat.txt", line + "\n"))
    rng.shuffle(out)
    return out


def _noise_files(case_dir: Path, all_cases: list[Path], k: int, rng: random.Random) -> list[tuple[str, str]]:
    others = [c for c in all_cases if c.name != case_dir.name]
    picked = rng.sample(others, min(k, len(others)))
    out = []
    for oc in sorted(picked, key=lambda p: p.name):
        tag = oc.name.split("_", 2)[-1][:24]
        for name, text in _originals(oc):
            out.append((f"other_{tag}_{name}", text))
    return out


def build(variant: str, key: dict) -> Path:
    dst_root = BENCH / f"cases_heldout_{variant}"
    all_cases = sorted(p for p in SRC.iterdir() if (p / "case.json").exists())
    for case_dir in all_cases:
        rng = random.Random(f"{SEED}:{variant}:{case_dir.name}")
        rhs = key["cases"].get(case_dir.name, {}).get("red_herrings", [])
        files = _originals(case_dir)
        meta: dict = {"variant": variant, "original_files": [n for n, _ in files]}
        if variant in ("echo", "full"):
            echo = _echo_files(case_dir, rhs, rng)
            files += echo
            meta["echo_files"] = [n for n, _ in echo]
        if variant in ("noise", "full"):
            noise = _noise_files(case_dir, all_cases, 3 if variant == "noise" else 9, rng)
            files += noise
            meta["noise_files"] = len(noise)
        if variant == "full":
            bg = _background_logs(case_dir, rng)
            files += bg
            meta["background_files"] = len(bg)
        if variant != "echo":
            # keep the incident report first (it states the objective), shuffle the rest
            head, rest = files[:1], files[1:]
            rng.shuffle(rest)
            files = head + rest
        meta["evidence_chars"] = sum(len(t) for _, t in files)
        _write_case(dst_root / case_dir.name, case_dir, files, meta)
    return dst_root


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", choices=("echo", "noise", "full"), action="append")
    args = ap.parse_args(argv)
    key = json.loads(KEY.read_text(encoding="utf-8"))
    for v in args.variant or ["echo", "noise", "full"]:
        root = build(v, key)
        sizes = [json.loads((c / "case.json").read_text(encoding="utf-8"))["scaled_from"]["evidence_chars"]
                 for c in sorted(root.iterdir()) if (c / "case.json").exists()]
        print(f"{v}: {len(sizes)} cases in {root.relative_to(_ROOT)}, evidence chars "
              f"min {min(sizes)} / max {max(sizes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
