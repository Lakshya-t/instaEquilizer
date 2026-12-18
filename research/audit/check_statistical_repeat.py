"""Independently reconcile the complete v2 paired-FET statistical repeat."""

import argparse
import json
from decimal import Decimal
from pathlib import Path

from research.instaequilizer.spice import sha256, verify_evidence

SEEDS = (104729, 130363, 169087, 104729)
SECTIONS = {"tt": 0, "mc": 1}
PINNED_TOOL = "5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84"
PINNED_MODEL = "9ffef488091d428fc4b81e376f9e2ef8fa67b9545f95358d956c00974f8b0532"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def review(root: Path) -> dict:
    summary = json.loads((root / "summary.json").read_text())
    require(summary["experiment_id"] == root.name and summary["experiment"] == "statistical-model-support-v2"
            and set(summary["sections"]) == set(SECTIONS) and summary["analysis_subprocesses"] == 8,
            "unexpected experiment or section coverage")
    require(sha256(root / "statistical-protocol-v2.md") == summary["protocol_sha256"],
            "protocol digest mismatch")
    results = {}
    run_names = set()
    for section, process_switch in SECTIONS.items():
        rows = summary["sections"][section]["runs"]
        require(tuple(item["seed"] for item in rows) == SEEDS, "seed or attempt coverage")
        means = []
        raw_hashes = []
        for attempt, row in enumerate(rows, start=1):
            run = root / row["run_id"]
            require(run.name not in run_names, "duplicate run identity")
            run_names.add(run.name)
            manifest = verify_evidence(run)
            inputs = manifest["inputs"]
            require(sha256(run / "manifest.json") == row["manifest_sha256"]
                    and manifest["tool_sha256"] == PINNED_TOOL
                    and manifest["execution_status"] == "completed" and manifest["exit_code"] == 0
                    and inputs["seed"] == row["seed"] and inputs["section"] == section
                    and inputs["attempt"] == attempt and inputs["experiment_id"] == root.name
                    and inputs["model"]["lock_sha256"] == PINNED_MODEL,
                    "manifest is detached from its declared case")
            seed = row["seed"]
            log = (run / "stdout.txt").read_text()
            require(f"Seed value for random number generator is set to {seed}\n" in log
                    and log.strip().endswith("ngspice-44.2 done"), "seed or completion log")
            table = run / "raw.tsv"
            header, samples = table.read_text().splitlines()
            values = dict(zip(header.split(), map(Decimal, samples.split()), strict=True))
            require(all(value.is_finite() for value in values.values()) and values["point"] == 0
                    and abs(values["gate_v"] - Decimal("0.9")) <= Decimal("1e-12")
                    and values["mm_switch"] == 0
                    and values["pr_switch"] == process_switch, "invalid bias or statistical switch")
            for side in ("a", "b"):
                require(abs(values[f"w_m_{side}"] - Decimal("5e-6")) <= Decimal("1e-18")
                        and abs(values[f"l_m_{side}"] - Decimal("5e-7")) <= Decimal("1e-18")
                        and abs(values[f"drain_{side}_v"] - Decimal("0.6")) <= Decimal("1e-12")
                        and values[f"nf_{side}"] == 1, "geometry or drain bias mismatch")
            current_a, current_b = values["id_a"], values["id_b"]
            mean = (current_a + current_b) / 2
            require(min(current_a, current_b) > 0 and abs(current_a - current_b) <= Decimal("1e-12")
                    and abs(mean - Decimal(str(row["pair_mean_a"]))) <= Decimal("1e-15"),
                    "pair current mismatch")
            means.append(mean)
            digest = sha256(table)
            require(digest == row["raw_sha256"], "raw digest mismatch")
            raw_hashes.append(digest)
        spread = max(means[:3]) - min(means[:3])
        require(raw_hashes[0] == raw_hashes[-1]
                and (spread > Decimal("1e-8") if process_switch else spread <= Decimal("1e-12")),
                "frozen seed criterion failed")
        results[section] = {"pair_mean_a": [str(mean) for mean in means], "spread_a": str(spread),
                            "repeat_raw_identical": True}
    require(len(run_names) == 8 and len(list(root.glob("*/manifest.json"))) == 8
            and summary["support_status"] == "verified", "run count or claim mismatch")
    return results


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    args = cli.parse_args()
    print(json.dumps(review(args.root), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
