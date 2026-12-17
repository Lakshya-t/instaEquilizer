"""Check the integration pilot's dispatch and prerequisite boundary with fixtures."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research.instaequilizer import bias_pilot
from research.instaequilizer.ctle import Design
from research.instaequilizer.evaluator import AnalysisOutcome, Budget, Evaluator
from research.instaequilizer.proposals import SearchSpace
from research.instaequilizer.spec import EvaluationSpec
from research.instaequilizer.spice import EvidenceError, sha256


class PilotTests(unittest.TestCase):
    def test_dispatch_uses_preregistered_budget_and_shared_ledger(self):
        config = json.loads(bias_pilot.CONFIG_PATH.read_text())
        spec = EvaluationSpec.from_mapping(config["spec"])
        space = SearchSpace(Design(**config["lower"]), Design(**config["upper"]))
        cost = len(spec.analyses) * len(spec.corners)
        for method in bias_pilot.METHODS:
            count = 0

            def fixture(design, corner, analysis):
                nonlocal count
                count += 1
                metrics = {"op_power_w": 0.004 + (design.rb_ohm - 5400)**2 * 1e-10}
                if analysis == "ac":
                    metrics = {"boost_db": 3.3, "peak_hz": 1.6e9, "nyquist_db": 1.0}
                return AnalysisOutcome(corner, analysis, "completed", "valid",
                                       "passed" if analysis == "op" else "not_applicable",
                                       metrics, f"fixture-{count}", "0"*64, "verified", 1)

            with self.subTest(method=method), tempfile.TemporaryDirectory() as temporary:
                cap = config["search_requests"][method]
                root = Path(temporary)
                evaluator = Evaluator(root / "ledger.jsonl", spec,
                                      {"training": Budget(0, 0), "search": Budget(cap, cap * cost),
                                       "validation": Budget(1, cost)},
                                      method=method, seed=config["seed"], pdk_sha256="1"*64,
                                      tool_sha256="2"*64, synthetic_runner=fixture)
                result = bias_pilot.search_method(evaluator, space, config)
                self.assertEqual(len(result.observations), cap)
                self.assertIsNotNone(result.best)
                self.assertEqual(result.best.receipt.assessment.release_status, "not_assessed")
                self.assertEqual(count, evaluator.costs()["search"]["analysis_attempts"])
                self.assertLessEqual(count, cap * cost)

    def test_receiver_gate_rejects_wrong_version_and_changed_measurement(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = directory / "receiver.json"
            path.write_text('{"manual_design_version":"v1"}')
            with self.assertRaisesRegex(EvidenceError, "revised-bias"):
                bias_pilot.verified_receiver(path, sha256(path), "valid-lock")
            payload = {"manual_design_version": "v2", "experiment_id": "fixture",
                       "profiles": {"higher-loss": {"receiver_status": "valid"},
                                    "lower-loss": {"receiver_status": "valid"}},
                       "scoring_source": {"commit": "initial"}}
            path.write_text(json.dumps(payload))
            (directory / "preregistration.json").write_text('{"pdk":{"lock_sha256":"valid-lock"}}')
            with patch.object(bias_pilot, "measure_capture",
                              return_value={**payload, "scoring_source": {"commit": "replay"}}):
                self.assertEqual(bias_pilot.verified_receiver(path, sha256(path), "valid-lock")
                                 ["experiment_id"], "fixture")
            with patch.object(bias_pilot, "measure_capture", return_value={**payload, "profiles": {}}):
                with self.assertRaisesRegex(EvidenceError, "remeasurement"):
                    bias_pilot.verified_receiver(path, sha256(path), "valid-lock")
