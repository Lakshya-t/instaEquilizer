"""Probe local mismatch at the whole v2 bridge CTLE operating point."""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from . import ctle, pdk, spice
from .bias_revision import REVISED
from .statistical_probe import LOCK_SHA256, MODEL, SEEDS, SECTIONS, TOOL_SHA256, _check_log

EXPERIMENT = "bridge-v2-local-mismatch-op-v1"
PROTOCOL = Path(__file__).resolve().parents[1] / "ctle-mismatch-protocol.md"
PARENT_PROBE_ID = "statistical-model-support-v1-8d08d0acdd9a453892b0c7e9f4cc8b99"
PARENT_PROBE_SHA256 = "e716f085b1c288a9bd5d7c3e069957b6fec2748e603b1c1e5c57613c6501fd57"
SECTION_NAMES = ("tt", "tt_mm")
CORNER = ctle.Corner()
UNITS = tuple((bank, unit) for bank in ctle.BANKS for unit in range(REVISED.units(bank)))
OFFSET_RESOLUTION_V = 10e-6
MARGIN_V = 0.05
UNASSIGNED = -1e99
MODEL_FIELDS = {"vdsat_v": "vdsat", "id_a": "id", "gm_s": "gm", "gds_s": "gds",
                "vth_v": "vth", "w_m": "w", "l_m": "l", "nf": "nf"}
CIRCUIT_FIELDS = {
    **{f"{node}_v": f"v({node})" for node in ctle.NODES},
    "supply_a": "-i(vdd)", "mm_switch": "v(mm)", "pr_switch": "v(pr)",
    **{f"{bank}_{term}_a": f"i(v{term[0]}{bank})"
       for bank in ctle.BANKS for term in ("drain", "body", "gate")},
}
COLUMNS = ("device_index", *CIRCUIT_FIELDS, *MODEL_FIELDS)


def build_deck(entrypoint: Path, section: str, seed: int) -> str:
    """Use the canonical circuit and drive with readout and seed instrumentation."""
    if section not in SECTION_NAMES or seed not in SEEDS:
        raise spice.EvidenceError("section or seed absent from the preregistration")
    if "\\" in entrypoint.as_posix():
        raise spice.EvidenceError("unsupported PDK entrypoint path for a quoted .lib directive")
    title, library, circuit = ctle.core(REVISED, CORNER, entrypoint).split("\n", 2)
    library_path, _ = library.rsplit(" ", 1)
    control = [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=16",
               "set num_threads=1", "save all"]
    reads = [{name: f"@m.x{bank}{unit}.m{MODEL}[{parameter}]"
              for name, parameter in MODEL_FIELDS.items()}
             for bank, unit in UNITS]
    control.extend("save " + " ".join(unit.values()) for unit in reads)
    control.extend(["op", f"let device_index = vector({len(UNITS)})", "setscale device_index"])
    control.extend(f"let {name} = ({expression}) + 0 * device_index"
                   for name, expression in CIRCUIT_FIELDS.items())
    control.extend(f"let {name} = {UNASSIGNED:g} * unitvec({len(UNITS)})" for name in MODEL_FIELDS)
    control.extend(f"let {name}[{index}] = {expression}"
                   for index, unit in enumerate(reads) for name, expression in unit.items())
    control.extend(["wrdata raw.tsv " + " ".join(COLUMNS[1:]), "quit", ".endc", ".end", ""])
    return "\n".join([
        title, f".option seed={seed} seedinfo", f"{library_path} {section}", circuit.rstrip(),
        ctle.drive(REVISED).rstrip(), "Vmm mm 0 DC {mc_mm_switch}", "Vpr pr 0 DC {mc_pr_switch}",
        *control,
    ])


