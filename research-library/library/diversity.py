"""Diversity, not bias (HANDOFF 9.1): the acquisition queue in two lanes.

The plain ranking (acquire.rescore -> ``score``) is exploitation only:
co-citation by your papers plus similarity to your interests. On its own it
narrows the library towards what is already there (the user's own words:
"my research is biased and too direct"). This module adds a second lane:

  near     ``score`` (co-citation, interest relevance, citations, recency),
           DPP greedy MAP over candidate similarity, so near picks are not
           ten copies of one topic.
  far      ``explore_score`` = structural match x novelty
             structural = TF-IDF cosine of the candidate (title + abstract)
                          with the library's DOMAIN-STRIPPED mechanism facets
                          (summary, transferable property, structure, data
                          object, inference, problem form): "computes something
                          your mechanisms compute"
             novelty    = mean of (1 - share of your papers in its subfield)
                          and (1 - topical similarity to your papers)
           then a Thompson draw from a Beta posterior per subfield (trained
           by your approve/reject decisions) scales it, and a DPP conditioned
           on the near picks chooses the far picks.

The far share of the list is a dial: LIBRARY_EXPLORE_SHARE, default 0.6 in
EXPERIMENT_MODE (the default) and 0.25 otherwise. Every item says which lane
picked it and why; every list and the library itself get a diversity score.
Decisions train the subfield arms and the lane arms ('lane:near' /
'lane:far'), so it is visible whether exploration pays off.
Never downloads anything: it only orders suggestions.
"""
from __future__ import annotations

import math
import os
import random
from collections import Counter
from typing import Callable, Optional

from library import store

UNKNOWN = "(unknown subfield)"


# --------------------------------------------------------------------------- dials

def experiment_mode() -> bool:
    return os.getenv("EXPERIMENT_MODE", "1").strip().lower() not in ("0", "false", "off", "no")


def dial(name: str, experiment: float, quiet: float, lo: float = 0.0, hi: float = 1.0) -> float:
    raw = os.getenv(name, "").strip()
    try:
        v = float(raw) if raw else (experiment if experiment_mode() else quiet)
    except ValueError:
        v = experiment if experiment_mode() else quiet
    return min(max(v, lo), hi)


def explore_share() -> float:
    return dial("LIBRARY_EXPLORE_SHARE", 0.6, 0.25, hi=0.9)


def dpp_lambda() -> float:
    return dial("LIBRARY_DPP_LAMBDA", 0.4, 0.6)


# --------------------------------------------------------------------------- profiles

def _norm(s: Optional[str]) -> str:
    return (s or "").strip().lower()


def library_subfields(conn) -> Counter:
    return Counter(_norm(r["subfield"]) or UNKNOWN for r in
                   conn.execute("SELECT subfield FROM papers WHERE status != 'duplicate'"))


def structure_profile(conn) -> str:
    """The domain-stripped side of the library: what its mechanisms compute,
    not which field they were published in."""
    parts = []
    for r in conn.execute("SELECT summary, transferable, structure, data_object, inference, problem_form "
                          "FROM mechanisms"):
        parts.append(" ".join(str(r[k] or "") for k in r.keys()))
    return "\n".join(parts)


def arm_of(row) -> str:
    sub = _norm(row["subfield"] if "subfield" in row.keys() else None)
    return f"subfield:{sub or UNKNOWN}"


# --------------------------------------------------------------------------- scores

