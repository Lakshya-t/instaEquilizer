"""Synthetic T18–T21 fixtures. No analysis, subprocess or metric is research evidence."""

import hashlib
import json
import tempfile
import unittest
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from research.instaequilizer.ctle import REFERENCE, Corner
from research.instaequilizer.evaluator import AnalysisOutcome, Budget, Evaluator, Proposal, ac_design, assess, physical_key
from research.instaequilizer.proposals import SearchSpace, analytical_reference, sampled_proposals
from research.instaequilizer.spec import EvaluationSpec

PDK_DIGEST = "1" * 64
TOOL_DIGEST = "2" * 64
CHECKPOINT = "3" * 64
NOMINAL = Corner()
HOT = Corner("ss", 1.71, 125)


def spec_mapping(corners=(NOMINAL, HOT)):
    return {
        "data_rate_bps": 5e9,
        "corners": [asdict(corner) for corner in corners],
        "critical_corners": [asdict(HOT)] if HOT in corners else [],
        "analyses": ["op", "ac"],
        "limits": {"op_power_w": {"max": 0.01}, "boost_db": {"min": 1, "max": 9},
                   "peak_hz": {"min": 1e9, "max": 3e9}},
        "objective": {"metric": "nyquist_db", "direction": "maximize"},
    }


def measurement(corner, analysis, run_id):
    metrics = ({"op_power_w": 0.004} if analysis == "op" else
               {"nyquist_db": 2 if corner == NOMINAL else 1, "boost_db": 4, "peak_hz": 2e9})
    return AnalysisOutcome(corner, analysis, "completed", "valid",
                           "passed" if analysis == "op" else "not_applicable", metrics, run_id,
                           hashlib.sha256(run_id.encode()).hexdigest(), "verified", 1, 1, 0.05)


class AssessedScreenTests(unittest.TestCase):
    def test_t18_three_failed_corners_cannot_outrank_complete_candidate(self):
        corners = (NOMINAL, HOT, Corner("ff"), Corner("fs"))
        spec = EvaluationSpec.from_mapping(spec_mapping(corners))
        complete = [measurement(corner, analysis, f"synthetic-{i}-{analysis}")
                    for i, corner in enumerate(corners) for analysis in spec.analyses]
        failed = []
        for row in complete:
            if row.analysis == "ac":
                row = replace(row, metrics={**row.metrics, "nyquist_db": 90},
                              execution_status="completed" if row.corner == NOMINAL else "failed")
            failed.append(row)
        valid = assess(spec, reversed(complete))
        invalid = assess(spec, failed)
        self.assertEqual((valid.status, valid.worst_objective, valid.worst_corner), ("feasible", 1, HOT))
        self.assertEqual((invalid.status, invalid.worst_objective), ("invalid", None))
        self.assertEqual(len(invalid.reasons), 3)
        self.assertLess(valid.rank(spec), invalid.rank(spec))
        self.assertEqual(valid.release_status, "not_assessed")

        for bad, reason in (
            (complete[:-1], "missing case"),
            (complete + [complete[0]], "duplicate case"),
            (complete[:-1] + [replace(complete[-1], corner=Corner("sf"))], "unexpected"),
            (complete[:-1] + [replace(complete[-1], run_id=complete[0].run_id)], "reused"),
            (complete[:-1] + [replace(complete[-1], provenance_status="unverified")], "unverified"),
            (complete[:-1] + [replace(complete[-1], manifest_sha256="bad")], "unverified"),
            (complete[:-1] + [replace(complete[-1], analysis_subprocesses=0)], "unverified"),
        ):
            with self.subTest(reason=reason):
                result = assess(spec, bad)
                self.assertEqual(result.status, "invalid")
                self.assertIn(reason, " ".join(result.reasons))

    def test_t14_no_release_pass_on_screen_or_invalid_metrics(self):
        config = spec_mapping((NOMINAL,))
        spec = EvaluationSpec.from_mapping(config)
        op, ac = (measurement(NOMINAL, name, f"synthetic-{name}") for name in spec.analyses)
        for bad_ac in ({}, {**ac.metrics, "nyquist_db": float("inf")}, {**ac.metrics, "boost_db": -1},
                       {**ac.metrics, "peak_hz": 1e11}, {**ac.metrics, "peak_hz": True}):
            with self.subTest(bad_ac=bad_ac):
                self.assertEqual(assess(spec, [op, replace(ac, metrics=bad_ac)]).status, "invalid")
        for bad_op in (replace(op, physical_status="failed"), replace(op, metrics={"op_power_w": 0})):
            self.assertEqual(assess(spec, [bad_op, ac]).status, "invalid")
        config["limits"]["op_power_w"] = {"max": 0}
        infeasible = assess(EvaluationSpec.from_mapping(config), [op, ac])
        self.assertEqual((infeasible.status, infeasible.release_status), ("infeasible", "not_assessed"))


class LedgerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "synthetic-fixture.jsonl"
        self.spec = EvaluationSpec.from_mapping(spec_mapping())

    def ledger(self, run, *, search=Budget(6, 16), validation=Budget(1, 4)):
        return Evaluator(self.path, self.spec, {"training": Budget(1, 4), "search": search, "validation": validation},
                         method="synthetic-fixture", seed=11, pdk_sha256=PDK_DIGEST, tool_sha256=TOOL_DIGEST,
                         synthetic_runner=run)

    def test_t19_counts_reconcile_with_append_only_events(self):
        calls = []

        def run(design, corner, analysis):
            calls.append((design, corner, analysis))
            row = measurement(corner, analysis, f"synthetic-{len(calls)}")
            if design.rd_ohm == 361 and corner == HOT and analysis == "ac":
                return replace(row, execution_status="failed", measurement_status="not_run",
                               analysis_subprocesses=0, subprocess_cpu_seconds=None, reason="fixture probe failure")
            if design.rd_ohm == 361 and corner == HOT and analysis == "op":
                return replace(row, metrics={"op_power_w": float("nan")})
            return row

        evaluator = self.ledger(run)
        self.assertEqual(evaluator.evaluate(Proposal(REFERENCE, "reset", 11), "training").status, "feasible")
        first = evaluator.evaluate(Proposal(REFERENCE, "analytical", 11), "search")
        values = asdict(REFERENCE)
        changed_tap = ac_design({**values, "dfe_tap": 0.1})
        self.assertIs(evaluator.evaluate(Proposal(changed_tap, "reset", 11), "search"), first)
        fault = Proposal(replace(REFERENCE, rd_ohm=361), "ppo_action", 11, parent_request=2,
                         checkpoint_sha256=CHECKPOINT, action=(0.0, 0.2))
        self.assertEqual(evaluator.evaluate(fault, "search").status, "invalid")
        self.assertEqual(evaluator.evaluate(fault, "search").status, "invalid")
        refined = replace(REFERENCE, rd_ohm=362)
        self.assertEqual(evaluator.evaluate(Proposal(refined, "refinement", 11, parent_request=2), "search").status,
                         "feasible")
        unseen = Proposal(replace(REFERENCE, rd_ohm=363), "random", 11)
        self.assertEqual(evaluator.evaluate(unseen, "search").status, "budget_rejected")
        self.assertIs(evaluator.evaluate(Proposal(REFERENCE, "lhs", 11), "search"), first)
        self.assertEqual(evaluator.evaluate(Proposal(REFERENCE, "bo", 11), "search").status, "budget_rejected")
        self.assertEqual(evaluator.evaluate(Proposal(refined, "validation", 11, parent_request=6), "validation").status,
                         "feasible")
        self.assertEqual(evaluator.evaluate(Proposal(refined, "validation", 11, parent_request=6), "validation").status,
                         "budget_rejected")
        costs = evaluator.costs()
        self.assertEqual(len(calls), 24)
        self.assertEqual(costs["training"]["analysis_attempts"], 4)
        self.assertEqual(costs["validation"]["analysis_attempts"], 4)
        search = costs["search"]
        self.assertEqual({key: search[key] for key in (
            "accepted_requests", "submitted_requests", "cache_hits", "budget_rejections", "physical_evaluations",
            "unique_designs", "candidate_corner_evaluations", "critical_corner_evaluations", "analysis_attempts",
            "analysis_subprocesses", "version_subprocesses", "failed_analyses", "missing_subprocess_cpu",
        )}, dict(accepted_requests=6, submitted_requests=8, cache_hits=2, budget_rejections=2, physical_evaluations=4,
                 unique_designs=3, candidate_corner_evaluations=8, critical_corner_evaluations=4, analysis_attempts=16,
                 analysis_subprocesses=14, version_subprocesses=16, failed_analyses=4, missing_subprocess_cpu=2))

        header, *records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual(header["evidence_class"], "synthetic_fixture")
        for phase in ("training", "search", "validation"):
            rows = [r for r in records if r["phase"] == phase]
            events = Counter(r["event"] for r in rows)
            results = [r["outcome"] for r in rows if r["event"] == "analysis_result"]
            self.assertEqual(events["analysis_attempt"], costs[phase]["analysis_attempts"])
            self.assertEqual(events["analysis_result"], events["analysis_attempt"])
            self.assertEqual(sum(r["analysis_subprocesses"] for r in results), costs[phase]["analysis_subprocesses"])
            self.assertEqual(sum(r["version_subprocesses"] for r in results), costs[phase]["version_subprocesses"])
        requests = {r["request"]: r["proposal"] for r in records if r["event"] == "request"}
        self.assertEqual(requests[1]["origin"], "reset")
        self.assertEqual(requests[4]["checkpoint_sha256"], CHECKPOINT)
        self.assertEqual(requests[6]["origin"], "refinement")
        self.assertEqual(requests[10]["parent_request"], 6)
        self.assertEqual({r["cached_request"] for r in records if r["event"] == "cache_hit"}, {2})

    def test_t19_runner_exception_marks_attempt_unaccounted_and_stops(self):
        def fail(*args):
            raise RuntimeError("synthetic runner exception")

        evaluator = self.ledger(fail)
        with self.assertRaisesRegex(RuntimeError, "synthetic runner exception"):
            evaluator.evaluate(Proposal(REFERENCE, "random", 11), "search")
        with self.assertRaisesRegex(RuntimeError, "incomplete accounting"):
            evaluator.evaluate(Proposal(REFERENCE, "random", 11), "search")
        costs = evaluator.costs()["search"]
        self.assertEqual(costs["analysis_attempts"], 1)
        self.assertEqual(costs["candidate_corner_evaluations"], 1)
        self.assertEqual(costs["uncounted_attempts"], 1)
        self.assertFalse(costs["subprocess_counts_complete"])
        self.assertEqual(json.loads(self.path.read_text().splitlines()[-1])["event"], "runner_error")

    def test_t20_canonical_key_ignores_tap_and_preserves_physical_identity(self):
        values = asdict(REFERENCE)

        def key(design, spec=self.spec, pdk=PDK_DIGEST):
            return physical_key(design, spec, pdk, TOOL_DIGEST)

        self.assertEqual(key(ac_design({**values, "dfe_tap": 0.04})),
                         key(ac_design({**values, "rd_ohm": 360.0, "dfe_tap": -0.18})))
        self.assertNotEqual(key(REFERENCE), key(replace(REFERENCE, rd_ohm=361)))
        self.assertNotEqual(key(REFERENCE), key(REFERENCE, pdk="f" * 64))
        self.assertNotEqual(key(REFERENCE), key(REFERENCE, EvaluationSpec.from_mapping(spec_mapping((NOMINAL,)))))
        with self.assertRaisesRegex(ValueError, "unknown"):
            ac_design({**values, "legacy_unrecognized": 0.1})


