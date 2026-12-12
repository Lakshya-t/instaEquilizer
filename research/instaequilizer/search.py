"""Budgeted differential evolution and Gaussian-process Bayesian search."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import pi, sqrt

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.spatial.distance import cdist
from scipy.special import ndtr

from .evaluator import EvaluationReceipt, Evaluator, Proposal
from .proposals import SearchSpace, sampled_proposals
from .spec import finite


@dataclass(frozen=True)
class Observation:
    proposal: Proposal
    receipt: EvaluationReceipt


@dataclass(frozen=True)
class SearchResult:
    observations: tuple[Observation, ...]
    best: Observation | None


class _Search:
    def __init__(self, evaluator: Evaluator, space: SearchSpace, method: str):
        if evaluator.method != method or evaluator.costs()["search"].get("submitted_requests"):
            raise ValueError(f"{method} requires its own ledger with a fresh search phase")
        self.evaluator = evaluator
        self.space = space
        self.limit = evaluator.budget("search").requests
        self.observations: list[Observation] = []
        self.rejected = False
        self.rng = np.random.default_rng(evaluator.seed)

    @property
    def ready(self) -> bool:
        return not self.rejected and len(self.observations) < self.limit

    def submit(self, proposal: Proposal) -> Observation:
        receipt = self.evaluator.submit(proposal, "search")
        self.rejected = receipt.assessment.status == "budget_rejected"
        observation = Observation(proposal, receipt)
        self.observations.append(observation)
        return observation

    def start(self, count: int) -> list[Observation]:
        seeded = sampled_proposals(self.space, count, self.evaluator.seed, latin_hypercube=True)
        initial = []
        for proposal in seeded:
            if not self.ready:
                break
            initial.append(self.submit(replace(proposal, origin=self.evaluator.method)))
        return initial

    def evaluate(self, action: np.ndarray, parent: Observation | None = None) -> Observation:
        point = tuple(map(float, action))
        return self.submit(Proposal(self.space.decode(point), self.evaluator.method, self.evaluator.seed,
                                    parent_request=parent.receipt.request if parent else None, action=point))

    def result(self) -> SearchResult:
        feasible = (obs for obs in self.observations if obs.receipt.assessment.status == "feasible")
        best = min(feasible, key=lambda obs: obs.receipt.assessment.rank(self.evaluator.spec), default=None)
        return SearchResult(tuple(self.observations), best)


def differential_evolution(
    evaluator: Evaluator, space: SearchSpace, *, population_size: int = 8, mutation: float = 0.8, crossover: float = 0.7,
) -> SearchResult:
    """DE/rand/1/bin with generation-wide updates and lexicographic replacement."""
    if type(population_size) is not int or population_size < 4:
        raise ValueError("DE population_size must be an integer of at least four")
    mutation, crossover = finite("mutation", mutation), finite("crossover", crossover)
    if not 0 < mutation <= 2 or not 0 <= crossover <= 1:
        raise ValueError("DE mutation must be in (0, 2] and crossover in [0, 1]")
    search = _Search(evaluator, space, "de")
    population = search.start(population_size)
    dimension = len(space.coordinates)
    while search.ready:
        points = np.asarray([row.proposal.action for row in population])
        next_generation = population.copy()
        for index, target in enumerate(population):
            if not search.ready:
                break
            choices = [j for j in range(population_size) if j != index]
            a, b, c = search.rng.choice(choices, size=3, replace=False)
            mutant = np.clip(points[a] + mutation * (points[b] - points[c]), 0, 1)
            mask = search.rng.random(dimension) < crossover
            if dimension:
                mask[search.rng.integers(dimension)] = True
            trial = search.evaluate(np.where(mask, mutant, points[index]), target)
            if search.rejected:
                break
            if trial.receipt.assessment.rank(evaluator.spec) <= target.receipt.assessment.rank(evaluator.spec):
                next_generation[index] = trial
        population = next_generation
    return search.result()


def _kernel(samples: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Matérn 5/2 covariance, unit variance, length scale 0.25 in the unit box."""
    distance = (sqrt(5) / 0.25) * cdist(samples, points)
    return (1 + distance + distance**2 / 3) * np.exp(-distance)


def _gp(samples: np.ndarray, targets: np.ndarray, points: np.ndarray, noise: float) -> tuple[np.ndarray, np.ndarray]:
    cov = _kernel(samples, samples)
    cov.flat[::len(samples) + 1] += noise
    cross = _kernel(samples, points)
    weights = cho_solve(cho_factor(cov), cross)
    return targets @ weights, np.clip(1 - np.sum(cross * weights, axis=0), 1e-12, 1)


def _acquisition(x: np.ndarray, feasible: np.ndarray, losses: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Expected improvement times a Gaussian approximation to feasibility."""
    labels = np.where(feasible, 1.0, -1.0)
    mean, variance = _gp(x, labels, points, 0.25)
    probability = ndtr(mean / np.sqrt(variance + 0.25))
    if not feasible.any():
        return probability
    # Normalize before computing moments to keep even large finite objectives finite.
    scaled = losses / (np.max(np.abs(losses)) or 1.0)
    y = (scaled - np.mean(scaled)) / (np.std(scaled) or 1.0)
    mean, variance = _gp(x[feasible], y, points, 1e-8)
    sd = np.sqrt(variance)
    gap = y.min() - mean
    z = gap / sd
    improvement = np.maximum(gap * ndtr(z) + sd * np.exp(-0.5 * z**2) / sqrt(2 * pi), 0)
    return probability * improvement


def bayesian_optimization(
    evaluator: Evaluator, space: SearchSpace, *, initial_count: int = 8, pool_size: int = 512,
) -> SearchResult:
    """Sequential constrained expected improvement over a seeded candidate pool."""
    if type(initial_count) is not int or initial_count < 1 or type(pool_size) is not int or pool_size < 1:
        raise ValueError("BO initial_count and pool_size must be positive integers")
    search = _Search(evaluator, space, "bo")
    initial = search.start(initial_count)
    observed = {row.receipt.physical_key: row for row in initial}
    dimension = len(space.coordinates)
    while search.ready:
        if not dimension:
            search.evaluate(np.empty(0))
            continue
        pool = search.rng.random((pool_size, dimension))
        physical = [space.decode(tuple(map(float, action))) for action in pool]
        represented = np.asarray([space.encode(design) for design in physical])
        measurements = tuple(observed.values())
        x = np.asarray([space.encode(row.proposal.design) for row in measurements])
        feasible = np.asarray([row.receipt.assessment.status == "feasible" for row in measurements])
        losses = np.asarray([row.receipt.assessment.rank(evaluator.spec)[1]
                             for row, passed in zip(measurements, feasible, strict=True) if passed])
        score = _acquisition(x, feasible, losses, represented)
        if not np.isfinite(score).all():
            raise ArithmeticError("nonfinite expected improvement or feasibility score")
        observation = search.evaluate(pool[int(np.argmax(score))])
        if not search.rejected:
            observed[observation.receipt.physical_key] = observation
    return search.result()
