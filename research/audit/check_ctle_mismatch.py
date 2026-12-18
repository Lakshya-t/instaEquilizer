"""Independently replay nominal CTLE local mismatch from its sealed raw tables."""

import argparse
import json
from decimal import Decimal as D
from pathlib import Path

from research.instaequilizer.spice import sha256, verify_evidence

SCHEDULE = (104729, 130363, 169087, 104729)
MODEL_LOCK = "9ffef488091d428fc4b81e376f9e2ef8fa67b9545f95358d956c00974f8b0532"
MODEL_CLOSURE = "981ffe5b30e4d347081e38c8fe83a12c27bdfc75915973080547cd8df84c56d3"
TOOL = "5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84"
BANKS = {"qp": (8, "outp", "sp", "inp"), "qn": (8, "outn", "sn", "inn"),
         "kp": (24, "sp", None, "bias"), "kn": (24, "sn", None, "bias"),
         "ref": (4, "bias", None, "bias")}
MODEL_COLUMNS = ("vdsat_v", "id_a", "gm_s", "gds_s", "vth_v", "w_m", "l_m", "nf")
NODES = ("vdd", "bias", "inp", "inn", "outp", "outn", "sp", "sn")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_table(path, section):
    with path.open(encoding="ascii") as table:
        header = next(table).split()
        rows = [dict(zip(header, map(D, row.split()), strict=True)) for row in table]
    require(len(header) == len(set(header)) and len(rows) == 68, "incomplete device table")
    require([r["device_index"] for r in rows] == list(range(68))
            and all(value.is_finite() for r in rows for value in r.values()), "invalid device row")
    shared = set(header) - {"device_index", *MODEL_COLUMNS}
    op = {name: rows[0][name] for name in shared}
    require(all(all(row[name] == value for name, value in op.items()) for row in rows), "multiple OPs")
    require(op["mm_switch"] == int(section == "tt_mm") and op["pr_switch"] == 0, "model switch mismatch")
    for node, expected in (("vdd", "1.8"), ("inp", "1.3"), ("inn", "1.3")):
        require(abs(op[node + "_v"] - D(expected)) <= D("0.000001"), "stimulus mismatch")
    return op, rows


def recalculate(path, section, captured):
    op, rows = read_table(path, section)
    voltages = {node: op[node + "_v"] for node in NODES}
    vdd = voltages["vdd"]
    guards = {}
    minimum_by_bank = {}
    cursor = 0
    physical_ok = all(-D("1e-6") <= value <= vdd + D("1e-6") for value in voltages.values())
    for bank, (units, d, s, g) in BANKS.items():
        vd, vs, vg = voltages[d], voltages[s] if s else D(0), voltages[g]
        vds, vgs, vgd = vd - vs, vg - vs, vg - vd
        physical_ok &= min(vd, vs, vds, vgs) >= -D("1e-6")
        physical_ok &= max(vds, vgs, abs(vs), abs(vgd)) <= D("1.95")
        for unit, sample in enumerate(rows[cursor:cursor + units]):
            name = f"{bank}{unit}"
            expected_length = D("0.15e-6") if bank.startswith("q") else D("0.5e-6")
            require(abs(sample["w_m"] - D("4e-6")) <= D("4e-14")
                    and abs(sample["l_m"] - expected_length) <= expected_length * D("1e-8")
                    and sample["nf"] == 1, f"device geometry mismatch at {name}")
            margin = vds - sample["vdsat_v"]
            physical_ok &= min(sample[field] for field in ("vdsat_v", "id_a", "gm_s", "gds_s")) > 0
            physical_ok &= margin >= D("0.05")
            require(abs(margin - D(str(captured["devices"][name]["vds_minus_vdsat_v"]))) <= D("1e-14"),
                    f"guard calculation mismatch at {name}")
            require(all(D(str(captured["devices"][name][field])) == D(str(float(sample[field])))
                        for field in MODEL_COLUMNS), f"individual model readout mismatch at {name}")
            guards[name] = margin
        cursor += units
        minimum_by_bank[bank] = min(guards[f"{bank}{unit}"] for unit in range(units))
        drain = op[bank + "_drain_a"]
        physical_ok &= drain > 0 and abs(op[bank + "_body_a"]) <= D("0.01") * drain

    drop = {name: vdd - voltages[name] for name in ("outp", "outn", "bias")}
    load_currents = [drop["outp"] / 360, drop["outn"] / 360, drop["bias"] / 5400]
    supply_power, inferred_power = vdd * op["supply_a"], vdd * sum(load_currents)
    bridge = (voltages["sp"] - voltages["sn"]) / 510
    branch_currents = [op["qp_drain_a"], op["qn_drain_a"],
                       op["ref_drain_a"] + sum(op[f"{n}_gate_a"] for n in ("ref", "kp", "kn"))]
    kcl_values = [a - b for a, b in zip(load_currents, branch_currents, strict=True)]
    for side, current in (("p", bridge), ("n", -bridge)):
        source = sum(op[f"q{side}_{terminal}_a"] for terminal in ("drain", "gate", "body"))
        kcl_values.append(source - current - op[f"k{side}_drain_a"])
    kcl = max(map(abs, kcl_values))
    kvl = max(abs(error * resistance) for error, resistance in zip(kcl_values[:3], (360, 360, 5400), strict=True))
    physical_ok &= supply_power > 0 and abs(supply_power - inferred_power) <= D("0.001") * supply_power
    physical_ok &= kcl <= D("0.001") * min(op[bank + "_drain_a"] for bank in BANKS)
    physical_ok &= kvl <= D("0.001")
    require(captured["physical_status"] == ("passed" if physical_ok else "failed"), "physical verdict mismatch")

    output_offset = voltages["outp"] - voltages["outn"]
    source_offset = voltages["sp"] - voltages["sn"]
    report = {"output_offset_v": output_offset, "source_offset_v": source_offset,
              "supply_power_w": supply_power, "resistor_inferred_supply_power_w": inferred_power,
              "max_kcl_error_a": kcl, "max_kvl_error_v": kvl}
    for field, value in report.items():
        require(abs(value - D(str(captured[field]))) <= D("1e-14"), f"metric mismatch for {field}")
    limiting = min(guards, key=guards.get)
    return {**{name: str(value) for name, value in report.items()},
            "min_margin_device": limiting, "min_margin_v": str(guards[limiting]),
            "bank_min_margin_v": {name: str(value) for name, value in minimum_by_bank.items()},
            "physical_status": captured["physical_status"]}


