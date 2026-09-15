"""SPICE-backed CTLE/DFE evaluation used by the RL optimizer.

The evaluator is conservative: it uses the configured SKY130 Ngspice library,
measures metrics from simulator output, and never marks an unmeasured metric as
passed.  Reduced PVT is screening; the 45-corner set is final sign-off.
"""
from __future__ import annotations

import concurrent.futures
import math
import os
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

NGSPICE_EXE = os.environ.get("NGSPICE_EXE") or shutil.which("ngspice") or shutil.which("ngspice_con")
PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class TargetSpecs:
    data_rate_bps: float = 5.0e9
    ui_seconds: float = 200e-12
    nyquist_hz: float = 2.5e9
    min_peaking_db: float = 3.0
    target_peaking_db: float = 6.0
    max_peaking_db: float = 12.0
    min_peak_freq_hz: float = 1.25e9
    max_peak_freq_hz: float = 2.5e9
    target_gain_at_nyquist_db: float = 0.0
    max_power_mw: float = 15.0
    max_area_mm2: float = 0.05
    max_hd3_db: float = -30.0
    max_input_noise_vrms: float = 1.5e-3
    min_eye_width_ui: float = 0.4
    min_eye_height_v: float = 0.100
    nominal_vdd: float = 1.20
    output_load_farad: float = 250e-15

    @classmethod
    def from_mapping(cls, values: Dict[str, Any]) -> "TargetSpecs":
        """Create targets from JSON while rejecting unknown specification keys."""
        allowed = {field.name for field in fields(cls)}
        unknown = sorted(set(values) - allowed)
        if unknown:
            raise ValueError(f"Unknown target specification keys: {', '.join(unknown)}")
        return cls(**{key: values[key] for key in values})


@dataclass(frozen=True)
class PVTCorner:
    process: str
    vdd: float
    temperature_c: float


@dataclass(frozen=True)
class CTLEDesign:
    rd_ohm: float
    rs_ohm: float
    cs_farad: float
    ibias_amp: float
    w_meter: float
    l_meter: float
    dfe_tap: float


@dataclass
class DesignMetrics:
    simulation_ok: bool = False
    failure_reason: str = ""
    full_metrics: bool = False
    low_freq_gain_db: Optional[float] = None
    peak_gain_db: Optional[float] = None
    peaking_db: Optional[float] = None
    peak_freq_hz: Optional[float] = None
    gain_at_nyquist_db: Optional[float] = None
    peak_at_sweep_boundary: bool = False
    hd3_db: Optional[float] = None
    input_referred_noise_vrms: Optional[float] = None
    raw_eye_height_mv: Optional[float] = None
    raw_eye_width_ui: Optional[float] = None
    equalized_eye_height_mv: Optional[float] = None
    equalized_eye_width_ui: Optional[float] = None
    dfe_tap_used: Optional[float] = None
    vds_margin_v: Optional[float] = None
    power_mw: Optional[float] = None
    area_mm2: Optional[float] = None
    area_validated: bool = False
    area_basis: str = "pre_layout_proxy"
    physical_signoff: bool = False
    reward: float = -1.0e9
    pass_fail: bool = False


def get_pvt_corners_45(specs: TargetSpecs) -> List[PVTCorner]:
    return [PVTCorner(p, v, t) for p in ("tt", "ss", "ff", "sf", "fs")
            for v in (0.95 * specs.nominal_vdd, specs.nominal_vdd, 1.05 * specs.nominal_vdd)
            for t in (0.0, 27.0, 125.0)]


def get_pvt_corners_screen(specs: TargetSpecs) -> List[PVTCorner]:
    """Nominal plus low-VDD/hot and high-VDD/cold for each process label."""
    result = [PVTCorner("tt", specs.nominal_vdd, 27.0)]
    for process in ("tt", "ss", "ff", "sf", "fs"):
        result.extend([PVTCorner(process, 0.95 * specs.nominal_vdd, 125.0),
                       PVTCorner(process, 1.05 * specs.nominal_vdd, 0.0)])
    return result


