"""Known-answer and failure-injection tests for isolated Ngspice evidence."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from research.instaequilizer import rc, spice


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def mock_executable(self, analysis_body):
        """An expressly synthetic fault injector. Never used as research evidence."""
        path = self.root / "fault-injector"
        path.write_text(
            "#!/bin/sh\n"
            'if [ "$2" = "-v" ]; then echo "ngspice-0 fault injector"; exit 0; fi\n'
            + analysis_body + "\n"
        )
        path.chmod(0o700)
        return str(path)

    def test_t01_missing_binary(self):
        directory, result = rc.run(self.root, str(self.root / "missing"))
        manifest = spice.verify_evidence(directory)
        self.assertEqual(result["execution_status"], "failed")
        self.assertEqual(result["measurement_status"], "not_run")
        self.assertFalse(manifest["analysis_subprocess_attempted"])
        self.assertTrue((directory / "stdout.txt").exists())
        self.assertTrue((directory / "stderr.txt").exists())

    def test_t01_exit_logs_both_streams(self):
        binary = self.mock_executable("echo OUT; echo ERR >&2; exit 7")
        directory, result = rc.run(self.root, binary)
        manifest = spice.verify_evidence(directory)
        self.assertEqual(result["execution_status"], "failed")
        self.assertEqual(manifest["exit_code"], 7)
        self.assertEqual((directory / "stdout.txt").read_bytes(), b"OUT\n")
        self.assertEqual((directory / "stderr.txt").read_bytes(), b"ERR\n")

    def test_t01_timeout_logs_partial_output(self):
        binary = self.mock_executable("echo OUT; echo ERR >&2; exec sleep 5")
        directory, metadata = spice.execute(self.root, "timeout", rc.DECK, binary, {}, 0.3)
        self.assertEqual(metadata["failure_reason"], "Ngspice timeout")
        self.assertTrue(metadata["analysis_subprocess_attempted"])
        self.assertEqual((directory / "stdout.txt").read_bytes(), b"OUT\n")
        self.assertEqual((directory / "stderr.txt").read_bytes(), b"ERR\n")

    def test_t01_success_exit_with_error_diagnostic(self):
        binary = self.mock_executable("echo 'Error: analysis error' >&2; exit 0")
        _, result = rc.run(self.root, binary)
        self.assertEqual(result["execution_status"], "failed")
        self.assertIn("Ngspice diagnostic", result["execution_failure_reason"])

    def test_t03_missing_or_truncated_sweep(self):
        path = self.root / "raw.tsv"
        with self.assertRaisesRegex(spice.EvidenceError, "unreadable"):
            rc.measure(path)
        path.write_text(" ".join(rc.COLUMNS) + "\n1000000 1 0 0.1 0.5\n")
        with self.assertRaisesRegex(spice.EvidenceError, "expected 401 sweep rows"):
            rc.measure(path)

    def test_t03_t04_t05_malformed_payload(self):
        path = self.root / "raw.tsv"
        cases = {
            "frequency in_i in_r\n1 2 3\n": "header",
            "frequency real imag\n1 2\n": "column count",
            "frequency real imag\n1 2 hello\n": "malformed float",
            "frequency real imag\n1 2 NaN\n": "nonfinite",
            "frequency real imag\n1 Inf 3\n": "nonfinite",
            "frequency real imag\n1 2 3\n1 2 3\n": "nonmonotonic",
            "frequency real imag\n1 2 3\n0.9 2 3\n": "nonmonotonic",
        }
        for data, reason in cases.items():
            with self.subTest(data=data):
                path.write_text(data)
                with self.assertRaisesRegex(spice.EvidenceError, reason):
                    spice.read_wrdata(path, ("frequency", "real", "imag"))

    def test_t11_stale_sibling_raw_remains_separate(self):
        stale = self.root / "old"
        stale.mkdir()
        (stale / "raw.tsv").write_text("old measurement")
        binary = self.mock_executable("exit 1")
        directory, result = rc.run(self.root, binary)
        self.assertEqual(result["measurement_status"], "not_run")
        self.assertFalse((directory / "raw.tsv").exists())
        self.assertEqual((stale / "raw.tsv").read_text(), "old measurement")

    def test_t13_modified_artifact_rejected(self):
        binary = self.mock_executable("echo partial > raw.tsv; exit 1")
        directory, _ = rc.run(self.root, binary)
        spice.verify_evidence(directory)
        for filename in ("raw.tsv", "deck.cir", "metrics.json"):
            path = directory / filename
            original = path.read_bytes()
            with self.subTest(filename=filename):
                path.write_bytes(original + b"changed")
                with self.assertRaisesRegex(spice.EvidenceError, filename):
                    spice.verify_evidence(directory)
                path.write_bytes(original)


class RealSpiceTests(unittest.TestCase):
    def test_t06_rc_known_answer(self):
        binary = os.environ.get("NGSPICE_EXE") or shutil.which("ngspice")
        if binary is None:
            self.skipTest("NGSPICE_EXE is unset and ngspice is absent from PATH")
        with tempfile.TemporaryDirectory() as directory:
            run, result = rc.run(Path(directory), binary)
            self.assertEqual(result["verification_status"], "passed", result)
            self.assertEqual(result["points"], 401)
            self.assertTrue(spice.verify_evidence(run)["analysis_subprocess_attempted"])
