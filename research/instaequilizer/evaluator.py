"""Shared CTLE screen and per-analysis budget ledger for future search methods."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass, fields, replace
from functools import partial
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Callable, Iterable, Mapping

from .ctle import Corner, Design
from .spec import METRICS, EvaluationSpec, finite, metric_value

if TYPE_CHECKING:
    from .ctle_adapter import CTLEAdapter

PHASES = ("training", "search", "validation")
ORIGINS = {
    "analytical", "random", "lhs", "de", "bo", "reset", "ppo_action", "untrained_action",
    "local", "refinement", "external", "validation",
}
VERSION = "ctle-screen-v1"
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _digest(value: object) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(data).hexdigest()


def _require_digest(name: str, value: object) -> None:
    if type(value) is not str or not _SHA256.fullmatch(value):
        raise ValueError(f"{name} must be a lowercase SHA-256 digest")


def ac_design(values: Mapping[str, object]) -> Design:
    """Import physical bridge parameters. The legacy AC-only tap is ignored."""
    unknown = values.keys() - {field.name for field in fields(Design)} - {"dfe_tap"}
    if unknown:
        raise ValueError(f"unknown CTLE design keys: {sorted(unknown)}")
    try:
        return Design(**{k: v for k, v in values.items() if k != "dfe_tap"})
    except TypeError as error:
        raise ValueError(f"invalid CTLE design: {error}") from error


def _physical_values(design: Design) -> dict:
    return {name: number if name.endswith("_units") else (float(number) if number else 0.0)
            for name, number in asdict(design).items()}


def physical_key(design: Design, spec: EvaluationSpec, pdk_sha256: str, tool_sha256: str) -> str:
    """Key exact physical values with scoring, corner, analysis, model and tool identity."""
    _require_digest("pdk_sha256", pdk_sha256)
    _require_digest("tool_sha256", tool_sha256)
    return _digest({"evaluator": VERSION, "design": _physical_values(design), "spec": spec.as_mapping(),
                    "pdk_sha256": pdk_sha256, "tool_sha256": tool_sha256})


@dataclass(frozen=True)
class Proposal:
    design: Design
    origin: str
    seed: int
    parent_request: int | None = None
    checkpoint_sha256: str | None = None
    action: tuple[float, ...] = ()
    external_manifest_sha256: str | None = None

    def __post_init__(self):
        if not isinstance(self.design, Design) or self.origin not in ORIGINS:
            raise ValueError("proposal requires a bridge Design and a recognized origin")
        if type(self.seed) is not int or self.seed < 0:
            raise ValueError("proposal seed must be a nonnegative integer")
        if self.parent_request is not None and (type(self.parent_request) is not int or self.parent_request < 1):
            raise ValueError("parent_request must identify an earlier request")
        if self.origin in {"ppo_action", "untrained_action"} and (not self.action or self.checkpoint_sha256 is None):
            raise ValueError("policy proposals require the action and checkpoint SHA-256")
        if self.origin in {"refinement", "validation"} and self.parent_request is None:
            raise ValueError(f"{self.origin} requires a parent request")
        if self.origin == "external" and self.external_manifest_sha256 is None:
            raise ValueError("external proposals require the parent manifest SHA-256")
        for name in ("checkpoint_sha256", "external_manifest_sha256"):
            digest = getattr(self, name)
            if digest is not None:
                _require_digest(name, digest)
        if type(self.action) is not tuple:
            raise ValueError("proposal action must be a tuple")
        for coordinate in self.action:
            finite("action coordinate", coordinate)


@dataclass(frozen=True)
class Budget:
    requests: int
    analyses: int

    def __post_init__(self):
        for name, amount in asdict(self).items():
            if type(amount) is not int or amount < 0:
                raise ValueError(f"{name} budget must be a nonnegative integer")


@dataclass(frozen=True)
class AnalysisOutcome:
    """An adapter's measured result and count for one isolated analysis attempt."""

    corner: Corner
    analysis: str
    execution_status: str
    measurement_status: str
    physical_status: str
    metrics: Mapping[str, float]
    run_id: str | None
    manifest_sha256: str | None
    provenance_status: str
    analysis_subprocesses: int
    version_subprocesses: int = 0
    subprocess_cpu_seconds: float | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Assessment:
    status: str
    worst_objective: float | None
    worst_corner: Corner | None
    reasons: tuple[str, ...] = ()
    release_status: str = "not_assessed"

    def rank(self, spec: EvaluationSpec) -> tuple[int, float]:
        """Feasible first. Failed measurements carry no numerical objective."""
        if self.status == "feasible" and self.worst_objective is not None:
            objective = self.worst_objective if spec.objective_direction == "minimize" else -self.worst_objective
            return 0, objective
        return (1 if self.status == "infeasible" else 2), 0.0


