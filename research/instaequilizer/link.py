"""Capture and evaluate the nominal matched channel and manual bridge receiver."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

import numpy as np

from . import channel, ctle, ctle_measure, receiver
from .metrics import PSD_UNITS, integrate_noise
from .pdk import verify
from .spice import EvidenceError, execute, read_wrdata, seal, sha256, source_identity, verify_evidence, write_json

PROTOCOL = "linked-pulse-v1.1"
PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "receiver-protocol.md"
UI_S, EDGE_S, TX_PEAK_V = 200e-12, 35e-12, 0.2
WARMUP_UI, PULSE_UI, CHECK_TAIL_UI = 5, 16, 4
STEPS_S = (5e-12, 2.5e-12)
CHECK_SEED, CHECK_COUNT = 1409, 32
CAL_SEED, CAL_COUNT, TEST_COUNT = 913, 1024, 4096
TEST_BLOCKS = ((1729, 5011, 6011, 0.002), (8123, 5021, 6029, -0.002))
DISCARD, FRAME_UI, PHASES_UI = 64, 1.25, tuple(i / 20 for i in range(20))
FIXED_TAP_V, TAPS_V = 0.020, tuple(i / 1000 for i in range(-80, 81))
JITTER_RMS_S, JITTER_CLIP_S = 2e-12, 8e-12
PULSE_DIFF_V, PULSE_END_V, SUPERPOSITION_DIFF_V = 0.0005, 0.0001, 0.002
MIN_RESPONSE_V = 0.020
MODEL_VECTORS = ctle._vectors("tran")
VECTORS = {name: expression for name, expression in MODEL_VECTORS.items()
           if name.endswith("_v") or name.endswith(("_vdsat", "_id")) or name == "supply_a"}
SAMPLES_PER_UI = round(UI_S / STEPS_S[-1])


def _protocol_inputs(protocol_path: Path, manual_version: str) -> dict:
    protocol = {
        "protocol": PROTOCOL, "protocol_sha256": sha256(protocol_path),
        "design": asdict(ctle_measure.MANUAL_VERSIONS[manual_version]), "corner": asdict(ctle.Corner()),
        "ui_s": UI_S, "edge_s": EDGE_S, "tx_peak_differential_v": TX_PEAK_V,
        "termination_each_side_ohm": channel.Z0_OHM,
        "capture_warmup_ui": WARMUP_UI, "pulse_duration_capture_ui": PULSE_UI,
        "direct_validation_seed": CHECK_SEED, "direct_validation_symbols": CHECK_COUNT,
        "direct_validation_tail_ui": CHECK_TAIL_UI, "maximum_steps_s": list(STEPS_S),
        "calibration_seed": CAL_SEED, "calibration_symbols": CAL_COUNT, "test_symbols": TEST_COUNT,
        "test_blocks": [list(block) for block in TEST_BLOCKS], "discard_symbols": DISCARD,
        "frame_shift_ui": FRAME_UI, "phases_ui": list(PHASES_UI), "fixed_tap_v": FIXED_TAP_V,
        "training_taps_v": list(TAPS_V), "jitter_rms_s": JITTER_RMS_S, "jitter_clip_s": JITTER_CLIP_S,
        "numpy_version": np.__version__, "rng": "numpy.random.PCG64",
    }
    if manual_version == "v2":
        protocol.update(manual_design_version=manual_version,
                        v2_receiver_protocol_sha256=sha256(protocol_path.with_name("v2-protocol.md")))
    return protocol


def _qualifying_inputs() -> dict:
    return {"profiles": {key: asdict(value) for key, value in channel.PROFILES.items()},
            "pulse_agreement_tolerance_v": PULSE_DIFF_V, "minimum_response_v": MIN_RESPONSE_V,
            "pulse_residue_tolerance_v": PULSE_END_V,
            "direct_validation_tolerance_v": SUPERPOSITION_DIFF_V}


def symbols(seed: int, count: int) -> np.ndarray:
    """Generate the protocol's independent bipolar, identically distributed symbols."""
    rng = np.random.Generator(np.random.PCG64(seed))
    return (2 * rng.integers(0, 2, size=count, dtype=np.int8) - 1).astype(np.int8)


