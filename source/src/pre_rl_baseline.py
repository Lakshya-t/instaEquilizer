"""
Pre-RL, PDK-aware baseline for the Nebula AI/ML for Analog Design project.

What this file does
-------------------
1. Stores the hackathon specifications in one place.
2. Generates a parameterised, SKY130-backed differential CTLE netlist.
3. Runs many candidate designs in one Ngspice process per PVT corner.
4. Measures the AC response and scores candidates against the target.
5. Writes a reproducible CSV history and the best candidate netlist.

What this file does NOT claim yet
----------------------------------
HD3, integrated input-referred noise, transient eye opening, extracted area,
and full PVT pass/fail are not silently invented. They remain unmeasured until
their dedicated testbenches are added. Therefore a candidate can be the best
AC baseline without being called a final hackathon pass.

This baseline is intentionally not Reinforcement Learning. It gives us a
truthful reference point. The future RL environment must call the same
simulation and scoring functions so that RL is compared fairly with this
baseline.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import random
import shutil
import subprocess
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Iterable, Optional

import numpy as np


# ---------------------------------------------------------------------------
# 1. Paths and simulator discovery
# ---------------------------------------------------------------------------

# This file is in <project>/src, so parents[1] is the project directory.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results" / "pre_rl_baseline"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# Prefer the explicit executable selected by the user. If it is not set,
# discover a normal Linux/Windows Ngspice executable from PATH.
_configured_ngspice = os.environ.get("NGSPICE_EXE")
NGSPICE_EXE = Path(_configured_ngspice) if _configured_ngspice else (
    Path(shutil.which("ngspice_con") or shutil.which("ngspice") or "ngspice")
)


# ---------------------------------------------------------------------------
# 2. Official target specifications and PVT representation
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TargetSpecs:
    """Numbers taken from the supplied Astera Labs problem statement."""

    # PCIe Gen2: 5.0 Gb/s NRZ gives a 2.5 GHz Nyquist frequency.
    data_rate_bps: float = 5.0e9
    nyquist_hz: float = 2.5e9

    # Required CTLE high-frequency peaking and tunable peak-frequency band.
    min_peaking_db: float = 3.0
    target_peaking_db: float = 6.0
    max_peaking_db: float = 12.0
    min_peak_freq_hz: float = 1.25e9
    max_peak_freq_hz: float = 2.5e9

    # The statement does not specify the receiver/interconnect load. This is
    # an explicit modelling assumption, not an official requirement.
    output_load_farad: float = 250e-15

    # Remaining official requirements that need dedicated testbenches.
    hd3_test_freq_hz: float = 100e6
    max_hd3_db: float = -30.0
    noise_start_hz: float = 10e6
    noise_stop_hz: float = 5e9
    max_input_noise_vrms: float = 1.5e-3
    max_power_mw: float = 15.0
    max_area_mm2: float = 0.05
    min_eye_width_ui: float = 0.4
    min_eye_height_v: float = 100e-3

    # The supplied statement does not state nominal VDD. SKY130 1.8 V devices
    # are used, and 1.2 V is retained as a modelling assumption from the
    # project brief. This must be confirmed with the hackathon mentors.
    nominal_vdd: float = 1.2


@dataclass(frozen=True)
class PVTCorner:
    process: str
    vdd: float
    temperature_c: float


def required_pvt_corners(specs: TargetSpecs) -> list[PVTCorner]:
    """Return all 5 process x 3 supply x 3 temperature combinations."""

    return [
        PVTCorner(process=process, vdd=vdd, temperature_c=temp)
        for process in ("tt", "ss", "ff", "sf", "fs")
        for vdd in (0.95 * specs.nominal_vdd, specs.nominal_vdd,
                    1.05 * specs.nominal_vdd)
        for temp in (0.0, 27.0, 125.0)
    ]


# ---------------------------------------------------------------------------
# 3. Candidate design and measured metrics
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CTLEDesign:
    """Parameters exposed to the pre-RL search and later RL agent."""

    rd_ohm: float       # one resistive load on each output
    rs_ohm: float       # differential source-degeneration resistor
    cs_farad: float     # differential source-degeneration capacitor
    ibias_amp: float    # total differential-pair tail current
    w_meter: float      # NMOS width, kept internally in metres
    l_meter: float      # NMOS length, kept internally in metres
    dfe_tap: float      # reserved for the later transient 1-tap DFE model


@dataclass
class DesignMetrics:
    """Measurements and reward for one candidate at one corner."""

    simulation_ok: bool
    failure_reason: str = ""
    low_freq_gain_db: Optional[float] = None
    peak_gain_db: Optional[float] = None
    peaking_db: Optional[float] = None
    peak_freq_hz: Optional[float] = None
    gain_at_nyquist_db: Optional[float] = None
    peak_at_sweep_boundary: bool = False
    power_mw: Optional[float] = None
    area_mm2: Optional[float] = None
    hd3_db: Optional[float] = None
    input_referred_noise_vrms: Optional[float] = None
    eye_width_ui: Optional[float] = None
    eye_height_v: Optional[float] = None
    reward: float = -1.0e9
    pass_fail: bool = False


# ---------------------------------------------------------------------------
# 4. SKY130 PDK discovery and Ngspice startup configuration
# ---------------------------------------------------------------------------

def find_sky130_model_file() -> Optional[Path]:
    """Find the installed SKY130 Ngspice library without downloading it."""

    direct = os.environ.get("SKY130_MODEL_FILE")
    if direct and Path(direct).is_file():
        return Path(direct)

    roots: list[Path] = []
    direct_root = os.environ.get("SKY130_PDK_ROOT")
    if direct_root:
        roots.append(Path(direct_root))

    pdk_root = os.environ.get("PDK_ROOT")
    if pdk_root:
        pdk_name = os.environ.get("PDK", "sky130A")
        roots.extend((Path(pdk_root) / pdk_name, Path(pdk_root)))

    for root in roots:
        candidate = root / "libs.tech" / "ngspice" / "sky130.lib.spice"
        if candidate.is_file():
            return candidate
    return None


def prepare_ngspice_environment() -> dict[str, str]:
    """Create the SKY130-compatible Ngspice startup file and return env vars."""

    # These settings must be read at Ngspice startup, before the SKY130 .lib
    # is parsed. Setting them only inside a later .control block is too late.
    init_dir = RESULTS_DIR / "ngspice_init"
    init_dir.mkdir(parents=True, exist_ok=True)
    (init_dir / ".spiceinit").write_text(
        "set ngbehavior=hsa\n"
        "set no_auto_braces\n"
        "set ng_nomodcheck\n"
        "set skywaterpdk\n"
        "option klu\n",
        encoding="utf-8",
    )

    environment = os.environ.copy()
    environment["SPICE_USERINIT_DIR"] = str(init_dir)
    return environment


# ---------------------------------------------------------------------------
# 5. Candidate generation and simple bookkeeping estimates
# ---------------------------------------------------------------------------

def latin_hypercube_designs(count: int, seed: int) -> list[CTLEDesign]:
    """Generate reproducible space-filling candidates, not a grid sweep.

    Each parameter receives one sample in each of ``count`` equal intervals,
    then the intervals are independently shuffled. This gives better coverage
    than repeatedly drawing clustered uniform random values while still using
    only ``count`` simulations.
    """

    rng = random.Random(seed)

    def unit_samples() -> list[float]:
        values = [(i + rng.random()) / count for i in range(count)]
        rng.shuffle(values)
        return values

    rd = unit_samples()
    rs = unit_samples()
    cs = unit_samples()
    ibias = unit_samples()
    width = unit_samples()
    length = unit_samples()
    dfe = unit_samples()

    def linear(x: float, low: float, high: float) -> float:
        return low + x * (high - low)

    # These are engineering search bounds, not claims about the official
    # specification. They are deliberately explicit for the report.
    designs: list[CTLEDesign] = []
    for i in range(count):
        designs.append(CTLEDesign(
            # Keep the load resistance in a high-speed range for the first
            # CTLE calibration. The full range can be restored after the
            # circuit shows a finite peak in the required band.
            rd_ohm=linear(rd[i], 200.0, 1200.0),
            rs_ohm=linear(rs[i], 20.0, 800.0),
            # Capacitor values span three decades, so interpolate in log10.
            cs_farad=10 ** linear(cs[i], -15.0, -12.0),
            ibias_amp=linear(ibias[i], 0.5e-3, 10e-3),
            # Keep the exploratory single-finger width within the valid
            # range already demonstrated by the selected SKY130 model bins.
            w_meter=linear(width[i], 5e-6, 80e-6),
            # SKY130 nfet_01v8 does not have a valid model bin below 150 nm.
            l_meter=linear(length[i], 150e-9, 300e-9),
            dfe_tap=linear(dfe[i], -0.5, 0.5),
        ))
    return designs


def local_refinements(seeds: list[CTLEDesign]) -> list[CTLEDesign]:
    """Generate a small deterministic neighbourhood around good candidates.

    This is a pre-RL local-search stage. It does not learn a policy; it uses
    the measured reward to spend additional SPICE simulations near promising
    points. The factors deliberately target the current failure mode: increase
    source degeneration and move the associated pole/zero slightly lower.
    """

    bounds = {
        "rd_ohm": (200.0, 1200.0),
        "rs_ohm": (20.0, 800.0),
        "cs_farad": (1e-15, 1e-12),
        "ibias_amp": (0.5e-3, 10e-3),
        "w_meter": (5e-6, 80e-6),
        "l_meter": (150e-9, 300e-9),
        "dfe_tap": (-0.5, 0.5),
    }

    # (RD, RS, CS, IBIAS, W, L, DFE) multiplicative/additive factors.
    patterns = (
        (1.00, 1.20, 1.00, 1.00, 1.00, 1.00, 0.00),
        (1.00, 1.00, 1.20, 1.00, 1.00, 1.00, 0.00),
        (1.10, 1.20, 1.00, 1.00, 1.00, 1.00, 0.00),
        (1.10, 1.10, 1.20, 1.00, 1.00, 1.00, 0.00),
        (0.90, 1.20, 1.00, 1.10, 1.10, 0.95, 0.00),
        (1.00, 1.30, 0.85, 1.00, 1.00, 1.00, 0.00),
        (0.95, 1.15, 1.15, 0.90, 1.10, 1.00, 0.00),
        (1.15, 0.90, 1.00, 1.10, 0.90, 1.00, 0.00),
    )

    def clip(value: float, name: str) -> float:
        low, high = bounds[name]
        return min(high, max(low, value))

    refined: list[CTLEDesign] = []
    seen: set[tuple[float, ...]] = set()
    for seed in seeds[:4]:
        for rd_f, rs_f, cs_f, ib_f, w_f, l_f, dfe_delta in patterns:
            candidate = CTLEDesign(
                rd_ohm=clip(seed.rd_ohm * rd_f, "rd_ohm"),
                rs_ohm=clip(seed.rs_ohm * rs_f, "rs_ohm"),
                cs_farad=clip(seed.cs_farad * cs_f, "cs_farad"),
                ibias_amp=clip(seed.ibias_amp * ib_f, "ibias_amp"),
                w_meter=clip(seed.w_meter * w_f, "w_meter"),
                l_meter=clip(seed.l_meter * l_f, "l_meter"),
                dfe_tap=clip(seed.dfe_tap + dfe_delta, "dfe_tap"),
            )
            key = tuple(asdict(candidate).values())
            if key not in seen:
                seen.add(key)
                refined.append(candidate)
    return refined


def estimate_area_mm2(design: CTLEDesign) -> float:
    """Return a clearly-labelled early area estimate, not layout signoff."""

    mos_area = 2.0 * design.w_meter * design.l_meter * 1e6
    resistor_area = (2.0 * design.rd_ohm + 2.0 * design.rs_ohm) * 1e-8
    capacitor_area = design.cs_farad / 1e-15 * 2e-7
    return mos_area + resistor_area + capacitor_area


def spice_number(value: float) -> str:
    """Format a floating-point value for a SPICE netlist."""

    return f"{value:.8e}"


def pdk_geometry_um(value_m: float) -> str:
    """Convert internal metres to SKY130's micrometre-scaled geometry.

    The SKY130 model files set ``.options scale=1e-6``. Consequently, a
    150-nm channel must appear in an instance as ``l=0.15``, not ``l=1.5e-7``.
    This conversion fixed the earlier 'could not find a valid modelname' error.
    """

    return f"{value_m * 1e6:.8g}"


# ---------------------------------------------------------------------------
# 6. Parameterised netlist: one circuit, many candidate parameter sets
# ---------------------------------------------------------------------------

def parameterised_ac_netlist(
    specs: TargetSpecs,
    corner: PVTCorner,
    model_file: Path,
    candidate_output_commands: Iterable[str],
    ac_points_per_decade: int,
    stop_hz: float,
) -> str:
    """Build one Ngspice deck containing all candidates for one corner.

    The key runtime improvement is here: the SKY130 library is loaded once,
    and each candidate changes only .param values using alterparam + reset.
    """

    commands = "\n".join(candidate_output_commands)
    return f"""* Nebula pre-RL parameterised CTLE batch
