"""Audit tracked historical summaries and hash the immutable Git snapshot."""

import argparse
import csv
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import re
import subprocess


ORIGINAL = "d95bd38cb1d4155a8b84fb13e8ac6dea59bcc362"
ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = "docs/evidence"
ANALYSES = ("ac", "tran", "hd3", "noise")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def original_file(path):
    return git("show", f"{ORIGINAL}:{path}")


def snapshot():
    files = []
    for record in git("ls-tree", "-r", "-l", "-z", ORIGINAL).split(b"\0"):
        if not record:
            continue
        metadata, raw_path = record.split(b"\t", 1)
        mode, kind, blob, size = metadata.decode().split()
        path = raw_path.decode()
        content = git("cat-file", kind, blob)
        if len(content) != int(size):
            raise ValueError(f"Git blob size mismatch for {path}")
        files.append({
            "path": path,
            "mode": mode,
            "git_blob": blob,
            "size_bytes": int(size),
            "sha256": hashlib.sha256(content).hexdigest(),
        })
    return {"commit": ORIGINAL, "tree": git("rev-parse", f"{ORIGINAL}^{{tree}}").decode().strip(),
            "classification": "historical_git_snapshot", "files": files}


def must(condition, message):
    if not condition:
        raise ValueError(message)


def numerical_pass(row, targets):
    """Reimplement the frozen historical thresholds from fast_pvt_engine.py."""
    return (
        row["simulation_ok"] and row["full_metrics"]
        and targets["min_peaking_db"] <= row["peaking_db"] <= targets["max_peaking_db"]
        and targets["min_peak_freq_hz"] <= row["peak_freq_hz"] <= targets["max_peak_freq_hz"]
        and not row["peak_at_sweep_boundary"]
        and row["power_mw"] < targets["max_power_mw"]
        and row["area_mm2"] < targets["max_area_mm2"]
        and row["hd3_db"] < targets["max_hd3_db"]
        and row["input_referred_noise_vrms"] < targets["max_input_noise_vrms"]
        and row["equalized_eye_width_ui"] > targets["min_eye_width_ui"]
        and row["equalized_eye_height_mv"] > targets["min_eye_height_v"] * 1000
    )


def csv_value(value):
    if isinstance(value, bool):
        return str(value)
    return value if isinstance(value, str) else repr(value)


