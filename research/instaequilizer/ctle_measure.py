"""Run isolated SPICE harmonic and differential noise measurements."""

from __future__ import annotations

import argparse
import json
import math
import re
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import numpy as np

from . import bias_revision, ctle
from .metrics import (
    MAX_HD3_DELTA_DB, PSD_UNITS, SETTLING_PERIODS, WINDOW_PERIODS, NoiseSweep,
    integrate_noise, measure_hd3,
)
from .pdk import verify
from .spice import (
    EvidenceError, execute, read_log_sweep, read_wrdata, seal, sha256, verify_evidence, write_json,
)

AC_COLUMNS = ("frequency", "in_r", "in_i", "out_r", "out_i")
NOISE_COLUMNS = ("frequency", "psd_in", "psd_out")
WRDATA = "set wr_singlescale\nset wr_vecnames\nset numdgt=16\n"
THERMAL_SWEEP = NoiseSweep(1e3, 1e6, 100, 1e3, 1e6)
THERMAL_R_OHM = 1000
THERMAL_C_F = 1e-9
THERMAL_TEMP_C = 27
BOLTZMANN_J_PER_K = 1.380649e-23
THERMAL_TOLERANCE = 0.005
CTLE_SWEEP = NoiseSweep(1e5, 1e10, 100, 1e5, 2.5e9)
HD3_STEPS_PER_PERIOD = (128, 256)
MANUAL_VERSIONS = {"v1": ctle.REFERENCE, "v2": bias_revision.REVISED}
V2_PROTOCOL = Path(__file__).resolve().parents[1] / "bias-revision-receiver-protocol.md"
THERMAL_CORE = f"""Independent differential resistor thermal noise reference v1
.temp {THERMAL_TEMP_C}
Vdrive vid 0 AC 1
Ep inp 0 vid 0 0.5
En inn 0 vid 0 -0.5
Rp inp outp {THERMAL_R_OHM}
Rn inn outn {THERMAL_R_OHM}
Cp outp 0 {THERMAL_C_F}
Cn outn 0 {THERMAL_C_F}
"""


def ac_deck(circuit: str, sweep: NoiseSweep) -> str:
    """Write the differential complex gain calibration across the noise sweep."""
    return f"""{circuit}
.control
{WRDATA}ac dec {sweep.points_per_decade} {sweep.start_hz} {sweep.stop_hz}
let in_r = real(v(inp)-v(inn))
let in_i = imag(v(inp)-v(inn))
let out_r = real(v(outp)-v(outn))
let out_i = imag(v(outp)-v(outn))
wrdata raw.tsv in_r in_i out_r out_i
quit
.endc
.end
"""


def noise_deck(circuit: str, sweep: NoiseSweep) -> str:
    """Measure squared differential noise referred to the 1 V input source."""
    return f"""{circuit}
.control
{WRDATA}set sqrnoise
noise v(outp,outn) Vdrive dec {sweep.points_per_decade} {sweep.start_hz} {sweep.stop_hz}
setplot noise1
let psd_in = inoise_spectrum
let psd_out = onoise_spectrum
wrdata raw.tsv psd_in psd_out
quit
.endc
.end
"""


