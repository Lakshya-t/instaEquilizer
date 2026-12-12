"""Fail-closed harmonic and differential noise measurements for protocol v1."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .spice import EvidenceError

SETTLING_PERIODS = 16
WINDOW_PERIODS = 8
SAMPLES_PER_PERIOD = 48
HARMONICS = 9
MAX_CONDITION = 10.0
MAX_HD3_DELTA_DB = 0.5
MAX_FUNDAMENTAL_DELTA = 0.005
MAX_RELATIVE_RESIDUAL = 0.01
MIN_RESOLVED_RATIO = 1e-7
RESIDUAL_MARGIN = 10.0
NOISE_CALIBRATION_TOLERANCE = 0.005
PSD_UNITS = "V^2/Hz"


def _vector(values: ArrayLike, name: str) -> NDArray[np.float64]:
    try:
        array = np.asarray(values)
    except (TypeError, ValueError, OverflowError) as error:
        raise EvidenceError(f"{name} is not a numeric vector") from error
    if array.dtype.kind not in "iuf":
        raise EvidenceError(f"{name} must contain real numbers")
    array = array.astype(float, copy=False)
    if array.ndim != 1 or not len(array) or not np.isfinite(array).all():
        raise EvidenceError(f"{name} requires a nonempty finite vector")
    return array


def _scale(values: ArrayLike, name: str) -> NDArray[np.float64]:
    scale = _vector(values, name)
    if len(scale) < 2 or scale[0] < 0 or not (scale[1:] > scale[:-1]).all():
        raise EvidenceError(f"{name} must be nonnegative and strictly increasing")
    return scale


@dataclass(frozen=True)
class _Fit:
    dc_v: float
    amplitudes_v: NDArray[np.float64]
    residual_v_rms: float
    beyond_fundamental_v_rms: float
    points: int

    @property
    def fundamental_v(self) -> float:
        return float(self.amplitudes_v[0])

    @property
    def third_v(self) -> float:
        return float(self.amplitudes_v[2])

    def hd3_dbc(self) -> float:
        if self.fundamental_v <= 0:
            raise EvidenceError("fundamental is absent")
        if self.residual_v_rms > MAX_RELATIVE_RESIDUAL * self.fundamental_v:
            raise EvidenceError("harmonic fit residual exceeds 1% of fundamental")
        threshold = max(MIN_RESOLVED_RATIO * self.fundamental_v, RESIDUAL_MARGIN * self.residual_v_rms)
        if self.third_v <= threshold:
            raise EvidenceError("third harmonic is unresolved above fit floor")
        return 20 * (math.log10(self.third_v) - math.log10(self.fundamental_v))


def _fit(times_s: NDArray[np.float64], signal_v: NDArray[np.float64],
         frequency_hz: float, first_period: int) -> _Fit:
    start = first_period / frequency_hz
    stop = (first_period + WINDOW_PERIODS) / frequency_hz
    left = int(np.searchsorted(times_s, start))
    right = int(np.searchsorted(times_s, stop, side="right"))
    time_window = times_s[left:right]
    if len(time_window) < SAMPLES_PER_PERIOD * WINDOW_PERIODS:
        raise EvidenceError("insufficient samples in harmonic fit window")
    gaps = np.diff(time_window, prepend=start, append=stop)
    if gaps.max() * frequency_hz > (1 + 1e-8) / SAMPLES_PER_PERIOD:
        raise EvidenceError("sampling gap exceeds harmonic fit resolution")
    waveform = signal_v[left:right]
    phase = 2 * math.pi * (time_window - start) * frequency_hz
    angles = phase[:, None] * np.arange(1, HARMONICS + 1)
    design = np.column_stack((np.ones(len(phase)), np.cos(angles), np.sin(angles)))
    try:
        coefficients, _, rank, singular = np.linalg.lstsq(design, waveform, rcond=None)
    except np.linalg.LinAlgError as error:
        raise EvidenceError("harmonic fit did not converge") from error
    if rank != design.shape[1] or singular[0] >= MAX_CONDITION * singular[-1]:
        raise EvidenceError("harmonic fit is rank deficient or ill conditioned")
    amplitudes = np.hypot(coefficients[1:HARMONICS + 1], coefficients[HARMONICS + 1:])
    residual = float(np.linalg.norm(waveform - design @ coefficients) / math.sqrt(len(phase)))
    fundamental = (
        coefficients[0] + coefficients[1] * design[:, 1]
        + coefficients[HARMONICS + 1] * design[:, HARMONICS + 1]
    )
    beyond_fundamental = float(np.linalg.norm(waveform - fundamental) / math.sqrt(len(phase)))
    if not np.isfinite(amplitudes).all() or not all(
        map(math.isfinite, (residual, beyond_fundamental, coefficients[0]))
    ):
        raise EvidenceError("nonfinite harmonic fit result")
    return _Fit(float(coefficients[0]), amplitudes, residual, beyond_fundamental, len(phase))


def measure_hd3(
    times_s: ArrayLike, voltage_v: ArrayLike, frequency_hz: float, *,
    input_voltage_v: ArrayLike | None = None, expected_input_v_peak: float | None = None,
) -> dict:
    """Fit HD3 in two windows and optionally calibrate the synchronous differential input."""
    if not math.isfinite(frequency_hz) or frequency_hz <= 0:
        raise EvidenceError("tone frequency must be finite and positive")
    times = _scale(times_s, "time")
    voltage = _vector(voltage_v, "differential output")
    if voltage.size != times.size:
        raise EvidenceError("time and output sizes differ")
    first = SETTLING_PERIODS / frequency_hz
    last = (SETTLING_PERIODS + 2 * WINDOW_PERIODS) / frequency_hz
    if not math.isfinite(last) or times[0] > first or times[-1] < last * (1 - 1e-10):
        raise EvidenceError("missing harmonic window coverage")

    windows = (SETTLING_PERIODS, SETTLING_PERIODS + WINDOW_PERIODS)
    early, late = (_fit(times, voltage, frequency_hz, period) for period in windows)
    early_hd3, late_hd3 = early.hd3_dbc(), late.hd3_dbc()
    if (abs(late_hd3 - early_hd3) > MAX_HD3_DELTA_DB
            or not math.isclose(early.fundamental_v, late.fundamental_v, rel_tol=MAX_FUNDAMENTAL_DELTA)):
        raise EvidenceError("harmonic fit windows disagree after settling")
    result = {
        "hd3_dbc": late_hd3,
        "early_window_hd3_dbc": early_hd3,
        "fundamental_v_peak": late.fundamental_v,
        "third_v_peak": late.third_v,
        "residual_v_rms": late.residual_v_rms,
        "fit_points": late.points,
    }
    if input_voltage_v is not None or expected_input_v_peak is not None:
        if input_voltage_v is None or expected_input_v_peak is None:
            raise EvidenceError("input calibration requires waveform and expected peak amplitude")
        if not math.isfinite(expected_input_v_peak) or expected_input_v_peak <= 0:
            raise EvidenceError("expected input peak amplitude must be finite and positive")
        stimulus = _vector(input_voltage_v, "differential input")
        if stimulus.size != times.size:
            raise EvidenceError("time and input sizes differ")
        tolerance = MAX_FUNDAMENTAL_DELTA * expected_input_v_peak
        for period in windows:
            fit = _fit(times, stimulus, frequency_hz, period)
            if max(abs(fit.dc_v), abs(fit.fundamental_v - expected_input_v_peak),
                   fit.beyond_fundamental_v_rms) > tolerance:
                raise EvidenceError("differential input does not match the declared sinusoid")
        result["input_fundamental_v_peak"] = fit.fundamental_v
    return result


@dataclass(frozen=True)
class NoiseSweep:
    start_hz: float
    stop_hz: float
    points_per_decade: int
    band_start_hz: float
    band_stop_hz: float

    def grid(self) -> NDArray[np.float64]:
        endpoints = (self.start_hz, self.stop_hz, self.band_start_hz, self.band_stop_hz)
        if (not all(map(math.isfinite, endpoints))
                or not 0 < self.start_hz <= self.band_start_hz < self.band_stop_hz <= self.stop_hz):
            raise EvidenceError("noise integration band must be positive and covered by the sweep")
        decades = math.log10(self.stop_hz) - math.log10(self.start_hz)
        if (type(self.points_per_decade) is not int or not 100 <= self.points_per_decade <= 1000
                or not 1 <= decades <= 20 or not math.isclose(decades, round(decades))):
            raise EvidenceError("noise sweep requires 100 to 1000 points per decade and 1 to 20 whole decades")
        return np.geomspace(self.start_hz, self.stop_hz, round(decades) * self.points_per_decade + 1)


def integrate_noise(
    frequency_hz: ArrayLike, input_psd_v2_hz: ArrayLike, output_psd_v2_hz: ArrayLike,
    gain_magnitude: ArrayLike, sweep: NoiseSweep, *, units: str,
) -> dict:
    """Calibrate input/output PSD and integrate in linear frequency over the declared band."""
    if units != PSD_UNITS:
        raise EvidenceError("expected one-sided voltage PSD in V^2/Hz")
    expected_grid = sweep.grid()
    frequency = _scale(frequency_hz, "frequency").copy()
    if frequency.size != expected_grid.size or not np.allclose(frequency, expected_grid, atol=0, rtol=1e-8):
        raise EvidenceError("noise frequency sweep is truncated or incompatible with the declared grid")
    input_psd = _vector(input_psd_v2_hz, "input PSD")
    output_psd = _vector(output_psd_v2_hz, "output PSD")
    gain = _vector(gain_magnitude, "AC voltage gain magnitude")
    if any(x.size != frequency.size for x in (input_psd, output_psd, gain)):
        raise EvidenceError("noise or calibration vectors are incomplete")
    if (input_psd < 0).any() or (output_psd < 0).any():
        raise EvidenceError("negative noise PSD")
    if (gain <= 0).any():
        raise EvidenceError("AC calibration requires positive gain magnitude")
    with np.errstate(over="ignore", invalid="ignore", under="ignore", divide="ignore"):
        derived_output = input_psd * np.square(gain)
        if not np.isfinite(derived_output).all():
            raise EvidenceError("nonfinite noise transfer calibration")
        if not np.allclose(output_psd, derived_output, atol=0, rtol=NOISE_CALIBRATION_TOLERANCE):
            raise EvidenceError("input/output PSDs disagree with differential AC calibration")
        populated = derived_output > 0
        if not populated.any():
            raise EvidenceError("noise calibration has no positive power")
        calibration_error = float(np.max(np.abs(output_psd[populated] / derived_output[populated] - 1)))
        start, stop = sweep.band_start_hz, sweep.band_stop_hz
        # The grid check already limits endpoint roundoff. Use the exact declared endpoints.
        frequency[[0, -1]] = expected_grid[[0, -1]]
        interior = (frequency > start) & (frequency < stop)
        if interior.sum() < 2:
            raise EvidenceError("insufficient noise points inside integration band")
        band = np.concatenate(([start], frequency[interior], [stop]))
        variances = [float(np.trapezoid(np.interp(band, frequency, psd), band))
                     for psd in (input_psd, output_psd)]
    if not all(math.isfinite(variance) and variance > 0 for variance in variances):
        raise EvidenceError("noise variances must be finite and positive")
    return {
        "input_noise_v_rms": math.sqrt(variances[0]),
        "output_noise_v_rms": math.sqrt(variances[1]),
        "noise_points": len(frequency),
        "band_points": len(band),
        "max_transfer_relative_error": calibration_error,
    }
