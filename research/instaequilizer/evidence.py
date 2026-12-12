"""Verify or export a sealed run without opening the simulator."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .spice import EvidenceError, read_wrdata, sha256, verify_evidence


def verify_run(run: Path, expected_manifest_sha256: str | None = None) -> dict:
    manifest = run / "manifest.json"
    if manifest.is_symlink():
        raise EvidenceError("manifest cannot be a symlink")
    manifest_digest = sha256(manifest)
    if expected_manifest_sha256 is not None and manifest_digest != expected_manifest_sha256:
        raise EvidenceError("manifest differs from the supplied SHA-256")
    metadata = verify_evidence(run)
    metrics = json.loads((run / "metrics.json").read_text())
    return {
        "run_id": metadata["run_id"],
        "manifest_sha256": manifest_digest,
        "execution_status": metadata["execution_status"],
        "execution_failure_reason": metadata["failure_reason"],
        "metrics": metrics,
    }


def export(run: Path, destination: Path, expected_manifest_sha256: str | None = None) -> dict:
    result = verify_run(run, expected_manifest_sha256)
    with ZipFile(destination, "x", compression=ZIP_DEFLATED) as archive:
        for path in sorted(run.iterdir()):
            archive.write(path, arcname=f"{run.name}/{path.name}")
    return {**result, "archive": str(destination.resolve()), "archive_sha256": sha256(destination)}


def independent_rc_check(run: Path) -> dict:
    """Check the raw complex RC response using the circuit current balance."""
    metadata = verify_evidence(run)
    inputs = metadata["inputs"]
    if metadata["analysis"] != "rc" or metadata["execution_status"] != "completed":
        raise EvidenceError("requires a completed RC analysis")
    data = read_wrdata(run / "raw.tsv", ("frequency", "in_r", "in_i", "out_r", "out_i"))
    if len(data) != 401 or not math.isclose(data[0][0], 1e6) or not math.isclose(data[-1][0], 1e10):
        raise EvidenceError("unexpected reference sweep coverage")
    product = inputs["resistance_ohm"] * inputs["capacitance_f"]
    maximum_residual = 0.0
    maximum_source_error = 0.0
    for frequency, in_r, in_i, out_r, out_i in data:
        voltage = complex(in_r, in_i)
        out = complex(out_r, out_i)
        # Normalize KCL by the nonzero equivalent input current.
        input_current = 2j * math.pi * frequency * product * voltage
        if not input_current:
            raise EvidenceError("zero equivalent input current")
        residual = (out + 2j * math.pi * frequency * product * out - input_current) / input_current
        maximum_residual = max(maximum_residual, abs(residual))
        maximum_source_error = max(maximum_source_error, abs(voltage - 1))
    if maximum_residual >= 1e-6 or maximum_source_error >= 1e-9:
        raise EvidenceError("independent RC current balance or input calibration failed")
    return {
        "data_rows": len(data),
        "max_relative_kcl_residual": maximum_residual,
        "max_differential_source_error_v": maximum_source_error,
    }


def independent_legacy_op_check(run: Path) -> dict:
    """Recompute resistor currents and the supply of the A01 counterexample."""
    metadata = verify_evidence(run)
    if metadata["analysis"] != "legacy-op" or metadata["execution_status"] != "completed":
        raise EvidenceError("requires a completed historical-design reproduction")
    inputs = metadata["inputs"]
    columns = tuple(inputs["columns"])
    rows = read_wrdata(run / "raw.tsv", columns)
    if len(rows) != 1:
        raise EvidenceError("expected one legacy operating point")
    data = dict(zip(columns, rows[0]))
    design = inputs["design"]
    supply, tail = data["vdd_v"], data["tail_v"]
    rd, rs, ib = (design[key] for key in ("rd_ohm", "rs_ohm", "ibias_amp"))
    i_load = sum((supply - data[key]) / rd for key in ("p_d_v", "n_d_v"))
    i_tail = sum((data[key] - tail) / rs for key in ("p_s_v", "n_s_v"))
    if not math.isclose(i_load, data["vdd_supply_a"], abs_tol=1e-7, rel_tol=0.001):
        raise EvidenceError("load current does not reconcile with measured supply current")
    if not math.isclose(i_tail, ib, abs_tol=1e-7, rel_tol=0.001):
        raise EvidenceError("source resistor currents do not reconcile with the imposed current")
    return {
        "balanced_resistor_burden_v": ib * (rd + rs) / 2,
        "tail_node_v": tail,
        "load_resistor_current_a": i_load,
        "tail_resistor_current_a": i_tail,
        "vdd_supply_from_resistor_currents_w": supply * i_load,
        "ideal_sink_delivered_power_w": -ib * tail,
        "tail_below_ground": tail < -1e-3,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--manifest-sha256")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--export", type=Path)
    options.add_argument("--independent-rc", action="store_true")
    options.add_argument("--independent-legacy-op", action="store_true")
    args = parser.parse_args()
    try:
        if args.export:
            result = export(args.run, args.export, args.manifest_sha256)
        else:
            result = verify_run(args.run, args.manifest_sha256)
            if args.independent_rc:
                result["independent_rc"] = independent_rc_check(args.run)
            if args.independent_legacy_op:
                result["independent_legacy_op"] = independent_legacy_op_check(args.run)
    except (EvidenceError, OSError, json.JSONDecodeError, KeyError) as error:
        parser.exit(1, f"Evidence invalid: {error}\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
