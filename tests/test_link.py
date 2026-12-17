"""Known-answer and negative fixtures for the linked waveform evaluator."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from research.instaequilizer import channel, ctle_measure, link, receiver
from research.instaequilizer.spice import EvidenceError


class LinkTests(unittest.TestCase):
    def test_nrz_transition_is_sum_of_signed_ui_pulses(self):
        bits = np.array([-1, 1, 1, -1], dtype=np.int8)
        times, voltage = link.excitation(bits)
        pulse_t, pulse_v = link.excitation(np.array([1], dtype=np.int8))
        stop_s = (link.WARMUP_UI + len(bits) + 2) * link.UI_S
        grid = np.linspace(0, stop_s, 1000)
        expected = sum(bit * np.interp(grid - index * link.UI_S, pulse_t, pulse_v)
                       for index, bit in enumerate(bits))
        np.testing.assert_allclose(np.interp(grid, times, voltage), expected, atol=1e-14)

    def test_overlap_add_is_causal_and_rejects_invalid_kernel(self):
        samples = link.SAMPLES_PER_UI
        pulse = np.zeros(link.PULSE_UI * samples)
        pulse[0], pulse[samples], pulse[-1] = 0.6, 0.2, 0.1
        bits = np.array([1, -1, 1], dtype=np.int8)
        impulses = np.zeros((len(bits) - 1) * samples + 1)
        impulses[::samples] = bits
        reference = np.convolve(impulses, pulse)
        observed = link.synthesize(bits, pulse)
        np.testing.assert_allclose(observed[:reference.size], reference, atol=1e-15)
        np.testing.assert_array_equal(observed[reference.size:], 0)
        pulse[0] = np.nan
        with self.assertRaises(EvidenceError):
            link.synthesize(bits, pulse)
        with self.assertRaises(EvidenceError):
            link.synthesize(bits, np.ones(8))

    def test_recursion_rejects_calibration_stream_reuse_in_link_score(self):
        bits = link.symbols(link.CAL_SEED, link.CAL_COUNT)
        clean = np.broadcast_to(0.1 * bits[:, None], (len(bits), len(link.PHASES_UI)))
        calibration = receiver.calibrate(clean[:, 8], bits, f"pcg64:{link.CAL_SEED}",
                                         link.TAPS_V, 0.1, link.DISCARD)
        with self.assertRaisesRegex(ValueError, "independent"):
            link._score(clean, bits, link.CAL_SEED, 8, calibration=calibration)
        self.assertEqual(link._longest_burst(np.array([True, False, True, True, False, True])), 2)
        self.assertEqual(link._longest_burst(np.array([False, False])), 0)

    def test_canonical_loading_observes_the_same_channel_and_ctle(self):
        netlist = link.deck(channel.PROFILES["lower-loss"], Path("/model/sky130.lib.spice"),
                            np.array([1], dtype=np.int8), link.STEPS_S[-1], 4.2e-9, witness=True)
        for side in "pn":
            self.assertIn(f"Rsrc_link{side} tx{side} link{side}_in 50.0", netlist)
            self.assertIn(f"Rterm_link{side} in{side} cm 50.0", netlist)
            self.assertIn(f"Rterm_witness{side} w{side} cm 50.0", netlist)
            self.assertIn(f"Vgq{side} in{side} gq{side} 0", netlist)
            self.assertIn(f"Cl{side} out{side} 0 2.5e-13", netlist)
        self.assertIn("let witness_v = v(wp)-v(wn)", netlist)

    def test_v2_changes_only_the_matched_common_mode_fixture(self):
        args = (channel.PROFILES["lower-loss"], Path("/model/sky130.lib.spice"),
                np.array([1], dtype=np.int8), link.STEPS_S[-1], 4.2e-9)
        v1 = link.deck(*args, witness=True)
        v2 = link.deck(*args, witness=True, manual_version="v2")
        self.assertIn("Vcm cm 0 1.3\n", v2)
        self.assertEqual(v1, v2.replace("Vcm cm 0 1.3\n", "Vcm cm 0 1.2\n"))

    def test_v2_fails_closed_on_missing_or_wrong_parent_digest(self):
        with TemporaryDirectory() as directory:
            report = Path(directory) / "report.json"
            report.write_text("{}")
            for digest in (None, "0" * 64):
                with self.subTest(digest=digest), self.assertRaisesRegex(EvidenceError, "digest"):
                    ctle_measure._verify_ctle_parent(report, {}, Path("/model"), manual_version="v2",
                                                     expected_sha256=digest)


if __name__ == "__main__":
    unittest.main()
