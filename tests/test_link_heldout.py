"""Known-answer and legacy cross-checks for the extended pulse replay."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from research.instaequilizer import link, link_heldout
from research.instaequilizer.spice import EvidenceError


class HeldoutTests(unittest.TestCase):
    def test_fixed_phase_sampling_matches_legacy_overlap_add(self):
        bits = link.symbols(289, 141)
        pulse = np.random.Generator(np.random.PCG64(290)).uniform(
            -0.1, 0.1, link.PULSE_UI * link.SAMPLES_PER_UI,
        )
        jitter = np.resize([-link.JITTER_CLIP_S, -1.37e-12, 0, 4.99e-12, link.JITTER_CLIP_S], bits.size)
        for perturbation in (None, jitter):
            dense = link._sample_grid(bits, pulse, perturbation)
            for index, phase in enumerate(link.PHASES_UI):
                with self.subTest(phase=phase, stressed=perturbation is not None):
                    np.testing.assert_array_equal(
                        link_heldout.sample_phase(bits, pulse, phase, perturbation), dense[:, index],
                    )

    def test_reject_malformed_pulse_and_jitter_and_wrong_archive(self):
        bits = np.array([-1, 1], dtype=np.int8)
        pulse = np.zeros(link.PULSE_UI * link.SAMPLES_PER_UI)
        with self.assertRaisesRegex(EvidenceError, "pulse kernel"):
            link_heldout.sample_phase(bits, pulse[:-1], 0.5)
        with self.assertRaisesRegex(EvidenceError, "jitter"):
            link_heldout.sample_phase(bits, pulse, 0.5, np.array([0.0, np.nan]))
        with TemporaryDirectory() as folder:
            archive = Path(folder) / "different.zip"
            archive.write_bytes(b"different bytes")
            with self.assertRaisesRegex(EvidenceError, "registered SHA-256"):
                link_heldout.replay(archive)

    def test_burst_count_and_offset_strata_for_known_errors(self):
        bits = np.tile(np.array([1, -1], dtype=np.int8), 64)
        samples = 0.2 * bits
        samples[[0, 64, 65, 67, 125, 126, 127]] *= -1
        scored = link_heldout._score(samples, bits, 0.75, 0.0)
        clean = link_heldout._score(0.2 * bits, bits, 0.75, 0.0)
        self.assertEqual(scored["errors"], 6)
        self.assertEqual(scored["error_burst_counts_by_length"], {1: 1, 2: 1, 3: 1})
        self.assertEqual(scored["longest_consecutive_error_burst"], 3)
        self.assertAlmostEqual(clean["eye_height_v"], 0.4)
        blocks = [
            {"offset_v": offset, "profiles": {"profile": {"stressed": {"ctle": record}}}}
            for offset, record in ((0.002, scored), (-0.002, clean), (0.002, scored), (-0.002, clean))
        ]
        summary = link_heldout._summarize(blocks, "profile", "stressed", "ctle")
        self.assertEqual(summary["error_burst_counts_by_length"], {1: 2, 2: 2, 3: 2})
        rate = summary["symbol_error_rate_assuming_independent_identical_symbols"]
        self.assertEqual((rate["errors"], rate["symbols"]), (12, 256))
        negative, positive = summary["block_any_error_by_offset"]
        self.assertEqual((negative["offset_v"], negative["blocks_with_error"]), (-0.002, 0))
        self.assertAlmostEqual(negative["zero_event_upper_95_assuming_independent_identical_blocks"],
                               1 - 0.05 ** 0.5)
        self.assertEqual((positive["offset_v"], positive["blocks_with_error"]), (0.002, 2))
        self.assertIsNone(positive["zero_event_upper_95_assuming_independent_identical_blocks"])


if __name__ == "__main__":
    unittest.main()
