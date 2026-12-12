"""Synthetic fixtures for the manual bias revision's scope and status checks."""

import unittest
from dataclasses import asdict, replace
from pathlib import Path

from research.instaequilizer import bias_revision as revision
from research.instaequilizer.ctle import REFERENCE, Corner, deck


class BiasRevisionTests(unittest.TestCase):
    def setUp(self):
        self.runs = [
            {"corner": asdict(c), "analyses": {
                name: {"run_id": f"fixture-{i}-{name}", "execution_status": "completed",
                       "measurement_status": "valid",
                       "physical_status": "not_run" if name == "ac" else "passed"}
                for name in ("op", "ac", "tran")
            }} for i, c in enumerate(revision.CORNERS)
        ]

    def test_identical_decks_except_fixture_common_mode(self):
        self.assertEqual(REFERENCE.vcm_v, 1.2)
        self.assertEqual(revision.REVISED, replace(REFERENCE, vcm_v=1.3))
        for analysis in revision.ANALYSES:
            args = (Corner(), Path("/library"), analysis)
            old = deck(REFERENCE, *args)
            self.assertIn("Vcm cm 0 DC 1.2\n", old)
            self.assertEqual(deck(revision.REVISED, *args),
                             old.replace("Vcm cm 0 DC 1.2\n", "Vcm cm 0 DC 1.3\n"))

    def test_exact_targeted_subset(self):
        self.assertEqual(set(revision.CORNERS), {
            Corner(), Corner("ss", 1.8, 125), Corner("ss", 1.89, 125),
            Corner("fs", 1.71, 125), Corner("fs", 1.8, 125), Corner("fs", 1.89, 125),
        })
        self.assertTrue(revision.screen_met(self.runs))
        self.assertFalse(revision.screen_met(self.runs[:-1]))
        self.assertFalse(revision.screen_met(self.runs[:-1] + [self.runs[0]]))
        del self.runs[-1]["analyses"]["tran"]
        self.assertFalse(revision.screen_met(self.runs))

    def test_single_failed_or_reused_run_blocks_screen(self):
        for analysis, key, fault in (
            ("op", "physical_status", "failed"), ("tran", "physical_status", "failed"),
            ("ac", "measurement_status", "invalid"), ("ac", "execution_status", "failed"),
            ("op", "run_id", "fixture-0-op"),
        ):
            with self.subTest(analysis=analysis, key=key):
                result = self.runs[-1]["analyses"][analysis]
                original = result[key]
                result[key] = fault
                self.assertFalse(revision.screen_met(self.runs))
                result[key] = original
