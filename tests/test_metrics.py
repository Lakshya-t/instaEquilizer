"""Synthetic T07–T10 fixtures and the real Ngspice resistor noise integration check."""

import math
import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from research.instaequilizer.ctle_measure import run_thermal_reference
from research.instaequilizer.metrics import PSD_UNITS, NoiseSweep, integrate_noise, measure_hd3
from research.instaequilizer.spice import EvidenceError, verify_evidence


def synthetic_waveform(frequency_hz: float, ratio: float) -> tuple[np.ndarray, np.ndarray]:
    phase = np.linspace(0, 33, 33 * 180 + 1)
    phase += np.sin(phase * 97) * 0.0007
    output = 0.02 + 0.2 * (np.sin(2 * np.pi * phase) + ratio * np.sin(6 * np.pi * phase + 0.5))
    return phase / frequency_hz, output


class HarmonicTests(unittest.TestCase):
    def test_t07_known_third_harmonic_at_both_frequencies(self):
        for frequency in (1e8, 2.5e9):
            with self.subTest(frequency=frequency):
                times, signal = synthetic_waveform(frequency, 0.01)
                result = measure_hd3(times, signal, frequency)
                self.assertAlmostEqual(result["hd3_dbc"], -40, delta=0.5)
                self.assertAlmostEqual(result["fundamental_v_peak"], 0.2, delta=1e-8)

    def test_t08_irregular_grid_resolves_failing_distortion(self):
        frequency = 2.5e9
        times, signal = synthetic_waveform(frequency, 0.1)
        measured = measure_hd3(times, signal, frequency)["hd3_dbc"]
        self.assertAlmostEqual(measured, -20, delta=0.5)
        self.assertGreaterEqual(measured, -30)

    def test_t08_missing_band_and_unresolved_third_fail(self):
        frequency = 2.5e9
        times, signal = synthetic_waveform(frequency, 0.1)
        with self.assertRaisesRegex(EvidenceError, "sampling gap"):
            keep = (times < 19 / frequency) | (times > 20 / frequency)
            measure_hd3(times[keep], signal[keep], frequency)
        with self.assertRaisesRegex(EvidenceError, "insufficient samples"):
            measure_hd3(times[::70], signal[::70], frequency)
        with self.assertRaisesRegex(EvidenceError, "missing harmonic window coverage"):
            measure_hd3(times[:1000], signal[:1000], frequency)
        pure_times, pure_signal = synthetic_waveform(frequency, 0)
        with self.assertRaisesRegex(EvidenceError, "unresolved"):
            measure_hd3(pure_times, pure_signal, frequency)

    def test_t08_instability_and_wrong_input_amplitude_fail(self):
        frequency = 2.5e9
        times, early_signal = synthetic_waveform(frequency, 0.1)
        _, late_signal = synthetic_waveform(frequency, 0.01)
        drifting = np.where(times < 24 / frequency, early_signal, late_signal)
        with self.assertRaisesRegex(EvidenceError, "windows disagree"):
            measure_hd3(times, drifting, frequency)
        differential_input = 0.1 * np.sin(2 * np.pi * frequency * times)
        result = measure_hd3(times, early_signal, frequency,
                             input_voltage_v=differential_input, expected_input_v_peak=0.1)
        self.assertAlmostEqual(result["input_fundamental_v_peak"], 0.1, delta=1e-8)
        with self.assertRaisesRegex(EvidenceError, "declared sinusoid"):
            measure_hd3(times, early_signal, frequency,
                        input_voltage_v=differential_input, expected_input_v_peak=0.2)

    def test_hd3_nonfinite_and_duplicate_samples(self):
        frequency = 2.5e9
        times, signal = synthetic_waveform(frequency, 0.1)
        signal[100] = np.nan
        with self.assertRaisesRegex(EvidenceError, "output requires a nonempty finite vector"):
            measure_hd3(times, signal, frequency)
        times[50] = times[49]
        with self.assertRaisesRegex(EvidenceError, "strictly increasing"):
            measure_hd3(times, signal, frequency)