def get_critical_corners_4(specs: TargetSpecs) -> List[PVTCorner]:
    return [PVTCorner("tt", specs.nominal_vdd, 27.0),
            PVTCorner("ss", 0.95 * specs.nominal_vdd, 125.0),
            PVTCorner("ff", 1.05 * specs.nominal_vdd, 0.0),
            PVTCorner("sf", 0.95 * specs.nominal_vdd, 125.0)]


def find_sky130_model_file() -> Optional[Path]:
    """Find the configured PDK library; simplified fallback is opt-in."""
    for var in ("SKY130_MODEL_FILE", "SKY130_PDK_ROOT", "PDK_ROOT"):
        value = os.environ.get(var)
        if not value:
            continue
        root = Path(value)
        candidates = [root] if root.is_file() else [
            root / "libs.tech" / "ngspice" / "sky130.lib.spice",
            root / "sky130A" / "libs.tech" / "ngspice" / "sky130.lib.spice",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
    if os.environ.get("ALLOW_SIMPLIFIED_MODEL") == "1":
        candidate = PROJECT_ROOT / "models" / "sky130" / "sky130.lib.spice"
        if candidate.is_file():
            return candidate
    return None


def model_is_official(path: Optional[Path]) -> bool:
    if path is None:
        return False
    text = str(path).replace("\\", "/")
    return "/libs.tech/ngspice/sky130.lib.spice" in text and "models/sky130" not in text


def require_simulator_and_pdk() -> Path:
    if not NGSPICE_EXE:
        raise RuntimeError("Ngspice was not found. Set NGSPICE_EXE or add it to PATH.")
    model = find_sky130_model_file()
    if model is None:
        raise RuntimeError("Official SKY130 PDK not found. Set SKY130_MODEL_FILE.")
    if not model_is_official(model) and os.environ.get("ALLOW_SIMPLIFIED_MODEL") != "1":
        raise RuntimeError("Only the official SKY130 PDK is accepted by default; fallback requires ALLOW_SIMPLIFIED_MODEL=1.")
    return model


def estimate_area_mm2(design: CTLEDesign) -> float:
    """Conservative pre-layout estimate, not a placed-and-routed area result."""
    mos = 2.0 * design.w_meter * design.l_meter * 1e6
    resistor = (2.0 * design.rd_ohm + 2.0 * design.rs_ohm) * 1e-8
    capacitor = (design.cs_farad / 1e-15) * 1.8e-7
    return float(mos + resistor + capacitor)


def _prbs7(num_bits: int) -> np.ndarray:
    state = 0x7F
    bits: List[int] = []
    for _ in range(num_bits):
        new_bit = ((state >> 6) ^ (state >> 5)) & 1
        state = ((state << 1) | new_bit) & 0x7F
        bits.append(int(new_bit))
    return np.asarray(bits, dtype=int)


def generate_prbs7_pwl(ui_s: float = 200e-12, num_bits: int = 127,
                       v_swing: float = 0.8, vcm: float = 0.6) -> Tuple[str, str, np.ndarray]:
    """Generate absolute PWL voltages; common-mode is included explicitly."""
    bits = _prbs7(num_bits)
    tr = 25e-12
    p, n = [f"0 {vcm:.6f}"], [f"0 {vcm:.6f}"]
    previous_p = previous_n = vcm
    for i, bit in enumerate(bits):
        diff = v_swing / 2.0 if bit else -v_swing / 2.0
        vp, vn = vcm + diff, vcm - diff
        start, edge, end = i * ui_s, i * ui_s + tr, (i + 1) * ui_s
        # The previous bit already contributes the value at ``start``.  Do
        # not repeat identical-time PWL points: Ngspice can reject those
        # during transient convergence.
        p.extend([f"{edge:.6e} {vp:.6f}", f"{end:.6e} {vp:.6f}"])
        n.extend([f"{edge:.6e} {vn:.6f}", f"{end:.6e} {vn:.6f}"])
        previous_p, previous_n = vp, vn
    return " ".join(p), " ".join(n), bits


def _source_lines(corner: PVTCorner, pwl_p: str, pwl_n: str, source_mode: str) -> str:
    vcm = 0.55 * corner.vdd
    if source_mode == "prbs":
        return f"Vraw_p in_raw_p 0 PWL({pwl_p})\nVraw_n in_raw_n 0 PWL({pwl_n})"
    if source_mode == "hd3":
        # 50 mV peak on each side = 100 mV peak differential input.
        return (f"Vraw_p in_raw_p 0 SIN({vcm:.6f} 0.050 100Meg)\n"
                f"Vraw_n in_raw_n 0 SIN({vcm:.6f} -0.050 100Meg)")
    return f"Vraw_p in_raw_p 0 DC {vcm:.6f} AC 0.5\nVraw_n in_raw_n 0 DC {vcm:.6f} AC -0.5"


def build_simulation_netlist(
    design: CTLEDesign, specs: TargetSpecs, corner: PVTCorner,
    sim_type: str = "ac", ac_file: str = "ac_out.txt",
    tran_file: str = "tran_out.txt", hd3_file: str = "hd3_out.txt",
    noise_file: str = "noise_out.txt", pwl_p: str = "", pwl_n: str = "",
    sim_time_s: float = 25.4e-9,
) -> str:
    model = require_simulator_and_pdk()
    model_include = f'.lib "{model.as_posix()}" {corner.process}'
    device = (f"XM1 outp inp_eq srcp 0 sky130_fd_pr__nfet_01v8 w={design.w_meter * 1e6:.8g} l={design.l_meter * 1e6:.8g} nf=1\n"
              f"XM2 outn inn_eq srcn 0 sky130_fd_pr__nfet_01v8 w={design.w_meter * 1e6:.8g} l={design.l_meter * 1e6:.8g} nf=1")
    channel = """Rchp1 in_raw_p chp 25
Rchp2 chp inp_eq 25
Cchp chp 0 250f
Rchn1 in_raw_n chn 25
Rchn2 chn inn_eq 25
Cchn chn 0 250f"""
    controls = [
        "set noaskquit",
        "set wr_singlescale",
        # Required/beneficial when loading the SKY130 Ngspice libraries.
        "set ngbehavior=hsa",
        "set skywaterpdk",
        # Keep parallelism configurable.  One Ngspice thread per process is
        # the safe default because PVT itself uses several processes; users
        # running one simulation can opt into more with NGSPICE_THREADS.
        f"set num_threads={os.environ.get('NGSPICE_THREADS', '1')}",
        "option sparse" if sim_type == "noise" else "option klu",
    ]
    if sim_type in ("ac", "both"):
        controls += ["ac dec 25 1e7 6e9",
                     "let gain_db = 20*log10(mag(v(outp)-v(outn))/mag(v(inp_eq)-v(inn_eq)))",
                     f"wrdata {ac_file} frequency gain_db"]
    if sim_type in ("tran", "both"):
        controls += [f"tran 2p {sim_time_s:.8e} 0 2p",
                     "let vdiff = v(outp)-v(outn)", "let vraw = v(inp_eq)-v(inn_eq)",
                     f"wrdata {tran_file} time vdiff vraw"]
    if sim_type == "hd3":
        controls += ["tran 0.2n 400n 0 0.2n", "let vhd = v(outp)-v(outn)",
                     f"wrdata {hd3_file} time vhd"]
    if sim_type == "noise":
        controls += ["noise v(outp,outn) Vraw_p dec 12 10Meg 5Gig",
                     "setplot noise1",
                     f"wrdata {noise_file} frequency inoise_spectrum"]
    controls.append("quit")
    source_mode = "prbs" if sim_type in ("tran", "both") else ("hd3" if sim_type == "hd3" else "ac")
    sources = _source_lines(corner, pwl_p, pwl_n, source_mode)
    return f"""* Nebula PCIe Gen2 one-stage differential CTLE + behavioral 1-tap DFE
.temp {corner.temperature_c:.3f}
.options numdgt=7 reltol=1e-3 abstol=1e-12
{model_include}
{device}
Vdd vdd 0 DC {corner.vdd:.6f}
{sources}
{channel}
RDp vdd outp {design.rd_ohm:.8g}
RDn vdd outn {design.rd_ohm:.8g}
Cloadp outp 0 {specs.output_load_farad:.8g}
Cloadn outn 0 {specs.output_load_farad:.8g}
Rdegp srcp tail {design.rs_ohm:.8g}
Rdegn srcn tail {design.rs_ohm:.8g}
Cdegp srcp tail {design.cs_farad:.8g}
Cdegn srcn tail {design.cs_farad:.8g}
Ibias tail 0 DC {design.ibias_amp:.8g}
.control
{os.linesep.join(controls)}
.endc
.end
"""


def _load_wrdata(path: Path) -> np.ndarray:
    data = np.atleast_2d(np.loadtxt(path, comments="*"))
    if data.shape[1] < 2:
        raise ValueError(f"Expected at least two columns in {path}")
    return data[np.all(np.isfinite(data[:, :2]), axis=1), :]


def _wrdata_scale_vectors(data: np.ndarray, ac: bool = False) -> Tuple[np.ndarray, List[np.ndarray]]:
    """Decode Ngspice wrdata output, including AC real/imaginary pairs."""
    scale = data[:, 0]
    if data.shape[1] >= 3 and np.allclose(data[:, 0], data[:, 1], rtol=1e-7, atol=1e-15):
        payload = data[:, 2:]
        if ac and payload.shape[1] >= 2:
            vectors: List[np.ndarray] = []
            for col in range(0, payload.shape[1], 2):
                real = payload[:, col]
                if col + 1 >= payload.shape[1]:
                    vectors.append(real)
                    continue
                imag = payload[:, col + 1]
                # Older Ngspice builds may place a real dB expression in the
                # imaginary slot.  Detect that representation explicitly.
                if np.max(np.abs(real)) < 1e-12 and np.max(np.abs(imag)) > 1e-12:
                    vectors.append(imag)
                else:
                    vectors.append(real)
            return scale, vectors
        return scale, [payload[:, col] for col in range(payload.shape[1])]
    return scale, [data[:, col] for col in range(1, data.shape[1])]


def _run(deck: str, work_dir: Path, filename: str) -> Tuple[bool, str]:
    work_dir.mkdir(parents=True, exist_ok=True)
    cir = work_dir / filename
    cir.write_text(deck, encoding="utf-8")
    if not NGSPICE_EXE:
        return False, "Ngspice executable not found"
    try:
        result = subprocess.run([str(NGSPICE_EXE), "-b", str(cir)], cwd=work_dir,
                                capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return False, "Ngspice timed out after 180 seconds"
    (work_dir / "ngspice.log").write_text(
        (result.stdout or "") + (("\n" + result.stderr) if result.stderr else ""),
        encoding="utf-8",
    )
    if result.returncode != 0:
        return False, (result.stderr or result.stdout)[-1000:]
    return True, ""


def _eye_metrics(time_s: np.ndarray, voltage: np.ndarray, bits: np.ndarray,
                 ui_s: float, dfe_tap: float, discard_bits: int = 15) -> Tuple[float, float, float, np.ndarray, np.ndarray]:
    """Measure vertical opening and contiguous horizontal opening from samples."""
    if len(time_s) < 100 or len(voltage) != len(time_s):
        return 0.0, 0.0, 0.0, np.array([]), np.array([])
    n = 64
    dt = ui_s / n
    start = time_s[0] + discard_bits * ui_s
    uniform_t = np.arange(start, time_s[-1], dt)
    if len(uniform_t) < 10:
        return 0.0, 0.0, 0.0, np.array([]), np.array([])
    uniform_v = np.interp(uniform_t, time_s, voltage)
    bit_index = np.floor((uniform_t - time_s[0]) / ui_s).astype(int)
    valid = (bit_index >= discard_bits) & (bit_index < len(bits))
    phase = ((uniform_t - time_s[0]) % ui_s) / ui_s
    ideal_sign = np.where(bits[np.clip(bit_index, 0, len(bits) - 1)] > 0, 1.0, -1.0)
    centre_idx = np.where(valid & (np.abs(phase - 0.5) < 0.02))[0]
    if len(centre_idx) < 10:
        return 0.0, 0.0, dfe_tap, phase * ui_s, uniform_v
    # A common-source differential stage may invert the differential signal.
    # Infer polarity from the simulated centre samples so the eye metric does
    # not report a false zero merely because logical high maps to negative V.
    polarity = 1.0 if float(np.sum(uniform_v[centre_idx] * ideal_sign[centre_idx])) >= 0.0 else -1.0
    ideal_sign = ideal_sign * polarity
    # Decision-directed feedback: derive one decision per UI from the
    # simulated waveform.  The transmitted PRBS is used only to label the
    # measured eye, never to provide the DFE feedback itself.
    feedback_by_bit = np.zeros(len(bits), dtype=float)
    feedback_valid = np.zeros(len(bits), dtype=bool)
    for bit in range(discard_bits, len(bits)):
        bit_samples = np.where(valid & (bit_index == bit) & (np.abs(phase - 0.5) < 0.02))[0]
        if len(bit_samples):
            feedback_by_bit[bit] = 1.0 if np.median(uniform_v[bit_samples]) >= 0.0 else -1.0
            feedback_valid[bit] = True

    previous_feedback = np.zeros(len(uniform_t), dtype=float)
    previous_bit = bit_index - 1
    usable_previous = (previous_bit >= discard_bits) & (previous_bit < len(bits))
    previous_feedback[usable_previous] = feedback_by_bit[previous_bit[usable_previous]]
    previous_feedback[~feedback_valid[np.clip(previous_bit, 0, len(bits) - 1)]] = 0.0
    corrected_v = uniform_v - dfe_tap * previous_feedback
    centre = corrected_v[centre_idx]
    high, low = centre[ideal_sign[centre_idx] > 0], centre[ideal_sign[centre_idx] < 0]
    if len(high) < 5 or len(low) < 5:
        # Return the waveform that was actually evaluated.  This matters for
        # the report plot: a nonzero DFE tap must not be labelled "equalized"
        # while displaying the uncorrected waveform.
        return 0.0, 0.0, dfe_tap, phase * ui_s, corrected_v
    height_mv = max(0.0, float(np.percentile(high, 5) - np.percentile(low, 95)) * 1000.0)
    separations = np.full(n, np.nan)
    for i, ph in enumerate(np.linspace(0.0, 1.0, n, endpoint=False)):
        near = valid & (np.abs(((phase - ph + 0.5) % 1.0) - 0.5) < 0.5 / n)
        idx = np.where(near)[0]
        if len(idx) < 10:
            continue
        vals = corrected_v[idx]
        pos, neg = vals[ideal_sign[idx] > 0], vals[ideal_sign[idx] < 0]
        if len(pos) >= 3 and len(neg) >= 3:
            separations[i] = np.percentile(pos, 5) - np.percentile(neg, 95)
    open_mask = np.isfinite(separations) & (separations > 0.0)
    c = n // 2
    width = 0
    if open_mask[c]:
        left = right = c
        while open_mask[(left - 1) % n] and right - left < n:
            left -= 1
        while open_mask[(right + 1) % n] and right - left < n:
            right += 1
        width = min(n, right - left + 1)
    folded = (uniform_t - uniform_t[0]) % (2.0 * ui_s)
    # The metric and the plotted waveform must describe the same receiver
    # state.  Return the DFE-corrected samples when dfe_tap != 0.
    return height_mv, float(width / n), dfe_tap, folded, corrected_v


def _select_dfe_tap(time_s: np.ndarray, voltage: np.ndarray, bits: np.ndarray,
                    specs: TargetSpecs) -> Tuple[float, float, float]:
    """Choose a one-tap behavioral DFE coefficient from one transient run.

    The DFE is a post-processing receiver model, so changing its coefficient
    does not require another circuit simulation.  This small deterministic
    sweep is deliberately kept outside PPO's AC-only reward: AC contains no
    ISI information from which PPO could learn a DFE tap.  The selected tap is
    reported as ``dfe_tap_used`` and is part of the full-validation evidence.
    """
    best = (0.0, 0.0, 0.0)
    best_key = (-float("inf"), -float("inf"), -float("inf"))
    for tap in np.linspace(0.0, 0.25, 26):
        height_mv, width_ui, _, _, _ = _eye_metrics(
            time_s, voltage, bits, specs.ui_seconds, float(tap)
        )
        # Maximize the weaker normalized eye margin first, then prefer height
        # and width. This is aligned with the two hard eye constraints.
        height_margin = height_mv / max(specs.min_eye_height_v * 1000.0, 1e-12)
        width_margin = width_ui / max(specs.min_eye_width_ui, 1e-12)
        key = (min(height_margin, width_margin), height_margin, width_margin)
        if key > best_key:
            best_key = key
            best = (height_mv, width_ui, float(tap))
    return best


def _hd3_db(time_s: np.ndarray, voltage: np.ndarray) -> Optional[float]:
    keep = time_s >= time_s[0] + 100e-9
    t, v = time_s[keep], voltage[keep]
    if len(v) < 1000:
        return None
    spec = np.abs(np.fft.rfft((v - np.mean(v)) * np.hanning(len(v))))
    freq = np.fft.rfftfreq(len(v), t[1] - t[0])
    def amp(target: float) -> float:
        band = np.abs(freq - target) <= max(2e6, target * 0.01)
        return float(np.max(spec[band])) if np.any(band) else 0.0
    a1, a3 = amp(100e6), amp(300e6)
    return float(20.0 * math.log10(max(a3, 1e-30) / max(a1, 1e-30))) if a1 > 0 else None


def _integrated_noise(path: Path) -> Optional[float]:
    data = _load_wrdata(path)
    freq, vectors = _wrdata_scale_vectors(data)
    if not vectors:
        return None
    density = np.abs(vectors[0])
    order = np.argsort(freq)
    freq, density = freq[order], density[order]
    # Prefer the maintained API, but retain compatibility with NumPy 1.x for
    # teammates whose environment has not moved to NumPy 2.x yet.
    integrate = getattr(np, "trapezoid", None) or getattr(np, "trapz")
    return float(math.sqrt(max(0.0, integrate(density ** 2, freq)))) if len(freq) > 1 else None


def _score(m: DesignMetrics, specs: TargetSpecs) -> DesignMetrics:
    if not m.simulation_ok:
        m.reward = -1e9; m.pass_fail = False; return m
    reward = 0.0
    if m.peaking_db is not None:
        reward -= 2.0 * abs(m.peaking_db - specs.target_peaking_db)
        if not specs.min_peaking_db <= m.peaking_db <= specs.max_peaking_db: reward -= 30.0
    if m.peak_freq_hz is not None:
        if m.peak_at_sweep_boundary:
            # A boundary maximum does not establish where the real peak is;
            # penalize it during search so RL does not prefer an under-swept
            # response that only looks good at the measurement edge.
            reward -= 25.0
        if not specs.min_peak_freq_hz <= m.peak_freq_hz <= specs.max_peak_freq_hz:
            reward -= 30.0
    if m.gain_at_nyquist_db is not None: reward -= abs(m.gain_at_nyquist_db - specs.target_gain_at_nyquist_db)
    if m.power_mw is not None and m.power_mw > specs.max_power_mw: reward -= 10.0 * (m.power_mw - specs.max_power_mw)
    if m.area_mm2 is not None and m.area_mm2 > specs.max_area_mm2: reward -= 1000.0 * (m.area_mm2 - specs.max_area_mm2)
    if m.full_metrics:
        if m.hd3_db is None or m.hd3_db >= specs.max_hd3_db: reward -= 30.0
        if m.input_referred_noise_vrms is None or m.input_referred_noise_vrms > specs.max_input_noise_vrms: reward -= 30.0
        if m.equalized_eye_width_ui is None or m.equalized_eye_width_ui < specs.min_eye_width_ui: reward -= 50.0
        if m.equalized_eye_height_mv is None or m.equalized_eye_height_mv < specs.min_eye_height_v * 1000: reward -= 50.0
    required = [m.peaking_db, m.peak_freq_hz, m.power_mw, m.area_mm2]
    if m.full_metrics: required += [m.hd3_db, m.input_referred_noise_vrms, m.equalized_eye_width_ui, m.equalized_eye_height_mv]
    # AC-only observations are useful for RL shaping, but are never a final
    # pass because the remaining required testbenches were not run.
    m.pass_fail = bool(m.full_metrics and all(value is not None for value in required))
    m.pass_fail &= m.peaking_db is not None and specs.min_peaking_db <= m.peaking_db <= specs.max_peaking_db
    m.pass_fail &= m.peak_freq_hz is not None and specs.min_peak_freq_hz <= m.peak_freq_hz <= specs.max_peak_freq_hz
    m.pass_fail &= not m.peak_at_sweep_boundary
    m.pass_fail &= m.power_mw is not None and m.power_mw < specs.max_power_mw
    m.pass_fail &= m.area_mm2 is not None and m.area_mm2 < specs.max_area_mm2
    if m.full_metrics:
        m.pass_fail &= m.hd3_db is not None and m.hd3_db < specs.max_hd3_db
        m.pass_fail &= m.input_referred_noise_vrms is not None and m.input_referred_noise_vrms < specs.max_input_noise_vrms
        m.pass_fail &= m.equalized_eye_width_ui is not None and m.equalized_eye_width_ui > specs.min_eye_width_ui
        m.pass_fail &= m.equalized_eye_height_mv is not None and m.equalized_eye_height_mv > specs.min_eye_height_v * 1000
    if m.pass_fail: reward += 100.0
    m.reward = float(reward)
    return m


def evaluate_single_corner(design: CTLEDesign, specs: TargetSpecs, corner: PVTCorner,
                           work_dir: Path, trial_id: int = 0, full_metrics: bool = False) -> DesignMetrics:
    """AC-only evaluation for RL, or AC plus transient/HD3/noise validation."""
    work_dir.mkdir(parents=True, exist_ok=True)
    m = DesignMetrics(full_metrics=full_metrics, area_mm2=estimate_area_mm2(design))
    require_simulator_and_pdk()
    # Never parse an output left by an earlier run.  A stale file can make a
    # failed simulator invocation look successful and corrupt the RL reward.
    for output in (work_dir / f"ac_{trial_id}.txt",
                   work_dir / f"tran_{trial_id}.txt",
                   work_dir / f"hd3_{trial_id}.txt",
                   work_dir / f"noise_{trial_id}.txt"):
        output.unlink(missing_ok=True)
    vcm = 0.55 * corner.vdd
    pwl_p, pwl_n, bits = generate_prbs7_pwl(specs.ui_seconds, 127, 0.8, vcm)
    ac_path = work_dir / f"ac_{trial_id}.txt"
    ok, err = _run(build_simulation_netlist(design, specs, corner, "ac", ac_file=ac_path.as_posix()), work_dir, f"ac_{trial_id}.cir")
    if not ok or not ac_path.exists():
        m.failure_reason = err or "AC output missing"; return _score(m, specs)
    try:
        ac = _load_wrdata(ac_path); freq, vectors = _wrdata_scale_vectors(ac, ac=True)
        gain = vectors[0]; peak = int(np.argmax(gain))
        m.low_freq_gain_db = float(gain[0]); m.peak_gain_db = float(gain[peak]); m.peaking_db = float(gain[peak] - gain[0])
        m.peak_freq_hz = float(freq[peak]); m.gain_at_nyquist_db = float(np.interp(specs.nyquist_hz, freq, gain))
        m.peak_at_sweep_boundary = peak in (0, len(gain) - 1)
        m.power_mw = corner.vdd * design.ibias_amp * 1000.0
        m.vds_margin_v = corner.vdd - 0.5 * design.ibias_amp * design.rd_ohm - 0.40
        m.simulation_ok = True
        if full_metrics:
            tr_path = work_dir / f"tran_{trial_id}.txt"
            ok, err = _run(build_simulation_netlist(design, specs, corner, "tran", tran_file=tr_path.as_posix(), pwl_p=pwl_p, pwl_n=pwl_n), work_dir, f"tran_{trial_id}.cir")
            if not ok or not tr_path.exists(): raise RuntimeError(err or "Transient output missing")
            tr = _load_wrdata(tr_path); t_tr, tr_vectors = _wrdata_scale_vectors(tr)
            vdiff = tr_vectors[0]
            m.raw_eye_height_mv, m.raw_eye_width_ui, _, _, _ = _eye_metrics(t_tr, vdiff, bits, specs.ui_seconds, 0.0)
            (m.equalized_eye_height_mv,
             m.equalized_eye_width_ui,
             m.dfe_tap_used) = _select_dfe_tap(t_tr, vdiff, bits, specs)
            hd_path = work_dir / f"hd3_{trial_id}.txt"
            ok, err = _run(build_simulation_netlist(design, specs, corner, "hd3", hd3_file=hd_path.as_posix()), work_dir, f"hd3_{trial_id}.cir")
            if not ok or not hd_path.exists(): raise RuntimeError(err or "HD3 output missing")
            hd = _load_wrdata(hd_path); t_hd, hd_vectors = _wrdata_scale_vectors(hd)
            m.hd3_db = _hd3_db(t_hd, hd_vectors[0])
            noise_path = work_dir / f"noise_{trial_id}.txt"
            ok, err = _run(build_simulation_netlist(design, specs, corner, "noise", noise_file=noise_path.as_posix()), work_dir, f"noise_{trial_id}.cir")
            if not ok or not noise_path.exists(): raise RuntimeError(err or "Noise output missing")
            m.input_referred_noise_vrms = _integrated_noise(noise_path)
            # No layout extractor is invoked here, so area_validated stays False.
    except Exception as exc:
        m.simulation_ok = False; m.failure_reason = str(exc)
    return _score(m, specs)


def evaluate_parallel_pvt(design: CTLEDesign, specs: TargetSpecs, corners: List[PVTCorner],
                          work_dir: Path, max_workers: Optional[int] = None,
                          full_metrics: bool = True,
                          progress_label: str = "PVT") -> Tuple[List[DesignMetrics], float]:
    start = time.time()
    workers = max_workers or min(len(corners), os.cpu_count() or 2)
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(evaluate_single_corner, design, specs, corner,
                        work_dir / f"c_{i:02d}", i, full_metrics): i
            for i, corner in enumerate(corners)
        }
        results: List[Optional[DesignMetrics]] = [None] * len(corners)
        for completed, future in enumerate(concurrent.futures.as_completed(futures), start=1):
            index = futures[future]
            results[index] = future.result()
            metric = results[index]
            assert metric is not None
            print(f"[{progress_label}] {completed}/{len(corners)} {corners[index].process} "
                  f"{corners[index].vdd:.3f} V {corners[index].temperature_c:.0f} C: "
                  f"pass={metric.pass_fail} reward={metric.reward:.2f}", flush=True)
        ordered = [metric for metric in results if metric is not None]
    return ordered, time.time() - start


def metrics_json(metrics: DesignMetrics) -> Dict[str, Any]:
    return asdict(metrics)
