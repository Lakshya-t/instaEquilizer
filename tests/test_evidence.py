"""Check export and validate an independently pinned manifest digest."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

from research.instaequilizer.evidence import export, verify_run
from research.instaequilizer.rc import run
from research.instaequilizer.spice import EvidenceError, sha256


class EvidenceArchivingTests(unittest.TestCase):
    def test_t13_external_manifest_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory, _ = run(root, str(root / "absent"))
            manifest = directory / "manifest.json"
            expected = sha256(manifest)
            verify_run(directory, expected)
            manifest.write_bytes(manifest.read_bytes() + b"\n")
            with self.assertRaisesRegex(EvidenceError, "supplied SHA-256"):
                verify_run(directory, expected)

    def test_t22_parallel_runs_are_independent(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(run, root, str(root / "absent")) for _ in range(2)]
                directories = {future.result()[0] for future in futures}
            self.assertEqual(len(directories), 2)
            for directory in directories:
                self.assertEqual(verify_run(directory)["execution_status"], "failed")

    def test_failure_result_export_preserves_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory, _ = run(root, str(root / "absent"))
            archived = root / "result.zip"
            output = export(directory, archived)
            self.assertEqual(output["archive_sha256"], sha256(archived))
            with ZipFile(archived) as archive:
                paths = list(directory.iterdir())
                self.assertCountEqual(archive.namelist(), [f"{directory.name}/{p.name}" for p in paths])
                for path in paths:
                    self.assertEqual(archive.read(f"{directory.name}/{path.name}"), path.read_bytes())
            with self.assertRaises(FileExistsError):
                export(directory, archived)