def _run_measurement(
    root: Path, name: str, deck: str, executable: str, inputs: dict,
    measure: Callable[[Path], dict], *, expected_tool_sha256: str | None = None,
) -> tuple[Path, dict]:
    declared = {
        **inputs, "measurement_protocol_version": 1, "numpy_version": np.__version__,
    }
    directory, metadata = execute(root, name, deck, executable, declared,
                                  expected_tool_sha256=expected_tool_sha256)
    if metadata["execution_status"] != "completed":
        result = {"measurement_status": "not_run"}
    else:
        try:
            values = measure(directory / "raw.tsv")
            json.dumps(values, allow_nan=False)
        except (ArithmeticError, ValueError) as error:
            result = {"measurement_status": "invalid", "reason": str(error)}
        else:
            result = {"measurement_status": "valid", **values}
    sealed = seal(directory, metadata, result)
    if expected_tool_sha256 is not None:
        try:
            actual = verify_evidence(directory)
            # JSON encodes a declared tuple of vector names as an array.
            if (json.dumps(actual, sort_keys=True, allow_nan=False) !=
                    json.dumps(sealed, sort_keys=True, allow_nan=False)
                    or json.dumps(actual["inputs"], sort_keys=True, allow_nan=False) !=
                    json.dumps(declared, sort_keys=True, allow_nan=False)
                    or actual["analysis"] != name
                    or (directory / "deck.cir").read_bytes() != deck.encode("utf-8")
                    or actual["tool_sha256"] != expected_tool_sha256
                    or sha256(Path(executable)) != expected_tool_sha256):
                raise EvidenceError("measurement evidence differs from the declared live inputs")
        except (OSError, ValueError) as error:
            measurement = "invalid" if metadata["execution_status"] == "completed" else "not_run"
            result = {"measurement_status": measurement, "provenance_status": "invalid", "reason": str(error)}
        else:
            result = {**result, "provenance_status": "verified"}
    return directory, {**result, "execution_status": metadata["execution_status"],
                       "execution_failure_reason": metadata["failure_reason"]}


def _read_sweep(path: Path, columns: tuple[str, ...], sweep: NoiseSweep) -> np.ndarray:
    sweep.grid()
    return np.asarray(read_log_sweep(path, columns, sweep.start_hz, sweep.stop_hz, sweep.points_per_decade))


def _measure_calibration(path: Path, sweep: NoiseSweep) -> tuple[dict, np.ndarray]:
    _, in_r, in_i, out_r, out_i = _read_sweep(path, AC_COLUMNS, sweep).T
    excitation = in_r + 1j * in_i
    source_error = float(np.max(np.abs(excitation - 1)))
    if source_error > 1e-9:
        raise EvidenceError("AC excitation is not 1 + 0j V differential")
    gain = (out_r + 1j * out_i) / excitation
    gain_mag = np.abs(gain)
    if not np.isfinite(gain_mag).all() or (gain_mag <= 0).any():
        raise EvidenceError("invalid differential AC gain for noise calibration")
    return {"max_input_error_v": source_error, "points": len(gain)}, gain


def _thermal_reference(
    result: dict, frequencies_hz: np.ndarray, input_psd: np.ndarray, output_psd: np.ndarray,
) -> dict:
    constant_psd = 8 * BOLTZMANN_J_PER_K * (THERMAL_TEMP_C + 273.15) * THERMAL_R_OHM
    start, stop = THERMAL_SWEEP.band_start_hz, THERMAL_SWEEP.band_stop_hz
    u = 2 * math.pi * THERMAL_R_OHM * THERMAL_C_F
    analytic_input_rms = math.sqrt(constant_psd * (stop - start))
    analytic_output_rms = math.sqrt(constant_psd * (math.atan(u * stop) - math.atan(u * start)) / u)
    input_error = abs(result["input_noise_v_rms"] / analytic_input_rms - 1)
    output_error = abs(result["output_noise_v_rms"] / analytic_output_rms - 1)
    input_spectrum_error = float(np.max(np.abs(input_psd / constant_psd - 1)))
    analytic_output_psd = constant_psd / (1 + (u * frequencies_hz) ** 2)
    output_spectrum_error = float(np.max(np.abs(output_psd / analytic_output_psd - 1)))
    error = max(input_error, output_error, input_spectrum_error, output_spectrum_error)
    return {
        "known_answer_status": "passed" if error <= THERMAL_TOLERANCE else "failed",
        "analytic_input_noise_v_rms": analytic_input_rms,
        "analytic_output_noise_v_rms": analytic_output_rms,
        "input_rms_relative_error": input_error,
        "output_rms_relative_error": output_error,
        "max_input_psd_relative_error": input_spectrum_error,
        "max_output_psd_relative_error": output_spectrum_error,
    }


