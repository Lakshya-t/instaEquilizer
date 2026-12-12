"""Characterize selected SKY130A 1.8 V MOS profiles using real DC sweeps."""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from .pdk import PdkValidationError, verify
from .spice import EvidenceError, execute, read_wrdata, seal


@dataclass(frozen=True)
class Profile:
    name: str
    mos: str
    polarity: int
    width_um: float
    length_um: float
    body_bias_v: float
    explicit_diffusion: bool


PROFILES = (
    Profile("nmos-bias", "nfet_01v8", 1, 4.0, 0.5, 0.0, True),
    Profile("nmos-input", "nfet_01v8", 1, 4.0, 0.15, 0.3, True),
    Profile("nmos-legacy", "nfet_01v8", 1, 60.0, 0.22608492, 0.0, False),
    Profile("pmos-bias", "pfet_01v8", -1, 4.0, 0.5, 0.0, True),
)
CASES = (
    ("tt", 27), ("ff", 27), ("ss", 27), ("sf", 27), ("fs", 27), ("tt", 0), ("tt", 125),
)
AXES = ("gate", "drain")
TERMINALS = ("d", "g", "s", "b")
MODEL_VECTORS = {
    "model_id_a": "id", "gm_s": "gm", "gds_s": "gds", "gmbs_s": "gmbs", "model_vdsat_v": "vdsat",
    "model_vth_v": "vth", "cgg_f": "cgg", "cdd_f": "cdd", "model_w_m": "w", "model_l_m": "l",
    "model_nf": "nf",
}
PROFILE_COLUMNS = (
    *(f"{term}_v" for term in TERMINALS), *(f"{term}_a" for term in TERMINALS), *MODEL_VECTORS,
)
COLUMNS = ("v-sweep",) + tuple(
    f"p{index}_{vector}" for index in range(len(PROFILES)) for vector in PROFILE_COLUMNS
)
CHARGE_ORDER = ("g", "d", "s", "b")
CHARGE_VECTORS = {f"c{i}{j}_f": f"c{i}{j}" for i in CHARGE_ORDER for j in CHARGE_ORDER}
ADDITIONAL_MODEL_VECTORS = {key: value for key, value in CHARGE_VECTORS.items() if key not in MODEL_VECTORS}
PROFILE_COLUMNS_V2 = (*PROFILE_COLUMNS, *ADDITIONAL_MODEL_VECTORS)
COLUMNS_V2 = ("v-sweep",) + tuple(
    f"p{index}_{vector}" for index in range(len(PROFILES)) for vector in PROFILE_COLUMNS_V2
)
STEP_V = 0.01
LAST_V = 1.5
ROW_COUNT = 151
FIXED_GATE_V = 0.9
FIXED_DRAIN_V = 0.6
DERIVATIVE_INDEX = 120
DIFFUSION = {"ad": 1.16, "as": 1.16, "pd": 8.58, "ps": 8.58, "nrd": 0.0725, "nrs": 0.0725}


def build_deck(entrypoint: Path, corner: str, temperature: int, axis: str, version: int = 1) -> str:
    if any(char in str(entrypoint) for char in ('"', "\n", "\r", "\\")):
        raise EvidenceError("unsupported PDK entrypoint path for a quoted .lib directive")
    components = [
        f"SKY130A device characterization protocol v{version}: {corner}, {temperature} C, {axis} sweep",
        f'.lib "{entrypoint.as_posix()}" {corner}',
        f".temp {temperature}",
        ".options scale=1.0u reltol=1e-5 abstol=1e-13",
        f"Vg grid_g 0 DC {FIXED_GATE_V}",
        f"Vd grid_d 0 DC {FIXED_DRAIN_V}",
    ]
    controls = []
    save_vectors = []
    model_vectors = {**MODEL_VECTORS, **ADDITIONAL_MODEL_VECTORS} if version == 2 else MODEL_VECTORS
    columns = COLUMNS_V2 if version == 2 else COLUMNS
    for index, profile in enumerate(PROFILES):
        model = f"sky130_fd_pr__{profile.mos}"
        diffusion = "".join(f" {key}={value}" for key, value in DIFFUSION.items()) if profile.explicit_diffusion else ""
        components.extend([
            f"X{index} d{index} g{index} s{index} b{index} {model}"
            f" w={profile.width_um} l={profile.length_um} nf=1{diffusion}",
            f"Egbias{index} gref{index} sref{index} grid_g 0 {profile.polarity}",
            f"Edbias{index} dref{index} sref{index} grid_d 0 {profile.polarity}",
            f"Vsbias{index} sref{index} 0 DC {profile.polarity * profile.body_bias_v}",
            *(f"V{term}{index} {term}ref{index} {term}{index} 0" for term in TERMINALS[:-1]),
            f"Vb{index} 0 b{index} 0",
        ])
        controls.extend(f"let p{index}_{term}_v = v({term}{index})" for term in TERMINALS)
        controls.extend(f"let p{index}_{term}_a = i(V{term}{index})" for term in TERMINALS)
        for label, vector in model_vectors.items():
            selector = f"@m.x{index}.m{model}[{vector}]"
            save_vectors.append(selector)
            controls.append(f"let p{index}_{label} = {selector}")
    stimulus = {"gate": "Vg", "drain": "Vd"}[axis]
    lines = [
        *components, ".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=16", "set num_threads=1",
        *(f"save {selector}" for selector in ("all", *save_vectors)),
        f"dc {stimulus} 0 {LAST_V} {STEP_V}", *controls,
        f"wrdata raw.tsv {' '.join(columns[1:])}", "quit", ".endc", ".end",
    ]
    return "\n".join(lines) + "\n"


