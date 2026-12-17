"""Read-only developer verification for the 45-point v2 OP/AC continuation."""

import argparse
import json
from pathlib import Path
import re

from . import check_bias_revision as subset
from .check_new_evidence import DYNAMIC_GMIN, LOCK, SPINIT, grid, model_check, require, sha


def check_stdout(folder, kind, temperature):
    """Match the complete batch transcript for this frozen OP/AC fixture."""
    reference, count = {"op": ("0.00000e+00", 1), "ac": ("1.00000e+06", 501)}[kind]
    expected = [
        "Note: No compatibility mode selected!",
        "Circuit: sky130 manual bridge ctle v1",
        f"Doing analysis at TEMP = {temperature:.6f} and TNOM = 27.000000",
        "Using SPARSE 1.3 as Direct Linear Solver",
        f" Reference value :  {reference}",
        f"No. of Data Rows : {count}",
        "ngspice-44.2 done",
    ]
    lines = (folder / "stdout.txt").read_text().splitlines()
    require([line for line in lines if line] == expected, f"{folder.name}: unexpected stdout")


def replay_pair(root, row, point):
    """Require matching solver transcripts in the pinned continuation."""
    source = row["source_experiment_id"]
    pair = {kind: ref["run_id"] for kind, ref in row["analyses"].items()}
    for kind, name in pair.items():
        check_stdout(root / name, kind, point[2])
    # The six earlier pairs have the original, stricter stderr expectation.
    # Replay checks both exact stderr payloads and hashes, including the OP.
    gmin = (source != subset.EXPERIMENT and
            (root / pair["op"] / "stderr.txt").read_bytes() == (SPINIT + DYNAMIC_GMIN).encode())
    values = subset.replay(root, row, point, op_ac_source=source, expect_dynamic_gmin=gmin)
    return values, pair if gmin else None


def journal_entries(path, report):
    """Pin each new run to a unique continuation entry, excluding earlier pairs."""
    require(sha(path) == report["journal_sha256"], "journal hash")
    header, *items = map(json.loads, path.read_text().splitlines())
    require(all(header[k] == report[k] for k in (
        "experiment_id", "protocol_sha256", "prior_experiment_id", "prior_sha256",
        "scope", "design", "spec_status")), "journal metadata")
    records = {item["run_id"]: item for item in items}
    require(len(records) == len(items) == 78, "journal inventory")
    return records


def check(root, tools, experiment, digest):
    require(re.fullmatch(r"bridge-grid-v2-[0-9a-f]{32}", experiment), "experiment ID")
    path = root / f"{experiment}.json"
    require(sha(path) == digest, "aggregate digest")
    report = json.loads(path.read_text())
    require(report["experiment_id"] == experiment and report["scope"] == "op_ac_only" and
            report["spec_status"] == "not_assessed" and
            report["protocol_sha256"] == sha(LOCK.with_name("bias-grid.md")), "protocol")
    previous = root / f"{subset.EXPERIMENT}.json"
    require(report["prior_experiment_id"] == subset.EXPERIMENT and
            report["prior_sha256"] == subset.REPORT_SHA == sha(previous), "parent")
    prior = json.loads(previous.read_text())
    require(report["design"] == prior["design"], "design change")
    pairs = dict(zip(subset.POINTS, prior["runs"], strict=True))
    pending = journal_entries(root / f"{experiment}.jsonl", report)
    require(sha(tools / "ngspice/usr/bin/ngspice") == subset.TOOL_SHA, "binary identity")
    seen, models = set(), {}
    failures, rows, stepped = [], [], []
    for point, row in grid(report["runs"]).items():
        process = point[0]
        source = subset.EXPERIMENT if point in pairs else experiment
        require(row["source_experiment_id"] == source, "wrong origin")
        for kind, record in row["analyses"].items():
            name = record["run_id"]
            require(re.fullmatch(f"ctle-{kind}-[0-9a-f]{{32}}", name) and name not in seen,
                    "unexpected or duplicate ID")
            seen.add(name)
            if point in pairs:
                require(record == pairs[point]["analyses"][kind], "altered prior record")
            else:
                require(pending.pop(name) == {"corner": row["corner"], "analysis": kind,
                                              "run_id": name,
                                              "manifest_sha256": record["manifest_sha256"]},
                        "journal disagreement")
            manifest = json.loads((root / name / "manifest.json").read_text())
            identity = manifest["inputs"]["pdk"]
            if process not in models:
                model_check(identity, tools, process)
                models[process] = identity
            require(models[process] == identity and manifest["inputs"]["design"] == prior["design"]
                    and record["execution_status"] == "completed"
                    and record["execution_failure_reason"] is manifest["failure_reason"] is None
                    and record["spec_status"] == "not_assessed", "identity or execution")
        values, stepped_pair = replay_pair(root, row, point)
        if stepped_pair:
            stepped.append({"corner": row["corner"], **stepped_pair})
        dc = values["op"]
        margin = min(dc["sink_mv"], dc["pair_mv"], dc["reference_mv"])
        if dc["physical_status"] != "passed":
            failures.append({"corner": row["corner"], "analysis": "op",
                             "run_id": row["analyses"]["op"]["run_id"]})
        rows.append({"corner": row["corner"], "reserve_mv": margin,
                     "power_mw": dc["power_mw"], **values["ac"]})
    require(not pending and len(seen) == 90, "unaccounted analyses")
    require(report["failures"] == failures and report["op_ac_screen_status"] ==
            ("failed" if failures else "passed"), "screen verdict")
    ranges = {}
    for field in ("reserve_mv", "power_mw", "boost_db", "peak_hz", "nyquist_db"):
        limits = {}
        for label, func in (("min", min), ("max", max)):
            bound = func(row[field] for row in rows)
            limits[label] = {"value": bound, "corners": [row["corner"] for row in rows
                                                         if row[field] == bound]}
        ranges[field] = limits
    return {"corners": len(rows), "unique_runs": len(seen), "op_failures": failures,
            "op_ac_screen_status": report["op_ac_screen_status"], "spec_status": report["spec_status"],
            "spinit_warnings": len(seen), "dynamic_gmin_completed_pairs": stepped,
            "ranges_including_failed_op": ranges}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment")
    parser.add_argument("sha256", help="expected SHA-256 from a trusted external index")
    parser.add_argument("--runs", type=Path, default=Path("results/research"))
    parser.add_argument("--tools", type=Path, default=Path("results/pinned-tools"))
    args = parser.parse_args()
    result = check(args.runs, args.tools, args.experiment, args.sha256)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