* Process={corner.process}, VDD={corner.vdd:.6f} V, Temp={corner.temperature_c:.1f} C

.lib \"{model_file.as_posix()}\" {corner.process}
.temp {corner.temperature_c}
.options numdgt=7

.param RD=1000
.param RS=200
.param CS=1e-13
.param IBIAS=2e-3
.param WUM=20
.param LUM=0.18

VDD vdd 0 DC {corner.vdd:.8g}
Vinp inp 0 DC {0.55 * corner.vdd:.8g} AC 0.5
Vinn inn 0 DC {0.55 * corner.vdd:.8g} AC -0.5

RDp vdd outp {{RD}}
RDn vdd outn {{RD}}
Cloadp outp 0 {specs.output_load_farad:.8e}
Cloadn outn 0 {specs.output_load_farad:.8e}

* One differential NMOS pair from the SKY130 open-source PDK.
XM1 outp inp sp 0 sky130_fd_pr__nfet_01v8 w={{WUM}} l={{LUM}} nf=1
XM2 outn inn sn 0 sky130_fd_pr__nfet_01v8 w={{WUM}} l={{LUM}} nf=1

* Differential source degeneration: Rs is in parallel with Cs between the
* two source nodes. At DC the balanced pair has approximately zero voltage
* across this network, so it does not destroy source headroom.
Rdeg sp sn {{RS}}
Cdeg sp sn {{CS}}