def reconcile():
    validation = json.loads(original_file(f"{EVIDENCE}/signoff_validation.json"))
    selected = json.loads(original_file(f"{EVIDENCE}/selected_design.json"))
    csv_rows = list(csv.DictReader(io.StringIO(original_file(f"{EVIDENCE}/pvt_metrics.csv").decode())))
    rows = validation["pvt_metrics"]
    expected_corners = set(itertools.product(("tt", "ss", "ff", "sf", "fs"),
                                            (1.14, 1.20, 1.26), (0.0, 27.0, 125.0)))
    corner_fields = ["process", "vdd_v", "temperature_c"]
    cases = [tuple(row[field] for field in corner_fields) for row in rows]
    must(len(rows) == len(csv_rows) == len(expected_corners) == 45, "Expected 45 rows per file")
    must(set(cases) == expected_corners, "Historical corner identities differ from legacy target")
    must([row["corner_index"] for row in rows] == list(range(45)), "Index mismatch")

    design = validation["selected_design"]
    target = validation["target_specs"]
    nominal = validation["nominal_metrics"]
    for key in ("selected_design", "target_specs", "nominal_metrics"):
        must(selected[key] == validation[key], f"Selected file disagrees on {key}")
    config = json.loads(original_file("source/configs/pcie_gen2.json"))
    must(all(target[key] == value for key, value in config.items()), "Legacy target config mismatch")
    nominal_corner = cases.index(("tt", 1.20, 27.0))
    must(all(rows[nominal_corner][field] == value for field, value in nominal.items()),
         "Nominal summary differs from nominal corner row")

    numerical_passes = 0
    for index, (row, csv_row) in enumerate(zip(rows, csv_rows, strict=True)):
        must({key: csv_value(value) for key, value in row.items()} == csv_row,
             f"CSV and JSON differ in row {index}")
        must(all(math.isfinite(value) for value in row.values() if isinstance(value, (int, float))),
             f"Nonfinite value in row {index}")
        expected_peaking = row["peak_gain_db"] - row["low_freq_gain_db"]
        expected_power = row["vdd_v"] * design["ibias_amp"] * 1000.0
        expected_proxy = row["vdd_v"] - design["ibias_amp"] * design["rd_ohm"] / 2 - 0.4
        for field, expected in (("peaking_db", expected_peaking), ("power_mw", expected_power),
                                ("vds_margin_v", expected_proxy)):
            must(math.isclose(row[field], expected, rel_tol=1e-12, abs_tol=1e-12),
                 f"Independent arithmetic disagrees for {field} in row {index}")
        passing = numerical_pass(row, target)
        must(passing == row["pass_fail"], f"Stored threshold result disagrees for row {index}")
        numerical_passes += passing

    must(validation["pvt_corners"] == len(rows) and validation["pvt_passed"] == numerical_passes,
         "PVT count disagreement")
    summary = original_file(f"{EVIDENCE}/signoff_summary.txt").decode()
    nominal_strings = (
        f"PVT corners passed: {numerical_passes}/{len(rows)}",
        f"Peaking: {nominal['peaking_db']:.6f} dB",
        f"Peak frequency: {nominal['peak_freq_hz'] / 1e9:.6f} GHz",
        f"Gain at Nyquist: {nominal['gain_at_nyquist_db']:.6f} dB",
        f"HD3: {nominal['hd3_db']:.6f} dB",
        f"Input-referred noise: {nominal['input_referred_noise_vrms'] * 1000:.6f} mVrms",
        f"Equalized eye: {nominal['equalized_eye_width_ui']:.6f} UI x {nominal['equalized_eye_height_mv']:.6f} mV",
        f"Power: {nominal['power_mw']:.6f} mW",
        f"Area: {nominal['area_mm2']:.9f} mm^2",
    )
    must(all(label in summary for label in nominal_strings), "Text report differs from nominal metrics")

    raw_hashes = validation["raw_file_sha256"]
    legacy_raw_root = Path("/mnt/d/nebula_hackathon/results/rl_optimization/reused_pvt")
    expected_raw_paths = {legacy_raw_root / f"c_{index:02d}" / f"{analysis}_{index}.txt"
                          for index, analysis in itertools.product(range(45), ANALYSES)}
    must(set(map(Path, raw_hashes)) == expected_raw_paths, "Raw ledger paths differ from expected set")
    must(all(re.fullmatch(r"[a-f0-9]{64}", digest) for digest in raw_hashes.values()),
         "Invalid SHA-256 string")
    present_paths = [Path(path) for path in raw_hashes if Path(path).is_file()]
    verified_bytes = sum(hashlib.sha256(path.read_bytes()).hexdigest() == raw_hashes[str(path)]
                         for path in present_paths)
    must(verified_bytes == len(present_paths), "Historical raw hash mismatch")

    branch_drop = design["ibias_amp"] / 2 * (design["rd_ohm"] + design["rs_ohm"])
    return {
        "commit": ORIGINAL,
        "summary_classification": "historical_arithmetic_verified",
        "electrical_claim": "unverified",
        "csv_json_rows_equal": len(rows),
        "exact_distinct_corner_triples": len(set(cases)),
        "historical_numeric_predicate_passed": numerical_passes,
        "negative_vds_proxy_margin_count": sum(row["vds_margin_v"] < 0.0 for row in rows),
        "equalized_eye_height_reduction_count": sum(
            row["equalized_eye_height_mv"] < row["raw_eye_height_mv"] for row in rows
        ),
        "raw_hash_entries": len(raw_hashes),
        "raw_unique_digests": len(set(raw_hashes.values())),
        "raw_files_available_at_recorded_paths": len(present_paths),
        "raw_hashes_verified_against_bytes": verified_bytes,
        "balanced_assumption_resistor_drop_v": branch_drop,
        "balanced_assumption_nominal_vdd_minus_resistor_drop_v": target["nominal_vdd"] - branch_drop,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", action="store_true", help="Emit SHA-256 inventory instead of metrics")
    args = parser.parse_args()
    print(json.dumps(snapshot() if args.inventory else reconcile(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
