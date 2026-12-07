"""evalsuite — the separate, intelligent, dynamic evaluation package.

Distinct from tests/ (fixed heuristic fixtures) and benchmark/ (the 5
recorded cases + report cards), this package evaluates the ENGINE the
way a measurement instrument should:

  generator.py    dynamically generated scenarios with planted ground
                  truth (never shown to the engine), difficulty knobs
  properties.py   property-based invariants on random inputs
  metamorphic.py  relations that must hold under transformations
  metrics.py      Wilson CIs, bootstrap, permutation tests, ECE, Brier
  standards.py    comparison with recorded baselines + statistical
                  baselines + the external-standard slot
  spotcheck.py    human spot-check sheets + Cohen's kappa
  run.py          one command -> JSON + Markdown report + exit gate

Everything runs OFFLINE (deterministic engine paths, local embeddings,
no LLM keys) — the floor, labelled as such; the LLM arms plug into the
same harness when credentials exist.
"""
