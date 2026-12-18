"""Reconcile a registered revised-bias HD3/noise cohort with native raw data."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from research.instaequilizer.spice import sha256, verify_evidence

from .check_new_evidence import harmonics, noise, physical, read_table, require

PROCESSES = ("tt", "ss", "ff", "sf", "fs")
GRID = {(process, supply, temp) for process in PROCESSES
        for supply in (1.71, 1.80, 1.89) for temp in (0, 27, 125)}
ANALYSES = ("ctle-hd3-128", "ctle-hd3-256", "ctle-noise-ac", "ctle-noise")


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _point(corner):
    return corner["process"], corner["vdd_v"], corner["temp_c"]


def review(root: Path, parent: Path, process: str | None = None) -> dict:
    registration_file = root / "registration.json"
    registration = _json(registration_file)
    registration_sha = sha256(registration_file)
    require(registration["experiment_id"] == root.name, "stress registration mismatch")
    require(registration["parent_grid_sha256"] == sha256(parent), "parent grid hash")
    upstream = _json(parent)
    require(upstream["experiment_id"] == registration["parent_grid_id"]
            and upstream["design"] == registration["design"]
            and upstream["op_ac_screen_status"] == "passed", "incompatible parent grid")
    parents = {_point(row["corner"]): row for row in upstream["runs"]}
    require(len(upstream["runs"]) == len(parents) == len(GRID) and set(parents) == GRID, "parent coverage")
    registered = [_point(corner) for corner in registration["corners"]]
    require(registered and len(registered) == len(set(registered)) and set(registered) <= GRID
            and registration["max_new_analyses"] == 4 * len(registered), "stress cohort coverage or budget")
    folders = {point: root / f"corner-{index:02}" for index, point in enumerate(registered, 1)}
    report = None
    if process is None:
        selected = registered
        report = _json(root / "report.json")
        require(report["registration_sha256"] == registration_sha
                and report["experiment_id"] == root.name and report["spec_status"] == "not_assessed"
                and [_point(row["corner"]) for row in report["corners"]] == selected,
                "aggregate does not match the registration")
        cases = report["corners"]
    else:
        require(process in PROCESSES and set(registered) == GRID, "process slices require the full registration")
        selected = [point for point in registered if point[0] == process]
        cases = [_json(folders[point] / "result.json") for point in selected]
        require([_point(case["corner"]) for case in cases] == selected, "incomplete or mismatched process slice")
    samples = []
    artifacts = set()
    for case in cases:
        folder = folders[_point(case["corner"])]
        require(_json(folder / "result.json") == case, "mismatched per-corner outcome")
        point = _point(case["corner"])
        ancestry = parents[point]
        expected_parents = {
            kind: {key: ancestry["analyses"][kind][key] for key in ("run_id", "manifest_sha256")}
            for kind in ("op", "ac")
        }
        require(case["ctle_parent_runs"] == expected_parents
                and case["ctle_parent_experiment_id"] == ancestry["source_experiment_id"],
                "different corner's OP or AC parent")
        records = (case["hd3"]["coarse"], case["hd3"]["fine"], case["ac_calibration"], case["noise"])
        raw, metrics = {}, {}
        for expected, record in zip(ANALYSES, records, strict=True):
            if "evidence" not in record:
                require(record["measurement_status"] == "not_run", "missing evidence for completed analysis")
                continue
            run = folder / Path(record["evidence"]).name
            require(run not in artifacts, "duplicate paid run")
            artifacts.add(run)
            m = verify_evidence(run)
            source = m["inputs"]
            require(sha256(run / "manifest.json") == record["manifest_sha256"] and m["analysis"] == expected
                    and m["tool_sha256"] == registration["tool_sha256"]
                    and m["execution_status"] == record["execution_status"]
                    and source["design"] == registration["design"] and source["corner"] == case["corner"]
                    and source["experiment_id"] == root.name and source["registration_sha256"] == registration_sha
                    and source["ctle_parent_grid_sha256"] == registration["parent_grid_sha256"]
                    and source["ctle_parent_runs"] == expected_parents
                    and source["pdk"]["lock_sha256"] == registration["pdk_lock_sha256"]
                    and source["pdk"]["corner"] == point[0], "run binding mismatch")
            if record["measurement_status"] == "valid":
                require(m["execution_status"] == "completed" and m["exit_code"] == 0
                        and m["analysis_subprocess_started"] is True
                        and record["provenance_status"] == "verified", "unexpected valid measurement")
                raw[expected] = read_table(run / "raw.tsv", source["columns"])
                metrics[expected] = _json(run / "metrics.json")
                require(all(record[key] == value for key, value in metrics[expected].items()),
                        "record metrics differ from sealed file")
                if expected == "ctle-noise":
                    require(source["ac_calibration_run"] == Path(records[2]["evidence"]).name
                            and source["ac_calibration_manifest_sha256"] == records[2]["manifest_sha256"],
                            "detached noise calibration")
        if case["measurement_status"] != "valid":
            samples.append({"corner": case["corner"], "status": "invalid", "attempted": len(
                [record for record in records if "evidence" in record])})
            continue
        require(tuple(raw) == ANALYSES and case["model_status"] == "verified"
                and case["hd3"]["comparison_status"] == "passed", "incomplete valid corner")
        coarse, fine, calibration, spectrum = ANALYSES
        mode = registration["design"]["vcm_v"]
        tone = [
            physical(raw[label], metrics[label], point[1], common_mode=mode) for label in (coarse, fine)
        ]
        fits = [harmonics(raw[label], metrics[label], resolution)
                for label, resolution in ((coarse, 128), (fine, 256))]
        delta = abs(metrics[coarse]["hd3_dbc"] - metrics[fine]["hd3_dbc"])
        require(math.isclose(delta, case["hd3"]["difference_dbc"], abs_tol=1e-10)
                and delta <= registration["max_hd3_delta_db"]
                and all(item["min_margin_v"] >= 0.05 for item in tone), "physical or HD3 gate failed")
        samples.append({"corner": case["corner"], "status": "valid", "min_margin_v": min(
            item["min_margin_v"] for item in tone), "hd3_replay": fits,
            "noise_replay": noise(raw[spectrum], raw[calibration], metrics[spectrum])})
    if process is None:
        observed = {path.parent for path in root.glob("corner-*/*/manifest.json")}
    else:
        observed = {path.parent for point in selected for path in folders[point].glob("*/manifest.json")}
    require(artifacts == observed, "unaccounted or missing raw run")
    valid = sum(row["status"] == "valid" for row in samples)
    if report is not None:
        require(report["measurement_status"] == ("valid" if valid == len(samples) else "invalid"),
                "aggregate verdict does not follow per-corner verdicts")
    return {"experiment_id": root.name, "direct_drive_corners": len(samples), "valid_corners": valid,
            "full_direct_drive_grid": set(selected) == GRID, "verified_runs": len(artifacts), "corners": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("parent_grid", type=Path)
    parser.add_argument("--process", choices=PROCESSES, help="replay one completed process slice")
    options = parser.parse_args()
    print(json.dumps(review(options.root, options.parent_grid, options.process), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