def sample(values: dict, profile: Profile) -> dict:
    vgs = profile.polarity * (values["g_v"] - values["s_v"])
    vds = profile.polarity * (values["d_v"] - values["s_v"])
    drain = profile.polarity * values["d_a"]
    margin = vds - abs(values["model_vdsat_v"])
    region = None
    if drain > 1e-9 and vds > 0 and vgs >= abs(values["model_vth_v"]):
        region = "vds_at_or_above_abs_vdsat" if margin >= 0.0 else "vds_below_abs_vdsat"
    return {
        **values, "normalized_gate_v": vgs, "normalized_drain_v": vds, "normalized_drain_a": drain,
        "reverse_body_bias_v": profile.polarity * (values["s_v"] - values["b_v"]),
        "normalized_vds_minus_abs_vdsat_v": margin,
        "gm_over_abs_drain_a_per_v": values["gm_s"] / abs(drain) if abs(drain) > 1e-9 else None,
        "model_region_indicator": region,
    }


def charge_residuals(values: dict) -> tuple[float, float, float]:
    matrix = [[values[f"c{i}{j}_f"] for j in CHARGE_ORDER] for i in CHARGE_ORDER]
    row_error = max(abs(math.fsum(row)) for row in matrix)
    column_error = max(abs(math.fsum(column)) for column in zip(*matrix))
    limit = 1e-21 + 1e-9 * max(abs(value) for row in matrix for value in row)
    return row_error, column_error, limit


def profile_metrics(rows: list[dict], profile: Profile, axis: str, index: int, version: int) -> dict:
    prefix = f"p{index}_"
    columns = PROFILE_COLUMNS_V2 if version == 2 else PROFILE_COLUMNS
    samples = [sample({key: row[f"{prefix}{key}"] for key in columns}, profile) for row in rows]
    max_bias_error = 0.0
    max_kcl = 0.0
    issues = set()
    for row, values in zip(rows, samples):
        gate = row["v-sweep"] if axis == "gate" else FIXED_GATE_V
        drain = row["v-sweep"] if axis == "drain" else FIXED_DRAIN_V
        max_bias_error = max(max_bias_error, abs(gate - values["normalized_gate_v"]),
                             abs(drain - values["normalized_drain_v"]), abs(values["b_v"]),
                             abs(profile.body_bias_v - values["reverse_body_bias_v"]))
        currents = [values[f"{term}_a"] for term in TERMINALS]
        kcl = abs(sum(currents))
        max_kcl = max(max_kcl, kcl)
        if kcl > 20e-9 + 0.001 * max(map(abs, currents)):
            issues.add("terminal KCL outside protocol tolerance")
        if (not math.isclose(values["model_w_m"], profile.width_um * 1e-6, rel_tol=1e-8)
                or not math.isclose(values["model_l_m"], profile.length_um * 1e-6, rel_tol=1e-8)
                or values["model_nf"] != 1):
            issues.add("intrinsic model geometry differs from declared geometry")
    if max_bias_error > 1e-6:
        issues.add("terminal voltage differs from declared bias")
    high = samples[-1]
    must_be_positive = ("gm_s", "gds_s", "cgg_f") if version == 2 else ("gm_s", "gds_s", "cgg_f", "cdd_f")
    if not all(high[key] > 0 for key in must_be_positive) or not abs(high["model_vdsat_v"]):
        issues.add("high-bias intrinsic vectors failed sanity checks")
    on_guard = version == 1 or high["normalized_gate_v"] > abs(high["model_vth_v"])
    current_floor = 1e-6 if on_guard else 0.0
    if high["normalized_drain_a"] <= max(current_floor, 10 * abs(samples[0]["normalized_drain_a"])):
        issues.add("high-bias terminal current failed conduction check")
    charge_metrics = {}
    if version == 2:
        residuals = [charge_residuals(point) for point in samples]
        if any(max(row, column) > limit for row, column, limit in residuals):
            issues.add("intrinsic charge matrix failed reference invariance or charge conservation")
        charge_metrics = {
            "on_current_guard_applied": on_guard,
            "max_charge_row_residual_f": max(row for row, _, _ in residuals),
            "max_charge_column_residual_f": max(column for _, column, _ in residuals),
            "min_cdd_f": min(point["cdd_f"] for point in samples),
            "max_cdd_f": max(point["cdd_f"] for point in samples),
        }
    actual = (samples[DERIVATIVE_INDEX + 1]["normalized_drain_a"]
              - samples[DERIVATIVE_INDEX - 1]["normalized_drain_a"]) / (2 * STEP_V)
    model = samples[DERIVATIVE_INDEX]["gm_s" if axis == "gate" else "gds_s"]
    difference = abs(actual - model)
    if difference > max(20e-9, 0.2 * abs(model)):
        issues.add("terminal derivative disagrees with intrinsic model vector")
    return {
        **charge_metrics, "validation_status": "failed" if issues else "passed", "validation_failures": sorted(issues),
        "max_bias_error_v": max_bias_error, "max_terminal_kcl_residual_a": max_kcl,
        "max_abs_bulk_current_a": max(abs(values["b_a"]) for values in samples),
        "derivative_at_1p2_v": {"terminal_s": actual, "model_s": model, "absolute_error_s": difference},
        "selected_points": {str(step): samples[round(step / STEP_V)]
                            for step in (0.0, 0.2, 0.6, 0.8, 0.9, 1.2, 1.5)},
    }


