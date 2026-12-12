"""Manual 1.30 V common-mode retest of nominal and five v1 OP failures."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, replace
from pathlib import Path
from uuid import uuid4

from .ctle import REFERENCE, Corner, run
from .spice import sha256, verify_evidence, write_json

PROTOCOL = Path(__file__).resolve().parents[1] / "bias-revision.md"
REVISED = replace(REFERENCE, vcm_v=1.30)
CORNERS = (
    Corner(), Corner("ss", 1.80, 125), Corner("ss", 1.89, 125),
    Corner("fs", 1.71, 125), Corner("fs", 1.80, 125), Corner("fs", 1.89, 125),
)
ANALYSES = ("op", "ac", "tran")


def screen_met(runs: list[dict]) -> bool:
    """Require each planned result once, with valid measurements and physical checks."""
    if [record.get("corner") for record in runs] != [asdict(c) for c in CORNERS]:
        return False
    seen = set()
    for record in runs:
        results = record.get("analyses", {})
        if set(results) != set(ANALYSES):
            return False
        for name, result in results.items():
            run_id = result.get("run_id")
            if (not run_id or run_id in seen or result.get("execution_status") != "completed"
                    or result.get("measurement_status") != "valid"
                    or (name != "ac" and result.get("physical_status") != "passed")):
                return False
            seen.add(run_id)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    experiment = "bridge-bias-v2-" + uuid4().hex
    report = {
        "experiment_id": experiment,
        "protocol_sha256": sha256(PROTOCOL),
        "prior_screen_id": "bridge-v1-8e516c1c1fca4d258358b1f98e2567f1",
        "prior_screen_sha256": "a08600375fc3736a215b5c6ad534c4f021ba94b5fa882c9cda69cdda84ba06d0",
        "scope": "nominal_and_five_prior_op_failures_only",
        "spec_status": "not_assessed",
        "design": asdict(REVISED),
        "runs": [],
    }
    with (args.output / f"{experiment}.jsonl").open("x", encoding="utf-8") as log:
        for corner in CORNERS:
            parent = None
            results = {}
            for analysis in ANALYSES:
                path, result = run(args.output, args.ngspice, args.pdk_root, REVISED,
                                   corner, analysis, experiment, parent)
                verify_evidence(path)
                if analysis == "op":
                    parent = path
                results[analysis] = {
                    "run_id": path.name,
                    "manifest_sha256": sha256(path / "manifest.json"),
                    **result,
                }
                print(json.dumps({"corner": asdict(corner), analysis: results[analysis]},
                                 allow_nan=False), file=log, flush=True)
            report["runs"].append({"corner": asdict(corner), "analyses": results})
    ok = screen_met(report["runs"])
    report["subset_screen_status"] = "passed" if ok else "failed"
    target = args.output / f"{experiment}.json"
    write_json(target, report)
    print(target, sha256(target), report["subset_screen_status"])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