def explore_scores(conn, rows: list, topical: list[float]) -> list[dict]:
    """Factor breakdown of the far-lane score for each candidate row.
    ``topical`` is the (max-normalised) similarity to the interest profile
    already computed by acquire.rescore."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    owned = library_subfields(conn)
    total = sum(owned.values()) or 1
    texts = [f"{r['title'] or ''}. {r['abstract'] or ''}" for r in rows]
    profile = structure_profile(conn)
    if profile.strip() and any(t.strip(". ") for t in texts):
        vec = TfidfVectorizer(stop_words="english", sublinear_tf=True, ngram_range=(1, 2), min_df=1)
        mat = vec.fit_transform([profile] + texts)
        struct = cosine_similarity(mat[0:1], mat[1:]).ravel()
        struct = struct / struct.max() if struct.max() > 0 else struct
    else:
        struct = [0.0] * len(rows)
    out = []
    for r, s, t in zip(rows, struct, topical):
        sub = _norm(r["subfield"])
        sub_share = owned.get(sub, 0) / total if sub else None
        field_novelty = 0.5 if sub_share is None else 1.0 - sub_share  # unknown subfield: neutral
        novelty = 0.5 * field_novelty + 0.5 * (1.0 - float(t))
        out.append({"structural": round(float(s), 4), "subfield_share_in_library": None if sub_share is None
                    else round(sub_share, 3), "topical": round(float(t), 4), "novelty": round(novelty, 4),
                    "explore_score": round(float(s) * novelty, 4)})
    return out


def arm_posteriors(conn) -> dict[str, tuple[int, int]]:
    try:
        return {r["arm"]: (r["approved"], r["rejected"]) for r in
                conn.execute("SELECT arm, approved, rejected FROM explore_arms")}
    except Exception:  # read-only connection to a database created before the table existed
        return {}


def record_decision(conn, row, approved: bool) -> None:
    """approve/reject trains the subfield arm and the lane arm the item
    belongs to (far = its subfield is not yet in your library)."""
    owned = library_subfields(conn)
    sub = _norm(row["subfield"] if "subfield" in row.keys() else None)
    lane = "lane:far" if (sub and owned.get(sub, 0) == 0) else ("lane:near" if sub else "lane:unknown")
    col = "approved" if approved else "rejected"
    for arm in (arm_of(row), lane):
        conn.execute(f"INSERT INTO explore_arms (arm, {col}, updated_at) VALUES (?, 1, ?) "
                     f"ON CONFLICT(arm) DO UPDATE SET {col} = {col} + 1, updated_at = excluded.updated_at",
                     (arm, store.now()))


# --------------------------------------------------------------------------- selection

def _greedy_mmr(ids: list[str], rel: dict[str, float], sim: Callable[[str, str], float], k: int,
                lam: float, preselected: list[str]) -> list[str]:
    """Fallback when the serendipity package (DPP) is not importable."""
    chosen: list[str] = []
    pool = sorted(ids, key=lambda i: -rel[i])
    while pool and len(chosen) < k:
        anchors = preselected + chosen
        best = max(pool, key=lambda i: lam * rel[i] - (1 - lam) * max((sim(i, a) for a in anchors), default=0.0))
        chosen.append(best)
        pool.remove(best)
    return chosen


def _select(ids: list[str], rel: dict[str, float], sim, k: int, lam: float, preselected: list[str]) -> tuple[list[str], str]:
    if k <= 0 or not ids:
        return [], "none"
    try:
        from serendipity.diversity import dpp_select

        return dpp_select(ids, rel, sim, k=k, lambda_mult=lam, preselected=preselected), "dpp"
    except ImportError:
        return _greedy_mmr(ids, rel, sim, k, lam, preselected), "mmr"


def _similarity(rows: list[dict]):
    """Candidate similarity: TF-IDF cosine of title + abstract, at least 0.6
    for the same known subfield."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    ids = [r["acq_id"] for r in rows]
    pos = {a: i for i, a in enumerate(ids)}
    texts = [f"{r.get('title') or ''}. {r.get('abstract') or ''}" for r in rows]
    try:
        m = cosine_similarity(TfidfVectorizer(stop_words="english", sublinear_tf=True).fit_transform(texts))
    except ValueError:  # empty vocabulary
        m = None
    sub = {r["acq_id"]: _norm(r.get("subfield")) for r in rows}

    def sim(a: str, b: str) -> float:
        if a not in pos or b not in pos:
            return 0.0
        s = float(m[pos[a], pos[b]]) if m is not None else 0.0
        if sub[a] and sub[a] == sub[b]:
            s = max(s, 0.6)
        return s

    return sim


def list_diversity(items: list[dict], owned: Optional[Counter] = None) -> dict:
    """Diversity score of any list of papers: effective number of subfields
    (exp of Shannon entropy), intra-list diversity (mean pairwise 1 - sim),
    and how much of it lies outside the library's subfields."""
    if not items:
        return {"n": 0, "score": 0.0}
    subs = Counter(_norm(i.get("subfield")) or UNKNOWN for i in items)
    known = {s: c for s, c in subs.items() if s != UNKNOWN}
    n_known = sum(known.values())
    ent = -sum(c / n_known * math.log(c / n_known) for c in known.values()) if n_known else 0.0
    eff = math.exp(ent) if n_known else 0.0
    sim = _similarity(items)
    ids = [i["acq_id"] for i in items]
    pairs = [(a, b) for n, a in enumerate(ids) for b in ids[n + 1:]]
    ild = sum(1 - sim(a, b) for a, b in pairs) / len(pairs) if pairs else 0.0
    out = {"n": len(items), "effective_subfields": round(eff, 2), "distinct_subfields": len(known),
           "unknown_subfield": subs.get(UNKNOWN, 0), "intra_list_diversity": round(ild, 3),
           "far_lane_share": round(sum(1 for i in items if i.get("lane") == "far") / len(items), 3)}
    if owned is not None:
        outside = sum(c for s, c in known.items() if owned.get(s, 0) == 0)
        out["outside_your_subfields"] = round(outside / n_known, 3) if n_known else None
    # one number in [0, 1]: P(two random items differ in subfield) and content spread
    out["score"] = round(0.5 * _gini_simpson(known) + 0.5 * ild, 3)
    return out


def _gini_simpson(counts: dict) -> float:
    n = sum(counts.values())
    return 1.0 - sum((c / n) ** 2 for c in counts.values()) if n else 0.0