class StrictSpecTests(unittest.TestCase):
    def test_t21_invalid_json_specs_fail_with_actionable_errors(self):
        faults = (
            ({"unrecognized": 1}, "unknown keys"),
            ({"data_rate_bps": True}, "data_rate_bps.*finite"),
            ({"data_rate_bps": "5e9"}, "data_rate_bps.*finite"),
            ({"data_rate_bps": float("nan")}, "data_rate_bps.*finite"),
            ({"data_rate_bps": 10 ** 400}, "data_rate_bps.*finite"),
            ({"data_rate_bps": -5e9}, "data_rate_bps.*positive"),
            ({"data_rate_bps": 5e-324}, "data_rate_bps.*positive"),
            ({"ui_seconds": 201e-12}, "ui_seconds disagrees"),
            ({"nyquist_hz": 3e9}, "nyquist_hz disagrees"),
            ({"limits": {"op_power_w": {"max": -0.001}}}, "op_power_w.*physical data range"),
            ({"limits": {"boost_db": {"min": 6, "max": 4}}}, "boost_db min exceeds max"),
            ({"limits": {"peak_hz": {"max": False}}}, "peak_hz.*finite"),
            ({"limits": {"eye_width_ui": {"min": 0.4}}}, "unknown keys.*eye_width_ui"),
            ({"corners": [asdict(HOT)] * 2}, "corners.*unique"),
            ({"critical_corners": [asdict(Corner("ff"))]}, "critical_corners.*subset"),
            ({"analyses": ["op"]}, "boost_db requires ac"),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic-spec.json"
            for values, error in faults:
                path.write_text(json.dumps({**spec_mapping(), **values}))
                with self.subTest(values=values), self.assertRaisesRegex(ValueError, error):
                    EvaluationSpec.read_json(path)
            path.write_text('{"data_rate_bps": 5e9, "data_rate_bps": 1}')
            with self.assertRaisesRegex(ValueError, "duplicate JSON key: data_rate_bps"):
                EvaluationSpec.read_json(path)
            path.write_text(json.dumps({**spec_mapping(), "ui_seconds": 200e-12, "nyquist_hz": 2.5e9}))
            spec = EvaluationSpec.read_json(path)
            self.assertEqual(spec.ui_seconds, 200e-12)
            self.assertEqual(spec.nyquist_hz, 2.5e9)
            self.assertEqual(EvaluationSpec.from_mapping(spec.as_mapping()), spec)


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.lower = replace(REFERENCE, pair_units=6, rd_ohm=300)
        self.upper = replace(REFERENCE, pair_units=10, rd_ohm=400)
        self.space = SearchSpace(self.lower, self.upper)

    def test_common_bounds_and_analytical_anchor(self):
        self.assertEqual(self.space.coordinates, ("pair_units", "rd_ohm"))
        self.assertEqual(self.space.decode((0, 0)), self.lower)
        self.assertEqual(self.space.decode((1, 1)), self.upper)
        self.assertEqual(self.space.decode((0.2, 0.5)).pair_units, 7)
        self.assertEqual(self.space.decode((0.2, 0.5)).rd_ohm, 350)
        self.assertEqual(analytical_reference(self.space, 11), Proposal(REFERENCE, "analytical", 11))
        with self.assertRaisesRegex(ValueError, "outside.*bounds"):
            analytical_reference(self.space, 11, replace(REFERENCE, pair_units=11))
        with self.assertRaisesRegex(ValueError, "fix cl_f"):
            SearchSpace(self.lower, replace(self.upper, cl_f=500e-15))
        with self.assertRaisesRegex(ValueError, "minimum exceeds maximum"):
            SearchSpace(self.upper, self.lower)
        for invalid in ((0.5,), (0.5, float("nan")), (-0.1, 0.5)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.space.decode(invalid)

    def test_seeded_uniform_and_lhs_proposals(self):
        count = 13
        for lhs, origin in ((False, "random"), (True, "lhs")):
            baseline = list(sampled_proposals(self.space, count, 11, latin_hypercube=lhs))
            self.assertEqual(len(baseline), count)
            self.assertEqual(baseline, list(sampled_proposals(self.space, count, 11, latin_hypercube=lhs)))
            self.assertNotEqual(baseline, list(sampled_proposals(self.space, count, 12, latin_hypercube=lhs)))
            self.assertTrue(all(row.origin == origin and row.seed == 11 and self.space.contains(row.design)
                                for row in baseline))
            if lhs:
                for axis in range(len(self.space.coordinates)):
                    self.assertEqual(sorted(int(row.action[axis] * count) for row in baseline), list(range(count)))


if __name__ == "__main__":
    unittest.main()