def measure(path: Path, section: str) -> dict:
    """Read the complete DC operating point and check each transistor's guard."""
    raw = spice.read_wrdata(path, COLUMNS)
    if [row[0] for row in raw] != list(range(len(UNITS))):
        raise spice.EvidenceError("expected every device index exactly once in order")
    first = dict(zip(COLUMNS, raw[0], strict=True))
    operating_point = {name: first[name] for name in CIRCUIT_FIELDS}
    if any(raw_row[1:1 + len(CIRCUIT_FIELDS)] != raw[0][1:1 + len(CIRCUIT_FIELDS)] for raw_row in raw):
        raise spice.EvidenceError("circuit measurements do not agree across the single OP")
    if (first["mm_switch"], first["pr_switch"]) != SECTIONS[section]:
        raise spice.EvidenceError("evaluated model switches differ from the selected section")
    for name, expected in (("vdd_v", CORNER.vdd_v), ("inp_v", REVISED.vcm_v), ("inn_v", REVISED.vcm_v)):
        if abs(first[name] - expected) > 1e-6:
            raise spice.EvidenceError(f"operating-point voltage differs at {name}")

    vdd = first["vdd_v"]
    failures = {f"{node}: outside supply rails" for node in ctle.NODES
                if not -1e-6 <= first[f"{node}_v"] <= vdd + 1e-6}
    devices = {}
    for (bank, unit), values in zip(UNITS, raw, strict=True):
        name = f"{bank}{unit}"
        model = dict(zip(MODEL_FIELDS, values[-len(MODEL_FIELDS):], strict=True))
        if any(value < -1e90 for value in model.values()):
            raise spice.EvidenceError(f"missing model readout for {name}")
        d, g, s, length_um = ctle.BANKS[bank]
        if (not math.isclose(model["w_m"], 4e-6, rel_tol=1e-8)
                or not math.isclose(model["l_m"], length_um * 1e-6, rel_tol=1e-8)
                or model["nf"] != 1):
            raise spice.EvidenceError(f"model geometry differs from the deck for {name}")
        vd, vg = first[f"{d}_v"], first[f"{g}_v"]
        vs = 0 if s == "0" else first[f"{s}_v"]
        vds, vgs, vgd = vd - vs, vg - vs, vg - vd
        margin = vds - model["vdsat_v"]
        devices[name] = {**model, "vds_v": vds, "vgs_v": vgs, "vgd_v": vgd, "vbs_v": -vs,
                         "vds_minus_vdsat_v": margin}
        if min(vd, vs, vds, vgs) < -1e-6 or max(vds, vgs, abs(vs), abs(vgd)) > 1.95:
            failures.add(f"{name}: terminal stress or forward body bias")
        if min(model["vdsat_v"], model["id_a"], model["gm_s"], model["gds_s"]) <= 0:
            failures.add(f"{name}: nonpositive VDSAT, ID, gm or gds")
        if margin < MARGIN_V:
            failures.add(f"{name}: insufficient VDS-VDSAT")

    for bank in ctle.BANKS:
        if first[f"{bank}_drain_a"] <= 0:
            failures.add(f"{bank}: invalid bank drain current")
        if abs(first[f"{bank}_body_a"]) > 0.01 * first[f"{bank}_drain_a"]:
            failures.add(f"{bank}: excessive body current")
    power = vdd * first["supply_a"]
    resistor_power = vdd * ((vdd - first["bias_v"]) / REVISED.rb_ohm +
                            (2 * vdd - first["outp_v"] - first["outn_v"]) / REVISED.rd_ohm)
    if power <= 0 or abs(power - resistor_power) > 0.001 * power:
        failures.add("nonpositive or inconsistent supply power")
    balance = ctle._balance(operating_point, REVISED)
    if balance["max_kvl_error_v"] > 1e-3:
        failures.add("DC KVL residual")
    if balance["max_kcl_error_a"] > 0.001 * min(first[f"{bank}_drain_a"] for bank in ctle.BANKS):
        failures.add("DC KCL residual")

    minima = {}
    for field in ("vds_minus_vdsat_v", "id_a", "gm_s", "gds_s"):
        minimum = min(devices, key=lambda name: devices[name][field])
        minima[field] = {"device": minimum, "value": devices[minimum][field]}
    bank_minima = {
        bank: min(devices[f"{bank}{unit}"]["vds_minus_vdsat_v"] for unit in range(REVISED.units(bank)))
        for bank in ctle.BANKS
    }
    return {
        "measurement_status": "valid", "physical_status": "failed" if failures else "passed",
        "physical_reasons": sorted(failures), "operating_point": operating_point, "devices": devices,
        "minima": minima, "bank_min_vds_minus_vdsat_v": bank_minima, **balance,
        "output_offset_v": first["outp_v"] - first["outn_v"],
        "source_offset_v": first["sp_v"] - first["sn_v"],
        "output_common_mode_v": (first["outp_v"] + first["outn_v"]) / 2,
        "supply_power_w": power, "resistor_inferred_supply_power_w": resistor_power,
    }


def assess_section(section: str, runs: list[dict]) -> dict:
    """Apply the frozen seed replay and differential DC behavior checks."""
    if tuple((row.get("attempt"), row.get("seed")) for row in runs) != tuple(enumerate(SEEDS, 1)):
        raise spice.EvidenceError("incomplete or unexpected seed schedule")
    if any(row.get("measurement_status") != "valid" or not row.get("raw_sha256") for row in runs):
        return {"status": "unverified", "reason": "one or more runs lack valid measurements"}
    offsets = [row["output_offset_v"] for row in runs]
    spread = max(offsets[:-1]) - min(offsets[:-1])
    raw_hashes = [row["raw_sha256"] for row in runs]
    checks = {"same_seed_raw_replay": raw_hashes[0] == raw_hashes[-1]}
    if section == "tt":
        checks.update(all_seeds_raw_equal=len(set(raw_hashes)) == 1,
                      balanced_dc=all(row["imbalance_v"] <= OFFSET_RESOLUTION_V for row in runs))
    else:
        checks["distinct_seed_offset_range_detected"] = spread > OFFSET_RESOLUTION_V
    return {"status": "verified" if all(checks.values()) else "failed", "checks": checks,
            "distinct_seed_output_offset_range_v": spread}


