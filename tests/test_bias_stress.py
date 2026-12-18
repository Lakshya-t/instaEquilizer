"""Synthetic tests for stress-corner selection and OP/AC parent binding."""

import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from research.instaequilizer import bias_grid, bias_stress, ctle, ctle_measure
from research.instaequilizer.spice import EVIDENCE_SCHEMA, EvidenceError, sha256, write_json


class BiasStressTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.experiment = "bridge-grid-v2-" + "1" * 32
        self.path = self.root / f"{self.experiment}.json"
        self.hot = ctle.Corner("fs", 1.89, 125)
        self.pair = {
            corner: {kind: {
                "run_id": f"ctle-{kind}-{index:032x}", "manifest_sha256": "1" * 64,
                "execution_status": "completed", "measurement_status": "valid",
                "physical_status": "passed" if kind == "op" else "not_run",
            } for kind in bias_grid.KINDS}
            for index, corner in enumerate(bias_grid.GRID)
        }
        self.prior = {key: self.pair[key] for key in bias_grid.bias_revision.CORNERS}
        self.header = {
            "scope": "op_ac_only", "experiment_id": self.experiment,
            "prior_experiment_id": bias_grid.PRIOR, "prior_sha256": bias_grid.PRIOR_SHA,
            "design": asdict(bias_grid.REVISED), "spec_status": "not_assessed",
            "protocol_sha256": sha256(bias_grid.PROTOCOL),
        }
        journal = self.path.with_suffix(".jsonl")
        events = [{"corner": asdict(corner), "analysis": kind,
                   "run_id": ref["run_id"], "manifest_sha256": ref["manifest_sha256"]}
                  for corner in bias_grid.NEW for kind, ref in self.pair[corner].items()]
        journal.write_text("".join(json.dumps(row) + "\n" for row in [self.header, *events]))
        self.report = {**self.header, "failures": [], "op_ac_screen_status": "passed",
                       "journal_sha256": sha256(journal), "runs": [
            {"corner": asdict(corner), "analyses": pair,
             "source_experiment_id": bias_grid.PRIOR if corner in self.prior else self.experiment}
            for corner, pair in self.pair.items()
        ]}
        self.enterContext(patch.object(bias_grid, "previous", return_value=self.prior))
        self.checked = self.enterContext(patch.object(
            bias_grid, "checked", side_effect=lambda root, models, source, corner, kind, ref, op: ref,
        ))

    def test_corner_selection_requires_exact_unique_grid_values(self):
        self.assertEqual(bias_stress.select_corners([["fs", "1.89", "125"]]), (self.hot,))
        self.assertEqual(bias_stress.select_corners(None), bias_grid.GRID)
        for values in ([["fs", "1.890001", "125"]], [["fs", "1.89", "125"]] * 2):
            with self.subTest(values=values), self.assertRaisesRegex(EvidenceError, "unique, exact"):
                bias_stress.select_corners(values)

    def test_full_replay_exposes_only_same_corner_canonical_parent_refs(self):
        write_json(self.path, self.report)
        experiment, parents = bias_stress.replay_grid(self.path, sha256(self.path), {})
        self.assertEqual(experiment, self.experiment)
        self.assertEqual(set(parents), set(bias_grid.GRID))
        self.assertEqual(self.checked.call_count, 78)
        for corner, item in parents.items():
            expected_source = bias_grid.PRIOR if corner in self.prior else self.experiment
            self.assertEqual(item["ctle_parent_experiment_id"], expected_source)
            for kind, ref in item["ctle_parent_runs"].items():
                self.assertEqual(ref["run_id"], self.pair[corner][kind]["run_id"])

    def test_replay_rejects_wrong_digest_and_resealed_missing_corner(self):
        self.report["runs"][-1] = self.report["runs"][0]
        write_json(self.path, self.report)
        with self.assertRaisesRegex(EvidenceError, "aggregate SHA-256"):
            bias_stress.replay_grid(self.path, "0" * 64, {})
        with self.assertRaisesRegex(EvidenceError, "exact unique"):
            bias_stress.replay_grid(self.path, sha256(self.path), {})
        self.checked.assert_not_called()

    def test_replay_rejects_detached_continuation_runs(self):
        corner = bias_grid.NEW[0]
        self.pair[corner]["ac"]["manifest_sha256"] = "0" * 64
        write_json(self.path, self.report)
        with self.assertRaisesRegex(EvidenceError, "journal and aggregate disagree"):
            bias_stress.replay_grid(self.path, sha256(self.path), {})

    def test_measurement_provenance_accepts_json_roundtrip_of_vector_names(self):
        executable = self.root / "synthetic-executable"
        executable.write_text("fixture, no simulator started\n")
        pin = sha256(executable)
        deck = "Synthetic measurement evidence roundtrip fixture\n"

        def fixture(root, name, text, tool, inputs, *, expected_tool_sha256):
            self.assertEqual(expected_tool_sha256, pin)
            directory = root / name
            directory.mkdir()
            for file, payload in (("deck.cir", text), ("stdout.txt", ""), ("stderr.txt", "")):
                (directory / file).write_text(payload)
            return directory, {
                "schema": EVIDENCE_SCHEMA, "run_id": name, "analysis": name, "inputs": inputs,
                "execution_status": "completed", "failure_reason": None, "tool_sha256": pin,
            }

        with patch.object(ctle_measure, "execute", side_effect=fixture):
            _, result = ctle_measure._run_measurement(
                self.root, "fixture", deck, str(executable), {"columns": ("frequency", "gain")},
                lambda _: {"gain": 1.0}, expected_tool_sha256=pin,
            )
        self.assertEqual(result["measurement_status"], "valid")
        self.assertEqual(result["provenance_status"], "verified")
