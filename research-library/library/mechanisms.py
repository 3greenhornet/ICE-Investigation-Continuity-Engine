"""Mechanism extraction: what a domain expert would keep from a paper.

One LLM call per paper over its method-bearing sections (page-tagged). Each
mechanism card records what it computes or claims (domain-stripped), its
formulas reconstructed in LaTeX WITH the page to verify against, variables,
assumptions, complexity, limitations, which property transfers, ways to invert
or repurpose it, and a minimal Python sketch. The sketch is syntax-checked
(ast.parse) and labelled untested: it is a starting point, not a result.

Structural facets use the controlled vocabulary of Kulikowski (2026,
arXiv:2609.07595), the same as ICE's case_engine/fingerprint.py, so library
mechanisms and ICE problems are comparable.
"""
from __future__ import annotations

import ast
import re
from typing import Optional

from library.llm import call_json

_METHOD_HINT = re.compile(r"method|approach|model|algorithm|formulation|framework|theory|design|"
                          r"architecture|mechanism|objective|training|procedure|experiment|result|"
                          r"appendix|analysis|setup|definition|proposition|theorem", re.I)
_SKIP = re.compile(r"^(related work|introduction|conclusion|discussion|limitations|future work|"
                   r"acknowledg|references|ethics)", re.I)

_VOCAB = """STRUCTURE (one of): dense linear algebra; sparse linear algebra; spectral or transform; N-body or all-pairs;
structured grid; graph traversal; dynamic programming; backtracking or branch-and-bound; graphical models;
finite-state machine; other: <few words>; none.
DATA_OBJECT (one of): dense matrix or tensor; sparse matrix; grid or lattice; graph or network; point set;
sequence or time-series; tree or hierarchy; set or table; continuous function or field; none.
INFERENCE (one of): deterministic or closed-form; frequentist point estimate; Bayesian posterior; variational;
sampling or Monte-Carlo; bootstrap or resampling; optimization only; none.
PROBLEM_FORM (one of): estimation; prediction or classification; optimization; decision or test; search;
counting; simulation or generation; proof or characterization; control; ranking or retrieval."""

PROMPT = """You are reading a research paper the way a senior engineer who builds cognitive and AI systems
would: to keep the reusable mechanisms, not the story. The text below is page-tagged ([p.N]).

Extract up to {n} mechanisms the paper actually contains. A mechanism can be:
- algorithm (a procedure or computation), model (an equation or objective),
- design_principle (an architectural rule with a reason), measurement (a way to evaluate or score),
- empirical_finding (a tested effect that should shape a design).
Only what the paper states or uses; never invent. Skip a kind that is not present.

For each give:
name; kind;
summary: 2-4 sentences, DOMAIN-STRIPPED (no product/application words: say "an agent", "an item",
  "an observation"), what it computes or claims;
evidence: what supports it in the paper (experiment and its size/result, proof, ablation), or "none stated";
formulas: list of {{latex, meaning, page, verbatim}} -- reconstruct each key formula in LaTeX from the text;
  verbatim=true only if the formula is fully readable in the text, else false (it must be checked on that page);
variables: {{symbol: meaning}};
assumptions; complexity (time/memory if stated, else "not stated"); limitations;
transferable: which property makes it useful outside this paper's domain (one or two sentences);
inversions: 1-3 ways to invert, repurpose or combine it (e.g. use the penalty as a reward, run it on a
  different data object, swap what is optimised and what is constrained);
code: a minimal, dependency-light Python sketch (numpy allowed) of the core computation, <= 40 lines,
  with a docstring naming the paper's mechanism; "" for findings/principles that have no computation;
pages: list of page numbers the card is based on;
structure, data_object, inference, problem_form: one value each from these lists:
{vocab}

Also return the paper-level fingerprint:
paper_mechanism: 3-5 sentences, domain-stripped, of what the whole paper computes or establishes;
paper_domain: 3-8 words.

Return JSON: {{"mechanisms": [{{...}}], "paper_mechanism": "...", "paper_domain": "..."}}

TITLE: {title}

TEXT:
{text}"""


def method_text(chunks: list[dict], budget: int = 24000) -> str:
    """Method-bearing chunks first (by section title), page-tagged, within a budget."""
    ranked = sorted(chunks, key=lambda c: (0 if _METHOD_HINT.search(c.get("section") or "") else
                                           2 if _SKIP.match(c.get("section") or "") else 1, c.get("page_start") or 0))
    out, used = [], 0
    for c in ranked:
        piece = f"[p.{c.get('page_start')}] ## {c.get('section')}\n{c['text']}\n"
        if used + len(piece) > budget:
            continue
        out.append((c.get("page_start") or 0, piece))
        used += len(piece)
    return "\n".join(p for _, p in sorted(out))


def check_code(code: str) -> bool:
    if not code.strip():
        return False
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False


def _clean_card(c: dict, page_count: int) -> Optional[dict]:
    name = str(c.get("name") or "").strip()
    if not name:
        return None
    pages = [int(p) for p in (c.get("pages") or []) if str(p).isdigit() and 1 <= int(p) <= max(page_count, 1)]
    formulas = []
    for f in c.get("formulas") or []:
        if isinstance(f, dict) and str(f.get("latex") or "").strip():
            pg = f.get("page")
            formulas.append({"latex": str(f["latex"]).strip(), "meaning": str(f.get("meaning") or ""),
                             "page": int(pg) if str(pg).isdigit() else None,
                             "verbatim": bool(f.get("verbatim"))})
    code = str(c.get("code") or "").strip()
    code = re.sub(r"^```(?:python)?\s*|\s*```$", "", code)
    kind = str(c.get("kind") or "").strip().lower().replace(" ", "_")
    return {
        "name": name[:200], "kind": kind if kind in ("algorithm", "model", "design_principle", "measurement",
                                                     "empirical_finding") else "algorithm",
        "summary": str(c.get("summary") or "")[:2000], "evidence": str(c.get("evidence") or "")[:1200],
        "formulas": formulas[:12], "variables": c.get("variables") if isinstance(c.get("variables"), dict) else {},
        "assumptions": str(c.get("assumptions") or "")[:1200], "complexity": str(c.get("complexity") or "")[:400],
        "limitations": str(c.get("limitations") or "")[:1200], "transferable": str(c.get("transferable") or "")[:1200],
        "inversions": [str(x)[:400] for x in (c.get("inversions") or []) if str(x).strip()][:4],
        "code": code[:4000], "code_ok": check_code(code), "pages": pages,
        **{k: str(c.get(k) or "").strip().lower().rstrip(".")[:80]
           for k in ("structure", "data_object", "inference", "problem_form")},
    }


def extract(title: str, chunks: list[dict], page_count: int, n: int = 6) -> tuple[list[dict], dict, Optional[str]]:
    """(cards, paper fingerprint, model) for one paper; ([], {}, None) without an LLM."""
    text = method_text(chunks)
    if not text.strip():
        return [], {}, None
    out, model = call_json(PROMPT.format(n=n, vocab=_VOCAB, title=title or "(untitled)", text=text),
                           system="You extract reusable mechanisms from research papers. Return ONLY valid JSON.")
    if not out:
        return [], {}, None
    cards = [c for c in (_clean_card(x, page_count) for x in out.get("mechanisms") or [] if isinstance(x, dict)) if c]
    fp = {"MECHANISM": str(out.get("paper_mechanism") or ""), "DOMAIN": str(out.get("paper_domain") or "")}
    return cards, fp, model
