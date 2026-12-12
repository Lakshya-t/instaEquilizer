"""Synthetic known-answer receiver fixtures for T16 and T17."""

import unittest

import numpy as np

from research.instaequilizer import receiver


class ReceiverTests(unittest.TestCase):
    def test_t17_recursive_decision_and_error_propagation(self):
        samples = [0.05, 0.10, -0.10, 0.40]
        detected = receiver.decide(samples, 0.20)
        np.testing.assert_allclose(detected.corrected_v, [0.05, -0.10, 0.10, 0.20])
        np.testing.assert_array_equal(detected.decisions, [1, -1, 1, 1])
        np.testing.assert_array_equal(detected.feedback, [0, 1, -1, 1])

        # Reversing the first decision changes the next two decisions.
        initial_error = receiver.decide([-0.05, *samples[1:]], 0.20)
        np.testing.assert_array_equal(initial_error.decisions, [-1, 1, -1, 1])
        np.testing.assert_array_equal(initial_error.feedback, [0, -1, 1, -1])
        self.assertEqual(receiver.decide([0.0], 0).decisions[0], 1)

    def test_calibration_recovery_and_held_out_evaluation(self):
        training = np.random.default_rng(472).choice([-1, 1], size=32)
        testing = np.random.default_rng(960).choice([-1, 1], size=64)

        def planted_postcursor(symbols):
            return 0.20 * symbols + 0.30 * np.r_[0, symbols[:-1]]

        samples = planted_postcursor(training)
        calibration = receiver.calibrate(samples, training, "cal-472", [0, 0.2, 0.3, 0.4], 0.2)
        self.assertEqual(calibration.tap_v, 0.3)
        self.assertLess(calibration.mean_square_v2, 1e-30)
        self.assertEqual(calibration.samples_scored, 31)

        test_samples = planted_postcursor(testing)
        fixed = receiver.evaluate(test_samples, testing, "test-960", tap_v=0.0, discard=4)
        fitted = receiver.evaluate(test_samples, testing, "test-960", calibration=calibration, discard=4)
        inverted = receiver.evaluate(-test_samples, testing, "test-960", calibration=calibration,
                                    discard=4, polarity=-1)
        self.assertGreater(fixed.errors, 0)
        self.assertEqual(fitted.errors, 0)
        self.assertEqual(fitted, inverted)
        self.assertEqual(fitted.symbols, 60)
        with self.assertRaisesRegex(ValueError, "must be independent"):
            receiver.evaluate(samples, training, "renamed-calibration", calibration=calibration)
        with self.assertRaisesRegex(ValueError, "must be independent"):
            receiver.evaluate(test_samples, testing, "cal-472", calibration=calibration)

    def test_t16_eye_open_closed_shifted_and_inverted(self):
        labels = np.tile([-1, 1], 10)
        phases = [0.0, 0.25, 0.5, 0.75, 0.9]
        amplitude = [-0.1, 0.2, 0.3, 0.2, -0.1]
        waveforms = np.outer(labels, amplitude)
        eye = receiver.measure_eye(phases, waveforms, labels, 2, discard=2)
        self.assertAlmostEqual(eye.height_v, 0.6)
        self.assertAlmostEqual(eye.width_ui, 0.5)
        self.assertEqual(eye.symbols, 18)
        self.assertEqual(receiver.measure_eye(phases, -waveforms, labels, 2, discard=2, polarity=-1), eye)
        displaced = receiver.measure_eye(phases, waveforms, labels, 0)
        self.assertEqual(displaced.height_v, 0)
        self.assertEqual(displaced.width_ui, 0)
        closed = receiver.measure_eye(phases, np.zeros_like(waveforms), labels, 2)
        self.assertEqual(closed.height_v, 0)
        with self.assertRaisesRegex(ValueError, "eight scored symbols"):
            receiver.measure_eye(phases, waveforms[:14], labels[:14], 2)

    def test_error_rate_counts_and_exact_zero_error_bound(self):
        empty_errors = receiver.error_rate(0, 10_000)
        self.assertEqual(empty_errors.observed, 0)
        self.assertAlmostEqual(empty_errors.wilson_lower_95, 0)
        self.assertAlmostEqual((1 - empty_errors.zero_error_upper_95) ** 10_000, 0.05, places=12)
        observed = receiver.error_rate(23, 100)
        self.assertEqual(observed.observed, 0.23)
        self.assertLess(observed.wilson_lower_95, observed.observed)
        self.assertGreater(observed.wilson_upper_95, observed.observed)
        self.assertIsNone(observed.zero_error_upper_95)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            receiver.decide([0.1, float("nan")], 0)
        with self.assertRaises(ValueError):
            receiver.decide([0.1, -0.1], float("inf"))
        with self.assertRaises(ValueError):
            receiver.evaluate([0.1, -0.1], [1, 0], "test", tap_v=0)
        with self.assertRaisesRegex(ValueError, "startup discard"):
            receiver.evaluate([0.1, -0.1], [1, -1], "test", tap_v=0, discard=2)
        with self.assertRaisesRegex(ValueError, "exactly one"):
            receiver.evaluate([0.1, -0.1], [1, -1], "test")
        with self.assertRaisesRegex(ValueError, "unique and sorted"):
            receiver.calibrate([0.1, -0.1, 0.1], [1, -1, 1], "cal", [0.1, 0.1], 0.1)
        with self.assertRaises(ValueError):
            receiver.error_rate(11, 10)


if __name__ == "__main__":
    unittest.main()
