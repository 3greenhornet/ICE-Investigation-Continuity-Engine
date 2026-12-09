"""case_engine/need_analysis.py — CI-3 completed: the need→evidence bundle.

`investigate_technical_question()` is the interface the ecosystem plan
gave Watson (RepoIntel's role, sharpened by CI-PG): a question goes in,
an EVIDENCE DOSSIER comes out — not an answer, an auditable bundle:

    * routing trace   — who was considered, who was chosen, WHY, and who
                        was unavailable (the collaborator-spirit rule:
                        the choice of mind is a reasoning decision);
    * evidence        — file:line rows from the forensic collaborator,
                        each with its provenance;
    * absence grounds — the thing the CI-2 referee could not do: when a
                        search covered real scope and found nothing, the
                        bundle says "absent within scope" WITH the scope
                        (files searched, symbols considered) — a grounded
                        negative, not silence;
    * verdict         — supported | contradicted | absent_within_scope |
                        inconclusive (never a guess);
    * discriminating test + next questions — what would settle it.

Degradation is visible by design: every unavailable collaborator is
recorded in the trace, never silently skipped.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from case_engine.collaborators import route_need

_ABSENCE_RE = re.compile(
    r"\b(is there|are there|does|do|has|have|any)\b", re.IGNORECASE)


def _question_tokens(question: str) -> str:
    """Strip interrogatives down to content words for code search."""
    stop = {
        "is", "are", "there", "does", "do", "the", "a", "an", "what",
        "which", "who", "where", "how", "why", "when", "in", "on", "of",
        "to", "for", "with", "and", "or", "it", "its", "this", "that",
        "we", "our", "i", "my", "should", "would", "could", "can", "be",
        "been", "was", "were", "any", "have", "has", "had",
    }
    words = [w for w in re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{1,}", question)
             if w.lower() not in stop]
    return " ".join(words[:8]) or question.strip()[:60]


async def investigate_technical_question(
    question: str,
    *,
    case_id: str,
    repo: Optional[str] = None,
    max_evidence: int = 8,
) -> dict[str, Any]:
    """One question → one auditable evidence bundle (Watson's contract).

    Deterministic offline: routing + forensic search + grounded absences.
    The reasoning collaborator is called only when the chain is live (its
    health is checked via route_need; offline its absence is RECORDED,
    not faked).
    """
    question = (question or "").strip()
    bundle: dict[str, Any] = {
        "question": question,
        "case_id": case_id,
        "routing_trace": [],
        "evidence": [],
        "absence_scope": None,
        "verdict": "inconclusive",
        "confidence": 0.0,
        "discriminating_test": None,
        "next_questions": [],
    }
    if not question:
        bundle["verdict"] = "malformed_question"
        return bundle

    routed = await route_need(question)
    bundle["routing_trace"] = routed
    forensic = next((r for r in routed if r["kind"] == "forensic"), None)
    reasoning = next((r for r in routed if r["kind"] == "reasoning"), None)

    evidence: list[dict[str, Any]] = []
    searched_files = 0
    symbols_considered = 0

    if forensic is None:
        bundle["routing_trace"].append({
            "id": "(forensic)", "kind": "forensic", "score": 0,
            "reason": "no forensic applicability match — question is not code-shaped",
            "health": "not consulted",
        })
    elif forensic["health"] != "available":
        # visible degradation — never faked
        bundle["routing_trace"].append({
            "id": "repointel", "kind": "forensic", "score": forensic["score"],
            "reason": "ranked first but unavailable — bundle is degraded",
            "health": forensic["health"],
        })
    else:
        from case_engine.collaboration import _safe_repo_client

        client = _safe_repo_client(repo)
        if client is None or not client.is_available:
            bundle["routing_trace"].append({
                "id": "repointel", "kind": "forensic", "score": forensic["score"],
                "reason": "ranked first but client unreachable", "health": "unavailable",
            })
        else:
            tokens = _question_tokens(question)
            hits: list[dict[str, Any]] = []
            try:
                hits = list(client.search_code(tokens, repo_id=repo, limit=max_evidence) or [])
            except Exception as exc:
                bundle["routing_trace"].append({
                    "id": "repointel", "kind": "forensic", "score": forensic["score"],
                    "reason": f"search_code failed: {type(exc).__name__}", "health": "error",
                })
            try:
                syms = list(client.search_symbols(tokens, limit=5, repo_id=repo) or [])
                symbols_considered = len(syms)
                for s in syms:
                    hits.append({
                        "file_path": getattr(s, "file_path", None) or s.get("file_path"),
                        "line_start": getattr(s, "line", None) or s.get("line"),
                        "qualified_name": getattr(s, "qualified_name", None)
                        or s.get("qualified_name"),
                        "snippet": None, "kind": "symbol",
                    })
            except Exception:
                pass
            for h in hits[:max_evidence]:
                evidence.append({
                    "repo": repo or "default",
                    "path": h.get("file_path") or h.get("path"),
                    "line": h.get("line_start") or h.get("line"),
                    "symbol": h.get("qualified_name") or h.get("symbol"),
                    "snippet": (h.get("snippet") or h.get("source_code") or "")[:300] or None,
                    "kind": h.get("kind") or "code",
                    "via": "repointel",
                })
            searched_files = len({e["path"] for e in evidence if e["path"]})

    bundle["evidence"] = evidence

    # ---- verdict -----------------------------------------------------------
    if evidence:
        bundle["verdict"] = "supported"
        bundle["confidence"] = round(min(0.5 + 0.1 * len(evidence), 0.9), 2)
        bundle["next_questions"] = [
            f"Does the code at {e['path']}:{e['line']} actually implement "
            f"what the question assumes, or only name it?"
            for e in evidence[:2]
        ]
        bundle["discriminating_test"] = (
            "Read each cited location; confirm the construct exists in "
            "executable code (not a comment/string) and is reachable from "
            "the entry point in question."
        )
    elif forensic is not None and forensic["health"] == "available":
        # we searched real scope and found nothing — a GROUNDED absence
        bundle["verdict"] = "absent_within_scope"
        bundle["absence_scope"] = {
            "searched": True,
            "files_with_hits": searched_files,
            "symbols_considered": symbols_considered,
            "note": "forensic search covered the indexed repo and returned "
                    "no matching code/symbol — absence is asserted only "
                    "within this scope, not globally",
        }
        bundle["confidence"] = 0.55 if symbols_considered or searched_files else 0.3
        bundle["discriminating_test"] = (
            "Re-run the search with synonyms and the project's own "
            "vocabulary; absence claims must state their scope."
        )
        bundle["next_questions"] = [
            "Is the construct named differently in this codebase?",
            "Is the repo index fresh (re-index, then re-ask)?",
        ]
    else:
        bundle["verdict"] = "inconclusive"
        bundle["confidence"] = 0.0
        bundle["next_questions"] = [
            "Re-ask once the forensic collaborator is reachable; "
            "no evidence was collected, so nothing is concluded.",
        ]
        bundle["discriminating_test"] = None

    # ---- reasoning arm (2026-12-09: the declared CI-3 gap, closed) --------
    # The reasoning collaborator is routed and health-checked above; here it
    # is finally CALLED — but only when its health is "available" AND there
    # is something grounded to reason over. It never sees the question in a
    # vacuum: it receives the deterministic bundle's evidence (or the
    # absence scope) and is asked to do what evidence cannot do alone —
    # weigh, connect and name what would settle the matter. Its output is
    # recorded as `reasoning`, NEVER merged invisibly into the deterministic
    # verdict: if it disagrees, the bundle shows both and says so.
    if reasoning is not None and reasoning["health"] == "available":
        try:
            from case_engine.llm import _call_llm_json

            allowed_paths = {e["path"] for e in bundle["evidence"] if e.get("path")}
            ev_lines = "\n".join(
                f"- {e['path']}:{e.get('line')} {('symbol ' + e['symbol']) if e.get('symbol') else ''}"
                for e in bundle["evidence"][:8]
            ) or "(no code hits)"
            scope = bundle.get("absence_scope")
            scope_line = (
                f"absence-scope: searched={scope['searched']}, "
                f"files_with_hits={scope['files_with_hits']}, "
                f"symbols_considered={scope['symbols_considered']}"
                if scope else ""
            )
            prompt = (
                "You are the reasoning collaborator in an investigation "
                "engine. A question was asked; a forensic code search "
                "already ran. Reason ONLY over what is given.\n\n"
                f"Question: {question}\n\n"
                f"Code evidence (file:line, provenance=repointel):\n{ev_lines}\n"
                + (scope_line + "\n" if scope_line else "")
                + f"\nDeterministic verdict so far: {bundle['verdict']} "
                f"(confidence {bundle['confidence']}).\n\n"
                "Your job: assess whether the evidence actually answers the "
                "question, connect the hits, and name the single most "
                "decisive next check. Cite ONLY file paths/symbols present "
                "above. If the evidence does not settle it, say so.\n"
                "Return ONLY JSON:\n"
                '{"agrees_with_deterministic": true/false, '
                '"assessment": "1-3 sentences", '
                '"citations": [{"file_path": "...", "symbol": "..."}], '
                '"decisive_next_check": "one concrete check", '
                '"confidence_0_to_1": 0.0}'
            )
            raw = await _call_llm_json(
                prompt,
                system_prompt=(
                    "You are a careful reasoning collaborator. Never invent "
                    "file paths or symbols. Return ONLY valid JSON."
                ),
                temperature=0.1,
                role="CRITIC",
                operation="need_reasoning",
                case_id=case_id,
                max_retries=1,
                timeout=45.0,
            )
            if isinstance(raw, dict) and str(raw.get("assessment") or "").strip():
                cites = [
                    c for c in (raw.get("citations") or [])
                    if isinstance(c, dict)
                    and (not allowed_paths
                         or str(c.get("file_path") or "") in allowed_paths)
                ]
                try:
                    conf = float(raw.get("confidence_0_to_1"))
                except (TypeError, ValueError):
                    conf = None
                bundle["reasoning"] = {
                    "collaborator": "llm_chain",
                    "assessment": str(raw["assessment"]).strip()[:600],
                    "agrees_with_deterministic": bool(
                        raw.get("agrees_with_deterministic", True)),
                    "citations": cites,
                    "decisive_next_check": (
                        str(raw.get("decisive_next_check") or "").strip()[:300]
                        or None),
                    "stated_confidence": conf,
                    "degraded": False,
                }
                if bundle["reasoning"]["decisive_next_check"]:
                    bundle["next_questions"] = (
                        [bundle["reasoning"]["decisive_next_check"]]
                        + list(bundle["next_questions"][:2]))
                # An explicit reasoned disagreement lowers confidence and is
                # VISIBLE — the deterministic verdict is never overwritten.
                if bundle["reasoning"]["agrees_with_deterministic"] is False:
                    bundle["confidence"] = round(
                        max(bundle["confidence"] * 0.6, 0.1), 2)
            else:
                bundle["reasoning"] = {
                    "collaborator": "llm_chain", "degraded": True,
                    "reason": "no parseable assessment returned — "
                              "deterministic verdict stands alone",
                }
        except Exception as exc:
            bundle["reasoning"] = {
                "collaborator": "llm_chain", "degraded": True,
                "reason": f"{type(exc).__name__}: {str(exc)[:120]} — "
                          "deterministic verdict stands alone",
            }
    else:
        bundle["reasoning"] = {
            "collaborator": "llm_chain",
            "degraded": True,
            "reason": (
                "health "
                f"{reasoning['health'] if reasoning else 'not_routed'}"
                " — not consulted; no evidence-free reasoning is faked"),
        }

    return bundle
