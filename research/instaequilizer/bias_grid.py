"""Continue the v2 common-mode experiment over the remaining 39 OP/AC points."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from . import bias_revision, ctle
from .bias_revision import REVISED
from .pdk import verify
from .spice import EvidenceError, sha256, verify_evidence, write_json

PROTOCOL = Path(__file__).resolve().parents[1] / "bias-grid.md"
PRIOR = "bridge-bias-v2-67cac16f393549a0a9b9791d8d03c94c"
PRIOR_SHA = "ab697bda1d94dbeb29fce9c3a5459df353c131aac27d65f86914c086f052e790"
TOOL_SHA = "5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84"
GRID = ctle.screen_grid()
NEW = tuple(c for c in GRID if c not in bias_revision.CORNERS)
KINDS = ("op", "ac")


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def checked(root, models, experiment, corner, kind, ref, op):
    """Rebuild the record from a sealed run, verifying inputs and remeasuring valid data."""
    name = ref["run_id"]
    require(re.fullmatch(f"ctle-{kind}-[a-f0-9]{{32}}", name), "unexpected run ID")
    folder = root / name
    digest = sha256(folder / "manifest.json")
    require(digest == ref["manifest_sha256"], "manifest digest")
    m = verify_evidence(folder)
    i = m["inputs"]
    require(m["tool_sha256"] == TOOL_SHA and m["analysis"] == "ctle-" + kind
            and i["experiment_id"] == experiment and i["corner"] == asdict(corner)
            and i["design"] == asdict(REVISED) and i["pdk"] == models[corner.process],
            "incompatible run or models")
    deck = (folder / "deck.cir").read_text()
    library = re.search(r'^\.lib "([^"]+)" ', deck, re.M)
    require(library and library[1].endswith("/" + i["pdk"]["entrypoint"])
            and deck == ctle.deck(REVISED, corner, Path(library[1]), kind), "unexpected deck")
    if kind != "op":
        require(op and i["op_run_id"] == op["run_id"] and
                i["op_manifest_sha256"] == op["manifest_sha256"], "wrong OP parent")
    metrics = json.loads((folder / "metrics.json").read_text())
    if metrics["measurement_status"] == "valid":
        require(m["execution_status"] == "completed" and m["exit_code"] == 0
                and m["analysis_subprocess_attempted"] is True, "invalid execution")
        if kind == "ac":
            point = op["operating_point"] if op["physical_status"] == "passed" else None
            measured = ctle.measure_ac(folder / "raw.tsv", REVISED, point)
        else:
            measured = ctle.measure_bias(folder / "raw.tsv", REVISED, corner, kind)
        require(all(metrics[k] == v for k, v in measured.items()), "raw metric mismatch")
    return {**metrics, "run_id": name, "manifest_sha256": digest,
            "execution_status": m["execution_status"], "execution_failure_reason": m["failure_reason"]}


def previous(root, models):
    """Authenticate all prior results, copying only OP and AC into this grid."""
    path = root / f"{PRIOR}.json"
    require(sha256(path) == PRIOR_SHA, "unexpected prior aggregate")
    prior = json.loads(path.read_text())
    require(prior["protocol_sha256"] == sha256(bias_revision.PROTOCOL)
            and prior["experiment_id"] == PRIOR and prior["design"] == asdict(REVISED)
            and bias_revision.screen_met(prior["runs"]), "invalid prior experiment")
    records = {}
    for corner, row in zip(bias_revision.CORNERS, prior["runs"], strict=True):
        records[corner] = {}
        for kind in bias_revision.ANALYSES:
            ref = row["analyses"][kind]
            result = checked(root, models, PRIOR, corner, kind, ref, records[corner].get("op"))
            require(ref == result, "prior analysis mismatch")
            if kind in KINDS:
                records[corner][kind] = result
    return records


def status(records):
    """Reject absent, duplicated or extra analyses independently of electrical status."""
    require(len(GRID) == len(set(GRID)) == len(records) == 45 and set(records) == set(GRID),
            "incomplete grid")
    seen = set()
    failures = []
    for corner in GRID:
        analyses = records[corner]
        require(set(analyses) == set(KINDS), "wrong analysis set")
        for kind, result in analyses.items():
            name = result["run_id"]
            require(name and name not in seen, "duplicate run")
            seen.add(name)
            if (result["execution_status"] != "completed" or result["measurement_status"] != "valid"
                    or (kind == "op" and result["physical_status"] != "passed")):
                failures.append({"corner": asdict(corner), "analysis": kind, "run_id": name})
    return failures


def main():
    import fcntl  # The pinned experiment uses Linux file locks.

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--ngspice", type=Path, required=True)
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--resume", help="unfinished experiment ID")
    args = parser.parse_args()
    require(sha256(args.ngspice) == TOOL_SHA, "unexpected executable")
    root = args.output
    experiment = args.resume or "bridge-grid-v2-" + uuid4().hex
    require(re.fullmatch(r"bridge-grid-v2-[a-f0-9]{32}", experiment), "invalid experiment ID")
    target = root / f"{experiment}.json"
    journal = root / f"{experiment}.jsonl"
    models = {process: verify(args.pdk_root, process)[0] for process in ctle.PROCESSES}
    records = previous(root, models)
    header = {"experiment_id": experiment, "protocol_sha256": sha256(PROTOCOL),
              "prior_experiment_id": PRIOR, "prior_sha256": PRIOR_SHA,
              "scope": "op_ac_only", "design": asdict(REVISED), "spec_status": "not_assessed"}

    def ingest(ref):
        corner = ctle.Corner(**ref["corner"])
        kind = ref["analysis"]
        require(corner in NEW and kind in KINDS, "unexpected continuation entry")
        row = records.setdefault(corner, {})
        require(kind not in row, "duplicate journal entry")
        row[kind] = checked(root, models, experiment, corner, kind, ref, row.get("op"))

    def simulate(corner, kind):
        parent = None if kind == "op" else root / records[corner]["op"]["run_id"]
        path, _ = ctle.run(root, str(args.ngspice.resolve()), args.pdk_root, REVISED,
                           corner, kind, experiment, parent)
        return {"corner": asdict(corner), "analysis": kind, "run_id": path.name,
                "manifest_sha256": sha256(path / "manifest.json")}

    with journal.open("r+" if args.resume else "x", encoding="utf-8") as log:
        fcntl.flock(log, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not target.exists(), "experiment is already complete")

        def append(item):
            print(json.dumps(item, allow_nan=False), file=log, flush=True)
            os.fsync(log.fileno())

        if args.resume:
            require(json.loads(log.readline()) == header, "incompatible continuation")
            for line in log:
                require(line.endswith("\n"), "truncated journal")
                ingest(json.loads(line))
            log.seek(0, os.SEEK_END)
        else:
            append(header)
        print(experiment, flush=True)
        with ThreadPoolExecutor(2) as pool:
            for kind in KINDS:
                jobs = [pool.submit(simulate, c, kind) for c in NEW if kind not in records.get(c, {})]
                for job in as_completed(jobs):
                    ref = job.result()
                    append(ref)
                    ingest(ref)
        failures = status(records)
        runs = [{"corner": asdict(c), "analyses": records[c],
                 "source_experiment_id": experiment if c in NEW else PRIOR} for c in GRID]
        write_json(target, {**header, "runs": runs, "failures": failures,
                            "op_ac_screen_status": "failed" if failures else "passed",
                            "journal_sha256": sha256(journal)})
    print(target, sha256(target), len(failures), "failures")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
