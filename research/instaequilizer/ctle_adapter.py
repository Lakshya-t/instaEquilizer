"""Authenticated Ngspice execution for one canonical CTLE screen at a time."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from uuid import uuid4

from . import ctle, pdk, spice
from .evaluator import AnalysisOutcome, _require_digest
from .spec import ANALYSES, METRICS

MODE = "authenticated_ngspice_sky130a"


@dataclass(frozen=True)
class _OperatingPoint:
    path: Path
    manifest_sha256: str
    values: dict | None

    def check(self) -> None:
        manifest = self.path / "manifest.json"
        if manifest.is_symlink() or spice.sha256(manifest) != self.manifest_sha256:
            raise spice.EvidenceError("candidate operating-point manifest changed")
        spice.verify_evidence(self.path)


class CTLEAdapter:
    """Run and remeasure sealed direct-drive CTLE evidence against declared pins."""

    def __init__(self, root: Path, executable: str, pdk_root: Path, *,
                 pdk_sha256: str, tool_sha256: str):
        _require_digest("pdk_sha256", pdk_sha256)
        _require_digest("tool_sha256", tool_sha256)
        self._root = root.resolve()
        self._executable = spice.resolve_executable(executable)
        self._pdk_root = pdk_root.resolve()
        self._pdk_sha256 = pdk_sha256
        self._tool_sha256 = tool_sha256

    @property
    def pins(self) -> tuple[str, str]:
        return self._pdk_sha256, self._tool_sha256

    def candidate(self, design: ctle.Design, request: int, phase: str,
                  physical_key: str) -> Callable[[ctle.Corner, str], AnalysisOutcome]:
        """Keep OP parents local to this request and the exact corner triple."""
        binding = {"request": request, "phase": phase, "physical_key": physical_key}
        experiment = f"ctle-screen-{uuid4().hex}"
        parents: dict[ctle.Corner, _OperatingPoint] = {}

        def attempt(corner: ctle.Corner, analysis: str) -> AnalysisOutcome:
            path, outcome, values = self._attempt(
                design, corner, analysis, binding, experiment, parents.get(corner),
            )
            if (analysis == "op" and outcome.provenance_status == "verified"
                    and path is not None and outcome.manifest_sha256 is not None):
                parents[corner] = _OperatingPoint(path, outcome.manifest_sha256, values)
            return outcome

        return attempt

    def _attempt(
        self, design: ctle.Design, corner: ctle.Corner, analysis: str, binding: dict,
        experiment: str, parent: _OperatingPoint | None,
    ) -> tuple[Path | None, AnalysisOutcome, dict | None]:
        try:
            if analysis not in ANALYSES:
                raise spice.EvidenceError("unsupported CTLE screen analysis")
            if analysis != "op":
                if parent is None:
                    raise spice.EvidenceError("candidate has no authenticated operating-point parent")
                parent.check()
            elif parent is not None:
                raise spice.EvidenceError("candidate corner already has an authenticated operating point")
            identity, model = pdk.verify(self._pdk_root, corner.process)
            if identity["lock_sha256"] != self._pdk_sha256:
                raise spice.EvidenceError("SKY130A model lock differs from the declared pin")
            inputs = ctle.analysis_inputs(design, corner, analysis, experiment, identity)
            inputs.update(evidence_class=MODE, evaluator_request=binding)
            if parent is not None:
                inputs.update(op_run_id=parent.path.name, op_manifest_sha256=parent.manifest_sha256)
            expected_deck = ctle.deck(design, corner, model, analysis)
        except (OSError, ValueError) as error:
            return None, AnalysisOutcome(corner, analysis, "not_run", "not_run", "not_run", {},
                                         None, None, "invalid", 0, reason=str(error)), None

        run, metadata = spice.execute(
            self._root, f"ctle-{analysis}", expected_deck, str(self._executable), inputs,
            timeout=120, expected_tool_sha256=self._tool_sha256,
        )
        execution = metadata["execution_status"]
        counts = (int(metadata["analysis_subprocess_started"]), int(metadata["version_subprocess_started"]))
        op = parent.values if parent is not None else None
        metrics = ctle.measure_analysis(run / "raw.tsv", design, corner, analysis, execution, op)
        digest = None
        try:
            sealed = spice.seal(run, metadata, metrics)
            digest = spice.sha256(run / "manifest.json")
            self._verify(
                run, sealed, inputs, expected_deck, identity, model, design, corner, analysis, op,
            )
            if parent is not None:
                parent.check()
        except (OSError, ValueError) as error:
            reason = metadata["failure_reason"] or str(error)
            measurement = "invalid" if execution == "completed" else "not_run"
            return run, AnalysisOutcome(corner, analysis, execution, measurement, "not_run", {},
                                        run.name, digest, "invalid", *counts, reason=reason), None

        measurement, physical = metrics["measurement_status"], metrics["physical_status"]
        values = None
        scoring = {}
        if measurement == "valid":
            if analysis == "ac":
                physical = "not_applicable"
                scoring = {metric: metrics[metric] for metric in METRICS if METRICS[metric][0] == "ac"}
            else:
                scoring["op_power_w" if analysis == "op" else "tone_power_w"] = metrics["supply_power_w"]
                if analysis == "op" and physical == "passed":
                    values = metrics["operating_point"]
        reason = metadata["failure_reason"] or metrics.get("reason") or "; ".join(metrics.get("physical_reasons", ()))
        return run, AnalysisOutcome(corner, analysis, execution, measurement, physical, scoring,
                                    run.name, digest, "verified", *counts, reason=reason or None), values

    def _verify(
        self, run: Path, sealed: dict, expected_inputs: dict, expected_deck: str,
        identity: dict, model: Path, design: ctle.Design, corner: ctle.Corner, analysis: str,
        op: dict | None,
    ) -> None:
        if (run.parent != self._root or run.is_symlink() or (run / "manifest.json").is_symlink()
                or not re.fullmatch(rf"ctle-{analysis}-[0-9a-f]{{32}}", run.name)):
            raise spice.EvidenceError("run directory is outside the authenticated CTLE capture")
        actual = spice.verify_evidence(run)
        # Compare serialized forms because Python equates 1, 1.0 and True.
        if (json.dumps(actual, sort_keys=True, allow_nan=False) !=
                json.dumps(sealed, sort_keys=True, allow_nan=False)):
            raise spice.EvidenceError("sealed manifest differs from the live execution record")
        if (actual["inputs"] != expected_inputs or actual["analysis"] != f"ctle-{analysis}"
                or (run / "deck.cir").read_bytes() != expected_deck.encode("utf-8")):
            raise spice.EvidenceError("sealed inputs, analysis or deck differ from the requested case")
        if (actual["args"] != [str(self._executable), "-n", "-b", "deck.cir"]
                or actual["tool_sha256"] != self._tool_sha256
                or spice.sha256(self._executable) != self._tool_sha256):
            raise spice.EvidenceError("Ngspice executable or invocation differs from the declared pin")
        if pdk.verify(self._pdk_root, corner.process) != (identity, model):
            raise spice.EvidenceError("model identity changed during Ngspice execution")
        if actual["execution_status"] == "completed":
            self._verify_completed(run, actual)
        elif actual["execution_status"] != "failed" or not actual["failure_reason"]:
            raise spice.EvidenceError("inconsistent Ngspice execution status")
        remeasured = ctle.measure_analysis(run / "raw.tsv", design, corner, analysis,
                                          actual["execution_status"], op)
        measured = json.loads((run / "metrics.json").read_text(encoding="utf-8"))
        if json.dumps(remeasured, sort_keys=True, allow_nan=False) != json.dumps(
                measured, sort_keys=True, allow_nan=False):
            raise spice.EvidenceError("sealed metrics differ from the raw CTLE remeasurement")

    @staticmethod
    def _verify_completed(run: Path, actual: dict) -> None:
        if (type(actual["exit_code"]) is not int or actual["exit_code"] != 0
                or type(actual["version_exit_code"]) is not int or actual["version_exit_code"] != 0
                or actual["version_subprocess_started"] is not True
                or actual["analysis_subprocess_started"] is not True
                or actual["analysis_subprocess_attempted"] is not True
                or actual["failure_reason"] is not None
                or not re.search(r"\bngspice-\d", actual["version"] or "")):
            raise spice.EvidenceError("completed CTLE case lacks a successful Ngspice version probe or run")
        logs = (run / "stdout.txt").read_bytes() + b"\n" + (run / "stderr.txt").read_bytes()
        if spice.FATAL.search(logs.decode(errors="replace")):
            raise spice.EvidenceError("completed CTLE case contains a fatal Ngspice diagnostic")