def library_diversity(conn) -> dict:
    """How diverse the library itself is (owned, non-duplicate papers)."""
    subs = library_subfields(conn)
    known = {s: c for s, c in subs.items() if s != UNKNOWN}
    n = sum(known.values())
    ent = -sum(c / n * math.log(c / n) for c in known.values()) if n else 0.0
    fields = Counter(_norm(r["field"]) or "(unknown field)" for r in
                     conn.execute("SELECT field FROM papers WHERE status != 'duplicate'"))
    top = max(known.items(), key=lambda kv: kv[1]) if known else (None, 0)
    return {"papers": sum(subs.values()), "effective_subfields": round(math.exp(ent), 2) if n else 0.0,
            "subfields": dict(sorted(subs.items(), key=lambda kv: -kv[1])),
            "fields": dict(sorted(fields.items(), key=lambda kv: -kv[1])),
            "largest_subfield_share": round(top[1] / n, 3) if n else None,
            # P(two random papers come from different subfields); 0 = one subfield
            "score": round(_gini_simpson(known), 3)}


def diverse_queue(conn, limit: int = 20, share: Optional[float] = None, seed: Optional[int] = None,
                  lam: Optional[float] = None) -> dict:
    """The suggested queue as two labelled lanes plus diversity scores."""
    share = explore_share() if share is None else min(max(share, 0.0), 0.9)
    lam = dpp_lambda() if lam is None else lam
    rng = random.Random(seed)
    rows = [dict(r) for r in conn.execute("SELECT * FROM acquisitions WHERE status='suggested'")]
    owned = library_subfields(conn)
    base = {"experiment_mode": experiment_mode(), "explore_share": share, "dpp_lambda": lam,
            "library_diversity": library_diversity(conn)}
    if not rows:
        return {**base, "items": [], "diversity": list_diversity([], owned)}
    limit = max(1, min(limit, len(rows)))
    k_far = int(round(share * limit)) if limit >= 2 else 0
    if share > 0 and limit >= 2:
        k_far = max(1, min(k_far, limit - 1))
    k_near = limit - k_far
    sim = _similarity(rows)
    by_id = {r["acq_id"]: r for r in rows}

    top = max((r.get("score") or 0.0) for r in rows) or 1.0
    near_rel = {r["acq_id"]: max((r.get("score") or 0.0) / top, 1e-3) for r in rows}
    near_ids, method = _select(list(by_id), near_rel, sim, k_near, lam, [])

    post = arm_posteriors(conn)
    far_rel = {}
    for a, r in by_id.items():
        if a in near_ids:
            continue
        ap, rj = post.get(arm_of(r), (0, 0))
        draw = rng.betavariate(1 + ap, 1 + rj)
        r["thompson"] = round(draw, 3)
        far_rel[a] = max((r.get("explore_score") or 0.0) * (0.5 + draw), 1e-4)
    far_ids, far_method = _select(list(far_rel), far_rel, sim, k_far, min(lam, 0.3), near_ids)

    def _label(a: str, lane: str) -> dict:
        r = by_id[a]
        f = store.jload(r.get("factors"), {}) or {}
        if lane == "near":
            why = f"near ({method}): {r.get('reason') or ''}"
        else:
            why = (f"exploration pick ({far_method} x Thompson {r.get('thompson')}): structurally matches your "
                   f"mechanisms {f.get('structural', 0):.2f}, novelty {f.get('novelty', 0):.2f}"
                   + (f", subfield '{r.get('subfield')}' "
                      + ("not in your library" if owned.get(_norm(r.get('subfield')), 0) == 0 else "already in it")
                      if r.get("subfield") else ", subfield unknown"))
        return {**{k: r.get(k) for k in ("acq_id", "title", "year", "cited_by", "access", "field", "subfield",
                                          "score", "explore_score", "reason")},
                "lane": lane, "picked_by": why, "factors": f}

    near = [_label(a, "near") for a in near_ids]
    far = [_label(a, "far") for a in far_ids]
    # interleave so exploration is visible through the whole list, not parked at the end
    items: list[dict] = []
    i = j = 0
    while i < len(near) or j < len(far):
        if j < len(far) and (i >= len(near) or (j + 1) / (len(far) + 1) <= (i + 1) / (len(near) + 1)):
            items.append(far[j])
            j += 1
        else:
            items.append(near[i])
            i += 1
    lanes = {k: {"approved": v[0], "rejected": v[1], "posterior_mean": round((v[0] + 1) / (sum(v) + 2), 3)}
             for k, v in post.items() if k.startswith("lane:")}
    return {**base, "items": items, "diversity": list_diversity(items, owned),
            "baseline_near_only_diversity": list_diversity(
                [{**by_id[a], "lane": "near"} for a in sorted(by_id, key=lambda a: -near_rel[a])[:limit]], owned),
            "lane_feedback": lanes}