def _run_noise_pair(
    root: Path, name: str, circuit: str, sweep: NoiseSweep, executable: str, inputs: dict,
    answer: Callable[[dict, np.ndarray, np.ndarray, np.ndarray], dict] | None = None, *,
    expected_tool_sha256: str | None = None,
) -> dict:
    inputs = {**inputs, "noise_sweep": asdict(sweep)}
    ac_dir, ac_result = _run_measurement(
        root, f"{name}-ac", ac_deck(circuit, sweep), executable,
        {**inputs, "columns": AC_COLUMNS}, lambda path: _measure_calibration(path, sweep)[0],
        expected_tool_sha256=expected_tool_sha256,
    )
    ac_record = _report_entry(ac_dir, ac_result)
    if ac_result["measurement_status"] != "valid":
        return {"ac_calibration": ac_record, "noise": {"measurement_status": "not_run"}}
    verify_evidence(ac_dir)
    _, gain = _measure_calibration(ac_dir / "raw.tsv", sweep)

    def measure(path: Path) -> dict:
        frequency, input_psd, output_psd = _read_sweep(path, NOISE_COLUMNS, sweep).T
        values = integrate_noise(frequency, input_psd, output_psd, np.abs(gain), sweep, units=PSD_UNITS)
        if answer is not None:
            values.update(answer(values, frequency, input_psd, output_psd))
        return values

    noise_dir, noise_result = _run_measurement(
        root, name, noise_deck(circuit, sweep), executable, {
            **inputs, "columns": NOISE_COLUMNS, "noise_psd_units": PSD_UNITS,
            "ac_calibration_run": ac_dir.name,
            "ac_calibration_manifest_sha256": ac_record["manifest_sha256"],
        }, measure, expected_tool_sha256=expected_tool_sha256,
    )
    return {"ac_calibration": ac_record, "noise": _report_entry(noise_dir, noise_result)}


def run_thermal_reference(root: Path, executable: str) -> dict:
    """Run a real SPICE resistor noise check and compare to a closed-form answer."""
    return _run_noise_pair(root, "thermal-noise", THERMAL_CORE, THERMAL_SWEEP, executable, {
        "evidence_class": "ideal_resistor_thermal_noise_known_answer",
        "resistor_ohm_each_leg": THERMAL_R_OHM, "capacitor_f_each_leg": THERMAL_C_F,
        "temperature_c": THERMAL_TEMP_C, "relative_error_tolerance": THERMAL_TOLERANCE,
    }, _thermal_reference)


def _report_entry(path: Path, result: dict) -> dict:
    return {
        "evidence": str(path), "manifest_sha256": sha256(path / "manifest.json"), **result,
    }


