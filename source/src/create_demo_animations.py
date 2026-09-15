"""Create honest demo animations from recorded Nebula run artifacts.

The animations replay recorded simulator/training outputs. They do not invent
new RL trajectories and they do not claim that the animation itself is a live
optimizer run.

Run from the repository root after a real PPO run and a 45-corner sign-off:
    python3 src/create_demo_animations.py \
        --ppo-history results/rl_optimization/runs/<run>/rl_training_history.csv

The generator is intentionally strict.  It never treats the optimizer's
shaped RL reward as a comparable quality score, never reuses a one-action
smoke run as a trajectory, and never silently labels a partial PVT run as
45-corner sign-off.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation, PillowWriter

from recover_signoff import recover_signoff
from search_metrics import common_ac_quality_score


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS = ROOT / "results" / "rl_optimization"
DEFAULT_BASELINE = ROOT / "results" / "pre_rl_baseline"


def _rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _float(row: Dict[str, str], key: str, default: float = math.nan) -> float:
    try:
        value = float(row.get(key, ""))
        return value if math.isfinite(value) else default
    except (TypeError, ValueError):
        return default


def _read_ac(path: Path) -> Tuple[np.ndarray, np.ndarray]:
    data = np.loadtxt(path)
    if data.ndim == 1:
        data = data[None, :]
    return data[:, 0], data[:, -1]


def _save_animation(animation: FuncAnimation, path: Path, fps: int = 10) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    animation.save(path, writer=PillowWriter(fps=fps))


def _save_poster(fig: plt.Figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # On WSL/DrvFS, replacing a stale PNG that is still open by a Windows
    # previewer can surface as ``OSError: [Errno 22] Invalid argument``.
    # Remove the previous poster first so each render starts cleanly.
    if path.exists():
        path.unlink()
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())


def _style(fig: plt.Figure, title: str) -> None:
    fig.patch.set_facecolor("#0b1220")
    fig.suptitle(title, color="#eef5ff", fontsize=16, fontweight="bold")
    for ax in fig.axes:
        ax.set_facecolor("#111c2e")
        ax.tick_params(colors="#b9cce2", labelsize=8)
        for spine in ax.spines.values():
            spine.set_color("#385071")
        ax.xaxis.label.set_color("#b9cce2")
        ax.yaxis.label.set_color("#b9cce2")
        ax.title.set_color("#eef5ff")
        ax.grid(color="#2a3e59", alpha=0.55)


def make_ppo_search(history: List[Dict[str, str]], selected: Dict[str, Any], out: Path) -> None:
    # The PPO update uses a delta-shaped reward for learning.  For a demo, the
    # meaningful vertical axis is the absolute quality of the circuit actually
    # measured by Ngspice.  Recomputing one common AC score also makes this
    # plot comparable with the non-adaptive reference animation.
    values = [common_ac_quality_score(row) for row in history]
    rd = [_float(row, "rd_ohm") for row in history]
    rs = [_float(row, "rs_ohm") for row in history]
    best = np.maximum.accumulate(values)
    selected_design = selected.get("selected_design", {})

    fig, (ax_reward, ax_space) = plt.subplots(1, 2, figsize=(12, 6))
    _style(fig, "Recorded PPO exploration: propose -> Ngspice -> measured AC quality")
    fig.subplots_adjust(top=0.86, wspace=0.28)
    reward_line, = ax_reward.plot([], [], color="#49d3c6", linewidth=2.5, label="best-so-far reward")
    current_point, = ax_reward.plot([], [], "o", color="#f0b45a", markersize=7, label="current action")
    points = ax_space.scatter([], [], c=[], cmap="viridis", vmin=min(values), vmax=max(values), s=34)
    selected_point = ax_space.scatter([], [], marker="*", s=180, color="#f0b45a", edgecolor="white", linewidth=0.8, label="selected full-validation design")
    ax_reward.set(xlabel="Recorded PPO interaction", ylabel="Common AC quality score (100 = ideal)")
    ax_space.set(xlabel="RD (ohm)", ylabel="RS (ohm)", title="Actions explored in parameter space")
    ax_reward.legend(loc="lower right", fontsize=8)
    ax_space.legend(loc="best", fontsize=8)
    ax_reward.set_xlim(1, max(2, len(values)))
    ax_reward.set_ylim(min(values) - 5, max(best) + 5)
    ax_space.set_xlim(min(rd) - 40, max(rd) + 40)
    ax_space.set_ylim(min(rs) - 40, max(rs) + 40)

    def update(frame: int):
        end = frame + 1
        reward_line.set_data(np.arange(1, end + 1), best[:end])
        current_point.set_data([end], [values[frame]])
        points.set_offsets(np.column_stack([rd[:end], rs[:end]]))
        points.set_array(np.asarray(values[:end]))
        if selected_design:
            selected_point.set_offsets([[float(selected_design["rd_ohm"]), float(selected_design["rs_ohm"])]] )
        ax_reward.set_title(
            f"PPO has evaluated {end}/{len(values)} recorded actions · policy sees measured results",
            color="#eef5ff",
        )
        return reward_line, current_point, points, selected_point

    animation = FuncAnimation(fig, update, frames=len(values), interval=100, blit=False)
    _save_animation(animation, out / "ppo_search.gif", fps=10)
    update(len(values) - 1)
    _save_poster(fig, out / "ppo_search.png")
    plt.close(fig)


def make_action_trace(history: List[Dict[str, str]], out: Path) -> None:
    fields = [
        ("rd_ohm", "RD (ohm)", 1.0), ("rs_ohm", "RS (ohm)", 1.0),
        ("cs_farad", "CS (fF)", 1e15), ("ibias_amp", "Ibias (mA)", 1e3),
        ("w_meter", "W (um)", 1e6), ("l_meter", "L (um)", 1e6),
        ("dfe_tap", "DFE tap", 1.0),
    ]
    x = np.arange(1, len(history) + 1)
    # There are seven tracked parameters.  Use six half-width panels and let
    # the final DFE panel span the bottom row; this avoids rendering an empty
    # eighth subplot in the demo poster/GIF.
    fig = plt.figure(figsize=(12, 10))
    grid = fig.add_gridspec(4, 2, hspace=0.45, wspace=0.28)
    axes = []
    for row, col in [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)]:
        axes.append(fig.add_subplot(grid[row, col], sharex=axes[0] if axes else None))
    axes.append(fig.add_subplot(grid[3, :], sharex=axes[0]))
    _style(fig, "Recorded RL actions: circuit parameters change before each Ngspice evaluation")
    fig.subplots_adjust(top=0.91)
    lines = []
    for ax, (key, label, scale) in zip(axes, fields):
        y = np.asarray([_float(row, key) * scale for row in history])
        line, = ax.plot([], [], color="#49d3c6", linewidth=2)
        marker, = ax.plot([], [], "o", color="#f0b45a", markersize=5)
        ax.set_ylabel(label, fontsize=8)
        ax.set_xlim(1, max(2, len(history)))
        pad = max(1e-12, (np.nanmax(y) - np.nanmin(y)) * 0.12)
        ax.set_ylim(np.nanmin(y) - pad, np.nanmax(y) + pad)
        lines.append((line, marker, y))
    axes[-1].set_xlabel("Recorded PPO interaction")

    def update(frame: int):
        end = frame + 1
        for line, marker, y in lines:
            line.set_data(x[:end], y[:end])
            marker.set_data([x[frame]], [y[frame]])
        fig.suptitle(f"Recorded RL action {end}/{len(history)}", color="#eef5ff", fontsize=16, fontweight="bold")
        return tuple(item for pair in lines for item in pair[:2])

    animation = FuncAnimation(fig, update, frames=len(history), interval=100, blit=False)
    _save_animation(animation, out / "rl_action_trace.gif", fps=10)
    update(len(history) - 1)
    _save_poster(fig, out / "rl_action_trace.png")
    plt.close(fig)


def make_baseline_comparison(rl_history: List[Dict[str, str]], baseline: List[Dict[str, str]], out: Path) -> None:
    budget = min(len(rl_history), len(baseline))
    if budget < 2:
        raise ValueError(
            "Need at least two recorded PPO and reference evaluations for a "
            "comparison. The current history was overwritten by a smoke run."
        )
    rl_values = np.asarray([common_ac_quality_score(row) for row in rl_history[:budget]])
    base_values = np.asarray([common_ac_quality_score(row) for row in baseline[:budget]])
    rl_best = np.maximum.accumulate(rl_values)
    base_best = np.maximum.accumulate(base_values)
    frame_count = budget

    fig, ax = plt.subplots(figsize=(10, 6))
    _style(fig, "Equal-budget search comparison: PPO versus non-adaptive reference")
    fig.subplots_adjust(top=0.86)
    ax.set_xlabel("Recorded candidate evaluation")
    ax.set_ylabel("Common AC quality score (100 = ideal)")
    ax.axhline(100.0, color="#f0b45a", linestyle=":", linewidth=1.3, label="ideal score = 100")
    ax.set_xlim(1, frame_count)
    ax.set_ylim(min(np.min(rl_best), np.min(base_best)) - 5, max(np.max(rl_best), np.max(base_best)) + 5)
    rl_line, = ax.plot([], [], color="#49d3c6", linewidth=2.5, label="PPO AC exploration")
    base_line, = ax.plot([], [], color="#b78cff", linewidth=2.5, label="non-adaptive pre-RL reference")
    ax.legend(loc="lower right", fontsize=9)
    ax.text(0.02, 0.04, "Shared measured AC score; not a controlled runtime benchmark", transform=ax.transAxes,
            color="#f0b45a", fontsize=9)

    def update(frame: int):
        end = frame + 1
        rl_end = min(end, len(rl_best))
        base_end = min(end, len(base_best))
        if rl_end:
            rl_line.set_data(np.arange(1, rl_end + 1), rl_best[:rl_end])
        if base_end:
            base_line.set_data(np.arange(1, base_end + 1), base_best[:base_end])
        ax.set_title(f"Equal budget shown: {end}/{frame_count}", color="#eef5ff")
        return rl_line, base_line

    animation = FuncAnimation(fig, update, frames=frame_count, interval=85, blit=False)
    _save_animation(animation, out / "baseline_vs_ppo.gif", fps=12)
    update(frame_count - 1)
    _save_poster(fig, out / "baseline_vs_ppo.png")
    plt.close(fig)


def make_response_animation(results: Path, out: Path,
                            candidates_dir: Optional[Path] = None,
                            selected_ac_path: Optional[Path] = None) -> None:
    """Animate only an explicitly supplied finalist set.

    Candidate directories in the root results folder can belong to a later
    smoke run.  The caller therefore has to opt into this optional animation
    with the candidate directory belonging to the same PPO run.
    """
    if candidates_dir is None:
        return
    paths = sorted(candidates_dir.glob("candidate_*/ac_*.txt"))
    curves: List[Tuple[str, np.ndarray, np.ndarray]] = []
    for path in paths:
        try:
            freq, gain = _read_ac(path)
            curves.append((path.parent.name, freq, gain))
        except (OSError, ValueError):
            continue
    if not curves:
        return
    selected_path = selected_ac_path or (results / "reused_nominal" / "ac_0.txt")
    selected = _read_ac(selected_path) if selected_path.exists() else None
    fig, ax = plt.subplots(figsize=(10, 6))
    _style(fig, "Recorded finalist responses: AC evaluation before full validation")
    fig.subplots_adjust(top=0.86)
    ax.set_xscale("log")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Differential gain (dB)")
    ax.set_xlim(1e7, 6e9)
    ymin = min(float(np.min(gain)) for _, _, gain in curves) - 2
    ymax = max(float(np.max(gain)) for _, _, gain in curves) + 2
    ax.set_ylim(ymin, ymax)
    ax.axvspan(1.25e9, 2.5e9, color="#49d3c6", alpha=0.10, label="allowed peak-frequency band")
    ax.axvline(2.5e9, color="#f0b45a", linestyle="--", linewidth=1.5, label="2.5 GHz Nyquist")
    lines = []
    for _, _, _ in curves:
        line, = ax.plot([], [], linewidth=1.8)
        lines.append(line)
    selected_line, = ax.plot([], [], color="#ffffff", linewidth=3, label="selected design")
    ax.legend(loc="lower right", fontsize=8)

    def update(frame: int):
        for i, (_, freq, gain) in enumerate(curves):
            if i <= frame:
                lines[i].set_data(freq, gain)
                lines[i].set_label(curves[i][0])
        if selected is not None and frame >= len(curves) - 1:
            selected_line.set_data(selected[0], selected[1])
        ax.legend(loc="lower right", fontsize=8)
        ax.set_title(f"Finalist AC traces revealed: {min(frame + 1, len(curves))}/{len(curves)}", color="#eef5ff")
        return tuple(lines) + (selected_line,)

    animation = FuncAnimation(fig, update, frames=len(curves), interval=500, blit=False)
    _save_animation(animation, out / "finalist_responses.gif", fps=2)
    update(len(curves) - 1)
    _save_poster(fig, out / "finalist_responses.png")
    plt.close(fig)


def make_pvt_animation(rows: List[Dict[str, str]], out: Path) -> None:
    if len(rows) != 45:
        raise ValueError(
            f"The final PVT animation requires exactly 45 recorded corners; found {len(rows)}. "
            "Use the preserved raw sign-off directory with recover_signoff.py."
        )
    peaking = np.asarray([_float(row, "peaking_db") for row in rows])
    eye = np.asarray([_float(row, "equalized_eye_height_mv") for row in rows])
    noise = np.asarray([_float(row, "input_referred_noise_vrms") * 1e3 for row in rows])
    passed = [row.get("pass_fail", "False").lower() == "true" for row in rows]
    labels = [f"{row.get('process','?')} {float(row.get('vdd_v',0)):.2f}V {float(row.get('temperature_c',0)):.0f}C" for row in rows]
    x = np.arange(1, len(rows) + 1)
    fig, axes = plt.subplots(3, 1, figsize=(12, 9), sharex=True)
    _style(fig, "Recorded 45-corner PVT validation")
    fig.subplots_adjust(top=0.91, hspace=0.36)
    titles = [(axes[0], peaking, "Peaking (dB)", 3.0, 12.0, "Required band 3-12 dB"),
              (axes[1], eye, "Equalized eye height (mV)", 100.0, None, "Minimum 100 mV"),
              (axes[2], noise, "Input-referred noise (mVrms)", None, 1.5, "Maximum 1.5 mVrms")]
    artists = []
    for ax, values, ylabel, low, high, note in titles:
        ax.set_ylabel(ylabel, fontsize=9)
        if low is not None:
            ax.axhline(low, color="#f0b45a", linestyle="--", linewidth=1.2)
        if high is not None:
            ax.axhline(high, color="#f0b45a", linestyle="--", linewidth=1.2)
        if low is not None and high is not None:
            ax.axhspan(low, high, color="#49d3c6", alpha=0.08)
        ax.text(0.99, 0.86, note, transform=ax.transAxes, ha="right", color="#f0b45a", fontsize=8)
        ax.set_xlim(1, len(rows))
        limits = [float(np.nanmin(values)), float(np.nanmax(values))]
        if low is not None:
            limits.append(float(low))
        if high is not None:
            limits.append(float(high))
        lo, hi = min(limits), max(limits)
        pad = max((hi - lo) * 0.25, 0.1)
        ax.set_ylim(lo - pad, hi + pad)
        line, = ax.plot([], [], color="#49d3c6", linewidth=1.8)
        scatter = ax.scatter([], [], s=30)
        artists.append((line, scatter))
    axes[-1].set_xlabel("PVT corner evaluation order")

    def update(frame: int):
        end = frame + 1
        for (line, scatter), (_, values, *_rest) in zip(artists, titles):
            line.set_data(x[:end], values[:end])
            colors = ["#49d3c6" if passed[i] else "#e56b6f" for i in range(end)]
            scatter.set_offsets(np.column_stack([x[:end], values[:end]]))
            scatter.set_color(colors)
        count = sum(passed[:end])
        fig.suptitle(f"Recorded PVT validation: {end}/{len(rows)} corners · {count} passed", color="#eef5ff", fontsize=16, fontweight="bold")
        axes[-1].set_xticks(x[::max(1, len(x) // 9)])
        return tuple(item for pair in artists for item in pair)

    animation = FuncAnimation(fig, update, frames=len(rows), interval=100, blit=False)
    _save_animation(animation, out / "pvt_validation.gif", fps=10)
    update(len(rows) - 1)
    _save_poster(fig, out / "pvt_validation.png")
    plt.close(fig)


def _find_recorded_ppo_history(results: Path, minimum_rows: int = 2) -> Optional[Path]:
    """Find an archived PPO history, never falling back to a smoke CSV."""
    candidates = []
    for path in (results / "runs").glob("*/rl_training_history.csv"):
        try:
            count = len(_rows(path))
        except (OSError, csv.Error):
            continue
        if count >= minimum_rows:
            candidates.append((path.stat().st_mtime, count, path))
    if not candidates:
        return None
    # Prefer the newest complete trajectory; if timestamps tie, prefer more
    # observations so the animation contains the strongest evidence available.
    return max(candidates, key=lambda item: (item[0], item[1]))[2]


def _load_selected(path: Optional[Path], results: Path) -> Dict[str, Any]:
    if path is None:
        path = results / "signoff_45_recovered" / "selected_design.json"
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if "selected_design" in payload:
        return payload
    return {"selected_design": payload}


def _write_manifest(out: Path, *, ppo_path: Path, pvt_path: Path,
                    baseline_path: Optional[Path], selected_path: Optional[Path],
                    ppo_count: int, pvt_count: int) -> None:
    """Leave provenance beside every generated animation set."""
    manifest = {
        "description": "Demo animations generated from recorded project artifacts",
        "ppo_history": str(ppo_path.resolve()),
        "ppo_rows": ppo_count,
        "pvt_history": str(pvt_path.resolve()),
        "pvt_rows": pvt_count,
        "baseline_history": str(baseline_path.resolve()) if baseline_path else None,
        "selected_design": str(selected_path.resolve()) if selected_path else None,
        "comparison_score": "common measured AC quality score; reward columns ignored",
        "pvt_scope": "45 recorded corners required",
        "warning": "Animations replay recorded outputs; they are not live simulation.",
    }
    out.joinpath("animation_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Create honest animated demo artifacts from saved Nebula results")
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--ppo-history", type=Path, default=None,
                        help="Archived PPO CSV; newest archive with at least 2 rows is used by default")
    parser.add_argument("--pvt-history", type=Path, default=None,
                        help="45-row PVT CSV; recovered sign-off CSV is used by default")
    parser.add_argument("--pvt-raw-dir", type=Path, default=None,
                        help="Preserved c_00..c_44 raw outputs; recover them if no valid PVT CSV exists")
    parser.add_argument("--selected-result", type=Path, default=None,
                        help="JSON containing the selected design marker")
    parser.add_argument("--nominal-candidates-dir", type=Path, default=None,
                        help="Optional same-run candidate archive for finalist_responses.gif")
    parser.add_argument("--specs-json", type=Path, default=ROOT / "configs" / "pcie_gen2.json")
    parser.add_argument("--pvt-only", action="store_true",
                        help="Generate only the verified 45-corner PVT animation")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    results = args.results.resolve()
    baseline = args.baseline.resolve()
    out = (args.out or results / "demo_animations" / "final_signoff_45").resolve()
    out.mkdir(parents=True, exist_ok=True)

    # This mode is useful immediately because the preserved 45-corner signoff
    # can be recovered even when the PPO trajectory CSV was later overwritten
    # by a one-action smoke run.  It never creates misleading PPO animations.
    if args.pvt_only:
        recovered_dir = results / "signoff_45_recovered"
        pvt_path = args.pvt_history.resolve() if args.pvt_history else recovered_dir / "pvt_metrics.csv"
        raw_pvt_dir = args.pvt_raw_dir.resolve() if args.pvt_raw_dir else results / "reused_pvt"
        if (not pvt_path.exists() or len(_rows(pvt_path)) != 45) and raw_pvt_dir.exists():
            recover_signoff(
                raw_pvt_dir, results / "reused_nominal", recovered_dir,
                args.specs_json.resolve() if args.specs_json.exists() else None,
            )
        if not pvt_path.exists():
            raise SystemExit("Missing a 45-row PVT CSV. Supply --pvt-raw-dir or recover it first.")
        pvt_rows = _rows(pvt_path)
        if len(pvt_rows) != 45:
            raise SystemExit(f"Refusing partial PVT animation: {pvt_path} has {len(pvt_rows)} rows, not 45.")
        make_pvt_animation(pvt_rows, out)
        out.joinpath("animation_manifest.json").write_text(json.dumps({
            "description": "Verified PVT animation from preserved Ngspice raw outputs",
            "pvt_history": str(pvt_path.resolve()),
            "pvt_rows": len(pvt_rows),
            "pvt_scope": "45 recorded corners",
            "warning": "This mode intentionally creates no PPO trajectory claims.",
        }, indent=2) + "\n", encoding="utf-8")
        print(f"Created verified PVT animation in: {out}")
        return

    history_path = (args.ppo_history.resolve() if args.ppo_history else
                    _find_recorded_ppo_history(results))
    if history_path is None or not history_path.exists():
        raise SystemExit(
            "No archived PPO trajectory with at least two actions was found. "
            "The current root CSV is a smoke run and is intentionally rejected; "
            "run PPO again and keep results/rl_optimization/runs/<run>/rl_training_history.csv."
        )
    history = _rows(history_path)
    if len(history) < 2:
        raise SystemExit("Need at least two recorded PPO actions for the action animations.")

    recovered_dir = results / "signoff_45_recovered"
    pvt_path = args.pvt_history.resolve() if args.pvt_history else recovered_dir / "pvt_metrics.csv"
    selected_path = args.selected_result.resolve() if args.selected_result else recovered_dir / "selected_design.json"
    raw_pvt_dir = args.pvt_raw_dir.resolve() if args.pvt_raw_dir else results / "reused_pvt"
    if (not pvt_path.exists() or len(_rows(pvt_path)) != 45) and raw_pvt_dir.exists():
        recover_signoff(
            raw_pvt_dir, results / "reused_nominal", recovered_dir,
            args.specs_json.resolve() if args.specs_json.exists() else None,
        )
    if not pvt_path.exists():
        raise SystemExit("Missing a 45-row PVT CSV. Supply --pvt-raw-dir or recover it first.")
    pvt_rows = _rows(pvt_path)
    if len(pvt_rows) != 45:
        raise SystemExit(f"Refusing partial PVT animation: {pvt_path} has {len(pvt_rows)} rows, not 45.")
    selected = _load_selected(selected_path, results)
    baseline_rows = _rows(baseline / "pre_rl_history.csv") if (baseline / "pre_rl_history.csv").exists() else []

    make_ppo_search(history, selected, out)
    make_action_trace(history, out)
    if baseline_rows:
        make_baseline_comparison(history, baseline_rows, out)
    make_response_animation(
        results, out,
        candidates_dir=args.nominal_candidates_dir.resolve() if args.nominal_candidates_dir else None,
        selected_ac_path=(results / "reused_nominal" / "ac_0.txt") if (results / "reused_nominal" / "ac_0.txt").exists() else None,
    )
    make_pvt_animation(pvt_rows, out)
    _write_manifest(
        out, ppo_path=history_path, pvt_path=pvt_path,
        baseline_path=baseline / "pre_rl_history.csv" if baseline_rows else None,
        selected_path=selected_path if selected_path.exists() else None,
        ppo_count=len(history), pvt_count=len(pvt_rows),
    )
    print(f"Created demo artifacts in: {out}")
    for path in sorted(out.iterdir()):
        print(f"  {path.name}")


if __name__ == "__main__":
    main()
