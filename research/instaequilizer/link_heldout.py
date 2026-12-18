"""Replay the preregistered extended v2 held-out streams against the sealed pulse model."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from . import link, receiver
from .spice import EvidenceError, sha256, source_identity, write_json

PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "heldout-receiver-protocol.md"
REGISTRATION_PATH = PROTOCOL_PATH.with_name("heldout-receiver-registration.json")


def sample_phase(
    bits: np.ndarray, pulse: np.ndarray, phase_ui: float, jitter_s: np.ndarray | None = None,
) -> np.ndarray:
    """Interpolate the overlap-add waveform at one phase without building the dense trace."""
    if pulse.shape != (link.PULSE_UI * link.SAMPLES_PER_UI,) or not np.isfinite(pulse).all():
        raise EvidenceError("wrong or nonfinite pulse kernel")
    if bits.ndim != 1 or not bits.size or not np.all((bits == -1) | (bits == 1)):
        raise EvidenceError("expected one bipolar label per symbol")
    if not np.isfinite(phase_ui) or not 0 <= phase_ui < 1:
        raise EvidenceError("invalid locked phase")
    if jitter_s is not None and (
        jitter_s.shape != bits.shape or not np.all(np.abs(jitter_s) <= link.JITTER_CLIP_S)
    ):
        raise EvidenceError("expected one bounded finite jitter sample per symbol")

    times = (np.arange(len(bits)) + link.FRAME_UI + phase_ui) * link.UI_S
    if jitter_s is not None:
        times += jitter_s
    coordinate = times / link.STEPS_S[-1]
    left_tick = np.floor(coordinate).astype(np.intp)
    fraction = coordinate - left_tick

    # Match the legacy overlap-add summation order. The input stream is zero
    # before its first launch and after its last launch.
    endpoints = []
    sections = pulse.reshape(link.PULSE_UI, link.SAMPLES_PER_UI)
    for tick in (left_tick, left_tick + 1):
        symbol_index, section_index = np.divmod(tick, link.SAMPLES_PER_UI)
        voltage = np.zeros(len(bits))
        for delay, section in enumerate(sections):
            tap_index = symbol_index - delay
            active = (tap_index >= 0) & (tap_index < len(bits))
            voltage[active] += bits[tap_index[active]] * section[section_index[active]]
        endpoints.append(voltage)
    left, right = endpoints
    return left + (right - left) * fraction


def _digest(array: np.ndarray) -> str:
    little_endian = array.astype(array.dtype.newbyteorder("<"), copy=False)
    return hashlib.sha256(little_endian.tobytes()).hexdigest()


def _burst_counts(errors: np.ndarray) -> Counter[int]:
    edges = np.flatnonzero(np.diff(np.r_[False, errors, False]))
    return Counter(map(int, edges[1::2] - edges[::2]))


def _score(samples: np.ndarray, bits: np.ndarray, phase_ui: float, tap_v: float) -> dict:
    decided = receiver.decide(samples, tap_v)
    scored_labels = bits[link.DISCARD:]
    scored_voltages = decided.corrected_v[link.DISCARD:]
    high = scored_labels == 1
    if np.count_nonzero(high) < 8 or np.count_nonzero(~high) < 8:
        raise EvidenceError("eye requires at least eight scored symbols per polarity")
    high_p05 = float(np.percentile(scored_voltages[high], 5))
    low_p95 = float(np.percentile(scored_voltages[~high], 95))
    errors = decided.decisions[link.DISCARD:] != scored_labels
    error_count = int(np.count_nonzero(errors))
    bursts = _burst_counts(errors)
    return {
        "decision_phase_ui": phase_ui,
        "tap_v": tap_v,
        "samples_sha256": _digest(samples),
        "decisions_sha256": _digest(decided.decisions),
        "high_p05_v": high_p05,
        "low_p95_v": low_p95,
        "eye_height_v": max(0.0, high_p05 - low_p95),
        "errors": error_count,
        "symbols": len(scored_labels),
        "observed_error_fraction": error_count / len(scored_labels),
        "error_burst_counts_by_length": dict(bursts),
        "longest_consecutive_error_burst": max(bursts, default=0),
    }


CONFIGURATIONS = ("channel", "ctle", "ctle_fixed_dfe", "ctle_calibrated_dfe")


def _score_profile(pulses: dict[str, np.ndarray], phases: dict, fit: receiver.Calibration,
                   bits: np.ndarray, jitter: np.ndarray | None, noise: np.ndarray, offset: float) -> dict:
    samples = {
        plane: sample_phase(bits, pulse, phases[plane]["phase_ui"], jitter)
        for plane, pulse in pulses.items()
    }
    if jitter is not None:
        samples = {plane: volts + noise - offset for plane, volts in samples.items()}
    return {
        name: _score(samples[plane], bits, phases[plane]["phase_ui"], tap_v)
        for name, plane, tap_v in zip(
            CONFIGURATIONS, ("channel", "ctle", "ctle", "ctle"),
            (0.0, 0.0, link.FIXED_TAP_V, fit.tap_v), strict=True,
        )
    }


def _block_events(records: list[dict], offset: float | None) -> dict:
    events = sum(record["errors"] > 0 for record in records)
    block_count = len(records)
    return {
        "offset_v": offset,
        "blocks_with_error": events,
        "blocks": block_count,
        "zero_event_upper_95_assuming_independent_identical_blocks":
            receiver.error_rate(events, block_count).zero_error_upper_95,
    }


def _summarize(blocks: list[dict], profile: str, condition: str, name: str) -> dict:
    scored_by_offset = [
        (block["offset_v"], block["profiles"][profile][condition][name]) for block in blocks
    ]
    records = [record for _, record in scored_by_offset]
    nominal_rate = receiver.error_rate(
        sum(record["errors"] for record in records), sum(record["symbols"] for record in records),
    )
    bursts: Counter[int] = Counter()
    for record in records:
        bursts.update(record["error_burst_counts_by_length"])
    if condition == "stressed":
        block_events = [
            _block_events([record for offset, record in scored_by_offset if offset == sign], sign)
            for sign in sorted({offset for offset, _ in scored_by_offset})
        ]
    else:
        block_events = [_block_events(records, None)]
    return {
        "symbol_error_rate_assuming_independent_identical_symbols": asdict(nominal_rate),
        "block_any_error_by_offset": block_events,
        "eye_height_range_v": [min(record["eye_height_v"] for record in records),
                               max(record["eye_height_v"] for record in records)],
        "error_burst_counts_by_length": dict(bursts),
        "longest_consecutive_error_burst": max(bursts, default=0),
    }


def replay(archive: Path) -> dict:
    """Score the registered independent blocks using the authenticated archived capture."""
    registration = json.loads(REGISTRATION_PATH.read_text())
    protocol_digest = sha256(PROTOCOL_PATH)
    registration_digest = sha256(REGISTRATION_PATH)
    archive_digest = sha256(archive)
    if archive_digest != registration["archive_sha256"]:
        raise EvidenceError("receiver archive differs from the registered SHA-256")
    with TemporaryDirectory(prefix="link-heldout-") as folder, ZipFile(archive) as sealed:
        sealed.extractall(folder)  # Full archive SHA-256 is checked above.
        root = Path(folder) / registration["capture_id"]
        capture = link.read_capture(root)
        original_result = root / registration["original_result"]
        if sha256(original_result) != registration["original_result_sha256"]:
            raise EvidenceError("original receiver result differs from the registered SHA-256")
        archived_result = json.loads(original_result.read_text())
    if capture.manual_version != "v2" or any(
        model.qualification["qualification_status"] != "passed" for model in capture.profiles.values()
    ):
        raise EvidenceError("extended replay requires both v2 pulse models to qualify")
    calibrations = {}
    profiles = {}
    for name, model in capture.profiles.items():
        phases, fit = link.calibrate_pulses(model.pulses)
        calibration = {"planes": phases, "fit": asdict(fit)}
        if calibration != archived_result["profiles"][name]["calibration"]:
            raise EvidenceError(f"{name}: original v2 calibration did not reproduce")
        calibrations[name] = (phases, fit)
        profiles[name] = {
            "qualification": model.qualification,
            "calibration": calibration,
            "pulse_sha256": {plane: _digest(pulse) for plane, pulse in model.pulses.items()},
        }

    original_seeds = {link.CAL_SEED, link.CHECK_SEED, *(seed for row in link.TEST_BLOCKS for seed in row[:3])}
    block_seeds = [block[key] for block in registration["blocks"] for key in ("bit_seed", "jitter_seed", "noise_seed")]
    if len(set(block_seeds)) != len(block_seeds) or original_seeds.intersection(block_seeds):
        raise EvidenceError("all held-out bit, jitter and noise seeds must be distinct from prior streams")
    length = registration["scored_symbols_per_block"] + link.DISCARD
    blocks = []
    for block in registration["blocks"]:
        bits = link.symbols(block["bit_seed"], length)
        jitter = np.random.Generator(np.random.PCG64(block["jitter_seed"]))
        jitter = np.clip(jitter.normal(0, link.JITTER_RMS_S, length), -link.JITTER_CLIP_S, link.JITTER_CLIP_S)
        noise = np.random.Generator(np.random.PCG64(block["noise_seed"])).normal(0, capture.noise_rms_v, length)
        symbols_digest = _digest(bits)
        if any(symbols_digest == fit.symbols_sha256 for _, fit in calibrations.values()):
            raise EvidenceError("held-out symbols match calibration")
        conditions = {"clean": None, "stressed": jitter}
        blocks.append({
            **block,
            "symbols_sha256": symbols_digest,
            "jitter_sha256": _digest(jitter),
            "noise_sha256": _digest(noise),
            "profiles": {
                name: {
                    condition: _score_profile(model.pulses, *calibrations[name], bits, perturbation,
                                              noise, block["offset_v"])
                    for condition, perturbation in conditions.items()
                }
                for name, model in capture.profiles.items()
            },
        })
    for profile, details in profiles.items():
        details["summary"] = {
            condition: {name: _summarize(blocks, profile, condition, name) for name in CONFIGURATIONS}
            for condition in ("clean", "stressed")
        }
    return {
        "scope": "nominal_v2_spice_pulse_superposition",
        "registration": registration,
        "preregistration_sha256": registration_digest,
        "protocol_sha256": protocol_digest,
        "parent_capture_sha256": capture.capture_sha256,
        "parent_preregistration_sha256": capture.preregistration_sha256,
        "noise_rms_v": capture.noise_rms_v,
        "discard_symbols": link.DISCARD,
        "numpy_version": np.__version__,
        "python_version": platform.python_version(),
        "scoring_source": source_identity(),
        "profiles": profiles,
        "blocks": blocks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path, help="new JSON result path")
    args = parser.parse_args()
    try:
        write_json(args.output, replay(args.archive))
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Held-out receiver replay unavailable: {error}\n")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