def _verify_ctle_parent(
    report_path: Path, identity: dict, model: Path, *, manual_version: str = "v1",
    expected_sha256: str | None = None,
) -> dict:
    design, corner = MANUAL_VERSIONS[manual_version], ctle.Corner()
    digest = sha256(report_path)
    if (expected_sha256 is not None and digest != expected_sha256) or (
        manual_version == "v2" and expected_sha256 is None
    ):
        raise EvidenceError("manual CTLE parent report digest is missing or differs from the declared SHA-256")
    report = json.loads(report_path.read_text())
    scope = "nominal_and_control" if manual_version == "v1" else "nominal_and_five_prior_op_failures_only"
    if report["scope"] != scope or report["design"] != asdict(design):
        raise EvidenceError("requires the nominal manual-bridge report")
    if manual_version == "v2" and (
        not re.fullmatch(r"bridge-bias-v2-[a-f0-9]{32}", report["experiment_id"])
        or report["protocol_sha256"] != sha256(bias_revision.PROTOCOL)
        or report["subset_screen_status"] != "passed"
        or not bias_revision.screen_met(report["runs"])
    ):
        raise EvidenceError("requires the sealed six-point v2 common-mode revision report")
    nominal = [item for item in report["runs"] if item["corner"] == asdict(corner)]
    if len(nominal) != 1:
        raise EvidenceError("requires exactly one nominal manual CTLE corner")
    expected_inputs = {
        "experiment_id": report["experiment_id"], "protocol_version": 1,
        "evidence_class": "schematic_manual_bridge", "design": asdict(design),
        "corner": asdict(corner), "pdk": identity,
    }
    parents = {}
    for analysis in ("op", "ac", "tran"):
        run_id = nominal[0]["analyses"][analysis]["run_id"]
        if not re.fullmatch(f"ctle-{analysis}-[a-f0-9]{{32}}", run_id):
            raise EvidenceError(f"invalid parent {analysis} run ID")
        path = report_path.parent / run_id
        manifest_digest = sha256(path / "manifest.json")
        expected_digest = nominal[0]["analyses"][analysis]["manifest_sha256"]
        if manifest_digest != expected_digest:
            raise EvidenceError(f"{analysis} manifest differs from the parent report")
        manifest = verify_evidence(path)
        expected_deck = ctle.deck(design, corner, model, analysis)
        if (manifest["analysis"] != f"ctle-{analysis}"
                or manifest["execution_status"] != "completed"
                or any(manifest["inputs"].get(key) != value for key, value in expected_inputs.items())
                or (path / "deck.cir").read_text() != expected_deck):
            raise EvidenceError(f"{analysis} parent is incomplete or incompatible")
        if analysis != "op":
            parent_op = parents["op"]
            if (manifest["inputs"].get("op_run_id") != parent_op["run_id"]
                    or manifest["inputs"].get("op_manifest_sha256") != parent_op["manifest_sha256"]):
                raise EvidenceError(f"{analysis} parent has incompatible OP lineage")
        metrics = json.loads((path / "metrics.json").read_text())
        if metrics["measurement_status"] != "valid":
            raise EvidenceError(f"{analysis} parent measurement is invalid")
        if analysis in ("op", "tran"):
            measured = ctle.measure_bias(path / "raw.tsv", design, corner, analysis)
            if metrics["physical_status"] != "passed" or measured["physical_status"] != "passed":
                raise EvidenceError(f"{analysis} parent did not pass physical checks")
        else:
            ctle.measure_ac(path / "raw.tsv", design)
        parents[analysis] = {"run_id": run_id, "manifest_sha256": manifest_digest}
    result = {"ctle_parent_experiment_id": report["experiment_id"], "ctle_parent_runs": parents}
    if manual_version == "v2":
        result.update(manual_design_version=manual_version, ctle_parent_report_sha256=digest,
                      v2_receiver_protocol_sha256=sha256(V2_PROTOCOL))
    return result


def _run_hd3(
    root: Path, executable: str, design: ctle.Design, corner: ctle.Corner, model: Path, inputs: dict,
    *, expected_tool_sha256: str | None = None,
) -> dict:
    stop = (SETTLING_PERIODS + 2 * WINDOW_PERIODS) / ctle.NYQUIST
    columns = ctle.tran_columns()
    measurements = []
    for points_per_period in HD3_STEPS_PER_PERIOD:
        step = 1 / (points_per_period * ctle.NYQUIST)

        def measure(path: Path) -> dict:
            physical = ctle.measure_bias(path, design, corner, "tran", step_s=step, stop_s=stop)
            if physical["physical_status"] != "passed":
                return {**physical, "measurement_status": "not_run", "reason": "physical checks failed"}
            index = {column: i for i, column in enumerate(columns)}
            raw = np.asarray(read_wrdata(path, columns))
            input_v = raw[:, index["inp_v"]] - raw[:, index["inn_v"]]
            output_v = raw[:, index["outp_v"]] - raw[:, index["outn_v"]]
            try:
                harmonics = measure_hd3(
                    raw[:, 0], output_v, ctle.NYQUIST,
                    input_voltage_v=input_v, expected_input_v_peak=ctle.AMPLITUDE,
                )
            except EvidenceError as error:
                return {**physical, "measurement_status": "invalid", "reason": str(error)}
            return {**physical, **harmonics}

        deck = ctle.deck(design, corner, model, "tran", step_s=step, stop_s=stop)
        directory, metrics = _run_measurement(
            root, f"ctle-hd3-{points_per_period}", deck, executable, {
                **inputs, "columns": columns, "tone_hz": ctle.NYQUIST,
                "input_differential_v_peak": ctle.AMPLITUDE, "maximum_step_s": step, "stop_s": stop,
            }, measure, expected_tool_sha256=expected_tool_sha256,
        )
        measurements.append(_report_entry(directory, metrics))
    coarse, fine = measurements
    comparison = {"comparison_status": "not_run"}
    if "hd3_dbc" in coarse and "hd3_dbc" in fine:
        delta = abs(coarse["hd3_dbc"] - fine["hd3_dbc"])
        comparison = {
            "comparison_status": "passed" if delta <= MAX_HD3_DELTA_DB else "failed",
            "difference_dbc": delta, "tolerance_db": MAX_HD3_DELTA_DB,
        }
    return {"coarse": coarse, "fine": fine, **comparison}


