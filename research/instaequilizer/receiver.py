"""Behavioral one-tap NRZ receiver with explicit calibration and scoring."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from numbers import Real

import numpy as np
from numpy.typing import ArrayLike, NDArray


def _samples(values: ArrayLike, dimensions: int) -> NDArray[np.float64]:
    array = np.asarray(values)
    if array.ndim != dimensions or not array.size or array.dtype.kind not in "iuf":
        raise ValueError("expected a nonempty finite receiver sample array")
    converted = array.astype(np.float64, copy=False)
    if not np.all(np.isfinite(converted)):
        raise ValueError("expected a nonempty finite receiver sample array")
    return converted


def _symbols(values: ArrayLike, expected_count: int) -> NDArray[np.int8]:
    array = np.asarray(values)
    if (array.shape != (expected_count,) or array.dtype.kind not in "iuf"
            or not np.all((array == -1) | (array == 1))):
        raise ValueError("expected one -1 or +1 NRZ symbol per sample")
    return array.astype(np.int8)


def _nrz_polarity(polarity: int) -> None:
    if polarity not in (-1, 1) or isinstance(polarity, bool):
        raise ValueError("polarity must be -1 or +1")


def _startup(discard: int, count: int) -> None:
    if type(discard) is not int or not 0 <= discard < count:
        raise ValueError("startup discard must leave at least one symbol to score")


def _identity(sequence_id: str, symbols: NDArray[np.int8]) -> tuple[str, str]:
    if not isinstance(sequence_id, str) or not sequence_id.strip():
        raise ValueError("a nonempty sequence ID is required")
    return sequence_id, hashlib.sha256(symbols.tobytes()).hexdigest()


@dataclass(frozen=True)
class Decisions:
    corrected_v: NDArray[np.float64]
    decisions: NDArray[np.int8]
    feedback: NDArray[np.int8]


def decide(samples_v: ArrayLike, tap_v: float) -> Decisions:
    """Apply one-symbol decision-directed feedback to centered NRZ samples."""
    samples = _samples(samples_v, 1)
    if isinstance(tap_v, bool) or not isinstance(tap_v, Real) or not math.isfinite(tap_v):
        raise ValueError("tap voltage must be finite")
    corrected = np.empty_like(samples)
    detected = np.empty(samples.size, dtype=np.int8)
    feedback = np.empty_like(detected)
    previous = 0
    for index, sample in enumerate(samples):
        feedback[index] = previous
        value = float(sample) - tap_v * previous
        if not math.isfinite(value):
            raise ValueError("nonfinite corrected sample")
        corrected[index] = value
        previous = 1 if value >= 0.0 else -1
        detected[index] = previous
    return Decisions(corrected, detected, feedback)


@dataclass(frozen=True)
class Calibration:
    sequence_id: str
    symbols_sha256: str
    tap_v: float
    mean_square_v2: float
    samples_scored: int


def calibrate(
    samples_v: ArrayLike, symbols: ArrayLike, sequence_id: str,
    taps_v: ArrayLike, decision_center_v: float, discard: int = 0, polarity: int = 1,
) -> Calibration:
    """Select a tap by supervised MSE on an independent calibration waveform."""
    samples = _samples(samples_v, 1)
    labels = _symbols(symbols, samples.size)
    sequence_id, digest = _identity(sequence_id, labels)
    _nrz_polarity(polarity)
    if not math.isfinite(decision_center_v) or decision_center_v <= 0:
        raise ValueError("calibration requires a finite positive decision center")
    _startup(discard, samples.size)
    taps = _samples(taps_v, 1)
    if np.any(np.diff(taps) <= 0):
        raise ValueError("calibration taps must be unique and sorted")
    first = max(1, discard)
    if first == samples.size or set(labels[first:]) != {-1, 1}:
        raise ValueError("calibration requires prior symbols and both scored polarities")
    error = polarity * samples[first:] - decision_center_v * labels[first:]
    previous = labels[first - 1:-1]
    with np.errstate(over="ignore", invalid="ignore"):
        scored_taps = [(float(np.mean((error - tap * previous) ** 2)), abs(tap), tap) for tap in taps]
    if not all(math.isfinite(score) for score, _, _ in scored_taps):
        raise ValueError("nonfinite calibration error")
    score, _, tap = min(scored_taps)
    return Calibration(sequence_id, digest, float(tap), score, int(error.size))


@dataclass(frozen=True)
class ErrorRate:
    errors: int
    symbols: int
    observed: float
    wilson_lower_95: float
    wilson_upper_95: float
    zero_error_upper_95: float | None


def error_rate(errors: int, symbols: int) -> ErrorRate:
    """Summarize counts with nominal independent-Bernoulli intervals."""
    if type(errors) is not int or type(symbols) is not int or not 0 <= errors <= symbols or symbols == 0:
        raise ValueError("BER requires integer errors between zero and the positive symbol count")
    observed = errors / symbols
    z = 1.959963984540054
    ratio = z ** 2 / symbols
    center = (observed + ratio / 2) / (1 + ratio)
    half_width = (z / (1 + ratio)) * math.sqrt((observed * (1 - observed) + ratio / 4) / symbols)
    exact_upper = -math.expm1(math.log(0.05) / symbols) if errors == 0 else None
    return ErrorRate(errors, symbols, observed, max(0.0, center - half_width),
                     min(1.0, center + half_width), exact_upper)


def evaluate(
    samples_v: ArrayLike, symbols: ArrayLike, sequence_id: str, *,
    tap_v: float | None = None, calibration: Calibration | None = None,
    discard: int = 0, polarity: int = 1,
) -> ErrorRate:
    """Score recursive decisions using one fixed tap or an independent calibration."""
    samples = _samples(samples_v, 1)
    labels = _symbols(symbols, samples.size)
    sequence_id, digest = _identity(sequence_id, labels)
    _startup(discard, samples.size)
    _nrz_polarity(polarity)
    if (tap_v is None) == (calibration is None):
        raise ValueError("supply exactly one fixed tap or calibration")
    if calibration is not None:
        if sequence_id == calibration.sequence_id or digest == calibration.symbols_sha256:
            raise ValueError("calibration and evaluation bitstreams must be independent")
        tap_v = calibration.tap_v
    if tap_v is None:
        raise ValueError("missing receiver tap")
    decoded = decide(polarity * samples, tap_v).decisions
    return error_rate(int(np.count_nonzero(decoded[discard:] != labels[discard:])),
                      int(samples.size - discard))


@dataclass(frozen=True)
class EyeOpening:
    height_v: float
    width_ui: float
    decision_phase_ui: float
    symbols: int


def measure_eye(
    phases_ui: ArrayLike, waveforms_v: ArrayLike, symbols: ArrayLike, decision_index: int,
    *, tap_v: float = 0.0, discard: int = 0, polarity: int = 1,
) -> EyeOpening:
    """Measure the sampled percentile eye after optional within-UI feedback."""
    phases = _samples(phases_ui, 1)
    waveforms = _samples(waveforms_v, 2)
    labels = _symbols(symbols, waveforms.shape[0])
    _nrz_polarity(polarity)
    _startup(discard, labels.size)
    if (
        phases.size < 3 or phases.size != waveforms.shape[1] or np.any(np.diff(phases) <= 0)
        or phases[0] < 0 or phases[-1] >= 1
        or type(decision_index) is not int or not 0 <= decision_index < phases.size
    ):
        raise ValueError("invalid phase grid or decision sample")
    high = labels[discard:] == 1
    if np.count_nonzero(high) < 8 or np.count_nonzero(~high) < 8:
        raise ValueError("eye requires at least eight scored symbols per polarity")
    waveforms = polarity * waveforms
    feedback = decide(waveforms[:, decision_index], tap_v).feedback
    with np.errstate(over="ignore", invalid="ignore"):
        corrected = waveforms[discard:] - tap_v * feedback[discard:, None]
        separations = (np.percentile(corrected[high], 5, axis=0)
                       - np.percentile(corrected[~high], 95, axis=0))
    if not np.all(np.isfinite(separations)):
        raise ValueError("nonfinite eye separation")
    height = float(max(0.0, separations[decision_index]))
    width = 0.0
    if height > 0:
        left = right = decision_index
        while left > 0 and separations[left - 1] > 0:
            left -= 1
        while right < phases.size - 1 and separations[right + 1] > 0:
            right += 1
        width = float(phases[right] - phases[left])
    return EyeOpening(height, width, float(phases[decision_index]), int(high.size))
