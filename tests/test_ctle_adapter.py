"""Synthetic fault injection for authenticated-run bindings and cost accounting."""

import json
import shlex
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from research.instaequilizer import ctle, pdk, spice
from research.instaequilizer.ctle_adapter import CTLEAdapter
from research.instaequilizer.evaluator import Budget, Evaluator, Proposal
from research.instaequilizer.spec import EvaluationSpec

LOCK = "1" * 64
KEY = "2" * 64
NOMINAL = ctle.Corner()


class AdapterTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.runs = self.root / "runs"
        self.design = ctle.REFERENCE
        self.model = self.root / "synthetic.lib"
        self.enterContext(patch.object(pdk, "verify", side_effect=self.fixture_pdk))
        self.exe = self.root / "fault-injector"
        self.write_runner('echo "ngspice-0 synthetic fixture"', "exit 7")

    def fixture_pdk(self, root, corner):
        return {"lock_sha256": LOCK, "corner": corner}, self.model

    def write_runner(self, version, body):
        self.exe.write_text('#!/bin/sh\nif [ "$2" = "-v" ]; then\n'
                            f'{version}\nexit 0\nfi\n{body}\n')
        self.exe.chmod(0o700)

    def adapter(self, *, pdk_sha=LOCK, tool_sha=None):
        return CTLEAdapter(self.runs, str(self.exe), self.root,
                           pdk_sha256=pdk_sha, tool_sha256=tool_sha or spice.sha256(self.exe))

    def test_model_and_tool_pin_mismatch_prevent_process_starts(self):
        for adapter, message in ((self.adapter(pdk_sha=KEY), "model lock"),
                                 (self.adapter(tool_sha=KEY), "executable SHA-256")):
            with self.subTest(message=message):
                outcome = adapter.candidate(self.design, 1, "search", KEY)(NOMINAL, "op")
                self.assertEqual((outcome.analysis_subprocesses, outcome.version_subprocesses), (0, 0))
                self.assertEqual(outcome.provenance_status, "invalid")
                self.assertIn(message, outcome.reason)

    def test_probe_and_analysis_failures_have_separate_counts(self):
        self.write_runner("echo 'version failed'; exit 9", "exit 7")
        probe = self.adapter().candidate(self.design, 1, "search", KEY)(NOMINAL, "op")
        self.assertEqual((probe.analysis_subprocesses, probe.version_subprocesses), (0, 1))
        self.assertEqual((probe.execution_status, probe.measurement_status), ("failed", "not_run"))
        self.assertEqual(spice.verify_evidence(self.runs / probe.run_id)["version_exit_code"], 9)

        self.write_runner('echo "ngspice-0 synthetic fixture"', "exit 7")
        candidate = self.adapter().candidate(self.design, 2, "search", KEY)
        op = candidate(NOMINAL, "op")
        ac = candidate(NOMINAL, "ac")
        self.assertEqual((ac.analysis_subprocesses, ac.version_subprocesses), (1, 1))
        self.assertEqual((ac.execution_status, ac.measurement_status), ("failed", "not_run"))
        self.assertEqual(spice.verify_evidence(self.runs / ac.run_id)["inputs"]["op_run_id"], op.run_id)

    def write_valid_fixtures(self):
        op = self.root / "synthetic-op.tsv"
        row = dict.fromkeys(ctle._vectors("op"), 0.0)
        row.update(vdd_v=1.8, bias_v=0.72, inp_v=1.2, inn_v=1.2, sp_v=0.3, sn_v=0.3,
                   outp_v=1.44, outn_v=1.44, supply_a=0.0022)
        for bank in ctle.BANKS:
            amps = 0.0002 if bank == "ref" else 0.001
            row.update({f"{bank}_drain_a": amps, f"{bank}_id": amps / self.design.units(bank),
                        f"{bank}_vdsat": 0.15, f"{bank}_gm": 0.001, f"{bank}_gds": 0.0001})
        op.write_text("scale_v " + " ".join(row) + "\n1.8 " + " ".join(map(str, row.values())) + "\n")
        ac = self.root / "synthetic-ac.tsv"
        rows = [" ".join(ctle.AC_COLUMNS)]
        for i in range(501):
            logarithm = 6 + i / 100
            db = 3 - (logarithm - 9) ** 2
            rows.append(f"{10 ** logarithm} 0.5 0 -0.5 0 {-10 ** (db / 20)} 0")
        ac.write_text("\n".join(rows) + "\n")
        self.write_runner('echo "ngspice-0 synthetic fixture"',
                          "if grep -q '^op$' deck.cir; then\n"
                          f"cp {shlex.quote(str(op))} raw.tsv\nelse\n"
                          f"cp {shlex.quote(str(ac))} raw.tsv\nfi")

    def test_evaluator_fresh_validation_binds_real_mode_to_each_candidate(self):
        self.write_valid_fixtures()
        adapter = self.adapter()
        spec = EvaluationSpec.from_mapping({
            "corners": [asdict(NOMINAL)], "analyses": ["op", "ac"], "data_rate_bps": 5e9,
            "objective": {"metric": "nyquist_db", "direction": "maximize"}, "limits": {},
        })
        path = self.root / "ledger.jsonl"
        options = {"method": "analytical", "seed": 1, "pdk_sha256": LOCK, "tool_sha256": adapter.pins[1]}
        budgets = {phase: Budget(1, 2) for phase in ("training", "search", "validation")}
        with self.assertRaisesRegex(ValueError, "choose exactly one"):
            Evaluator(path, spec, budgets, authenticated_adapter=adapter, synthetic_runner=lambda *_: None,
                      **options)
        with self.assertRaisesRegex(ValueError, "must match"):
            Evaluator(path, spec, budgets, authenticated_adapter=adapter, **{**options, "pdk_sha256": KEY})
        evaluator = Evaluator(path, spec, budgets, authenticated_adapter=adapter, **options)
        search = evaluator.submit(Proposal(self.design, "analytical", 1), "search")
        validation = evaluator.submit(Proposal(self.design, "validation", 1, parent_request=1), "validation")
        self.assertEqual((search.assessment.status, validation.assessment.status), ("feasible", "feasible"))
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual(rows[0]["mode"], "authenticated")
        results = [row for row in rows if row["event"] == "analysis_result"]
        inputs = [spice.verify_evidence(self.runs / row["outcome"]["run_id"])["inputs"] for row in results]
        for i, phase in ((0, "search"), (2, "validation")):
            with self.subTest(phase=phase):
                binding = {"phase": phase, "request": i // 2 + 1, "physical_key": search.physical_key}
                self.assertEqual([record["evaluator_request"] for record in inputs[i:i + 2]], [binding] * 2)
                self.assertEqual(inputs[i + 1]["op_run_id"], results[i]["outcome"]["run_id"])
                self.assertEqual(inputs[i + 1]["op_manifest_sha256"], results[i]["outcome"]["manifest_sha256"])
                self.assertEqual(inputs[i]["experiment_id"], inputs[i + 1]["experiment_id"])
                self.assertEqual(evaluator.costs()[phase]["analysis_subprocesses"], 2)
                self.assertEqual(evaluator.costs()[phase]["version_subprocesses"], 2)
        self.assertNotEqual(inputs[0]["experiment_id"], inputs[2]["experiment_id"])

    def test_altered_op_cannot_be_used_by_another_corner_or_candidate(self):
        self.write_valid_fixtures()
        adapter = self.adapter()
        candidate = adapter.candidate(self.design, 1, "search", KEY)
        op = candidate(NOMINAL, "op")
        self.assertEqual((op.provenance_status, op.physical_status), ("verified", "passed"))
        other_corner = candidate(ctle.Corner(temp_c=125), "ac")
        next_candidate = adapter.candidate(self.design, 2, "search", KEY)(NOMINAL, "ac")
        (self.runs / op.run_id / "raw.tsv").write_text("modified")
        altered_parent = candidate(NOMINAL, "ac")
        for outcome in (other_corner, next_candidate, altered_parent):
            with self.subTest(reason=outcome.reason):
                self.assertEqual((outcome.provenance_status, outcome.analysis_subprocesses), ("invalid", 0))
                self.assertIsNone(outcome.run_id)

    def test_resealed_wrong_deck_or_metrics_fail_closed(self):
        self.write_valid_fixtures()
        seal = spice.seal

        def alter(path, metadata, metrics):
            if fault == "deck":
                with (path / "deck.cir").open("a") as stream:
                    stream.write("* changed deck\n")
            else:
                metrics = {**metrics, "supply_power_w": 0.003}
            return seal(path, metadata, metrics)

        for request, fault in enumerate(("deck", "metrics"), 1):
            with self.subTest(fault=fault), patch.object(spice, "seal", side_effect=alter):
                result = self.adapter().candidate(self.design, request, "search", KEY)(NOMINAL, "op")
                self.assertEqual((result.provenance_status, result.measurement_status), ("invalid", "invalid"))
                self.assertEqual((result.analysis_subprocesses, result.version_subprocesses), (1, 1))
                self.assertEqual(result.metrics, {})
                self.assertIn(fault, result.reason)

    def test_clean_exit_without_raw_cannot_supply_scoring_metrics(self):
        self.write_runner('echo "ngspice-0 synthetic fixture"', "exit 0")
        result = self.adapter().candidate(self.design, 1, "search", KEY)(NOMINAL, "op")
        self.assertEqual((result.execution_status, result.measurement_status), ("completed", "invalid"))
        self.assertEqual(result.metrics, {})
        self.assertIn("unreadable output", result.reason)
