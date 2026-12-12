"""Analytical and actual Ngspice tests for the passive channel reference."""

import os
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

from research.instaequilizer import channel, spice


class ChannelTests(unittest.TestCase):
    def test_dc_reduces_to_series_resistance(self):
        for name, profile in channel.PROFILES.items():
            with self.subTest(profile=name):
                resistance = channel.SECTIONS * profile.dc_resistance_ohm
                denominator = resistance + 2 * channel.Z0_OHM
                s11, s21 = channel.scattering(profile, 0)
                self.assertAlmostEqual(s11, resistance / denominator, places=12)
                self.assertAlmostEqual(s21, 2 * channel.Z0_OHM / denominator, places=12)

    def test_analytical_response_is_passive_and_profiles_separate(self):
        for frequency in np.geomspace(channel.F_START_HZ, channel.F_END_HZ, 701):
            for name, profile in channel.PROFILES.items():
                with self.subTest(profile=name, frequency=frequency):
                    reflected, forwarded = channel.scattering(profile, frequency)
                    self.assertLessEqual(max(abs(reflected + forwarded), abs(reflected - forwarded)),
                                         1 + channel.PASSIVITY_TOLERANCE)
        better = abs(channel.scattering(channel.PROFILES["lower-loss"], channel.NYQUIST_HZ)[1])
        worse = abs(channel.scattering(channel.PROFILES["higher-loss"], channel.NYQUIST_HZ)[1])
        self.assertGreater(better, worse)
        self.assertLess(better, 1.0)

    def test_invalid_components_and_frequency(self):
        for resistance in (False, 0, -1, float("nan"), float("inf")):
            with self.subTest(resistance=resistance), self.assertRaises(ValueError):
                channel.Profile(resistance, 5, 0.25e-9)
        for frequency in (-1, float("nan"), float("inf")):
            with self.subTest(frequency=frequency), self.assertRaises(ValueError):
                channel.scattering(channel.PROFILES["lower-loss"], frequency)

    def test_real_matched_channel(self):
        executable = os.environ.get("NGSPICE_EXE") or shutil.which("ngspice")
        if not executable:
            self.skipTest("NGSPICE_EXE is unset and ngspice is absent from PATH")
        with tempfile.TemporaryDirectory() as directory:
            actual_loss = {}
            for name in channel.PROFILES:
                with self.subTest(profile=name):
                    evidence, result = channel.run(Path(directory), executable, name)
                    self.assertEqual(result["verification_status"], "passed", result)
                    self.assertEqual(result["points"], 301)
                    self.assertLess(result["max_complex_s_error"], channel.S_TOLERANCE)
                    self.assertLess(result["max_singular_value"], 1 + channel.PASSIVITY_TOLERANCE)
                    actual_loss[name] = result["insertion_loss_at_2p5_ghz_db"]
                    manifest = spice.verify_evidence(evidence)
                    self.assertEqual(manifest["inputs"]["profile"], name)
                    self.assertTrue(manifest["analysis_subprocess_attempted"])
            self.assertGreater(actual_loss["higher-loss"], actual_loss["lower-loss"])


if __name__ == "__main__":
    unittest.main()
