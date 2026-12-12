"""Check the committed archive and inject faults only into temporary copies."""

import copy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from research.audit import check_new_evidence as audit


class ArchiveReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = Path(__file__).resolve().parents[1] / "evidence"
        cls.index = json.loads((directory / "initial-reconstruction-index.json").read_text())
        path = directory / cls.index["archive"]
        if audit.sha(path) != cls.index["archive_sha256"]:
            raise ValueError("archive digest")
        cls.archive = ZipFile(path)
        cls.addClassCleanup(cls.archive.close)

    def test_complete_inventory(self):
        expected = self.index["reports"].copy()
        self.assertEqual(len(expected), 4)
        self.assertEqual(len(self.index["runs"]), 135)
        for name, record in self.index["runs"].items():
            path = f"{name}/manifest.json"
            expected[path] = record["manifest_sha256"]
            manifest = json.loads(self.archive.read(path))
            self.assertEqual(manifest["run_id"], name)
            self.assertEqual(manifest["analysis"], record["analysis"])
            self.assertEqual(set(manifest["sha256"]),
                             {"deck.cir", "raw.tsv", "stdout.txt", "stderr.txt", "metrics.json"})
            for payload, digest in manifest["sha256"].items():
                expected[f"{name}/{payload}"] = digest
        self.assertCountEqual(self.archive.namelist(), expected.keys())
        for path, digest in expected.items():
            self.assertEqual(hashlib.sha256(self.archive.read(path)).hexdigest(), digest, path)

    def test_grid_faults(self):
        rows = json.loads(self.archive.read(f"{audit.SCREEN}.json"))["runs"]
        self.assertEqual(len(audit.grid(rows)), 45)
        altered = copy.deepcopy(rows)
        altered[0]["corner"]["temp_c"] = 999
        for broken in (rows[1:], rows[1:] + rows[1:2], altered):
            with self.assertRaisesRegex(ValueError, "grid|corner"):
                audit.grid(broken)
        del rows[0]["analyses"]["op"]
        with self.assertRaisesRegex(ValueError, "analysis set"):
            audit.grid(rows)

    def test_swapped_data_and_modified_deck(self):
        run = audit.RUNS["ac"]
        with TemporaryDirectory() as temporary:
            folder = Path(temporary) / run
            for name in self.archive.namelist():
                if name.startswith(run + "/"):
                    self.archive.extract(name, temporary)
            tool = json.loads((folder / "manifest.json").read_text())["tool_sha256"]
            audit.read_run(folder, tool, 27)
            other = audit.RUNS["cal"]
            for name in ("raw.tsv", "deck.cir"):
                path = folder / name
                saved = path.read_bytes()
                path.write_bytes(self.archive.read(f"{other}/{name}"))
                with self.assertRaisesRegex(ValueError, name):
                    audit.read_run(folder, tool, 27)
                path.write_bytes(saved)
            (folder / "stderr.txt").unlink()
            with self.assertRaisesRegex(ValueError, "stderr.txt"):
                audit.read_run(folder, tool, 27)
