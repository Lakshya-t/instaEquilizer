"""Exercise the demonstration's evidence boundary without PDK models."""

import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from research.instaequilizer.demo import _capture, _demo_status, run
from research.instaequilizer.spice import EVIDENCE_SCHEMA, EvidenceError, seal


class DemoTests(unittest.TestCase):
    def test_missing_pdk_exports_failure_without_curves(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            archive, report = run(directory, "does-not-exist", directory / "missing", progress=lambda _: None)
            self.assertEqual(report["status"], "incomplete")
            self.assertEqual(report["provenance"]["status"], "failed")
            self.assertEqual(len(report["cases"]), 4)
            for case in report["cases"]:
                self.assertEqual(case["execution_status"], "not_run")
                self.assertIsNone(case["run_id"])
                self.assertNotIn("curve", case)
            with ZipFile(archive) as exported:
                self.assertCountEqual(exported.namelist(), ["report.json", "report.html"])
                self.assertEqual(json.loads(exported.read("report.json")), report)
                self.assertNotIn(b"<canvas", exported.read("report.html"))

    def test_required_scope_rejects_duplicate_case(self):
        def result(name, physical):
            return {"case": name, "execution_status": "completed",
                    "measurement_status": "valid", "physical_status": physical}
        cases = [result("op", "passed"), result("ac", "not_applicable"),
                 result("tran", "passed"), result("legacy", "failed")]
        self.assertEqual(_demo_status(cases), "expected_outcomes_observed")
        self.assertEqual(_demo_status(cases[:3] + [cases[1]]), "incomplete")

    def test_t25_capture_rejects_historical_synthetic_and_unverified_sources(self):
        identity = {"fixture": "only tests source classification"}
        with tempfile.TemporaryDirectory() as temporary:
            for evidence_class in ("historical", "synthetic_fixture", "unverified"):
                with self.subTest(evidence_class=evidence_class):
                    directory = Path(temporary) / evidence_class
                    directory.mkdir()
                    for filename in ("deck.cir", "stdout.txt", "stderr.txt"):
                        (directory / filename).write_text("fixture")
                    seal(directory, {
                        "schema": EVIDENCE_SCHEMA, "run_id": directory.name, "analysis": "ctle-ac",
                        "inputs": {"evidence_class": evidence_class, "pdk": identity},
                    }, {"measurement_status": "valid", "peak_db": 3})
                    with self.assertRaisesRegex(EvidenceError, "outside the authenticated live demonstration"):
                        _capture(directory, "ac", identity, "fresh-demo", None)
