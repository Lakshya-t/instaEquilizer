"""Run genuine PPO sizing, then honest nominal and PVT validation.

Training uses fast AC-only Ngspice evaluations.  The selected champion is
then re-simulated with transient eye, HD3, and noise testbenches.  This keeps
RL practical while ensuring the final report contains measured results.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from circuit_rl_env import CircuitOptimizationEnv
from fast_pvt_engine import (
    CTLEDesign, DesignMetrics, PVTCorner, TargetSpecs,
    build_simulation_netlist, evaluate_parallel_pvt, evaluate_single_corner,
    find_sky130_model_file, generate_prbs7_pwl, get_pvt_corners_45,
    get_pvt_corners_screen, get_critical_corners_4, model_is_official, NGSPICE_EXE,
    _eye_metrics, _load_wrdata,
    _wrdata_scale_vectors,
)
from rl_agent import PPOAgent, TORCH_AVAILABLE

RESULTS_DIR = PROJECT_ROOT / "results" / "rl_optimization"


def _choose_corners(specs: TargetSpecs, mode: str, count: int) -> List[PVTCorner]:
    base = get_pvt_corners_45(specs) if mode == "signoff" else get_pvt_corners_screen(specs)
    return base if count <= 0 else base[:count]


def _plot_training(rewards: List[float], path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    episodes = np.arange(1, len(rewards) + 1)
    ax.plot(episodes, rewards, "o-", label="episode reward")
    if rewards:
        ax.plot(episodes, np.maximum.accumulate(rewards), "--", label="best so far")
    ax.set(xlabel="Episode", ylabel="Cumulative shaped improvement", title="PPO training progress")
    ax.legend(); ax.grid(alpha=0.3); fig.tight_layout(); fig.savefig(path, dpi=180); plt.close(fig)


def _plot_pvt(results: List[DesignMetrics], corners: List[PVTCorner], path: Path) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(11, 7))
    x = np.arange(len(results))
    labels = [f"{c.process}\n{c.vdd:.2f}V\n{c.temperature_c:.0f}C" for c in corners]
    values = [
        ([m.peaking_db if m.peaking_db is not None else float("nan") for m in results], "Peaking (dB)", 3.0, 12.0),
        ([m.peak_freq_hz / 1e9 if m.peak_freq_hz is not None else float("nan") for m in results], "Peak frequency (GHz)", 1.25, 2.5),
        ([m.equalized_eye_height_mv if m.equalized_eye_height_mv is not None else float("nan") for m in results], "Equalized eye height (mV)", 100.0, None),
        ([m.equalized_eye_width_ui if m.equalized_eye_width_ui is not None else float("nan") for m in results], "Equalized eye width (UI)", 0.4, None),
    ]
    for ax, (data, title, low, high) in zip(axes.flat, values):
        colors = ["tab:green" if metric.pass_fail else "tab:red" for metric in results]
        ax.plot(x, data, "-", color="tab:blue", linewidth=1.4)
        ax.scatter(x, data, c=colors, edgecolors="black", linewidths=0.3, zorder=3,
                   label="pass/fail")
        ax.axhspan(low, high if high is not None else ax.get_ylim()[1], color="tab:green", alpha=0.10)
        ax.axhline(low, color="crimson", ls="--", label="lower limit")
        if high is not None:
            ax.axhline(high, color="crimson", ls="--", label="upper limit")
        ax.set_title(title); ax.set_xticks(x); ax.set_xticklabels(labels, fontsize=6, rotation=70)
        ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(path, dpi=180); plt.close(fig)


def _write_csv(rows: List[Dict[str, Any]], path: Path) -> None:
    """Write a rectangular audit table while tolerating optional metrics."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = sorted({key for row in rows for key in row})
    with path.open("w", newline="", encoding="utf-8") as handle:
        if not fields:
            return
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _git_metadata() -> Dict[str, Any]:
    """Capture provenance without making Git a runtime dependency."""
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                                  text=True, check=False).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], capture_output=True,
                                text=True, check=False).stdout.strip() != ""
    except OSError:
        revision, dirty = "unavailable", None
    return {"revision": revision or "unavailable", "working_tree_dirty": dirty}


def _metric_row(scope: str, corner: Optional[PVTCorner], metric: DesignMetrics) -> Dict[str, Any]:
    row: Dict[str, Any] = {"scope": scope, **asdict(metric)}
    if corner is not None:
        row.update({"process": corner.process, "vdd_v": corner.vdd,
                    "temperature_c": corner.temperature_c})
    return row


def _plot_final_ac(ac_path: Path, specs: TargetSpecs, path: Path) -> bool:
    if not ac_path.exists():
        return False
    try:
        data = _load_wrdata(ac_path)
        freq, vectors = _wrdata_scale_vectors(data, ac=True)
        if len(freq) < 2 or not vectors:
            return False
        gain = vectors[0]
        peak = int(np.argmax(gain))
        fig, ax = plt.subplots(figsize=(9, 5.5))
        ax.semilogx(freq, gain, color="tab:blue", linewidth=2.2, label="measured CTLE gain")
        ax.axvspan(specs.min_peak_freq_hz, specs.max_peak_freq_hz,
                   color="tab:green", alpha=0.12, label="allowed peak band")
        ax.axvline(specs.nyquist_hz, color="crimson", ls="--", label="Nyquist")
        ax.scatter([freq[peak]], [gain[peak]], color="crimson", zorder=3,
                   label=f"peak {gain[peak] - gain[0]:.2f} dB @ {freq[peak] / 1e9:.2f} GHz")
        ax.set(xlabel="Frequency (Hz)", ylabel="Differential gain (dB)",
               title="Final CTLE AC response")
        ax.grid(True, which="both", alpha=0.3); ax.legend(loc="best")
        fig.tight_layout(); fig.savefig(path, dpi=220); plt.close(fig)
        return True
    except Exception as exc:
        print(f"Warning: final AC plot was not generated: {exc}")
        return False