* Equal ideal bias sinks approximate the two halves of a tail-current source.
* A transistor current mirror will be added in the later transistor-level
* completion; this keeps the pre-RL CTLE calibration numerically controlled.
Ibiasp sp 0 {{IBIAS/2}}
Ibiasn sn 0 {{IBIAS/2}}

.control
set noaskquit
set wr_singlescale
{commands}
quit
.endc

.end
"""


def output_file_for_trial(batch_dir: Path, trial: int) -> Path:
    """Return a simple, shell-free path for one candidate's AC output."""

    return batch_dir / f"trial_{trial:04d}_ac.txt"


def run_batch(
    designs: list[CTLEDesign],
    specs: TargetSpecs,
    corner: PVTCorner,
    model_file: Path,
    batch_id: int,
    ac_points_per_decade: int,
    stop_hz: float,
) -> tuple[list[Optional[tuple[np.ndarray, np.ndarray]]], str, Path]:
    """Run all candidates at one corner in one Ngspice process."""

    batch_dir = RESULTS_DIR / f"batch_{batch_id:03d}_{corner.process}_{corner.vdd:.3f}V_{corner.temperature_c:.0f}C"
    batch_dir.mkdir(parents=True, exist_ok=True)
    netlist_path = batch_dir / "batch_ctle_ac.cir"

    commands: list[str] = []
    expected_outputs: list[Path] = []

    for trial, design in enumerate(designs):
        output_path = output_file_for_trial(batch_dir, trial)
        # Prevent an old output from being mistaken for a successful result
        # when the current candidate fails to parse or converge.
        if output_path.exists():
            output_path.unlink()
        expected_outputs.append(output_path)
        # alterparam updates the global .param values; reset applies them to
        # the circuit before the next AC analysis. The assignments are
        # explicit so the generated deck is auditable by a beginner.
        commands.extend([
            f"echo CANDIDATE_{trial:04d}_DC_OPERATING_POINT",
            f"alterparam RD = {spice_number(design.rd_ohm)}",
            f"alterparam RS = {spice_number(design.rs_ohm)}",
            f"alterparam CS = {spice_number(design.cs_farad)}",
            f"alterparam IBIAS = {spice_number(design.ibias_amp)}",
            f"alterparam WUM = {pdk_geometry_um(design.w_meter)}",
            f"alterparam LUM = {pdk_geometry_um(design.l_meter)}",
            "reset",
            "op",
            "print v(outp) v(outn) v(sp) v(sn) i(VDD)",
            f"ac dec {ac_points_per_decade} 1e7 {stop_hz:.8e}",
            "let gain_db = db(v(outp)-v(outn))",
            f"wrdata {output_path.as_posix()} gain_db",
        ])

    netlist_path.write_text(
        parameterised_ac_netlist(
            specs=specs,
            corner=corner,
            model_file=model_file,
            candidate_output_commands=commands,
            ac_points_per_decade=ac_points_per_decade,
            stop_hz=stop_hz,
        ),
        encoding="utf-8",
    )

    completed = subprocess.run(
        [str(NGSPICE_EXE), "-b", str(netlist_path)],
        cwd=str(model_file.parent),
        env=prepare_ngspice_environment(),
        check=False,
        capture_output=True,
        text=True,
    )
    log_text = completed.stdout + "\n" + completed.stderr
    (batch_dir / "ngspice.log").write_text(log_text, encoding="utf-8")

    results: list[Optional[tuple[np.ndarray, np.ndarray]]] = []
    for output_path in expected_outputs:
        # Keep readable outputs even if Ngspice fails later in the batch. This
        # makes the log useful and avoids throwing away successful candidates.
        if not output_path.is_file():
            results.append(None)
            continue
        try:
            data = np.atleast_2d(np.loadtxt(output_path))
            if data.shape[1] < 2 or data.shape[0] < 3:
                results.append(None)
                continue
            results.append((data[:, 0], data[:, 1]))
        except (OSError, ValueError):
            results.append(None)

    return results, log_text, netlist_path