def run_ctle_reference(
    root: Path, executable: str, pdk_root: Path, parent_report: Path, *, manual_version: str = "v1",
    expected_parent_sha256: str | None = None,
) -> dict:
    """Measure a versioned manual design after authenticating nominal M3 evidence."""
    design, corner = MANUAL_VERSIONS[manual_version], ctle.Corner()
    identity, model = verify(pdk_root, corner.process)
    parents = _verify_ctle_parent(parent_report, identity, model, manual_version=manual_version,
                                  expected_sha256=expected_parent_sha256)
    experiment_id = f"bridge-measure-{manual_version}-{uuid4().hex}"
    inputs = {
        **parents, "evidence_class": "schematic_manual_bridge", "experiment_id": experiment_id,
        "design": asdict(design), "corner": asdict(corner), "pdk": identity,
    }
    hd3 = _run_hd3(root, executable, design, corner, model, inputs)
    noise = _run_noise_pair(
        root, "ctle-noise", ctle.core(design, corner, model) + ctle.drive(design),
        CTLE_SWEEP, executable, inputs,
    )
    report_path = root.resolve() / f"{experiment_id}.json"
    result = {
        **parents, "experiment_id": experiment_id, "evidence": str(report_path),
        "hd3": hd3, **noise, "spec_status": "not_assessed",
    }
    write_json(report_path, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--pdk-root", type=Path)
    parser.add_argument("--ctle-parent", type=Path, help="nominal manual-bridge report JSON")
    parser.add_argument("--ctle-parent-sha256", help="expected manual-bridge report digest, required for v2")
    parser.add_argument("--manual-version", choices=tuple(MANUAL_VERSIONS), default="v1")
    args = parser.parse_args()
    if bool(args.ctle_parent) != bool(args.pdk_root):
        parser.error("--ctle-parent and --pdk-root must be supplied together")
    if args.manual_version == "v2" and (not args.ctle_parent or not args.ctle_parent_sha256):
        parser.error("v2 requires the --ctle-parent report and --ctle-parent-sha256")
    if args.ctle_parent_sha256 and not args.ctle_parent:
        parser.error("--ctle-parent-sha256 requires --ctle-parent")
    if args.ctle_parent:
        try:
            result = run_ctle_reference(args.output, args.ngspice, args.pdk_root, args.ctle_parent,
                                        manual_version=args.manual_version,
                                        expected_parent_sha256=args.ctle_parent_sha256)
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.exit(1, f"CTLE measurement unavailable: {error}\n")
        valid = (result["hd3"]["comparison_status"] == "passed"
                 and result["noise"]["measurement_status"] == "valid")
    else:
        result = run_thermal_reference(args.output, args.ngspice)
        valid = result["noise"].get("known_answer_status") == "passed"
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