def measure(path: Path, axis: str, version: int = 1) -> dict:
    columns = COLUMNS_V2 if version == 2 else COLUMNS
    rows = read_wrdata(path, columns)
    if len(rows) != ROW_COUNT:
        raise EvidenceError(f"expected {ROW_COUNT} DC sweep rows, found {len(rows)}")
    if any(abs(row[0] - index * STEP_V) > 1e-8 for index, row in enumerate(rows)):
        raise EvidenceError("incompatible or incomplete DC sweep grid")
    values = [dict(zip(columns, row)) for row in rows]
    profiles = {profile.name: profile_metrics(values, profile, axis, index, version)
                for index, profile in enumerate(PROFILES)}
    passed = all(profile["validation_status"] == "passed" for profile in profiles.values())
    return {"measurement_status": "valid", "verification_status": "passed" if passed else "failed",
            "sample_count": len(rows), "profiles": profiles}


def run(
    root: Path, executable: str, pdk_root: Path, corner: str, temperature: int, axis: str, version: int = 1,
) -> tuple[Path, dict]:
    identity, entrypoint = verify(pdk_root, corner)
    inputs = {
        "protocol_version": version, "evidence_class": "authenticated_device_characterization", "pdk": identity,
        "corner": corner, "temperature_c": temperature, "sweep_axis": axis,
        "sweep_step_v": STEP_V, "sweep_end_v": LAST_V, "fixed_gate_v": FIXED_GATE_V,
        "fixed_drain_v": FIXED_DRAIN_V, "diffusion_geometry_um": DIFFUSION,
        "columns": COLUMNS_V2 if version == 2 else COLUMNS,
        "profiles": [asdict(profile) for profile in PROFILES],
    }
    deck = build_deck(entrypoint, corner, temperature, axis, version)
    prefix = "device-v2" if version == 2 else "device"
    directory, metadata = execute(root, f"{prefix}-{corner}-{temperature}-{axis}", deck, executable, inputs)
    metrics = {"measurement_status": "not_run", "verification_status": "not_run"}
    if metadata["execution_status"] == "completed":
        try:
            metrics = measure(directory / "raw.tsv", axis, version)
        except EvidenceError as error:
            metrics.update(measurement_status="invalid", reason=str(error))
    seal(directory, metadata, metrics)
    return directory, {**metrics, "execution_status": metadata["execution_status"],
                       "execution_failure_reason": metadata["failure_reason"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--protocol-version", type=int, choices=(1, 2), default=1)
    parser.add_argument("--nominal-gate-only", action="store_true", help="run a single TT, 27 C gate-sweep smoke check")
    options = parser.parse_args()
    statuses = []
    cases = CASES[:1] if options.nominal_gate_only else CASES
    axes = AXES[:1] if options.nominal_gate_only else AXES
    for corner, temperature in cases:
        for axis in axes:
            try:
                directory, result = run(
                    options.output, options.ngspice, options.pdk_root, corner, temperature, axis,
                    options.protocol_version,
                )
            except PdkValidationError as error:
                report = {"provenance_status": "failed", "reason": str(error), "corner": corner,
                          "temperature_c": temperature, "axis": axis}
            else:
                report = {key: value for key, value in result.items() if key != "profiles"}
                report["evidence"] = str(directory)
                report["profile_failures"] = {name: data["validation_failures"]
                                              for name, data in result.get("profiles", {}).items()
                                              if data["validation_failures"]}
            print(json.dumps(report), flush=True)
            statuses.append(report.get("verification_status"))
    return 0 if all(status == "passed" for status in statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
