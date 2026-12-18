"""Replay the revised OP/AC grid and measure HD3 and noise at registered corners."""

from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from . import bias_grid, ctle, ctle_measure, pdk
from .bias_grid import GRID, KINDS, PRIOR, PRIOR_SHA, TOOL_SHA, require
from .bias_revision import REVISED
from .metrics import MAX_HD3_DELTA_DB, SETTLING_PERIODS, WINDOW_PERIODS
from .spice import resolve_executable, sha256, source_identity, write_json

PROTOCOL = Path(__file__).resolve().parents[1] / "bias-stress-protocol.md"


def select_corners(values: list[list[str]] | None) -> tuple[ctle.Corner, ...]:
    """Resolve explicit values to the canonical grid ordering and numeric formatting."""
    if values is None:
        return GRID
    selected = [ctle.Corner(process, float(vdd), float(temp)) for process, vdd, temp in values]
    require(selected and len(selected) == len(set(selected)) and set(selected) <= set(GRID),
            "select unique, exact corners from the registered OP/AC grid")
    return tuple(corner for corner in GRID if corner in selected)


def replay_grid(path: Path, digest: str, models: dict) -> tuple[str, dict]:
    """Replay the anchored grid and check its exact 45 pairs and continuation journal."""
    require(sha256(path) == digest, "grid aggregate SHA-256 differs from the declared parent")
    report = json.loads(path.read_text(encoding="utf-8"))
    experiment = report["experiment_id"]
    require(re.fullmatch(r"bridge-grid-v2-[0-9a-f]{32}", experiment) and path.stem == experiment,
            "grid aggregate has an invalid experiment ID")
    header = {
        "experiment_id": experiment, "protocol_sha256": sha256(bias_grid.PROTOCOL),
        "prior_experiment_id": PRIOR, "prior_sha256": PRIOR_SHA, "scope": "op_ac_only",
        "design": asdict(REVISED), "spec_status": "not_assessed",
    }
    require(all(report.get(key) == value for key, value in header.items())
            and report["op_ac_screen_status"] == "passed" and report["failures"] == [],
            "parent is not a passing canonical v2 OP/AC grid")
    rows = {ctle.Corner(**row["corner"]): row for row in report["runs"]}
    require(len(report["runs"]) == len(rows) == len(GRID) and set(rows) == set(GRID),
            "grid lacks the exact unique registered corners")

    journal = path.with_suffix(".jsonl")
    require(sha256(journal) == report["journal_sha256"], "grid journal SHA-256 mismatch")
    declared, *events = map(json.loads, journal.read_text(encoding="utf-8").splitlines())
    pending = {(ctle.Corner(**event["corner"]), event["analysis"]): event for event in events}
    require(declared == header and len(events) == len(pending) == len(bias_grid.NEW) * len(KINDS),
            "grid continuation journal is incomplete or contains duplicate entries")
    prior = bias_grid.previous(path.parent, models)
    records, parents = {}, {}
    for corner in GRID:
        row = rows[corner]
        source = PRIOR if corner in prior else experiment
        require(row["source_experiment_id"] == source and set(row["analyses"]) == set(KINDS),
                "unexpected grid source or analysis set")
        analyses = row["analyses"]
        if corner in prior:
            require(analyses == prior[corner], "inherited OP/AC pair differs from the six-point parent")
            records[corner] = prior[corner]
        else:
            records[corner] = {}
            for kind in KINDS:
                ref = analyses[kind]
                event = {"corner": row["corner"], "analysis": kind,
                         "run_id": ref["run_id"], "manifest_sha256": ref["manifest_sha256"]}
                require(pending.pop((corner, kind), None) == event, "grid journal and aggregate disagree")
                verified = bias_grid.checked(path.parent, models, source, corner, kind, ref,
                                            records[corner].get("op"))
                require(verified == ref, "grid record differs from the sealed run")
                records[corner][kind] = verified
        parents[corner] = {
            "ctle_parent_experiment_id": source,
            "ctle_parent_runs": {kind: {key: analyses[kind][key] for key in ("run_id", "manifest_sha256")}
                                 for kind in KINDS},
        }
    require(not pending and not bias_grid.status(records), "grid replay has failed or unexpected cases")
    return experiment, parents