def review(root):
    summary = json.loads((root / "summary.json").read_text())
    journal = [json.loads(line) for line in (root / "cases.jsonl").read_text().splitlines()]
    sections = summary["sections"]
    require(summary["experiment_id"] == root.name and set(sections) == {"tt", "tt_mm"}
            and summary["planned_analyses"] == len(journal) == 8, "experiment coverage mismatch")
    require(sha256(root / "ctle-mismatch-protocol.md") == summary["protocol_sha256"], "protocol digest mismatch")
    require(journal == sections["tt"]["runs"] + sections["tt_mm"]["runs"], "journal mismatch")
    require(summary["analysis_subprocesses"] == sum(row["analysis_subprocess_started"] for row in journal)
            and summary["analysis_subprocess_attempts"] == sum(row["analysis_subprocess_attempted"] for row in journal),
            "analysis accounting mismatch")
    comparands, reports, seen = [], {}, set()
    for section in ("tt", "tt_mm"):
        recorded = sections[section]["runs"]
        require(tuple((r["attempt"], r["seed"]) for r in recorded) == tuple(enumerate(SCHEDULE, 1)),
                "unexpected seed schedule")
        runs, digests, offsets = [], [], []
        for case in recorded:
            row = {k: case[k] for k in ("attempt", "seed", "execution_status", "measurement_status", "physical_status")}
            row["run_id"] = case.get("run_id")
            row["failure_reason"] = case.get("failure_reason")
            runs.append(row)
            if not row["run_id"]:
                require(case["execution_status"] == "blocked", "missing run identity")
                continue
            folder = root / case["run_id"]
            require(folder.name not in seen, "duplicate run identity")
            seen.add(folder.name)
            manifest = verify_evidence(folder)
            inputs = manifest["inputs"]
            require(sha256(folder / "manifest.json") == case["manifest_sha256"]
                    and manifest["sha256"].get("raw.tsv") == case["raw_sha256"]
                    and manifest["execution_status"] == case["execution_status"]
                    and manifest["analysis_subprocess_started"] == case["analysis_subprocess_started"]
                    and manifest["analysis_subprocess_attempted"] == case["analysis_subprocess_attempted"]
                    and inputs["section"] == inputs["model"]["corner"] == section
                    and inputs["seed"] == case["seed"] and inputs["attempt"] == case["attempt"]
                    and inputs["experiment_id"] == root.name and inputs["protocol_sha256"] == summary["protocol_sha256"]
                    and inputs["model"]["lock_sha256"] == MODEL_LOCK
                    and inputs["model"]["closure_sha256"] == MODEL_CLOSURE,
                    "run metadata mismatch")
            deck = (folder / "deck.cir").read_text().splitlines()
            require(deck[1] == f".option seed={case['seed']} seedinfo" and deck[2].endswith(f" {section}"),
                    "deck seed or section mismatch")
            comparands.append((deck[0], deck[2].rsplit(" ", 1)[0], *deck[3:]))
            if case["measurement_status"] != "valid":
                continue
            require(manifest["tool_sha256"] == TOOL and manifest["execution_status"] == "completed"
                    and manifest["exit_code"] == 0, "valid measurement requires pinned tool and completed execution")
            stdout = (folder / "stdout.txt").read_text()
            require(f"Seed value for random number generator is set to {case['seed']}\n" in stdout
                    and "TEMP = 27.000000 " in stdout and "No. of Data Rows : 1\n" in stdout
                    and stdout.rstrip().endswith("ngspice-44.2 done"), "operating point or seed log mismatch")
            captured = json.loads((folder / "metrics.json").read_text())
            row.update(recalculate(folder / "raw.tsv", section, captured))
            row["source"] = manifest["source"]
            offsets.append(D(row["output_offset_v"]))
            digests.append(case["raw_sha256"])

        if len(digests) == 4:
            spread = max(offsets[:3]) - min(offsets[:3])
            replay = digests[0] == digests[-1]
            if section == "tt":
                signal = len(set(digests)) == 1 and all(
                    max(abs(D(row[field])) for field in ("output_offset_v", "source_offset_v")) <= D("1e-5")
                    for row in runs)
            else:
                signal = spread > D("1e-5")
            status = "verified" if replay and signal else "failed"
            require(abs(spread - D(str(sections[section]["distinct_seed_output_offset_range_v"]))) <= D("1e-14"),
                    "offset spread mismatch")
            reports[section] = {"runs": runs, "status": status, "offset_spread_v": str(spread), "replay": replay}
        else:
            reports[section] = {"runs": runs, "status": "unverified"}
        require(reports[section]["status"] == sections[section]["status"], "section verdict mismatch")
    require(all(deck == comparands[0] for deck in comparands), "circuit or instrumentation differs across cases")
    require({p.parent.name for p in root.glob("*/manifest.json")} == seen, "unexpected run manifests")
    return reports


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    args = cli.parse_args()
    print(json.dumps(review(args.root), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