def _plot_final_eye(tran_path: Path, specs: TargetSpecs, dfe_tap: float, path: Path) -> bool:
    if not tran_path.exists():
        return False
    try:
        data = _load_wrdata(tran_path)
        time_s, vectors = _wrdata_scale_vectors(data)
        if len(time_s) < 2 or not vectors:
            return False
        _, _, bits = generate_prbs7_pwl(specs.ui_seconds, 127, 0.8, 0.55 * specs.nominal_vdd)
        voltage = vectors[0]
        raw_h, raw_w, _, raw_phase, raw_voltage = _eye_metrics(
            time_s, voltage, bits, specs.ui_seconds, 0.0
        )
        eq_h, eq_w, _, eq_phase, eq_voltage = _eye_metrics(
            time_s, voltage, bits, specs.ui_seconds, dfe_tap
        )
        fig, axes = plt.subplots(1, 2, figsize=(12, 5))
        axes[0].scatter(raw_phase * 1e12, raw_voltage * 1e3, s=1.0, alpha=0.25, color="tab:orange")
        axes[0].set_title(f"Before DFE: {raw_h:.1f} mV, {raw_w:.3f} UI")
        axes[1].scatter(eq_phase * 1e12, eq_voltage * 1e3, s=1.0, alpha=0.25, color="tab:blue")
        axes[1].set_title(f"After 1-tap DFE: {eq_h:.1f} mV, {eq_w:.3f} UI")
        mask_w = specs.min_eye_width_ui * specs.ui_seconds * 1e12
        centre = specs.ui_seconds * 1e12 / 2.0
        for ax in axes:
            ax.axvspan(centre - mask_w / 2.0, centre + mask_w / 2.0,
                       color="tab:green", alpha=0.10, label="0.4 UI mask width")
            ax.axhline(0.0, color="black", linewidth=0.6)
            ax.set(xlabel="Folded time (ps)", ylabel="Differential voltage (mV)")
            ax.set_xlim(0.0, 2.0 * specs.ui_seconds * 1e12); ax.grid(alpha=0.25)
        axes[1].legend(loc="best")
        fig.suptitle("Final PRBS eye opening", y=1.02)
        fig.tight_layout(); fig.savefig(path, dpi=220, bbox_inches="tight"); plt.close(fig)
        return True
    except Exception as exc:
        print(f"Warning: final eye plot was not generated: {exc}")
        return False


def _plot_topology(design: CTLEDesign, path: Path, dfe_tap_used: Optional[float] = None) -> None:
    """Draw the generated topology as a report-friendly schematic view.

    This is a visual index for the netlist, not a layout or transistor-level
    DFE claim.  The exact electrical source of truth remains the generated
    Ngspice deck saved beside the figure.
    """
    fig, ax = plt.subplots(figsize=(12, 5.5))
    ax.set_xlim(0, 12); ax.set_ylim(0, 6); ax.axis("off")
    wire = dict(color="black", linewidth=1.5)
    # Differential channel and input nodes.
    ax.text(0.25, 4.55, "in_raw_p", fontsize=9, ha="left")
    ax.text(0.25, 1.45, "in_raw_n", fontsize=9, ha="left")
    ax.plot([1.0, 2.0], [4.3, 4.3], **wire)
    ax.plot([1.0, 2.0], [1.7, 1.7], **wire)
    ax.add_patch(Rectangle((2.0, 3.8), 1.2, 1.0, fill=False, linewidth=1.2))
    ax.add_patch(Rectangle((2.0, 1.2), 1.2, 1.0, fill=False, linewidth=1.2))
    ax.text(2.6, 4.3, "25 ohm\nchannel", ha="center", va="center", fontsize=8)
    ax.text(2.6, 1.7, "25 ohm\nchannel", ha="center", va="center", fontsize=8)
    ax.plot([3.2, 4.1], [4.3, 4.3], **wire)
    ax.plot([3.2, 4.1], [1.7, 1.7], **wire)
    ax.text(3.65, 4.55, "inp_eq", fontsize=8, ha="center")
    ax.text(3.65, 1.35, "inn_eq", fontsize=8, ha="center")
    # Differential pair.
    ax.plot([4.1, 4.1], [4.3, 3.25], **wire)
    ax.plot([4.1, 4.1], [1.7, 2.75], **wire)
    ax.add_patch(FancyBboxPatch((3.75, 2.6), 0.7, 0.8, boxstyle="round,pad=0.04",
                                fill=False, linewidth=1.2))
    ax.text(4.1, 3.0, "M1/M2\nNMOS", ha="center", va="center", fontsize=8)
    ax.plot([4.1, 4.1], [2.6, 2.15], **wire)
    ax.plot([4.1, 4.1], [3.4, 4.8], **wire)
    ax.plot([4.1, 4.1], [2.15, 1.95], **wire)
    ax.plot([4.1, 4.1], [3.4, 4.05], **wire)
    # Source degeneration and tail.
    ax.add_patch(Rectangle((4.85, 2.15), 1.0, 0.45, fill=False, linewidth=1.1))
    ax.text(5.35, 2.38, f"Rs={design.rs_ohm:.0f} ohm", ha="center", va="center", fontsize=8)
    ax.add_patch(Rectangle((4.85, 3.05), 1.0, 0.45, fill=False, linewidth=1.1))
    ax.text(5.35, 3.28, f"Cs={design.cs_farad * 1e15:.1f} fF", ha="center", va="center", fontsize=8)
    ax.plot([4.1, 4.85], [2.15, 2.38], **wire); ax.plot([4.1, 4.85], [1.95, 3.28], **wire)
    ax.plot([5.85, 6.7], [2.38, 2.38], **wire)
    ax.add_patch(Rectangle((6.7, 1.85), 0.9, 1.05, fill=False, linewidth=1.1))
    ax.text(7.15, 2.38, f"Ibias\n{design.ibias_amp * 1e3:.2f} mA", ha="center", va="center", fontsize=8)
    ax.plot([7.15, 7.15], [1.85, 1.1], **wire); ax.text(7.15, 0.82, "GND", ha="center", fontsize=8)
    # Loads and outputs.
    for y, label in ((4.3, "outp"), (1.7, "outn")):
        ax.plot([4.1, 4.1], [y, y + (0.9 if y > 3 else -0.9)], **wire)
        load_y = y + (0.45 if y > 3 else -0.45)
        ax.add_patch(Rectangle((3.65, load_y - 0.18), 0.9, 0.36, fill=False, linewidth=1.0))
        ax.text(4.1, load_y, f"RD={design.rd_ohm:.0f} ohm", ha="center", va="center", fontsize=7)
        ax.plot([4.1, 8.0], [y, y], **wire)
        ax.text(8.1, y, label, va="center", fontsize=8)
    ax.plot([4.1, 4.1], [5.35, 4.75], **wire); ax.plot([4.1, 4.1], [0.65, 1.25], **wire)
    ax.text(4.1, 5.55, "VDD", ha="center", fontsize=8); ax.text(4.1, 0.35, "VDD", ha="center", fontsize=8)
    # Receiver-side behavioral block is deliberately labeled as such.
    ax.add_patch(FancyBboxPatch((9.0, 1.7), 2.4, 2.6, boxstyle="round,pad=0.08",
                                fill=False, linewidth=1.4, edgecolor="tab:blue"))
    ax.text(10.2, 3.55, "Behavioral 1-tap DFE", ha="center", fontsize=10, color="tab:blue")
    tap_for_plot = design.dfe_tap if dfe_tap_used is None else dfe_tap_used
    ax.text(10.2, 2.85, f"tap = {tap_for_plot * 1e3:.1f} mV", ha="center", fontsize=9)
    ax.text(10.2, 2.25, "PRBS eye post-processing", ha="center", fontsize=8)
    ax.annotate("", xy=(9.0, 3.5), xytext=(8.15, 4.3), arrowprops=dict(arrowstyle="->", color="tab:blue"))
    ax.annotate("", xy=(9.0, 2.5), xytext=(8.15, 1.7), arrowprops=dict(arrowstyle="->", color="tab:blue"))
    ax.set_title("Generated CTLE topology and receiver evaluation boundary", fontsize=13)
    fig.tight_layout(); fig.savefig(path, dpi=220, bbox_inches="tight"); plt.close(fig)