# ---------------------------------------------------------------------------
# 7. AC measurements and honest reward function
# ---------------------------------------------------------------------------

def measure_ac(
    frequency_hz: np.ndarray,
    gain_db: np.ndarray,
    specs: TargetSpecs,
) -> dict[str, float | bool]:
    """Measure CTLE response and flag a false peak at the sweep boundary."""

    order = np.argsort(frequency_hz)
    frequency_hz = frequency_hz[order]
    gain_db = gain_db[order]
    peak_index = int(np.argmax(gain_db))
    boundary = peak_index in (0, len(gain_db) - 1)

    return {
        "low_freq_gain_db": float(gain_db[0]),
        "peak_gain_db": float(gain_db[peak_index]),
        "peaking_db": float(gain_db[peak_index] - gain_db[0]),
        "peak_freq_hz": float(frequency_hz[peak_index]),
        "gain_at_nyquist_db": float(np.interp(specs.nyquist_hz, frequency_hz, gain_db)),
        "peak_at_sweep_boundary": boundary,
    }


def score_ac_baseline(metrics: DesignMetrics, specs: TargetSpecs) -> DesignMetrics:
    """Score AC candidates while refusing to call missing metrics a pass."""

    if not metrics.simulation_ok:
        metrics.reward = -1.0e9
        return metrics

    reward = 0.0
    hard_fail = False

    # A boundary maximum is not evidence of a CTLE peak in the required band.
    if metrics.peak_at_sweep_boundary:
        reward -= 40.0
        hard_fail = True

    if metrics.peaking_db is None:
        reward -= 40.0
        hard_fail = True
    else:
        reward -= abs(metrics.peaking_db - specs.target_peaking_db)
        if not specs.min_peaking_db <= metrics.peaking_db <= specs.max_peaking_db:
            reward -= 25.0
            hard_fail = True

    if metrics.peak_freq_hz is None:
        reward -= 40.0
        hard_fail = True
    elif not specs.min_peak_freq_hz <= metrics.peak_freq_hz <= specs.max_peak_freq_hz:
        # Log distance is appropriate because frequency is measured on a
        # logarithmic axis.
        distance = min(
            abs(math.log10(metrics.peak_freq_hz / specs.min_peak_freq_hz)),
            abs(math.log10(metrics.peak_freq_hz / specs.max_peak_freq_hz)),
        )
        reward -= 20.0 * distance
        hard_fail = True

    if metrics.gain_at_nyquist_db is not None:
        reward -= 1.0 * abs(metrics.gain_at_nyquist_db)

    if metrics.power_mw is None or metrics.power_mw > specs.max_power_mw:
        reward -= 10.0 if metrics.power_mw is None else 2.0 * (metrics.power_mw - specs.max_power_mw)
        hard_fail = True

    if metrics.area_mm2 is None or metrics.area_mm2 > specs.max_area_mm2:
        reward -= 10.0 if metrics.area_mm2 is None else 500.0 * (metrics.area_mm2 - specs.max_area_mm2)
        hard_fail = True

    # These are official requirements but not AC measurements. Penalise their
    # absence and keep pass_fail false; this prevents a misleading headline.
    missing = (
        metrics.hd3_db is None
        or metrics.input_referred_noise_vrms is None
        or metrics.eye_width_ui is None
        or metrics.eye_height_v is None
    )
    if missing:
        reward -= 25.0
        hard_fail = True

    metrics.reward = reward
    metrics.pass_fail = not hard_fail
    return metrics


