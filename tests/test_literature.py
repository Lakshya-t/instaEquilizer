"""Synthetic unit tests only. No circuit observations or algorithm rankings."""

import math
import unittest

from research import literature_benchmark as bench


class LiteratureTests(unittest.TestCase):
    def test_constraint_boundary(self):
        x, y = 1.5 * math.pi, math.asin(0.95)
        self.assertLess(bench.observe(x, y + 1e-10)[1], bench.LIMIT)
        self.assertGreater(bench.observe(x, y - 1e-10)[1], bench.LIMIT)
        self.assertAlmostEqual(bench.observe(x, y)[0], bench.OPTIMUM)

    def test_uniform_against_integral(self):
        p = bench.feasible_fraction(100_000)
        self.assertAlmostEqual(p, bench.feasible_fraction(200_000), delta=1e-7)
        self.assertAlmostEqual(p, 0.0176761, delta=1e-6)
        q = (1 - p) ** 30
        counts = bench.uniform_counts()
        self.assertEqual(len(counts), 1000)
        self.assertEqual(counts.count(0), 568)
        self.assertAlmostEqual(counts.count(0) / len(counts), q,
                               delta=5 * math.sqrt(q * (1 - q) / len(counts)))

    def test_adapted_constrained_ei(self):
        values = bench.constrained_ei()
        self.assertEqual(len(values), 30)
        valid = [v for v, c in values if c <= bench.LIMIT]
        self.assertEqual(len(valid), 5)
        self.assertGreaterEqual(min(valid), bench.OPTIMUM)
        self.assertAlmostEqual(min(valid), 0.3000767424358992)