def run(output: Path, executable: str, pdk_root: Path, parent: Path, digest: str,
        corners: tuple[ctle.Corner, ...], *, workers: int = 1) -> tuple[Path, dict]:
    require(corners and len(corners) == len(set(corners)) and set(corners) <= set(GRID),
            "measurement requires unique registered corners")
    require(type(workers) is int and workers in (1, 2), "use one or two corner workers")
    executable = str(resolve_executable(executable))
    require(sha256(Path(executable)) == TOOL_SHA, "Ngspice executable differs from the registered pin")
    models = {process: pdk.verify(pdk_root, process) for process in ctle.PROCESSES}
    experiment, parents = replay_grid(parent, digest, {key: model[0] for key, model in models.items()})
    experiment_id = f"bridge-stress-v2-{uuid4().hex}"
    root = output.resolve() / experiment_id
    root.mkdir(parents=True)
    registration = root / "registration.json"
    registered = {
        "experiment_id": experiment_id, "source": source_identity(),
        "protocol_sha256": sha256(PROTOCOL), "parent_grid_sha256": digest, "parent_grid_id": experiment,
        "manual_design_version": "v2", "design": asdict(REVISED), "tool_sha256": TOOL_SHA,
        "scope": "direct_drive_hd3_and_noise", "pdk_lock_sha256": models["tt"][0]["lock_sha256"],
        "corners": [asdict(corner) for corner in corners],
        "hd3_steps_per_period": ctle_measure.HD3_STEPS_PER_PERIOD, "max_hd3_delta_db": MAX_HD3_DELTA_DB,
        "settling_periods": SETTLING_PERIODS, "window_periods": WINDOW_PERIODS,
        "tone_hz": ctle.NYQUIST, "input_differential_v_peak": ctle.AMPLITUDE,
        "noise_sweep": asdict(ctle_measure.CTLE_SWEEP), "max_new_analyses": 4 * len(corners),
        "workers": workers,
    }
    write_json(registration, registered)
    def measure(work: tuple[int, ctle.Corner]) -> dict:
        index, corner = work
        identity, model = models[corner.process]
        inputs = {**parents[corner], "experiment_id": experiment_id,
                  "registration_sha256": sha256(registration), "ctle_parent_grid_sha256": digest,
                  "ctle_parent_grid_id": experiment, "manual_design_version": "v2",
                  "evidence_class": "schematic_manual_bridge_stress",
                  "design": asdict(REVISED), "corner": asdict(corner), "pdk": identity}
        folder = root / f"corner-{index + 1:02d}"
        hd3 = ctle_measure._run_hd3(folder, executable, REVISED, corner, model, inputs,
                                   expected_tool_sha256=TOOL_SHA)
        noise = ctle_measure._run_noise_pair(
            folder, "ctle-noise", ctle.core(REVISED, corner, model) + ctle.drive(REVISED),
            ctle_measure.CTLE_SWEEP, executable, inputs, expected_tool_sha256=TOOL_SHA,
        )
        measurements = (hd3["coarse"], hd3["fine"], noise["ac_calibration"], noise["noise"])
        model_matches = pdk.verify(pdk_root, corner.process) == (identity, model)
        physical = [entry.get("physical_status") for entry in (hd3["coarse"], hd3["fine"])]
        valid = (model_matches and hd3["comparison_status"] == "passed" and physical == ["passed", "passed"]
                 and all(entry["measurement_status"] == "valid" and entry.get("provenance_status") == "verified"
                         for entry in measurements))
        study = {**parents[corner], "corner": asdict(corner), "measurement_status": "valid" if valid else "invalid",
                 "model_status": "verified" if model_matches else "invalid", "hd3": hd3, **noise}
        write_json(folder / "result.json", study)
        return study

    with ThreadPoolExecutor(max_workers=workers) as executor:
        studies = list(executor.map(measure, enumerate(corners)))

    report = {"experiment_id": experiment_id, "registration_sha256": sha256(registration), "corners": studies,
              "measurement_status": "valid" if all(row["measurement_status"] == "valid" for row in studies)
              else "invalid", "spec_status": "not_assessed", "full_pvt_status": "not_assessed"}
    write_json(root / "report.json", report)
    return root, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--grid-report", type=Path, required=True)
    parser.add_argument("--grid-sha256", required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=1)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--corner", action="append", nargs=3, metavar=("PROCESS", "VDD", "TEMP_C"))
    choice.add_argument("--all-corners", action="store_true")
    args = parser.parse_args()
    try:
        folder, report = run(args.output, args.ngspice, args.pdk_root, args.grid_report,
                             args.grid_sha256, select_corners(args.corner), workers=args.workers)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Revised bias stress measurement unavailable: {error}\n")
    print(json.dumps({"evidence": str(folder), "corner_count": len(report["corners"]),
                      "measurement_status": report["measurement_status"]}, indent=2, allow_nan=False))
    return report["measurement_status"] != "valid"


if __name__ == "__main__":
    raise SystemExit(main())
