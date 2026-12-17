"""Fault injection on temporary copies of an archived CTLE operating point."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from research.audit import check_bias_grid as grid
from research.audit import check_bias_revision as prior
from research.audit import check_new_evidence as audit


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        with ZipFile(audit.LOCK.parent / "evidence" / f"{prior.EXPERIMENT}.zip") as archive:
            report = json.loads(archive.read(f"{prior.EXPERIMENT}.json"))
            run = report["runs"][0]["analyses"]["op"]["run_id"]
            for name in archive.namelist():
                if name.startswith(run + "/"):
                    archive.extract(name, root)
        self.folder = root / run

    def inject_stderr(self, text):
        # Synthetic test only. Update the temporary digest to exercise the
        # diagnostic checks independently of the earlier file-hash check.
        path = self.folder / "stderr.txt"
        path.write_text(text)
        manifest = self.folder / "manifest.json"
        payload = json.loads(manifest.read_text())
        payload["sha256"][path.name] = audit.sha(path)
        manifest.write_text(json.dumps(payload))

    def test_gmin_requires_opt_in_and_exact_completion(self):
        start = "Note: Starting dynamic gmin stepping\n"
        done = "Note: Dynamic gmin stepping completed\n"
        self.inject_stderr(audit.SPINIT + start + done)
        with self.assertRaisesRegex(ValueError, "unexpected diagnostic"):
            audit.read_run(self.folder, prior.TOOL_SHA, 27)
        audit.read_run(self.folder, prior.TOOL_SHA, 27, expect_dynamic_gmin=True)
        for notes in ("", start, done, done + start, start + done * 2,
                      start + "Warning: Dynamic gmin stepping failed\n",
                      start + done + "Error: convergence failure\n"):
            self.inject_stderr(audit.SPINIT + notes)
            with self.subTest(notes=notes), self.assertRaisesRegex(ValueError, "diagnostic"):
                audit.read_run(self.folder, prior.TOOL_SHA, 27, expect_dynamic_gmin=True)

    def test_stdout_warning_cannot_hide_behind_completion(self):
        grid.check_stdout(self.folder, "op", 27)
        stdout = self.folder / "stdout.txt"
        stdout.write_text("Warning: singular matrix\n" + stdout.read_text())
        with self.assertRaisesRegex(ValueError, "unexpected stdout"):
            grid.check_stdout(self.folder, "op", 27)

    def test_raw_bank_and_verdict_checks(self):
        _, raw, metrics = audit.read_run(self.folder, prior.TOOL_SHA, 27)
        audit.physical(raw, metrics, 1.8, screen=True)
        metrics["physical_reasons"] = ["contradictory failure"]
        with self.assertRaisesRegex(ValueError, "failure reason"):
            audit.physical(raw, metrics, 1.8, screen=True)
        metrics["physical_reasons"] = []
        raw["kp_drain_a"] *= 1.01
        with self.assertRaisesRegex(ValueError, "source balance"):
            audit.physical(raw, metrics, 1.8, screen=True)


class ArchivedGridTests(unittest.TestCase):
    def test_exact_stepping_inventory_and_unpaired_log(self):
        # Archive-only replay. Installed PDK and binary checks run separately in the CLI.
        name = "bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651"
        archive = audit.LOCK.parent / "evidence" / f"{name}.zip"
        self.assertEqual(audit.sha(archive),
                         "e8353e929aa6bb4348056e33564e703947923c72f0ded3b4f8724eebc25e3a5c")
        with TemporaryDirectory() as temp:
            root = Path(temp)
            with ZipFile(archive) as files:
                files.extractall(root)
            report = json.loads((root / f"{name}.json").read_text())
            rows = audit.grid(report["runs"])
            observed = set()
            for point, row in rows.items():
                values, stepped = grid.replay_pair(root, row, point)
                self.assertEqual(values["op"]["physical_status"], "passed")
                if stepped:
                    observed.add(point)
            self.assertEqual(observed, {("ff", 1.71, 0), ("ff", 1.71, 27), ("ff", 1.89, 0),
                                        ("sf", 1.71, 0), ("sf", 1.71, 27), ("sf", 1.8, 0),
                                        ("sf", 1.8, 27)})

            # Simulate a contradictory AC log even with matching local digests.
            point = ("ff", 1.71, 0)
            record = rows[point]["analyses"]["ac"]
            folder = root / record["run_id"]
            path = folder / "stderr.txt"
            path.write_text(audit.SPINIT)
            manifest = folder / "manifest.json"
            payload = json.loads(manifest.read_text())
            payload["sha256"][path.name] = audit.sha(path)
            manifest.write_text(json.dumps(payload))
            record["manifest_sha256"] = audit.sha(manifest)
            with self.assertRaisesRegex(ValueError, "unexpected diagnostic"):
                grid.replay_pair(root, rows[point], point)
