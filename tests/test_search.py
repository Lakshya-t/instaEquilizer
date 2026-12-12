"""Known-answer synthetic optimizer tests. No simulated circuit measurements."""

import hashlib
import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from research.instaequilizer.ctle import REFERENCE, Corner
from research.instaequilizer.evaluator import AnalysisOutcome, Budget, Evaluator, Proposal
from research.instaequilizer.proposals import SearchSpace
from research.instaequilizer.search import _gp, bayesian_optimization, differential_evolution
from research.instaequilizer.spec import EvaluationSpec

CORNERS = Corner(), Corner("ss", 1.71, 125)
METHODS = {"de": differential_evolution, "bo": bayesian_optimization}


def optimum_loss(design):
    bank = (design.pair_units - 6) / 4
    resistance = (design.rd_ohm - 300) / 100
    return (bank - 0.5) ** 2 + (resistance - 0.6) ** 2


class SyntheticSearchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.space = SearchSpace(replace(REFERENCE, pair_units=6, rd_ohm=300),
                                 replace(REFERENCE, pair_units=10, rd_ohm=400))

    def evaluator(self, name, requests, analyses, *, model="quadratic", direction="minimize", tag="fixture"):
        spec = EvaluationSpec.from_mapping({
            "data_rate_bps": 5e9,
            "corners": [asdict(corner) for corner in CORNERS],
            "analyses": ["op", "ac"],
            "limits": {"op_power_w": {"max": 0.01}},
            "objective": {"metric": "nyquist_db", "direction": direction},
        })
        calls = []

        def observe(design, corner, analysis):
            calls.append((design, corner, analysis))
            run = f"synthetic-{tag}-{name}-{len(calls)}"
            hot = corner == CORNERS[1]
            infeasible = hot and (model == "infeasible" or (model == "quadratic" and design.rd_ohm < 312.5))
            failed = hot and (model == "invalid" or (model == "quadratic" and design.rd_ohm >= 387.5))
            worst_loss = -999.0 if infeasible or failed else optimum_loss(design)
            loss = worst_loss - (0 if hot else 0.1)
            metrics = ({"op_power_w": 0.02 if infeasible else 0.004} if analysis == "op" else
                       {"nyquist_db": loss if direction == "minimize" else -loss})
            execution = "failed" if failed and analysis == "ac" else "completed"
            return AnalysisOutcome(corner, analysis, execution, "valid",
                                   "passed" if analysis == "op" else "not_applicable", metrics, run,
                                   hashlib.sha256(run.encode()).hexdigest(), "verified", 1)

        ledger = self.root / f"{tag}-{name}.jsonl"
        evaluator = Evaluator(ledger, spec, {"training": Budget(0, 0), "search": Budget(requests, analyses),
                                             "validation": Budget(1, 4)},
                              method=name, seed=4101, pdk_sha256="1" * 64, tool_sha256="2" * 64,
                              synthetic_runner=observe)
        return evaluator, calls, ledger

    def test_both_methods_share_initialization_and_find_feasible_known_quadratic_solution(self):
        initial = {}
        known_optimum = replace(REFERENCE, pair_units=8, rd_ohm=360)
        self.assertEqual(optimum_loss(known_optimum), 0)
        for name, run in METHODS.items():
            with self.subTest(name=name):
                evaluator, calls, ledger = self.evaluator(name, 24, 96)
                result = run(evaluator, self.space)
                initial[name] = [row.proposal.design for row in result.observations[:8]]
                self.assertEqual(len(result.observations), 24)
                self.assertEqual({row.proposal.origin for row in result.observations}, {name})
                self.assertTrue(all(self.space.contains(row.proposal.design) for row in result.observations))
                self.assertIsNotNone(result.best)
                best = result.best
                self.assertEqual(best.receipt.assessment.status, "feasible")
                self.assertEqual(best.receipt.assessment.worst_corner, CORNERS[1])
                self.assertAlmostEqual(best.receipt.assessment.worst_objective, optimum_loss(best.proposal.design))
                self.assertLess(best.receipt.assessment.worst_objective, 0.065)
                self.assertEqual({row.receipt.assessment.status for row in result.observations},
                                 {"feasible", "infeasible", "invalid"})
                costs = evaluator.costs()["search"]
                self.assertEqual(costs["accepted_requests"], 24)
                self.assertEqual(costs["analysis_attempts"], len(calls))
                self.assertEqual(len(calls), 4 * costs["physical_evaluations"])
                self.assertLessEqual(len(calls), 96)
                records = [json.loads(line) for line in ledger.read_text().splitlines()]
                self.assertEqual(records[0]["evidence_class"], "synthetic_fixture")
                self.assertEqual([r["request"] for r in records if r["event"] == "request"], list(range(1, 25)))
                if name == "de":
                    parents = [row.proposal.parent_request for row in result.observations[8:16]]
                    self.assertEqual(parents, list(range(1, 9)))
                # A real validation caller can link the exact selected request.
                fresh = evaluator.submit(Proposal(best.proposal.design, "validation", evaluator.seed,
                                                  parent_request=best.receipt.request), "validation")
                self.assertIsNone(fresh.cached_request)
                self.assertEqual(fresh.assessment.status, "feasible")
        self.assertEqual(initial["de"], initial["bo"])

    def test_seeded_search_is_reproducible_and_respects_maximization(self):
        for name, run in METHODS.items():
            with self.subTest(name=name):
                first, _, _ = self.evaluator(name, 12, 48, direction="maximize", tag="first")
                second, _, _ = self.evaluator(name, 12, 48, direction="maximize", tag="second")
                first_run, second_run = run(first, self.space), run(second, self.space)
                self.assertEqual(first_run, second_run)
                self.assertEqual(first_run.best.receipt.assessment.worst_corner, CORNERS[1])
                self.assertAlmostEqual(first_run.best.receipt.assessment.worst_objective,
                                       -optimum_loss(first_run.best.proposal.design))
                feasible_values = [row.receipt.assessment.worst_objective for row in first_run.observations
                                   if row.receipt.assessment.status == "feasible"]
                self.assertEqual(first_run.best.receipt.assessment.worst_objective, max(feasible_values))

    def test_infeasible_run_has_no_winner(self):
        for name, run in METHODS.items():
            with self.subTest(name=name):
                evaluator, _, _ = self.evaluator(name, 10, 40, model="infeasible")
                result = run(evaluator, self.space)
                self.assertEqual(len(result.observations), 10)
                self.assertTrue(all(row.receipt.assessment.status == "infeasible" for row in result.observations))
                self.assertIsNone(result.best)

    def test_small_budget_runs_a_common_prefix_without_extra_requests(self):
        for name, run in METHODS.items():
            with self.subTest(name=name):
                shorter, calls, _ = self.evaluator(name, 3, 12, tag="shorter")
                longer, _, _ = self.evaluator(name, 9, 36, tag="longer")
                short_run, long_run = run(shorter, self.space), run(longer, self.space)
                self.assertEqual(short_run.observations, long_run.observations[:3])
                self.assertEqual(len(calls), 12)
                self.assertEqual(shorter.costs()["search"]["submitted_requests"], 3)

    def test_repeats_remain_requests_and_invalid_retries_are_charged(self):
        fixed = SearchSpace(REFERENCE, REFERENCE)
        for name, run in METHODS.items():
            with self.subTest(name=name):
                evaluator, calls, _ = self.evaluator(name, 10, 4, model="feasible", tag="cached")
                result = run(evaluator, fixed)
                self.assertEqual(len(result.observations), 10)
                self.assertEqual(len(calls), 4)
                self.assertEqual(result.best.receipt.request, 1)
                self.assertEqual({row.receipt.cached_request for row in result.observations[1:]}, {1})
                self.assertEqual(evaluator.costs()["search"]["cache_hits"], 9)

                evaluator, calls, _ = self.evaluator(name, 20, 8, model="invalid", tag="invalid")
                result = run(evaluator, fixed)
                self.assertIsNone(result.best)
                self.assertEqual(len(calls), 8)
                self.assertEqual([row.receipt.assessment.status for row in result.observations],
                                 ["invalid", "invalid", "budget_rejected"])
                self.assertEqual({row.receipt.cached_request for row in result.observations}, {None})

    def test_gp_one_observation_has_closed_form_prediction(self):
        points = np.array([[0.0], [0.25]])
        mean, variance = _gp(np.array([[0.0]]), np.array([2.0]), points, 0.25)
        root_five = np.sqrt(5)
        off_diagonal = (1 + root_five + 5 / 3) * np.exp(-root_five)
        k = np.array([1, off_diagonal])
        np.testing.assert_allclose(mean, 2 * k / 1.25)
        np.testing.assert_allclose(variance, 1 - k**2 / 1.25)


if __name__ == "__main__":
    unittest.main()
