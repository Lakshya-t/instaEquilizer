"""Recover a 45-corner evidence bundle from preserved Ngspice outputs.

This utility does not run a new simulation.  It decodes the raw ``wrdata``
files already produced by Ngspice, repeats the repository's metric equations,
and writes a self-describing CSV/JSON bundle for the demo and report.

It exists because the convenient top-level result files can be overwritten by
quick smoke runs, while the per-corner raw outputs are valuable evidence.
The recovered bundle is explicitly labelled as reconstructed from raw output;
it does not turn a pre-layout area estimate into physical sign-off.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

from fast_pvt_engine import (
    CTLEDesign,
    DesignMetrics,
    PVTCorner,
    TargetSpecs,
    _eye_metrics,
    _hd3_db,
    _integrated_noise,
    _load_wrdata,
    _score,
    _select_dfe_tap,
    _wrdata_scale_vectors,
    estimate_area_mm2,
    generate_prbs7_pwl,
)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS = ROOT / "results" / "rl_optimization"


def _match_number(pattern: str, text: str, label: str) -> float:
    match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
    if not match:
        raise ValueError(f"Could not recover {label} from netlist")
    return float(match.group(1))


def parse_netlist_metadata(path: Path) -> Tuple[CTLEDesign, PVTCorner]:
    """Recover the design values and PVT corner encoded in one circuit deck."""
    text = path.read_text(encoding="utf-8")
    process_match = re.search(
        r"^\.lib\s+\"[^\"]+\"\s+(tt|ss|ff|sf|fs)\s*$",
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    if not process_match:
        raise ValueError(f"Could not recover process corner from {path}")
    process = process_match.group(1).lower()
    temperature = _match_number(r"^\.temp\s+([-+0-9.eE]+)", text, "temperature")
    vdd = _match_number(r"^Vdd\s+vdd\s+0\s+DC\s+([-+0-9.eE]+)", text, "VDD")
    width_um = _match_number(
        r"^XM1\s+.*?\bw=([-+0-9.eE]+)\s+l=([-+0-9.eE]+)",
        text,
        "MOS dimensions",
    )
    length_um = _match_number(
        r"^XM1\s+.*?\bw=[-+0-9.eE]+\s+l=([-+0-9.eE]+)",
        text,
        "MOS length",
    )
    rd = _match_number(r"^RDp\s+vdd\s+outp\s+([-+0-9.eE]+)", text, "RD")
    rs = _match_number(r"^Rdegp\s+srcp\s+tail\s+([-+0-9.eE]+)", text, "RS")
    cs = _match_number(r"^Cdegp\s+srcp\s+tail\s+([-+0-9.eE]+)", text, "CS")
    ibias = _match_number(r"^Ibias\s+tail\s+0\s+DC\s+([-+0-9.eE]+)", text, "bias")
    design = CTLEDesign(
        rd_ohm=rd,
        rs_ohm=rs,
        cs_farad=cs,
        ibias_amp=ibias,
        w_meter=width_um * 1e-6,
        l_meter=length_um * 1e-6,
        # The behavioral DFE tap is selected from the transient waveform and
        # is not encoded in the transistor netlist.  It is recovered below.
        dfe_tap=0.0,
    )
    return design, PVTCorner(process, vdd, temperature)


def _same_electrical_design(left: CTLEDesign, right: CTLEDesign) -> bool:
    left_values = asdict(left)
    right_values = asdict(right)
    left_values.pop("dfe_tap", None)
    right_values.pop("dfe_tap", None)
    return all(math.isclose(left_values[key], right_values[key], rel_tol=1e-8, abs_tol=1e-18)
               for key in left_values)


def _load_specs(path: Optional[Path]) -> TargetSpecs:
    if path is None:
        return TargetSpecs()
    payload = json.loads(path.read_text(encoding="utf-8"))
    return TargetSpecs.from_mapping(payload)


def _raw_path(directory: Path, stem: str, index: int) -> Path:
    path = directory / f"{stem}_{index}.txt"
    if not path.exists():
        raise FileNotFoundError(path)
    return path


def recover_corner(directory: Path, index: int, design: CTLEDesign,
                   corner: PVTCorner, specs: TargetSpecs) -> DesignMetrics:
    """Measure one corner from raw files using the same equations as the engine."""
    ac = _load_wrdata(_raw_path(directory, "ac", index))
    frequency, ac_vectors = _wrdata_scale_vectors(ac, ac=True)
    if not ac_vectors:
        raise ValueError(f"AC vector missing in {directory}")
    gain = ac_vectors[0]
    peak_index = int(np.argmax(gain))
    metrics = DesignMetrics(full_metrics=True, area_mm2=estimate_area_mm2(design))
    metrics.low_freq_gain_db = float(gain[0])
    metrics.peak_gain_db = float(gain[peak_index])
    metrics.peaking_db = float(gain[peak_index] - gain[0])
    metrics.peak_freq_hz = float(frequency[peak_index])
    metrics.gain_at_nyquist_db = float(np.interp(specs.nyquist_hz, frequency, gain))
    metrics.peak_at_sweep_boundary = peak_index in (0, len(gain) - 1)
    metrics.power_mw = corner.vdd * design.ibias_amp * 1000.0
    metrics.vds_margin_v = corner.vdd - 0.5 * design.ibias_amp * design.rd_ohm - 0.40
    metrics.simulation_ok = True

    _, _, bits = generate_prbs7_pwl(
        specs.ui_seconds, 127, 0.8, 0.55 * corner.vdd
    )
    transient = _load_wrdata(_raw_path(directory, "tran", index))
    time_s, transient_vectors = _wrdata_scale_vectors(transient)
    if not transient_vectors:
        raise ValueError(f"Transient vector missing in {directory}")
    voltage = transient_vectors[0]
    metrics.raw_eye_height_mv, metrics.raw_eye_width_ui, _, _, _ = _eye_metrics(
        time_s, voltage, bits, specs.ui_seconds, 0.0
    )
    (
        metrics.equalized_eye_height_mv,
        metrics.equalized_eye_width_ui,
        metrics.dfe_tap_used,
    ) = _select_dfe_tap(time_s, voltage, bits, specs)

    hd3 = _load_wrdata(_raw_path(directory, "hd3", index))
    hd3_time, hd3_vectors = _wrdata_scale_vectors(hd3)
    if not hd3_vectors:
        raise ValueError(f"HD3 vector missing in {directory}")
    metrics.hd3_db = _hd3_db(hd3_time, hd3_vectors[0])
    metrics.input_referred_noise_vrms = _integrated_noise(
        _raw_path(directory, "noise", index)
    )
    return _score(metrics, specs)


def _csv_row(index: int, corner: PVTCorner, metrics: DesignMetrics) -> Dict[str, Any]:
    return {
        "corner_index": index,
        "process": corner.process,
        "vdd_v": corner.vdd,
        "temperature_c": corner.temperature_c,
        **asdict(metrics),
    }


def _write_csv(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    rows = list(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0]) if rows else []
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def recover_signoff(raw_dir: Path, nominal_dir: Path, output_dir: Path,
                    specs_path: Optional[Path] = None) -> Dict[str, Any]:
    """Recover, verify, and save the complete 45-corner bundle."""
    specs = _load_specs(specs_path)
    raw_dir = raw_dir.resolve()
    nominal_dir = nominal_dir.resolve()
    output_dir = output_dir.resolve()
    corner_dirs = sorted(raw_dir.glob("c_[0-9][0-9]"))
    if len(corner_dirs) != 45:
        raise ValueError(f"Expected exactly 45 corner directories, found {len(corner_dirs)}")

    nominal_decks = sorted(nominal_dir.glob("ac_*.cir"))
    if not nominal_decks:
        raise ValueError(f"No nominal AC deck found in {nominal_dir}")
    design, nominal_corner = parse_netlist_metadata(nominal_decks[0])
    rows: List[Dict[str, Any]] = []
    recovered_metrics: List[DesignMetrics] = []
    raw_sha256: Dict[str, str] = {}
    for directory in corner_dirs:
        index = int(directory.name[2:])
        deck = directory / f"ac_{index}.cir"
        if not deck.exists():
            raise FileNotFoundError(deck)
        corner_design, corner = parse_netlist_metadata(deck)
        if not _same_electrical_design(design, corner_design):
            raise ValueError(f"Design parameters differ in {deck}")
        for stem in ("ac", "tran", "hd3", "noise"):
            raw_path = _raw_path(directory, stem, index)
            raw_sha256[str(raw_path)] = hashlib.sha256(raw_path.read_bytes()).hexdigest()
        metrics = recover_corner(directory, index, design, corner, specs)
        recovered_metrics.append(metrics)
        rows.append(_csv_row(index, corner, metrics))

    nominal_index = next(
        (i for i, row in enumerate(rows)
         if row["process"] == "tt"
         and math.isclose(float(row["vdd_v"]), specs.nominal_vdd, rel_tol=0, abs_tol=1e-12)
         and math.isclose(float(row["temperature_c"]), 27.0, rel_tol=0, abs_tol=1e-12)),
        None,
    )
    if nominal_index is None:
        raise ValueError("The recovered 45-corner set has no nominal TT/1.2 V/27 C row")
    nominal_metrics = recovered_metrics[nominal_index]
    design = CTLEDesign(**{**asdict(design), "dfe_tap": nominal_metrics.dfe_tap_used or 0.0})
    passed = sum(bool(metric.pass_fail) for metric in recovered_metrics)
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "pvt_metrics.csv", rows)
    selected_payload = {
        "selected_design": asdict(design),
        "target_specs": asdict(specs),
        "nominal_metrics": asdict(nominal_metrics),
        "selection_basis": "Recovered from preserved nominal and 45-corner Ngspice raw outputs",
        "area_basis": nominal_metrics.area_basis,
        "area_validated": nominal_metrics.area_validated,
        "physical_signoff": nominal_metrics.physical_signoff,
    }
    (output_dir / "selected_design.json").write_text(
        json.dumps(selected_payload, indent=2) + "\n", encoding="utf-8"
    )
    payload = {
        "algorithm": "PPO saved-design validation (raw-output recovery)",
        "evidence_type": "recomputed from preserved Ngspice wrdata outputs; no new simulations",
        "pvt_mode": "signoff",
        "pvt_corners": 45,
        "pvt_passed": passed,
        "selected_design": asdict(design),
        "target_specs": asdict(specs),
        "nominal_metrics": asdict(nominal_metrics),
        "pvt_metrics": rows,
        "source_raw_pvt_dir": str(raw_dir),
        "source_raw_nominal_dir": str(nominal_dir),
        "raw_file_sha256": raw_sha256,
        "area_basis": nominal_metrics.area_basis,
        "area_validated": nominal_metrics.area_validated,
        "physical_signoff": nominal_metrics.physical_signoff,
        "important_limitations": [
            "This bundle recovers electrical metrics from existing raw Ngspice outputs; it does not rerun Ngspice.",
            "Area is a pre-layout proxy; no placement, routing, DRC, LVS, or parasitic extraction was performed.",
            "The DFE tap is a behavioral post-processing coefficient selected from each measured transient waveform.",
        ],
    }
    (output_dir / "signoff_validation.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
    summary_lines = [
        "NEBULA 45-CORNER ELECTRICAL SIGN-OFF EVIDENCE",
        "================================================",
        "Evidence source: preserved Ngspice wrdata files; no new simulations run",
        f"PVT corners passed: {passed}/45",
        "",
        "Nominal TT / 1.200 V / 27 C",
        f"  Peaking: {nominal_metrics.peaking_db:.6f} dB",
        f"  Peak frequency: {nominal_metrics.peak_freq_hz / 1e9:.6f} GHz",
        f"  Gain at Nyquist: {nominal_metrics.gain_at_nyquist_db:.6f} dB",
        f"  HD3: {nominal_metrics.hd3_db:.6f} dB",
        f"  Input-referred noise: {nominal_metrics.input_referred_noise_vrms * 1e3:.6f} mVrms",
        f"  Equalized eye: {nominal_metrics.equalized_eye_width_ui:.6f} UI x {nominal_metrics.equalized_eye_height_mv:.6f} mV",
        f"  Power: {nominal_metrics.power_mw:.6f} mW",
        f"  Area: {nominal_metrics.area_mm2:.9f} mm^2 (pre-layout proxy)",
        "",
        "Boundary: area is not layout-extracted; DRC/LVS/PEX physical sign-off was not performed.",
        "Boundary: the one-tap DFE is behavioral post-processing, not transistor-level DFE circuitry.",
    ]
    (output_dir / "signoff_summary.txt").write_text(
        "\n".join(summary_lines) + "\n", encoding="utf-8"
    )
    (output_dir / "README.txt").write_text(
        "Recovered 45-corner signoff evidence. Metrics are recomputed from the raw "
        "Ngspice wrdata files listed in signoff_validation.json. Do not describe "
        "the area as layout signoff.\n",
        encoding="utf-8",
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Recover a 45-corner evidence bundle from raw Ngspice outputs")
    parser.add_argument("--raw-pvt-dir", type=Path, default=DEFAULT_RESULTS / "reused_pvt")
    parser.add_argument("--nominal-dir", type=Path, default=DEFAULT_RESULTS / "reused_nominal")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS / "signoff_45_recovered")
    parser.add_argument("--specs-json", type=Path, default=ROOT / "configs" / "pcie_gen2.json")
    args = parser.parse_args()
    payload = recover_signoff(
        args.raw_pvt_dir, args.nominal_dir, args.output_dir,
        args.specs_json if args.specs_json.exists() else None,
    )
    nominal = payload["nominal_metrics"]
    print(f"Recovered {payload['pvt_passed']}/45 PVT corners")
    print(f"Nominal peaking={nominal['peaking_db']:.3f} dB at {nominal['peak_freq_hz'] / 1e9:.3f} GHz")
    print(f"Nominal eye={nominal['equalized_eye_width_ui']:.4f} UI x {nominal['equalized_eye_height_mv']:.2f} mV")
    print(f"Bundle: {args.output_dir.resolve() / 'signoff_validation.json'}")


if __name__ == "__main__":
    main()
