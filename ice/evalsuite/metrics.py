"""evalsuite.metrics — the statistics layer (no engine imports).

Everything the evaluation suite reports carries an uncertainty estimate:
point numbers without intervals are exactly the "heuristic easy tests"
this package exists to replace. Pure functions, seeded, stdlib + math
only, so the statistics themselves are auditable.
"""

from __future__ import annotations

import math
import random
from typing import Callable, Sequence


def wilson_ci(k: int, n: int, z: float = 1.959963985) -> tuple:
    """Wilson score interval for a binomial proportion.

    (k successes of n trials) -> (low, high). Preferable to the normal
    approximation: behaves at k=0 and k=n (never [0,0] or [1,1]).
    """
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def bootstrap_ci(
    values: Sequence,
    stat: Callable = lambda v: sum(v) / len(v) if v else 0.0,
    b: int = 2000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple:
    """Percentile bootstrap CI for any statistic. Deterministic (seeded)."""
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    stats = []
    n = len(values)
    for _ in range(b):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        stats.append(stat(sample))
    stats.sort()
    lo = stats[int((alpha / 2) * b)]
    hi = stats[min(b - 1, int((1 - alpha / 2) * b))]
    return (lo, hi)


def permutation_test_paired(
    treatment: Sequence,
    control: Sequence,
    n_perm: int = 10000,
    seed: int = 0,
) -> dict:
    """One-sided paired permutation test: mean(treatment) > mean(control)?

    H0: the per-item differences are exchangeable around zero; the
    observed mean difference is a typical draw. Pairs must be aligned
    (same scenarios, mechanism vs baseline). Returns
    {"mean_diff", "p_value", "n_pairs", "n_perm"}.
    """
    if len(treatment) != len(control) or not treatment:
        return {"mean_diff": 0.0, "p_value": 1.0, "n_pairs": 0, "n_perm": n_perm}
    diffs = [t - c for t, c in zip(treatment, control)]
    observed = sum(diffs) / len(diffs)
    rng = random.Random(seed)
    count_ge = 0
    for _ in range(n_perm):
        flipped = [d if rng.random() < 0.5 else -d for d in diffs]
        if sum(flipped) / len(flipped) >= observed:
            count_ge += 1
    return {
        "mean_diff": observed,
        "p_value": (1 + count_ge) / (n_perm + 1),  # add-one: p never 0
        "n_pairs": len(diffs),
        "n_perm": n_perm,
    }


def ece(confidences: Sequence, corrects: Sequence, bins: int = 5) -> float:
    """Expected Calibration Error (binned |confidence - accuracy|)."""
    if not confidences or len(confidences) != len(corrects):
        return 0.0
    buckets = [[] for _ in range(bins)]
    for c, ok in zip(confidences, corrects):
        idx = min(bins - 1, int(min(0.999, max(0.0, c)) * bins))
        buckets[idx].append(bool(ok))
    total = len(confidences)
    error = 0.0
    for i, entries in enumerate(buckets):
        if not entries:
            continue
        acc = sum(1 for e in entries if e) / len(entries)
        mean_conf = (i + 0.5) / bins
        error += (len(entries) / total) * abs(mean_conf - acc)
    return round(error, 4)


def brier(probabilities: Sequence, outcomes: Sequence) -> float:
    """Mean Brier score (0 perfect, 1 worst, 0.25 = constant 0.5)."""
    if not probabilities:
        return 0.0
    return sum(
        (float(p) - (1.0 if bool(o) else 0.0)) ** 2
        for p, o in zip(probabilities, outcomes)
    ) / len(probabilities)


def _ranks(xs: Sequence) -> list:
    """Average ranks (ties share the mean rank)."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(xs: Sequence, ys: Sequence) -> float:
    """Spearman rank correlation, ties handled by average ranks."""
    if len(xs) != len(ys) or len(xs) < 2:
        return 0.0
    rx, ry = _ranks(list(xs)), _ranks(list(ys))
    n = len(xs)
    mean_x = sum(rx) / n
    mean_y = sum(ry) / n
    num = sum((a - mean_x) * (b - mean_y) for a, b in zip(rx, ry))
    den_x = math.sqrt(sum((a - mean_x) ** 2 for a in rx))
    den_y = math.sqrt(sum((b - mean_y) ** 2 for b in ry))
    if den_x == 0 or den_y == 0:
        return 0.0
    return num / (den_x * den_y)


def linear_slope(xs: Sequence, ys: Sequence) -> float:
    """Ordinary least squares slope (dose-response)."""
    if len(xs) != len(ys) or len(xs) < 2:
        return 0.0
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs)
    return num / den if den else 0.0


def mcnemar_exact(b: int, c: int) -> float:
    """Exact McNemar p (binomial sign test on discordant pairs).

    b = mechanism-right/baseline-wrong, c = mechanism-wrong/baseline-right
    — the two cells that disagree. Two-sided.
    """
    n = b + c
    if n == 0:
        return 1.0
    from math import comb
    k = min(b, c)
    tail = sum(comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)