@dataclass(frozen=True)
class EvaluationReceipt:
    request: int
    physical_key: str
    assessment: Assessment
    cached_request: int | None = None


def _case_plan(spec: EvaluationSpec) -> tuple[tuple[Corner, str], ...]:
    return tuple((corner, analysis) for corner in spec.corners for analysis in spec.analyses)


def _required_values(spec: EvaluationSpec, outcome: AnalysisOutcome) -> dict[str, float]:
    metrics = {spec.objective_metric, *(limit.metric for limit in spec.limits)}
    return {metric: metric_value(metric, outcome.metrics[metric])
            for metric in sorted(metrics) if METRICS[metric][0] == outcome.analysis}


def assess(spec: EvaluationSpec, outcomes: Iterable[AnalysisOutcome]) -> Assessment:
    """Require exactly one measurement per frozen corner and analysis, then rank worst case."""
    required = set(_case_plan(spec))
    measurements: dict[tuple[Corner, str], dict[str, float]] = {}
    seen: set[tuple[Corner, str]] = set()
    runs: set[str] = set()
    issues = []
    for outcome in outcomes:
        if not isinstance(outcome, AnalysisOutcome) or not isinstance(outcome.corner, Corner) or type(outcome.analysis) is not str:
            issues.append("malformed analysis outcome")
            continue
        case = (outcome.corner, outcome.analysis)
        label = f"{outcome.corner} {outcome.analysis}"
        if case not in required or case in seen:
            issues.append(f"unexpected or duplicate case: {label}")
            continue
        seen.add(case)
        if outcome.execution_status != "completed" or outcome.measurement_status != "valid":
            issues.append(f"execution or measurement failed: {label}")
            continue
        expected_physical = "not_applicable" if outcome.analysis == "ac" else "passed"
        if outcome.physical_status != expected_physical:
            issues.append(f"physical check failed or missing: {label}")
            continue
        if (outcome.provenance_status != "verified" or type(outcome.run_id) is not str
                or not outcome.run_id or outcome.run_id in runs
                or type(outcome.manifest_sha256) is not str or not _SHA256.fullmatch(outcome.manifest_sha256)
                or type(outcome.analysis_subprocesses) is not int or outcome.analysis_subprocesses != 1):
            issues.append(f"missing, reused or unverified run evidence: {label}")
            continue
        runs.add(outcome.run_id)
        try:
            measurements[case] = _required_values(spec, outcome)
        except (KeyError, ValueError, TypeError) as error:
            issues.append(f"invalid metric for {label}: {error}")
    for corner, analysis in _case_plan(spec):
        if (corner, analysis) not in seen:
            issues.append(f"missing case: {corner} {analysis}")
    if issues:
        return Assessment("invalid", None, None, tuple(issues))

    breaches = []
    for limit in spec.limits:
        analysis = METRICS[limit.metric][0]
        for corner in spec.corners:
            number = measurements[corner, analysis][limit.metric]
            if ((limit.minimum is not None and number < limit.minimum)
                    or (limit.maximum is not None and number > limit.maximum)):
                breaches.append(f"target for {limit.metric} failed at {corner}: {number:g}")
    if breaches:
        return Assessment("infeasible", None, None, tuple(breaches))
    analysis = METRICS[spec.objective_metric][0]
    values = [(measurements[corner, analysis][spec.objective_metric], corner) for corner in spec.corners]
    worst = max if spec.objective_direction == "minimize" else min
    value, corner = worst(values, key=lambda row: row[0])
    return Assessment("feasible", value, corner)