def _run_case(suite: Path, executable: str, pdk_root: Path, section: str, seed: int,
              attempt: int, protocol_hash: str) -> dict:
    case = {"section": section, "seed": seed, "attempt": attempt}
    try:
        authenticate = pdk.verify if section == "tt" else pdk.verify_statistical
        identity, entrypoint = authenticate(pdk_root, section)
        if identity["lock_sha256"] != LOCK_SHA256 or identity["corner"] != section:
            raise spice.EvidenceError("model identity differs from the preregistration")
        deck = build_deck(entrypoint, section, seed)
    except ValueError as error:
        return {**case, "execution_status": "blocked", "measurement_status": "unverified",
                "physical_status": "unverified", "failure_reason": str(error),
                "analysis_subprocess_attempted": False, "analysis_subprocess_started": False}

    inputs = {**case, "experiment": EXPERIMENT, "experiment_id": suite.name,
              "protocol_sha256": protocol_hash, "model": identity,
              "paired_probe_id": PARENT_PROBE_ID, "paired_probe_sha256": PARENT_PROBE_SHA256,
              "design": asdict(REVISED), "corner": asdict(CORNER)}
    path, execution = spice.execute(suite, "ctle-mismatch-op", deck, executable, inputs,
                                    expected_tool_sha256=TOOL_SHA256)
    try:
        if execution["execution_status"] != "completed":
            raise spice.EvidenceError(execution["failure_reason"])
        _check_log(path, seed)
        metrics = measure(path / "raw.tsv", section)
    except (spice.EvidenceError, OSError) as error:
        metrics = {"measurement_status": "invalid", "physical_status": "unverified",
                   "failure_reason": str(error)}
    spice.seal(path, execution, metrics)
    manifest = spice.verify_evidence(path)
    return {
        **case, **{key: value for key, value in metrics.items() if key not in ("devices", "operating_point")},
        "run_id": path.name, "manifest_sha256": spice.sha256(path / "manifest.json"),
        "execution_status": execution["execution_status"],
        "analysis_subprocess_attempted": execution["analysis_subprocess_attempted"],
        "analysis_subprocess_started": execution["analysis_subprocess_started"],
        "raw_sha256": manifest["sha256"].get("raw.tsv"),
    }


def run(root: Path, executable: str, pdk_root: Path) -> tuple[Path, dict]:
    """Execute all eight cases sequentially with independent fresh processes."""
    parent_probe = PROTOCOL.parent / "evidence" / f"{PARENT_PROBE_ID}.zip"
    if not parent_probe.is_file() or spice.sha256(parent_probe) != PARENT_PROBE_SHA256:
        raise spice.EvidenceError("missing or altered paired-device prerequisite archive")
    suite = root.resolve() / f"{EXPERIMENT}-{uuid4().hex}"
    suite.mkdir(parents=True)
    protocol = suite / PROTOCOL.name
    protocol.write_bytes(PROTOCOL.read_bytes())
    protocol_hash = spice.sha256(protocol)
    sections = {}
    all_runs = []
    with (suite / "cases.jsonl").open("x", encoding="utf-8") as journal:
        for section in SECTION_NAMES:
            runs = []
            for attempt, seed in enumerate(SEEDS, 1):
                case = _run_case(suite, executable, pdk_root, section, seed, attempt, protocol_hash)
                print(json.dumps(case, sort_keys=True, allow_nan=False), file=journal, flush=True)
                runs.append(case)
            sections[section] = {**assess_section(section, runs), "runs": runs}
            all_runs.extend(runs)
    statuses = {row["physical_status"] for row in all_runs}
    physical_status = "failed" if "failed" in statuses else "unverified" if "unverified" in statuses else "passed"
    summary = {
        "schema": 1, "experiment": EXPERIMENT, "experiment_id": suite.name,
        "protocol_sha256": protocol_hash, "paired_probe_id": PARENT_PROBE_ID,
        "paired_probe_sha256": PARENT_PROBE_SHA256, "design": asdict(REVISED),
        "corner": asdict(CORNER), "sections": sections, "spec_status": "not_assessed",
        "planned_analyses": len(SECTION_NAMES) * len(SEEDS),
        "analysis_subprocess_attempts": sum(row["analysis_subprocess_attempted"] for row in all_runs),
        "analysis_subprocesses": sum(row["analysis_subprocess_started"] for row in all_runs),
        "behavior_status": "verified" if all(row["status"] == "verified" for row in sections.values())
        else "unverified", "physical_status": physical_status,
    }
    spice.write_json(suite / "summary.json", summary)
    return suite, summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        suite, summary = run(args.output, args.ngspice, args.pdk_root)
    except spice.EvidenceError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"path": str(suite), "behavior_status": summary["behavior_status"],
                      "physical_status": summary["physical_status"],
                      "analysis_subprocesses": summary["analysis_subprocesses"]}, indent=2))
    return 0 if summary["behavior_status"] == "verified" and summary["physical_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
