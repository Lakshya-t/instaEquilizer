"""T02 provenance checks using a synthetic, known-answer include graph."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.instaequilizer import pdk


class PdkVerificationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        workspace = Path(temporary.name)
        self.root = workspace / "sky130A"
        self.entrypoint = "models/library.spice"
        self.tt_model = "primitives/tt.spice"
        self.ss_model = "primitives/ss.spice"
        self.mc_model = "primitives/mc.spice"
        self.fixture = {
            self.entrypoint: b'.lib tt\n.include "tt.spice"\n.endl tt\n'
            b'.lib ss\n.include "../primitives/ss.spice"\n.endl ss\n'
            b'.lib tt_mm\n.include "tt.spice"\n.endl tt_mm\n'
            b'.lib mc\n.include "../primitives/mc.spice"\n.endl mc\n',
            "models/tt.spice": b'.include "../primitives/tt.spice"\n',
            self.tt_model: b"* Synthetic TT leaf\n",
            self.ss_model: b"* Synthetic SS leaf\n",
            self.mc_model: b"* Synthetic global model leaf\n",
        }
        self.hashes = {}
        for name, contents in self.fixture.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
            self.hashes[name] = hashlib.sha256(contents).hexdigest()
        nodeinfo = self.root / "nodeinfo.json"
        metadata = b'{"fixture":"synthetic"}\n'
        nodeinfo.write_bytes(metadata)
        self.lock = workspace / "unit-test-lock.json"
        self.policy = {
            "schema": 1,
            "source": {},
            "variant": "synthetic",
            "entrypoint": self.entrypoint,
            "nodeinfo": {"path": nodeinfo.name, "sha256": hashlib.sha256(metadata).hexdigest()},
            "files": self.hashes,
            "library_sha256": pdk._closure_digest(self.hashes),
            "corners": {
                "tt": self.corner_record(self.entrypoint, "models/tt.spice", self.tt_model),
                "ss": self.corner_record(self.entrypoint, self.ss_model),
            },
        }
        self.lock.write_text(json.dumps(self.policy), encoding="ascii")
        statistical_sections = {
            "tt_mm": self.policy["corners"]["tt"],
            "mc": self.corner_record(self.entrypoint, self.mc_model),
        }
        lock_patch = patch.multiple(pdk, LOCK_PATH=self.lock, STATISTICAL_SECTIONS=statistical_sections)
        lock_patch.start()
        self.addCleanup(lock_patch.stop)

    def corner_record(self, *paths):
        files = {path: self.hashes[path] for path in paths}
        return {"file_count": len(files), "sha256": pdk._closure_digest(files)}

    def test_selects_only_requested_corner_under_full_library(self):
        identity, entrypoint = pdk.verify(self.root, "TT")
        self.assertEqual(entrypoint, self.root / self.entrypoint)
        self.assertEqual(set(identity["files"]), {self.entrypoint, "models/tt.spice", self.tt_model})
        self.assertEqual(identity["library_files"], self.hashes)

    def test_rejects_missing_pdk_root(self):
        with self.assertRaisesRegex(pdk.PdkValidationError, "cannot verify official PDK"):
            pdk.verify(self.root / "missing", "tt")

    def test_rejects_missing_transitive_model(self):
        (self.root / self.tt_model).unlink()
        with self.assertRaisesRegex(pdk.PdkValidationError, "cannot read PDK file primitives/tt.spice"):
            pdk.verify(self.root, "tt")

    def test_rejects_modified_model_in_unselected_section(self):
        (self.root / self.ss_model).write_text("* Tampered SS leaf\n", encoding="ascii")
        with self.assertRaisesRegex(pdk.PdkValidationError, "SHA-256 mismatch: primitives/ss.spice"):
            pdk.verify(self.root, "tt")

    def test_rejects_fake_level_one_library_in_correct_location(self):
        (self.root / self.entrypoint).write_bytes(b".lib tt\n.model nfet NMOS (level=1)\n.endl tt\n")
        with self.assertRaisesRegex(pdk.PdkValidationError, "SHA-256 mismatch: models/library.spice"):
            pdk.verify(self.root, "tt")

    def test_rejects_symlink_to_even_identical_model_bytes(self):
        original = self.root / self.tt_model
        outside = self.root.parent / "other-file.spice"
        original.rename(outside)
        original.symlink_to(outside)
        with self.assertRaisesRegex(pdk.PdkValidationError, "uses a symlink"):
            pdk.verify(self.root, "tt")

    def test_rejects_unsupported_corner(self):
        for section in ("mc", "tt_mm"):
            with self.subTest(section=section):
                with self.assertRaisesRegex(pdk.PdkValidationError, "unsupported PDK corner"):
                    pdk.verify(self.root, section)

    def test_statistical_sections_are_authenticated_separately(self):
        nominal, _ = pdk.verify(self.root, "tt")
        mismatch, entrypoint = pdk.verify_statistical(self.root, "TT_MM")
        self.assertEqual(entrypoint, self.root / self.entrypoint)
        self.assertEqual(mismatch["corner"], "tt_mm")
        self.assertEqual(mismatch["files"], nominal["files"])
        self.assertEqual(mismatch["closure_sha256"], nominal["closure_sha256"])
        self.assertEqual(mismatch["library_files"], self.hashes)
        process, _ = pdk.verify_statistical(self.root, "mc")
        self.assertEqual(set(process["files"]), {self.entrypoint, self.mc_model})
        self.assertNotEqual(process["closure_sha256"], mismatch["closure_sha256"])
        with self.assertRaisesRegex(pdk.PdkValidationError, "unsupported PDK corner"):
            pdk.verify_statistical(self.root, "ss_mm")

    def test_statistical_verification_rejects_tampering_in_pre_read_library(self):
        (self.root / self.ss_model).write_text("* Tampered SS leaf\n", encoding="ascii")
        with self.assertRaisesRegex(pdk.PdkValidationError, "SHA-256 mismatch: primitives/ss.spice"):
            pdk.verify_statistical(self.root, "mc")

    def test_statistical_verification_rejects_wrong_selected_closure(self):
        with patch.dict(pdk.STATISTICAL_SECTIONS, {"mc": self.policy["corners"]["tt"]}):
            with self.assertRaisesRegex(pdk.PdkValidationError, "model include closure differs"):
                pdk.verify_statistical(self.root, "mc")
