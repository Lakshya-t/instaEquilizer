"""Synthetic known-answer fixture for Gardner et al. (R15), §4.1 Simulation 2.

See literature.md for derivation, limitations and version. This fixture cannot
supply simulator observations, budget entries or CTLE performance evidence.
"""

import json
from math import asin, pi, sin, sqrt
from random import Random

import numpy as np
from scipy.spatial.distance import cdist
from scipy.special import ndtr

SEED = 0
BUDGET = 30
TRIALS = 1000
LIMIT = -0.95
OPTIMUM = asin(-LIMIT) - 1


def observe(x: float, y: float) -> tuple[float, float]:
    """Return loss and constraint, both in radians-based test coordinates."""
    return sin(x) + y, sin(x) * sin(y)


def feasible_fraction(n: int) -> float:
    """Integrate the feasible vertical width by the composite midpoint rule."""
    total = 0.0
    for j in range(n):
        s = abs(sin((j + 0.5) * 6 / n))
        if s >= -LIMIT:
            total += (pi - 2 * asin(-LIMIT / s)) / 6
    return total / n


def uniform_point(rng: Random) -> tuple[float, float]:
    return 6 * rng.random(), 6 * rng.random()


def uniform_counts() -> list[int]:
    """Number of feasible observations per 30-call uniform trial."""
    rng = Random(SEED)
    counts = []
    for _ in range(TRIALS):
        points = [observe(*uniform_point(rng)) for _ in range(BUDGET)]
        counts.append(sum(c <= LIMIT for _, c in points))
    return counts


def _kernel(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.exp(-0.5 * cdist(a, b, "sqeuclidean"))


def _acquisition(seen: np.ndarray, values: np.ndarray, pool: np.ndarray) -> np.ndarray:
    """Independent unit variance GPs, fixed means (3 and 0), unit length scale."""
    loss, constraint = values.T
    cov = _kernel(seen, seen) + 1e-8 * np.eye(len(seen))
    cross = _kernel(seen, pool)
    weights = np.linalg.solve(cov, cross)
    mu, mc = (values - [3, 0]).T @ weights
    sd = np.sqrt(1 - np.sum(cross * weights, axis=0))
    score = ndtr((LIMIT - mc) / sd)
    feasible = constraint <= LIMIT
    if feasible.any():
        gap = loss[feasible].min() - (mu + 3)
        z = gap / sd
        score *= gap * ndtr(z) + sd * np.exp(-0.5 * z**2) / sqrt(2 * pi)
    if not np.isfinite(score).all():
        raise ArithmeticError("invalid acquisition")
    return score


def constrained_ei() -> list[tuple[float, float]]:
    """Adaptation using the first uniform trial's first four observations."""
    grid = np.linspace(0, 6, 61)
    pool = np.array([(x, y) for x in grid for y in grid])
    rng = Random(SEED)
    seen = [uniform_point(rng) for _ in range(4)]
    values = [observe(*point) for point in seen]
    while len(seen) < BUDGET:
        score = _acquisition(np.array(seen), np.array(values), pool)
        idx = score.argmax()
        x, y = pool[idx]
        seen.append((float(x), float(y)))
        values.append(observe(*seen[-1]))
        pool = np.delete(pool, idx, axis=0)
    return values


def main() -> None:
    p = feasible_fraction(100_000)
    counts = uniform_counts()
    values = constrained_ei()
    feasible = [loss for loss, c in values if c <= LIMIT]
    print(json.dumps({
        "scope": "synthetic known-answer test only",
        "seed": SEED,
        "observations_per_trial": BUDGET,
        "analytic_minimum": OPTIMUM,
        "feasible_fraction_quadrature": p,
        "uniform_no_hit_probability": (1 - p) ** BUDGET,
        "uniform_feasible_counts": counts,
        "adapted_ei_observations_loss_constraint": values,
        "adapted_ei_best_feasible": min(feasible, default=None),
    }, allow_nan=False))


if __name__ == "__main__":
    main()