def _write_final_artifacts(
    *,
    specs: TargetSpecs,
    design: CTLEDesign,
    nominal: DesignMetrics,
    pvt_results: List[DesignMetrics],
    corners: List[PVTCorner],
    candidate_rows: List[Dict[str, Any]],
    selected_dir: Path,
    selected_trial_id: int,
    pvt_mode: str,
    training_seconds: Optional[float],
    pvt_seconds: float,
    policy_path: Optional[Path],
    algorithm: str,
    run_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Create a compact evidence bundle for the report and demo.

    The simulator output directories remain the raw evidence.  These files
    are the presentation layer built from those outputs, so a reviewer can
    inspect the selected design, compare candidates, and reproduce the run
    without manually hunting through 45 corner directories.
    """
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ac_path = selected_dir / f"ac_{selected_trial_id}.txt"
    tran_path = selected_dir / f"tran_{selected_trial_id}.txt"
    artifacts: Dict[str, str] = {}
    artifacts["final_validation_json"] = str(RESULTS_DIR / "final_validation.json")
    artifacts["best_netlist"] = str(RESULTS_DIR / "best_ctle_dfe_design.cir")
    artifacts["selected_raw_ac"] = str(ac_path)
    artifacts["selected_raw_transient"] = str(tran_path)
    if policy_path is not None:
        artifacts["ppo_policy"] = str(policy_path)
    for optional_name in ("rl_training_history.csv", "rl_learning_curve.png"):
        optional_path = RESULTS_DIR / optional_name
        if optional_path.exists():
            artifacts[optional_name.rsplit(".", 1)[0]] = str(optional_path)

    candidate_csv = RESULTS_DIR / "candidate_ranking.csv"
    _write_csv(candidate_rows, candidate_csv)
    artifacts["candidate_ranking_csv"] = str(candidate_csv)

    pvt_rows = [_metric_row("pvt", corner, metric)
                for corner, metric in zip(corners, pvt_results)]
    pvt_csv = RESULTS_DIR / "pvt_metrics.csv"
    _write_csv(pvt_rows, pvt_csv)
    artifacts["pvt_metrics_csv"] = str(pvt_csv)

    metric_rows = [_metric_row("nominal", None, nominal)] + pvt_rows
    metrics_csv = RESULTS_DIR / "metrics_summary.csv"
    _write_csv(metric_rows, metrics_csv)
    artifacts["metrics_summary_csv"] = str(metrics_csv)

    ac_plot = RESULTS_DIR / "final_ac_response.png"
    if _plot_final_ac(ac_path, specs, ac_plot):
        artifacts["final_ac_plot"] = str(ac_plot)
    eye_plot = RESULTS_DIR / "final_eye_comparison.png"
    selected_tap = nominal.dfe_tap_used if nominal.dfe_tap_used is not None else design.dfe_tap
    if _plot_final_eye(tran_path, specs, float(selected_tap), eye_plot):
        artifacts["final_eye_plot"] = str(eye_plot)

    pvt_plot = RESULTS_DIR / "pvt_metrics.png"
    _plot_pvt(pvt_results, corners, pvt_plot)
    artifacts["pvt_plot"] = str(pvt_plot)
    topology_plot = RESULTS_DIR / "final_topology.png"
    _plot_topology(design, topology_plot, float(selected_tap))
    artifacts["topology_plot"] = str(topology_plot)

    selected_json = RESULTS_DIR / "selected_design.json"
    selected_payload = {
        "selected_design": asdict(design),
        "target_specs": asdict(specs),
        "nominal_metrics": asdict(nominal),
        "selection_basis": "highest full-validation reward among the top AC candidates",
        "area_basis": nominal.area_basis,
        "area_validated": nominal.area_validated,
        "physical_signoff": nominal.physical_signoff,
    }
    selected_json.write_text(json.dumps(selected_payload, indent=2), encoding="utf-8")
    artifacts["selected_design_json"] = str(selected_json)

    passed = sum(int(metric.pass_fail) for metric in pvt_results)
    def _values(name: str) -> List[float]:
        return [float(getattr(metric, name)) for metric in pvt_results
                if getattr(metric, name) is not None]
    worst_eye_h = min(_values("equalized_eye_height_mv"), default=None)
    worst_eye_w = min(_values("equalized_eye_width_ui"), default=None)
    worst_noise = max(_values("input_referred_noise_vrms"), default=None)
    worst_power = max(_values("power_mw"), default=None)
    pvt_failures = [
        f"{corner.process}/{corner.vdd:.3f}V/{corner.temperature_c:.0f}C"
        for corner, metric in zip(corners, pvt_results) if not metric.pass_fail
    ]
    def _fmt(value: Optional[float], scale: float = 1.0) -> str:
        return "n/a" if value is None else f"{value * scale:.6g}"
    generated = dt.datetime.now(dt.timezone.utc).isoformat()
    summary_lines = [
        "NEBULA AI/ML FOR ANALOG CIRCUIT DESIGN - RUN SUMMARY",
        "=" * 58,
        f"Generated (UTC): {generated}",
        f"Algorithm: {algorithm}",
        f"Training time (s): {training_seconds if training_seconds is not None else 'validation-only'}",
        f"PVT mode: {pvt_mode}; corners checked: {len(corners)}; corners passed: {passed}/{len(corners)}",
        "",
        "Selected design",
        f"  RD={design.rd_ohm:.6g} ohm, RS={design.rs_ohm:.6g} ohm, CS={design.cs_farad:.6g} F",
        f"  Ibias={design.ibias_amp * 1e3:.6g} mA, W={design.w_meter * 1e6:.6g} um, L={design.l_meter * 1e6:.6g} um",
        f"  DFE tap requested by agent={design.dfe_tap:.6g}; selected during full eye validation={selected_tap:.6g}",
        "",
        "Nominal measured results",
        f"  Peaking={_fmt(nominal.peaking_db)} dB; peak frequency={_fmt(nominal.peak_freq_hz, 1e-9)} GHz",
        f"  Gain at Nyquist={_fmt(nominal.gain_at_nyquist_db)} dB; power={_fmt(nominal.power_mw)} mW",
        f"  HD3={_fmt(nominal.hd3_db)} dB; input-referred noise={_fmt(nominal.input_referred_noise_vrms, 1e3)} mVrms",
        f"  Equalized eye={_fmt(nominal.equalized_eye_width_ui)} UI x {_fmt(nominal.equalized_eye_height_mv)} mV",
        f"  Nominal electrical pass flag={nominal.pass_fail}",
        "",
        "PVT envelope",
        f"  Worst equalized eye height={_fmt(worst_eye_h)} mV; worst width={_fmt(worst_eye_w)} UI",
        f"  Worst noise={_fmt(worst_noise, 1e3)} mVrms; worst power={_fmt(worst_power)} mW",
        f"  Failed corners: {', '.join(pvt_failures) if pvt_failures else 'none'}",
        "",
        "Interpretation boundaries",
        "  The SKY130 device model is used by Ngspice for electrical simulation.",
        "  Area is a pre-layout proxy, not a placed-and-routed layout measurement.",
        "  The one-tap DFE is a behavioral receiver post-processing model; it is not transistor-level DFE circuitry.",
        "  Therefore this run is electrical/PVT validation, not physical-design signoff.",
        "",
        "Raw evidence",
        f"  Selected candidate directory: {selected_dir}",
        f"  PPO policy: {policy_path if policy_path is not None else 'not produced in validation-only mode'}",
    ]
    summary_txt = RESULTS_DIR / "final_summary.txt"
    summary_txt.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    artifacts["final_summary_txt"] = str(summary_txt)

    manifest = {
        "generated_utc": generated,
        "algorithm": algorithm,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "ngspice_executable": str(NGSPICE_EXE) if NGSPICE_EXE else None,
        "sky130_model_file": str(find_sky130_model_file()) if find_sky130_model_file() else None,
        "official_sky130_model": model_is_official(find_sky130_model_file()),
        "git": _git_metadata(),
        "run_metadata": run_metadata or {},
        "pvt_mode": pvt_mode,
        "pvt_corners": len(corners),
        "pvt_passed": passed,
        "training_seconds": training_seconds,
        "pvt_seconds": pvt_seconds,
        "artifacts": artifacts,
    }
    artifacts["artifacts_doc"] = str(RESULTS_DIR / "ARTIFACTS.md")
    manifest_path = RESULTS_DIR / "run_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    artifacts["run_manifest_json"] = str(manifest_path)

    artifacts_doc = RESULTS_DIR / "ARTIFACTS.md"
    artifacts_doc.write_text(
        "# Run artifacts\n\n"
        "These files are generated from the same run and are suitable for the report/demo.\n\n"
        "- `final_summary.txt`: concise human-readable result and limitations.\n"
        "- `final_validation.json`: complete machine-readable nominal/PVT metrics.\n"
        "- `selected_design.json`: selected parameters, targets, and validation basis.\n"
        "- `candidate_ranking.csv`: AC-screened candidates and full-validation results.\n"
        "- `metrics_summary.csv` / `pvt_metrics.csv`: rectangular tables for report plots.\n"
        "- `final_ac_response.png`: selected CTLE frequency response with target bands.\n"
        "- `final_eye_comparison.png`: raw versus one-tap DFE-corrected PRBS eye.\n"
        "- `final_topology.png`: report view of the generated CTLE and behavioral DFE boundary.\n"
        "- `pvt_metrics.png`: metric envelopes over all checked PVT corners.\n"
        "- `run_manifest.json`: tool paths, Git revision, timing, and run scope.\n\n"
        "Physical boundary: `area_validated=false` and `physical_signoff=false` until a layout is created and DRC/LVS/PEX are run.\n",
        encoding="utf-8",
    )
    return artifacts


def _load_specs(path: Optional[Path]) -> TargetSpecs:
    if path is None:
        return TargetSpecs()
    return TargetSpecs.from_mapping(json.loads(path.read_text(encoding="utf-8")))


def _propose_local_candidates(anchor: CTLEDesign, count: int, seed: int) -> List[CTLEDesign]:
    """Generate bounded, reproducible local probes around a promising design.

    PPO is intentionally used for global exploration.  This small refinement
    stage is a separate, explicit exploitation step: it creates nearby designs
    that were not necessarily visited by the policy and lets real critical-
    corner Ngspice results decide whether they are better.  It is capped so
    the robust search remains much smaller than a Cartesian parameter sweep.
    """
    if count <= 0:
        return []
    bounds = CircuitOptimizationEnv.PARAM_BOUNDS
    base = asdict(anchor)
    proposals: List[CTLEDesign] = []
    seen = {tuple(round(value, 18) for value in base.values())}

    def add(values: Dict[str, float]) -> None:
        key = tuple(round(values[name], 18) for name in base)
        if key in seen:
            return
        seen.add(key)
        proposals.append(CTLEDesign(**values))

    # Probe the parameters that directly control the CTLE zero/pole and
    # operating point first; these are the most useful directions for a
    # low-voltage/hot peaking failure.
    for name in ("rs_ohm", "cs_farad", "ibias_amp", "rd_ohm"):
        for factor in (0.80, 1.20):
            values = dict(base)
            values[name] = float(np.clip(values[name] * factor, *bounds[name]))
            add(values)
            if len(proposals) >= count:
                return proposals

    rng = np.random.default_rng(seed)
    names = tuple(base.keys())
    while len(proposals) < count:
        values = dict(base)
        for name in names:
            low, high = bounds[name]
            if name == "cs_farad":
                values[name] = float(values[name] * 10.0 ** rng.uniform(-0.12, 0.12))
            elif name == "dfe_tap":
                values[name] = float(values[name] + rng.uniform(-0.05, 0.05))
            else:
                values[name] = float(values[name] * (1.0 + rng.uniform(-0.20, 0.20)))
            values[name] = float(np.clip(values[name], low, high))
        add(values)
    return proposals


def validate_saved_design(path: Path, pvt_mode: str, pvt_corners: int,
                          pvt_workers: int, specs_path: Optional[Path] = None) -> None:
    """Run final electrical/PVT validation without retraining PPO."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    design_data = payload.get("selected_design", payload)
    design = CTLEDesign(**design_data)
    saved_specs = payload.get("target_specs", {})
    specs = _load_specs(specs_path) if specs_path is not None else TargetSpecs.from_mapping(saved_specs)
    nominal = PVTCorner("tt", specs.nominal_vdd, 27.0)
    print(f"Reusing saved design from {path}")
    nominal_metrics = evaluate_single_corner(
        design, specs, nominal, RESULTS_DIR / "reused_nominal", 0, full_metrics=True
    )
    print(f"reused design nominal reward={nominal_metrics.reward:.2f} pass={nominal_metrics.pass_fail}")
    corners = _choose_corners(specs, pvt_mode, pvt_corners)
    pvt_results, pvt_time = evaluate_parallel_pvt(
        design, specs, corners, RESULTS_DIR / "reused_pvt",
        max_workers=pvt_workers, full_metrics=True
    )
    passed = sum(int(metric.pass_fail) for metric in pvt_results)
    pwl_p, pwl_n, _ = generate_prbs7_pwl(specs.ui_seconds, 127, 0.8, 0.55 * specs.nominal_vdd)
    netlist = build_simulation_netlist(design, specs, nominal, "both", pwl_p=pwl_p, pwl_n=pwl_n)
    (RESULTS_DIR / "best_ctle_dfe_design.cir").write_text(netlist, encoding="utf-8")
    candidate_rows = [{
        "candidate_rank": 1,
        "screen_reward": nominal_metrics.reward,
        **{f"design_{key}": value for key, value in asdict(design).items()},
        **{f"metric_{key}": value for key, value in asdict(nominal_metrics).items()},
    }]
    artifacts = _write_final_artifacts(
        specs=specs, design=design, nominal=nominal_metrics,
        pvt_results=pvt_results, corners=corners, candidate_rows=candidate_rows,
        selected_dir=RESULTS_DIR / "reused_nominal", selected_trial_id=0,
        pvt_mode=pvt_mode, training_seconds=None, pvt_seconds=pvt_time,
        policy_path=None, algorithm="PPO saved-design validation",
        run_metadata={"mode": "validation_only", "input_file": str(path)},
    )
    summary = {
        "algorithm": "PPO (saved design, validation-only run)",
        "training_episodes": payload.get("training_episodes"),
        "steps_per_episode": payload.get("steps_per_episode"),
        "pvt_mode": pvt_mode,
        "pvt_corners": len(corners),
        "pvt_passed": passed,
        "pvt_seconds": pvt_time,
        "selected_design": asdict(design),
        "target_specs": asdict(specs),
        "nominal_metrics": asdict(nominal_metrics),
        "pvt_metrics": [asdict(metric) for metric in pvt_results],
        "artifacts": artifacts,
        "area_basis": nominal_metrics.area_basis,
        "area_validated": nominal_metrics.area_validated,
        "physical_signoff": nominal_metrics.physical_signoff,
        "important_limitations": [
            "PVT screen is not 45-corner sign-off unless --pvt-mode signoff --pvt-corners 45 is used.",
            "Area is a pre-layout estimate; area_validated remains false until layout extraction.",
            "DFE is a behavioral one-tap post-processing model, not transistor-level DFE circuitry.",
        ],
    }
    (RESULTS_DIR / "final_validation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Evidence bundle: {RESULTS_DIR / 'final_summary.txt'}")
    print(f"AC plot: {RESULTS_DIR / 'final_ac_response.png'}")
    print(f"Eye plot: {RESULTS_DIR / 'final_eye_comparison.png'}")
    print(json.dumps({"nominal": asdict(nominal_metrics),
                      "pvt_passed": f"{passed}/{len(corners)}"}, indent=2))


def train_rl_optimizer(num_episodes: int, steps_per_episode: int,
                       pvt_mode: str, pvt_corners: int, seed: int,
                       validate_top_k: int, pvt_workers: int,
                       specs: Optional[TargetSpecs] = None,
                       update_interval: int = 1,
                       robust_ac_corners: int = 0,
                       robust_ac_every: int = 2,
                       robust_ac_workers: int = 4,
                       robust_rerank_k: int = 12,
                       robust_local_candidates: int = 12) -> None:
    if not TORCH_AVAILABLE:
        raise RuntimeError("PyTorch is required for the PPO deliverable. Install it in the active environment; no fake NumPy fallback is used.")
    import numpy as np
    np.random.seed(seed)
    specs = specs or TargetSpecs()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_archive_dir = RESULTS_DIR / "runs" / run_id
    run_archive_dir.mkdir(parents=True, exist_ok=True)
    env = CircuitOptimizationEnv(specs=specs, max_steps_per_episode=steps_per_episode,
                                 work_dir=RESULTS_DIR / "training_spice")
    agent = PPOAgent(obs_dim=env.obs_dim, action_dim=env.action_dim, seed=seed)
    print(f"PPO training: {num_episodes} episodes x {steps_per_episode} AC-only steps")
    print(f"PPO rollout update interval: {update_interval} episode(s)")
    if robust_ac_corners:
        if robust_ac_corners != 4:
            raise ValueError("The implemented critical AC set contains exactly 4 corners; use --robust-ac-corners 4 or 0.")
        print(f"Critical-corner AC checks: every {robust_ac_every} episode(s), plus the final episode")
        print(f"Post-training robust AC reranking: up to {robust_rerank_k} candidates")
        print(f"Local robust refinement: up to {robust_local_candidates} new candidates")
    print("Full transient/HD3/noise validation is run only on the champion.")
    best_design: Optional[CTLEDesign] = None
    best_ac: Optional[DesignMetrics] = None
    best_reward = -1e9
    rewards: List[float] = []
    records: List[dict] = []
    candidate_pool: List[tuple[float, CTLEDesign]] = []
    rollout_updates = 0
    robust_checks = 0
    robust_seconds = 0.0
    start = time.time()
    for episode in range(1, num_episodes + 1):
        obs, initial_info = env.reset()
        # Include the reset candidate.  Previously an excellent initial
        # sample could become env.best_design but never reach full validation.
        initial_metrics = initial_info["metrics"]
        candidate_pool.append((float(initial_metrics["reward"]), env.current_design))
        if float(initial_metrics["reward"]) > best_reward:
            best_reward = float(initial_metrics["reward"])
            best_design = env.current_design
            best_ac = env.current_metrics
        previous_effective_reward = float(initial_metrics["reward"])
        total = 0.0
        last_update = {"policy_loss": 0.0, "value_loss": 0.0, "entropy": 0.0}
        for step in range(steps_per_episode):
            action, log_prob, value = agent.select_action(obs)
            next_obs, absolute_reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
            # PPO learns from the measured improvement caused by its action.
            # Candidate ranking still uses the absolute simulator score below.
            effective_reward = float(absolute_reward)
            robust_reward = None
            if (step == steps_per_episode - 1 or done) and robust_ac_corners:
                should_check = (episode % robust_ac_every == 0) or (episode == num_episodes)
                if should_check:
                    robust_reward, _, elapsed = env.evaluate_critical_ac(
                        env.current_design, robust_checks, robust_ac_workers
                    )
                    robust_checks += 1
                    robust_seconds += elapsed
                    # Blend nominal AC and critical-corner AC.  The simulator
                    # supplies both values; no heuristic surrogate is hidden
                    # inside the RL reward.
                    if robust_reward > -1.0e8:
                        effective_reward = 0.5 * effective_reward + 0.5 * robust_reward
            # Keep the critic numerically stable when raw circuit penalties
            # differ by tens of points across targets and corners.
            rl_reward = (effective_reward - previous_effective_reward) / 10.0
            agent.store_transition(obs, action, rl_reward, done, log_prob, value)
            obs = next_obs; total += rl_reward
            metrics = info["metrics"]
            record = {"episode": episode, "step": step + 1,
                      "nominal_reward": absolute_reward,
                      "effective_search_reward": effective_reward,
                      "rl_reward": rl_reward,
                      "robust_ac_reward": robust_reward,
                      **metrics, **info["design"]}
            records.append(record)
            candidate_pool.append((float(absolute_reward), env.current_design))
            if absolute_reward > best_reward:
                best_reward = float(absolute_reward)
                best_design = env.current_design
                best_ac = env.current_metrics
            previous_effective_reward = effective_reward
            if done: break
        if episode % update_interval == 0 or episode == num_episodes:
            last_update = agent.update()
            rollout_updates += 1
        rewards.append(total)
        print(f"episode {episode:03d}/{num_episodes}: reward={total:8.2f}, best={best_reward:8.2f}, update={last_update}")
    if best_design is None or best_ac is None:
        raise RuntimeError("PPO produced no valid AC candidate.")
    train_time = time.time() - start
    print(f"Training complete in {train_time:.1f}s; full-validating top {validate_top_k} AC candidates.")
    policy_path = RESULTS_DIR / "ppo_policy.pt"
    agent.save(str(policy_path))

    nominal = PVTCorner("tt", specs.nominal_vdd, 27.0)
    # AC reward guides exploration; full metrics choose the final candidate.
    # This avoids spending four expensive SPICE runs on every PPO action.
    ranked_pool: List[Tuple[float, CTLEDesign]] = []
    seen = set()
    for screen_reward, candidate in sorted(candidate_pool, key=lambda item: item[0], reverse=True):
        key = tuple(round(value, 18) for value in asdict(candidate).values())
        if key not in seen:
            seen.add(key)
            ranked_pool.append((float(screen_reward), candidate))

    # Nominal AC is a useful first filter, but it is not enough to choose a
    # design for PVT.  Re-rank a bounded finalist pool using real critical-
    # corner AC simulations before spending the much more expensive full
    # transient/HD3/noise validation budget.  The robust score is deliberately
    # the mean/worst-case blend, so one weak corner cannot disappear inside an
    # average.
    selection_scores: Dict[tuple, Dict[str, Optional[float]]] = {}
    if robust_ac_corners:
        rerank_pool = ranked_pool[:max(1, min(len(ranked_pool), robust_rerank_k))]
        if rerank_pool and robust_local_candidates:
            anchor = rerank_pool[0][1]
            local_candidates = _propose_local_candidates(
                anchor, robust_local_candidates, seed + 104729
            )
            # -inf marks a new local probe whose actual nominal score will be
            # read from the TT/nominal result in the loop below.
            rerank_pool.extend([(-float("inf"), candidate) for candidate in local_candidates])
        robust_scored: List[Tuple[float, float, CTLEDesign, float]] = []
        print(f"Robustly reranking {len(rerank_pool)} finalist candidates with four-corner AC")
        for rank, (nominal_score, candidate) in enumerate(rerank_pool):
            robust_reward, corner_metrics, elapsed = env.evaluate_critical_ac(
                candidate, robust_checks, robust_ac_workers
            )
            robust_checks += 1
            robust_seconds += elapsed
            valid_rewards = [metric.reward for metric in corner_metrics if metric.simulation_ok]
            worst_reward = min(valid_rewards) if valid_rewards else -1.0e9
            mean_reward = float(np.mean(valid_rewards)) if valid_rewards else -1.0e9
            if not np.isfinite(nominal_score):
                nominal_corner = next(
                    (metric.reward for corner, metric in zip(get_critical_corners_4(specs), corner_metrics)
                     if corner.process == "tt" and abs(corner.vdd - specs.nominal_vdd) < 1e-12
                     and abs(corner.temperature_c - 27.0) < 1e-12),
                    mean_reward,
                )
                nominal_score = float(nominal_corner)
            # 60% worst case + 40% mean rewards robustness without making a
            # single noisy corner dominate the entire candidate ranking.
            robust_selection = 0.6 * worst_reward + 0.4 * mean_reward
            selection = 0.5 * nominal_score + 0.5 * robust_selection
            key = tuple(round(value, 18) for value in asdict(candidate).values())
            selection_scores[key] = {
                "nominal_screen_reward": nominal_score,
                "robust_ac_reward": robust_reward,
                "robust_worst_reward": worst_reward,
                "robust_mean_reward": mean_reward,
                "selection_reward": selection,
            }
            robust_scored.append((selection, nominal_score, candidate, robust_reward))
            print(f"robust finalist {rank + 1}/{len(rerank_pool)}: "
                  f"nominal={nominal_score:.2f}, worst={worst_reward:.2f}, "
                  f"mean={mean_reward:.2f}, selection={selection:.2f}")
        ranked_pool = [(selection, candidate)
                       for selection, _, candidate, _ in sorted(robust_scored, reverse=True, key=lambda item: item[0])]

    unique_candidates = [candidate for _, candidate in ranked_pool[:max(1, validate_top_k)]]
    candidate_screen_rewards = [float(score) for score, _ in ranked_pool[:max(1, validate_top_k)]]
    full_candidates: List[tuple[CTLEDesign, DesignMetrics, Path]] = []
    candidate_rows: List[Dict[str, Any]] = []
    for index, candidate in enumerate(unique_candidates):
        candidate_dir = RESULTS_DIR / "nominal_candidates" / f"candidate_{index:02d}"
        metrics = evaluate_single_corner(candidate, specs, nominal,
                                         candidate_dir, index, full_metrics=True)
        full_candidates.append((candidate, metrics, candidate_dir))
        candidate_key = tuple(round(value, 18) for value in asdict(candidate).values())
        selection_info = selection_scores.get(candidate_key, {})
        candidate_rows.append({
            "candidate_rank": index + 1,
            "screen_reward": candidate_screen_rewards[index],
            **selection_info,
            **{f"design_{key}": value for key, value in asdict(candidate).items()},
            **{f"metric_{key}": value for key, value in asdict(metrics).items()},
        })
        failure = f" failure={metrics.failure_reason[:180]}" if metrics.failure_reason else ""
        print(f"candidate {index + 1}/{len(unique_candidates)} full reward={metrics.reward:.2f} pass={metrics.pass_fail}{failure}")
    if full_candidates:
        best_design, nominal_metrics, selected_dir = max(full_candidates, key=lambda item: item[1].reward)
        selected_trial_id = next(index for index, item in enumerate(full_candidates)
                                 if item[0] == best_design and item[2] == selected_dir)
    else:
        nominal_metrics = evaluate_single_corner(best_design, specs, nominal,
                                                 RESULTS_DIR / "nominal_validation", 0, full_metrics=True)
        selected_dir = RESULTS_DIR / "nominal_validation"
        selected_trial_id = 0
        candidate_rows.append({
            "candidate_rank": 1,
            "screen_reward": best_ac.reward if best_ac is not None else None,
            **{f"design_{key}": value for key, value in asdict(best_design).items()},
            **{f"metric_{key}": value for key, value in asdict(nominal_metrics).items()},
        })
    corners = _choose_corners(specs, pvt_mode, pvt_corners)
    pvt_results, pvt_time = evaluate_parallel_pvt(best_design, specs, corners,
                                                   RESULTS_DIR / "pvt_validation",
                                                   max_workers=pvt_workers,
                                                   full_metrics=True)
    passed = sum(int(m.pass_fail) for m in pvt_results)
    print(f"PVT {pvt_mode} validation: {passed}/{len(pvt_results)} corners pass; elapsed={pvt_time:.1f}s")

    pwl_p, pwl_n, _ = generate_prbs7_pwl(specs.ui_seconds, 127, 0.8, 0.55 * specs.nominal_vdd)
    netlist = build_simulation_netlist(best_design, specs, nominal, "both",
                                       pwl_p=pwl_p, pwl_n=pwl_n)
    (RESULTS_DIR / "best_ctle_dfe_design.cir").write_text(netlist, encoding="utf-8")
    with (RESULTS_DIR / "rl_training_history.csv").open("w", newline="", encoding="utf-8") as handle:
        if records:
            fields = sorted({key for row in records for key in row})
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore"); writer.writeheader(); writer.writerows(records)
    # Keep every training history. The root CSV remains the latest-run
    # convenience file, while the archive prevents a later smoke run from
    # destroying the evidence needed for an equal-budget comparison.
    if records:
        _write_csv(records, run_archive_dir / "rl_training_history.csv")
    # Preserve the exact fully validated finalists for optional demo plots.
    # These directories contain the raw Ngspice outputs used to choose the
    # champion, so a later run cannot make a finalist animation ambiguous.
    archived_candidates_dir = run_archive_dir / "nominal_candidates"
    for _, _, candidate_dir in full_candidates:
        destination = archived_candidates_dir / candidate_dir.name
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(candidate_dir, destination)
    (run_archive_dir / "run_metadata.json").write_text(json.dumps({
        "run_id": run_id,
        "algorithm": "PPO (PyTorch, continuous bounded actions)",
        "training_episodes": num_episodes,
        "steps_per_episode": steps_per_episode,
        "seed": seed,
        "specs": asdict(specs),
        "archived_nominal_candidates": str(archived_candidates_dir),
    }, indent=2) + "\n", encoding="utf-8")
    _plot_training(rewards, RESULTS_DIR / "rl_learning_curve.png")
    artifacts = _write_final_artifacts(
        specs=specs, design=best_design, nominal=nominal_metrics,
        pvt_results=pvt_results, corners=corners, candidate_rows=candidate_rows,
        selected_dir=selected_dir, selected_trial_id=selected_trial_id,
        pvt_mode=pvt_mode, training_seconds=train_time, pvt_seconds=pvt_time,
        policy_path=policy_path, algorithm="PPO (PyTorch, continuous bounded actions)",
        run_metadata={
            "training_episodes": num_episodes,
            "steps_per_episode": steps_per_episode,
            "seed": seed,
            "validate_top_k": validate_top_k,
            "pvt_workers": pvt_workers,
            "ppo_update_interval_episodes": update_interval,
            "critical_ac_corners": robust_ac_corners,
            "critical_ac_checks": robust_checks,
            "robust_rerank_k": robust_rerank_k,
            "robust_local_candidates": robust_local_candidates,
        },
    )
    artifacts["rl_history_archive"] = str(run_archive_dir / "rl_training_history.csv")
    summary = {
        "algorithm": "PPO (PyTorch, continuous bounded actions)",
        "training_episodes": num_episodes, "steps_per_episode": steps_per_episode,
        "full_validation_candidates": len(unique_candidates),
        "training_seconds": train_time, "pvt_mode": pvt_mode, "pvt_corners": len(corners),
        "pvt_passed": passed, "pvt_seconds": pvt_time,
        "ppo_update_interval_episodes": update_interval,
        "ppo_rollout_updates": rollout_updates,
        "critical_ac_corners": robust_ac_corners,
        "critical_ac_checks": robust_checks,
        "critical_ac_seconds": robust_seconds,
        "robust_rerank_k": robust_rerank_k,
        "robust_local_candidates": robust_local_candidates,
        "policy_file": str(policy_path),
        "selected_design": asdict(best_design),
        "target_specs": asdict(specs),
        "simulation_calls": env.simulation_calls,
        "cache_hits": env.cache_hits,
        "nominal_metrics": asdict(nominal_metrics),
        "pvt_metrics": [asdict(m) for m in pvt_results],
        "artifacts": artifacts,
        "area_basis": nominal_metrics.area_basis,
        "area_validated": nominal_metrics.area_validated,
        "physical_signoff": nominal_metrics.physical_signoff,
        "important_limitations": [
            "PVT screen is not 45-corner sign-off unless --pvt-mode signoff --pvt-corners 45 is used.",
            "Area is a pre-layout estimate; area_validated remains false until layout extraction.",
            "DFE is a behavioral one-tap post-processing model, not transistor-level DFE circuitry.",
        ],
    }
    (RESULTS_DIR / "final_validation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Evidence bundle: {RESULTS_DIR / 'final_summary.txt'}")
    print(f"AC plot: {RESULTS_DIR / 'final_ac_response.png'}")
    print(f"Eye plot: {RESULTS_DIR / 'final_eye_comparison.png'}")
    print(json.dumps({"nominal": asdict(nominal_metrics), "pvt_passed": f"{passed}/{len(corners)}"}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=12)
    parser.add_argument("--steps", type=int, default=8)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--pvt-mode", choices=("screen", "signoff"), default="screen")
    parser.add_argument("--pvt-corners", type=int, default=11,
                        help="Screen defaults to 11; use 45 with --pvt-mode signoff for required full sign-off.")
    parser.add_argument("--validate-top-k", type=int, default=3,
                        help="Full-validate this many top AC candidates before PVT.")
    parser.add_argument("--pvt-workers", type=int, default=2,
                        help="Concurrent PVT processes; 2-4 is usually fastest on a laptop.")
    parser.add_argument("--update-interval", type=int, default=1,
                        help="Accumulate this many episodes before each PPO update; 1 gives the sample-efficient default.")
    parser.add_argument("--robust-ac-corners", type=int, choices=(0, 4), default=0,
                        help="Optional critical AC check on TT/SS/FF/SF corners at episode boundaries; 0 keeps nominal-only training.")
    parser.add_argument("--robust-ac-every", type=int, default=2,
                        help="When critical AC checks are enabled, run them every N episodes and on the final episode.")
    parser.add_argument("--robust-ac-workers", type=int, default=4,
                        help="Parallel workers for the optional four-corner AC check.")
    parser.add_argument("--robust-rerank-k", type=int, default=12,
                        help="When robust AC is enabled, rerank this many top nominal candidates before full validation.")
    parser.add_argument("--robust-local-candidates", type=int, default=12,
                        help="When robust AC is enabled, create and evaluate this many bounded local probes around the best candidate.")
    parser.add_argument("--reuse-design", type=Path, default=None,
                        help="Validate selected_design from an existing final_validation.json without retraining PPO.")
    parser.add_argument("--specs-json", type=Path, default=None,
                        help="JSON file containing TargetSpecs fields; makes PPO specification-conditioned.")
    args = parser.parse_args()
    if (args.episodes < 1 or args.steps < 1 or args.validate_top_k < 1 or
            args.pvt_corners < 0 or args.pvt_workers < 1 or
            args.update_interval < 1 or args.robust_ac_every < 1 or
            args.robust_ac_workers < 1 or args.robust_rerank_k < 1 or
            args.robust_local_candidates < 0):
        parser.error("episodes, steps, validate-top-k, worker/update values, and robust-rerank-k must be positive; robust-local-candidates cannot be negative")
    specs = _load_specs(args.specs_json)
    if args.reuse_design is not None:
        validate_saved_design(args.reuse_design, args.pvt_mode, args.pvt_corners,
                              args.pvt_workers, args.specs_json)
        return
    train_rl_optimizer(args.episodes, args.steps, args.pvt_mode, args.pvt_corners,
                       args.seed, args.validate_top_k, args.pvt_workers, specs,
                       args.update_interval, args.robust_ac_corners,
                       args.robust_ac_every, args.robust_ac_workers,
                       args.robust_rerank_k, args.robust_local_candidates)


if __name__ == "__main__":
    main()