class Evaluator:
    """Serial scheduler for one method and seed with an exclusive append-only journal.

    The ledger declares authenticated execution or synthetic fixture mode.
    The journal preserves interrupted attempts without inferring subprocess counts.
    """

    def __init__(
        self, path: Path, spec: EvaluationSpec, budgets: Mapping[str, Budget], *,
        method: str, seed: int, pdk_sha256: str, tool_sha256: str,
        synthetic_runner: Callable[[Design, Corner, str], AnalysisOutcome] | None = None,
        authenticated_adapter: CTLEAdapter | None = None,
    ):
        self._spec = EvaluationSpec.from_mapping(spec.as_mapping())
        if set(budgets) != set(PHASES) or any(not isinstance(b, Budget) for b in budgets.values()):
            raise ValueError(f"require one Budget for every phase in {PHASES}")
        if not method or type(method) is not str or type(seed) is not int or seed < 0:
            raise ValueError("require method and a nonnegative integer seed")
        _require_digest("pdk_sha256", pdk_sha256)
        _require_digest("tool_sha256", tool_sha256)
        if (synthetic_runner is None) == (authenticated_adapter is None):
            raise ValueError("choose exactly one synthetic runner or authenticated CTLE adapter")
        if authenticated_adapter is not None:
            from .ctle_adapter import MODE, CTLEAdapter

            if type(authenticated_adapter) is not CTLEAdapter:
                raise ValueError("authenticated mode requires CTLEAdapter")
            if authenticated_adapter.pins != (pdk_sha256, tool_sha256):
                raise ValueError("adapter pins must match the declared ledger identities")
            evidence_class, mode = MODE, "authenticated"
        else:
            if not callable(synthetic_runner):
                raise ValueError("synthetic runner must be callable")
            evidence_class, mode = "synthetic_fixture", "synthetic"
        self._pdk_sha256, self._tool_sha256 = pdk_sha256, tool_sha256
        self._budgets, self._method, self._seed = dict(budgets), method, seed
        self._synthetic_runner = synthetic_runner
        self._adapter = authenticated_adapter
        self._path = path
        self._lock = Lock()
        self._requests: dict[int, tuple[str, str]] = {}
        self._counts = {phase: Counter() for phase in PHASES}
        self._unique = {phase: set() for phase in PHASES}
        self._cache: dict[tuple[str, str], tuple[int, Assessment]] = {}
        self._run_ids: set[str] = set()
        self._closed = False
        self._request_id = 0
        with path.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps({"event": "header", "evaluator": VERSION, "scope": "ctle_screen",
                                     "evidence_class": evidence_class, "mode": mode,
                                     "method": method, "seed": seed, "spec": self.spec.as_mapping(),
                                     "budgets": {phase: asdict(budgets[phase]) for phase in PHASES},
                                     "pdk_sha256": pdk_sha256, "tool_sha256": tool_sha256},
                                    sort_keys=True, allow_nan=False) + "\n")

    @property
    def spec(self) -> EvaluationSpec:
        return self._spec

    @property
    def method(self) -> str:
        return self._method

    @property
    def seed(self) -> int:
        return self._seed

    def budget(self, phase: str) -> Budget:
        return self._budgets[phase]

    def _append(self, event: str, request: int, phase: str, **data) -> None:
        record = {"event": event, "request": request, "phase": phase, **data}
        try:
            with self._path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
        except (OSError, TypeError, ValueError):
            self._closed = True
            raise

    def costs(self) -> dict:
        """Per-phase costs; a runner error leaves subprocess accounting incomplete."""
        with self._lock:
            return {phase: {**dict(counts), "unique_designs": len(self._unique[phase]),
                            "subprocess_counts_complete": not bool(counts["uncounted_attempts"])}
                    for phase, counts in self._counts.items()}

    def evaluate(self, proposal: Proposal, phase: str) -> Assessment:
        return self.submit(proposal, phase).assessment

    def submit(self, proposal: Proposal, phase: str) -> EvaluationReceipt:
        """Reserve all required analyses before launching; record every requested case."""
        with self._lock:
            return self._evaluate(proposal, phase)

    def _evaluate(self, proposal: Proposal, phase: str) -> EvaluationReceipt:
        if self._closed:
            raise RuntimeError("evaluator closed after incomplete accounting")
        if phase not in PHASES or proposal.seed != self._seed:
            raise ValueError("phase must be declared and proposal seed must match the ledger seed")
        if (phase == "validation") != (proposal.origin == "validation"):
            raise ValueError("validation proposals must use the validation phase and origin")
        if proposal.parent_request is not None and proposal.parent_request not in self._requests:
            raise ValueError("parent_request must reference an earlier completed evaluation")
        key = physical_key(proposal.design, self.spec, self._pdk_sha256, self._tool_sha256)
        if phase == "validation" and self._requests[proposal.parent_request] != ("search", key):
            raise ValueError("validation requires the same physical design from the search phase")
        self._request_id += 1
        request = self._request_id
        counts, cap = self._counts[phase], self._budgets[phase]
        self._append("request", request, phase, physical_key=key, proposal=asdict(proposal))
        counts["submitted_requests"] += 1
        counts[f"origin_{proposal.origin}"] += 1
        cached = None if phase == "validation" else self._cache.get((phase, key))
        plan = _case_plan(self.spec)
        if counts["accepted_requests"] >= cap.requests or (
                cached is None and counts["analysis_attempts"] + len(plan) > cap.analyses):
            counts["budget_rejections"] += 1
            self._append("budget_rejected", request, phase)
            assessment = Assessment("budget_rejected", None, None, ("budget cannot cover this request",))
            return EvaluationReceipt(request, key, assessment)
        counts["accepted_requests"] += 1
        if cached is not None:
            parent, assessment = cached
            counts["cache_hits"] += 1
            self._append("cache_hit", request, phase, cached_request=parent, assessment=asdict(assessment))
            self._requests[request] = (phase, key)
            return EvaluationReceipt(request, key, assessment, parent)
        self._unique[phase].add(key)
        counts["physical_evaluations"] += 1
        runner = (self._adapter.candidate(proposal.design, request, phase, key) if self._adapter
                  else partial(self._synthetic_runner, proposal.design))
        outcomes = [self._attempt(request, phase, runner, corner, analysis)
                    for corner, analysis in plan]
        assessment = assess(self.spec, outcomes)
        counts[f"assessment_{assessment.status}"] += 1
        self._append("assessment", request, phase, assessment=asdict(assessment))
        self._requests[request] = (phase, key)
        if phase != "validation" and assessment.status in {"feasible", "infeasible"}:
            self._cache[phase, key] = request, assessment
        return EvaluationReceipt(request, key, assessment)

    def _attempt(self, request: int, phase: str, runner: Callable[[Corner, str], AnalysisOutcome],
                 corner: Corner, analysis: str) -> AnalysisOutcome:
        counts = self._counts[phase]
        critical = corner in self.spec.critical_corners
        self._append("analysis_attempt", request, phase, corner=asdict(corner), analysis=analysis,
                     critical_corner=critical)
        counts["analysis_attempts"] += 1
        if analysis == self.spec.analyses[0]:
            counts["candidate_corner_evaluations"] += 1
            counts["critical_corner_evaluations"] += int(critical)
        started, caller_cpu = time.monotonic(), time.process_time()
        try:
            outcome = runner(corner, analysis)
            if not isinstance(outcome, AnalysisOutcome):
                raise ValueError("runner must return AnalysisOutcome")
            if any(type(n) is not int or n not in (0, 1)
                   for n in (outcome.analysis_subprocesses, outcome.version_subprocesses)):
                raise ValueError("subprocess counts must be integer values in {0, 1}")
            if outcome.subprocess_cpu_seconds is not None and finite(
                    "subprocess_cpu_seconds", outcome.subprocess_cpu_seconds) < 0:
                raise ValueError("subprocess_cpu_seconds must be nonnegative")
            if outcome.run_id is not None and type(outcome.run_id) is not str:
                raise ValueError("run_id must be a string")
        except Exception as error:
            self._closed = True
            counts["uncounted_attempts"] += 1
            wall, cpu = time.monotonic() - started, time.process_time() - caller_cpu
            counts["analysis_wall_seconds"] += wall
            counts["caller_cpu_seconds"] += cpu
            self._append("runner_error", request, phase, error_type=type(error).__name__, reason=str(error),
                         wall_seconds=wall, caller_cpu_seconds=cpu)
            raise
        counts["analysis_subprocesses"] += outcome.analysis_subprocesses
        counts["version_subprocesses"] += outcome.version_subprocesses
        wall, cpu = time.monotonic() - started, time.process_time() - caller_cpu
        counts["analysis_wall_seconds"] += wall
        counts["caller_cpu_seconds"] += cpu
        if outcome.subprocess_cpu_seconds is None and (outcome.analysis_subprocesses or outcome.version_subprocesses):
            counts["missing_subprocess_cpu"] += 1
        else:
            counts["subprocess_cpu_seconds"] += outcome.subprocess_cpu_seconds or 0

        if (outcome.corner, outcome.analysis) != (corner, analysis) or outcome.run_id in self._run_ids:
            outcome = replace(outcome, provenance_status="invalid", reason="unexpected case or reused run id")
        if outcome.run_id:
            self._run_ids.add(outcome.run_id)
        try:
            metrics = dict(outcome.metrics)
            _digest(metrics)
        except (TypeError, ValueError):
            outcome = replace(outcome, measurement_status="invalid", metrics={}, reason="non-JSON metric values")
        else:
            outcome = replace(outcome, metrics=metrics)
            if outcome.measurement_status == "valid":
                try:
                    _required_values(self.spec, outcome)
                except (KeyError, ValueError, TypeError) as error:
                    outcome = replace(outcome, measurement_status="invalid", reason=f"invalid metric: {error}")
        if (outcome.execution_status != "completed" or outcome.measurement_status != "valid"
                or outcome.provenance_status != "verified"
                or not outcome.run_id or type(outcome.manifest_sha256) is not str
                or not _SHA256.fullmatch(outcome.manifest_sha256) or outcome.analysis_subprocesses != 1
                or outcome.physical_status != ("not_applicable" if analysis == "ac" else "passed")):
            counts["failed_analyses"] += 1
        self._append("analysis_result", request, phase, outcome=asdict(outcome), wall_seconds=wall,
                     caller_cpu_seconds=cpu)
        return outcome