def metrics_for_design(
    design: CTLEDesign,
    ac_result: Optional[tuple[np.ndarray, np.ndarray]],
    specs: TargetSpecs,
    corner: PVTCorner,
) -> DesignMetrics:
    """Combine one AC result with transparent early power/area estimates."""

    if ac_result is None:
        return DesignMetrics(simulation_ok=False, failure_reason="Ngspice produced no readable AC output")

    frequency_hz, gain_db = ac_result
    ac = measure_ac(frequency_hz, gain_db, specs)
    metrics = DesignMetrics(
        simulation_ok=True,
        low_freq_gain_db=float(ac["low_freq_gain_db"]),
        peak_gain_db=float(ac["peak_gain_db"]),
        peaking_db=float(ac["peaking_db"]),
        peak_freq_hz=float(ac["peak_freq_hz"]),
        gain_at_nyquist_db=float(ac["gain_at_nyquist_db"]),
        peak_at_sweep_boundary=bool(ac["peak_at_sweep_boundary"]),
        # First-order estimate: the ideal tail source draws IBIAS from VDD.
        # This is not a complete post-layout power signoff.
        power_mw=corner.vdd * design.ibias_amp * 1000.0,
        area_mm2=estimate_area_mm2(design),
    )
    return score_ac_baseline(metrics, specs)


