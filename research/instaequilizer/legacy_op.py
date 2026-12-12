"""Reproduce A01 with the historical CTLE circuit and authenticated models."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from .pdk import PdkValidationError, verify
from .spice import REPO, EvidenceError, execute, read_wrdata, seal

HISTORICAL = "d95bd38cb1d4155a8b84fb13e8ac6dea59bcc362"
ENGINE = "source/src/fast_pvt_engine.py"
DESIGN = "docs/evidence/selected_design.json"
TERMINALS = ("d", "g", "s", "b")
MODEL_PARAMETERS = ("id", "gm", "gds", "gmbs", "vdsat", "vth")
BRANCHES = ("p", "n")
COLUMNS = ("artifact_index", "vdd_v", "tail_v", "vdd_supply_a") + tuple(
    f"{branch}_{quantity}"
    for branch in BRANCHES
    for quantity in (
        "raw_v", "ch_v", "raw_supply_a",
        *(f"{term}_v" for term in TERMINALS),
        *(f"{term}_a" for term in TERMINALS),
        *(f"model_{param}" for param in MODEL_PARAMETERS),
    )
)


def historical_inputs() -> tuple[dict, dict, dict]:
    inputs = {}
    for path in (ENGINE, DESIGN):
        spec = f"{HISTORICAL}:{path}"
        blob = subprocess.check_output(["git", "-C", str(REPO), "show", spec], timeout=15)
        oid = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", spec], timeout=15)
        inputs[path] = {"git_blob": oid.decode().strip(), "sha256": hashlib.sha256(blob).hexdigest()}
        if path == DESIGN:
            selected = json.loads(blob)
    return selected["selected_design"], selected["target_specs"], inputs


def build_deck(entrypoint: Path, design: dict, specs: dict) -> str:
    if any(char in str(entrypoint) for char in ('"', "\n", "\r", "\\")):
        raise EvidenceError("unsupported PDK entrypoint path for a quoted .lib directive")
    vdd = specs["nominal_vdd"]
    components = [
        "Legacy selected CTLE with independent terminal probes (A01, protocol v1)",
        ".temp 27.000",
        ".options numdgt=7 reltol=1e-3 abstol=1e-12",
        f'.lib "{entrypoint.as_posix()}" tt',
        f"Vdd vdd 0 DC {vdd:.6f}",
        f"Ibias tail 0 DC {design['ibias_amp']:.8g}",
    ]
    controls = [
        ".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=16", "set num_threads=1",
        "op", "let artifact_index = 0", "setscale artifact_index", "let vdd_v = v(vdd)",
        "let tail_v = v(tail)", "let vdd_supply_a = -i(Vdd)",
    ]
    for branch, am, transistor in (("p", "0.5", "XM1"), ("n", "-0.5", "XM2")):
        number = transistor[-1]
        ports = (f"out{branch}", f"in{branch}_eq", f"src{branch}", "0")
        components.extend([
            f"{transistor} d{number} g{number} s{number} b{number} sky130_fd_pr__nfet_01v8"
            f" w={design['w_meter'] * 1e6:.8g} l={design['l_meter'] * 1e6:.8g} nf=1",
            f"Vraw_{branch} in_raw_{branch} 0 DC {0.55 * vdd:.6f} AC {am}",
            f"Rch{branch}1 in_raw_{branch} ch{branch} 25",
            f"Rch{branch}2 ch{branch} in{branch}_eq 25",
            f"Cch{branch} ch{branch} 0 250f",
            f"RD{branch} vdd out{branch} {design['rd_ohm']:.8g}",
            f"Cload{branch} out{branch} 0 {specs['output_load_farad']:.8g}",
            f"Rdeg{branch} src{branch} tail {design['rs_ohm']:.8g}",
            f"Cdeg{branch} src{branch} tail {design['cs_farad']:.8g}",
            *(f"V{term}{number} {node} {term}{number} 0" for term, node in zip(TERMINALS, ports)),
        ])
        controls.extend([
            f"let {branch}_raw_v = v(in_raw_{branch})",
            f"let {branch}_ch_v = v(ch{branch})",
            f"let {branch}_raw_supply_a = -i(Vraw_{branch})",
            *(f"let {branch}_{term}_v = v({term}{number})" for term in TERMINALS),
            *(f"let {branch}_{term}_a = i(V{term}{number})" for term in TERMINALS),
            *(f"let {branch}_model_{param} = @m.xm{number}.msky130_fd_pr__nfet_01v8[{param}]"
              for param in MODEL_PARAMETERS),
        ])
    controls.extend([f"wrdata raw.tsv {' '.join(COLUMNS[1:])}", "quit", ".endc", ".end"])
    return "\n".join(components + controls) + "\n"


def measure(path: Path, design: dict, specs: dict) -> dict:
    rows = read_wrdata(path, COLUMNS)
    if len(rows) != 1 or rows[0][0] != 0.0:
        raise EvidenceError("A01 requires exactly one `.op` row at artifact index zero")
    values = dict(zip(COLUMNS, rows[0]))
    vdd, tail, ivdd = (values[key] for key in ("vdd_v", "tail_v", "vdd_supply_a"))
    if abs(vdd - specs["nominal_vdd"]) > 1e-6:
        raise EvidenceError("unexpected A01 supply voltage")
    rd, rs, ibias = (design[key] for key in ("rd_ohm", "rs_ohm", "ibias_amp"))
    branch_values = {}
    raw_power = 0.0
    dissipation = 0.0
    physical_failures = []
    current_residuals = {}
    if not -1e-3 <= tail <= vdd + 1e-3:
        physical_failures.append("tail node outside supply rails")
    tail_delivered = -tail * ibias
    if tail_delivered > 1e-6:
        physical_failures.append("ideal tail sink delivers power")
    for name in BRANCHES:
        branch = {key.removeprefix(f"{name}_"): value
                  for key, value in values.items() if key.startswith(f"{name}_")}
        vd, vg, vs, vb = (branch[f"{term}_v"] for term in TERMINALS)
        id_, ig, is_, ib = (branch[f"{term}_a"] for term in TERMINALS)
        raw, ch, iraw = (branch[key] for key in ("raw_v", "ch_v", "raw_supply_a"))
        if abs(vb) > 1e-6 or abs(raw - 0.55 * vdd) > 1e-6:
            raise EvidenceError(f"unexpected A01 {name} bulk or input bias")
        drain_drop = vdd - vd
        source_drop = vs - tail
        vds = vd - vs
        margin = vds - abs(branch["model_vdsat"])
        residuals = {
            "device": id_ + ig + is_ + ib,
            "drain": drain_drop / rd - id_,
            "source": source_drop / rs + is_,
            "channel_1": (raw - ch) / 25 - iraw,
            "channel_2": (ch - vg) / 25 - ig,
        }
        current_residuals.update({f"{name}_{key}": value for key, value in residuals.items()})
        if not -1e-3 <= vd <= vdd + 1e-3 or not -1e-3 <= vs <= vdd + 1e-3:
            physical_failures.append(f"{name} drain or source outside supply rails")
        if id_ > 0 and margin < -1e-3:
            physical_failures.append(f"{name} VDS below model |VDSAT|")
        device_power = sum(branch[f"{term}_v"] * branch[f"{term}_a"] for term in TERMINALS)
        branch_dissipation = (drain_drop**2 / rd + source_drop**2 / rs
                              + ((raw - ch)**2 + (ch - vg)**2) / 25 + device_power)
        raw_power += raw * iraw
        dissipation += branch_dissipation
        branch_values[name] = {
            **branch,
            "vgs_v": vg - vs, "vds_v": vds, "vbs_v": vb - vs,
            "vds_minus_abs_vdsat_v": margin, "rd_drop_v": drain_drop, "rs_drop_v": source_drop,
            "device_power_w": device_power, "dissipation_w": branch_dissipation,
            "measured_current_kvl_residual_v": vdd - id_ * rd - vds + is_ * rs - tail,
        }
    current_residuals.update({
        "vdd": ivdd - sum(branch["d_a"] for branch in branch_values.values()),
        "tail": -sum(branch["s_a"] for branch in branch_values.values()) - ibias,
    })
    current_residual = max(map(abs, current_residuals.values()))
    vdd_power = vdd * ivdd
    power_residual = vdd_power + raw_power + tail_delivered - dissipation
    if current_residual > 100e-9 + 0.001 * ibias:
        raise EvidenceError("A01 current balance outside protocol tolerance")
    if abs(power_residual) > 1e-6 + 0.001 * sum(map(abs, (vdd_power, raw_power, tail_delivered))):
        raise EvidenceError("A01 power balance outside protocol tolerance")
    balanced_rd = rd * ibias / 2
    balanced_rs = rs * ibias / 2
    return {
        "measurement_status": "valid",
        "physical_feasibility_status": "failed" if physical_failures else "passed",
        "physical_failure_reasons": physical_failures,
        "balanced_rd_drop_v": balanced_rd, "balanced_rs_drop_v": balanced_rs,
        "balanced_resistor_burden_v": balanced_rd + balanced_rs,
        "balanced_tail_ceiling_v": vdd - balanced_rd - balanced_rs,
        "balanced_high_supply_tail_ceiling_v": 1.05 * vdd - balanced_rd - balanced_rs,
        "vdd_v": vdd, "tail_v": tail, "tail_a": ibias, "vdd_supply_a": ivdd,
        "vdd_supply_power_w": vdd_power, "input_supply_power_w": raw_power,
        "ideal_tail_sink_delivered_power_w": tail_delivered, "total_dissipation_w": dissipation,
        "power_balance_residual_w": power_residual, "max_current_residual_a": current_residual,
        "current_residuals_a": current_residuals, "branches": branch_values,
    }


def run(root: Path, executable: str, pdk_root: Path) -> tuple[Path, dict]:
    identity, entrypoint = verify(pdk_root, "tt")
    design, specs, historical = historical_inputs()
    inputs = {
        "protocol_version": 1, "evidence_class": "new_a01_simulation_using_historical_design",
        "pdk": identity, "historical_commit": HISTORICAL, "historical_input_files": historical,
        "corner": "tt", "temperature_c": 27, "design": design, "specs": specs, "columns": COLUMNS,
    }
    directory, metadata = execute(root, "legacy-op", build_deck(entrypoint, design, specs), executable, inputs)
    metrics = {"measurement_status": "not_run", "physical_feasibility_status": "not_run"}
    if metadata["execution_status"] == "completed":
        try:
            metrics = measure(directory / "raw.tsv", design, specs)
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
    options = parser.parse_args()
    try:
        directory, result = run(options.output, options.ngspice, options.pdk_root)
    except PdkValidationError as error:
        print(json.dumps({"provenance_status": "failed", "reason": str(error)}, indent=2))
        return 1
    print(json.dumps({"evidence": str(directory), **result}, indent=2))
    reproduced = {"tail node outside supply rails", "ideal tail sink delivers power"} <= set(
        result.get("physical_failure_reasons", ())
    )
    return 0 if reproduced else 1


if __name__ == "__main__":
    raise SystemExit(main())