class NoiseTests(unittest.TestCase):
    def setUp(self):
        self.sweep = NoiseSweep(1e3, 1e6, 100, 1.1e3, 0.98e6)
        self.frequency = self.sweep.grid()
        self.input_psd = np.full(self.frequency.shape, 4e-20)
        self.gain = np.full(self.frequency.shape, 2.0)
        self.output_psd = self.input_psd * self.gain**2

    def measure(self, **changes):
        values = {"frequency_hz": self.frequency, "input_psd_v2_hz": self.input_psd,
                  "output_psd_v2_hz": self.output_psd, "gain_magnitude": self.gain,
                  "sweep": self.sweep, "units": PSD_UNITS}
        return integrate_noise(**{**values, **changes})

    def test_t09_known_constant_psd_and_differential_gain(self):
        result = self.measure()
        expected_input = math.sqrt(4e-20 * (0.98e6 - 1.1e3))
        self.assertAlmostEqual(result["input_noise_v_rms"], expected_input, delta=1e-14)
        self.assertAlmostEqual(result["output_noise_v_rms"], 2 * expected_input, delta=1e-14)
        self.assertAlmostEqual(result["max_transfer_relative_error"], 0, delta=1e-14)

    def test_t10_nonfinite_and_negative_psd_fail_at_either_plane(self):
        for plane in ("input_psd_v2_hz", "output_psd_v2_hz"):
            for bad, message in ((np.nan, "finite vector"), (np.inf, "finite vector"), (-1, "negative noise")):
                with self.subTest(plane=plane, bad=bad):
                    spectrum = self.input_psd.copy() if plane == "input_psd_v2_hz" else self.output_psd.copy()
                    spectrum[-1] = bad
                    with self.assertRaisesRegex(EvidenceError, message):
                        self.measure(**{plane: spectrum})

    def test_t10_zero_or_uncovered_band_and_wrong_units_fail(self):
        for stop in (self.sweep.band_start_hz, 1e7):
            with self.subTest(stop=stop), self.assertRaisesRegex(EvidenceError, "integration band"):
                self.measure(sweep=replace(self.sweep, band_stop_hz=stop))
        with self.assertRaisesRegex(EvidenceError, "insufficient noise points"):
            self.measure(sweep=replace(self.sweep, band_stop_hz=self.sweep.band_start_hz + 1))
        with self.assertRaisesRegex(EvidenceError, r"V\^2/Hz"):
            self.measure(units="V/sqrt(Hz)")

    def test_t10_incomplete_duplicate_or_miscalibrated_data_fail(self):
        with self.assertRaisesRegex(EvidenceError, "truncated"):
            self.measure(frequency_hz=self.frequency[:-1])
        with self.assertRaisesRegex(EvidenceError, "incomplete"):
            self.measure(input_psd_v2_hz=self.input_psd[:-1])
        duplicate = self.frequency.copy()
        duplicate[25] = duplicate[24]
        with self.assertRaisesRegex(EvidenceError, "strictly increasing"):
            self.measure(frequency_hz=duplicate)
        with self.assertRaisesRegex(EvidenceError, "disagree with differential AC"):
            self.measure(gain_magnitude=0.5 * self.gain)
        with self.assertRaisesRegex(EvidenceError, "no positive power"):
            self.measure(input_psd_v2_hz=self.input_psd * 0, output_psd_v2_hz=self.output_psd * 0)

    @unittest.skipUnless(os.environ.get("NGSPICE_EXE") or shutil.which("ngspice"), "real Ngspice unavailable")
    def test_t09_real_resistor_thermal_noise(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_thermal_reference(Path(directory), os.environ.get("NGSPICE_EXE", "ngspice"))
            self.assertEqual(result["ac_calibration"]["measurement_status"], "valid", result)
            self.assertEqual(result["noise"]["known_answer_status"], "passed", result)
            ac_run = Path(result["ac_calibration"]["evidence"])
            noise_run = Path(result["noise"]["evidence"])
            self.assertEqual(verify_evidence(noise_run)["inputs"]["ac_calibration_run"], ac_run.name)
            self.assertEqual(verify_evidence(ac_run)["execution_status"], "completed")