def save_best_plot(
    frequency_hz: np.ndarray,
    gain_db: np.ndarray,
    specs: TargetSpecs,
) -> Optional[Path]:
    """Save a static best-response plot when Matplotlib is installed."""

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None

    plot_path = RESULTS_DIR / "best_pre_rl_response.png"
    figure, axis = plt.subplots(figsize=(9, 5.5))
    axis.semilogx(frequency_hz, gain_db, linewidth=2.0, label="CTLE AC response")
    axis.axvspan(
        specs.min_peak_freq_hz,
        specs.max_peak_freq_hz,
        color="tab:green",
        alpha=0.12,
        label="required peak-frequency band",
    )
    axis.axvline(specs.nyquist_hz, color="tab:red", linestyle="--", label="2.5 GHz Nyquist")
    axis.set_title("Best Pre-RL SKY130 CTLE Response")
    axis.set_xlabel("Frequency (Hz)")
    axis.set_ylabel("Differential gain (dB)")
    axis.grid(True, which="both", alpha=0.35)
    axis.legend()
    figure.tight_layout()
    figure.savefig(plot_path, dpi=160)
    plt.close(figure)
    return plot_path


# ---------------------------------------------------------------------------
# 8. Baseline driver and command-line interface
# ---------------------------------------------------------------------------

