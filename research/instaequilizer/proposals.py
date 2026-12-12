"""Analytical anchor, uniform and Latin hypercube proposals for the bridge CTLE."""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from random import Random
from typing import Iterator

from .ctle import REFERENCE, Design
from .evaluator import Proposal
from .spec import finite

_FIELDS = tuple(field.name for field in fields(Design))


@dataclass(frozen=True)
class SearchSpace:
    """Shared physical bounds, with a fixed output load and input common mode."""

    lower: Design
    upper: Design

    def __post_init__(self):
        if not isinstance(self.lower, Design) or not isinstance(self.upper, Design):
            raise ValueError("search bounds require bridge designs")
        for name in _FIELDS:
            lower, upper = getattr(self.lower, name), getattr(self.upper, name)
            if lower > upper:
                raise ValueError(f"{name} minimum exceeds maximum")
            if name in {"cl_f", "vcm_v"} and lower != upper:
                raise ValueError(f"fix {name} for the comparison")

    @property
    def coordinates(self) -> tuple[str, ...]:
        return tuple(name for name in _FIELDS if getattr(self.lower, name) != getattr(self.upper, name))

    def contains(self, design: Design) -> bool:
        return all(getattr(self.lower, name) <= getattr(design, name) <= getattr(self.upper, name)
                   for name in _FIELDS)

    def decode(self, point: tuple[float, ...]) -> Design:
        """Use equal-width bins for bank counts and affine maps for passives."""
        coordinates = self.coordinates
        if len(point) != len(coordinates):
            raise ValueError(f"expected {len(coordinates)} normalized coordinates")
        physical = {}
        for name, value in zip(coordinates, point, strict=True):
            fraction = finite(name, value)
            if not 0 <= fraction <= 1:
                raise ValueError(f"{name} coordinate must be in [0, 1]")
            lower, upper = getattr(self.lower, name), getattr(self.upper, name)
            if name.endswith("_units"):
                physical[name] = min(upper, lower + int(fraction * (upper - lower + 1)))
            else:
                physical[name] = upper if fraction == 1 else lower + fraction * (upper - lower)
        return replace(self.lower, **physical)

    def encode(self, design: Design) -> tuple[float, ...]:
        """Represent each simulated integer bank at the center of its bin."""
        if not self.contains(design):
            raise ValueError("design is outside the shared search bounds")
        point = []
        for name in self.coordinates:
            lower, upper, value = (getattr(row, name) for row in (self.lower, self.upper, design))
            if name.endswith("_units"):
                point.append((value - lower + 0.5) / (upper - lower + 1))
            else:
                point.append((value - lower) / (upper - lower))
        return tuple(point)


def analytical_reference(space: SearchSpace, seed: int, reference: Design = REFERENCE) -> Proposal:
    """Submit the pinned manual sizing as one proposal, within the same bounds."""
    if not space.contains(reference):
        raise ValueError("analytical reference is outside the shared search bounds")
    return Proposal(reference, "analytical", seed)


def sampled_proposals(space: SearchSpace, count: int, seed: int, *, latin_hypercube: bool) -> Iterator[Proposal]:
    """Yield seeded proposals with normalized actions for the common evaluator."""
    if type(count) is not int or count < 1 or type(seed) is not int or seed < 0:
        raise ValueError("count must be a positive integer and seed a nonnegative integer")
    if type(latin_hypercube) is not bool:
        raise ValueError("latin_hypercube must be a boolean")
    dimensions = len(space.coordinates)
    rng = Random(seed)
    if latin_hypercube:
        strata = []
        for _ in range(dimensions):
            column = list(range(count))
            rng.shuffle(column)
            strata.append(column)
        for index in range(count):
            point = tuple((column[index] + rng.random()) / count for column in strata)
            yield Proposal(space.decode(point), "lhs", seed, action=point)
        return
    for _ in range(count):
        point = tuple(rng.random() for _ in range(dimensions))
        yield Proposal(space.decode(point), "random", seed, action=point)
