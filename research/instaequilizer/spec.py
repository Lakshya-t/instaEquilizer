"""Strict target and analysis-plan schema for CTLE screening experiments."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from .ctle import F_END, F_START, Corner

# The analysis that must supply a metric, and its physical data range. Target
# bounds are separate. Gain and distortion in decibels may be negative.
METRICS = {
    "op_power_w": ("op", 0, math.inf),
    "tone_power_w": ("tran", 0, math.inf),
    "low_frequency_db": ("ac", -math.inf, math.inf),
    "nyquist_db": ("ac", -math.inf, math.inf),
    "peak_db": ("ac", -math.inf, math.inf),
    "boost_db": ("ac", 0, math.inf),
    "peak_hz": ("ac", 0, math.inf),
}
ANALYSES = ("op", "ac", "tran")


def finite(name: str, value: object) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite JSON number")
    try:
        number = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} must be a finite JSON number") from error
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite JSON number")
    return number


def object_fields(name: str, value: object, required: set[str], optional: set[str] | None = None) -> dict:
    if not isinstance(value, dict) or any(type(key) is not str for key in value):
        raise ValueError(f"{name} must be a JSON object")
    missing = required - value.keys()
    unknown = value.keys() - required - (optional or set())
    if missing or unknown:
        raise ValueError(f"{name} has missing keys {sorted(missing)} or unknown keys {sorted(unknown)}")
    return value


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _list(name: str, value: object) -> list:
    if type(value) is not list or not value:
        raise ValueError(f"{name} must be a nonempty JSON array")
    return value


def metric_value(name: str, value: object) -> float:
    number = finite(name, value)
    _, lower, upper = METRICS[name]
    if (not lower <= number <= upper or (name in {"op_power_w", "tone_power_w"} and number == 0)
            or (name == "peak_hz" and not F_START < number < F_END)):
        raise ValueError(f"{name} is outside its physical data range")
    return number


@dataclass(frozen=True)
class Limit:
    metric: str
    minimum: float | None
    maximum: float | None


@dataclass(frozen=True)
class EvaluationSpec:
    """Validated, immutable targets for the currently implemented CTLE analyses."""

    data_rate_bps: float
    corners: tuple[Corner, ...]
    analyses: tuple[str, ...]
    limits: tuple[Limit, ...]
    objective_metric: str
    objective_direction: str
    critical_corners: tuple[Corner, ...] = ()

    @property
    def ui_seconds(self) -> float:
        return 1 / self.data_rate_bps

    @property
    def nyquist_hz(self) -> float:
        return self.data_rate_bps / 2

    @classmethod
    def from_mapping(cls, value: object) -> EvaluationSpec:
        config = object_fields("spec", value, {"data_rate_bps", "corners", "analyses", "limits", "objective"},
                               {"ui_seconds", "nyquist_hz", "critical_corners"})
        rate = finite("data_rate_bps", config["data_rate_bps"])
        if rate <= 0 or not math.isfinite(1 / rate) or rate / 2 == 0:
            raise ValueError("data_rate_bps must be positive and imply a finite UI and positive Nyquist frequency")
        for name, expected in (("ui_seconds", 1 / rate), ("nyquist_hz", rate / 2)):
            if name in config and not math.isclose(finite(name, config[name]), expected, rel_tol=1e-12):
                raise ValueError(f"{name} disagrees with data_rate_bps (expected {expected:g})")
        corners = _corners("corners", _list("corners", config["corners"]))
        critical = _corners("critical_corners", config.get("critical_corners", []))
        if not set(critical) <= set(corners):
            raise ValueError("critical_corners must be a subset of corners")
        analyses = tuple(_list("analyses", config["analyses"]))
        if any(type(a) is not str or a not in ANALYSES for a in analyses):
            raise ValueError(f"analyses must use {ANALYSES}")
        if analyses[0] != "op" or len(analyses) != len(set(analyses)):
            raise ValueError("analyses must begin with op and contain no duplicates")
        # The current reusable CTLE circuit benches hard-code 5 Gb/s Nyquist.
        if any(a in analyses for a in ("ac", "tran")) and rate != 5e9:
            raise ValueError("data_rate_bps must be 5e9 for the current AC and tone benches")
        raw_limits = config["limits"]
        if not isinstance(raw_limits, dict):
            raise ValueError("limits must be a JSON object")
        object_fields("limits", raw_limits, set(), set(METRICS))
        limits = []
        for metric, raw in sorted(raw_limits.items()):
            _require_analysis(metric, analyses)
            bounds = object_fields(metric, raw, set(), {"min", "max"})
            if not bounds:
                raise ValueError(f"{metric} requires a min or max limit")
            # Zero power/gain-peak frequency is not a valid measurement, but can be
            # used as a bound to express (and test) an intentionally impossible target.
            lower = _target_bound(metric, bounds["min"]) if "min" in bounds else None
            upper = _target_bound(metric, bounds["max"]) if "max" in bounds else None
            if lower is not None and upper is not None and lower > upper:
                raise ValueError(f"{metric} min exceeds max")
            limits.append(Limit(metric, lower, upper))
        objective = object_fields("objective", config["objective"], {"metric", "direction"})
        metric, direction = objective["metric"], objective["direction"]
        if type(metric) is not str or metric not in METRICS:
            raise ValueError(f"objective.metric must be one of {sorted(METRICS)}")
        _require_analysis(metric, analyses)
        if direction not in ("minimize", "maximize"):
            raise ValueError("objective.direction must be minimize or maximize")
        return cls(rate, corners, analyses, tuple(limits), metric, direction,
                   tuple(corner for corner in corners if corner in critical))

    @classmethod
    def read_json(cls, path: Path) -> EvaluationSpec:
        try:
            return cls.from_mapping(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object))
        except ValueError as error:
            raise ValueError(f"invalid evaluation spec {path}: {error}") from error

    def as_mapping(self) -> dict:
        return {
            "data_rate_bps": self.data_rate_bps,
            "corners": [_corner_mapping(corner) for corner in self.corners],
            "critical_corners": [_corner_mapping(corner) for corner in self.critical_corners],
            "analyses": list(self.analyses),
            "limits": {limit.metric: {key: bound for key, bound in (("min", limit.minimum), ("max", limit.maximum))
                                      if bound is not None} for limit in self.limits},
            "objective": {"metric": self.objective_metric, "direction": self.objective_direction},
        }


def _target_bound(metric: str, value: object) -> float:
    number = finite(metric, value)
    _, lower, upper = METRICS[metric]
    if not lower <= number <= upper:
        raise ValueError(f"{metric} limit is outside its physical data range")
    return number


def _require_analysis(metric: str, analyses: tuple[str, ...]) -> None:
    if METRICS[metric][0] not in analyses:
        raise ValueError(f"{metric} requires {METRICS[metric][0]} in analyses")


def _corners(name: str, value: object) -> tuple[Corner, ...]:
    if type(value) is not list:
        raise ValueError(f"{name} must be a JSON array")
    corners = tuple(Corner(**object_fields("corner", row, {"process", "vdd_v", "temp_c"})) for row in value)
    if len(corners) != len(set(corners)):
        raise ValueError(f"{name} must contain unique process, supply and temperature triples")
    return corners


def _corner_mapping(corner: Corner) -> dict:
    return {**asdict(corner), "vdd_v": float(corner.vdd_v), "temp_c": float(corner.temp_c) or 0.0}