def csv_fieldnames() -> list[str]:
    """Return stable CSV columns for later RL-vs-baseline comparison."""

    return [
        "trial",
        *[field.name for field in fields(CTLEDesign)],
        *[field.name for field in fields(DesignMetrics)],
    ]


def run_pre_rl_baseline(
    trials: int,
    seed: int,
    points_per_decade: int,
    stop_hz: float,
    corner: PVTCorner,
    output_load_farad: float,
) -> None:
    """Run the fast batched baseline at one selected corner."""

    specs = TargetSpecs(output_load_farad=output_load_farad)
    model_file = find_sky130_model_file()
    if model_file is None:
        raise SystemExit(
            "SKY130 model not found. Set SKY130_MODEL_FILE or "
            "SKY130_PDK_ROOT/PDK_ROOT and PDK first."
        )

    designs = latin_hypercube_designs(trials, seed)
    print(f"Using Ngspice: {NGSPICE_EXE}")
    print(f"Using SKY130 model: {model_file}")
    print(f"Batching {trials} initial candidates into one Ngspice process")
    print(f"Output load assumption: {output_load_farad:.3e} F")
    print(f"AC sweep: 1e7 Hz to {stop_hz:.3e} Hz, {points_per_decade} points/decade")

    initial_outputs, initial_log, initial_netlist = run_batch(
        designs=designs,
        specs=specs,
        corner=corner,
        model_file=model_file,
        batch_id=0,
        ac_points_per_decade=points_per_decade,
        stop_hz=stop_hz,
    )

    # First measure the space-filling candidates. The best few then seed a
    # deterministic local refinement batch. This is still a baseline search,
    # but it avoids spending all simulations uniformly far from good designs.
    evaluations: list[tuple[CTLEDesign, DesignMetrics, Path]] = []
    for trial, (design, output) in enumerate(zip(designs, initial_outputs)):
        metrics = metrics_for_design(design, output, specs, corner)
        output_path = output_file_for_trial(initial_netlist.parent, trial)
        evaluations.append((design, metrics, output_path))

    promising = [
        design
        for design, metrics, _ in sorted(
            evaluations,
            key=lambda item: item[1].reward,
            reverse=True,
        )
        if metrics.simulation_ok
    ][:4]
    refined_designs = local_refinements(promising)
    refined_netlist: Optional[Path] = None
    refined_log = ""
    if refined_designs:
        print(f"Refining {len(refined_designs)} candidates around the best initial designs")
        refined_outputs, refined_log, refined_netlist = run_batch(
            designs=refined_designs,
            specs=specs,
            corner=corner,
            model_file=model_file,
            batch_id=1,
            ac_points_per_decade=points_per_decade,
            stop_hz=stop_hz,
        )
        for local_trial, (design, output) in enumerate(zip(refined_designs, refined_outputs)):
            metrics = metrics_for_design(design, output, specs, corner)
            output_path = output_file_for_trial(refined_netlist.parent, local_trial)
            evaluations.append((design, metrics, output_path))

    history_path = RESULTS_DIR / "pre_rl_history.csv"
    best: Optional[tuple[CTLEDesign, DesignMetrics, int, Path, Path]] = None

    with history_path.open("w", newline="", encoding="utf-8") as history_file:
        writer = csv.DictWriter(history_file, fieldnames=csv_fieldnames())
        writer.writeheader()

        for trial, (design, metrics, output_path) in enumerate(evaluations):
            row = {
                "trial": trial,
                **asdict(design),
                **asdict(metrics),
            }
            writer.writerow(row)

            if not metrics.simulation_ok:
                print(f"Trial {trial} failed: {metrics.failure_reason}")
                continue

            if best is None or metrics.reward > best[1].reward:
                best = (design, metrics, trial, output_path, output_path.parent / "batch_ctle_ac.cir")
                print(
                    f"New best trial={trial}, reward={metrics.reward:.2f}, "
                    f"peaking={metrics.peaking_db:.2f} dB, "
                    f"peak_freq={metrics.peak_freq_hz / 1e9:.3f} GHz, "
                    f"gain@Nyquist={metrics.gain_at_nyquist_db:.2f} dB, "
                    f"power={metrics.power_mw:.3f} mW, "
                    f"boundary_peak={metrics.peak_at_sweep_boundary}"
                )

    # Always save the generated batch deck and log so the exact experiment is
    # inspectable. Only a candidate with readable output can become "best".
    if best is None:
        print("No successful simulations. Inspect:")
        print(f"  Initial netlist: {initial_netlist}")
        print(f"  Initial log:     {initial_netlist.parent / 'ngspice.log'}")
        if refined_netlist is not None:
            print(f"  Refined netlist: {refined_netlist}")
            print(f"  Refined log:     {refined_netlist.parent / 'ngspice.log'}")
        print((initial_log + "\n" + refined_log)[-4000:])
        return

    best_design, best_metrics, best_trial, best_output, best_batch_netlist = best
    best_netlist = RESULTS_DIR / "best_pre_rl_ctle.cir"
    # The batch deck is the executable artifact. Save a small metadata file
    # alongside it rather than pretending the whole batch deck is a single
    # final schematic.
    best_netlist.write_text(best_batch_netlist.read_text(encoding="utf-8"), encoding="utf-8")
    shutil.copyfile(best_output, RESULTS_DIR / "best_pre_rl_ac.txt")
    best_data = np.atleast_2d(np.loadtxt(best_output))
    best_plot = save_best_plot(best_data[:, 0], best_data[:, 1], specs)
    (RESULTS_DIR / "best_pre_rl_summary.txt").write_text(
        f"best_trial={best_trial}\n"
        f"design={best_design}\n"
        f"metrics={best_metrics}\n"
        f"best_ac_output={best_output}\n"
        f"best_ac_copy={RESULTS_DIR / 'best_pre_rl_ac.txt'}\n"
        f"best_plot={best_plot}\n"
        f"official_metrics_not_yet_measured=HD3,input_noise,eye,PVT,layout_area\n",
        encoding="utf-8",
    )

    print("\nBest pre-RL AC baseline")
    print(best_design)
    print(best_metrics)
    print(f"History: {history_path}")
    print(f"Best batch netlist: {best_batch_netlist}")
    print(f"Best AC data: {RESULTS_DIR / 'best_pre_rl_ac.txt'}")
    print(f"Best plot: {best_plot or 'not created; install matplotlib in the venv'}")
    print(f"Best summary: {RESULTS_DIR / 'best_pre_rl_summary.txt'}")


def parse_args() -> argparse.Namespace:
    """Parse command-line controls without hiding experiment assumptions."""

    parser = argparse.ArgumentParser(description="Run the batched SKY130 CTLE baseline")
    parser.add_argument("--trials", type=int, default=24)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--points-per-decade", type=int, default=25)
    parser.add_argument("--stop-hz", type=float, default=5.0e9)
    parser.add_argument("--process", default="tt", choices=("tt", "ss", "ff", "sf", "fs"))
    parser.add_argument("--vdd", type=float, default=1.2)
    parser.add_argument("--temperature-c", type=float, default=27.0)
    parser.add_argument(
        "--output-load-f",
        type=float,
        default=250e-15,
        help="receiver/interconnect load assumption in farads",
    )
    return parser.parse_args()


def main() -> None:
    """Program entry point."""

    args = parse_args()
    run_pre_rl_baseline(
        trials=args.trials,
        seed=args.seed,
        points_per_decade=args.points_per_decade,
        stop_hz=args.stop_hz,
        corner=PVTCorner(args.process, args.vdd, args.temperature_c),
        output_load_farad=args.output_load_f,
    )


if __name__ == "__main__":
    main()
