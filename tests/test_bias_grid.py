"""Synthetic grid faults and read-only checks of the archived v2 subset."""

from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from research.instaequilizer import bias_grid as grid
from research.instaequilizer import bias_revision
from research.instaequilizer.ctle import Corner
from research.instaequilizer.spice import EvidenceError, sha256


def synthetic_grid():
    return {corner: {kind: {
        "run_id": f"synthetic-{kind}-{index}",
        "execution_status": "completed",
        "measurement_status": "valid",
        "physical_status": "passed" if kind == "op" else "not_run",
    } for kind in ("op", "ac")} for index, corner in enumerate(grid.GRID)}


class GridTests(unittest.TestCase):
    def test_disjoint_plan_and_failures(self):
        self.assertEqual(len(grid.NEW), 39)
        self.assertEqual(set(grid.NEW) & set(bias_revision.CORNERS), set())
        self.assertEqual(set(grid.NEW) | set(bias_revision.CORNERS), set(grid.GRID))
        records = synthetic_grid()
        self.assertEqual(grid.status(records), [])
        records[grid.NEW[0]]["op"]["physical_status"] = "failed"
        records[grid.NEW[1]]["ac"]["measurement_status"] = "invalid"
        records[grid.NEW[2]]["op"]["execution_status"] = "failed"
        self.assertEqual([(r["corner"], r["analysis"]) for r in grid.status(records)],
                         [(asdict(c), k) for c, k in zip(grid.NEW[:3], ("op", "ac", "op"))])

    def test_t12_wrong_corner_missing_analysis_or_reused_run(self):
        records = synthetic_grid()
        records[Corner(vdd_v=1.2)] = records.pop(grid.NEW[0])
        with self.assertRaisesRegex(EvidenceError, "incomplete grid"):
            grid.status(records)
        records = synthetic_grid()
        del records[grid.NEW[-1]]["ac"]
        with self.assertRaisesRegex(EvidenceError, "analysis set"):
            grid.status(records)
        records = synthetic_grid()
        records[grid.NEW[0]]["op"] = records[Corner()]["op"]
        with self.assertRaisesRegex(EvidenceError, "duplicate run"):
            grid.status(records)

    def test_resume_does_not_repeat_or_drop_journaled_failure(self):
        # Unit fixture only. No simulation or PDK is invoked.
        experiment = "bridge-grid-v2-" + "f" * 32
        synthetic = synthetic_grid()
        synthetic[grid.NEW[0]]["op"]["physical_status"] = "failed"
        header = {"experiment_id": experiment, "protocol_sha256": sha256(grid.PROTOCOL),
                  "prior_experiment_id": grid.PRIOR, "prior_sha256": grid.PRIOR_SHA,
                  "scope": "op_ac_only", "design": asdict(grid.REVISED),
                  "spec_status": "not_assessed"}
        entries = [{"corner": asdict(c), "analysis": kind}
                   for kind in grid.KINDS for c in grid.NEW]

        def ingest_fixture(root, models, exp, corner, kind, ref, parent):
            self.assertEqual(exp, experiment)
            self.assertEqual(parent, synthetic[corner]["op"] if kind == "ac" else None)
            return synthetic[corner][kind]

        earlier = {c: synthetic[c] for c in bias_revision.CORNERS}
        with TemporaryDirectory() as folder:
            base = Path(folder)
            journal = base / f"{experiment}.jsonl"
            args = ["bias_grid", "--resume", experiment, "--output", folder,
                    "--pdk-root", folder, "--ngspice", str(grid.PROTOCOL)]
            with (patch("sys.argv", args), patch("sys.stdout"),
                  patch.object(grid, "TOOL_SHA", sha256(grid.PROTOCOL)),
                  patch.object(grid, "verify", return_value=({}, None)),
                  patch.object(grid, "previous", side_effect=lambda *_: dict(earlier)),
                  patch.object(grid, "checked", side_effect=ingest_fixture),
                  patch.object(grid.ctle, "run", side_effect=AssertionError("unexpected run"))):
                def save(items):
                    journal.write_text("".join(json.dumps(r) + "\n" for r in items))

                save([header, entries[0], entries[0]])
                with self.assertRaisesRegex(EvidenceError, "duplicate journal"):
                    grid.main()
                save([header, *entries])
                self.assertEqual(grid.main(), 1)
                report = json.loads((base / f"{experiment}.json").read_text())
                self.assertEqual(report["op_ac_screen_status"], "failed")
                self.assertEqual(len(report["failures"]), 1)
                with self.assertRaisesRegex(EvidenceError, "already complete"):
                    grid.main()


class ArchiveTests(unittest.TestCase):
    def test_t13_replay_and_tamper(self):
        # Use the archived identities here. The live CLI verifies the actual PDK too.
        archive = grid.PROTOCOL.parent / "evidence" / f"{grid.PRIOR}.zip"
        with TemporaryDirectory() as folder, ZipFile(archive) as z:
            base = Path(folder)
            z.extractall(base)
            models = {}
            for path in base.glob("ctle-op-*/manifest.json"):
                inputs = json.loads(path.read_text())["inputs"]
                models[inputs["corner"]["process"]] = inputs["pdk"]
            rows = grid.previous(base, models)
            self.assertEqual(set(rows), set(bias_revision.CORNERS))
            self.assertTrue(all(set(analyses) == {"op", "ac"} for analyses in rows.values()))
            ac, op = rows[Corner()]["ac"], rows[Corner()]["op"]
            with self.assertRaisesRegex(EvidenceError, "wrong OP parent"):
                grid.checked(base, models, grid.PRIOR, Corner(), "ac", ac,
                             rows[bias_revision.CORNERS[1]]["op"])
            with self.assertRaisesRegex(EvidenceError, "incompatible run"):
                grid.checked(base, models, grid.PRIOR, Corner(vdd_v=1.89), "ac", ac, op)
            (base / ac["run_id"] / "raw.tsv").write_text("altered temporary copy\n")
            with self.assertRaisesRegex(EvidenceError, "invalid evidence hash"):
                grid.checked(base, models, grid.PRIOR, Corner(), "ac", ac, op)

    def test_grid_replay_rejects_changed_journal_or_repeated_id(self):
        from research.audit.check_bias_grid import journal_entries

        header = {key: "synthetic-test" for key in (
            "experiment_id", "protocol_sha256", "prior_experiment_id", "prior_sha256",
            "scope", "design", "spec_status")}
        with TemporaryDirectory() as folder:
            journal = Path(folder) / "journal.jsonl"
            lines = [json.dumps(header), *(json.dumps({"run_id": str(i)}) for i in range(78))]
            journal.write_text("\n".join(lines))
            record = {**header, "journal_sha256": sha256(journal)}
            self.assertEqual(len(journal_entries(journal, record)), 78)
            lines[-1] = lines[-2]
            journal.write_text("\n".join(lines))
            with self.assertRaisesRegex(ValueError, "journal hash"):
                journal_entries(journal, record)
            record["journal_sha256"] = sha256(journal)
            with self.assertRaisesRegex(ValueError, "journal inventory"):
                journal_entries(journal, record)
