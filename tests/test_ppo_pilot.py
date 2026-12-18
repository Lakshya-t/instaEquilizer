"""Known-answer integration checks using the frozen screen and synthetic case data."""

import itertools
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from research.audit.check_ppo_pilot import replay_policy
from research.instaequilizer.evaluator import AnalysisOutcome, Evaluator
from research.instaequilizer.ppo import PPO
from research.instaequilizer.ppo_pilot import load_pilot, run_policy
from research.instaequilizer.spice import sha256


class PPOPilotTests(unittest.TestCase):
    def _run_arm(self, directory, method, *, feasible_search=True):
        config, baseline, spec, space, budgets = load_pilot(method)
        calls = itertools.count()

        def fixture(design, corner, analysis):
            call = next(calls)
            candidate = call // 4
            training = candidate < budgets["training"].requests
            power = (1 + (corner.process == "fs")) * design.rb_ohm * 1e-7
            boost = 2.0 if (training and candidate == 1) or (not training and not feasible_search) else 4.0
            physical = ("failed" if training and candidate == 2 else "passed") if analysis == "op" else "not_applicable"
            return AnalysisOutcome(
                corner, analysis, "completed", "valid", physical,
                {"op_power_w": power} if analysis == "op"
                else {"boost_db": boost, "peak_hz": 1.5e9, "nyquist_db": 1.0},
                f"synthetic-{call}", "a" * 64, "verified", 1,
            )

        path = directory / "ledger.jsonl"
        evaluator = Evaluator(path, spec, budgets, method=method, seed=baseline["seed"],
                              pdk_sha256="b" * 64, tool_sha256="c" * 64, synthetic_runner=fixture)
        result = run_policy(directory, evaluator, space, config)
        ledger = [json.loads(row) for row in path.read_text().splitlines()]
        return config, result, ledger

    def test_training_and_search_budgets_checkpoints_and_paired_noise(self):
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            trained_dir, control_dir = directory / "trained", directory / "control"
            trained_dir.mkdir()
            control_dir.mkdir()
            config, trained, trained_ledger = self._run_arm(trained_dir, "ppo")
            _, control, control_ledger = self._run_arm(control_dir, "untrained")
            for result, ledger, root, expected_training in (
                (trained, trained_ledger, trained_dir, 16),
                (control, control_ledger, control_dir, 0),
            ):
                self.assertEqual(ledger[0]["mode"], "synthetic")
                self.assertEqual(result["costs"]["training"].get("analysis_attempts", 0), expected_training)
                self.assertEqual(result["costs"]["search"]["analysis_attempts"], 24)
                self.assertEqual(result["costs"]["validation"]["analysis_attempts"], 4)
                self.assertEqual(result["simulator_validation"]["assessment"]["status"], "feasible")
                self.assertEqual(result["training_sha256"], sha256(root / "training.json"))
                for checkpoint in result["checkpoints"].values():
                    self.assertEqual(checkpoint["sha256"], sha256(root / checkpoint["path"]))
                winner = min(result["search"]["observations"],
                             key=lambda row: row["receipt"]["assessment"]["worst_objective"])
                self.assertEqual(result["search"]["best"], winner)
                validation = [row for row in ledger if row["event"] == "request" and row["phase"] == "validation"]
                self.assertEqual(validation[0]["proposal"]["parent_request"], winner["receipt"]["request"])
                self.assertEqual(validation[0]["proposal"]["checkpoint_sha256"],
                                 result["checkpoints"]["deployment"]["sha256"])
            self.assertEqual(trained["checkpoints"]["initial"], control["checkpoints"]["initial"])
            self.assertNotEqual(trained["checkpoints"]["deployment"], control["checkpoints"]["deployment"])
            self.assertEqual(control["checkpoints"]["initial"]["sha256"], control["checkpoints"]["deployment"]["sha256"])
            self.assertEqual(trained["training_updates"], 1)
            self.assertEqual(control["training_updates"], 0)

            serialized = json.loads((trained_dir / "training.json").read_text())
            self.assertEqual([row["request"] for row in serialized], [1, 2, 3, 4])
            rewards = [row["transition"]["reward"] for row in serialized]
            assessments = {row["request"]: row["assessment"] for row in trained_ledger
                           if row["event"] == "assessment" and row["phase"] == "training"}
            for index in (0, 3):
                watts = assessments[index + 1]["worst_objective"]
                self.assertAlmostEqual(rewards[index], 1 + 1 / (1 + watts / 0.005))
            self.assertEqual(rewards[1:3], [0.0, -1.0])
            self.assertEqual(json.loads((control_dir / "training.json").read_text()), [])
            self.assertEqual(replay_policy(trained_dir, {"method": "ppo", **trained}, trained_ledger)["initial"],
                             replay_policy(control_dir, {"method": "untrained", **control}, control_ledger)["initial"])
            request = next(row for row in trained_ledger if row["event"] == "request")
            request["proposal"]["action"][0] = 0.0
            with self.assertRaisesRegex(ValueError, "proposal did not replay"):
                replay_policy(trained_dir, {"method": "ppo", **trained}, trained_ledger)

            trained_policy = PPO.from_checkpoint((trained_dir / "checkpoint-deployment.json").read_bytes(),
                                                  sampling_seed=config["deployment_seed"])
            control_policy = PPO.from_checkpoint((control_dir / "checkpoint-deployment.json").read_bytes(),
                                                  sampling_seed=config["deployment_seed"])
            trained_actor = np.asarray(json.loads(trained_policy.checkpoint_bytes)["actor"])
            for learned, initial in zip(trained["search"]["observations"], control["search"]["observations"], strict=True):
                trained_sample = trained_policy.sample((0.0,))
                control_sample = control_policy.sample((0.0,))
                self.assertEqual(learned["proposal"]["action"], trained_sample.point)
                self.assertEqual(initial["proposal"]["action"], control_sample.point)
                self.assertEqual(learned["proposal"]["origin"], "ppo_action")
                self.assertEqual(initial["proposal"]["origin"], "untrained_action")
                np.testing.assert_allclose(np.subtract(trained_sample.latent, control_sample.latent),
                                           trained_actor[0], rtol=0, atol=1e-15)

    def test_missing_feasible_result_keeps_all_search_failures_and_skips_validation(self):
        with tempfile.TemporaryDirectory() as scratch:
            _, report, ledger = self._run_arm(Path(scratch), "untrained", feasible_search=False)
        self.assertEqual(report["search_status"], "no_feasible_candidate_observed")
        self.assertIsNone(report["simulator_validation"])
        self.assertEqual(report["costs"]["search"]["assessment_infeasible"], 6)
        self.assertFalse(any(row.get("phase") == "validation" for row in ledger))