def excitation(bits: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """List exact PWL vertices in seconds and full Thevenin differential volts."""
    times, volts = [0.0], [0.0]
    previous = 0
    for index, symbol in enumerate([*bits, 0]):
        if symbol != previous:
            start = (WARMUP_UI + index) * UI_S
            times.extend((start, start + EDGE_S))
            volts.extend((previous * TX_PEAK_V, symbol * TX_PEAK_V))
        previous = symbol
    return np.asarray(times), np.asarray(volts)


def _channel_leg(profile: channel.Profile, side: str, receive: str, prefix: str) -> str:
    source = f"{prefix}_in"
    z = channel.Z0_OHM
    return (f"Rsrc_{prefix} tx{side} {source} {z}\n"
            f"{channel.ladder(profile, source, receive, prefix, 'cm')}\n"
            f"Rterm_{prefix} {receive} cm {z}\n")


def _columns(witness: bool) -> tuple[str, ...]:
    return ("time", *VECTORS) + (("witness_v",) if witness else ())


def deck(profile: channel.Profile, model: Path, bits: np.ndarray, step_s: float,
         stop_s: float, *, witness: bool, manual_version: str = "v1") -> str:
    """Connect the matched differential ladder to the selected canonical CTLE gates."""
    design, corner = ctle_measure.MANUAL_VERSIONS[manual_version], ctle.Corner()
    times, volts = excitation(bits)
    pwl = "\n".join(f"+ {t:.16g} {v:.16g}" for t, v in zip(times, volts, strict=True))
    vectors = dict(VECTORS)
    topology = ctle.core(design, corner, model)
    topology += (f"Vlaunch txdiff 0 PWL(\n{pwl}\n+ )\nVcm cm 0 {design.vcm_v}\n"
                 "Etxp txp cm txdiff 0 0.5\nEtxn txn cm txdiff 0 -0.5\n")
    for side in "pn":
        topology += _channel_leg(profile, side, f"in{side}", f"link{side}")
        if witness:
            topology += _channel_leg(profile, side, f"w{side}", f"witness{side}")
    if witness:
        vectors["witness_v"] = "v(wp)-v(wn)"
    save = " ".join(expression for expression in vectors.values() if expression.startswith("@"))
    commands = [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=16",
                f"save all {save}", f"tran {step_s:.16g} {stop_s:.16g} 0 {step_s:.16g}"]
    commands.extend(f"let {name} = {expression}" for name, expression in vectors.items())
    commands.extend(["wrdata raw.tsv " + " ".join(vectors), "quit", ".endc", ".end", ""])
    return topology + "\n".join(commands)


def _parse(path: Path, step_s: float, stop_s: float, witness: bool) -> tuple[np.ndarray, dict]:
    columns = _columns(witness)
    raw = np.asarray(read_wrdata(path, columns))
    time = raw[:, 0]
    if (abs(time[0]) > 1e-15 or abs(time[-1] - stop_s) > 1e-15
            or np.any(np.diff(time) > step_s * (1 + 1e-8))):
        raise EvidenceError("insufficient link transient coverage or time resolution")
    values = dict(zip(columns[1:], raw[:, 1:].T, strict=True))
    return time, values


def _physical(time: np.ndarray, values: dict, manual_version: str) -> dict:
    design, corner = ctle_measure.MANUAL_VERSIONS[manual_version], ctle.Corner()
    vdd = values["vdd_v"]
    if np.max(np.abs(vdd - corner.vdd_v)) > 1e-6:
        raise EvidenceError("link transient supply differs from the physical protocol")
    reasons = []
    for node in ctle.NODES:
        v = values[f"{node}_v"]
        if np.any((v < -1e-6) | (v > vdd + 1e-6)):
            reasons.append(f"{node}: outside supply rails")
    minima = {}
    for name, (drain, gate, source, _) in ctle.BANKS.items():
        vd, vg = values[f"{drain}_v"], values[f"{gate}_v"]
        vs = 0 if source == "0" else values[f"{source}_v"]
        vds, vgs, vgd = vd - vs, vg - vs, vg - vd
        if (np.any(vds < -1e-6) or np.any(vgs < -1e-6) or np.any(np.asarray(vs) < -1e-6)
                or max(np.max(vds), np.max(vgs), np.max(np.abs(vs)), np.max(np.abs(vgd))) > 1.95):
            reasons.append(f"{name}: terminal stress or reversed bias")
        vdsat, current = values[f"{name}_vdsat"], values[f"{name}_id"]
        minima[name] = float(np.min(vds - vdsat))
        if np.any((vdsat <= 0) | (current <= 0)):
            reasons.append(f"{name}: nonpositive modeled ID or VDSAT")
        if minima[name] < 0.05:
            reasons.append(f"{name}: insufficient VDS−VDSAT")
    instantaneous = vdd * values["supply_a"]
    inferred = vdd * ((vdd - values["bias_v"]) / design.rb_ohm
                      + (2 * vdd - values["outp_v"] - values["outn_v"]) / design.rd_ohm)
    power = float(np.trapezoid(instantaneous, time) / (time[-1] - time[0]))
    check = float(np.trapezoid(inferred, time) / (time[-1] - time[0]))
    if power <= 0 or abs(power - check) > 0.001 * power:
        reasons.append("nonpositive or inconsistent CTLE supply power")
    return {"physical_status": "failed" if reasons else "passed", "physical_reasons": reasons,
            "min_vds_minus_vdsat_v": minima, "ctle_supply_power_w": power,
            "ctle_resistor_inferred_power_w": check, "points": int(len(time))}


def _parent_identity(
    m3: Path, m4: Path, identity: dict, model: Path, *, manual_version: str,
    ctle_parent_sha256: str | None, measurement_parent_sha256: str | None,
) -> tuple[dict, float]:
    parents = ctle_measure._verify_ctle_parent(m3, identity, model, manual_version=manual_version,
                                              expected_sha256=ctle_parent_sha256)
    measurement_digest = sha256(m4)
    if (measurement_parent_sha256 is not None and measurement_digest != measurement_parent_sha256) or (
        manual_version == "v2" and measurement_parent_sha256 is None
    ):
        raise EvidenceError("measurement parent digest is missing or differs from declared SHA-256")
    report = json.loads(m4.read_text())
    if (any(report[key] != value for key, value in parents.items())
            or report["hd3"]["comparison_status"] != "passed"):
        raise EvidenceError("incompatible nominal CTLE measurement parent")
    records = {}
    if manual_version == "v2":
        design = ctle_measure.MANUAL_VERSIONS[manual_version]
        corner = ctle.Corner()
        circuit = ctle.core(design, corner, model) + ctle.drive(design)
        stop_s = (ctle_measure.SETTLING_PERIODS + 2 * ctle_measure.WINDOW_PERIODS) / ctle.NYQUIST
        expected_decks = {
            "ac_calibration": ctle_measure.ac_deck(circuit, ctle_measure.CTLE_SWEEP),
            "noise": ctle_measure.noise_deck(circuit, ctle_measure.CTLE_SWEEP),
            **{key: ctle.deck(design, corner, model, "tran", step_s=1 / (points * ctle.NYQUIST), stop_s=stop_s)
               for key, points in zip(("hd3_coarse", "hd3_fine"), ctle_measure.HD3_STEPS_PER_PERIOD, strict=True)},
        }
    for key, record, analysis in (("ac_calibration", report["ac_calibration"], "ctle-noise-ac"),
                                  ("noise", report["noise"], "ctle-noise"),
                                  ("hd3_coarse", report["hd3"]["coarse"], "ctle-hd3-128"),
                                  ("hd3_fine", report["hd3"]["fine"], "ctle-hd3-256")):
        name = Path(record["evidence"]).name
        path = m4.parent / name
        manifest = verify_evidence(path)
        if (manifest["analysis"] != analysis or manifest["execution_status"] != "completed"
                or sha256(path / "manifest.json") != record["manifest_sha256"]
                or any(manifest["inputs"].get(field) != value for field, value in {
                    **parents, "pdk": identity, "experiment_id": report["experiment_id"],
                }.items()) or json.loads((path / "metrics.json").read_text())["measurement_status"] != "valid"):
            raise EvidenceError(f"invalid CTLE measurement parent: {key}")
        if manual_version == "v2" and (
            manifest["inputs"].get("design") != asdict(design)
            or manifest["inputs"].get("corner") != asdict(corner)
            or (path / "deck.cir").read_text() != expected_decks[key]
            or (key == "noise" and (
                manifest["inputs"].get("ac_calibration_run") != records["ac_calibration"]["run_id"]
                or manifest["inputs"].get("ac_calibration_manifest_sha256") != records["ac_calibration"]["manifest_sha256"]
            ))
        ):
            raise EvidenceError(f"incompatible v2 measurement parent deck or AC calibration: {key}")
        records[key] = {"run_id": name, "manifest_sha256": record["manifest_sha256"]}
    _, gain = ctle_measure._measure_calibration(
        m4.parent / records["ac_calibration"]["run_id"] / "raw.tsv", ctle_measure.CTLE_SWEEP)
    frequency, input_psd, output_psd = ctle_measure._read_sweep(
        m4.parent / records["noise"]["run_id"] / "raw.tsv",
        ctle_measure.NOISE_COLUMNS, ctle_measure.CTLE_SWEEP).T
    rms = integrate_noise(frequency, input_psd, output_psd, np.abs(gain),
                          ctle_measure.CTLE_SWEEP, units=PSD_UNITS)["output_noise_v_rms"]
    return {**parents, "measurement_experiment_id": report["experiment_id"],
            "measurement_runs": records, "m3_report_sha256": sha256(m3),
            "m4_report_sha256": measurement_digest}, rms


def _digest(bits: np.ndarray) -> str:
    return hashlib.sha256(bits.tobytes()).hexdigest()


def _capture(root: Path, executable: str, model: Path, inputs: dict, profile_name: str,
             kind: str, step_s: float, manual_version: str) -> dict:
    profile = channel.PROFILES[profile_name]
    witness = kind == "pulse"
    bits = np.array([1], dtype=np.int8) if witness else symbols(CHECK_SEED, CHECK_COUNT)
    stop_s = (WARMUP_UI + (PULSE_UI if witness else CHECK_COUNT + CHECK_TAIL_UI)) * UI_S
    run, metadata = execute(root, f"link-{profile_name}-{kind}",
                            deck(profile, model, bits, step_s, stop_s, witness=witness,
                                 manual_version=manual_version), executable, {
        **inputs, "profile": profile_name, "channel": asdict(profile), "kind": kind,
        "symbols_sha256": _digest(bits), "maximum_step_s": step_s, "stop_s": stop_s,
        "columns": _columns(witness), "matched_witness": witness,
    }, timeout=120)
    metrics = {"measurement_status": "not_run", "physical_status": "not_run"}
    if metadata["execution_status"] == "completed":
        try:
            time, values = _parse(run / "raw.tsv", step_s, stop_s, witness)
            metrics.update(_physical(time, values, manual_version), measurement_status="valid")
        except (ArithmeticError, ValueError) as error:
            metrics.update(measurement_status="invalid", reason=str(error))
    seal(run, metadata, metrics)
    return {"run_id": run.name, "manifest_sha256": sha256(run / "manifest.json"),
            "profile": profile_name, "kind": kind, "maximum_step_s": step_s,
            "execution_status": metadata["execution_status"],
            "execution_failure_reason": metadata["failure_reason"], **metrics}


def capture(output: Path, executable: str, pdk_root: Path, m3: Path, m4: Path,
            workers: int, *, manual_version: str = "v1", ctle_parent_sha256: str | None = None,
            measurement_parent_sha256: str | None = None) -> Path:
    """Register the experiment inputs, run all SPICE probes, and retain failures."""
    identity, model = verify(pdk_root, ctle.Corner().process)
    parents, rms = _parent_identity(m3, m4, identity, model, manual_version=manual_version,
                                    ctle_parent_sha256=ctle_parent_sha256,
                                    measurement_parent_sha256=measurement_parent_sha256)
    identifier = f"link-{manual_version}-" + uuid4().hex
    root = output.resolve() / identifier
    root.mkdir(parents=True)
    protocol_path = root / "protocol.md"
    shutil.copyfile(PROTOCOL_PATH, protocol_path)
    if manual_version == "v2":
        shutil.copyfile(ctle_measure.V2_PROTOCOL, root / "v2-protocol.md")
    inputs = {
        **parents, **_protocol_inputs(protocol_path, manual_version),
        "experiment_id": identifier, "pdk": identity, "noise_v_rms": rms,
    }
    prereg = root / "preregistration.json"
    write_json(prereg, {**inputs, **_qualifying_inputs(), "source": source_identity()})
    prereg_digest = sha256(prereg)
    records = {}
    with (root / "capture-journal.jsonl").open("x") as journal, ThreadPoolExecutor(workers) as pool:
        pending = {
            pool.submit(_capture, root, executable, model, {
                **inputs, "preregistration_sha256": prereg_digest,
            }, name, kind, step, manual_version): (name, kind, step)
            for name in channel.PROFILES
            for kind, step in (("pulse", STEPS_S[0]), ("pulse", STEPS_S[1]), ("nrz", STEPS_S[1]))
        }
        for future in as_completed(pending):
            record = future.result()
            records[pending[future]] = record
            print(json.dumps(record, allow_nan=False), file=journal, flush=True)
    write_json(root / "capture.json", {
        "experiment_id": identifier, "preregistration_sha256": prereg_digest, "captures": [
            records[name, kind, step] for name in channel.PROFILES
            for kind, step in (("pulse", STEPS_S[0]), ("pulse", STEPS_S[1]), ("nrz", STEPS_S[1]))
        ],
    })
    return root


def _receive(values: dict) -> dict[str, np.ndarray]:
    return {"channel": values["inp_v"] - values["inn_v"],
            "ctle": values["outn_v"] - values["outp_v"]}


def _matched_pulse(profile: channel.Profile, time: np.ndarray) -> np.ndarray:
    """Independent linear matched pulse via the channel's analytic ABCD response."""
    source_t, source_v = excitation(np.array([1], dtype=np.int8))
    tx = np.interp(time, source_t, source_v)
    size = 1 << (2 * len(time) - 1).bit_length()
    frequencies = np.fft.rfftfreq(size, STEPS_S[-1])
    gain = np.array([channel.scattering(profile, frequency)[1] / 2 for frequency in frequencies])
    return np.fft.irfft(np.fft.rfft(tx, n=size) * gain, n=size)[:len(time)]


def synthesize(bits: np.ndarray, pulse: np.ndarray) -> np.ndarray:
    """Overlap-add each signed single-UI response without periodic wraparound."""
    if pulse.shape != (PULSE_UI * SAMPLES_PER_UI,) or not np.isfinite(pulse).all():
        raise EvidenceError("wrong or nonfinite pulse kernel")
    if bits.ndim != 1 or not bits.size or not np.all((bits == -1) | (bits == 1)):
        raise EvidenceError("expected one bipolar label per symbol")
    output = np.zeros((len(bits) + PULSE_UI, SAMPLES_PER_UI))
    for delay, section in enumerate(pulse.reshape(PULSE_UI, SAMPLES_PER_UI)):
        output[delay:delay + len(bits)] += bits[:, None] * section
    return output.ravel()


def _sample_grid(bits: np.ndarray, pulse: np.ndarray, jitter_s: np.ndarray | None = None) -> np.ndarray:
    waveform = synthesize(bits, pulse)
    jitter = np.zeros(bits.size) if jitter_s is None else jitter_s
    phases = (np.arange(len(bits))[:, None] + FRAME_UI + np.asarray(PHASES_UI)) * UI_S
    coordinate = (phases + jitter[:, None]) / STEPS_S[-1]
    return np.interp(coordinate, np.arange(len(waveform)), waveform)


def _qualify(profile: channel.Profile, raw: dict) -> tuple[dict, dict[str, np.ndarray]]:
    fine_grid = np.arange((WARMUP_UI + PULSE_UI) * SAMPLES_PER_UI + 1) * STEPS_S[-1]
    pulse_start = WARMUP_UI * SAMPLES_PER_UI
    tail_start = (WARMUP_UI + PULSE_UI - 1) * SAMPLES_PER_UI
    analytic = _matched_pulse(profile, fine_grid)
    captures = []
    witness_errors = []
    for step in STEPS_S:
        time, values = raw["pulse", step]
        captures.append({key: np.interp(fine_grid, time, voltage)
                         for key, voltage in _receive(values).items()})
        witness = np.interp(fine_grid, time, values["witness_v"])
        witness_errors.append(float(np.max(np.abs(analytic - witness))))
    reasons = ["passive ABCD pulse mismatch"] if max(witness_errors) > PULSE_DIFF_V else []
    coarse, fine = captures
    direct_time, direct_values = raw["nrz", STEPS_S[-1]]
    test_bits = symbols(CHECK_SEED, CHECK_COUNT)
    coordinate = (direct_time - WARMUP_UI * UI_S) / STEPS_S[-1]
    details, pulses = {}, {}
    for plane, actual in _receive(direct_values).items():
        voltage = fine[plane]
        pulses[plane] = voltage[pulse_start:-1]
        predicted = synthesize(test_bits, pulses[plane])
        aligned = np.interp(coordinate, np.arange(len(predicted)), predicted, left=0, right=0)
        metrics = {
            "peak_v": float(np.max(voltage)),
            "peak_delay_ui": float((np.argmax(voltage) - pulse_start) / SAMPLES_PER_UI),
            "prelaunch_max_abs_v": float(np.max(np.abs(voltage[:pulse_start]))),
            "last_ui_max_abs_v": float(np.max(np.abs(voltage[tail_start:]))),
            "step_agreement_max_abs_v": float(np.max(np.abs(voltage - coarse[plane]))),
            "direct_nrz_prediction_max_abs_v": float(np.max(np.abs(actual - aligned))),
            "direct_nrz_prediction_rms_v": float(np.sqrt(np.mean((actual - aligned) ** 2))),
        }
        if metrics["peak_v"] < MIN_RESPONSE_V or not 1 < metrics["peak_delay_ui"] < 3:
            reasons.append(f"{plane}: insufficient or misaligned pulse response")
        if max(metrics["prelaunch_max_abs_v"], metrics["last_ui_max_abs_v"]) > PULSE_END_V:
            reasons.append(f"{plane}: pulse prelaunch or truncation residue")
        if metrics["step_agreement_max_abs_v"] > PULSE_DIFF_V:
            reasons.append(f"{plane}: pulse maximum-step comparison failed")
        if metrics["direct_nrz_prediction_max_abs_v"] > SUPERPOSITION_DIFF_V:
            reasons.append(f"{plane}: direct NRZ superposition comparison failed")
        details[plane] = metrics
    return {"qualification_status": "failed" if reasons else "passed", "reasons": reasons,
            "passive_abcd_witness_max_abs_v_by_step": witness_errors, "planes": details}, pulses


def calibrate_pulses(pulses: dict[str, np.ndarray]) -> tuple[dict, receiver.Calibration]:
    """Fit the original linked experiment's phases and one CTLE tap from clean calibration."""
    bits = symbols(CAL_SEED, CAL_COUNT)
    settings = {}
    indices = list(range(len(PHASES_UI)))
    for plane, pulse in pulses.items():
        grid = _sample_grid(bits, pulse)
        labels = bits[DISCARD:]
        high, low = grid[DISCARD:][labels == 1], grid[DISCARD:][labels == -1]
        openings = np.maximum(0, np.percentile(high, 5, axis=0) - np.percentile(low, 95, axis=0))
        index = min(indices, key=lambda i: (-openings[i], abs(i - len(indices) / 2), i))
        settings[plane] = {"phase_index": index, "phase_ui": PHASES_UI[index],
                           "calibration_eye_height_v": float(openings[index])}
        if plane == "ctle":
            center = float((np.median(high[:, index]) - np.median(low[:, index])) / 2)
            settings[plane]["calibration_decision_center_v"] = center
            tap = receiver.calibrate(grid[:, index], bits, f"pcg64:{CAL_SEED}", TAPS_V, center, DISCARD)
    return settings, tap


def _longest_burst(errors: np.ndarray) -> int:
    changes = np.flatnonzero(np.diff(np.r_[False, errors, False]))
    return int((changes[1::2] - changes[::2]).max(initial=0))


def _score(grid: np.ndarray, bits: np.ndarray, seed: int, phase_index: int,
           tap_v: float = 0, calibration: receiver.Calibration | None = None) -> dict:
    if calibration is not None:
        tap_v = calibration.tap_v
    scoring = {"tap_v": tap_v} if calibration is None else {"calibration": calibration}
    center = receiver.evaluate(grid[:, phase_index], bits, f"pcg64:{seed}", discard=DISCARD, **scoring)
    eye = receiver.measure_eye(PHASES_UI, grid, bits, phase_index, tap_v=tap_v, discard=DISCARD)
    decoded = receiver.decide(grid[:, phase_index], tap_v).decisions
    errors = decoded[DISCARD:] != bits[DISCARD:]
    phase_errors = [
        int(np.count_nonzero(receiver.decide(volts, tap_v).decisions[DISCARD:] != bits[DISCARD:]))
        for volts in grid.T
    ]
    return {"tap_v": tap_v, "eye": asdict(eye), "error_rate": asdict(center),
            "longest_consecutive_error_burst": _longest_burst(errors), "errors_by_phase": phase_errors}


def _receiver_results(pulses: dict[str, np.ndarray], noise_v: float) -> dict:
    settings, calibration = calibrate_pulses(pulses)
    results = []
    for bit_seed, jitter_seed, noise_seed, offset in TEST_BLOCKS:
        bits = symbols(bit_seed, TEST_COUNT)
        jitter = np.clip(np.random.Generator(np.random.PCG64(jitter_seed)).normal(0, JITTER_RMS_S, len(bits)),
                         -JITTER_CLIP_S, JITTER_CLIP_S)
        noise = np.random.Generator(np.random.PCG64(noise_seed)).normal(0, noise_v, len(bits))
        for condition, perturbation in (("clean", None), ("stressed", jitter)):
            grids = {plane: _sample_grid(bits, pulse, perturbation) for plane, pulse in pulses.items()}
            if perturbation is not None:
                grids = {plane: grid + noise[:, None] - offset for plane, grid in grids.items()}
            active_phase = settings["ctle"]["phase_index"]
            results.append({
                "condition": condition, "seed": bit_seed, "symbols_sha256": _digest(bits),
                "channel": _score(grids["channel"], bits, bit_seed, settings["channel"]["phase_index"]),
                "ctle": _score(grids["ctle"], bits, bit_seed, active_phase),
                "ctle_fixed_dfe": _score(grids["ctle"], bits, bit_seed, active_phase, tap_v=FIXED_TAP_V),
                "ctle_calibrated_dfe": _score(grids["ctle"], bits, bit_seed, active_phase,
                                              calibration=calibration),
            })
    return {"calibration": {"planes": settings, "fit": asdict(calibration)}, "blocks": results}


@dataclass(frozen=True)
class PulseModel:
    qualification: dict
    pulses: dict[str, np.ndarray]


@dataclass(frozen=True)
class LinkCapture:
    manual_version: str
    noise_rms_v: float
    preregistration_sha256: str
    capture_sha256: str
    profiles: dict[str, PulseModel]


def read_capture(root: Path) -> LinkCapture:
    """Verify sealed direct captures and extract pulse kernels with their qualification."""
    prereg = root / "preregistration.json"
    registration = json.loads(prereg.read_text())
    capture_report = root / "capture.json"
    records = json.loads(capture_report.read_text())
    prereg_digest = sha256(prereg)
    manual_version = registration.get("manual_design_version", "v1")
    if manual_version not in ctle_measure.MANUAL_VERSIONS or not re.fullmatch(
        rf"link-{manual_version}-[a-f0-9]{{32}}", root.name
    ):
        raise EvidenceError("invalid manual design version or link experiment identity")
    protocol_inputs = _protocol_inputs(root / "protocol.md", manual_version)
    expected_inputs = {**protocol_inputs, **_qualifying_inputs()}
    noise_rms = registration["noise_v_rms"]
    if (registration["experiment_id"] != root.name or records["experiment_id"] != root.name
            or records["preregistration_sha256"] != prereg_digest
            or any(registration.get(key) != value for key, value in expected_inputs.items())
            or type(noise_rms) not in (float, int) or not np.isfinite(noise_rms) or noise_rms <= 0):
        raise EvidenceError("capture experiment, protocol or NumPy identity mismatch")
    registrations = set(channel.PROFILES)
    probes = (("pulse", STEPS_S[0]), ("pulse", STEPS_S[1]), ("nrz", STEPS_S[1]))
    capture_keys = [(record["profile"], record["kind"], record["maximum_step_s"]) for record in records["captures"]]
    if len(capture_keys) != len(registrations) * len(probes) or set(capture_keys) != {
        (name, kind, step) for name in registrations for kind, step in probes
    }:
        raise EvidenceError("capture report does not contain the exact probe set")
    by_profile = {}
    for name, profile in channel.PROFILES.items():
        profile_raw, failures = {}, []
        for entry in records["captures"]:
            if entry["profile"] != name:
                continue
            kind, step, run_id = entry["kind"], entry["maximum_step_s"], entry["run_id"]
            analysis = f"link-{name}-{kind}"
            if not re.fullmatch(analysis + r"-[a-f0-9]{32}", run_id):
                raise EvidenceError("invalid link run ID")
            run = root / run_id
            if sha256(run / "manifest.json") != entry["manifest_sha256"]:
                raise EvidenceError("unexpected link capture manifest hash")
            manifest = verify_evidence(run)
            witness = kind == "pulse"
            bits = np.array([1], dtype=np.int8) if witness else symbols(CHECK_SEED, CHECK_COUNT)
            stop_s = (WARMUP_UI + (PULSE_UI if witness else CHECK_COUNT + CHECK_TAIL_UI)) * UI_S
            expected = {**protocol_inputs, "noise_v_rms": noise_rms,
                        "experiment_id": root.name, "preregistration_sha256": prereg_digest,
                        "profile": name, "kind": kind, "maximum_step_s": step, "stop_s": stop_s,
                        "channel": asdict(profile), "matched_witness": witness, "columns": list(_columns(witness)),
                        "pdk": registration["pdk"], "symbols_sha256": _digest(bits),
                        "m3_report_sha256": registration["m3_report_sha256"],
                        "m4_report_sha256": registration["m4_report_sha256"]}
            if manifest["analysis"] != analysis or any(manifest["inputs"].get(k) != v for k, v in expected.items()):
                raise EvidenceError("incompatible link capture provenance")
            archived_deck = (run / "deck.cir").read_text()
            model = re.search(r'^\.lib "([^"\r\n]+)" tt$', archived_deck, flags=re.MULTILINE)
            if model is None or archived_deck != deck(profile, Path(model[1]), bits, step, stop_s, witness=witness,
                                                       manual_version=manual_version):
                raise EvidenceError("noncanonical link capture deck")
            sealed = json.loads((run / "metrics.json").read_text())
            if (manifest["execution_status"] != "completed" or sealed["measurement_status"] != "valid"
                    or sealed["physical_status"] != "passed"):
                failures.append(run_id)
                continue
            time, values = _parse(run / "raw.tsv", step, stop_s, witness)
            if _physical(time, values, manual_version)["physical_status"] != "passed":
                failures.append(run_id)
            else:
                profile_raw[kind, step] = time, values
        if failures:
            by_profile[name] = PulseModel(
                {"qualification_status": "not_run", "failed_direct_captures": failures}, {},
            )
            continue
        by_profile[name] = PulseModel(*_qualify(profile, profile_raw))
    return LinkCapture(manual_version, noise_rms, prereg_digest, sha256(capture_report), by_profile)


def measure_capture(root: Path) -> dict:
    """Recompute pulse checks and receiver metrics from sealed capture evidence."""
    capture = read_capture(root)
    by_profile = {}
    for name, model in capture.profiles.items():
        qualification = model.qualification
        if not model.pulses:
            by_profile[name] = qualification
            continue
        try:
            results = _receiver_results(model.pulses, capture.noise_rms_v)
        except (ArithmeticError, ValueError) as error:
            by_profile[name] = {**qualification, "receiver_status": "invalid", "receiver_reason": str(error)}
        else:
            status = "valid" if qualification["qualification_status"] == "passed" else "diagnostic_unqualified_pulse_model"
            by_profile[name] = {**qualification, **results, "receiver_status": status}
    result = {"experiment_id": root.name, "protocol": PROTOCOL, "scope": "nominal_spice_pulse_superposition",
              "spec_status": "not_assessed", "capture_sha256": capture.capture_sha256,
              "preregistration_sha256": capture.preregistration_sha256, "scoring_source": source_identity(),
              "profiles": by_profile}
    if capture.manual_version == "v2":
        result["manual_design_version"] = capture.manual_version
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path)
    parser.add_argument("--ctle-parent", type=Path)
    parser.add_argument("--measurement-parent", type=Path)
    parser.add_argument("--ctle-parent-sha256", help="expected manual-bridge report digest, required for v2")
    parser.add_argument("--measurement-parent-sha256", help="expected measurement report digest, required for v2")
    parser.add_argument("--manual-version", choices=tuple(ctle_measure.MANUAL_VERSIONS), default="v1",
                        help="manual design for a new capture")
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--measure-capture", type=Path, help="score an existing sealed capture")
    mode.add_argument("--capture-only", action="store_true", help="run only the direct SPICE probes")
    args = parser.parse_args()
    if args.measure_capture is None and not all((args.pdk_root, args.ctle_parent, args.measurement_parent)):
        parser.error("capture requires --pdk-root, --ctle-parent and --measurement-parent")
    if args.measure_capture is None and args.manual_version == "v2" and not all((
        args.ctle_parent_sha256, args.measurement_parent_sha256,
    )):
        parser.error("v2 capture requires --ctle-parent-sha256 and --measurement-parent-sha256")
    try:
        path = args.measure_capture or capture(args.output, args.ngspice, args.pdk_root, args.ctle_parent,
                                               args.measurement_parent, args.workers,
                                               manual_version=args.manual_version,
                                               ctle_parent_sha256=args.ctle_parent_sha256,
                                               measurement_parent_sha256=args.measurement_parent_sha256)
        if args.capture_only:
            captures = json.loads((path / "capture.json").read_text())["captures"]
            print(path)
            return 0 if all(item["physical_status"] == "passed" for item in captures) else 1
        report = measure_capture(path)
        report_path = path / f"receiver-result-{uuid4().hex}.json"
        write_json(report_path, report)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Linked receiver evidence unavailable: {error}\n")
    print(report_path)
    return 0 if all(item.get("receiver_status") == "valid" for item in report["profiles"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
